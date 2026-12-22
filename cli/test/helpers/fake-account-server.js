'use strict';
// A fake Cheaper account service for tests: plain node http, implementing the NATIVE half of the vendored contract
// (cli/test/fixtures/account-contract-v1.json) faithfully enough that the CLI's real client talks to it:
//   POST /api/v1/token   PKCE S256, one-time code (spent by ANY attempt, right or wrong), closed request schema,
//                        device keys exactly {id, platform}, server-minted device ids re-used per account
//   GET  /api/v1/me      bearer
//   POST /api/v1/revoke  bearer, idempotent
//   GET  /api/v1/health
// plus `approve(authorizeUrl)`, the FAKE BROWSER: it validates the authorize query against the contract, issues a
// code for the test account and performs the loopback callback GET exactly as the Connect page's redirect would.
//
// It is the strict side (unknown fields are refused); the CLI client is the lenient side. It records every request.
// It is a test double: no password is ever involved, and the tokens it mints are random per instance.

const http = require('http');
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const CONTRACT = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'fixtures', 'account-contract-v1.json'), 'utf8'));
const K = CONTRACT.constants;
const RX = {
  redirect: new RegExp(K.loopback_redirect_regex), state: new RegExp(K.state_regex), code: new RegExp(K.code_regex),
  verifier: new RegExp(K.code_verifier_regex), challenge: new RegExp(K.code_challenge_regex),
  token: new RegExp(K.device_token_regex), deviceId: new RegExp(K.device_id_regex),
};
const b64url = (b) => Buffer.from(b).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const rand = (n) => b64url(crypto.randomBytes(n));
const s256 = (v) => b64url(crypto.createHash('sha256').update(v, 'ascii').digest());

