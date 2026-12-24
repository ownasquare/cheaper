'use strict';
// The layer display's basis table: one vocabulary, two clients, and a guard for the layers to come.
//
// WHY THIS FILE EXISTS. Spec section 7 of the six-layer spec wants every layer's tokens avoided and
// dollars avoided shown as their own figures in the closing tagline and on the dashboard. Both
// clients read the gateway's stored `basis` and look it up in a table (`LAYER_BASES` in
// cli/src/peek/tagline.js, `LS_BASES` in dashboard.html). A basis the table does not name prints as
// an estimate with no label and no dollars, on purpose: unknown stays unknown. The cost of that rule
// is that a layer which lands with a basis nobody added to the table shows its tokens and never its
// dollars, and nothing fails. `template_select` is the first such layer on this tree.
//
// Three properties:
//   1. ONE VOCABULARY. The two tables are identical, so a figure cannot read one way in the closing
//      line and another on the dashboard.
//   2. NO LAYER LANDS UNLABELLED. Every ledger basis a layer module on the tree writes has a row, and
//      fits the 40 characters `layer_events.basis` keeps (a longer one is cut, and the cut key
//      matches nothing). The guard reads the layer modules' source; it is a lower bound, because it
//      finds a basis only when it is a module constant named *BASIS* or a `basis="..."` argument.
//   3. OUTPUT TOKENS ARE NOT INPUT TOKENS. A layer that shortens the answer saves tokens billed at a
//      higher rate; a basis may carry `unit: 'output'`, and both clients then say so.
//
// As with layer_savings_panel.test.js, the page's real source is lifted out of dashboard.html and
// evaluated, so renaming or deleting what it reads fails here loudly.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

// Sandbox HOME before tagline.js loads (it resolves ~/.cheaper at require time).
const SANDBOX = fs.mkdtempSync(path.join(os.tmpdir(), 'layer-display-bases-home-'));
process.env.HOME = SANDBOX;
process.env.USERPROFILE = SANDBOX;

const T = require('../src/peek/tagline');

const APP = path.join(__dirname, '..', 'assets', 'gateway', 'app');
const HTML = fs.readFileSync(path.join(APP, 'dashboard.html'), 'utf8');

