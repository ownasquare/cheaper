'use strict';
// The front door (spec 002, contracts/front-door.md "Must be tested") with a made-up keeper, a made-up engine and a
// counting provider, all on 127.0.0.1. No real provider, login or settings file is touched.
const test = require('node:test');
const assert = require('node:assert');
const crypto = require('crypto');
const fs = require('fs');
const http = require('http');
const net = require('net');
const path = require('path');

const { tmpdir, cleanup } = require('./helpers/tmp');
const { createFrontDoor, FWD_EXACT, FWD_PREFIXES, BYTE_HEADERS } = require('../src/front_door');
const { isOurGateway } = require('../src/gateway');
const rs = require('../src/runtime_state');
const { createEngineKeeper } = require('../src/engine_keeper');

test.after(cleanup);
// Nothing here may reach a real provider, even by a default left in place.
process.env.ANTHROPIC_UPSTREAM_URL = 'http://127.0.0.1:1';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');

async function until(fn, ms = 3000) {
  const end = Date.now() + ms;
  while (!fn()) {
    assert.ok(Date.now() < end, 'waited too long');
    await sleep(5);
  }
}

function serve(handler, t) {
  const server = http.createServer(handler);
  const open = new Set();
  server.on('connection', (s) => { open.add(s); s.on('close', () => open.delete(s)); });
  server.kill = () => { server.close(); for (const s of open) s.destroy(); };
  t.after(server.kill);
  return new Promise((r) => server.listen(0, '127.0.0.1', () => { server.port = server.address().port; r(server); }));
}

const read = (stream) => new Promise((resolve, reject) => {
  const chunks = [];
  stream.on('data', (c) => chunks.push(c));
  stream.on('end', () => resolve(Buffer.concat(chunks)));
  stream.on('error', reject);
  stream.on('close', () => { if (!stream.complete) reject(new Error('cut')); });
});

// The provider: records every request with its exact headers and body.
async function provider(t, answer) {
  const hits = [];
  const server = await serve(async (req, res) => {
    const hit = { method: req.method, url: req.url, headers: req.headers, raw: req.rawHeaders, at: Date.now() };
    hits.push(hit);
    try { hit.body = await read(req); } catch { return; }
    if (answer && answer(req, res, hit) !== false) return;
    res.writeHead(200, { 'content-type': 'application/json', 'request-id': 'req_made_up' });
    res.end('{"from":"provider"}');
  }, t);
  server.hits = hits;
  server.url = `http://127.0.0.1:${server.port}`;
  server.of = (p) => hits.filter((h) => h.url.split('?')[0] === p);
  return server;
}

function claim(claimsPort, id) {
  return new Promise((resolve, reject) => {
    const req = http.request({ host: '127.0.0.1', port: claimsPort, method: 'POST', path: `/claim/${id}`,
      agent: false }, (res) => { res.resume(); resolve(res.statusCode); });
    req.on('error', reject);
    req.end();
  });
}

function send(port, { method = 'POST', path: p = '/v1/messages', headers = {}, body } = {}) {
  return new Promise((resolve, reject) => {
    const started = Date.now();
    const req = http.request({ host: '127.0.0.1', port, method, path: p, headers, agent: false }, (res) => {
      read(res).then((b) => resolve({ status: res.statusCode, headers: res.headers, body: b, text: b.toString(),
        ms: Date.now() - started }), reject);
    });
    req.on('error', reject);
    req.end(body !== undefined ? body : method === 'POST' ? '{"q":1}' : undefined);
  });
}

// A front door in a sandbox. `engine` is a request handler; leave it out for "engine not up".
async function setup(t, { engine, providerAnswer, health, options = {}, waitOneMs = 250 } = {}) {
  const prov = await provider(t, providerAnswer);
  const openai = await provider(t);
  const router = await provider(t);
  const dir = tmpdir('front-');
  const lines = [];
  const undone = [];
  const keeper = {
    port: null,
    touched: 0,
    stopped: 0,
    engine: { state: engine ? 'up' : 'stopped' },
    health: health === undefined ? null : health,
    target() { return this.port; },
    touch() { this.touched += 1; },
    state() { return { engine: this.engine, engine_old: null, last_error: null, health: this.health }; },
    stop() { this.stopped += 1; },
  };
  const env = { prov, openai, router, dir, lines, undone, keeper, seen: [], claims: null };
  if (engine) {
    env.engine = await serve((req, res) => {
      env.seen.push({ method: req.method, url: req.url, headers: req.headers });
      engine(req, res, env);
    }, t);
    keeper.port = env.engine.port;
  }
  env.door = createFrontDoor({
    port: 0,
    keeper,
    undo: (why) => { undone.push(why); },
    pluginPresent: () => true,
    log: (line) => lines.push(line),
    upstreams: { anthropic: prov.url, openai: openai.url, providers: { openrouter: `${router.url}/api/v1` } },
    codeSha: 'feedface',
    build: '0.0.0-test',
    stateDir: dir,
    limits: { wait_one_ms: { hard: waitOneMs } },
    ...options,
  });
  const listening = await env.door.listen();
  env.listening = listening;
  env.port = listening.port;
  env.claims = listening.claimsPort;
  t.after(() => env.door.close());
  // The start check asks the provider once directly and once through the front door.
  env.startHits = prov.hits.length;
  env.asked = () => prov.hits.slice(env.startHits);
  return env;
}

