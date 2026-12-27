'use strict';
// `cheaper gateway status` with no usable pid record asks the port once (GET /healthz on 127.0.0.1, 800 ms at most).
// The probe is synchronous, so a server in THIS process could not answer while status() ran in it. Every case here runs
// status() in a real child process with its own temporary HOME and its own port, against a real server in this test.
// Spec 009 lane B; docs/cli/plain-words.md "Fourth reading test".

const os = require('os');
const fs = require('fs');
const net = require('net');
const http = require('http');
const path = require('path');
const test = require('node:test');
const assert = require('node:assert');
const { spawn } = require('child_process');

const GATEWAY_JS = path.join(__dirname, '..', 'src', 'gateway.js');
const strip = (s) => s.replace(/\x1b\[[0-9;]*m/g, '');

function runStatus(port, home) {
  return new Promise((resolve) => {
    const t0 = Date.now();
    const env = Object.assign({}, process.env, { HOME: home, USERPROFILE: home, CHEAPER_PORT: String(port), NO_COLOR: '1', CHEAPER_FRONT_DOOR: '0' });
    delete env.CLAUDE_CONFIG_DIR;
    const code = `require(${JSON.stringify(GATEWAY_JS)}).status({ autostart: null });`;
    const child = spawn(process.execPath, ['-e', code], { env, stdio: ['ignore', 'pipe', 'pipe'] });
    let out = '';
    child.stdout.on('data', (d) => { out += d; });
    child.stderr.on('data', (d) => { out += d; });
    child.on('close', () => resolve({ out: strip(out), ms: Date.now() - t0 }));
  });
}

function tmpHome() {
  const h = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-gwprobe-'));
  fs.mkdirSync(path.join(h, '.cheaper'), { recursive: true });
  return h;
}

function listen(server) {
  return new Promise((r) => server.listen(0, '127.0.0.1', () => r(server.address().port)));
}

function healthServer(status, body) {
  return http.createServer((req, res) => {
    res.writeHead(status, { 'content-type': 'application/json' });
    res.end(body);
  });
}

async function closedPort() {
  const s = net.createServer();
  const port = await listen(s);
  await new Promise((r) => s.close(r));
  return port;
}

const INTERNAL = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'internal_words.json'), 'utf8')).words;
function noInternalWords(out) {
  for (const w of INTERNAL) {
    const re = new RegExp('(^|[^A-Za-z0-9_])' + w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '([^A-Za-z0-9_]|$)', 'i');
    assert.ok(!re.test(out), `internal word "${w}" in: ${out}`);
  }
}

test('no pid record, port answers ok:true: running, with the plain explanation', async (t) => {
  const home = tmpHome(); t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const srv = healthServer(200, '{"ok":true}'); const port = await listen(srv); t.after(() => srv.close());
  const { out } = await runStatus(port, home);
  assert.ok(out.includes('gateway: running'), out);
  assert.ok(out.includes(`answering on port ${port}; no pid record, so it was not started by this command`), out);
  assert.ok(out.includes('stop and restart need the pid record: stop it the way you started it.'), out);
  assert.ok(!out.includes('gateway: stopped'), out);
  noInternalWords(out);
});

test('no pid record, port answers 500: stopped, and it says the port is in use by something else', async (t) => {
  const home = tmpHome(); t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const srv = healthServer(500, '{"ok":true}'); const port = await listen(srv); t.after(() => srv.close());
  const { out } = await runStatus(port, home);
  assert.ok(out.includes('gateway: stopped'), out);
  assert.ok(out.includes(`port ${port} is in use, but what is there did not answer as a gateway`), out);
  assert.ok(!out.includes('gateway: running'), out);
  noInternalWords(out);
});

test('no pid record, ok is not true: not called running', async (t) => {
  const home = tmpHome(); t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const srv = healthServer(200, '{"ok":false}'); const port = await listen(srv); t.after(() => srv.close());
  const { out } = await runStatus(port, home);
  assert.ok(!out.includes('gateway: running'), out);
});

