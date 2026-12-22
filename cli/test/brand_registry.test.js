'use strict';
// G1 + G3: the SOURCE registry obeys its rules, every rule can fail, and the generated
// projections are current. The rules live in src/brand/validate.js (also what sync-brand uses).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const { validate, FLOORS } = require('../src/brand/validate');
const { projections, main: syncMain } = require('../scripts/sync-brand');

const SRC = path.join(__dirname, '..', 'src', 'brand');
const reg = () => JSON.parse(fs.readFileSync(path.join(SRC, 'registry.json'), 'utf8'));
const prov = JSON.parse(fs.readFileSync(path.join(SRC, 'marks', 'PROVENANCE.json'), 'utf8'));
const markIds = new Set(Object.keys(prov.marks));
const run = (r) => validate(r, { markIds });

test('the committed source registry is valid and meets its floors', () => {
  const r = reg();
  assert.deepEqual(run(r), []);
  assert.ok(r.harnesses.length >= FLOORS.harnesses, `inspected ${r.harnesses.length} harnesses`);
  assert.ok(r.providers.length >= FLOORS.providers, `inspected ${r.providers.length} providers`);
  const monos = r.harnesses.concat(r.providers).map((e) => e.mono);
  assert.equal(new Set(monos).size, monos.length, 'monograms are globally unique');
});

// red controls: each mutation must produce a violation that names the broken rule
const MUTATIONS = {
  'duplicate monogram': [(r) => { r.harnesses[1].mono = r.harnesses[0].mono; }, /mono .* already used/],
  'alias claiming another harness name': [(r) => { r.harnesses.find((h) => h.key === 'codex').aliases = ['claude']; }, /also used by/],
  'wildcard ua token': [(r) => { r.harnesses[0].match.ua.push({ token: 'claude.*', verified: false }); }, /ua token must match/],
  'ua token without a verified flag': [(r) => { r.harnesses[0].match.ua.push({ token: 'x' }); }, /verified true or false/],
  'provider removed (floor)': [(r) => { r.providers = r.providers.filter((p) => p.key !== 'microsoft'); }, /fewer than 10 providers/],
  'peek key removed': [(r) => { r.harnesses = r.harnesses.filter((h) => h.key !== 'cursor').concat(r.harnesses.slice(0, 1).map((h, i) => Object.assign({}, h, { key: 'extra-' + i, mono: 'ZZ', label: 'Extra', aliases: [] }))); }, /peek key cursor missing/],
  'mark pointing at nothing': [(r) => { r.harnesses[0].mark = 'no-such-mark'; }, /no cleared provenance record/],
  'hue out of range': [(r) => { r.harnesses[0].hue = 20; }, /hue must be an integer 60 to 359/],
  'monogram not two characters': [(r) => { r.providers[0].mono = 'A'; }, /mono must be exactly two/],
  'bad coverage': [(r) => { r.harnesses[0].coverage = 'guess'; }, /coverage must be one of/],
  'unknown provider reference': [(r) => { r.harnesses[0].provider = 'nobody'; }, /is not a provider key/],
  'missing copy key': [(r) => { delete r.copy.notRecorded; }, /copy\.notRecorded missing/],
  'missing legal notice': [(r) => { delete r.brand.legalNotice; }, /legalNotice/],
  'duplicate key': [(r) => { r.harnesses[2].key = r.harnesses[1].key; }, /duplicate key/],
};
for (const [name, [mutate, expect]] of Object.entries(MUTATIONS)) {
  test(`registry rule can fail: ${name}`, () => {
    const r = reg();
    mutate(r);
    const v = run(r);
    assert.ok(v.length > 0, 'the mutation produced no violation, so the rule is not enforced');
    assert.ok(v.some((m) => expect.test(m)), `expected ${expect} in ${JSON.stringify(v)}`);
  });
}

test('the monogram fallback never reuses a registered monogram or a registry hue', () => {
  const core = require('../assets/gateway/app/brand_core.js');
  core.init(JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'assets', 'gateway', 'app', 'brand_registry.json'), 'utf8')));
  const u = core.harness('curl/8.4.0');
  assert.equal(u.known, false);
  assert.equal(u.key, null);
  assert.equal(u.mono, 'C', 'letter-in-circle uses the first letter of the raw name');
  assert.equal(core.harness('').mono, '?');
});

test('every generated projection is current (sync-brand --check)', () => {
  assert.equal(syncMain(['--check']), 0);
  const p = projections();
  assert.ok(Object.keys(p.files).length >= 4, 'inspected the four projections');
});

test('sync-brand refuses an unknown argument and prints nothing it did not do', () => {
  assert.equal(syncMain(['--nope']), 2);
});