const rid = (req) => req.headers['x-cheaper-rid'];

// The made-up engine when all is well: take the body, claim, ask the provider, hand the answer back.
function goodEngine(req, res, env) {
  read(req).then(async (body) => {
    if (rid(req) && !['GET', 'HEAD'].includes(req.method)) {
      if (await claim(env.claims, rid(req)) !== 200) return res.destroy();
    }
    const out = await send(env.prov.port, { method: req.method, path: req.url, body });
    res.writeHead(out.status, { 'content-type': 'application/json', 'x-from': 'engine' });
    return res.end(out.body);
  }).catch(() => res.destroy());
}

// Takes the whole request, then does `then`.
const afterBody = (then) => (req, res, env) => { read(req).then(() => then(req, res, env)).catch(() => {}); };

// ---- Take-back -------------------------------------------------------------

test('take-back: an engine killed before its claim; the provider gets the request once', async (t) => {
  const env = await setup(t, { engine: afterBody((req, res) => res.destroy()) });
  const out = await send(env.port);
  assert.strictEqual(out.text, '{"from":"provider"}');
  assert.strictEqual(env.asked().length, 1);
  assert.strictEqual(env.asked()[0].body.toString(), '{"q":1}');
  assert.strictEqual(env.door.state().counts.taken_back, 1);
  assert.strictEqual(await claim(env.claims, rid(env.seen[0])), 409);
});

test('take-back: an engine that is gone (nothing listens on its port)', async (t) => {
  const env = await setup(t);
  const gone = await serve(() => {}, t);
  env.keeper.port = gone.port;
  gone.kill();
  await sleep(20);
  const out = await send(env.port);
  assert.strictEqual(out.status, 200);
  assert.strictEqual(env.asked().length, 1);
});

test('take-back: killed after its claim, the client is closed and nothing is sent again', async (t) => {
  const env = await setup(t, { engine: afterBody(async (req, res, e) => {
    assert.strictEqual(await claim(e.claims, rid(req)), 200);
    await send(e.prov.port, { path: req.url });
    res.destroy();
  }) });
  await assert.rejects(send(env.port));
  await sleep(400);
  assert.strictEqual(env.asked().length, 1);
  assert.strictEqual(env.door.state().counts.taken_back, 0);
});

test('take-back: an engine that accepts and never answers; its later claim gets 409', async (t) => {
  const env = await setup(t, { engine: () => {} });
  const out = await send(env.port);
  assert.strictEqual(out.status, 200);
  assert.ok(out.ms >= 250, `taken back after ${out.ms} ms`);
  assert.strictEqual(env.asked().length, 1);
  assert.strictEqual(await claim(env.claims, rid(env.seen[0])), 409);
});

test('take-back: an engine slower than the deadline is refused its claim and asks nobody', async (t) => {
  let answered = null;
  const env = await setup(t, { engine: afterBody(async (req, res, e) => {
    await sleep(400);
    answered = await claim(e.claims, rid(req));
    res.destroy();
  }) });
  await send(env.port);
  await until(() => answered !== null);
  assert.strictEqual(answered, 409);
  assert.strictEqual(env.asked().length, 1);
});

test('take-back: a claim while the provider is still answering the copy gets 409', async (t) => {
  let finish;
  const env = await setup(t, { engine: () => {}, providerAnswer: (req, res) => {
    if (req.url !== '/v1/messages') return false;
    finish = () => res.end('at last');
    return undefined;
  } });
  const answer = send(env.port);
  await until(() => finish);
  assert.strictEqual(await claim(env.claims, rid(env.seen[0])), 409);
  finish();
  assert.strictEqual((await answer).text, 'at last');
  assert.strictEqual(env.asked().length, 1);
});

test('take-back: 500 before a claim goes to the provider', async (t) => {
  const env = await setup(t, { engine: afterBody((req, res) => { res.writeHead(500); res.end('boom'); }) });
  const out = await send(env.port);
  assert.strictEqual(out.text, '{"from":"provider"}');
  assert.strictEqual(env.asked().length, 1);
});

for (const status of [200, 400]) {
  test(`take-back: ${status} without a claim is passed on and the id is closed`, async (t) => {
    const env = await setup(t, { engine: afterBody((req, res) => { res.writeHead(status); res.end('engine says'); }) });
    const out = await send(env.port);
    assert.strictEqual(out.status, status);
    assert.strictEqual(out.text, 'engine says');
    await sleep(350);
    assert.strictEqual(env.asked().length, 0);
    assert.strictEqual(await claim(env.claims, rid(env.seen[0])), 409);
  });
}

test('claims: an unknown id gets 409, anything else 404', async (t) => {
  const env = await setup(t);
  assert.strictEqual(await claim(env.claims, 'a'.repeat(32)), 409);
  assert.strictEqual(await claim(env.claims, 'short'), 404);
});

