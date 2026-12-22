'use strict';
// G4 (JS half): the shared resolver against the pinned fixture table. The Python twin runs the
// SAME file in cli/assets/gateway/tests/test_brand_parity.py, so a drift in either language
// goes red on its own side.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const core = require('../assets/gateway/app/brand_core.js');
const WIRE = path.join(__dirname, '..', 'assets', 'gateway', 'app', 'brand_registry.json');
const FIX = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'brand', 'resolve.json'), 'utf8'));
const wire = () => JSON.parse(fs.readFileSync(WIRE, 'utf8'));

test('fixture floors: the table has at least 60 cases so an emptied file cannot pass', () => {
  const n = FIX.norm.length + FIX.classify.length + FIX.harness.length + FIX.provider.length + FIX.verified.classify.length;
  assert.ok(n >= 60, `only ${n} cases`);
});

test('norm', () => {
  for (const c of FIX.norm) assert.equal(core.norm(c.in), c.out, JSON.stringify(c.in));
  const long = FIX.norm.find((c) => typeof c.in === 'string' && c.in.length > 64 && /^x+$/.test(c.in));
  assert.equal(core.norm(long.in).length, 64);
});

test('classifySource with the committed registry (no verified UA token, so no user agent classifies)', () => {
  assert.ok(core.init(wire()));
  for (const c of FIX.classify) {
    const r = core.classifySource(c.in);
    assert.deepEqual({ key: r.key, basis: r.basis, sub: r.sub }, { key: c.key, basis: c.basis, sub: c.sub }, JSON.stringify(c.in));
  }
});

test('harness() and provider() resolve names, labels and aliases and never invent a brand', () => {
  assert.ok(core.init(wire()));
  for (const c of FIX.harness) {
    const e = core.harness(c.in);
    assert.equal(e.key, c.key, JSON.stringify(c.in));
    assert.equal(e.known, c.key !== null);
  }
  for (const c of FIX.provider) assert.equal(core.provider(c.in).key, c.key, JSON.stringify(c.in));
});

test('a verified token classifies by exact first-token equality, and only then', () => {
  const reg = wire();
  const h = reg.harnesses.find((x) => x.key === FIX.verified.harness);
  h.match = { ua: [{ token: FIX.verified.token, verified: true }] };
  assert.ok(core.init(reg));
  for (const c of FIX.verified.classify) {
    const r = core.classifySource(c.in);
    assert.deepEqual({ key: r.key, basis: r.basis, sub: r.sub }, { key: c.key, basis: c.basis, sub: c.sub }, JSON.stringify(c.in));
  }
});

test('an unverified token never reaches the wire registry, so it cannot classify', () => {
  const reg = wire();
  for (const h of reg.harnesses) for (const u of (h.match && h.match.ua) || []) assert.equal(u.verified, true);
});

test('init refuses a registry it cannot trust and the resolvers then answer unknown', () => {
  assert.equal(core.init(null), false);
  assert.equal(core.init({ schema: 2 }), false);
  assert.equal(core.ready(), false);
  assert.equal(core.harness('codex').known, false);
  assert.deepEqual(core.classifySource('codex'), { key: null, basis: null, sub: false });
  assert.ok(core.init(wire()));
});

test('harnessOfRow prefers the transcript field and treats "" and "unknown" as empty', () => {
  assert.ok(core.init(wire()));
  assert.equal(core.harnessOfRow({ harness: 'codex', source: 'cursor' }).entity.key, 'codex');
  assert.equal(core.harnessOfRow({ harness: 'codex', source: 'cursor' }).basis, 'transcript');
  assert.equal(core.harnessOfRow({ harness: 'unknown', source: 'cursor' }).entity.key, 'cursor');
  assert.equal(core.harnessOfRow({ harness: '', source: 'cursor (openai)' }).basis, 'reported');
  const u = core.harnessOfRow({ harness: '', source: 'curl/8.4.0' });
  assert.equal(u.entity.known, false);
  assert.equal(u.basis, null);
});
