'use strict';

// The Node checker of the schema-2 model list (spec 006 T011) against the shared cases.

const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const test = require('node:test');

const doc = require('../src/catalog_doc');
const CASES = path.join(__dirname, 'fixtures', 'catalog', 'cases');
const expect = JSON.parse(fs.readFileSync(path.join(CASES, 'expect.json'), 'utf8'));
const bytes = (name) => fs.readFileSync(path.join(CASES, name));
const check = (name) => {
  const e = expect.documents[name];
  return doc.validate(bytes(name), e.previous ? bytes(e.previous) : null, e.now);
};
const calls = () => doc.validate(bytes('good-calls.json'), null, '2026-12-24').doc;

test('every document in the shared folder gets its verdict, code and rule', () => {
  const files = fs.readdirSync(CASES).filter((f) => f !== 'expect.json').sort();
  assert.deepStrictEqual(files, Object.keys(expect.documents).sort());
  assert.ok(files.filter((f) => !expect.documents[f].ok).length >= 30);
  assert.ok(files.filter((f) => expect.documents[f].ok).length >= 10);
  for (const name of files) {
    const e = expect.documents[name];
    const got = check(name);
    const seen = got.ok ? { ok: true, warnings: got.warnings } : { ok: false, code: got.code, rule: got.rule };
    const want = e.ok ? { ok: true, warnings: e.warnings } : { ok: false, code: e.code, rule: e.rule };
    assert.deepStrictEqual(seen, want, name);
  }
});

test('a document over 2 MB is refused', () => {
  assert.strictEqual(doc.validate(Buffer.alloc(doc.MAX_BYTES + 1, 32), null, '2026-12-24').code, 'too_large');
});

test('unknown words are dropped and the rest is used', () => {
  const m = check('good-unknown-words.json').doc.models[1];
  assert.deepStrictEqual(m.purpose.bestFor, ['general']);
  assert.strictEqual(m.access, undefined);
  assert.deepStrictEqual(Object.keys(m.capabilities), ['tools']);
  assert.deepStrictEqual(Object.keys(m.serviceTiers), ['batch']);
  assert.deepStrictEqual(m.speed, {});
  assert.deepStrictEqual(m.evidence.map((e) => e.field), ['price']);
});

test('every lifecycle case gets its state', () => {
  assert.ok(expect.lifecycle.length >= 20);
  for (const c of expect.lifecycle) assert.strictEqual(doc.lifecycleState(c.row, c.day), c.state, c.name + ' ' + c.day);
});

test('every stand-in case gets its answer', () => {
  assert.ok(expect.standins.length >= 8);
  for (const c of expect.standins) {
    const list = check(c.document).doc;
    assert.deepStrictEqual(doc.usableTargets(list, c.vendor, c.day, c.available), c.answer, c.name);
  }
});

function priced(c) {
  const got = doc.priceFor(calls(), c.call);
  if (c.reason) return assert.deepStrictEqual(got, { ok: false, reason: c.reason }, c.name);
  assert.strictEqual(got.ok, true, c.name + ': ' + got.reason);
  assert.ok(Math.abs(got.usd - c.usd) < 1e-9, c.name + ': ' + got.usd);
  assert.strictEqual(got.url, c.url, c.name);
}

test('the 14 calls of SC-009', () => {
  assert.strictEqual(expect.calls.length, 14);
  expect.calls.forEach(priced);
});

test('the further price rules', () => {
  assert.ok(expect.moreCalls.length >= 15);
  expect.moreCalls.forEach(priced);
});

test('a reseller call is priced from the sheet the caller read, and from nothing else', () => {
  const got = doc.priceFor(calls(), {
    id: 'openrouter:acme/x', day: '2026-12-24', inputTokens: 1000000, outputTokens: 0,
    seller: { in: 7, out: 9, url: 'https://example.com/r', read_at: '2026-12-24' },
  });
  assert.deepStrictEqual([got.usd, got.url], [7, 'https://example.com/r']);
});

test('partner ids and capabilities', () => {
  for (const id of ['anthropic.claude-x', 'global.anthropic.claude-x', 'us-gov.anthropic.claude-x', 'claude-x@20260101',
    'claude-x-v1:0']) assert.strictEqual(doc.partnerForm(id), true, id);
  for (const id of ['claude-x', 'claude-x-20260101', 'openai/gpt-x']) assert.strictEqual(doc.partnerForm(id), false, id);
  const list = check('good-every-block.json').doc;
  assert.strictEqual(doc.capability(list, 'acme-mid-2512', 'tokenFactor'), 1.3);
  assert.strictEqual(doc.capability(list, 'acme-big', 'tools'), null);
  assert.strictEqual(doc.capability(list, 'nobody', 'tools'), null);
});