test('a good engine: claimed once, no take-back, although it closes after every answer', async (t) => {
  const env = await setup(t, { engine: goodEngine });
  for (let i = 0; i < 5; i += 1) {
    const out = await send(env.port, { headers: { 'x-cheaper-rid': 'from-outside', origin: 'http://x.test' } });
    assert.strictEqual(out.headers['x-from'], 'engine');
  }
  assert.strictEqual(env.asked().length, 5);
  assert.strictEqual(env.door.state().counts.taken_back, 0);
  const ids = env.seen.map((s) => s.headers['x-cheaper-rid']);
  assert.ok(ids.every((id) => /^[0-9a-f]{32}$/.test(id)));
  assert.strictEqual(new Set(ids).size, 5);
  assert.strictEqual(env.seen[0].headers.origin, 'http://x.test');
  assert.strictEqual(env.seen[0].headers.host, `127.0.0.1:${env.port}`);
  assert.ok(env.keeper.touched >= 5);
});

test('a POST to an unusual path is never sent twice, and has no time limit', async (t) => {
  let die = 'after';
  const env = await setup(t, { engine: afterBody(async (req, res, e) => {
    if (die === 'after') {
      await claim(e.claims, rid(req));
      await send(e.prov.port, { path: req.url });
    } else if (die === 'slow') {
      await sleep(450);
      res.writeHead(200);
      return res.end('late but fine');
    }
    return res.destroy();
  }) });
  const headers = { 'anthropic-version': '2023-06-01' };
  await assert.rejects(send(env.port, { path: '/v1/files/unusual', headers }));
  assert.strictEqual(env.asked().length, 1);
  die = 'before';
  await send(env.port, { path: '/v1/files/unusual', headers });
  assert.strictEqual(env.asked().length, 2);
  die = 'slow';
  const out = await send(env.port, { path: '/v1/files/unusual', headers });
  assert.strictEqual(out.text, 'late but fine');
  assert.strictEqual(env.asked().length, 2);
});

for (const method of ['GET', 'HEAD']) {
  test(`${method} needs no claim and is sent again when the engine fails before the first byte`, async (t) => {
    const env = await setup(t, { engine: (req, res) => res.destroy() });
    const out = await send(env.port, { method, path: '/v1/models', headers: { 'anthropic-version': '2023-06-01' } });
    assert.strictEqual(out.status, 200);
    assert.strictEqual(env.asked().length, 1);
    assert.strictEqual(env.asked()[0].method, method);
  });
}

test('a 32 MB body is taken back byte for byte', async (t) => {
  const env = await setup(t, { engine: () => {}, waitOneMs: 1000 });
  const body = crypto.randomBytes(32 * 1024 * 1024);
  const out = await send(env.port, { body });
  assert.strictEqual(out.status, 200);
  assert.strictEqual(env.asked().length, 1);
  assert.strictEqual(sha(env.asked()[0].body), sha(body));
});

test('an engine that dies in the middle of an upload: the provider gets the whole body once', async (t) => {
  const env = await setup(t, { engine: (req, res) => { req.once('data', () => res.destroy()); } });
  const body = crypto.randomBytes(2 * 1024 * 1024);
  const answer = new Promise((resolve, reject) => {
    const req = http.request({ host: '127.0.0.1', port: env.port, method: 'POST', path: '/v1/messages', agent: false,
      headers: { 'content-length': body.length } }, (res) => read(res).then(resolve, reject));
    req.on('error', reject);
    req.write(body.subarray(0, 1000));
    setTimeout(() => req.end(body.subarray(1000)), 100);
  });
  assert.strictEqual((await answer).toString(), '{"from":"provider"}');
  assert.strictEqual(env.asked().length, 1);
  assert.strictEqual(sha(env.asked()[0].body), sha(body));
});

test('over the cap for one request: no take-back, counted, and the claim still works', async (t) => {
  let die = false;
  const env = await setup(t, { options: { caps: { one: 1000, all: 1e9 } },
    engine: (req, res, e) => (die ? afterBody((q, s) => s.destroy()) : goodEngine)(req, res, e) });
  const body = 'x'.repeat(5000);
  assert.strictEqual((await send(env.port, { body })).status, 200);
  assert.strictEqual(env.asked().length, 1);
  die = true;
  const out = await send(env.port, { body });
  assert.strictEqual(out.status, 503);
  assert.strictEqual(out.headers['retry-after'], '2');
  assert.strictEqual(env.asked().length, 1, 'there is no copy to send');
  assert.strictEqual(env.door.state().counts.unprotected, 2);
});

test('over the cap for all copies together: the later request is unprotected', async (t) => {
  const held = [];
  const env = await setup(t, { waitOneMs: 5000, options: { caps: { one: 1000, all: 1500 } },
    engine: afterBody((req, res) => held.push(res)) });
  const first = send(env.port, { body: 'a'.repeat(900) });
  await until(() => held.length === 1);
  const second = send(env.port, { body: 'b'.repeat(900) });
  await until(() => held.length === 2);
  assert.strictEqual(env.door.state().counts.unprotected, 1);
  for (const res of held) res.destroy();
  assert.strictEqual((await first).status, 200);
  assert.strictEqual((await second).status, 503);
  assert.strictEqual(env.asked().length, 1);
});

