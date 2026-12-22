'use strict';
// `cheaper login | logout | whoami` in-process: the real command code, the real HTTP client, the real loopback
// listener and the real PKCE, against the fake account service, with a FAKE BROWSER that performs the callback GET and
// a fake OS credential store that records every call. Nothing leaves 127.0.0.1 and no real keychain is touched.

const test = require('node:test');
const tmp = require('./helpers/tmp');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const http = require('http');
const { EventEmitter } = require('events');
const account = require('../src/account');
const { createStore } = require('../src/account/store');
const { createFakeAccountServer, s256 } = require('./helpers/fake-account-server');
const { createFakeRunner } = require('./helpers/fake-keychain');

const strip = (s) => String(s).replace(/\x1b\[[0-9;]*m/g, '');

async function rig(o) {
  o = o || {};
  const server = await createFakeAccountServer(o.server).start();
  const fr = createFakeRunner(o.platform || 'darwin', o.flags);
  const stateDir = tmp.tmpdir('acct-cli-');
  const lines = []; const errs = [];
  const opened = [];
  const signal = new EventEmitter();
  const rg = {
    server, fr, stateDir, lines, errs, opened, signal,
    all: () => strip(lines.concat(errs).join('\n')),
    store: createStore({ platform: o.platform || 'darwin', run: fr.run, user: 'tester', blobPath: path.join(stateDir, 'cli-credential.dpapi') }),
    // The default fake browser approves at once; tests pass their own to simulate other behaviour.
    open: o.open || ((url) => { opened.push(url); server.approve(url).then((r) => { rg.callbackResult = r; }); return true; }),
    deps(extra) {
      return account.makeDeps(Object.assign({
        base: o.base !== undefined ? o.base : server.base, store: rg.store, open: (u) => rg.open(u), out: (s) => lines.push(s), err: (s) => errs.push(s),
        stateDir, platform: o.hostPlatform || 'darwin', signal, loginTimeoutMs: o.loginTimeoutMs || 8000,
      }, extra || {}));
    },
    async done() { await server.stop(); },
  };
  return rg;
}

test('login: browser flow end to end; the output has no token; the credential is in the store; the request is the contract request', async () => {
  const r = await rig();
  try {
    const code = await account.login([], r.deps());
    assert.strictEqual(code, 0, r.all());
    assert.match(r.all(), /Signed in as tester@example\.com\./);
    assert.match(r.all(), /email is not confirmed yet/);
    const cred = r.store.load();
    assert.ok(cred, 'a credential is stored');
    const issued = [...r.server.tokens.keys()];
    assert.strictEqual(issued.length, 1);
    assert.strictEqual(cred.token, issued[0]);
    assert.strictEqual(cred.base, r.server.base);
    // The token is on no output line and in no argv/opts of any child call; it is on stdin only.
    assert.ok(!r.all().includes(issued[0]), 'the token was printed');
    for (const c of r.fr.calls) {
      assert.ok(!JSON.stringify(c.args).includes(issued[0]), 'token in argv: ' + JSON.stringify(c.args));
      assert.strictEqual(c.opts.env, undefined);
    }
    assert.ok(r.fr.calls.some((c) => typeof c.input === 'string' && c.input.startsWith('add-generic-password') && c.input.includes('-w "v1.')), 'the secret went on stdin');
    // The authorize URL and the token request.
    assert.strictEqual(r.opened.length, 1);
    const u = new URL(r.opened[0]);
    assert.strictEqual(u.origin + u.pathname, r.server.base + '/authorize');
    assert.strictEqual(u.searchParams.get('client_id'), 'cheaper-cli');
    assert.strictEqual(u.searchParams.get('code_challenge_method'), 'S256');
    assert.strictEqual(u.searchParams.get('platform'), 'darwin');
    assert.strictEqual(u.searchParams.has('screen_hint'), false);
    assert.match(u.searchParams.get('redirect_uri'), /^http:\/\/127\.0\.0\.1:[1-9][0-9]{3,4}\/callback$/);
    const tr = r.server.reqs('/api/v1/token');
    assert.strictEqual(tr.length, 1);
    assert.strictEqual(s256(tr[0].json.code_verifier), u.searchParams.get('code_challenge'), 'PKCE: the posted verifier hashes to the challenge in the URL');
    assert.strictEqual(tr[0].json.redirect_uri, u.searchParams.get('redirect_uri'));
    assert.deepStrictEqual(tr[0].json.device, { platform: 'darwin' });
    // A non-secret device id is kept for the next sign-in.
    assert.strictEqual(account.readDeviceId(r.stateDir), cred.deviceId);
    assert.match(cred.deviceId, /^dev_/);
    if (process.platform !== 'win32') assert.strictEqual(fs.statSync(path.join(r.stateDir, 'cli-state.json')).mode & 0o777, 0o600);
    assert.ok(!fs.readFileSync(path.join(r.stateDir, 'cli-state.json'), 'utf8').includes(issued[0]), 'the state file holds no token');
    // The listener closed: the callback port refuses a second connection.
    const port = new URL(u.searchParams.get('redirect_uri')).port;
    const again = await new Promise((res) => { const q = http.get({ host: '127.0.0.1', port, path: '/callback' }, () => res('answered')); q.on('error', (e) => res(e.code)); });
    assert.strictEqual(again, 'ECONNREFUSED');
  } finally { await r.done(); }
});

test('login: sign out then sign in again presents the stored device id and the server re-uses the device (errata A4)', async () => {
  const r = await rig();
  try {
    assert.strictEqual(await account.login([], r.deps()), 0, r.all());
    const first = r.store.load().deviceId;
    assert.strictEqual(await account.logout([], r.deps()), 0, r.all());
    assert.strictEqual(r.store.load(), null);
    assert.strictEqual(await account.login([], r.deps()), 0, r.all());
    const trs = r.server.reqs('/api/v1/token');
    assert.strictEqual(trs.length, 2);
    assert.deepStrictEqual(trs[0].json.device, { platform: 'darwin' });
    assert.deepStrictEqual(trs[1].json.device, { id: first, platform: 'darwin' });
    assert.strictEqual(r.store.load().deviceId, first, 'same device row after sign-out and sign-in');
    assert.strictEqual(r.server.devices.size, 1);
  } finally { await r.done(); }
});

test('login --no-browser prints the address, never opens a browser, and works when the user finishes it elsewhere', async () => {
  const r = await rig();
  try {
    const p = account.login(['--no-browser'], r.deps());
    let url = null;
    for (let i = 0; i < 100 && !url; i++) { await new Promise((q) => setTimeout(q, 20)); const m = /(http:\/\/127\.0\.0\.1:\d+\/authorize\?\S+)/.exec(r.lines.join('\n')); if (m) url = m[1]; }
    assert.ok(url, 'the authorize address was printed: ' + r.all());
    assert.strictEqual(r.opened.length, 0, 'no browser was opened');
    const cb = await r.server.approve(url);
    assert.strictEqual(cb.status, 200);
    assert.strictEqual(await p, 0, r.all());
    assert.ok(r.store.load());
  } finally { await r.done(); }
});

test('login: a wrong-state callback is ignored and the real one still completes the sign-in', async () => {
  const r = await rig({ open: (url) => { r.opened.push(url); (async () => { r.probe = await r.server.approve(url, { state: 'WRONG'.repeat(5) }); r.callbackResult = await r.server.approve(url); })(); return true; } });
  try {
    assert.strictEqual(await account.login([], r.deps()), 0, r.all());
    assert.strictEqual(r.probe.status, 400, 'the wrong state was refused');
    assert.ok(r.store.load());
  } finally { await r.done(); }
});

test('login: Cancel in the browser, a timeout and Ctrl-C each end with exit 1, nothing stored, no token request, and a closed port', async () => {
  const portOf = (url) => new URL(new URL(url).searchParams.get('redirect_uri')).port;
  const refused = (port) => new Promise((res) => { const q = http.get({ host: '127.0.0.1', port, path: '/callback' }, () => res('answered')); q.on('error', (e) => res(e.code)); });
  // Cancel
  let r = await rig({ open: (url) => { r.opened.push(url); r.server.approve(url, { deny: true }); return true; } });
  try {
    assert.strictEqual(await account.login([], r.deps()), 1);
    assert.match(r.all(), /cancelled in the browser/);
    assert.strictEqual(r.store.load(), null); assert.strictEqual(r.server.reqs('/api/v1/token').length, 0);
    assert.strictEqual(await refused(portOf(r.opened[0])), 'ECONNREFUSED');
  } finally { await r.done(); }
  // Timeout
  r = await rig({ open: (url) => { r.opened.push(url); return true; }, loginTimeoutMs: 150 });
  try {
    assert.strictEqual(await account.login([], r.deps()), 1);
    assert.match(r.all(), /timed out/);
    assert.strictEqual(r.server.requests.length, 0);
    assert.strictEqual(await refused(portOf(r.opened[0])), 'ECONNREFUSED');
  } finally { await r.done(); }
  // Ctrl-C
  r = await rig({ open: (url) => { r.opened.push(url); setTimeout(() => r.signal.emit('SIGINT'), 60); return true; } });
  try {
    assert.strictEqual(await account.login([], r.deps()), 1);
    assert.match(r.all(), /cancelled/i);
    assert.strictEqual(r.server.requests.length, 0);
    assert.strictEqual(await refused(portOf(r.opened[0])), 'ECONNREFUSED');
    assert.strictEqual(r.signal.listenerCount('SIGINT'), 0, 'the SIGINT listener was removed');
  } finally { await r.done(); }
});

test('login with NO OS credential store: exit 1 before anything is issued; no browser, no request, nothing saved', async () => {
  const r = await rig({ platform: 'freebsd' });
  try {
    assert.strictEqual(await account.login([], r.deps()), 1);
    assert.match(r.all(), /no OS keychain/);
    assert.match(r.all(), /Nothing was saved/);
    assert.strictEqual(r.opened.length, 0); assert.strictEqual(r.server.requests.length, 0);
    assert.deepStrictEqual(fs.readdirSync(r.stateDir), [], 'no file fallback was written');
  } finally { await r.done(); }
});

test('login: a store that cannot keep the sign-in revokes the just-issued token and exits 1', async () => {
  for (const flags of [{ failSave: true }, { errorSave: true }]) {
    const r = await rig({ flags });
    try {
      assert.strictEqual(await account.login([], r.deps()), 1, r.all());
      assert.match(r.all(), /could not save your sign-in/);
      assert.match(r.all(), /revoked/);
      const issued = [...r.server.tokens.keys()];
      assert.strictEqual(issued.length, 1, 'a token was issued first');
      assert.strictEqual(r.server.tokens.get(issued[0]).revoked, true, 'and then given back');
      assert.strictEqual(r.server.reqs('/api/v1/revoke').length, 1);
      assert.strictEqual(r.store.load(), null);
      assert.ok(!r.all().includes(issued[0]));
    } finally { await r.done(); }
  }
});

test('login: a /token error becomes the contract sentence for its code; nothing is saved', async () => {
  for (const code of ['invalid_grant', 'rate_limited', 'unavailable', 'forbidden_origin']) {
    const r = await rig();
    try {
      r.server.hooks.failTokenWith = { code, extra: code === 'rate_limited' ? { retry_after: 30 } : undefined };
      assert.strictEqual(await account.login([], r.deps()), 1);
      const want = code === 'rate_limited' ? 'Too many attempts. Try again in 30 seconds.' : require('./fixtures/account-contract-v1.json').errors[code].message;
      assert.ok(r.all().includes(want), code + ': ' + r.all());
      assert.strictEqual(r.store.load(), null);
      assert.strictEqual(r.server.reqs('/api/v1/revoke').length, 0, 'no token was issued, so nothing to revoke');
    } finally { await r.done(); }
  }
});

test('login: an unusable /token reply is refused, and a usable-looking token in it is revoked', async () => {
  const r = await rig();
  try {
    r.server.hooks.tokenResponse = (b) => Object.assign({}, b, { account: Object.assign({}, b.account, { email_verified: 'maybe' }) });
    assert.strictEqual(await account.login([], r.deps()), 1);
    assert.match(r.all(), /does not understand/);
    assert.strictEqual(r.store.load(), null);
    const issued = [...r.server.tokens.keys()];
    assert.strictEqual(r.server.tokens.get(issued[0]).revoked, true);
  } finally { await r.done(); }
});

test('login while already signed in says so and changes nothing', async () => {
  const r = await rig();
  try {
    assert.strictEqual(await account.login([], r.deps()), 0);
    const n = r.server.requests.length; const calls = r.fr.calls.length; r.lines.length = 0;
    assert.strictEqual(await account.login([], r.deps()), 0);
    assert.match(r.all(), /Already signed in as tester@example\.com/);
    assert.strictEqual(r.server.requests.length, n);
    assert.strictEqual(r.opened.length, 1);
    assert.ok(r.fr.calls.length >= calls);
  } finally { await r.done(); }
});

test('login takes NO password, email or token argument: any other argument is refused, not echoed, and nothing happens', async () => {
  const r = await rig();
  try {
    for (const argv of [['--password', 'hunter2hunter2'], ['-p', 'hunter2hunter2'], ['--email', 'a@b.co'], ['--token', 'chd_x'], ['hunter2hunter2'], ['--no-browser', '--pass=hunter2hunter2']]) {
      r.lines.length = 0; r.errs.length = 0;
      assert.strictEqual(await account.login(argv, r.deps()), 1, JSON.stringify(argv));
      assert.ok(!r.all().includes('hunter2'), 'the argument was echoed: ' + r.all());
      assert.ok(!r.all().includes('a@b.co') && !r.all().includes('chd_x'));
      assert.match(r.all(), /never here/);
    }
    assert.strictEqual(r.server.requests.length, 0); assert.strictEqual(r.opened.length, 0); assert.strictEqual(r.fr.calls.length, 0);
  } finally { await r.done(); }
});

test('login never reads stdin: the module has no readline, no prompt and no password handling', () => {
  const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'account', 'index.js'), 'utf8');
  for (const bad of [/readline/, /process\.stdin/, /\bask\(/, /prompt/i, /password\s*[=:]/i, /\.question\(/]) {
    assert.ok(!bad.test(src.replace(/\/\/.*$/gm, '')), 'index.js contains ' + bad);
  }
  const all = ['index', 'config', 'client', 'loopback', 'pkce', 'store', 'opener', 'help'].map((n) => fs.readFileSync(path.join(__dirname, '..', 'src', 'account', n + '.js'), 'utf8').replace(/\/\/.*$/gm, '')).join('\n');
  assert.ok(!/process\.stdin|readline|createInterface/.test(all), 'a module in src/account reads the terminal');
});

test('login: a browser opener that throws still works: the address is printed as a fallback', async () => {
  const r = await rig({ open: (url) => { r.opened.push(url); throw new Error('no browser here'); } });
  try {
    const p = account.login([], r.deps());
    let url = null;
    for (let i = 0; i < 100 && !url; i++) { await new Promise((q) => setTimeout(q, 20)); const m = /(http:\/\/127\.0\.0\.1:\d+\/authorize\?\S+)/.exec(r.lines.join('\n')); if (m) url = m[1]; }
    assert.ok(url, 'the address was printed after the opener failed');
    assert.match(r.all(), /Could not open a browser/);
    assert.strictEqual((await r.server.approve(url)).status, 200);
    assert.strictEqual(await p, 0);
  } finally { await r.done(); }
});

test('an EMPTY base: login, logout and whoami answer "not open yet" with exit 0 and touch nothing', async () => {
  const r = await rig({ base: '' });
  try {
    for (const fn of [account.login, account.logout, account.whoami]) {
      r.lines.length = 0;
      assert.strictEqual(await fn([], r.deps({ base: '' })), 0);
      assert.strictEqual(r.all().trim(), 'Cheaper accounts are not open yet. Everything works without one.');
    }
    // Even with arguments (including a password-shaped one), the closed answer comes first and nothing is read or sent.
    r.lines.length = 0;
    assert.strictEqual(await account.login(['--password', 'x'], r.deps({ base: '' })), 0);
    assert.strictEqual(r.server.requests.length, 0); assert.strictEqual(r.fr.calls.length, 0); assert.strictEqual(r.opened.length, 0);
    assert.deepStrictEqual(fs.readdirSync(r.stateDir), []);
  } finally { await r.done(); }
});

// ---- whoami --------------------------------------------------------------------------------------------------

test('whoami: not signed in says so, exit 0, no request', async () => {
  const r = await rig();
  try {
    assert.strictEqual(await account.whoami([], r.deps()), 0);
    assert.strictEqual(r.all().trim(), 'Not signed in. Everything works without an account.');
    assert.strictEqual(r.server.requests.length, 0);
    assert.ok(r.fr.calls.every((c) => !(typeof c.input === 'string' && c.input.length)), 'nothing was written to the keychain');
  } finally { await r.done(); }
});

test('whoami offline (no --verify) reads local state only: the server sees ZERO requests; the email is shown, the token is not', async () => {
  const r = await rig();
  try {
    await account.login([], r.deps());
    const before = r.server.requests.length;
    r.lines.length = 0;
    assert.strictEqual(await account.whoami([], r.deps()), 0);
    assert.strictEqual(r.server.requests.length, before, 'whoami made a request');
    assert.match(r.all(), /Signed in as tester@example\.com/);
    assert.match(r.all(), /Email confirmed: no/);
    assert.ok(![...r.server.tokens.keys()].some((t) => r.all().includes(t)));
    assert.ok(!/plan|saver|upgrade|entitle|tier/i.test(r.all()), 'no billing word in whoami output');
  } finally { await r.done(); }
});

test('whoami --verify asks the service once with the bearer token and says so', async () => {
  const r = await rig();
  try {
    await account.login([], r.deps());
    r.lines.length = 0;
    assert.strictEqual(await account.whoami(['--verify'], r.deps()), 0, r.all());
    const me = r.server.reqs('/api/v1/me');
    assert.strictEqual(me.length, 1);
    assert.strictEqual(me[0].headers.authorization, 'Bearer ' + [...r.server.tokens.keys()][0]);
    assert.match(r.all(), /Checked with the account service just now\./);
  } finally { await r.done(); }
});

test('whoami --verify with a token the server no longer knows: sign-in is cleared and exit 1', async () => {
  const r = await rig();
  try {
    await account.login([], r.deps());
    r.server.tokens.get([...r.server.tokens.keys()][0]).revoked = true;
    r.lines.length = 0;
    assert.strictEqual(await account.whoami(['--verify'], r.deps()), 1);
    assert.match(r.all(), /expired or was removed/);
    assert.strictEqual(r.store.load(), null);
  } finally { await r.done(); }
});

test('whoami --verify with the service unreachable keeps the saved sign-in, shows it, and exits 1', async () => {
  const r = await rig();
  await account.login([], r.deps());
  await r.server.stop();
  r.lines.length = 0;
  assert.strictEqual(await account.whoami(['--verify'], r.deps()), 1);
  assert.match(r.all(), /Could not reach the account service/);
  assert.match(r.all(), /Signed in as tester@example\.com/);
  assert.ok(r.store.load(), 'the credential is kept');
});

test('whoami refuses unknown arguments without echoing them', async () => {
  const r = await rig();
  try {
    assert.strictEqual(await account.whoami(['--token', 'chd_secretish'], r.deps()), 1);
    assert.ok(!r.all().includes('chd_secretish'));
    assert.strictEqual(r.server.requests.length, 0);
  } finally { await r.done(); }
});

test('a server-provided email with control characters is neutralised before it reaches the terminal', async () => {
  const r = await rig({ server: { account: { id: 'acc_abc', email: 'a\u001b[2Jb@example.com', email_verified: true, created_at: 'x' } } });
  try {
    assert.strictEqual(await account.login([], r.deps()), 0);
    assert.ok(!/\u001b|\u0007/.test(r.lines.concat(r.errs).join('')), 'an escape sequence reached the output');
    assert.match(r.all(), /Signed in as a\?\[2Jb@example\.com/);
  } finally { await r.done(); }
});

// ---- logout --------------------------------------------------------------------------------------------------

test('logout: revokes on the server (bearer), deletes the credential, and the old token stops working', async () => {
  const r = await rig();
  try {
    await account.login([], r.deps());
    const token = [...r.server.tokens.keys()][0];
    r.lines.length = 0;
    assert.strictEqual(await account.logout([], r.deps()), 0, r.all());
    assert.strictEqual(r.all().trim(), 'Signed out.');
    assert.strictEqual(r.server.reqs('/api/v1/revoke').length, 1);
    assert.strictEqual(r.server.reqs('/api/v1/revoke')[0].headers.authorization, 'Bearer ' + token);
    assert.strictEqual(r.server.tokens.get(token).revoked, true);
    assert.strictEqual(r.store.load(), null);
    assert.ok(!r.all().includes(token));
  } finally { await r.done(); }
});

test('logout works OFFLINE: the credential is deleted, exit 0, and it says how to revoke on the web', async () => {
  const r = await rig();
  await account.login([], r.deps());
  const base = r.server.base;
  await r.server.stop();
  r.lines.length = 0;
  const t0 = Date.now();
  assert.strictEqual(await account.logout([], r.deps()), 0);
  assert.ok(Date.now() - t0 < 3500, 'bounded by the 3 s revoke timeout');
  assert.strictEqual(r.store.load(), null);
  assert.match(r.all(), /Signed out\./);
  assert.ok(r.all().includes('Could not reach the account service'));
  assert.ok(r.all().includes(base + '/account'));
});

test('logout when not signed in: exit 0, "not signed in", no request; with extra arguments: refused', async () => {
  const r = await rig();
  try {
    assert.strictEqual(await account.logout([], r.deps()), 0);
    assert.strictEqual(r.all().trim(), 'Not signed in. Everything works without an account.');
    assert.strictEqual(r.server.requests.length, 0);
    assert.strictEqual(await account.logout(['--all'], r.deps()), 1);
  } finally { await r.done(); }
});

test('logout: a store that will not delete is reported (exit 1), never claimed as signed out', async () => {
  const r = await rig({ flags: {} });
  try {
    await account.login([], r.deps());
    r.fr.flags.failClear = true;
    r.lines.length = 0; r.errs.length = 0;
    assert.strictEqual(await account.logout([], r.deps()), 1);
    assert.match(r.all(), /Could not remove the saved sign-in/);
    assert.ok(!/^Signed out\./m.test(r.all()));
    assert.ok(r.store.load(), 'it really is still stored');
  } finally { await r.done(); }
});

test('logout never sends a stored token to an origin the client would not accept', async () => {
  const r = await rig();
  try {
    await account.login([], r.deps());
    const cred = r.store.load();
    // Re-save the credential claiming a hostile base.
    assert.ok(r.store.save(Object.assign({}, cred, { base: 'https://evil.test' })));
    let revokes = 0;
    const client = Object.assign({}, require('../src/account/client'), { revoke: async () => { revokes++; return { ok: true }; } });
    assert.strictEqual(await account.logout([], r.deps({ client })), 0);
    assert.strictEqual(revokes, 0, 'revoke was attempted against an unvalidated origin');
    assert.strictEqual(r.store.load(), null, 'the credential is still deleted');
  } finally { await r.done(); }
});

test('a credential issued for a different base is not "signed in" for this one', async () => {
  const r = await rig();
  try {
    await account.login([], r.deps());
    const other = await createFakeAccountServer().start();
    try {
      r.lines.length = 0;
      assert.strictEqual(await account.whoami([], r.deps({ base: other.base })), 0);
      assert.strictEqual(r.all().trim(), 'Not signed in. Everything works without an account.');
      assert.strictEqual(other.requests.length, 0);
    } finally { await other.stop(); }
  } finally { await r.done(); }
});

test('device state helpers: the id file is atomic, 0600, refuses a symlink and a malformed id', () => {
  const d = tmp.tmpdir('acct-dev-');
  assert.strictEqual(account.readDeviceId(d), null);
  assert.strictEqual(account.writeDeviceId('not-an-id', d), false);
  assert.strictEqual(account.writeDeviceId('dev_Z9x8C7v6B5n4M3a2', d), true);
  assert.strictEqual(account.readDeviceId(d), 'dev_Z9x8C7v6B5n4M3a2');
  if (process.platform !== 'win32') assert.strictEqual(fs.statSync(path.join(d, 'cli-state.json')).mode & 0o777, 0o600);
  assert.deepStrictEqual(fs.readdirSync(d), ['cli-state.json'], 'no temp file left behind');
  fs.writeFileSync(path.join(d, 'cli-state.json'), '{"v":1,"device_id":"../../etc/passwd"}');
  assert.strictEqual(account.readDeviceId(d), null, 'a hostile id in the file is ignored');
  fs.rmSync(path.join(d, 'cli-state.json'));
  let linked = true;
  try { fs.symlinkSync(path.join(d, 'elsewhere'), path.join(d, 'cli-state.json')); } catch (e) { linked = false; }   // Windows may refuse symlinks
  if (linked) {
    assert.strictEqual(account.readDeviceId(d), null);
    assert.strictEqual(account.writeDeviceId('dev_Z9x8C7v6B5n4M3a2', d), false, 'a symlink is never written through');
  }
});

test.after(() => tmp.cleanup());
