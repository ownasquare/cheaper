'use strict';
// The brand runtime must fail OPEN: a page table calls these helpers per row, so a throw would
// blank the table. Also the honest-label rules, the registry schema rule, built-in keys such as
// "constructor", the forced-colors specificity, and one fixture row landing in one harness on
// every surface.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const core = require('../assets/gateway/app/brand_core.js');
const wire = () => JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'assets', 'gateway', 'app', 'brand_registry.json'), 'utf8'));
const ROWS = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'brand', 'harness_rows.json'), 'utf8'));

const HOSTILE = [undefined, null, 0, -1, NaN, Infinity, 12345, true, false, '', ' ', 'x'.repeat(10240), '\u0000\u202e\ud800', [], [null], {}, { a: 1 },
  { toString() { throw new Error('boom'); } }, { harness_id: 7, source: {}, requested: 5, served: [], requested_effort: {}, delta_usd: 'abc', layer_tokens_avoided: 'x', status: {} },
  { harness_id: 'constructor', source: '__proto__', requested_effort: 'toString' }, () => 1, Symbol('s')];

function everyFunctionOf(c) {
  return Object.keys(c).filter((k) => typeof c[k] === 'function');
}

for (const state of ['with a registry', 'with no registry']) {
  test(`every public function answers a safe value for hostile input ${state}`, () => {
    if (state === 'with a registry') core.init(wire()); else core.init(null);
    const names = everyFunctionOf(core).filter((n) => n !== 'init');
    assert.ok(names.length >= 20, `inspected ${names.length} functions`);
    let calls = 0;
    for (const n of names) {
      for (const a of HOSTILE) {
        for (const b of [undefined, a, { surface: 'web' }, 'web']) {
          let out;
          assert.doesNotThrow(() => { out = core[n](a, b); calls += 1; }, `${n}(${String(typeof a)}) must not throw`);
          if (n === 'chip' || n === 'chipWithLabel') assert.equal(typeof out, 'string', `${n} returns markup`);
          if (n === 'describe') for (const f of ['harness', 'model', 'reasoning', 'reasoningCompact', 'saved', 'sentence']) assert.equal(typeof out[f], 'string', `describe.${f}`);
          if (n === 'contextSentence') assert.equal(typeof out, 'string');
        }
      }
    }
    assert.ok(calls > 1000, `ran ${calls} calls`);
    core.init(wire());
  });
}

test('a calibrated control: an unguarded helper WOULD throw on the same input', () => {
  const bare = (r) => r.harness_id; // what the helpers did before the guard
  assert.throws(() => bare(null));
  assert.equal(core.harnessCell(null), core.copy().unknown);
});

test('built-in keys find nothing: constructor, __proto__, toString, hasOwnProperty', () => {
  core.init(wire());
  for (const k of ['constructor', '__proto__', 'toString', 'hasOwnProperty', 'valueOf']) {
    for (const space of ['harness', 'provider']) {
      const e = core[space](k);
      assert.equal(e.known, false, `${space}(${k}) is unknown`);
      assert.equal(e.key, null);
      assert.equal(typeof e.label, 'string');
    }
    assert.equal(core.harnessByKey(k), null, `harnessByKey(${k})`);
    assert.equal(core.providerByKey(k), null, `providerByKey(${k})`);
    assert.equal(core.classifySource(k).key, null, `classifySource(${k})`);
    assert.equal(core.harnessOfRow({ harness: k, source: k }).entity.known, false);
  }
});

test('a registry this runtime does not know is refused, and the helpers then answer neutral', () => {
  for (const bad of [{ ...wire(), schema: 2 }, { ...wire(), schema: undefined }, { ...wire(), copy: undefined }, { ...wire(), efforts: undefined }, { ...wire(), harnesses: {} }, null, 'x', 7]) {
    assert.equal(core.init(bad), false);
    assert.equal(core.ready(), false);
    assert.equal(core.harness('codex').known, false, 'nothing is guessed without a registry');
    assert.equal(core.chip(core.harness('codex')).includes('bm unk'), true);
  }
  assert.equal(core.init(wire()), true);
  assert.equal(core.harness('codex').known, true);
});

test('while the data is bucketed, "high" is shown as "high or above", never as plain high', () => {
  core.init(wire());
  const S = core.copy();
  assert.equal(core.reasoningCell({ requested_effort: 'high' }, true), `${S.highBucket} (${S.requestedWord})`);
  assert.equal(core.reasoningCell({ requested_effort: 'high' }, false), S.highBucket);
  assert.equal(core.compactReasoning({ requested_effort: 'high' }), S.highBucketShort);
  assert.equal(core.reasoningCell({ requested_effort: 'medium' }, true), `medium (${S.requestedWord})`);
  assert.match(core.mixCell({ levels: { high: 5 } }), new RegExp(S.highBucket));
  assert.match(core.contextSentence('Codex', { levels: { high: 5 } }), /high or above/);
  // the fold is the gateway's: a request for max or xhigh arrives as high today
  assert.equal(core.level('max').key, 'high');
  assert.equal(core.level('xhigh').key, 'high');
});