test('a client that leaves: the engine side is dropped and the id forgotten', async (t) => {
  let dropped = false;
  const env = await setup(t, { waitOneMs: 300,
    engine: (req, res) => { req.resume(); res.on('close', () => { dropped = true; }); } });
  const req = http.request({ host: '127.0.0.1', port: env.port, method: 'POST', path: '/v1/messages', agent: false });
  req.on('error', () => {});
  req.end('{}');
  await until(() => env.seen.length === 1);
  req.destroy();
  await until(() => dropped);
  assert.strictEqual(await claim(env.claims, rid(env.seen[0])), 409);
  await sleep(400);
  assert.strictEqual(env.asked().length, 0);
});

// ---- Time ------------------------------------------------------------------

async function median(n, fn) {
  const all = [];
  for (let i = 0; i < n; i += 1) {
    const from = process.hrtime.bigint();
    await fn();
    all.push(Number(process.hrtime.bigint() - from) / 1e6);
  }
  return all.sort((a, b) => a - b)[Math.floor(n / 2)];
}

test('time: at most 50 ms more than a direct request while the engine is down', async (t) => {
  const env = await setup(t);
  const direct = await median(15, () => send(env.prov.port));
  const through = await median(15, () => send(env.port));
  assert.ok(through - direct <= 50, `added ${(through - direct).toFixed(1)} ms`);
});

test('time: at most 1.1 s more when a request is taken back, with the shipped limit', async (t) => {
  const env = await setup(t, { engine: () => {}, options: { limits: undefined } });
  const direct = await send(env.prov.port);
  const out = await send(env.port);
  assert.strictEqual(out.status, 200);
  assert.ok(out.ms >= 990, `the shipped deadline is 1,000 ms; ${out.ms}`);
  assert.ok(out.ms - direct.ms <= 1100, `added ${out.ms - direct.ms} ms`);
});

// ---- Room ------------------------------------------------------------------

// `n` answers under way through the front door, opened 30 at a time: one burst of 150 connects overflows the
// system's accept queue (128 on macOS), which says nothing about the front door.
async function hold(port, n, body) {
  const open = [];
  let under = 0;
  while (open.length < n) {
    for (let i = 0; i < 30 && open.length < n; i += 1) {
      const req = http.request({ host: '127.0.0.1', port, method: 'POST', path: '/v1/messages', agent: false },
        (res) => { res.on('error', () => {}); res.once('data', () => { under += 1; }); });
      req.on('error', () => {});
      req.end(body);
      open.push(req);
    }
    await until(() => under === open.length, 15_000);
  }
  return open;
}

test('room: 150 answers under way through the engine and one more request leaves at once', async (t) => {
  let waiting = false;
  const env = await setup(t, { waitOneMs: 5000, engine: afterBody(async (req, res, e) => {
    if (waiting) return;
    await claim(e.claims, rid(req));
    res.writeHead(200, { 'content-type': 'text/event-stream' });
    res.write('data: under way\n\n');
  }) });
  const open = await hold(env.port, 150, '{}');
  env.keeper.port = null;
  const out = await send(env.port);
  assert.strictEqual(out.status, 200);
  assert.ok(out.ms < 1000, `${out.ms} ms`);
  assert.strictEqual(env.asked().length, 1);
  for (const req of open) req.destroy();
});

test('room: 150 answers under way straight to the provider and one more arrives at once', async (t) => {
  const env = await setup(t, { providerAnswer: (req, res, hit) => {
    if (!hit.body.includes('hold')) return false;
    res.writeHead(200, { 'content-type': 'text/event-stream' });
    res.write('data: x\n\n');
    return undefined;
  } });
  const open = await hold(env.port, 150, 'hold');
  const out = await send(env.port);
  assert.ok(out.ms < 1000, `${out.ms} ms`);
  for (const req of open) req.destroy();
});

test('room: an engine that keeps a request waiting and never claims: taken back once, sent once', async (t) => {
  const env = await setup(t, { engine: () => {} });
  await Promise.all([send(env.port), send(env.port), send(env.port)]);
  await sleep(100);
  assert.strictEqual(env.asked().length, 3);
  assert.strictEqual(env.door.state().counts.taken_back, 3);
});

// ---- Login and bytes -------------------------------------------------------

const SECRETS = ['Bearer made-up-login-9f1', 'sk-made-up-key-7c2', 'made-up-cookie-3a8', 'made-up-token-5d4',
  'made-up-body-text-6e0', 'made-up-referer-2b7', 'made-up-query-8a5'];
const [LOGIN, KEY, COOKIE, TOKEN, BODY, REFERER, QUERY] = SECRETS;
const private_ = () => ({ cookie: `cheaper_token=${COOKIE}`, referer: `http://localhost/${REFERER}`,
  'x-cheaper-token': TOKEN, 'x-cheaper-source': 'me', 'x-session-id': 'sid' });

function everyFile(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory()
    ? everyFile(path.join(dir, e.name)) : [fs.readFileSync(path.join(dir, e.name), 'utf8')]));
}

