#!/usr/bin/env node
'use strict';

// Kept outside cli/test: `node --test test/` runs every .js there, and this rewrites a tracked file.
// Writes cli/test/fixtures/catalog/sig/cases.json: TEST ONLY signature cases for cli/src/catalog_sig.js and app/catalog_sig.py.
// The two test key pairs exist only in this process's memory; only their public halves are written.
// No private key is ever stored, and these keys are not trusted by any shipped reader.

const crypto = require('crypto');
const fs = require('fs');
const path = require('path');
const { signEnvelope } = require('./sign');

const PAD = crypto.constants.RSA_NO_PADDING;
const KID1 = 'cheaper-catalog-1';
const KID2 = 'cheaper-catalog-2';
const pair = () => crypto.generateKeyPairSync('rsa', { modulusLength: 3072, publicExponent: 65537 });
const one = pair();
const two = pair();
const jwkN = (p) => p.publicKey.export({ format: 'jwk' }).n;
const pem = (p) => p.privateKey.export({ type: 'pkcs8', format: 'pem' });
const signer = (kid, p) => ({ kid, privateKey: pem(p) });
const PREFIX = Buffer.from('3031300d060960864801650304020105000420', 'hex');
const rawSign = (p, block) => crypto.privateDecrypt({ key: p.privateKey, padding: PAD }, block);

const body = (extra) => Buffer.from(JSON.stringify(Object.assign({ test_only: true, revision: 2026122401 }, extra)));
const good = signEnvelope(body(), [signer(KID1, one)]);
const env = JSON.parse(good);
const edit = (fn) => { const e = JSON.parse(good); fn(e); return JSON.stringify(e); };
const flip = (b64, index) => { const b = Buffer.from(b64, 'base64'); b[index] ^= 1; return b.toString('base64'); };
const info = Buffer.concat([PREFIX, crypto.createHash('sha256').update(body()).digest()]);
const blockOf = (ffCount, tail) => Buffer.concat([Buffer.from([0, 1]), Buffer.alloc(ffCount, 0xff), Buffer.from([0]), ...tail]);
const forged = (block) => edit((e) => { e.signatures[0].sig = rawSign(one, block).toString('base64'); });
const fill = (used) => Buffer.alloc(384 - used, 0x11);

// signature + modulus still fits 384 bytes only for some signatures, so vary the payload until one does.
function plusModulus() {
  const modulus = BigInt('0x' + Buffer.from(jwkN(one), 'base64url').toString('hex'));
  for (let i = 0; ; i++) {
    const e = JSON.parse(signEnvelope(body({ salt: i }), [signer(KID1, one)]));
    const sum = BigInt('0x' + Buffer.from(e.signatures[0].sig, 'base64').toString('hex')) + modulus;
    if (sum < 1n << 3072n) {
      e.signatures[0].sig = Buffer.from(sum.toString(16).padStart(768, '0'), 'hex').toString('base64');
      return JSON.stringify(e);
    }
  }
}