test('once the raw level is recorded the fold is off and every level keeps its own name', () => {
  const reg = wire();
  reg.capabilities.effortRaw = true;
  core.init(reg);
  const S = core.copy();
  assert.equal(core.level('max').key, 'max');
  assert.equal(core.level('xhigh').key, 'xhigh');
  assert.equal(core.reasoningCell({ requested_effort: 'high' }, true), `high (${S.requestedWord})`);
  assert.equal(core.reasoningCell({ requested_effort: 'max' }, true), `max (${S.requestedWord})`);
  assert.equal(core.compactReasoning({ requested_effort: 'high' }), 'high');
  core.init(wire());
});

test('the registry never claims an applied level it does not record', () => {
  const reg = wire();
  assert.equal(reg.capabilities.effortServed, false);
  assert.equal(reg.copy.appliedNotRecorded, 'applied level not recorded');
  assert.ok(!('notAppliedByCheaper' in reg.copy), 'the "not applied by Cheaper" claim is not in the registry');
});

test('anti-gravity, anti gravity and Google Antigravity are Antigravity; annotations are not aliases', () => {
  core.init(wire());
  for (const s of ['anti-gravity', 'Anti Gravity', 'ANTIGRAVITY', 'Google Antigravity']) assert.equal(core.harness(s).key, 'antigravity', s);
  for (const h of wire().harnesses) for (const a of h.aliases || []) assert.match(a, /^[A-Za-z0-9][A-Za-z0-9 ._-]*$/, `${h.key}: alias "${a}" is a plain name`);
});

// ---- the forced-colors rule must out-rank every theme layer ----------------------------------
function specificity(sel) {
  let a = 0; let b = 0; let c = 0;
  const s = sel.replace(/\[[^\]]*\]/g, () => { b += 1; return ''; });
  const pseudo = s.match(/:{1,2}[a-zA-Z-]+(\([^)]*\))?/g) || [];
  for (const p of pseudo) {
    if (p.startsWith('::')) { c += 1; continue; }
    const name = p.slice(1).replace(/\(.*$/, '');
    if (name === 'not') { const inner = (p.match(/\(([^)]*)\)/) || [])[1] || ''; const sp = specificity(inner); a += sp[0]; b += sp[1]; c += sp[2]; } else b += 1;
  }
  const rest = s.replace(/:{1,2}[a-zA-Z-]+(\([^)]*\))?/g, '');
  a += (rest.match(/#[\w-]+/g) || []).length;
  b += (rest.match(/\.[\w-]+/g) || []).length;
  c += (rest.replace(/[#.][\w-]+/g, ' ').match(/(^|[\s>+~])[a-zA-Z][\w-]*/g) || []).length;
  return [a, b, c];
}
function rules(css, inForced) {
  const out = [];
  let i = 0;
  while (i < css.length) {
    const open = css.indexOf('{', i);
    if (open < 0) break;
    const head = css.slice(i, open).trim();
    let depth = 1; let j = open + 1;
    while (j < css.length && depth) { if (css[j] === '{') depth += 1; else if (css[j] === '}') depth -= 1; j += 1; }
    const body = css.slice(open + 1, j - 1);
    if (head.startsWith('@')) out.push(...rules(body, inForced || /forced-colors/.test(head)));
    else for (const sel of head.split(',')) out.push({ sel: sel.trim(), forced: inForced, body });
    i = j;
  }
  return out;
}
const cmp = (x, y) => (x[0] - y[0]) || (x[1] - y[1]) || (x[2] - y[2]);

for (const profile of ['dashboard', 'report', 'web']) {
  test(`${profile}: the forced-colors selector has higher specificity than every other .bm rule`, () => {
    core.init(wire());
    const rs = rules(core.css(profile), false).filter((r) => /\.bm/.test(r.sel));
    const forced = rs.filter((r) => r.forced);
    const other = rs.filter((r) => !r.forced && !/print/.test(r.sel));
    assert.ok(forced.length >= 2 && other.length >= 5, `inspected ${forced.length} forced and ${other.length} other rules`);
    const lowestForced = forced.map((r) => specificity(r.sel)).sort(cmp)[0];
    for (const r of other) assert.ok(cmp(lowestForced, specificity(r.sel)) > 0, `${r.sel} (${specificity(r.sel)}) must lose to forced-colors (${lowestForced})`);
    assert.match(core.css(profile), /forced-colors: active\)\{:root:root/);
  });
}

test('a calibrated control: the plain .bm forced-colors selector loses to a theme layer', () => {
  const theme = specificity(':root[data-theme="light"] .bm:not(.unk)');
  assert.ok(cmp(specificity('.bm'), theme) < 0);
});

// ---- one row, one harness, on every surface -------------------------------------------------
test('the dashboard chip resolves every fixture row to the key all surfaces agree on', () => {
  core.init(wire());
  assert.ok(ROWS.cases.length >= 8, `inspected ${ROWS.cases.length} rows`);
  for (const c of ROWS.cases) {
    const got = core.harnessOfRow({ harness: c.harness, source: c.source });
    assert.equal(got.entity.known ? got.entity.key : null, c.key, JSON.stringify(c));
  }
});