for (const how of ['the engine is down', 'the request is taken back']) {
  test(`login and bytes when ${how}`, async (t) => {
    const env = await setup(t, how === 'the engine is down' ? {} : { engine: (req, res) => res.destroy() });
    const headers = { authorization: LOGIN, 'anthropic-version': '2023-06-01', 'anthropic-beta': 'b1',
      'x-stainless-os': 'MacOS', 'accept-encoding': 'gzip', 'x-cheaper-rid': 'outside', ...private_() };
    const body = `{"text":"${BODY}"}`;
    await send(env.port, { path: `/v1/messages?beta=true&token=${TOKEN}&q=${QUERY}&to%6Ben=x&a=%20b`, headers, body });
    await send(env.port, { path: '/v1/chat/completions', headers: { 'x-api-key': KEY }, body });
    await send(env.port, { path: '/openrouter/v1/chat/completions', headers: { 'api-key': 'router-made-up' } });

    const [a] = env.asked();
    assert.strictEqual(a.url, `/v1/messages?beta=true&q=${QUERY}&a=%20b`);
    assert.strictEqual(a.headers.authorization, LOGIN);
    assert.strictEqual(a.headers['anthropic-beta'], 'b1');
    assert.strictEqual(a.headers['x-stainless-os'], 'MacOS');
    assert.strictEqual(a.headers['accept-encoding'], 'gzip');
    assert.strictEqual(a.headers.host, `127.0.0.1:${env.prov.port}`);
    assert.strictEqual(a.body.toString(), body);
    for (const name of ['cookie', 'referer', 'x-cheaper-token', 'x-cheaper-source', 'x-cheaper-rid', 'x-session-id']) {
      assert.strictEqual(a.headers[name], undefined, name);
    }
    assert.strictEqual(env.openai.hits.length, 1);
    assert.strictEqual(env.openai.hits[0].headers['x-api-key'], KEY);
    assert.strictEqual(env.openai.hits[0].headers.authorization, undefined);
    assert.strictEqual(env.router.hits[0].url, '/api/v1/chat/completions');
    const others = JSON.stringify([env.openai.hits, env.router.hits].map((h) => h.map((x) => x.raw)));
    assert.ok(!others.includes(LOGIN));
    assert.ok(!JSON.stringify(env.router.hits.map((x) => x.raw)).includes(KEY));
    assert.ok(!JSON.stringify(a.raw).includes(KEY));

    await env.door.close();
    const written = everyFile(env.dir);
    assert.ok(written.length >= 1, 'runtime.json was written');
    assert.ok(env.lines.length >= 3, 'the log has lines');
    for (const secret of [...SECRETS, 'router-made-up']) {
      assert.ok(!JSON.stringify(env.lines).includes(secret), `log holds ${secret}`);
      assert.ok(!written.join('').includes(secret), `a file holds ${secret}`);
    }
    assert.deepStrictEqual(Object.keys(env.lines[0]).sort(), ['method', 'ms', 'path', 'status', 'time', 'way']);
  });
}

test('to the engine everything goes as received', async (t) => {
  const env = await setup(t, { engine: afterBody((req, res) => res.end('ok')) });
  await send(env.port, { headers: { authorization: LOGIN, ...private_() } });
  assert.strictEqual(env.seen[0].headers.authorization, LOGIN);
  assert.strictEqual(env.seen[0].headers.cookie, `cheaper_token=${COOKIE}`);
  assert.strictEqual(env.seen[0].headers['x-cheaper-token'], TOKEN);
});

test('x-cheaper-direct goes round a healthy engine', async (t) => {
  const env = await setup(t, { engine: goodEngine });
  await send(env.port, { headers: { 'x-cheaper-direct': '1' } });
  assert.strictEqual(env.seen.length, 0);
  assert.strictEqual(env.asked().length, 1);
  assert.strictEqual(env.asked()[0].headers['x-cheaper-direct'], undefined);
});

test('the allow list is the one in app.py, plus the three headers that describe bytes', () => {
  const app = fs.readFileSync(path.join(__dirname, '..', 'assets', 'gateway', 'app', 'app.py'), 'utf8');
  const names = (re) => [...re.exec(app)[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]).sort();
  assert.deepStrictEqual([...FWD_EXACT].sort(), names(/^_FWD_EXACT = \{([^}]*)\}/m));
  assert.deepStrictEqual([...FWD_PREFIXES].sort(), names(/^_FWD_PREFIXES = \(([^)]*)\)/m));
  assert.deepStrictEqual(BYTE_HEADERS, ['accept-encoding', 'content-encoding', 'content-length']);
});

for (const [p, headers] of [['/v1/responses', {}], ['/v1/responses', { 'anthropic-version': '2023-06-01' }],
  ['/v1/embeddings', {}], ['/unknown/v1/chat/completions', {}]]) {
  test(`${p} ${Object.keys(headers)} goes nowhere while the engine is down`, async (t) => {
    const env = await setup(t);
    const out = await send(env.port, { path: p, headers });
    assert.strictEqual(out.status, 503);
    assert.strictEqual(out.headers['retry-after'], '2');
    assert.strictEqual(JSON.parse(out.text).type, 'error');
    assert.strictEqual(env.asked().length + env.openai.hits.length + env.router.hits.length, 0);
  });
}

