'use strict';
// The front door (spec 002, contracts/front-door.md): the process Claude talks to. It hands a request to the engine,
// keeps a copy until the engine claims it, and sends the copy to the provider itself when the engine fails first.
// Everything it needs from outside is passed in. It never changes Claude's address itself: that is `undo`.
//
// No header value and no body text is logged, written to disk or put into an error text.
const crypto = require('crypto');
const http = require('http');
const https = require('https');
const net = require('net');

const limitsFile = require('./limits');
const runtimeState = require('./runtime_state');

// The engine's request allow list (`_FWD_EXACT`, `_FWD_PREFIXES` in app.py), plus the three headers that describe
// bytes the front door does not touch. A test reads app.py and fails when the two lists differ.
const FWD_EXACT = ['authorization', 'x-api-key', 'api-key', 'content-type', 'accept', 'user-agent'];
const FWD_PREFIXES = ['anthropic-', 'openai-', 'x-stainless-'];
const BYTE_HEADERS = ['accept-encoding', 'content-encoding', 'content-length'];
const HOP_BY_HOP = ['connection', 'keep-alive', 'transfer-encoding', 'upgrade', 'te', 'trailer',
  'proxy-connection', 'proxy-authenticate', 'proxy-authorization'];

const MB = 1024 * 1024;
const COPY_CAPS = { one: 64 * MB, all: 128 * MB };
const CONNECT_MS = 10_000;
const DRAIN_MS = 10_000;
const SAVE_MS = 10_000;
const PLUGIN_MS = 3_600_000;
const SELF_CHECK_MS = 4_500; // under the 10 s the contract gives the whole check
const UNREACHABLE_IN_A_ROW = 3;
const OWN = 'x-cheaper-front'; // marks an answer the front door made itself

const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const realClock = {
  now: () => Date.now(),
  setTimeout: (fn, ms) => setTimeout(fn, ms),
  clearTimeout: (t) => clearTimeout(t),
  setInterval: (fn, ms) => setInterval(fn, ms),
  clearInterval: (t) => clearInterval(t),
};

// An address as it is kept: http or https, no login, query or fragment.
function address(value) {
  if (typeof value !== 'string' || !value) return null;
  let u;
  try { u = new URL(value); } catch { return null; }
  if (u.protocol !== 'http:' && u.protocol !== 'https:') return null;
  return u.origin + u.pathname.replace(/\/+$/, '');
}

function pairs(raw) {
  const out = [];
  for (let i = 0; i < raw.length; i += 2) out.push([raw[i], raw[i + 1]]);
  return out;
}

// To the engine: everything as received, the id replaced.
function engineHeaders(req, id) {
  const drop = ['x-cheaper-rid', 'connection', 'keep-alive', 'expect'];
  const out = pairs(req.rawHeaders).filter(([k]) => !drop.includes(k.toLowerCase()));
  out.push(['Connection', 'close']);
  if (id) out.push(['x-cheaper-rid', id]);
  return out;
}

// Straight to a provider: only what the allow list lets out.
function providerHeaders(req, host) {
  const out = pairs(req.rawHeaders).filter(([name]) => {
    const k = name.toLowerCase();
    return FWD_EXACT.includes(k) || BYTE_HEADERS.includes(k) || FWD_PREFIXES.some((p) => k.startsWith(p));
  });
  out.push(['Host', host]);
  return out;
}

// The query as written, less the key `token`: that is this machine's own dashboard credential.
function providerQuery(url) {
  const at = url.indexOf('?');
  if (at < 0) return '';
  const kept = url.slice(at + 1).split('&').filter((part) => {
    if (!part) return false;
    let name = part.split('=')[0].replace(/\+/g, ' ');
    try { name = decodeURIComponent(name); } catch { /* compared as written */ }
    return name !== 'token';
  });
  return kept.length ? `?${kept.join('&')}` : '';
}

// The headers an answer is handed back with: all but the hop-by-hop ones.
function answerHeaders(up) {
  const named = String(up.headers.connection || '').toLowerCase().split(',').map((s) => s.trim());
  return pairs(up.rawHeaders)
    .filter(([k]) => !HOP_BY_HOP.includes(k.toLowerCase()) && !named.includes(k.toLowerCase()))
    .flat();
}