const cases = [
  { name: 'good', envelope: good, ok: true, signers: [KID1] },
  { name: 'one bit changed in the payload', envelope: edit((e) => { e.payload = flip(e.payload, 5); }), code: 'bad_signature' },
  { name: 'one bit changed in the signature', envelope: edit((e) => { e.signatures[0].sig = flip(env.signatures[0].sig, 100); }), code: 'bad_signature' },
  { name: 'one bit changed in the key id', envelope: edit((e) => { e.signatures[0].kid = 'cheaper-catalog-3'; }), code: 'unknown_key' },
  { name: 'short padding', envelope: forged(blockOf(8, [info, fill(11 + info.length)])), code: 'bad_signature' },
  { name: 'extra bytes after the hash', envelope: forged(blockOf(384 - 3 - info.length - 8, [info, Buffer.alloc(8, 0x11)])), code: 'bad_signature' },
  { name: 'extra bytes before the hash', envelope: forged(blockOf(8, [fill(11 + info.length), info])), code: 'bad_signature' },
  { name: 'wrong algorithm name', envelope: edit((e) => { e.signatures[0].alg = 'none'; }), code: 'bad_envelope' },
  { name: 'empty list of signatures', envelope: edit((e) => { e.signatures = []; }), code: 'bad_envelope' },
  { name: 'five signatures', envelope: edit((e) => { e.signatures = Array(5).fill(e.signatures[0]); }), code: 'bad_envelope' },
  { name: 'four signatures, three unknown', envelope: edit((e) => { e.signatures = [...[1, 2, 3].map((i) => Object.assign({}, e.signatures[0], { kid: 'x' + i })), e.signatures[0]]; }), ok: true, signers: [KID1] },
  { name: 'signature plus the modulus', envelope: plusModulus(), code: 'bad_signature' },
  { name: 'signature one byte short', envelope: edit((e) => { e.signatures[0].sig = Buffer.from(e.signatures[0].sig, 'base64').subarray(1).toString('base64'); }), code: 'bad_signature' },
  { name: 'base64 with a line break', envelope: edit((e) => { e.payload = e.payload.slice(0, 8) + '\n' + e.payload.slice(8); }), code: 'bad_envelope' },
  { name: 'base64 with a trailing line break', envelope: edit((e) => { e.payload += '\n'; }), code: 'bad_envelope' },
  { name: 'base64 with a stray character', envelope: edit((e) => { e.payload = e.payload.slice(0, 8) + '!' + e.payload.slice(8); }), code: 'bad_envelope' },
  { name: 'base64 in the URL form', envelope: edit((e) => { e.signatures[0].sig = e.signatures[0].sig.replace(/\+/g, '-').replace(/\//g, '_'); }), code: 'bad_envelope' },
  { name: 'base64 without padding', envelope: edit((e) => { e.payload = Buffer.from(body({ a: 1 })).toString('base64').replace(/=*$/, '').replace(/(.{4})*/, '$&'); if (e.payload.length % 4 === 0) e.payload = e.payload.slice(0, -1); }), code: 'bad_envelope' },
  { name: 'envelope version true', envelope: edit((e) => { e.envelope = true; }), code: 'bad_envelope' },
  { name: 'envelope with NaN', envelope: good.trim().replace(/\}$/, ',"x":NaN}'), code: 'bad_envelope' },
  { name: 'envelope with a byte order mark', envelope: '﻿' + good, code: 'bad_envelope' },
  { name: 'an extra integer of 5,000 digits', envelope: good.trim().replace(/\}$/, ',"x":' + '9'.repeat(5000) + '}'), ok: true, signers: [KID1] },
  { name: 'nested 1,000 deep in an extra field', envelope: good.trim().replace(/\}$/, ',"x":' + '['.repeat(1000) + ']'.repeat(1000) + '}'), code: 'bad_envelope' },
  { name: 'nested 20 deep in an extra field', envelope: good.trim().replace(/\}$/, ',"x":' + '['.repeat(19) + ']'.repeat(19) + '}'), ok: true, signers: [KID1] },
  { name: 'nested 21 deep in an extra field', envelope: good.trim().replace(/\}$/, ',"x":' + '['.repeat(20) + ']'.repeat(20) + '}'), code: 'bad_envelope' },
  { name: 'brackets inside a string are not nesting', envelope: good.trim().replace(/\}$/, ',"x":"' + '['.repeat(50) + '\\""}'), ok: true, signers: [KID1] },
  { name: 'not JSON', envelope: '{', code: 'bad_envelope' },
  { name: 'key 2 alone is accepted', envelope: signEnvelope(body(), [signer(KID2, two)]), ok: true, signers: [KID2] },
  { name: 'ended key 1 is refused', envelope: good, revoked: [KID1], code: 'revoked_key' },
  { name: 'ended key 1 beside key 2', envelope: signEnvelope(body(), [signer(KID1, one), signer(KID2, two)]), revoked: [KID1], ok: true, signers: [KID2] },
  { name: 'key 2 ends key 1', envelope: signEnvelope(body({ revokes: [KID1] }), [signer(KID2, two)]), ok: true, signers: [KID2], ended: [KID1] },
  { name: 'key 1 cannot end itself', envelope: signEnvelope(body({ revokes: [KID1] }), [signer(KID1, one)]), ok: true, signers: [KID1], ended: [], ignored: [KID1] },
  { name: 'key 1 cannot end key 2', envelope: signEnvelope(body({ revokes: [KID2] }), [signer(KID1, one)]), ok: true, signers: [KID1], ended: [], ignored: [KID2] },
];

fs.writeFileSync(path.join(__dirname, '..', '..', 'test', 'fixtures', 'catalog', 'sig', 'cases.json'), JSON.stringify({
  _comment: 'TEST ONLY. Written by cli/scripts/catalog/make-sig-cases.js; the private halves were never stored. No shipped reader trusts these keys.',
  keys: { [KID1]: jwkN(one), [KID2]: jwkN(two) }, cases,
}, null, 1) + '\n');
console.log(cases.length + ' cases');