test('/v1/responses with a failing engine is not sent anywhere else', async (t) => {
  const env = await setup(t, { engine: (req, res) => res.destroy() });
  assert.strictEqual((await send(env.port, { path: '/v1/responses' })).status, 503);
  assert.strictEqual(env.asked().length + env.openai.hits.length, 0);
});

test('the addresses come from the engine\'s last health answer; before it only Anthropic is known', async (t) => {
  const other = await provider(t);
  // Without options the address is ANTHROPIC_UPSTREAM_URL.
  const before = process.env.ANTHROPIC_UPSTREAM_URL;
  process.env.ANTHROPIC_UPSTREAM_URL = other.url;
  t.after(() => { process.env.ANTHROPIC_UPSTREAM_URL = before; });
  const own = await setup(t, { options: { upstreams: undefined } });
  assert.strictEqual((await send(own.port, { path: '/v1/chat/completions' })).status, 503);
  await send(own.port);
  assert.strictEqual(other.of('/v1/messages').length, 1);
  own.keeper.health = { ok: true, upstream: other.url, openai_upstream: own.openai.url,
    providers: { hf: { upstream: `${own.router.url}/v1` } } };
  await send(own.port, { path: '/v1/chat/completions' });
  await send(own.port, { path: '/hf/v1/models', method: 'GET' });
  assert.strictEqual(own.openai.hits.length, 1);
  assert.strictEqual(own.router.hits[0].url, '/v1/models');
  assert.strictEqual(own.door.state().upstreams.openai, own.openai.url);
});

for (const how of ['straight', 'engine']) {
  test(`streaming with keep-alives is not gathered (${how})`, async (t) => {
    let finish;
    const stream = (res) => {
      res.writeHead(200, { 'content-type': 'text/event-stream' });
      res.write(': keep-alive\n\n');
      finish = () => res.end('data: end\n\n');
    };
    const env = await setup(t, how === 'engine'
      ? { engine: afterBody(async (req, res, e) => { await claim(e.claims, rid(req)); stream(res); }) }
      : { providerAnswer: (req, res) => (req.url === '/v1/messages' ? stream(res) : false) });
    const chunks = [];
    const done = new Promise((resolve, reject) => {
      const req = http.request({ host: '127.0.0.1', port: env.port, method: 'POST', path: '/v1/messages', agent: false },
        (res) => { res.on('data', (c) => chunks.push(String(c))); res.on('end', resolve); });
      req.on('error', reject);
      req.end('{}');
    });
    await until(() => chunks.join('').includes('keep-alive'));
    finish();
    await done;
    assert.strictEqual(chunks.join(''), ': keep-alive\n\ndata: end\n\n');
  });
}

test('error bodies and rate-limit headers come back byte for byte, hop-by-hop headers do not', async (t) => {
  const body = Buffer.from('{"type":"error","error":{"type":"rate_limit_error","message":"é slow down"}}');
  const env = await setup(t, { providerAnswer: (req, res) => {
    if (req.url !== '/v1/messages') return false;
    res.writeHead(429, ['content-type', 'application/json', 'retry-after', '7', 'x-should-retry', 'true',
      'anthropic-ratelimit-requests-remaining', '0', 'request-id', 'req_1', 'x-two', 'a', 'x-two', 'b',
      'connection', 'x-gone', 'x-gone', '1', 'content-length', String(body.length)]);
    return res.end(body);
  } });
  const out = await send(env.port);
  assert.strictEqual(out.status, 429);
  assert.ok(out.body.equals(body));
  assert.strictEqual(out.headers['retry-after'], '7');
  assert.strictEqual(out.headers['x-should-retry'], 'true');
  assert.strictEqual(out.headers['anthropic-ratelimit-requests-remaining'], '0');
  assert.strictEqual(out.headers['request-id'], 'req_1');
  assert.strictEqual(out.headers['x-two'], 'a, b');
  assert.strictEqual(out.headers['x-gone'], undefined);
});

test('a provider that cannot be reached: 502, not ok after three in a row, ok again after one', async (t) => {
  const dead = await serve(() => {}, t);
  const url = `http://127.0.0.1:${dead.port}`;
  dead.kill();
  const env = await setup(t, { options: { upstreams: { anthropic: url } } });
  const before = env.door.state().counts.provider_unreachable;
  assert.strictEqual(before, 1, 'the start check');
  env.keeper.health = null;
  const out = await send(env.port, { headers: { authorization: LOGIN } });
  assert.strictEqual(out.status, 502);
  assert.deepStrictEqual(JSON.parse(out.text), { type: 'error', error: { type: 'api_error',
    message: 'Cheaper could not reach the provider (ECONNREFUSED)' } });
  assert.strictEqual(env.door.state().provider_ok, true);
  await send(env.port);
  assert.strictEqual(env.door.state().provider_ok, false);
  assert.strictEqual(rs.read({ dir: env.dir }).state.provider_ok, false);
  env.keeper.health = { upstream: env.prov.url };
  await send(env.port);
  assert.strictEqual(env.door.state().provider_ok, true);
});

