'use strict';
// client.js against the fake account service (a contract-faithful strict server) and against hostile ones.

const test = require('node:test');
const assert = require('node:assert');
const http = require('http');
const client = require('../src/account/client');
const { createFakeAccountServer, CONTRACT, s256, rand } = require('./helpers/fake-account-server');

const VERIFIER = 'dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk';

async function withServer(fn, opts) {
  const s = await createFakeAccountServer(opts).start();
  try { return await fn(s); } finally { await s.stop(); }
}
// Put a code in the server as if the browser had issued it, and return a ready exchange input.
function issue(s, extra) {
  const code = rand(32);
  const redirectUri = 'http://127.0.0.1:53124/callback';
  s.codes.set(code, { client: 'cheaper-cli', redirect: redirectUri, challenge: s256(VERIFIER) });
  return Object.assign({ base: s.base, code, verifier: VERIFIER, redirectUri, deviceId: null, platform: 'darwin' }, extra || {});
}
// A one-off hostile server: whatever `respond(req,res)` does.
function rogue(respond) {
  return new Promise((resolve) => {
    const hits = [];
    const srv = http.createServer((req, res) => { hits.push(req.url); respond(req, res); });
    srv.listen(0, '127.0.0.1', () => resolve({ base: 'http://127.0.0.1:' + srv.address().port, hits, stop: () => new Promise((r) => { srv.close(() => r()); if (srv.closeAllConnections) srv.closeAllConnections(); }) }));
  });
}

test('exchangeCode: success returns token, account and device; the request has exactly the contract keys', async () => {
  await withServer(async (s) => {
    const r = await client.exchangeCode(issue(s));
    assert.strictEqual(r.ok, true, JSON.stringify(r));
    assert.match(r.token, /^chd_[A-Za-z0-9_-]{43}$/);
    assert.deepStrictEqual(r.account, { id: s.account.id, email: 'tester@example.com', emailVerified: false });
    assert.match(r.device.id, /^dev_[A-Za-z0-9_-]{8,64}$/);
    const req = s.reqs('/api/v1/token')[0];
    assert.deepStrictEqual(Object.keys(req.json).sort(), ['client_id', 'code', 'code_verifier', 'device', 'grant_type', 'redirect_uri']);
    assert.strictEqual(req.json.client_id, 'cheaper-cli');
    assert.strictEqual(req.json.grant_type, 'authorization_code');
    assert.deepStrictEqual(req.json.device, { platform: 'darwin' }, 'first sign-in: no id, no label, no hostname');
    assert.strictEqual(req.query, '', 'no query string on the token request');
    assert.strictEqual(req.headers.origin, undefined, 'a native route is never called with an Origin');
    assert.strictEqual(req.headers.cookie, undefined);
    assert.strictEqual(req.headers.authorization, undefined);
    assert.match(req.headers['content-type'], /^application\/json/);
  });
});

test('exchangeCode: re-auth presents the stored non-secret device id, and the server re-uses that device row', async () => {
  await withServer(async (s) => {
    const first = await client.exchangeCode(issue(s));
    const second = await client.exchangeCode(issue(s, { deviceId: first.device.id }));
    assert.strictEqual(second.ok, true);
    assert.strictEqual(second.device.id, first.device.id, 'same install, same device row');
    assert.deepStrictEqual(s.reqs('/api/v1/token')[1].json.device, { id: first.device.id, platform: 'darwin' });
    // A malformed stored id is not sent (the strict server would answer bad_request).
    const third = await client.exchangeCode(issue(s, { deviceId: 'not-a-device-id' }));
    assert.strictEqual(third.ok, true);
    assert.deepStrictEqual(s.reqs('/api/v1/token')[2].json.device, { platform: 'darwin' });
  });
});

test('exchangeCode: a platform outside the contract enum is sent as "other"', async () => {
  await withServer(async (s) => {
    const r = await client.exchangeCode(issue(s, { platform: 'aix' }));
    assert.strictEqual(r.ok, true);
    assert.strictEqual(s.reqs('/api/v1/token')[0].json.device.platform, 'other');
  });
});

