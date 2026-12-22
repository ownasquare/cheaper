'use strict';
// The CLI's side of the Cheaper account contract (cheaper-web docs/account/account-contract-v1.json).
//
// The contract is OWNED by cheaper-web (alignment board rule 3). This repo vendors a byte-identical copy and pins its
// sha256, so a change on either side fails a test instead of drifting. When cheaper-web changes the contract:
//   1. copy the new file over cli/test/fixtures/account-contract-v1.json,
//   2. update CONTRACT_SHA256 below in the same commit,
//   3. fix whatever the drift tests below then name.
// Pure file reads and requires: no network, no child process.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const FIXTURE = path.join(__dirname, 'fixtures', 'account-contract-v1.json');
const CONTRACT_SHA256 = '85e959c877dea518c9b11b5ef0a6952cb6a6872192879fb86996887d00ae7b7f';
const bytes = fs.readFileSync(FIXTURE);
const C = JSON.parse(bytes.toString('utf8'));

const cfg = require('../src/account/config');
const client = require('../src/account/client');
const { ENTRIES } = require('../src/account/help');

test('the vendored contract is byte-identical to the one cheaper-web published (sha256 pin)', () => {
  assert.strictEqual(crypto.createHash('sha256').update(bytes).digest('hex'), CONTRACT_SHA256,
    'the vendored contract changed: update CONTRACT_SHA256 and the drift tests below in the same commit');
  assert.strictEqual(C.contract, 'cheaper-account'); assert.strictEqual(C.version, 1);
  assert.ok(bytes.length > 5000, 'the fixture is truncated');
});

test('the contract carries no billing field anywhere the CLI reads (errata A1)', () => {
  const token = C.native.routes.find((r) => r.id === 'token');
  const me = C.native.routes.find((r) => r.id === 'me');
  for (const route of [token, me]) {
    for (const k of ['plan', 'entitlements', 'tier', 'price']) {
      assert.ok(!route.response_keys.includes(k), `${route.id} response lists ${k}`);
    }
  }
  assert.ok(!('plan' in C.constants) && !('entitlements' in C.constants));
  for (const k of ['tier', 'plan', 'entitlements', 'price', 'token', 'access_token']) assert.ok(C.bridge_view.never_present.includes(k), k);
  assert.ok(C.bridge_view.keys.includes('upgradeAvailable'));
});

test('drift: every customer-facing sentence the client prints is the contract\'s fixed sentence for that code', () => {
  const codes = Object.keys(C.errors);
  assert.ok(codes.length >= 20, 'the contract lost its error table');
  for (const code of codes) {
    assert.strictEqual(client.MESSAGES[code], C.errors[code].message, `client message for ${code} drifted from the contract`);
  }
  assert.deepStrictEqual(Object.keys(client.MESSAGES).sort(), codes.sort(), 'client and contract list different error codes');
});

test('drift: the constants the client enforces equal the contract\'s', () => {
  const K = C.constants;
  assert.strictEqual(cfg.RX.deviceToken.source, new RegExp(K.device_token_regex).source);
  assert.strictEqual(cfg.RX.deviceId.source, new RegExp(K.device_id_regex).source);
  assert.strictEqual(cfg.RX.code.source, new RegExp(K.code_regex).source);
  assert.strictEqual(cfg.RX.state.source, new RegExp(K.state_regex).source);
  assert.strictEqual(cfg.PRODUCTION_BASE, C.production_base);
  assert.ok(C.clients.includes(cfg.CLIENT_ID), 'cheaper-cli is not a registered client');
  assert.strictEqual(cfg.CLIENT_ID, 'cheaper-cli');
  const loop = new RegExp(K.loopback_redirect_regex);
  assert.ok(loop.test('http://127.0.0.1:53124/callback') && !loop.test('http://localhost:53124/callback'));
});

test('drift: the token request device keys are exactly id and platform, and the client builds no label or hostname', () => {
  const route = C.native.routes.find((r) => r.id === 'token');
  assert.deepStrictEqual(route.device_keys, ['id', 'platform']);
  assert.deepStrictEqual(Object.keys(C.examples.token_request.device).sort(), ['id', 'platform']);
  const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'account', 'client.js'), 'utf8');
  assert.ok(!/\blabel\s*:/.test(src), 'client.js builds a device label');
  assert.ok(!/os\.hostname|require\('os'\)/.test(src), 'client.js reads the hostname');
});

test('drift: the authorize query the CLI builds uses only keys the contract lists', () => {
  const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'account', 'index.js'), 'utf8');
  const block = /new URLSearchParams\(\{([\s\S]*?)\}\)/.exec(src);
  assert.ok(block, 'index.js no longer builds the authorize query with URLSearchParams');
  const keys = [...block[1].matchAll(/\b([a-z_]+):/g)].map((m) => m[1]);
  assert.ok(keys.length >= 7);
  for (const k of keys) assert.ok(C.browser.authorize_query_keys.includes(k), `authorize query key ${k} is not in the contract`);
  for (const k of ['response_type', 'client_id', 'redirect_uri', 'state', 'code_challenge', 'code_challenge_method']) assert.ok(keys.includes(k), `missing ${k}`);
});

test('the help entries describe commands, never a password or a token option', () => {
  const text = ENTRIES.join('\n');
  assert.ok(/login \[--no-browser\]/.test(text) && /logout/.test(text) && /whoami \[--verify\]/.test(text));
  assert.ok(!/--password|--email|--token|--pass\b/.test(text));
  for (const line of ENTRIES) assert.ok(/^ {4}\S/.test(line) || /^ {5,}\S/.test(line), 'help layout: ' + line);
});
