'use strict';
// The account service client: https.request (http only for a loopback test base), no global fetch (Node 16 has
// none), no redirects followed, a hard timeout, a body-size cap. It validates ONLY the fields the CLI uses and
// IGNORES extra fields (forward compatible; the Worker's own tests are the strict side, errata A1).
//
// What it never does: log or return a token inside an error, echo a server-provided message (every customer-facing
// sentence below is OUR fixed text keyed by the server's error CODE), send an Origin or Cookie header, or follow a
// redirect to another host.

const http = require('http');
const https = require('https');
const { RX, CLIENT_ID, REQUEST_TIMEOUT_MS, platformEnum } = require('./config');

// Customer-safe sentences, one per contract error code. cli/test/account-contract.test.js fails if this table drifts
// from `errors` in the vendored contract or misses a code.
const MESSAGES = {
  bad_request: 'The request was not valid.',
  invalid_email: 'Enter a valid email address.',
  weak_password: 'Choose a longer password.',
  email_taken: 'An account with this email already exists. Log in or reset your password.',
  invalid_credentials: 'The email or password is not right.',
  unauthorized: 'Sign in to continue.',
  forbidden_origin: 'This request is not allowed from here.',
  forbidden_scope: 'This action needs you to sign in on the web.',
  email_unverified: 'Confirm your email address first.',
  turnstile_required: 'Complete the check and try again.',
  not_found: 'Not found.',
  method_not_allowed: 'Method not allowed.',
  payload_too_large: 'The request is too large.',
  unsupported_media_type: 'Send JSON.',
  invalid_grant: 'The sign-in request expired. Start again.',
  invalid_client: 'This app is not recognised.',
  invalid_redirect: 'The return address is not allowed.',
  invalid_token: 'This link has expired or was already used.',
  schema_rejected: 'This data was not accepted.',
  rate_limited: 'Too many attempts. Try again later.',
  mail_unavailable: 'Email is not available right now.',
  unavailable: 'The account service is not available.',
};
const NETWORK_MESSAGE = 'Could not reach the account service.';
const UNDERSTAND_MESSAGE = 'The account service sent a reply Cheaper does not understand.';

const MAX_BODY = 64 * 1024;

function messageFor(code, retryAfter) {
  const base = Object.prototype.hasOwnProperty.call(MESSAGES, code) ? MESSAGES[code] : MESSAGES.unavailable;
  if (code === 'rate_limited' && Number.isInteger(retryAfter) && retryAfter > 0 && retryAfter <= 86400) {
    return `Too many attempts. Try again in ${retryAfter} seconds.`;
  }
  return base;
}