test('exchangeCode: extra response fields (plan, entitlements, anything) are IGNORED and never surface (errata A1)', async () => {
  await withServer(async (s) => {
    s.hooks.tokenResponse = (b) => Object.assign({}, b, { plan: 'saver', entitlements: ['x'], tier: 'pro', surprise: { a: 1 },
      account: Object.assign({}, b.account, { plan: 'saver', nickname: 'zed' }), device: Object.assign({}, b.device, { extra: true }) });
    const r = await client.exchangeCode(issue(s));
    assert.strictEqual(r.ok, true);
    assert.deepStrictEqual(Object.keys(r).sort(), ['account', 'device', 'ok', 'token']);
    assert.deepStrictEqual(Object.keys(r.account).sort(), ['emailVerified', 'email', 'id'].sort());
    assert.ok(!JSON.stringify(r).match(/saver|entitlements|surprise|nickname/), 'an extra field leaked: ' + JSON.stringify(r));
  });
});

test('exchangeCode: a reply the CLI cannot use is a failure, and a plausible stray token is handed back for revocation', async () => {
  await withServer(async (s) => {
    const cases = {
      'no access_token': (b) => { const x = Object.assign({}, b); delete x.access_token; return x; },
      'token wrong shape': (b) => Object.assign({}, b, { access_token: 'chd_short' }),
      'token wrong prefix': (b) => Object.assign({}, b, { access_token: 'cht_' + b.access_token.slice(4) }),
      'email_verified a string': (b) => Object.assign({}, b, { account: Object.assign({}, b.account, { email_verified: 'yes' }) }),
      'empty email': (b) => Object.assign({}, b, { account: Object.assign({}, b.account, { email: '' }) }),
      'no account': (b) => { const x = Object.assign({}, b); delete x.account; return x; },
      'device id wrong': (b) => Object.assign({}, b, { device: { id: 'nope' } }),
      'ok false': (b) => Object.assign({}, b, { ok: false }),
    };
    for (const [why, fn] of Object.entries(cases)) {
      s.hooks.tokenResponse = fn;
      const r = await client.exchangeCode(issue(s));
      assert.strictEqual(r.ok, false, why);
      assert.ok(r.message && !/chd_|undefined|\[object/.test(r.message), why + ': ' + r.message);
      if (why === 'email_verified a string' || why === 'device id wrong' || why === 'no account') {
        assert.match(r.strayToken || '', /^chd_[A-Za-z0-9_-]{43}$/, why + ': the usable-looking token must be returned for revocation');
      }
      if (why === 'token wrong shape' || why === 'no access_token') assert.ok(!r.strayToken, why);
    }
  });
});

test('every contract error code on /token maps to the contract\'s fixed sentence', async () => {
  await withServer(async (s) => {
    const codes = Object.keys(CONTRACT.errors);
    assert.ok(codes.length >= 20);
    for (const code of codes) {
      s.hooks.failTokenWith = { code };
      const r = await client.exchangeCode(issue(s));
      assert.strictEqual(r.ok, false, code);
      assert.strictEqual(r.code, code);
      assert.strictEqual(r.message, CONTRACT.errors[code].message, code);
    }
  });
});

test('a server message is never echoed: only OUR sentence for the CODE reaches the user', async () => {
  const bad = await rogue((req, res) => {
    res.writeHead(400, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ ok: false, error: { code: 'invalid_grant', message: 'SERVER-SAYS: <script>alert(1)</script> chd_leaked stack at /srv/app.js:1' } }));
  });
  try {
    const r = await client.exchangeCode({ base: bad.base, code: rand(32), verifier: VERIFIER, redirectUri: 'http://127.0.0.1:53124/callback', platform: 'linux' });
    assert.strictEqual(r.message, 'The sign-in request expired. Start again.');
    assert.ok(!/SERVER-SAYS|script|leaked|srv/.test(r.message));
  } finally { await bad.stop(); }
  // An UNKNOWN code gets the generic unavailable sentence, not the server's code or text.
  const odd = await rogue((req, res) => { res.writeHead(500, { 'Content-Type': 'application/json' }); res.end(JSON.stringify({ ok: false, error: { code: 'database_exploded', message: 'SELECT * FROM accounts' } })); });
  try {
    const r = await client.exchangeCode({ base: odd.base, code: rand(32), verifier: VERIFIER, redirectUri: 'http://127.0.0.1:53124/callback', platform: 'linux' });
    assert.strictEqual(r.message, 'The account service is not available.');
    assert.strictEqual(r.code, 'unavailable');
  } finally { await odd.stop(); }
});

