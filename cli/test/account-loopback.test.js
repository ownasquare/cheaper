'use strict';
// loopback.js: the one-shot 127.0.0.1 listener for the sign-in redirect. Real sockets on the loopback interface,
// nothing leaves the machine. Each test is a known-answer test with its negative control.

const test = require('node:test');
const assert = require('node:assert');
const http = require('http');
const loopback = require('../src/account/loopback');
const pkce = require('../src/account/pkce');

const CODE = 'A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8S9t0U1v';   // 43 characters, the contract's code shape

function get(port, pathAndQuery, o) {
  return new Promise((resolve) => {
    const r = http.request({ host: '127.0.0.1', port, path: pathAndQuery, method: (o && o.method) || 'GET',
      headers: Object.assign({ Host: '127.0.0.1:' + port }, (o && o.headers) || {}) }, (res) => {
      const ch = []; res.on('data', (d) => ch.push(d));
      res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, body: Buffer.concat(ch).toString('utf8') }));
    });
    r.on('error', (e) => resolve({ error: e.code }));
    r.end();
  });
}

async function fresh(extra) {
  const state = pkce.randomToken(32);
  const lb = await loopback.listen(Object.assign({ state, timeoutMs: 5000 }, extra || {}));
  return { lb, state };
}

test('binds 127.0.0.1 on an OS-chosen port, and the redirect uri has exactly the contract shape', async () => {
  const { lb } = await fresh();
  try {
    assert.ok(lb.port >= 1024 && lb.port <= 65535);
    assert.match(lb.redirectUri, /^http:\/\/127\.0\.0\.1:[1-9][0-9]{3,4}\/callback$/);
    assert.strictEqual(lb.redirectUri, `http://127.0.0.1:${lb.port}/callback`);
  } finally { lb.close(); }
});

test('the first valid callback wins: resolves with the code, replies with a static no-script page, and CLOSES the listener', async () => {
  const { lb, state } = await fresh();
  const r = await get(lb.port, `/callback?code=${CODE}&state=${state}`);
  assert.strictEqual(r.status, 200);
  assert.match(r.headers['content-type'], /text\/html/);
  assert.strictEqual(r.headers['referrer-policy'], 'no-referrer');
  assert.strictEqual(r.headers['cache-control'], 'no-store');
  assert.ok(!/<script/i.test(r.body), 'the reply page has no script');
  assert.ok(!r.body.includes(CODE) && !r.body.includes(state), 'the reply page does not echo the code or the state');
  assert.deepStrictEqual(await lb.result, { code: CODE });
  // A SECOND callback is refused at the socket: the listener is closed.
  await new Promise((r2) => setTimeout(r2, 50));
  const again = await get(lb.port, `/callback?code=${CODE}&state=${state}`);
  assert.strictEqual(again.error, 'ECONNREFUSED', 'the port must be closed after the first valid callback: ' + JSON.stringify(again));
});

test('a WRONG state is rejected (400) and the listener STAYS OPEN for the real callback', async () => {
  const { lb, state } = await fresh();
  try {
    const wrong = pkce.randomToken(32);
    assert.notStrictEqual(wrong, state);
    assert.strictEqual((await get(lb.port, `/callback?code=${CODE}&state=${wrong}`)).status, 400);
    assert.strictEqual((await get(lb.port, `/callback?code=${CODE}`)).status, 400, 'a missing state');
    assert.strictEqual((await get(lb.port, `/callback?code=${CODE}&state=short`)).status, 400, 'a malformed state');
    // The real one still works afterwards (positive control: the listener was not cancelled by the probes).
    assert.strictEqual((await get(lb.port, `/callback?code=${CODE}&state=${state}`)).status, 200);
    assert.deepStrictEqual(await lb.result, { code: CODE });
  } finally { lb.close(); }
});