test('a web socket is joined to the engine, and refused with 503 without one', async (t) => {
  const env = await setup(t, { engine: () => {} });
  env.engine.on('upgrade', (req, socket) => {
    env.seen.push({ headers: req.headers });
    socket.write('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n\r\n');
    socket.on('data', (d) => socket.write(`echo:${d}`));
    socket.on('error', () => {});
  });
  const talk = (port, say) => new Promise((resolve) => {
    const sock = net.connect(port, '127.0.0.1', () => sock.write('GET /ws HTTP/1.1\r\n'
      + `Host: 127.0.0.1:${port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nx-cheaper-rid: outside\r\n\r\n`));
    let got = '';
    sock.on('data', (d) => {
      got += d;
      if (say && got.includes('101') && !got.includes('echo:')) sock.write(say);
      if (got.includes('echo:') || got.includes('503')) { sock.destroy(); resolve(got); }
    });
  });
  assert.ok((await talk(env.port, 'hello')).includes('echo:hello'));
  assert.strictEqual(env.seen[0].headers['x-cheaper-rid'], undefined);
  env.keeper.port = null;
  assert.ok((await talk(env.port)).startsWith('HTTP/1.1 503'));
});

test('a host outside the allowed hosts gets 400 from the front door itself', async (t) => {
  const env = await setup(t);
  const out = await send(env.port, { headers: { host: 'stranger.example' } });
  assert.strictEqual(out.status, 400);
  assert.strictEqual(env.asked().length, 0);
  assert.strictEqual((await send(env.port, { headers: { host: `localhost:${env.port}` } })).status, 200);
});