test('rate_limited shows the wait only for a sane integer retry_after', async () => {
  assert.strictEqual(client.messageFor('rate_limited', 30), 'Too many attempts. Try again in 30 seconds.');
  for (const ra of [undefined, null, 0, -5, 86401, 1.5, NaN, '30', '5; rm -rf /']) {
    assert.strictEqual(client.messageFor('rate_limited', ra), 'Too many attempts. Try again later.', String(ra));
  }
});

test('non-JSON, HTML and empty replies are "does not understand", never a crash or a leak', async () => {
  for (const [status, ctype, body] of [[500, 'text/html', '<html>boom <b>chd_x</b></html>'], [200, 'text/plain', 'OK'], [204, 'text/plain', ''], [502, 'application/json', '{not json']]) {
    const r0 = await rogue((req, res) => { res.writeHead(status, { 'Content-Type': ctype }); res.end(body); });
    try {
      const r = await client.exchangeCode({ base: r0.base, code: rand(32), verifier: VERIFIER, redirectUri: 'http://127.0.0.1:53124/callback', platform: 'linux' });
      assert.strictEqual(r.ok, false, status + ctype);
      assert.strictEqual(r.message, client.UNDERSTAND_MESSAGE);
      assert.ok(!/boom|chd_x/.test(r.message));
    } finally { await r0.stop(); }
  }
});

test('a redirect is NEVER followed (the target sees no request)', async () => {
  const target = await rogue((req, res) => { res.writeHead(200); res.end('{}'); });
  const hop = await rogue((req, res) => { res.writeHead(307, { Location: target.base + '/steal' }); res.end(); });
  try {
    const r = await client.exchangeCode({ base: hop.base, code: rand(32), verifier: VERIFIER, redirectUri: 'http://127.0.0.1:53124/callback', platform: 'linux' });
    assert.strictEqual(r.ok, false);
    assert.deepStrictEqual(target.hits, [], 'the redirect target was contacted');
    assert.strictEqual(hop.hits.length, 1);
    const m = await client.me({ base: hop.base, token: 'chd_' + 'A'.repeat(43) });
    assert.strictEqual(m.ok, false);
    assert.deepStrictEqual(target.hits, []);
  } finally { await target.stop(); await hop.stop(); }
});

test('timeouts and network failures are customer-safe and carry no token', async () => {
  await withServer(async (s) => {
    s.hooks.delayMs = 400;
    const t0 = Date.now();
    const r = await client.exchangeCode(Object.assign(issue(s), { timeoutMs: 120 }));
    assert.strictEqual(r.ok, false); assert.strictEqual(r.kind, 'timeout'); assert.strictEqual(r.message, client.NETWORK_MESSAGE);
    assert.ok(Date.now() - t0 < 350, 'the timeout fired on time, not at the server\'s pace');
  });
  const dead = await rogue(() => {}); const base = dead.base; await dead.stop();
  const r = await client.me({ base, token: 'chd_' + 'B'.repeat(43) });
  // A refused loopback connection is `network` at once on macOS and Linux; Windows can take a second or two to refuse it, so
  // a short timeout there reads `timeout`. Either way: not ok, and the same customer-safe sentence.
  assert.deepStrictEqual([r.ok, r.message], [false, client.NETWORK_MESSAGE]);
  assert.ok(['network', 'timeout'].includes(r.kind), r.kind);
  const rv = await client.revoke({ base, token: 'chd_' + 'B'.repeat(43), timeoutMs: 500 });
  assert.strictEqual(rv.ok, false);
  assert.ok(['network', 'timeout'].includes(rv.kind), rv.kind);
});

