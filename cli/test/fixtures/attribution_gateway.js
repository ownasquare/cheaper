'use strict';
// A FAKE gateway for the feature-evidence CLI tests: a node http server on 127.0.0.1 that serves
// the canonical fixture (cli/test/fixtures/attribution-features.json) and records every request it
// receives, so a test can assert what was asked, in what order, and whether a route was asked at all.
// Nothing here talks to a provider; no model is called and no real gateway is touched.
// (node --test also loads this file as a test file: it defines functions and exits, which is fine.)

const http = require('http');
const fs = require('fs');
const os = require('os');
const path = require('path');

const FIXTURE = JSON.parse(fs.readFileSync(path.join(__dirname, 'attribution-features.json'), 'utf8'));
const TOKEN = 'a1b2c3d4e5f60718293a4b5c6d7e8f90';        // a test token: 32 hex characters, never a real one

const CHATS = { schema: 1, no_total: true, next_cursor: null, chats: [
  { chat_ref: 'a1b2c3d4e5f6', key_kind: 'header', start_ts: 1766300000, end_ts: 1766303700, duration_s: 3700, calls: 57,
    first_headers_ms: 412, first_total_ms: 3100, harness: 'claude-code', harness_basis: 'inferred',
    served_classes: ['opus'], efforts: ['high'], features_on: 3, features_applied: 2, est_layer_tokens: 1200 }] };

// opts: health (body), healthStatus, features (body), featuresStatus, featuresBody (for a non-200), chats
function startGateway(opts) {
  const o = opts || {};
  const seen = [];
  const srv = http.createServer((req, res) => {
    seen.push({ url: req.url, token: req.headers['x-cheaper-token'] || null });
    const send = (code, body) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(body)); };
    if (req.url === '/healthz') return send(o.healthStatus || 200, o.health === undefined ? { ok: true, attribution: true } : o.health);
    if (req.url === '/metrics') return send(200, { total: 0, counts: {}, recent: [] });
    if (req.url.startsWith('/api/v1/attribution/features')) {
      return o.featuresStatus ? send(o.featuresStatus, o.featuresBody || {}) : send(200, o.features || FIXTURE);
    }
    if (req.url.startsWith('/api/v1/attribution/chats')) return send(200, o.chats || CHATS);
    return send(404, { error: 'unknown_route' });
  });
  return new Promise((resolve) => srv.listen(0, '127.0.0.1', () => resolve({
    port: srv.address().port, seen,
    urls: () => seen.map((s) => s.url),
    close: () => new Promise((r) => { srv.close(r); if (srv.closeAllConnections) srv.closeAllConnections(); }),
  })));
}

// Point this process (and any child it spawns with `env`) at a gateway port and a test token file.
function sandbox() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-attr-'));
  const tokenFile = path.join(dir, 'dash.token');
  fs.writeFileSync(tokenFile, TOKEN + '\n', { mode: 0o600 });
  return { dir, tokenFile, rm: () => fs.rmSync(dir, { recursive: true, force: true }) };
}

async function withGateway(box, opts, fn) {
  const gw = await startGateway(opts);
  const prev = { port: process.env.CHEAPER_PORT, tok: process.env.CHEAPER_TOKEN_FILE };
  process.env.CHEAPER_PORT = String(gw.port);
  process.env.CHEAPER_TOKEN_FILE = box.tokenFile;
  try { return await fn(gw); } finally {
    if (prev.port === undefined) delete process.env.CHEAPER_PORT; else process.env.CHEAPER_PORT = prev.port;
    if (prev.tok === undefined) delete process.env.CHEAPER_TOKEN_FILE; else process.env.CHEAPER_TOKEN_FILE = prev.tok;
    await gw.close();
  }
}

// A port nothing listens on: start a gateway, note its port, stop it.
async function closedPort() {
  const gw = await startGateway();
  const port = gw.port;
  await gw.close();
  return port;
}

module.exports = { FIXTURE, CHATS, TOKEN, startGateway, sandbox, withGateway, closedPort };