test('without an engine /dashboard is a small page and everything else is 503', async (t) => {
  const env = await setup(t);
  const page = await send(env.port, { method: 'GET', path: '/dashboard' });
  assert.strictEqual(page.status, 503);
  assert.match(page.headers['content-type'], /text\/html/);
  assert.match(page.text, /Cheaper's engine is starting\. Claude is not affected\./);
  const other = await send(env.port, { method: 'GET', path: '/metrics' });
  assert.strictEqual(other.status, 503);
  assert.strictEqual(other.headers['retry-after'], '2');
});

test('with an engine, everything else goes to it without an id', async (t) => {
  const env = await setup(t, { engine: (req, res) => res.end('page') });
  assert.strictEqual((await send(env.port, { method: 'GET', path: '/dashboard' })).text, 'page');
  assert.strictEqual(env.seen[0].headers['x-cheaper-rid'], undefined);
});

// ---- healthz ---------------------------------------------------------------

test('/healthz before any engine has answered passes for a Cheaper gateway', async (t) => {
  const env = await setup(t);
  const body = JSON.parse((await send(env.port, { method: 'GET', path: '/healthz' })).text);
  assert.ok(isOurGateway(body));
  assert.strictEqual(body.mode, 'starting');
  assert.strictEqual(body.code_sha, 'feedface');
  assert.deepStrictEqual(body.front_door, { pid: process.pid, build: '0.0.0-test', engine_state: 'stopped', level: 3,
    provider_ok: true });
});

test('/healthz never waits for a stuck engine, and is ok when the engine is down', async (t) => {
  const env = await setup(t, { engine: () => {}, health: { ok: false, mode: 'observe', code_sha: 'abc' } });
  const out = await send(env.port, { method: 'GET', path: '/healthz' });
  assert.ok(out.ms < 200, `${out.ms} ms`);
  assert.strictEqual(JSON.parse(out.text).ok, false, 'the last answer of an engine that is up');
  assert.strictEqual(env.seen.length, 0);
  env.keeper.engine = { state: 'unhealthy' };
  const down = JSON.parse((await send(env.port, { method: 'GET', path: '/healthz' })).text);
  assert.strictEqual(down.ok, true);
  assert.strictEqual(down.mode, 'observe');
  assert.strictEqual(down.front_door.engine_state, 'unhealthy');
});

// ---- the state file and stopping -------------------------------------------

test('the level, the places and the addresses are read from a real engine keeper', async (t) => {
  const env = await setup(t, { engine: goodEngine });
  const keeper = createEngineKeeper({
    startEngine: async () => ({ pid: 4242, port: env.engine.port, exited: new Promise(() => {}), kill: () => {} }),
    engineHealth: async () => ({ ok: true, mode: 'observe', code_sha: 'abc', machine: { level: 2 },
      places: { total: 400, free: 399, waiting: 1 }, openai_upstream: env.openai.url }),
  });
  t.after(() => { keeper.stop(); });
  Object.assign(env.keeper, { target: keeper.target, touch: keeper.touch, state: keeper.state });
  keeper.start();
  await until(() => keeper.target() !== null);
  const state = env.door.state();
  assert.strictEqual(state.level, 2);
  assert.deepStrictEqual(state.places, { total: 400, free: 399, waiting: 1 });
  assert.strictEqual(state.upstreams.openai, env.openai.url);
  assert.strictEqual(state.engine.pid, 4242);
  const out = await send(env.port);
  assert.strictEqual(out.headers['x-from'], 'engine');
  const body = JSON.parse((await send(env.port, { method: 'GET', path: '/healthz' })).text);
  assert.strictEqual(body.code_sha, 'abc');
  assert.strictEqual(body.front_door.level, 2);
});

test('runtime.json holds the state of the front door', async (t) => {
  const env = await setup(t);
  const got = rs.read({ dir: env.dir });
  assert.strictEqual(got.status, 'ok');
  assert.strictEqual(got.state.front_door.port, env.port);
  assert.strictEqual(got.state.front_door.pid, process.pid);
  assert.strictEqual(got.state.level, 3);
  await send(env.port);
  env.door.save();
  const after = rs.read({ dir: env.dir }).state.counts;
  assert.strictEqual(after.requests, 1);
  assert.strictEqual(after.straight, 1);
});

test('a stop during a stream: the answer finishes, nothing new is taken, the engine is stopped', async (t) => {
  let finish;
  const env = await setup(t, { engine: afterBody(async (req, res, e) => {
    await claim(e.claims, rid(req));
    res.writeHead(200, { 'content-type': 'text/event-stream' });
    res.write('data: one\n\n');
    finish = () => res.end('data: two\n\n');
  }) });
  const answer = send(env.port);
  await until(() => finish);
  const closed = env.door.close();
  await sleep(50);
  await assert.rejects(send(env.port), 'no new connection');
  assert.strictEqual(env.keeper.stopped, 0);
  finish();
  assert.strictEqual((await answer).text, 'data: one\n\ndata: two\n\n');
  await closed;
  assert.strictEqual(env.keeper.stopped, 1);
});

test('a stop waits only so long for an answer that does not end', async (t) => {
  const env = await setup(t, { options: { drainMs: 150 }, providerAnswer: (req, res) => {
    if (req.url !== '/v1/messages') return false;
    res.writeHead(200, { 'content-type': 'text/event-stream' });
    return res.write('data: one\n\n');
  } });
  const answer = assert.rejects(send(env.port));
  await until(() => env.asked().length === 1);
  const from = Date.now();
  await env.door.close();
  assert.ok(Date.now() - from < 2000);
  await answer;
  assert.strictEqual(env.keeper.stopped, 1);
});

// ---- Itself ----------------------------------------------------------------

test('itself: a port held by a stranger undoes the address', async (t) => {
  const stranger = await serve((req, res) => res.end('hello'), t);
  const env = await setup(t, { options: { port: stranger.port } });
  assert.strictEqual(env.listening.status, 'cannot_serve');
  assert.deepStrictEqual(env.undone, ['front_door_cannot_serve']);
});

test('itself: a second front door sees the first and changes nothing', async (t) => {
  const first = await setup(t);
  const second = await setup(t, { options: { port: first.port } });
  assert.strictEqual(second.listening.status, 'already_running');
  assert.deepStrictEqual(second.undone, []);
  assert.strictEqual(rs.read({ dir: second.dir }).status, 'missing');
});

test('itself: the provider answers directly but not through the front door', async (t) => {
  const env = await setup(t, { options: { allowedHosts: ['only.example'] } });
  assert.strictEqual(env.listening.status, 'cannot_serve');
  assert.deepStrictEqual(env.undone, ['front_door_cannot_serve']);
});

test('itself: offline at the start changes nothing', async (t) => {
  const dead = await serve(() => {}, t);
  const url = `http://127.0.0.1:${dead.port}`;
  dead.kill();
  const env = await setup(t, { options: { upstreams: { anthropic: url } } });
  assert.strictEqual(env.listening.status, 'listening');
  assert.deepStrictEqual(env.undone, []);
});

test('itself: a good start undoes nothing, carries no login and is not counted', async (t) => {
  const env = await setup(t);
  assert.strictEqual(env.listening.status, 'listening');
  assert.deepStrictEqual(env.undone, []);
  assert.strictEqual(env.prov.of('/api/hello').length, 2);
  for (const hit of env.prov.hits) {
    assert.strictEqual(hit.headers.authorization, undefined);
    assert.strictEqual(hit.headers['x-api-key'], undefined);
    assert.strictEqual(hit.headers['x-cheaper-selfcheck'], undefined);
  }
  assert.strictEqual(env.door.state().counts.requests, 0);
  assert.strictEqual(env.keeper.touched, 0);
});

test('itself: the plugin gone at the start, and removed while running', async (t) => {
  const hourly = [];
  const clock = {
    now: () => Date.now(),
    setTimeout: (fn, ms) => setTimeout(fn, ms),
    clearTimeout: (h) => clearTimeout(h),
    setInterval: (fn, ms) => { hourly.push({ fn, ms }); return setInterval(() => {}, 1 << 30); },
    clearInterval: (h) => clearInterval(h),
  };
  let present = false;
  const env = await setup(t, { options: { clock, pluginPresent: async () => present } });
  assert.strictEqual(env.listening.status, 'listening', 'it keeps running for other tools');
  assert.deepStrictEqual(env.undone, ['plugin_missing']);
  const check = hourly.find((i) => i.ms === 3_600_000);
  present = true;
  await check.fn();
  assert.strictEqual(env.undone.length, 1);
  present = false;
  await check.fn();
  assert.deepStrictEqual(env.undone, ['plugin_missing', 'plugin_missing']);
  assert.ok(hourly.some((i) => i.ms <= 20_000), 'the state file gets a sign of life');
});
