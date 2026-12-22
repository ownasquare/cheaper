'use strict';
// `cheaper uninstall` and `uninstall --purge` (errata D2): when a sign-in is stored and an account base is in force, a
// best-effort 3-second revoke, then the local credential is deleted; silent and OFFLINE otherwise (no socket).
// In-process against the fake account service for the logic, and the real bin with the PATH shim for the wiring.

const test = require('node:test');
const tmp = require('./helpers/tmp');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');
const account = require('../src/account');
const client = require('../src/account/client');
const { createStore, encodeBlob } = require('../src/account/store');
const { createFakeAccountServer, s256, rand } = require('./helpers/fake-account-server');
const { createFakeRunner, installShim, keyOf } = require('./helpers/fake-keychain');

const BIN = path.join(__dirname, '..', 'bin', 'cheaper.js');
const SPY = path.join(__dirname, 'helpers', 'socket-spy.js');
const strip = (s) => String(s).replace(/\x1b\[[0-9;]*m/g, '');
const VERIFIER = 'dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk';

// A signed-in rig: a real token from the fake server, saved through the real store into the fake credential tool.
async function signedIn(o) {
  const server = await createFakeAccountServer(o && o.server).start();
  const fr = createFakeRunner('darwin', o && o.flags);
  const store = createStore({ platform: 'darwin', run: fr.run, user: 'tester' });
  const code = rand(32), redirectUri = 'http://127.0.0.1:53124/callback';
  server.codes.set(code, { client: 'cheaper-cli', redirect: redirectUri, challenge: s256(VERIFIER) });
  const x = await client.exchangeCode({ base: server.base, code, verifier: VERIFIER, redirectUri, platform: 'darwin' });
  assert.ok(x.ok, JSON.stringify(x));
  assert.ok(store.save({ token: x.token, base: server.base, deviceId: x.device.id, account: x.account }));
  fr.calls.length = 0;                                  // count only what the code under test does
  server.requests.length = 0;
  return { server, fr, store, token: x.token, deps: (extra) => ({ base: server.base, store, ...(extra || {}) }) };
}

test('uninstallSignOut with an EMPTY base: null, no child process, no request (a closed build is untouched)', async () => {
  const fr = createFakeRunner('darwin');
  const server = await createFakeAccountServer().start();
  try {
    const r = await account.uninstallSignOut({ base: '', store: createStore({ platform: 'darwin', run: fr.run }) });
    assert.strictEqual(r, null);
    assert.strictEqual(fr.calls.length, 0, 'the credential tool was run with no base in force');
    assert.strictEqual(server.requests.length, 0);
  } finally { await server.stop(); }
});

test('uninstallSignOut with a base but NO credential: null (silent), and no request', async () => {
  const fr = createFakeRunner('darwin');
  const server = await createFakeAccountServer().start();
  try {
    const r = await account.uninstallSignOut({ base: server.base, store: createStore({ platform: 'darwin', run: fr.run, user: 'tester' }) });
    assert.strictEqual(r, null);
    assert.strictEqual(server.requests.length, 0);
    assert.ok(fr.calls.every((c) => !(typeof c.input === 'string' && c.input.length)), 'nothing was written');
  } finally { await server.stop(); }
});

test('uninstallSignOut with a credential: revokes with the bearer token, then deletes it', async () => {
  const s = await signedIn();
  try {
    const r = await account.uninstallSignOut(s.deps());
    assert.deepStrictEqual([r.ok, r.msg], [true, 'account -> signed out (this computer was revoked on the server)']);
    assert.strictEqual(s.server.reqs('/api/v1/revoke').length, 1);
    assert.strictEqual(s.server.reqs('/api/v1/revoke')[0].headers.authorization, 'Bearer ' + s.token);
    assert.strictEqual(s.server.tokens.get(s.token).revoked, true);
    assert.strictEqual(s.store.load(), null);
    assert.ok(!r.msg.includes(s.token));
  } finally { await s.server.stop(); }
});

test('uninstallSignOut with the service HANGING: gives up after about 3 seconds, still deletes the credential, says where to revoke', async () => {
  const s = await signedIn();
  s.server.hooks.delayMs = 15000;
  try {
    const t0 = Date.now();
    const r = await account.uninstallSignOut(s.deps());
    const dt = Date.now() - t0;
    assert.ok(dt >= 2700 && dt < 4500, 'the revoke is bounded at ~3 s, took ' + dt + ' ms');
    assert.strictEqual(r.ok, true);
    assert.match(r.msg, /could not be reached, so revoke this computer at /);
    assert.ok(r.msg.includes(s.server.base + '/account'));
    assert.strictEqual(s.store.load(), null);
  } finally { await s.server.stop(); }
});

test('uninstallSignOut with the service DOWN is immediate and equally graceful', async () => {
  const s = await signedIn();
  await s.server.stop();
  const t0 = Date.now();
  const r = await account.uninstallSignOut(s.deps());
  assert.ok(Date.now() - t0 < 3500, 'a refused connection is quick (Windows can take a second or two)');
  assert.strictEqual(r.ok, true); assert.match(r.msg, /could not be reached/);
  assert.strictEqual(s.store.load(), null);
});

test('uninstallSignOut where the store will not delete: ok false, with the manual step, never a false "signed out"', async () => {
  const s = await signedIn({ flags: { failClear: true } });
  try {
    const r = await account.uninstallSignOut(s.deps());
    assert.strictEqual(r.ok, false);
    assert.match(r.msg, /could not remove the saved sign-in from the OS keychain; delete the "cheaper-account" item by hand/);
    assert.ok(!/signed out/.test(r.msg));
  } finally { await s.server.stop(); }
});

test('uninstallSignOut never sends a stored token to an origin the client would not accept', async () => {
  const s = await signedIn();
  try {
    const cred = s.store.load();
    assert.ok(s.store.save(Object.assign({}, cred, { base: 'https://evil.test' })));
    let revokes = 0;
    const r = await account.uninstallSignOut(s.deps({ client: Object.assign({}, client, { revoke: async () => { revokes++; return { ok: true }; } }) }));
    assert.strictEqual(revokes, 0);
    assert.strictEqual(r.ok, true);
    assert.strictEqual(s.store.load(), null);
  } finally { await s.server.stop(); }
});

test('clearCredentialSync (the purge path) is local: no network, nothing with an empty base, a delete with a base', async () => {
  const s = await signedIn();
  try {
    assert.strictEqual(account.clearCredentialSync({ base: '', store: s.store }), false);
    assert.ok(s.store.load(), 'an empty base leaves the credential alone');
    assert.strictEqual(account.clearCredentialSync(s.deps()), true);
    assert.strictEqual(s.store.load(), null);
    assert.strictEqual(s.server.requests.length, 0, 'the synchronous purge path made a request');
  } finally { await s.server.stop(); }
});

// ---- the real bin ----------------------------------------------------------------------------------------------

const shimmed = process.platform === 'darwin' || process.platform === 'linux';
const withShim = shimmed ? test : test.skip;
// A FULL `cheaper uninstall` also deregisters the login entry (autostart.js). On a Linux host with no user systemd (every CI
// runner) that row fails in an empty HOME and the whole command exits 1, whatever this work does; install.test.js stubs
// disable() for the same reason. So the real-bin tests below name ONE component (`hook`, which this work does not touch) with
// --purge, or `cli`; the all-components path is exercised on macOS only, where launchctl answers sanely in an empty HOME.
const darwinOnly = process.platform === 'darwin' ? test : test.skip;

function childEnv(home, extra) {
  const e = Object.assign({}, process.env, { HOME: home, USERPROFILE: home, CLAUDE_CONFIG_DIR: path.join(home, '.claude') });
  delete e.CHEAPER_ACCOUNT_BASE; delete e.CHEAPER_ACCOUNT; delete e.NODE_OPTIONS;
  return Object.assign(e, extra || {});
}
function runAsync(args, home, extra) {
  return new Promise((resolve) => {
    const c = spawn(process.execPath, [BIN, ...args], { stdio: ['ignore', 'pipe', 'pipe'], env: childEnv(home, extra) });
    let out = '';
    c.stdout.on('data', (d) => { out += d; }); c.stderr.on('data', (d) => { out += d; });
    c.on('close', (status) => resolve({ status, out: strip(out) }));
  });
}
// Seed the shim's credential store with a sign-in for a token the fake server really issued.
async function seed(server, shim) {
  const token = 'chd_' + rand(32);
  server.tokens.set(token, { deviceId: 'dev_seeded0001', revoked: false });
  const user = os.userInfo().username;
  const value = encodeBlob({ v: 1, token, base: server.base, device_id: 'dev_seeded0001',
    account: { id: 'acc_seeded', email: 'tester@example.com', emailVerified: false } });
  fs.writeFileSync(shim.statePath, JSON.stringify({ items: { [keyOf(user, 'cheaper-account')]: value } }));
  return token;
}

withShim('real bin: `uninstall --purge hook` with a stored sign-in revokes it, deletes it, and removes ~/.cheaper', async () => {
  const server = await createFakeAccountServer().start();
  const home = tmp.tmpdir('acct-un-');
  const shim = installShim(tmp.track(path.join(os.tmpdir(), path.basename(home) + '-shim')));
  const extra = Object.assign({ CHEAPER_ACCOUNT_BASE: server.base }, shim.env);
  try {
    fs.mkdirSync(path.join(home, '.cheaper', 'account'), { recursive: true });
    fs.writeFileSync(path.join(home, '.cheaper', 'account', 'cli-state.json'), '{"v":1,"device_id":"dev_seeded0001"}');
    const token = await seed(server, shim);
    const r = await runAsync(['uninstall', '--purge', 'hook'], home, extra);
    assert.strictEqual(r.status, 0, r.out);
    assert.match(r.out, /account -> signed out \(this computer was revoked on the server\)/);
    assert.strictEqual(server.tokens.get(token).revoked, true, 'the server-side revoke happened');
    assert.strictEqual(server.reqs('/api/v1/revoke')[0].headers.authorization, 'Bearer ' + token);
    assert.deepStrictEqual(shim.items(), {}, 'the credential is gone from the store');
    assert.ok(!fs.existsSync(path.join(home, '.cheaper')), '~/.cheaper was removed');
    assert.ok(!r.out.includes(token), 'the token was printed');
  } finally { await server.stop(); }
});

withShim('real bin: `uninstall cli` signs out too; a scoped `uninstall skill` leaves the sign-in alone', async () => {
  const server = await createFakeAccountServer().start();
  const home = tmp.tmpdir('acct-un2-');
  const shim = installShim(tmp.track(path.join(os.tmpdir(), path.basename(home) + '-shim')));
  const extra = Object.assign({ CHEAPER_ACCOUNT_BASE: server.base }, shim.env);
  try {
    const token = await seed(server, shim);
    const scoped = await runAsync(['uninstall', 'skill'], home, extra);
    assert.strictEqual(scoped.status, 0, scoped.out);
    assert.ok(!/account ->/.test(scoped.out));
    assert.strictEqual(server.requests.length, 0, 'a scoped uninstall made a request');
    assert.strictEqual(Object.keys(shim.items()).length, 1, 'the sign-in is still stored');
    const all = await runAsync(['uninstall', 'cli'], home, extra);
    assert.strictEqual(all.status, 0, all.out);
    assert.match(all.out, /account -> signed out/);
    assert.strictEqual(server.tokens.get(token).revoked, true);
    assert.deepStrictEqual(shim.items(), {});
  } finally { await server.stop(); }
});

withShim('real bin: uninstall with the account service DOWN still completes, exit 0, and says where to revoke', async () => {
  const server = await createFakeAccountServer().start();
  const home = tmp.tmpdir('acct-un3-');
  const shim = installShim(tmp.track(path.join(os.tmpdir(), path.basename(home) + '-shim')));
  const extra = Object.assign({ CHEAPER_ACCOUNT_BASE: server.base }, shim.env);
  const base = server.base;
  await seed(server, shim);
  await server.stop();
  const r = await runAsync(['uninstall', '--purge', 'hook'], home, extra);
  assert.strictEqual(r.status, 0, r.out);
  assert.ok(r.out.includes('could not be reached, so revoke this computer at ' + base + '/account'), r.out);
  assert.deepStrictEqual(shim.items(), {});
});

darwinOnly('real bin (macOS): a plain `cheaper uninstall` with NO component named signs out too', async () => {
  const server = await createFakeAccountServer().start();
  const home = tmp.tmpdir('acct-un9-');
  const shim = installShim(tmp.track(path.join(os.tmpdir(), path.basename(home) + '-shim')));
  const extra = Object.assign({ CHEAPER_ACCOUNT_BASE: server.base }, shim.env);
  try {
    const token = await seed(server, shim);
    const r = await runAsync(['uninstall'], home, extra);
    assert.strictEqual(r.status, 0, r.out);
    assert.match(r.out, /account -> signed out/);
    assert.strictEqual(server.tokens.get(token).revoked, true);
    assert.deepStrictEqual(shim.items(), {});
  } finally { await server.stop(); }
});

withShim('programmatic purge (the desktop app\'s path, the synchronous uninstall()): deletes the stored sign-in locally with NO socket and no request', async () => {
  const server = await createFakeAccountServer().start();
  const home = tmp.tmpdir('acct-un8-');
  const shim = installShim(tmp.track(path.join(os.tmpdir(), path.basename(home) + '-shim')));
  const log = tmp.track(path.join(os.tmpdir(), path.basename(home) + '.spy.log'));
  fs.writeFileSync(log, '');
  try {
    const token = await seed(server, shim);
    const script = 'const u = require(' + JSON.stringify(path.join(__dirname, '..', 'src', 'uninstall.js')) + ');'
      + "const r = u.uninstall({ components: ['hook'], purge: true });"
      + 'console.log(JSON.stringify(r.map((x) => [x.key, x.ok])));';
    const out = await new Promise((resolve) => {
      const c = spawn(process.execPath, ['-e', script], { stdio: ['ignore', 'pipe', 'pipe'],
        env: childEnv(home, Object.assign({ CHEAPER_ACCOUNT_BASE: server.base, CHEAPER_SOCKET_SPY_LOG: log, NODE_OPTIONS: '--require ' + SPY.replace(/\\/g, '/') }, shim.env)) });
      let o = ''; c.stdout.on('data', (d) => { o += d; }); c.stderr.on('data', (d) => { o += d; });
      c.on('close', (status) => resolve({ status, out: o }));
    });
    assert.strictEqual(out.status, 0, out.out);
    assert.deepStrictEqual(shim.items(), {}, 'the credential was not deleted by the synchronous purge');
    assert.strictEqual(server.requests.length, 0, 'the synchronous purge made a request');
    assert.strictEqual(server.tokens.get(token).revoked, false, 'it cannot revoke (no network): that is run()\'s job; the row stays valid until it expires');
    assert.deepStrictEqual(fs.readFileSync(log, 'utf8').split('\n').filter(Boolean), [], 'a socket was opened');
  } finally { await server.stop(); }
});

withShim('real bin: uninstall --purge with NO sign-in, or with no base, is silent and opens no socket (spy with a positive control)', async () => {
  const home0 = tmp.tmpdir('acct-un4-');
  const log = tmp.track(path.join(os.tmpdir(), path.basename(home0) + '.spy.log'));
  const run = async (home, extra) => {
    fs.writeFileSync(log, '');
    const r = await runAsync(['uninstall', '--purge', 'hook'], home, Object.assign({ CHEAPER_SOCKET_SPY_LOG: log, NODE_OPTIONS: '--require ' + SPY.replace(/\\/g, '/') }, extra));
    return { r, rec: fs.readFileSync(log, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l)) };
  };
  const server = await createFakeAccountServer().start();
  try {
    // (a) base set, nothing stored.
    let home = tmp.tmpdir('acct-un5-');
    let shim = installShim(tmp.track(path.join(os.tmpdir(), path.basename(home) + '-shim')));
    let { r, rec } = await run(home, Object.assign({ CHEAPER_ACCOUNT_BASE: server.base }, shim.env));
    assert.strictEqual(r.status, 0, r.out);
    assert.ok(!/account ->/.test(r.out), 'silent: ' + r.out);
    assert.deepStrictEqual(rec, [], 'a sign-in-less uninstall opened a socket');
    assert.strictEqual(server.requests.length, 0);
    assert.ok(shim.calls().every((c) => !c.stdin), 'nothing was written to the credential store');
    // (b) no base at all: the credential tool is not even started.
    home = tmp.tmpdir('acct-un6-');
    shim = installShim(tmp.track(path.join(os.tmpdir(), path.basename(home) + '-shim')));
    ({ r, rec } = await run(home, shim.env));
    assert.strictEqual(r.status, 0, r.out);
    assert.deepStrictEqual(rec, []);
    assert.strictEqual(shim.calls().length, 0, 'with no base in force the credential tool was started');
    // (c) POSITIVE CONTROL: with a stored sign-in the same command DOES open a socket to the account service.
    home = tmp.tmpdir('acct-un7-');
    shim = installShim(tmp.track(path.join(os.tmpdir(), path.basename(home) + '-shim')));
    await seed(server, shim);
    ({ r, rec } = await run(home, Object.assign({ CHEAPER_ACCOUNT_BASE: server.base }, shim.env)));
    assert.strictEqual(r.status, 0, r.out);
    assert.deepStrictEqual(rec.map((x) => [x.kind, String(x.port)]), [['connect', String(server.port)]], 'exactly one connect, to the account service: ' + JSON.stringify(rec));
  } finally { await server.stop(); }
});

test.after(() => tmp.cleanup());
