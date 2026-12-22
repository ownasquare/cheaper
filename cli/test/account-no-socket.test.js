'use strict';
// Zero-network guarantees for the CLI (design G2, errata D2), measured with a SOCKET SPY preloaded into the real
// `cheaper` binary (cli/test/helpers/socket-spy.js, via NODE_OPTIONS=--require). The spy records every TCP connect,
// DNS lookup, UDP send and fetch, so each test can state exactly what a command opened.
//
// A spy that cannot fail proves nothing, so the first tests drive it through a POSITIVE CONTROL for every hook and
// require a record for each; only then are the "no socket" claims believed.
//
// What was measured (2026-12-21, sandbox HOME):
//   * `cheaper install --all`            opens NO socket, with or without an account base and with corrupt or
//                                         unreadable account files.
//   * `cheaper peek --tagline`           opens exactly ONE socket: a loopback connect to 127.0.0.1:8787, the local
//                                         gateway's health probe that peek has always made. Nothing else: no DNS, no
//                                         fetch, no UDP, no account host.
//   * `cheaper whoami` (offline)         opens NO socket, signed in or not.
// Where the shim is needed (any command that reaches the OS credential store) the PATH shim stands in for it, so no
// test touches the developer's real keychain.

const test = require('node:test');
const tmp = require('./helpers/tmp');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const http = require('http');
const { spawnSync, spawn } = require('child_process');
const { installShim } = require('./helpers/fake-keychain');
const { createFakeAccountServer } = require('./helpers/fake-account-server');

const BIN = path.join(__dirname, '..', 'bin', 'cheaper.js');
const SPY = path.join(__dirname, 'helpers', 'socket-spy.js');
const strip = (s) => String(s).replace(/\x1b\[[0-9;]*m/g, '');
const OPEN_BASE = 'http://127.0.0.1:9';      // valid loopback base, nothing listens

function sandbox() {
  const home = tmp.tmpdir('acct-spy-');
  const log = tmp.track(path.join(home, '..', path.basename(home) + '.spy.log'));
  fs.writeFileSync(log, '');
  return { home, log };
}
function env(sb, extra) {
  const e = Object.assign({}, process.env, { HOME: sb.home, USERPROFILE: sb.home, CLAUDE_CONFIG_DIR: path.join(sb.home, '.claude'),
    CHEAPER_SOCKET_SPY_LOG: sb.log, NODE_OPTIONS: '--require ' + SPY.replace(/\\/g, '/') }, extra || {});
  delete e.CHEAPER_ACCOUNT_BASE; delete e.CHEAPER_ACCOUNT;
  return Object.assign(e, extra || {});
}
const records = (sb) => fs.readFileSync(sb.log, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l));
function cli(args, sb, extra) {
  const r = spawnSync(process.execPath, [BIN, ...args], { stdio: ['ignore', 'pipe', 'pipe'], encoding: 'utf8', timeout: 120000, env: env(sb, extra) });
  return { status: r.status, out: strip((r.stdout || '') + (r.stderr || '')) };
}

test('POSITIVE CONTROL: the spy records a connect, an http request, a DNS lookup, a UDP send and (when present) a fetch', async () => {
  const sb = sandbox();
  const srv = http.createServer((q, s) => s.end('ok'));
  await new Promise((r) => srv.listen(0, '127.0.0.1', r));
  const port = srv.address().port;
  const script = `
    const net = require('net'), http = require('http'), dns = require('dns'), dgram = require('dgram');
    (async () => {
      await new Promise((r) => { const s = net.connect(${port}, '127.0.0.1', () => { s.end(); r(); }); s.on('error', r); });
      await new Promise((r) => http.get({ host: '127.0.0.1', port: ${port}, path: '/x' }, (res) => { res.resume(); res.on('end', r); }).on('error', r));
      await new Promise((r) => dns.lookup('spy-control.invalid', () => r()));
      await new Promise((r) => { const u = dgram.createSocket('udp4'); u.send(Buffer.from('x'), 9, '127.0.0.1', () => { u.close(); r(); }); });
      if (typeof fetch === 'function') { try { await fetch('http://127.0.0.1:${port}/f?secret=1'); } catch (e) {} }
      process.exit(0);
    })();`;
  try {
    const r = spawn(process.execPath, ['-e', script], { stdio: 'ignore', env: env(sb) });
    await new Promise((res) => r.on('close', res));
    const kinds = new Set(records(sb).map((x) => x.kind));
    for (const k of ['connect', 'dns', 'udp']) assert.ok(kinds.has(k), `the spy missed a ${k}: ${[...kinds]}`);
    if (typeof fetch === 'function') {
      assert.ok(kinds.has('fetch'), 'the spy missed a fetch');
      assert.ok(!records(sb).some((x) => x.kind === 'fetch' && /secret/.test(x.url)), 'the spy logged a query string');
    }
    assert.ok(records(sb).filter((x) => x.kind === 'connect' && x.port === port).length >= 2, 'both the raw connect and the http request were seen');
  } finally { srv.close(); }
});