test('a WRONG path or method gets 404 and the listener stays open', async () => {
  const { lb, state } = await fresh();
  try {
    // Includes every spelling a URL parser would normalise to /callback: the raw target must be exactly /callback.
    for (const p of ['/', '/callbackx', '/callback/', '/api/account/callback', '/%2e%2e/callback', '//callback', '/./callback',
      '/x/../callback', '/callback%2f', '/%63allback', `http://127.0.0.1:${lb.port}/callback`]) {
      assert.strictEqual((await get(lb.port, `${p}?code=${CODE}&state=${state}`)).status, 404, p);
    }
    for (const method of ['POST', 'PUT', 'DELETE']) {
      assert.strictEqual((await get(lb.port, `/callback?code=${CODE}&state=${state}`, { method })).status, 404, method);
    }
    assert.strictEqual((await get(lb.port, `/callback?code=${CODE}&state=${state}`)).status, 200, 'positive control');
    assert.ok((await lb.result).code === CODE);
  } finally { lb.close(); }
});

test('a code that is not the contract shape is refused (400), not passed on', async () => {
  const { lb, state } = await fresh();
  try {
    for (const bad of ['', 'short', CODE + 'x', CODE.slice(1), 'A'.repeat(43).replace(/A$/, '*'), '../../etc/passwd']) {
      assert.strictEqual((await get(lb.port, `/callback?code=${encodeURIComponent(bad)}&state=${state}`)).status, 400, JSON.stringify(bad));
    }
    assert.strictEqual((await get(lb.port, `/callback?state=${state}`)).status, 400, 'no code and no error');
    assert.strictEqual((await get(lb.port, `/callback?code=${CODE}&state=${state}`)).status, 200);
  } finally { lb.close(); }
});

test('a Host header that is not this listener (DNS rebinding) is refused and the listener stays open', async () => {
  const { lb, state } = await fresh();
  try {
    for (const host of ['evil.test', 'evil.test:' + lb.port, '127.0.0.1', '127.0.0.1:1', 'localhost']) {
      const r = await get(lb.port, `/callback?code=${CODE}&state=${state}`, { headers: { Host: host } });
      assert.strictEqual(r.status, 400, host);
    }
    assert.strictEqual((await get(lb.port, `/callback?code=${CODE}&state=${state}`, { headers: { Host: 'localhost:' + lb.port } })).status, 200, 'localhost with the right port is fine');
  } finally { lb.close(); }
});

test('Cancel in the browser (error=access_denied with the right state) resolves denied and closes; other errors do not', async () => {
  const { lb, state } = await fresh();
  assert.strictEqual((await get(lb.port, `/callback?error=server_error&state=${state}`)).status, 400, 'an unknown error value is not a valid callback');
  assert.strictEqual((await get(lb.port, `/callback?error=access_denied&state=${pkce.randomToken(32)}`)).status, 400, 'denied with a wrong state');
  assert.strictEqual((await get(lb.port, `/callback?error=access_denied&state=${state}`)).status, 200);
  assert.deepStrictEqual(await lb.result, { denied: true });
});

test('the timeout closes the listener and resolves timeout', { timeout: 8000 }, async () => {
  const { lb } = await fresh({ timeoutMs: 120 });
  assert.deepStrictEqual(await lb.result, { timeout: true });
  await new Promise((r) => setTimeout(r, 30));
  assert.strictEqual((await get(lb.port, '/callback')).error, 'ECONNREFUSED');
});

test('close() cancels: resolves cancelled and refuses further connections; closing twice is harmless', { timeout: 8000 }, async () => {
  const { lb } = await fresh();
  lb.close(); lb.close();
  assert.deepStrictEqual(await lb.result, { cancelled: true });
  await new Promise((r) => setTimeout(r, 30));
  assert.strictEqual((await get(lb.port, '/callback')).error, 'ECONNREFUSED');
});

test('the listener never writes to stdout or stderr (the callback URL holds the code)', async () => {
  const writes = [];
  const so = process.stdout.write; const se = process.stderr.write;
  process.stdout.write = (...a) => { writes.push(String(a[0])); return true; };
  process.stderr.write = (...a) => { writes.push(String(a[0])); return true; };
  try {
    const { lb, state } = await fresh();
    await get(lb.port, `/callback?code=${CODE}&state=${state}`);
    await lb.result;
  } finally { process.stdout.write = so; process.stderr.write = se; }
  assert.ok(!writes.some((w) => w.includes(CODE)), 'the code was printed: ' + writes.join('|').slice(0, 200));
});