function createFakeAccountServer(opts) {
  const o = opts || {};
  const account = o.account || { id: 'acc_' + rand(9), email: 'tester@example.com', email_verified: false, created_at: '2026-12-21T00:00:00Z' };
  const requests = [];
  const codes = new Map();      // code -> {client, redirect, challenge}
  const tokens = new Map();     // token -> {deviceId, revoked}
  const devices = new Map();    // deviceId -> {client}
  const hooks = { tokenResponse: null, meResponse: null, failTokenWith: null, delayMs: 0 };
  let server;

  const err = (res, code, extra, status) => {
    const e = CONTRACT.errors[code];
    const body = Object.assign({ ok: false, error: { code, message: e.message } }, extra || {});
    send(res, status || e.status, body, extra && extra.retry_after ? { 'Retry-After': String(extra.retry_after) } : {});
  };
  const send = (res, status, body, headers) => {
    const s = JSON.stringify(body);
    res.writeHead(status, Object.assign({ 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(s) }, headers || {}));
    res.end(s);
  };
  const bearer = (req) => {
    const m = /^Bearer (\S+)$/.exec(req.headers.authorization || '');
    const t = m && RX.token.test(m[1]) ? m[1] : null;
    return t && tokens.has(t) && !tokens.get(t).revoked ? t : null;
  };
  const accountView = () => ({ id: account.id, email: account.email, email_verified: account.email_verified, created_at: account.created_at });

  function handle(req, res, raw) {
    const url = new URL(req.url, 'http://x');
    const rec = { method: req.method, path: url.pathname, query: url.search, headers: req.headers, body: raw, json: null };
    try { rec.json = raw ? JSON.parse(raw) : null; } catch (e) { rec.json = undefined; }
    requests.push(rec);
    // Native routes refuse ANY Origin header (contract native.rules).
    if (url.pathname.startsWith('/api/v1/') && url.pathname !== '/api/v1/health' && req.headers.origin !== undefined) return err(res, 'forbidden_origin');
    if (req.method === 'GET' && url.pathname === '/api/v1/health') return send(res, 200, { ok: true, name: 'cheaper-account', commit: 'fake', environment: 'test' });

    if (req.method === 'POST' && url.pathname === '/api/v1/token') {
      if (hooks.failTokenWith) return err(res, hooks.failTokenWith.code, hooks.failTokenWith.extra);
      if (!/^application\/json\b/.test(req.headers['content-type'] || '')) return err(res, 'unsupported_media_type');
      if (Buffer.byteLength(raw) > K.native_body_limit_bytes) return err(res, 'payload_too_large');
      const b = rec.json;
      if (!b || typeof b !== 'object' || Array.isArray(b)) return err(res, 'bad_request');
      const route = CONTRACT.native.routes.find((r) => r.id === 'token');
      const keys = Object.keys(b);
      if (keys.some((k) => !route.request_keys.includes(k)) || route.request_keys.filter((k) => !route.request_optional_keys.includes(k)).some((k) => !(k in b))) return err(res, 'bad_request');
      if (b.grant_type !== 'authorization_code' || typeof b.code !== 'string' || !RX.code.test(b.code)
        || typeof b.code_verifier !== 'string' || !RX.verifier.test(b.code_verifier)) return err(res, 'bad_request');
      if (!CONTRACT.clients.includes(b.client_id)) return err(res, 'invalid_client');
      const m = typeof b.redirect_uri === 'string' && RX.redirect.exec(b.redirect_uri);
      if (!m || Number(m[1]) < K.loopback_port_min || Number(m[1]) > K.loopback_port_max) return err(res, 'invalid_redirect');
      let dev = {};
      if (b.device !== undefined) {
        if (!b.device || typeof b.device !== 'object' || Array.isArray(b.device)) return err(res, 'bad_request');
        if (Object.keys(b.device).some((k) => !route.device_keys.includes(k))) return err(res, 'bad_request');   // a label or hostname is refused
        if (b.device.platform !== undefined && !route.platform_values.includes(b.device.platform)) return err(res, 'bad_request');
        if (b.device.id !== undefined && (typeof b.device.id !== 'string' || !RX.deviceId.test(b.device.id))) return err(res, 'bad_request');
        dev = b.device;
      }
      // The code is spent by ANY exchange attempt below this line (DELETE ... RETURNING).
      const row = codes.get(b.code); codes.delete(b.code);
      if (!row || row.client !== b.client_id || row.redirect !== b.redirect_uri || row.challenge !== s256(b.code_verifier)) return err(res, 'invalid_grant');
      const deviceId = dev.id && devices.has(dev.id) ? dev.id : 'dev_' + rand(9);
      devices.set(deviceId, { client: b.client_id });
      const token = 'chd_' + rand(32);
      tokens.set(token, { deviceId, revoked: false });
      const label = b.client_id === 'cheaper-cli' ? 'Cheaper CLI' : 'Cheaper Desktop';
      let body = { ok: true, token_type: 'Bearer', access_token: token, expires_in: K.device_expires_in_seconds, account: accountView(),
        device: { id: deviceId, label, client: b.client_id } };
      if (hooks.tokenResponse) body = hooks.tokenResponse(body);
      return send(res, 200, body);
    }
    if (req.method === 'GET' && url.pathname === '/api/v1/me') {
      const t = bearer(req);
      if (!t) return err(res, 'unauthorized');
      const d = tokens.get(t);
      let body = { ok: true, account: accountView(), device: { id: d.deviceId, label: 'Cheaper CLI', client: 'cheaper-cli', last_seen_at: '2026-12-21T00:00:00Z' } };
      if (hooks.meResponse) body = hooks.meResponse(body);
      return send(res, 200, body);
    }
    if (req.method === 'POST' && url.pathname === '/api/v1/revoke') {
      const t = bearer(req);
      if (!t) return err(res, 'unauthorized');
      tokens.get(t).revoked = true;
      return send(res, 200, { ok: true });
    }
    return err(res, 'not_found');
  }

  const api = {
    account, requests, hooks, codes, tokens, devices,
    start() {
      return new Promise((resolve) => {
        server = http.createServer((req, res) => {
          const chunks = [];
          req.on('data', (d) => chunks.push(d));
          req.on('end', () => {
            const go = () => handle(req, res, Buffer.concat(chunks).toString('utf8'));
            if (hooks.delayMs) setTimeout(go, hooks.delayMs); else go();
          });
        });
        server.listen(0, '127.0.0.1', () => { api.port = server.address().port; api.base = 'http://127.0.0.1:' + api.port; resolve(api); });
      });
    },
    stop() { return new Promise((r) => { if (!server) return r(); server.close(() => r()); if (server.closeAllConnections) server.closeAllConnections(); }); },
    // The fake browser: validate the authorize query against the contract, then do the loopback callback GET.
    // `deny` simulates Cancel. Resolves {status, body} of the loopback reply, or {invalid:[...]} when the query is wrong.
    async approve(authorizeUrl, o2) {
      const u = new URL(authorizeUrl);
      const q = u.searchParams;
      const bad = [];
      if (u.origin !== api.base || u.pathname !== '/authorize') bad.push('target');
      for (const k of q.keys()) if (!CONTRACT.browser.authorize_query_keys.includes(k)) bad.push('unknown key ' + k);
      if (q.get('response_type') !== 'code') bad.push('response_type');
      if (!CONTRACT.clients.includes(q.get('client_id'))) bad.push('client_id');
      if (!RX.redirect.test(q.get('redirect_uri') || '')) bad.push('redirect_uri');
      if (!RX.state.test(q.get('state') || '')) bad.push('state');
      if (!RX.challenge.test(q.get('code_challenge') || '') || q.get('code_challenge_method') !== 'S256') bad.push('challenge');
      if (q.has('platform') && !CONTRACT.browser.platform_values.includes(q.get('platform'))) bad.push('platform');
      if (q.has('screen_hint') && !CONTRACT.browser.screen_hint_values.includes(q.get('screen_hint'))) bad.push('screen_hint');
      if (bad.length) return { invalid: bad };
      const redirect = new URL(q.get('redirect_uri'));
      const cb = new URL(redirect.href);
      if (o2 && o2.deny) { cb.searchParams.set('error', 'access_denied'); cb.searchParams.set('state', o2.state || q.get('state')); }
      else {
        const code = rand(32);
        codes.set(code, { client: q.get('client_id'), redirect: q.get('redirect_uri'), challenge: q.get('code_challenge') });
        cb.searchParams.set('code', code); cb.searchParams.set('state', o2 && o2.state ? o2.state : q.get('state'));
      }
      return new Promise((resolve) => {
        const r = http.get({ host: '127.0.0.1', port: redirect.port, path: cb.pathname + cb.search, headers: { Host: '127.0.0.1:' + redirect.port } }, (res) => {
          const ch = []; res.on('data', (d) => ch.push(d)); res.on('end', () => resolve({ status: res.statusCode, body: Buffer.concat(ch).toString('utf8') }));
        });
        r.on('error', (e) => resolve({ error: e.code || 'error' }));
      });
    },
    reqs(pathname) { return requests.filter((r) => r.path === pathname); },
  };
  return api;
}

module.exports = { createFakeAccountServer, CONTRACT, s256, rand };
