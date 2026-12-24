'use strict';
// config.js and pkce.js: the base-URL gate (errata A3), the kill switch, and PKCE S256.

const test = require('node:test');
const assert = require('node:assert');
const cfg = require('../src/account/config');
const pkce = require('../src/account/pkce');

test('the packaged base is the empty string, so a shipped build is closed (design S10)', () => {
  assert.strictEqual(cfg.PACKAGED_BASE, '');
  assert.strictEqual(cfg.resolveBase({}), '');
  assert.strictEqual(cfg.resolveBase({ CHEAPER_ACCOUNT_BASE: '' }), '');
});

test('validateBase accepts exactly the production origin and a loopback http origin with a port', () => {
  for (const ok of ['https://account.cheaper.app', 'http://127.0.0.1:8787', 'http://localhost:3000', 'http://127.0.0.1:65535', 'http://127.0.0.1:1']) {
    assert.strictEqual(cfg.validateBase(ok), ok, ok);
  }
});

test('validateBase treats every hostile or sloppy base as EMPTY', () => {
  const hostile = [
    'https://account.cheaper.app.evil.test', 'https://x@account.cheaper.app', 'https://account.cheaper.app:444',
    'https://account.cheaper.app:443', 'https://account.cheaper.app/', 'https://account.cheaper.app/account',
    'https://account.cheaper.app?x=1', 'https://account.cheaper.app#x', 'http://account.cheaper.app',
    'HTTPS://ACCOUNT.CHEAPER.APP', ' https://account.cheaper.app', 'https://account.cheaper.app ', 'https://cheaper.app',
    'https://www.cheaper.app', 'https://evil.test', 'http://127.0.0.1', 'http://127.0.0.1:0', 'http://127.0.0.1:65536',
    'http://127.0.0.1:99999', 'http://127.0.0.1:080', 'http://localhost.evil.test:80', 'http://127.0.0.1.evil.test:80',
    'http://user@127.0.0.1:80', 'http://127.0.0.1:80/', 'http://[::1]:80', 'https://127.0.0.1:8787', 'ftp://127.0.0.1:21',
    'javascript:alert(1)', 'file:///etc/passwd', '//account.cheaper.app', undefined, null, 42, {},
  ];
  for (const h of hostile) assert.strictEqual(cfg.validateBase(h), '', 'must be treated as empty: ' + String(h));
});

test('resolveBase: a valid override wins, an INVALID override closes the account (no fall-back to the packaged value)', () => {
  assert.strictEqual(cfg.resolveBase({ CHEAPER_ACCOUNT_BASE: 'http://127.0.0.1:4321' }), 'http://127.0.0.1:4321');
  assert.strictEqual(cfg.resolveBase({ CHEAPER_ACCOUNT_BASE: 'https://account.cheaper.app' }), 'https://account.cheaper.app');
  assert.strictEqual(cfg.resolveBase({ CHEAPER_ACCOUNT_BASE: 'https://account.cheaper.app.evil.test' }), '');
  assert.strictEqual(cfg.resolveBase({ CHEAPER_ACCOUNT_BASE: 'https://x@account.cheaper.app' }), '');
});

test('CHEAPER_ACCOUNT=0 is a kill switch even with a good base', () => {
  assert.strictEqual(cfg.resolveBase({ CHEAPER_ACCOUNT: '0', CHEAPER_ACCOUNT_BASE: 'http://127.0.0.1:4321' }), '');
  assert.strictEqual(cfg.resolveBase({ CHEAPER_ACCOUNT: '1', CHEAPER_ACCOUNT_BASE: 'http://127.0.0.1:4321' }), 'http://127.0.0.1:4321');
});

test('platformEnum maps to the contract values', () => {
  assert.deepStrictEqual(['darwin', 'win32', 'linux', 'freebsd', 'aix'].map((p) => cfg.platformEnum(p)),
    ['darwin', 'win32', 'linux', 'other', 'other']);
});

test('PKCE: the RFC 7636 Appendix B pair, and a one-character change breaks it', () => {
  assert.strictEqual(pkce.challengeFor('dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk'), 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM');
  assert.notStrictEqual(pkce.challengeFor('dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXl'), 'E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM');
});

test('PKCE: generated material has the contract shapes and is fresh every time', () => {
  const seen = new Set();
  for (let i = 0; i < 20; i++) {
    const k = pkce.generate();
    assert.match(k.verifier, /^[A-Za-z0-9._~-]{43,128}$/);
    assert.match(k.challenge, /^[A-Za-z0-9_-]{43}$/);
    assert.match(k.state, cfg.RX.state);
    assert.strictEqual(pkce.challengeFor(k.verifier), k.challenge);
    assert.notStrictEqual(k.state, k.verifier);
    seen.add(k.verifier); seen.add(k.state);
  }
  assert.strictEqual(seen.size, 40, 'verifier or state repeated');
});

test('safeEqual is exact: equal strings pass, any difference or length change fails', () => {
  assert.strictEqual(pkce.safeEqual('abc', 'abc'), true);
  for (const [a, b] of [['abc', 'abd'], ['abc', 'abcd'], ['', 'a'], ['a', ''], ['abc', 'ABC']]) assert.strictEqual(pkce.safeEqual(a, b), false, a + '/' + b);
});