// { base, path } of the provider a request belongs to, or null. It never guesses.
function providerFor(pathname, headers, table) {
  const to = (base, path) => (base ? { base, path } : null);
  if (pathname === '/v1/responses' || pathname.startsWith('/v1/responses/')) return null;
  if (pathname === '/v1/chat/completions') return to(table.openai, pathname);
  if (pathname === '/v1/messages' || pathname.startsWith('/v1/messages/') || pathname === '/api/hello'
    || (pathname.startsWith('/v1/') && headers['anthropic-version'] !== undefined)) return to(table.anthropic, pathname);
  const m = /^\/([^/]+)\/v1\/(.*)$/.exec(pathname);
  if (m && Object.prototype.hasOwnProperty.call(table.providers, m[1])) return to(table.providers[m[1]], `/${m[2]}`);
  return null;
}

// The requests that have the 1,000 ms deadline; other requests for a provider have none.
function isTimed(method, pathname, route) {
  if (method !== 'POST' || !route) return false;
  return ['/v1/messages', '/v1/messages/count_tokens', '/v1/chat/completions'].includes(pathname)
    || (/^\/[^/]+\/v1\//.test(pathname) && !pathname.startsWith('/v1/'));
}

function createFrontDoor({ port, keeper, undo, pluginPresent, clock = realClock, log = () => {},
  upstreams, allowedHosts, codeSha, build, stateDir, limits, caps = COPY_CAPS, connectMs = CONNECT_MS,
  drainMs = DRAIN_MS, selfCheckMs = SELF_CHECK_MS } = {}) {
  const env = process.env;
  const allowed = allowedHosts || (env.CHEAPER_ALLOWED_HOSTS || 'localhost,127.0.0.1,testserver')
    .split(',').map((h) => h.trim()).filter(Boolean);
  const table = { anthropic: null, openai: null, providers: {} };
  const configured = upstreams || { anthropic: env.ANTHROPIC_UPSTREAM_URL || 'https://api.anthropic.com' };
  table.anthropic = address(configured.anthropic);
  table.openai = address(configured.openai);
  for (const [name, url] of Object.entries(configured.providers || {})) {
    if (address(url)) table.providers[name] = address(url);
  }
  const wait = (limits || limitsFile.load().limits).wait_one_ms;
  const waitOneMs = wait && Number.isFinite(wait.hard) ? wait.hard : 1000;
  const version = build || require('../package.json').version;

  const counts = { requests: 0, straight: 0, taken_back: 0, unprotected: 0, provider_unreachable: 0 };
  const ids = new Map(); // id -> exchange, while it can still be claimed or refused
  const sockets = new Set();
  const joined = new Set(); // web sockets
  const agents = { 'http:': new http.Agent({ keepAlive: true }), 'https:': new https.Agent({ keepAlive: true }) };
  const timers = [];
  let copied = 0;
  let active = 0;
  let unreachable = 0;
  let providerOk = true;
  let lastError = null;
  let closing = false;
  let drained = null;
  let startedAt = null;
  let publicPort = port;
  let claimsPort = null;
  let ownSha = codeSha || null;
  const selfMark = crypto.randomBytes(16).toString('hex'); // marks the start check, which is not counted

  function keeperState() {
    let s;
    try { s = keeper.state(); } catch { s = null; }
    s = isObject(s) ? s : {};
    return { ...s, engine: isObject(s.engine) ? s.engine : { state: 'stopped' } };
  }

  // The last health answer of the engine says where each provider is.
  function learn() {
    const h = keeperState().health;
    if (!isObject(h)) return;
    const own = (url) => url && url.startsWith(`http://127.0.0.1:${publicPort}`);
    const set = (key, url) => { const a = address(url); if (a && !own(a)) table[key] = a; };
    set('anthropic', h.upstream);
    set('openai', h.openai_upstream);
    for (const [name, info] of Object.entries(isObject(h.providers) ? h.providers : {})) {
      const a = address(isObject(info) ? info.upstream : info);
      if (a && !own(a)) table.providers[name] = a;
    }
  }

  // The level and the places come from the engine's health answer; 3 when the engine is not up.
  function level(s) {
    if (s.engine.state !== 'up') return 3;
    const said = isObject(s.health) && isObject(s.health.machine) ? s.health.machine.level : null;
    return [0, 1, 2, 3].includes(said) ? said : 0;
  }

  function state() {
    learn();
    const s = keeperState();
    return {
      front_door: { pid: process.pid, port: publicPort, started_at: startedAt, build: version },
      engine: s.engine,
      engine_old: s.engine_old || null,
      level: level(s),
      counts: { ...counts },
      places: isObject(s.health) && isObject(s.health.places) ? s.health.places : null,
      upstreams: { ...table, providers: { ...table.providers } },
      provider_ok: providerOk,
      last_error: s.last_error || lastError,
    };
  }

  function save() {
    if (startedAt === null) return;
    runtimeState.write(state(), { dir: stateDir, now: clock.now() });
  }

  const touch = () => { try { keeper.touch(); } catch { /* the keeper's own fault must not fail a request */ } };
  const target = () => { try { return keeper.target(); } catch { return null; } };

  function providerResult(ok, errorCode) {
    if (ok) {
      unreachable = 0;
    } else {
      unreachable += 1;
      counts.provider_unreachable += 1;
      lastError = errorCode;
    }
    const now = unreachable < UNREACHABLE_IN_A_ROW;
    if (now !== providerOk) {
      providerOk = now;
      save();
    }
  }

  // ---- answers of the front door itself ----
  function own(res, status, type, text, extra = {}) {
    if (res.headersSent || res.destroyed) { res.destroy(); return; }
    res.writeHead(status, { 'content-type': type, 'content-length': Buffer.byteLength(text), [OWN]: '1', ...extra });
    res.end(text);
  }

  const apiError = (res, status, message, extra) => own(res, status, 'application/json',
    JSON.stringify({ type: 'error', error: { type: 'api_error', message } }), extra);

  function unavailable(res, pathname) {
    if (pathname === '/dashboard' || pathname.startsWith('/dashboard/')) {
      own(res, 503, 'text/html; charset=utf-8',
        '<!doctype html><title>Cheaper</title><p>Cheaper\'s engine is starting. Claude is not affected.</p>',
        { 'retry-after': '2' });
    } else {
      apiError(res, 503, 'Cheaper\'s engine is not available', { 'retry-after': '2' });
    }
  }

  function hostAllowed(headers) {
    const host = String(headers.host || '').split(':')[0];
    return allowed.some((a) => a === '*' || a === host || (a.startsWith('*.') && host.endsWith(a.slice(1))));
  }

  function health(res) {
    const s = keeperState();
    const up = s.engine.state === 'up';
    let body;
    if (isObject(s.health)) {
      body = { ...s.health };
    } else {
      if (!ownSha) {
        try {
          ownSha = require('./freshness').gatewayCodeHash(require('./paths').GATEWAY_DIR);
        } catch { ownSha = null; }
      }
      body = { mode: 'starting', auth_required: true, token_private: true, code_sha: ownSha || 'unknown' };
    }
    if (!up || !isObject(s.health)) body.ok = true;
    body.front_door = { pid: process.pid, build: version, engine_state: s.engine.state, level: level(s),
      provider_ok: providerOk };
    own(res, 200, 'application/json', JSON.stringify(body));
  }

  // An answer handed back as it comes, never gathered.
  function relayBack(up, res) {
    res.sendDate = false;
    try {
      res.writeHead(up.statusCode, up.statusMessage, answerHeaders(up));
    } catch {
      up.destroy();
      res.destroy();
      return;
    }
    res.flushHeaders();
    up.on('error', () => res.destroy());
    up.on('close', () => { if (!up.complete) res.destroy(); });
    up.pipe(res);
  }

  // ---- one request ----
  function handle(req, res) {
    const started = clock.now();
    const pathname = req.url.split('?')[0];
    const exchange = { req, res, way: 'none', sink: null, chunks: null, size: 0, id: null, state: null,
      bodyDone: false, timer: null, route: null };
    active += 1;
    res.on('close', () => {
      if (!res.writableFinished) {
        if (exchange.sink) exchange.sink.destroy();
      }
      settle(exchange);
      if (exchange.id) ids.delete(exchange.id);
      active -= 1;
      log({ time: started, method: req.method, path: pathname, status: res.headersSent ? res.statusCode : 0,
        ms: clock.now() - started, way: exchange.way });
      if (closing) req.socket.end();
      if (closing && active === 0 && drained) drained();
    });
    req.on('error', () => res.destroy());
    res.on('error', () => res.destroy());
    req.on('data', (chunk) => body(exchange, chunk));
    req.on('end', () => bodyEnd(exchange));

    if (!hostAllowed(req.headers)) return own(res, 400, 'text/plain; charset=utf-8', 'Invalid host header');
    if (pathname === '/healthz') return health(res);
    const mine = req.headers['x-cheaper-selfcheck'] === selfMark;
    if (!mine) {
      counts.requests += 1;
      touch();
    }
    learn();
    const route = providerFor(pathname, req.headers, table);
    const enginePort = req.headers['x-cheaper-direct'] === '1' ? null : target();
    exchange.route = route;
    if (!enginePort) {
      if (!route) return unavailable(res, pathname);
      if (!mine) counts.straight += 1;
      return straight(exchange);
    }
    return toEngine(exchange, enginePort, pathname);
  }

  // The request body goes to whoever holds the request now; a copy is kept while it can still be taken back.
  function body(x, chunk) {
    if (x.chunks) {
      if (x.size + chunk.length > caps.one || copied + chunk.length > caps.all) {
        dropCopy(x);
        counts.unprotected += 1;
      } else {
        x.chunks.push(chunk);
        x.size += chunk.length;
        copied += chunk.length;
      }
    }
    if (!x.sink || x.sink.destroyed) return;
    // While there is a copy the client is read at full speed: an engine that does not read must not stop the clock.
    if (!x.sink.write(chunk) && !x.chunks) {
      x.req.pause();
      const sink = x.sink;
      const resume = () => {
        sink.removeListener('drain', resume);
        sink.removeListener('close', resume);
        x.req.resume();
      };
      sink.once('drain', resume);
      sink.once('close', resume);
    }
  }

  function bodyEnd(x) {
    x.bodyDone = true;
    if (x.sink && !x.sink.destroyed) x.sink.end();
    if (x.startClock) x.startClock();
  }

  function dropCopy(x) {
    if (x.chunks) copied -= x.size;
    x.chunks = null;
    x.size = 0;
  }

  // The request can no longer be taken back.
  function settle(x) {
    dropCopy(x);
    if (x.timer !== null) clock.clearTimeout(x.timer);
    x.timer = null;
    x.startClock = null;
  }

  function toEngine(x, enginePort, pathname) {
    const { req, res, route } = x;
    x.way = 'engine';
    if (route) {
      x.id = crypto.randomBytes(16).toString('hex');
      x.state = 'pending';
      ids.set(x.id, x);
      if (Number(req.headers['content-length']) > caps.one) counts.unprotected += 1;
      else x.chunks = [];
    }
    let engine;
    try {
      engine = http.request({ host: '127.0.0.1', port: enginePort, method: req.method, path: req.url,
        headers: engineHeaders(req, x.id), agent: false });
    } catch {
      return takeBackOr(x, () => unavailable(res, pathname));
    }
    x.sink = engine;
    const failed = () => {
      if (x.sink !== engine || res.destroyed || res.writableEnded) return;
      if (x.state === 'claimed' || res.headersSent) { res.destroy(); return; }
      takeBackOr(x, () => unavailable(res, pathname));
    };
    engine.on('error', failed);
    engine.on('response', (up) => {
      if (x.sink !== engine) { up.destroy(); return; }
      if (x.state === 'pending') {
        // It answered without claiming, so no provider was asked.
        if (up.statusCode >= 500) {
          up.destroy();
          return takeBackOr(x, () => unavailable(res, pathname));
        }
        x.state = 'closed';
        settle(x);
      }
      return relayBack(up, res);
    });
    if (x.chunks && isTimed(req.method, pathname, route)) {
      x.startClock = () => {
        if (x.state === 'pending') x.timer = clock.setTimeout(() => takeBackOr(x, () => {}), waitOneMs);
      };
      if (x.bodyDone) x.startClock();
    }
    return undefined;
  }

  // Send the copy to the provider, if there still is one and nobody has claimed it.
  function takeBackOr(x, otherwise) {
    if (x.state !== 'pending' || !x.chunks || x.res.destroyed) return otherwise();
    const chunks = x.chunks;
    x.state = 'taken';
    settle(x);
    if (x.sink) x.sink.destroy();
    counts.taken_back += 1;
    return straight(x, chunks);
  }

  function straight(x, replay = []) {
    const { req, res, route } = x;
    x.way = x.state === 'taken' ? 'taken_back' : 'straight';
    const u = new URL(route.base);
    const secure = u.protocol === 'https:';
    let out;
    try {
      out = (secure ? https : http).request({
        protocol: u.protocol,
        hostname: u.hostname.replace(/^\[|\]$/g, ''),
        port: u.port || (secure ? 443 : 80),
        method: req.method,
        path: u.pathname.replace(/\/+$/, '') + route.path + providerQuery(req.url),
        headers: providerHeaders(req, u.host),
        agent: agents[u.protocol],
      });
    } catch (e) {
      providerResult(false, e.code || 'ERR_REQUEST');
      return apiError(res, 502, `Cheaper could not reach the provider (${e.code || 'ERR_REQUEST'})`);
    }
    x.sink = out;
    let connecting = null;
    const connected = () => { if (connecting !== null) clock.clearTimeout(connecting); connecting = null; };
    out.on('socket', (socket) => {
      socket.setNoDelay(true);
      if (!socket.connecting) return;
      connecting = clock.setTimeout(() => {
        out.destroy(Object.assign(new Error('connect timeout'), { code: 'ETIMEDOUT' }));
      }, connectMs);
      socket.once(secure ? 'secureConnect' : 'connect', connected);
    });
    out.on('close', connected);
    out.on('error', (e) => {
      if (res.destroyed) return;
      // A kept connection that turned out to be closed: the client repeats the request, Cheaper does not.
      if (out.reusedSocket || res.headersSent) { res.destroy(); return; }
      const why = /^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(e.code || '') ? e.code : 'ERR_PROVIDER';
      providerResult(false, why);
      apiError(res, 502, `Cheaper could not reach the provider (${why})`);
    });
    out.on('response', (up) => {
      providerResult(true);
      relayBack(up, res);
    });
    for (const chunk of replay) out.write(chunk);
    if (x.bodyDone) out.end();
    else req.resume();
    return undefined;
  }

  // ---- web socket ----
  function upgrade(req, socket, head) {
    socket.on('error', () => socket.destroy());
    const refuse = (status) => socket.end(`HTTP/1.1 ${status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n`);
    if (!hostAllowed(req.headers)) return refuse('400 Bad Request');
    touch();
    const enginePort = req.url.split('?')[0] === '/ws' ? target() : null;
    if (!enginePort) return refuse('503 Service Unavailable');
    const engine = net.connect(enginePort, '127.0.0.1');
    let up = false;
    joined.add(socket);
    engine.on('connect', () => {
      up = true;
      const lines = pairs(req.rawHeaders).filter(([k]) => k.toLowerCase() !== 'x-cheaper-rid')
        .map(([k, v]) => `${k}: ${v}\r\n`).join('');
      engine.write(`${req.method} ${req.url} HTTP/1.1\r\n${lines}\r\n`, 'latin1');
      if (head.length) engine.write(head);
      socket.pipe(engine);
      engine.pipe(socket);
    });
    engine.on('error', () => (up ? socket.destroy() : refuse('503 Service Unavailable')));
    engine.on('close', () => { if (up) socket.destroy(); });
    socket.on('close', () => { joined.delete(socket); engine.destroy(); });
    return undefined;
  }

  // ---- claims from the engines ----
  function claim(req, res) {
    req.resume();
    const m = /^\/claim\/([0-9a-f]{32})$/.exec(req.url);
    let status = 404;
    if (req.method === 'POST' && m) {
      const x = ids.get(m[1]);
      status = x && x.state === 'pending' ? 200 : 409;
      if (status === 200) {
        x.state = 'claimed';
        settle(x);
      }
    }
    res.writeHead(status, { 'content-length': 0 });
    res.end();
  }

  const server = http.createServer(handle);
  server.requestTimeout = 0; // Node 18 and later cut a request after 5 minutes otherwise
  server.timeout = 0;
  server.on('upgrade', upgrade);
  server.on('connection', (socket) => {
    socket.setNoDelay(true);
    sockets.add(socket);
    socket.on('close', () => sockets.delete(socket));
  });
  const claims = http.createServer(claim);
  claims.on('connection', (socket) => {
    sockets.add(socket);
    socket.on('close', () => sockets.delete(socket));
  });

  const listenOn = (srv, p) => new Promise((resolve, reject) => {
    const failed = (e) => reject(e);
    srv.once('error', failed);
    srv.listen(p, '127.0.0.1', () => {
      srv.removeListener('error', failed);
      resolve(srv.address().port);
    });
  });

  async function tellUndo(why) {
    try { await undo(why); } catch { lastError = 'undo_failed'; }
  }

  async function checkPlugin() {
    let present = true;
    try { present = await pluginPresent(); } catch { /* a check that cannot run changes nothing */ }
    if (present === false) await tellUndo('plugin_missing');
  }

  // Did a GET get an answer that the front door did not make up itself?
  const answers = (options) => new Promise((resolve) => {
    let out;
    const timer = setTimeout(() => { if (out) out.destroy(); resolve(false); }, selfCheckMs);
    const done = (ok) => { clearTimeout(timer); resolve(ok); };
    try {
      out = (options.protocol === 'https:' ? https : http).request({ ...options, method: 'GET', agent: false });
    } catch { done(false); return; }
    out.on('response', (up) => { up.resume(); out.destroy(); done(up.headers[OWN] === undefined); });
    out.on('error', () => done(false));
    out.end();
  });

  // True when the provider can be reached directly and not through this front door. Carries no login.
  async function cannotServe() {
    if (!table.anthropic) return false;
    const u = new URL(table.anthropic);
    const headers = { 'anthropic-version': '2023-06-01' };
    const [through, direct] = await Promise.all([
      answers({ protocol: 'http:', hostname: '127.0.0.1', port: publicPort, path: '/api/hello',
        headers: { ...headers, 'x-cheaper-direct': '1', 'x-cheaper-selfcheck': selfMark } }),
      answers({ protocol: u.protocol, hostname: u.hostname.replace(/^\[|\]$/g, ''),
        port: u.port || (u.protocol === 'https:' ? 443 : 80),
        path: `${u.pathname.replace(/\/+$/, '')}/api/hello`, headers }),
    ]);
    return direct && !through;
  }

  // Resolves { status, port, claimsPort }. 'already_running': another Cheaper holds the port, exit 0.
  // 'cannot_serve': the address was undone, close and exit 1.
  async function listen() {
    claimsPort = await listenOn(claims, 0);
    try {
      publicPort = await listenOn(server, port);
    } catch (e) {
      claims.close();
      if (e.code !== 'EADDRINUSE') throw e;
      const gateway = require('./gateway');
      if (gateway.isOurGateway(await gateway.probeHealth(port, 1000))) return { status: 'already_running', port };
      await tellUndo('front_door_cannot_serve');
      return { status: 'cannot_serve', port };
    }
    startedAt = clock.now();
    save();
    timers.push(clock.setInterval(save, SAVE_MS), clock.setInterval(checkPlugin, PLUGIN_MS));
    await checkPlugin();
    let status = 'listening';
    if (await cannotServe()) {
      status = 'cannot_serve';
      await tellUndo('front_door_cannot_serve');
    }
    return { status, port: publicPort, claimsPort };
  }

  // Take no new connection, let running answers finish for a while, stop the engine.
  async function close() {
    if (closing) return;
    closing = true;
    if (server.listening) {
      server.close();
      if (server.closeIdleConnections) server.closeIdleConnections();
    }
    for (const socket of joined) socket.destroy();
    if (active > 0) {
      await new Promise((resolve) => {
        const timer = clock.setTimeout(resolve, drainMs);
        drained = () => { clock.clearTimeout(timer); resolve(); };
      });
    }
    for (const socket of sockets) socket.destroy();
    if (claims.listening) claims.close();
    for (const t of timers.splice(0)) clock.clearInterval(t);
    for (const agent of Object.values(agents)) agent.destroy();
    try { await keeper.stop(); } catch { lastError = 'engine_stop_failed'; }
    save();
  }

  return { listen, close, state, save };
}

module.exports = { createFrontDoor, FWD_EXACT, FWD_PREFIXES, BYTE_HEADERS, COPY_CAPS };