test('a reply larger than the cap is refused, not buffered', async () => {
  const acct = '{"id":"acc_1","email":"a@example.com","email_verified":true}';
  const mk = (pad) => (req, res) => { res.writeHead(200, { 'Content-Type': 'application/json' }); res.end('{"ok":true,"account":' + acct + ',"pad":"' + 'x'.repeat(pad) + '"}'); };
  // Positive control: a normal-sized reply with a valid account is accepted, so only the SIZE can make the big one fail.
  const small = await rogue(mk(10));
  try { assert.strictEqual((await client.me({ base: small.base, token: 'chd_' + 'C'.repeat(43) })).ok, true); } finally { await small.stop(); }
  const big = await rogue(mk(200000));
  try {
    const r = await client.me({ base: big.base, token: 'chd_' + 'C'.repeat(43) });
    assert.strictEqual(r.ok, false);
    assert.strictEqual(r.kind, 'toolarge');
  } finally { await big.stop(); }
});

test('me: ok returns the account (extra fields ignored); a revoked or unknown token is `unauthorized`', async () => {
  await withServer(async (s) => {
    const x = await client.exchangeCode(issue(s));
    s.hooks.meResponse = (b) => Object.assign({}, b, { plan: 'saver', entitlements: ['e'] });
    const m = await client.me({ base: s.base, token: x.token });
    assert.strictEqual(m.ok, true);
    assert.ok(!JSON.stringify(m).match(/saver|entitlements/));
    assert.strictEqual(s.reqs('/api/v1/me')[0].headers.authorization, 'Bearer ' + x.token);
    assert.strictEqual(s.reqs('/api/v1/me')[0].query, '', 'the token never travels in a query string');
    const bad = await client.me({ base: s.base, token: 'chd_' + 'D'.repeat(43) });
    assert.strictEqual(bad.ok, false); assert.strictEqual(bad.code, 'unauthorized'); assert.strictEqual(bad.message, 'Sign in to continue.');
  });
});

test('revoke: ok, idempotent (a second revoke and an unknown token both count as done), and a 5xx is a failure', async () => {
  await withServer(async (s) => {
    const x = await client.exchangeCode(issue(s));
    assert.deepStrictEqual(await client.revoke({ base: s.base, token: x.token }), { ok: true });
    const again = await client.revoke({ base: s.base, token: x.token });
    assert.deepStrictEqual([again.ok, again.already], [true, true], 'unauthorized on revoke means already gone');
    assert.strictEqual(s.tokens.get(x.token).revoked, true);
    const m = await client.me({ base: s.base, token: x.token });
    assert.strictEqual(m.code, 'unauthorized', 'a revoked token no longer works');
  });
  const down = await rogue((req, res) => { res.writeHead(503, { 'Content-Type': 'application/json' }); res.end(JSON.stringify({ ok: false, error: { code: 'unavailable', message: 'x' } })); });
  try {
    const r = await client.revoke({ base: down.base, token: 'chd_' + 'E'.repeat(43) });
    assert.strictEqual(r.ok, false);
  } finally { await down.stop(); }
});

test('the fake server is strict, so the client tests above mean something: a label in the device block is refused', async () => {
  await withServer(async (s) => {
    const raw = await new Promise((resolve) => {
      const body = JSON.stringify({ grant_type: 'authorization_code', code: 'A'.repeat(43), code_verifier: VERIFIER, client_id: 'cheaper-cli',
        redirect_uri: 'http://127.0.0.1:53124/callback', device: { platform: 'darwin', label: 'Fortune\'s MacBook' } });
      const r = http.request({ host: '127.0.0.1', port: s.port, path: '/api/v1/token', method: 'POST', headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(body) } },
        (res) => { const ch = []; res.on('data', (d) => ch.push(d)); res.on('end', () => resolve({ status: res.statusCode, json: JSON.parse(Buffer.concat(ch).toString()) })); });
      r.end(body);
    });
    assert.strictEqual(raw.status, 400); assert.strictEqual(raw.json.error.code, 'bad_request');
  });
});
