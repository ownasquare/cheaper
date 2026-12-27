'use strict';
// G8: the dashboard's brand cells, EXECUTED (the page's own helper functions are lifted and run
// against the real registry) plus the page-level invariants other tests and tools depend on.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const APP = path.join(__dirname, '..', 'assets', 'gateway', 'app');
const core = require(path.join(APP, 'brand_core.js'));
const wire = () => JSON.parse(fs.readFileSync(path.join(APP, 'brand_registry.json'), 'utf8'));
const DASH = fs.readFileSync(path.join(APP, 'dashboard.html'), 'utf8');
const REPORT = fs.readFileSync(path.join(APP, 'report.html'), 'utf8');

function fnSource(js, name) {
  const i = js.indexOf('function ' + name + '(');
  assert.ok(i >= 0, `dashboard.html no longer declares function ${name}`);
  assert.equal(js.indexOf('function ' + name + '(', i + 1), -1, `function ${name} is declared twice`);
  // The same brace count html.test.js's fnSource uses: these bodies hold balanced braces only
  // (a quote-aware scan would trip on the regex literal in esc()).
  let depth = 0;
  for (let j = js.indexOf('{', i); j < js.length; j++) {
    if (js[j] === '{') depth++;
    else if (js[j] === '}' && --depth === 0) return js.slice(i, j + 1);
  }
  assert.fail(`could not close function ${name}`);
}
function lift(BR) {
  const names = ['esc', 'truncate', 'harnessCell', 'harnessChipFor', 'providerChip', 'reasoningCell'];
  return new Function('BR', names.map((n) => fnSource(DASH, n)).join('\n') + '\nreturn { ' + names.join(', ') + ' };')(BR);
}
core.init(wire());
const A = lift(core);

test('a recognised source is a chip plus the registry label; the raw string stays in the title', () => {
  const h = A.harnessCell('cursor (openai)', null, '', 16);
  assert.match(h, /data-bm="harness:cursor"/);
  assert.match(h, /<span class="bm-l">Cursor<\/span>/);
});

test('an unrecognised source is a neutral dashed tile with its first letter and its raw text, never a brand', () => {
  const h = A.harnessCell('curl/8.4.0', null, '', 16);
  assert.match(h, /class="bm unk"/);
  assert.match(h, /data-m="C"/);
  assert.match(h, /<span class="bm-l">curl\/8\.4\.0<\/span>/);
  assert.ok(!/--bm-h/.test(h));
});

test('the gateway\'s own `brand` object wins, and a sub-agent says so', () => {
  const h = A.harnessCell('claude-cli subagent', { harness: { key: 'claude-code', basis: 'reported', sub: true } }, '', 30);
  assert.match(h, /data-bm="harness:claude-code"/);
  assert.match(h, /Claude Code \(sub-agent\)/);
  const unknown = A.harnessCell('claude-cli', { harness: { key: null, basis: null, sub: false } }, '', 16);
  assert.match(unknown, /class="bm unk"/, 'a gateway that could not classify it is not second-guessed into a brand');
});

test('gateway strings are escaped in every cell', () => {
  const evil = '<img src=x onerror=alert(1)>';
  for (const html of [A.harnessCell(evil, null, '', 60), A.harnessChipFor(evil), A.reasoningCell({ effort: { requested: evil } })]) {
    assert.ok(!/<img/.test(html), html);
  }
  assert.match(A.harnessCell(evil, null, '', 60), /&lt;img/);
});

test('with no registry the cells are the plain text the page always showed', () => {
  const P = lift(null);
  assert.equal(P.harnessCell('cursor', null, '', 16), 'cursor');
  assert.equal(P.harnessCell('', null, '', 16), '—');
  assert.equal(P.harnessChipFor('codex'), '');
  assert.equal(P.providerChip('openai'), '');
  assert.match(P.reasoningCell({ effort: { requested: 'high' } }), /^<td class="muted">—<\/td>$/);
});

test('reasoning cells use the registry words: a word, none*, or not recorded, and never claim it was applied', () => {
  const td = (b) => A.reasoningCell(b);
  assert.match(td({ effort: { requested: 'high', served: null } }), /^<td title="high or above \(requested\) · The gateway keeps four buckets[^"]*· applied level not recorded">high\+<\/td>$/);
  assert.ok(!/not applied by Cheaper/.test(td({ effort: { requested: 'medium', served: null } })), 'the false claim is gone');
  assert.match(td({ effort: { requested: 'medium', served: null } }), /^<td title="medium \(requested\) · applied level not recorded">medium<\/td>$/);
  assert.match(td({ effort: { requested: 'none' } }), /title="none or not captured/);
  assert.match(td({ effort: { requested: 'none' } }), />none\*<\/td>$/);
  assert.match(td(undefined), />—<\/td>$/);
  assert.match(td(undefined), /title="not recorded/);
});

test('provider tiles are round and only for a registry provider key', () => {
  assert.match(A.providerChip('anthropic'), /class="bm p"/);
  assert.equal(A.providerChip(null), '');
  assert.equal(A.providerChip('nobody'), '');
});

test('the page keeps every column it had, in its old position, with Reasoning appended last', () => {
  const head = DASH.slice(DASH.indexOf('<table id="logsTable">'));
  const ths = [...head.slice(0, head.indexOf('</thead>')).matchAll(/<th[^>]*>([^<]*)<\/th>/g)].map((m) => m[1].replace(/&rarr;/g, '→').replace(/&Delta;/g, 'Δ').trim());
  assert.deepEqual(ths.slice(0, 11), ['When', 'Basis', 'Grain', 'Source', 'Baseline → Served', 'Decision', 'Tokens in / out', 'Baseline $', 'Actual $', 'Saved $', 'Why']);
  assert.equal(ths[11], 'Reasoning');
  assert.equal(ths.length, 12);
});

test('each page has exactly one brand data block and one runtime block to fill, and no stray placeholder name in prose', () => {
  for (const [name, html] of [['dashboard', DASH], ['report', REPORT]]) {
    assert.equal((html.match(/__BRAND_DATA__/g) || []).length, 1, `${name}: __BRAND_DATA__`);
    assert.equal((html.match(/__BRAND_LIB__/g) || []).length, 1, `${name}: __BRAND_LIB__`);
    assert.equal((html.match(/__CHART_LIB__/g) || []).length, 1, `${name}: __CHART_LIB__ (a second one would be expanded inside a comment)`);
    assert.match(html, /<script type="application\/json" id="brand-data">__BRAND_DATA__<\/script>/);
  }
});

test('the harness dimensions of the dashboard Reports and the printed report draw the tile beside the key', () => {
  assert.match(DASH, /reportsState\.dim === 'harness' \? harnessChipFor\(g\.key\)/);
  assert.match(REPORT, /dim === 'harness' \? harnessChipFor\(g\.key\)/);
  assert.match(REPORT, /BR\.css\('report'\)/);
  assert.match(DASH, /BR\.css\('dashboard'\)/);
});