test('the spy is INERT without CHEAPER_SOCKET_SPY_LOG (requiring it from the test runner changes nothing)', () => {
  const e = Object.assign({}, process.env); delete e.CHEAPER_SOCKET_SPY_LOG; delete e.NODE_OPTIONS;
  const probe = "const net=require('net'); console.log(net.Socket.prototype.connect.toString().length)";
  const plain = spawnSync(process.execPath, ['-e', probe], { encoding: 'utf8', env: e });
  const inert = spawnSync(process.execPath, ['-r', SPY, '-e', probe], { encoding: 'utf8', env: e });
  const live = spawnSync(process.execPath, ['-r', SPY, '-e', probe], { encoding: 'utf8', env: Object.assign({}, e, { CHEAPER_SOCKET_SPY_LOG: path.join(os.tmpdir(), 'acct-inert-probe.log') }) });
  try { fs.rmSync(path.join(os.tmpdir(), 'acct-inert-probe.log'), { force: true }); } catch (x) { /* none */ }
  assert.strictEqual(plain.status, 0, plain.stderr);
  assert.strictEqual(inert.stdout, plain.stdout, 'with no log variable the spy leaves net.Socket#connect untouched');
  assert.notStrictEqual(live.stdout, plain.stdout, 'negative control: with the variable set the same hook IS patched');
  assert.strictEqual(require(SPY).active, false);
});

test('`cheaper install --all` opens NO socket, with no base, with an account base, and with corrupt or unreadable account files', () => {
  for (const variant of ['no base', 'account base', 'corrupt account files']) {
    const sb = sandbox();
    const extra = variant === 'no base' ? {} : { CHEAPER_ACCOUNT_BASE: OPEN_BASE };
    if (variant === 'corrupt account files') {
      const d = path.join(sb.home, '.cheaper', 'account');
      fs.mkdirSync(d, { recursive: true });
      fs.writeFileSync(path.join(d, 'cli-state.json'), '{not json');
      fs.writeFileSync(path.join(d, 'state.json'), '\u0000\u0000');
      fs.writeFileSync(path.join(d, 'cli-credential.dpapi'), 'garbage');
      fs.mkdirSync(path.join(d, 'unreadable.json'));      // a directory where a file is expected: reading it fails
    }
    const r = cli(['install', '--all'], sb, extra);
    assert.strictEqual(r.status, 0, variant + '\n' + r.out.slice(-600));
    assert.match(r.out, /Done\. Notes:/, variant + ': the install really ran (non-empty companion)');
    assert.deepStrictEqual(records(sb), [], `${variant}: install --all opened a socket: ${JSON.stringify(records(sb))}`);
    assert.ok(!/cheaper (login|logout|whoami)|sign in|log in|create an account|optional account/i.test(r.out), variant + ': install printed an account prompt or hint\n' + r.out.slice(-800));
  }
});

test('`cheaper peek --tagline` opens exactly one socket, a loopback connect to the local gateway on 8787, and never touches the account', () => {
  for (const extra of [{}, { CHEAPER_ACCOUNT_BASE: OPEN_BASE }]) {
    const sb = sandbox();
    const r = cli(['peek', '--tagline'], sb, extra);
    assert.strictEqual(r.status, 0, r.out);
    const rec = records(sb);
    assert.ok(rec.length >= 1, 'non-empty companion: peek\'s local gateway probe was recorded (the spy works on this command)');
    // Measured: with nothing listening, exactly one connect to 127.0.0.1:8787. With a gateway running on that port peek can
    // make more requests, so the pin is the PROPERTY: loopback connects only, no DNS, no fetch, no UDP, never the account.
    assert.ok(rec.every((x) => x.kind === 'connect' && ['127.0.0.1', 'localhost', '::1'].includes(x.host)), JSON.stringify(rec));
    assert.ok(rec.some((x) => String(x.port) === '8787'), 'the local gateway probe');
    assert.ok(!rec.some((x) => String(x.port) === '9'), 'the account base was contacted');
  }
});

const shimmed = process.platform === 'darwin' || process.platform === 'linux';
const withShim = shimmed ? test : test.skip;

withShim('`whoami` and `logout` with nothing stored open NO socket; signed in, `whoami` (no --verify) opens none either', async () => {
  const server = await createFakeAccountServer().start();
  const sb = sandbox();
  const shim = installShim(path.join(sb.home, 'shim'));
  const x = Object.assign({ CHEAPER_ACCOUNT_BASE: server.base }, shim.env);
  try {
    for (const cmd of ['whoami', 'logout']) {
      const r = cli([cmd], sb, x);
      assert.strictEqual(r.status, 0, r.out);
      assert.match(r.out, /Not signed in/);
    }
    assert.deepStrictEqual(records(sb), [], 'a signed-out command opened a socket');
    assert.strictEqual(server.requests.length, 0);
    // Sign in through the real bin (this one legitimately uses the network), then measure whoami alone.
    const child = spawn(process.execPath, [BIN, 'login', '--no-browser'], { stdio: ['ignore', 'pipe', 'pipe'], env: env(sb, x) });
    let out = ''; child.stdout.on('data', (d) => { out += d; }); child.stderr.on('data', (d) => { out += d; });
    const exit = new Promise((res) => child.on('close', res));
    let url = null;
    for (let i = 0; i < 200 && !url; i++) { await new Promise((q) => setTimeout(q, 25)); const m = /(http:\/\/127\.0\.0\.1:\d+\/authorize\?\S+)/.exec(strip(out)); if (m) url = m[1]; }
    assert.ok(url, out);
    await server.approve(url);
    assert.strictEqual(await exit, 0, out);
    const loginSockets = records(sb).length;
    assert.ok(loginSockets >= 1, 'positive control: login DOES open a socket (the token POST), and the spy sees it');
    fs.writeFileSync(sb.log, '');
    const w = cli(['whoami'], sb, x);
    assert.strictEqual(w.status, 0, w.out);
    assert.match(w.out, /Signed in as tester@example\.com/);
    assert.deepStrictEqual(records(sb), [], 'whoami without --verify opened a socket');
  } finally { await server.stop(); }
});

test.after(() => tmp.cleanup());