function scriptText(html) {
  const re = /<script(?![^>]*\btype\s*=\s*["']application\/json["'])[^>]*>([\s\S]*?)<\/script>/gi;
  const out = [];
  let m;
  while ((m = re.exec(html)) !== null) if (m[1].trim()) out.push(m[1]);
  return out.join('\n');
}
const JS = scriptText(HTML);

function fnSource(name) {
  const needle = `function ${name}(`;
  const i = JS.indexOf(needle);
  assert.ok(i >= 0, `dashboard.html no longer declares function ${name}()`);
  assert.strictEqual(JS.lastIndexOf(needle), i, `dashboard.html declares function ${name}() more than once`);
  let depth = 0;
  for (let j = JS.indexOf('{', i); j < JS.length; j++) {
    if (JS[j] === '{') depth++;
    else if (JS[j] === '}' && --depth === 0) return JS.slice(i, j + 1);
  }
  assert.fail(`function ${name}() has unbalanced braces`);
}
function varSource(name) {
  const needle = `var ${name} = `;
  const i = JS.indexOf(needle);
  assert.ok(i >= 0, `dashboard.html no longer declares var ${name}`);
  assert.strictEqual(JS.lastIndexOf(needle), i, `dashboard.html declares var ${name} more than once`);
  const m = /;[ \t]*(?:\/\/[^\n]*)?\n/.exec(JS.slice(i));
  assert.ok(m, `var ${name} has no statement terminator`);
  return JS.slice(i, i + m.index + 1);
}

const PAGE_FNS = ['num', 'esc', 'tokenCount', 'money'];
const PANEL_FNS = ['lsNn', 'lsNormalize', 'lsRowHtml', 'lsHtml'];
const PANEL_VARS = ['LS_PATH', 'LS_BASES', 'LS_MIN_USD', 'lsLast', 'lsStale', 'lsInfoOpen', 'lsBound', 'lsPrevHtml'];

// The page's own functions, with the basis table optionally replaced (to test a unit with a
// synthetic basis, since no layer on the tree writes an output-token basis yet).
function panel(tableOverride) {
  const vars = PANEL_VARS.map((n) => (n === 'LS_BASES' && tableOverride ? `var LS_BASES = ${tableOverride};` : varSource(n)));
  const src = vars.join('\n') + '\n' + PAGE_FNS.concat(PANEL_FNS).map(fnSource).join('\n\n')
    + '\nreturn { lsNormalize: lsNormalize, lsHtml: lsHtml, bases: LS_BASES };';
  return new Function(src)();
}
const pageBases = () => panel().bases;
const tbody = (html) => (/<tbody>[\s\S]*<\/tbody>/.exec(html) || [''])[0];

const row = (over) => Object.assign({ events: 3, tokens_avoided: 3100, tokens_spent: 0, dollars_avoided: 0.09,
  calls_avoided: 0, events_unpriced: 0, bases: ['est_chars_div4_cache_read'] }, over);

// ---- 1. one vocabulary ------------------------------------------------------------------

test('the tagline table and the dashboard table are the same table', () => {
  const plain = (t) => Object.fromEntries(Object.entries(t).map(([k, v]) =>
    [k, { label: v.label, estimate: v.estimate, unit: v.unit || '' }]));
  assert.ok(Object.keys(T.LAYER_BASES).length >= 4, 'the table is not empty');
  assert.deepStrictEqual(plain(pageBases()), plain(T.LAYER_BASES));
});

test('every row is well formed: a key the ledger keeps whole, a label, an honest estimate flag, a known unit', () => {
  const rows = Object.entries(T.LAYER_BASES);
  assert.ok(rows.length >= 4);
  for (const [key, b] of rows) {
    assert.match(key, /^[a-z0-9_.]{1,40}$/, `${key}: layer_events.basis keeps 40 characters of a plain key`);
    assert.ok(typeof b.label === 'string' && b.label.length > 0, `${key}: a label`);
    assert.strictEqual(typeof b.estimate, 'boolean', `${key}: estimate is true or false, never unstated`);
    assert.ok(b.unit === undefined || ['output'].includes(b.unit), `${key}: unit is absent or 'output'`);
  }
});

// ---- 2. no layer lands unlabelled -------------------------------------------------------

// The six layers of the second-wave spec. A module is inspected only when it is on the tree.
const SECOND_WAVE = ['structured_output', 'external_memory', 'packing', 'incremental_tools', 'template_select',
  'tool_result_cache'];

// The ledger bases a layer module's source names: a module constant whose name has BASIS in it, or a
// `basis="..."` argument, whose value is a plain key (prose such as an `est_basis` sentence has
// spaces and is not a ledger key).
function ledgerBases(py) {
  const found = new Set();
  const key = '"([a-z][a-z0-9_.]*)"';
  for (const m of py.matchAll(new RegExp(`^[ \\t]*[A-Z0-9_]*BASIS[A-Z0-9_]*[ \\t]*=[ \\t]*${key}[ \\t]*(?:#.*)?$`, 'gm'))) found.add(m[1]);
  for (const m of py.matchAll(new RegExp(`\\bbasis[ \\t]*=[ \\t]*${key}`, 'g'))) found.add(m[1]);
  return [...found].sort();
}

test('the scanner itself: it finds constants and arguments, ignores prose, and a missing row is reported', () => {
  const py = 'BASIS_A = "alpha_key"   # trailing\nEST_BASIS = "a sentence, not a key"\n'
    + 'x = record_event(L, basis="beta_key", detail={})\nBASIS_LONG = "' + 'x'.repeat(41) + '"\n';
  assert.deepStrictEqual(ledgerBases(py), ['alpha_key', 'beta_key', 'x'.repeat(41)]);
  const missing = ledgerBases(py).filter((b) => !Object.prototype.hasOwnProperty.call(T.LAYER_BASES, b));
  assert.deepStrictEqual(missing, ['alpha_key', 'beta_key', 'x'.repeat(41)], 'control: an unnamed basis is not silently accepted');
});

test('every ledger basis a second-wave layer module on this tree writes has a display row and fits the ledger', () => {
  const inspected = [];
  const bases = [];
  for (const name of SECOND_WAVE) {
    const file = path.join(APP, `${name}.py`);
    if (!fs.existsSync(file)) continue;                      // not landed yet: nothing to check
    inspected.push(name);
    for (const b of ledgerBases(fs.readFileSync(file, 'utf8'))) bases.push([name, b]);
  }
  // The companion assertion: an empty scan would pass everything. template_select is on the tree and
  // writes two bases; if this fails the scan, not the layer, is what broke.
  assert.ok(inspected.includes('template_select'), `scanned ${JSON.stringify(inspected)}`);
  assert.ok(bases.filter(([n]) => n === 'template_select').length >= 2, JSON.stringify(bases));
  const problems = [];
  for (const [layer, b] of bases) {
    if (b.length > 40) problems.push(`${layer}: basis "${b}" is ${b.length} characters; layer_events.basis keeps 40, so the stored key would match no row`);
    else if (!Object.prototype.hasOwnProperty.call(T.LAYER_BASES, b)) {
      problems.push(`${layer}: basis "${b}" has no row in LAYER_BASES (tagline.js) and LS_BASES (dashboard.html), so its dollars would never print`);
    }
  }
  assert.deepStrictEqual(problems, []);
});

// ---- the landed layer, end to end through both clients ----------------------------------

test('tagline: template_select prints its tokens as an estimate, on its own basis, with dollars when clean', () => {
  const head = T.layerSavingsFrom({ layers: { template_select: row() } }).layers[0];
  assert.strictEqual(head.basis, 'characters/4 estimate, cache-read rate');
  assert.strictEqual(head.estimate, true);
  assert.strictEqual(head.dollars, 0.09);
  const s = T.layerSentence(T.layerSavingsFrom({ layers: { template_select: row() } }), 'plain');
  assert.match(s, /template_select about 3\.1K tokens \(characters\/4 estimate, cache-read rate, about \$0\.09\)\.$/);
  const tail = T.layerSavingsFrom({ layers: { template_select: row({ bases: ['est_chars_div4_fresh'] }) } }).layers[0];
  assert.strictEqual(tail.basis, 'characters/4 estimate, fresh input rate');
  assert.strictEqual(tail.estimate, true);
});

test('tagline: a layer that also spent tokens still prints no dollars on a known estimate basis', () => {
  const t = T.layerSavingsFrom({ layers: { template_select: row({ tokens_spent: 400 }) } }).layers[0];
  assert.strictEqual(t.net, 2700);
  assert.strictEqual(t.dollars, null, 'the gateway values avoided tokens only; a net figure would be overstated');
});

test('tagline: a head row and a tail row are two bases, so the layer is mixed and prints no dollars', () => {
  const t = T.layerSavingsFrom({ layers: { template_select: row({ bases: ['est_chars_div4_cache_read', 'est_chars_div4_fresh'] }) } }).layers[0];
  assert.strictEqual(t.basis, null);
  assert.strictEqual(t.dollars, null);
});

test('dashboard: template_select is a row with its own label, "about", and a dollar value', () => {
  const p = panel();
  const n = p.lsNormalize({ events: { layers: { template_select: row() } } });
  const r = n.rows[0];
  assert.deepStrictEqual([r.name, r.basis, r.estimate, r.dollars], ['template_select', 'characters/4 estimate, cache-read rate', true, 0.09]);
  const html = p.lsHtml(n, false, false);
  assert.match(html, /about 3\.1k/i);
  assert.match(html, /about \$0\.09/);
  assert.match(html, /characters\/4 estimate, cache-read rate/);
  assert.match(html, /characters\/4 estimate<\/b> is a size in characters divided by four/, 'the info text explains the basis');
});

// ---- the code-text layers' basis --------------------------------------------------------

const CODE_BASIS = 'chars_over_3.5_no_tokenizer';
const CODE_LABEL = 'characters/3.5 estimate, fresh input rate';
const codeRow = (over) => row(Object.assign({ bases: [CODE_BASIS] }, over));

test('the basis code_layer.py writes has a row in the table', () => {
  const found = ledgerBases(fs.readFileSync(path.join(APP, 'code_layer.py'), 'utf8'));
  assert.ok(found.length >= 1, 'the scan found no basis in code_layer.py, so it proved nothing');
  assert.deepStrictEqual(found.filter((b) => !Object.prototype.hasOwnProperty.call(T.LAYER_BASES, b)), []);
});

test('tagline: a code layer prints its dollars, labelled as a characters/3.5 estimate', () => {
  const ls = T.layerSavingsFrom({ layers: { set_norm: codeRow() } });
  assert.deepStrictEqual([ls.layers[0].basis, ls.layers[0].estimate, ls.layers[0].dollars], [CODE_LABEL, true, 0.09]);
  assert.match(T.layerSentence(ls, 'plain'),
    /set_norm about 3\.1K tokens \(characters\/3\.5 estimate, fresh input rate, about \$0\.09\)\.$/);
});

test('dashboard: a code layer row shows its dollars and the characters/3.5 label', () => {
  const p = panel();
  const n = p.lsNormalize({ events: { layers: { set_norm: codeRow() } } });
  const r = n.rows[0];
  assert.deepStrictEqual([r.basis, r.estimate, r.dollars], [CODE_LABEL, true, 0.09]);
  const html = p.lsHtml(n, false, false);
  assert.match(html, /about \$0\.09/);
  assert.match(html, /characters\/3\.5 estimate<\/b> is the same with 3\.5 characters a token/);
});

test('both clients: spent tokens, unpriced events, a mixed or an unknown basis still print no dollars', () => {
  const cases = {
    spent: codeRow({ tokens_spent: 400 }),
    unpriced: codeRow({ events_unpriced: 1 }),
    mixed: codeRow({ bases: [CODE_BASIS, 'net_cache_estimate'] }),
    unknown: codeRow({ bases: ['chars_over_3.5_no_tokenizer_shadow'] }),
  };
  const p = panel();
  for (const [why, r] of Object.entries(cases)) {
    assert.strictEqual(T.layerSavingsFrom({ layers: { set_norm: r } }).layers[0].dollars, null, `tagline: ${why}`);
    assert.strictEqual(p.lsNormalize({ events: { layers: { set_norm: r } } }).rows[0].dollars, null, `dashboard: ${why}`);
  }
});

// ---- 3. output tokens are named ---------------------------------------------------------

test('tagline: a basis with unit "output" says output tokens, in a gain and in a loss, and nothing else changes', () => {
  T.LAYER_BASES.synthetic_output_basis = { label: 'synthetic estimate', estimate: true, unit: 'output' };
  try {
    const win = T.layerSentence(T.layerSavingsFrom({ layers: { structured_output: row({ bases: ['synthetic_output_basis'], dollars_avoided: 0.05 }) } }), 'plain');
    assert.match(win, /structured_output about 3\.1K output tokens \(synthetic estimate, about \$0\.05\)\.$/);
    const loss = T.layerSentence(T.layerSavingsFrom({ layers: { structured_output: row({ bases: ['synthetic_output_basis'], tokens_avoided: 0, tokens_spent: 1200 }) } }), 'plain');
    assert.match(loss, /structured_output cost about 1\.2K more output tokens than it saved \(synthetic estimate\)\.$/);
  } finally {
    delete T.LAYER_BASES.synthetic_output_basis;
  }
  const plain = T.layerSentence(T.layerSavingsFrom({ layers: { template_select: row() } }), 'plain');
  assert.ok(!/output/.test(plain), 'control: an input-token layer never says output');
});

test('dashboard: a basis with unit "output" says output tokens in the cell and on hover', () => {
  const table = '{ synthetic_output_basis: { label: "synthetic estimate", estimate: true, unit: "output" } }';
  const p = panel(table);
  const n = p.lsNormalize({ events: { layers: { structured_output: row({ bases: ['synthetic_output_basis'] }) } } });
  assert.strictEqual(n.rows[0].unit, 'output');
  const html = p.lsHtml(n, false, false);
  assert.match(html, />about 3\.1k output</i);
  assert.match(html, /title="3\.1k output tokens avoided, 0 spent"/i);
  const q = panel();
  const plain = tbody(q.lsHtml(q.lsNormalize({ events: { layers: { template_select: row() } } }), false, false));
  assert.ok(plain.length > 0 && !/output/.test(plain), 'control: an input-token layer row never says output');
});
