'use strict';

const assert = require('node:assert');
const crypto = require('crypto');
const test = require('node:test');

const sig = require('../src/catalog_sig');
const { signEnvelope } = require('../scripts/catalog/sign');
const fixtures = require('./fixtures/catalog/sig/cases.json');

const run = (c) => sig.verifyEnvelope(Buffer.from(c.envelope, 'utf8'), { keys: fixtures.keys, revoked: c.revoked });

test('every shared signature case gets its code', () => {
  assert.ok(fixtures.cases.length >= 25);
  for (const c of fixtures.cases) {
    const got = run(c);
    assert.strictEqual(got.ok, !!c.ok, c.name + ': ' + got.code);
    if (!c.ok) { assert.strictEqual(got.code, c.code, c.name); continue; }
    assert.deepStrictEqual(got.signers, c.signers, c.name);
    const ended = sig.endedKeys(JSON.parse(got.payload).revokes, got.signers);
    assert.deepStrictEqual(ended.ended, c.ended || [], c.name);
    assert.deepStrictEqual(ended.ignored, c.ignored || [], c.name);
  }
});

test('an envelope nested 100,000 deep and one over 2 MB are refused', () => {
  const deep = '['.repeat(100000) + ']'.repeat(100000);
  assert.strictEqual(sig.verifyEnvelope(Buffer.from(deep), { keys: fixtures.keys }).code, 'bad_envelope');
  assert.strictEqual(sig.verifyEnvelope(Buffer.alloc(sig.MAX_BYTES + 1, 32), { keys: fixtures.keys }).code, 'too_large');
});

test('the built-in key set is empty until the owner makes keys, and the environment adds none', () => {
  assert.deepStrictEqual(Object.keys(sig.PUBLIC_KEYS), []);
  const good = fixtures.cases.find((c) => c.name === 'good');
  assert.strictEqual(sig.verifyEnvelope(Buffer.from(good.envelope)).code, 'unknown_key');
});

test('sign.js writes an envelope the reader accepts, and refuses another key size', () => {
  const { publicKey, privateKey } = crypto.generateKeyPairSync('rsa', { modulusLength: 3072 });
  const pem = privateKey.export({ type: 'pkcs8', format: 'pem' });
  const payload = Buffer.from('{"test_only":true}\n');
  const got = sig.verifyEnvelope(Buffer.from(signEnvelope(payload, [{ kid: 'cheaper-catalog-1', privateKey: pem }])),
    { keys: { 'cheaper-catalog-1': publicKey.export({ format: 'jwk' }).n } });
  assert.ok(got.ok, got.code);
  assert.deepStrictEqual(got.payload, payload);
  const small = crypto.generateKeyPairSync('rsa', { modulusLength: 2048 }).privateKey.export({ type: 'pkcs8', format: 'pem' });
  assert.throws(() => signEnvelope(payload, [{ kid: 'k', privateKey: small }]), /3072/);
});
