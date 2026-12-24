'use strict';
// G5: the shared display contract (describe, mixes, the chat clause) against hand-derived
// goldens, plus chip escaping and the unknown-tile rules.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const core = require('../assets/gateway/app/brand_core.js');
const wire = () => JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'assets', 'gateway', 'app', 'brand_registry.json'), 'utf8'));
const G = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'brand', 'describe.golden.json'), 'utf8'));
core.init(wire());

test('describe() equals the goldens for every case (the same file the other surfaces assert)', () => {
  const keys = Object.keys(G.rows);
  assert.ok(keys.length >= 10, `inspected ${keys.length} golden rows`);
  for (const k of keys) {
    const d = core.describe(G.rows[k]);
    for (const [field, want] of Object.entries(G.expect[k])) assert.equal(d[field], want, `${k}.${field}`);
  }
});

test('aggregate reasoning mixes and the end-of-chat clause equal the goldens', () => {
  for (const [k, c] of Object.entries(G.mixes)) assert.equal(core.mixCell(c.in), c.out, k);
  for (const [k, c] of Object.entries(G.clauses)) assert.equal(core.contextSentence(c.label, c.mix), c.out, k);
});

test('the chat clause is one ASCII line with no dollar sign, whatever it is given', () => {
  for (const label of ['Claude Code', 'Codex', 'Cursor']) {
    const s = core.contextSentence(label, { levels: { high: 3 } });
    assert.ok(/^[\x20-\x7e]+$/.test(s) && !s.includes('$') && !s.includes('\n'), s);
  }
});

test('a copy edit changes the golden: the words come from the registry, not from the code', () => {
  const reg = wire();
  reg.copy.routedTo = 'Sent to';
  core.init(reg);
  assert.match(core.describe(G.rows['downgrade-p1']).sentence, /Sent to claude-haiku-5-5/);
  core.init(wire());
  assert.match(core.describe(G.rows['downgrade-p1']).sentence, /Routed to claude-haiku-5-5/);
});

test('chips: known entities get a tile with a monogram and a hue; labels are escaped', () => {
  const html = core.chip(core.harness('codex'), { surface: 'web' });
  assert.match(html, /^<span class="bm"/);
  assert.match(html, /data-bm="harness:codex"/);
  assert.match(html, /aria-hidden="true"/);
  const evil = core.chipWithLabel(core.harness('<img src=x onerror=alert(1)>'));
  assert.ok(!/<img/.test(evil), evil);
  assert.match(evil, /&lt;img/);
  const prov = core.chip(core.provider('anthropic'), { surface: 'web' });
  assert.match(prov, /class="bm p"/, 'a provider chip is round');
});

test('an unknown tool is a dashed round tile with its first letter, never a registered brand', () => {
  const html = core.chip(core.harness('curl/8.4.0'));
  assert.match(html, /class="bm unk"/);
  assert.match(html, /data-m="C"/);
  assert.ok(!/--bm-h/.test(html), 'an unknown tile carries no brand hue');
  assert.match(core.chip(core.harness('')), /data-m="\?"/);
});

test('marks: a tile draws a <use> only on a surface its mark is approved for', () => {
  const html = core.chip(core.harnessByKey('codex'), { surface: 'dashboard' });
  assert.match(html, /<svg viewBox="0 0 24 24" focusable="false"><use href="#bm-codex"\/><\/svg>/);
  assert.ok(!/data-m=/.test(html), 'the monogram text is not drawn beside a mark');
  const reg = wire();
  reg.marks.codex.s = ['web'];
  core.init(reg);
  assert.match(core.chip(core.harnessByKey('codex'), { surface: 'dashboard' }), /data-m="CX"/);
  assert.match(core.chip(core.harnessByKey('codex'), { surface: 'web' }), /<use href="#bm-codex"/);
  core.init(wire());
});

test('an entity with no mark (Pi, Aider) is a monogram tile on every surface', () => {
  for (const key of ['pi', 'aider', 'amazonq']) {
    const html = core.chip(core.harnessByKey(key), { surface: 'dashboard' });
    assert.match(html, /data-m="/, key);
    assert.ok(!/<use/.test(html), key);
  }
});

test('sprite(): built with DOM calls, a hostile path is dropped to the monogram', () => {
  const made = [];
  const mk = (tag) => { const el = { tag, attrs: {}, kids: [], setAttribute(k, v) { this.attrs[k] = v; }, appendChild(c) { this.kids.push(c); } }; made.push(el); return el; };
  const doc = { createElementNS: (ns, tag) => mk(tag) };
  const reg = wire();
  reg.marks.codex.d = ['M0 0h1v1z" onload="x()'];
  core.init(reg);
  const sp = core.sprite(doc, 'dashboard');
  assert.ok(sp, 'the other marks still build');
  assert.ok(!reg.marks.codex, 'the hostile mark was dropped');
  assert.ok(!made.some((el) => el.attrs.id === 'bm-codex'));
  assert.ok(made.filter((el) => el.tag === 'symbol').length >= 25, 'inspected the symbols');
  core.init(wire());
});

test('css(): every profile carries the three theme layers or the print rule it needs', () => {
  assert.match(core.css('dashboard'), /prefers-color-scheme: light/);
  assert.match(core.css('dashboard'), /data-theme="light"/);
  assert.match(core.css('report'), /@media print/);
  assert.match(core.css('web'), /html\[data-theme="dark"\]/);
  for (const p of ['dashboard', 'report', 'web']) assert.match(core.css(p), /forced-colors: active/, p);
});
