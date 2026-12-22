'use strict';
// The one-shot loopback listener for the sign-in redirect (RFC 8252, design 7.5).
//
// It binds 127.0.0.1 on an OS-chosen port, accepts exactly one valid callback, answers with a static page and
// closes. Rules, each pinned by cli/test/account-loopback.test.js:
//   * Only `GET /callback`. Any other path or method gets 404 and the listener STAYS OPEN, so a stray local probe
//     cannot cancel a sign-in.
//   * The Host header must be this listener's own `127.0.0.1:<port>` or `localhost:<port>` (a DNS-rebinding page
//     cannot read the response, but it should not be served either).
//   * `state` is compared in constant time. A wrong or missing state gets 400 and the listener stays open.
//   * `code` must match the contract's code pattern, or the callback may carry `error=access_denied` (user pressed
//     Cancel) with the right state.
//   * First valid callback wins; the listener closes, so a second callback is refused at the socket.
//   * A hard timeout (default ten minutes) closes it too.
//   * The callback URL holds the code: this module never logs a request URL, and nothing here prints.

const http = require('http');
const { RX, LOGIN_TIMEOUT_MS } = require('./config');
const { safeEqual } = require('./pkce');

const PAGE = '<!doctype html><meta charset="utf-8"><title>Cheaper</title>'
  + '<p>You can return to Cheaper. This tab can be closed.</p>';

function listen(opts) {
  const expectedState = opts.state;
  const timeoutMs = opts.timeoutMs || LOGIN_TIMEOUT_MS;
  let done = false;
  let finish;
  const result = new Promise((resolve) => { finish = resolve; });
  let port = 0;
  let timer = null;

  const server = http.createServer((req, res) => {
    const reply = (status, body, type) => {
      res.writeHead(status, {
        'Content-Type': type || 'text/plain; charset=utf-8',
        'Cache-Control': 'no-store',
        'Referrer-Policy': 'no-referrer',
        'X-Content-Type-Options': 'nosniff',
        'Content-Security-Policy': "default-src 'none'",
        Connection: 'close',
      });
      res.end(body);
    };
    if (done) return reply(404, 'Not found.');
    const host = String(req.headers.host || '');
    if (host !== `127.0.0.1:${port}` && host !== `localhost:${port}`) return reply(400, 'Not valid.');
    // The path is compared as the raw request target, NOT after URL normalisation: `/%2e%2e/callback`, `//callback`
    // and an absolute-form target all normalise to /callback in a URL parser, and none of them is what the browser's
    // redirect sends.
    const target = String(req.url || '');
    const qAt = target.indexOf('?');
    const rawPath = qAt === -1 ? target : target.slice(0, qAt);
    if (req.method !== 'GET' || rawPath !== '/callback') return reply(404, 'Not found.');
    const params = new URLSearchParams(qAt === -1 ? '' : target.slice(qAt + 1));
    const state = params.get('state');
    if (typeof state !== 'string' || !RX.state.test(state) || !safeEqual(state, expectedState)) return reply(400, 'Not valid.');
    const code = params.get('code');
    const error = params.get('error');
    if (error !== null) {
      if (error !== 'access_denied') return reply(400, 'Not valid.');
      done = true;
      reply(200, PAGE, 'text/html; charset=utf-8');
      return settle({ denied: true });
    }
    if (typeof code !== 'string' || !RX.code.test(code)) return reply(400, 'Not valid.');
    done = true;
    reply(200, PAGE, 'text/html; charset=utf-8');
    return settle({ code });
  });

  function settle(v) {
    done = true;
    if (timer) { clearTimeout(timer); timer = null; }
    try { server.close(); } catch (e) { /* already closed */ }
    // Keep-alive connections would hold the port open; we answered with Connection: close, but be certain.
    if (typeof server.closeAllConnections === 'function') setTimeout(() => server.closeAllConnections(), 1000).unref();
    finish(v);
  }

  return new Promise((resolve, reject) => {
    server.once('error', reject);
    server.listen(0, '127.0.0.1', () => {
      port = server.address().port;
      timer = setTimeout(() => settle({ timeout: true }), timeoutMs);
      resolve({
        port,
        redirectUri: `http://127.0.0.1:${port}/callback`,
        result,
        close() { if (!done) settle({ cancelled: true }); },
      });
    });
  });
}

module.exports = { listen, PAGE };