test('no pid record, nothing listening: stopped, the port is named as checked', async (t) => {
  const home = tmpHome(); t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const port = await closedPort();
  const { out, ms } = await runStatus(port, home);
  assert.ok(out.includes('gateway: stopped'), out);
  assert.ok(out.includes(`no record of a running gateway; port ${port} was checked and nothing answered`), out);
  assert.ok(out.includes('Next: run cheaper gateway start.'), out);
  assert.ok(!out.includes('the port was not checked'), out);
  assert.ok(ms < 5000, 'a refused connection returns at once, took ' + ms);
  noInternalWords(out);
});

test('a server that accepts and never answers: status ends inside the budget and says unknown', async (t) => {
  const home = tmpHome(); t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const sockets = [];
  const srv = net.createServer((s) => { sockets.push(s); });
  const port = await listen(srv); t.after(() => { sockets.forEach((s) => s.destroy()); srv.close(); });
  const { out, ms } = await runStatus(port, home);
  assert.ok(out.includes('gateway: unknown') && out.includes(`port ${port} did not answer within a second`), out);
  // 800 ms probe budget plus a node start for status itself and one for the probe child; generous but far from a hang.
  assert.ok(ms < 4000, 'status must not wait on a silent server, took ' + ms);
  noInternalWords(out);
});

test('a record of a pid that is gone, port recorded and answering: running', async (t) => {
  const home = tmpHome(); t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const srv = healthServer(200, '{"ok":true}'); const port = await listen(srv); t.after(() => srv.close());
  fs.writeFileSync(path.join(home, '.cheaper', 'gateway.pid'), `999999999\nport=${port}\n`);
  const { out } = await runStatus(1, home);  // CHEAPER_PORT is not the recorded port: the record wins
  assert.ok(out.includes('gateway: running') && out.includes(`answering on port ${port}`), out);
});

test('a live pid record keeps today\'s output and is never probed', async (t) => {
  const home = tmpHome(); t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const srv = healthServer(200, '{"ok":true}'); const port = await listen(srv); t.after(() => srv.close());
  const sleeper = spawn('sleep', ['30'], { stdio: 'ignore' }); t.after(() => sleeper.kill('SIGKILL'));
  fs.writeFileSync(path.join(home, '.cheaper', 'gateway.pid'), `${sleeper.pid}\nport=${port}\n`);
  const { out } = await runStatus(port, home);
  assert.ok(out.includes('gateway: stopped') && out.includes('stale pid file'), out);
  assert.ok(!out.includes('answering on port'), 'a live record is not second-guessed by the port\n' + out);
});

test('probeHealthSync answers by known word and never throws', () => {
  const gw = require('../src/gateway');
  assert.strictEqual(gw.probeHealthSync(1, 800, () => ({ stdout: 'ok' })), 'ok');
  assert.strictEqual(gw.probeHealthSync(1, 800, () => ({ stdout: 'other\n' })), 'other');
  assert.strictEqual(gw.probeHealthSync(1, 800, () => ({ stdout: '' })), 'none');
  assert.strictEqual(gw.probeHealthSync(1, 800, () => ({ stdout: 'rubbish' })), 'none');
  assert.strictEqual(gw.probeHealthSync(1, 800, () => ({ error: Object.assign(new Error('x'), { code: 'ETIMEDOUT' }) })), 'slow');
  assert.strictEqual(gw.probeHealthSync(1, 800, () => ({ error: Object.assign(new Error('x'), { code: 'ENOENT' }) })), 'none');
  assert.strictEqual(gw.probeHealthSync(1, 800, () => { throw new Error('boom'); }), 'none');
  let seen;
  gw.probeHealthSync(1, 800, (cmd, args, o) => { seen = { args, o }; return { stdout: 'ok' }; });
  assert.strictEqual(seen.o.timeout, 800, 'the hard bound is passed to spawnSync');
  assert.strictEqual(seen.o.shell, undefined, 'no shell');
});