// One request. Resolves {status, json} or {error:'timeout'|'network'|'toolarge'}. Never rejects.
function request(opts) {
  const { base, method, path, token, body, timeoutMs } = opts;
  return new Promise((resolve) => {
    let u;
    try { u = new URL(base + path); } catch (e) { return resolve({ error: 'network' }); }
    const lib = u.protocol === 'https:' ? https : http;
    const payload = body === undefined ? null : Buffer.from(JSON.stringify(body), 'utf8');
    const headers = { Accept: 'application/json', 'User-Agent': 'cheaper-cli' };
    if (payload) { headers['Content-Type'] = 'application/json'; headers['Content-Length'] = payload.length; }
    if (token) headers.Authorization = 'Bearer ' + token;
    let settled = false;
    const finish = (v) => { if (!settled) { settled = true; clearTimeout(timer); resolve(v); } };
    const req = lib.request({
      protocol: u.protocol, hostname: u.hostname, port: u.port || undefined, path: u.pathname + u.search,
      method, headers, agent: false,
    }, (res) => {
      const chunks = [];
      let size = 0;
      res.on('data', (d) => {
        size += d.length;
        if (size > MAX_BODY) { req.destroy(); finish({ error: 'toolarge' }); return; }
        chunks.push(d);
      });
      res.on('end', () => {
        let json = null;
        try { json = JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch (e) { json = null; }
        // A redirect is never followed: it is simply "not what we expected".
        finish({ status: res.statusCode, json, retryAfter: parseInt(res.headers['retry-after'], 10) });
      });
      res.on('error', () => finish({ error: 'network' }));
    });
    const timer = setTimeout(() => { req.destroy(); finish({ error: 'timeout' }); }, timeoutMs || REQUEST_TIMEOUT_MS);
    req.on('error', () => finish({ error: 'network' }));
    if (payload) req.write(payload);
    req.end();
  });
}

function failure(res) {
  if (res.error) return { ok: false, kind: res.error, code: null, message: NETWORK_MESSAGE };
  const e = res.json && res.json.ok === false && res.json.error;
  const code = e && typeof e.code === 'string' ? e.code : null;
  if (code) {
    let ra = res.json.retry_after;
    if (!Number.isInteger(ra)) ra = res.retryAfter;
    return { ok: false, kind: 'server', code: Object.prototype.hasOwnProperty.call(MESSAGES, code) ? code : 'unavailable',
      status: res.status, message: messageFor(code, ra) };
  }
  return { ok: false, kind: 'server', code: 'unavailable', status: res.status, message: UNDERSTAND_MESSAGE };
}

function pickAccount(a) {
  if (!a || typeof a !== 'object') return null;
  if (typeof a.id !== 'string' || a.id.length < 1 || a.id.length > 80) return null;
  if (typeof a.email !== 'string' || a.email.length < 1 || a.email.length > 254) return null;
  if (typeof a.email_verified !== 'boolean') return null;
  return { id: a.id, email: a.email, emailVerified: a.email_verified };
}

function pickDevice(d) {
  if (!d || typeof d !== 'object' || typeof d.id !== 'string' || !RX.deviceId.test(d.id)) return null;
  return { id: d.id };
}

// POST /api/v1/token. `deviceId` is the stored, non-secret dev_ id (or null). The client sends NO label and NO
// hostname: device keys are exactly `id` (optional) and `platform` (errata A4).
async function exchangeCode(o) {
  const device = { platform: platformEnum(o.platform) };
  if (o.deviceId && RX.deviceId.test(o.deviceId)) device.id = o.deviceId;
  const res = await request({
    base: o.base, method: 'POST', path: '/api/v1/token', timeoutMs: o.timeoutMs,
    body: { grant_type: 'authorization_code', code: o.code, code_verifier: o.verifier, client_id: CLIENT_ID,
      redirect_uri: o.redirectUri, device },
  });
  if (res.error || res.status !== 200 || !res.json || res.json.ok !== true) return failure(res);
  const j = res.json;
  const token = typeof j.access_token === 'string' && RX.deviceToken.test(j.access_token) ? j.access_token : null;
  const account = pickAccount(j.account);
  const dev = pickDevice(j.device);
  if (!token || !account || !dev) {
    // The reply is not usable. If it carried something that looks like a token, give it back (best effort).
    return { ok: false, kind: 'shape', code: null, message: UNDERSTAND_MESSAGE, strayToken: token };
  }
  return { ok: true, token, account, device: dev };
}

// GET /api/v1/me.
async function me(o) {
  const res = await request({ base: o.base, method: 'GET', path: '/api/v1/me', token: o.token, timeoutMs: o.timeoutMs });
  if (res.error || res.status !== 200 || !res.json || res.json.ok !== true) return failure(res);
  const account = pickAccount(res.json.account);
  if (!account) return { ok: false, kind: 'shape', code: null, message: UNDERSTAND_MESSAGE };
  return { ok: true, account, device: pickDevice(res.json.device) };
}

// POST /api/v1/revoke. Idempotent: `unauthorized` means "already gone" and counts as success.
async function revoke(o) {
  const res = await request({ base: o.base, method: 'POST', path: '/api/v1/revoke', token: o.token,
    body: {}, timeoutMs: o.timeoutMs });
  if (res.error) return { ok: false, kind: res.error, message: NETWORK_MESSAGE };
  if (res.status === 200 && res.json && res.json.ok === true) return { ok: true };
  if (res.status === 401 && res.json && res.json.error && res.json.error.code === 'unauthorized') return { ok: true, already: true };
  return { ok: false, kind: 'server', message: failure(res).message };
}

module.exports = { MESSAGES, NETWORK_MESSAGE, UNDERSTAND_MESSAGE, messageFor, request, exchangeCode, me, revoke };
