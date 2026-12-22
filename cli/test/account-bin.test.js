'use strict';
// The REAL `cheaper` binary as a child process, with a scratch HOME: help and dispatch with and without an account
// base, and (on macOS and Linux) a full login, whoami, logout against the fake account service with a PATH shim
// standing in for the OS credential tool. Windows has no shim here, so the e2e part is skipped there.

const test = require('node:test');
const tmp = require('./helpers/tmp');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn, spawnSync } = require('child_process');
const { createFakeAccountServer } = require('./helpers/fake-account-server');
const { installShim } = require('./helpers/fake-keychain');

const BIN = path.join(__dirname, '..', 'bin', 'cheaper.js');
const strip = (s) => String(s).replace(/\x1b\[[0-9;]*m/g, '');
const CLOSED = 'Cheaper accounts are not open yet. Everything works without one.';

function childEnv(home, extra) {
  const e = Object.assign({}, process.env, { HOME: home, USERPROFILE: home, CLAUDE_CONFIG_DIR: path.join(home, '.claude') }, extra || {});
  delete e.CHEAPER_ACCOUNT_BASE; delete e.CHEAPER_ACCOUNT;
  return Object.assign(e, extra || {});
}
function run(args, home, extra) {
  const h = home || tmp.tmpdir('acct-bin-');
  const r = spawnSync(process.execPath, [BIN, ...args], { stdio: ['ignore', 'pipe', 'pipe'], encoding: 'utf8', timeout: 60000, env: childEnv(h, extra) });
  return { home: h, status: r.status, out: strip((r.stdout || '') + (r.stderr || '')) };
}
// A valid loopback base; nothing listens there. On macOS and Linux every open-base child also gets the PATH shim, so it can
// never read the developer's real keychain or open a real browser: those tools are stubs that record their calls.
const SHIM = (process.platform === 'darwin' || process.platform === 'linux') ? installShim(tmp.track(path.join(os.tmpdir(), 'acct-bin-shim-' + process.pid))) : null;
const OPEN = Object.assign({ CHEAPER_ACCOUNT_BASE: 'http://127.0.0.1:9' }, SHIM ? SHIM.env : {});
// The three account entries as HELP lists them: a line that STARTS with the command at four spaces. (The word
// "login" also appears in older help prose, such as the autostart entry's "login entry".)
const ENTRY = /^ {4}(login|logout|whoami)\b/m;

// A child run that does not block this process's event loop, which the fake account server needs in order to answer.
function runAsync(args, home, extra) {
  return new Promise((resolve) => {
    const c = spawn(process.execPath, [BIN, ...args], { stdio: ['ignore', 'pipe', 'pipe'], env: childEnv(home, extra) });
    let out = '';
    c.stdout.on('data', (d) => { out += d; }); c.stderr.on('data', (d) => { out += d; });
    c.on('close', (status) => resolve({ status, out: strip(out) }));
  });
}

test('empty base: login, logout and whoami exit 0 with the closed sentence and create NOTHING under HOME', () => {
  for (const cmd of ['login', 'logout', 'whoami']) {
    const r = run([cmd]);
    assert.strictEqual(r.status, 0, cmd + '\n' + r.out);
    assert.strictEqual(r.out.trim(), CLOSED, cmd);
    assert.deepStrictEqual(fs.readdirSync(r.home), [], cmd + ' created files');
  }
  // Even `whoami --verify` and a password-shaped login argument: the closed answer, no network, nothing created.
  for (const args of [['whoami', '--verify'], ['login', '--password', 'x'], ['login', '--no-browser']]) {
    const r = run(args);
    assert.strictEqual(r.status, 0, args.join(' ')); assert.strictEqual(r.out.trim(), CLOSED);
    assert.deepStrictEqual(fs.readdirSync(r.home), []);
  }
});

test('empty base: `--help` lists none of the three; with a base the entries appear and NOTHING ELSE changes', () => {
  const closed = run(['--help']).out;
  assert.ok(!ENTRY.test(closed), 'the closed help lists an account command');
  assert.ok(!/\bwhoami\b|\blogout\b/.test(closed), 'the closed help mentions logout or whoami');
  const open = run(['--help'], null, OPEN).out;
  for (const cmd of ['login [--no-browser]', 'logout', 'whoami [--verify]']) assert.ok(open.includes(cmd), cmd + ' missing from the open help');
  // Remove the three entries from the open help: what is left is byte-identical to the closed help.
  const lines = open.split('\n');
  const first = lines.findIndex((l) => l.startsWith('    login'));
  const last = lines.findIndex((l) => l.startsWith('    whoami'));
  assert.ok(first > 0 && last > first);
  const rest = lines.slice(0, first).concat(lines.slice(last + 1)).join('\n');
  assert.strictEqual(rest, closed, 'the account entries are the ONLY difference between the open and the closed help');
});

test('a hostile base in the environment is treated as closed: no entries, closed sentence', () => {
  for (const base of ['https://account.cheaper.app.evil.test', 'https://x@account.cheaper.app', 'https://account.cheaper.app:444', 'http://evil.test:80']) {
    const h = run(['--help'], null, { CHEAPER_ACCOUNT_BASE: base });
    assert.ok(!ENTRY.test(h.out), base);
    const w = run(['whoami'], null, { CHEAPER_ACCOUNT_BASE: base });
    assert.strictEqual(w.out.trim(), CLOSED, base);
  }
  const off = run(['whoami'], null, Object.assign({ CHEAPER_ACCOUNT: '0' }, OPEN));
  assert.strictEqual(off.out.trim(), CLOSED, 'the kill switch');
});

test('`login --help`, `logout --help` and `whoami --help` print their own entry only when a base is in force', () => {
  const l = run(['login', '--help'], null, OPEN).out;
  assert.ok(l.includes('cheaper login') && l.includes('--no-browser') && l.includes('never here'));
  assert.ok(!l.includes('Install components'), 'no neighbouring entry');
  assert.ok(run(['whoami', '--help'], null, OPEN).out.includes('--verify'));
  assert.ok(run(['logout', '--help'], null, OPEN).out.includes('revoke'));
  const closed = run(['login', '--help']).out;
  assert.ok(closed.includes('Quickstart'), 'an unlisted command falls back to the full help');
});

test('open base: a password-shaped or unknown argument is refused with exit 1 and NOT echoed, before any keychain or network use', () => {
  for (const args of [['login', '--password', 'hunter2hunter2'], ['login', '-p', 'hunter2hunter2'], ['whoami', '--token', 'hunter2hunter2'], ['logout', 'hunter2hunter2']]) {
    const r = run(args, null, OPEN);
    assert.strictEqual(r.status, 1, args.join(' ') + '\n' + r.out);
    assert.ok(!r.out.includes('hunter2'), 'the argument was echoed: ' + r.out);
    assert.deepStrictEqual(fs.readdirSync(r.home), []);
  }
  if (SHIM) {
    assert.deepStrictEqual(SHIM.opens(), [], 'a browser launcher was reached');
    assert.deepStrictEqual(SHIM.calls(), [], 'the credential tool was reached before the argument check');
  }
});

test('install is unchanged by the account work: no-TTY `install` still exits 1 and installs nothing; an account base changes nothing about it', () => {
  for (const extra of [null, OPEN]) {
    const r = run(['install'], null, extra);
    assert.strictEqual(r.status, 1, r.out);
    assert.match(r.out, /No components selected/);
    assert.ok(!/log in|sign in|login|account/i.test(r.out.replace(/cheaper install --harness/g, '')), 'install mentioned an account:\n' + r.out);
    assert.deepStrictEqual(fs.readdirSync(r.home), [], 'nothing was installed');
  }
});

test('the dispatcher cases are exactly three lines and the account module is not loaded for other commands', () => {
  const src = fs.readFileSync(BIN, 'utf8');
  const m = /case 'login':\r?\n\s+case 'logout':\r?\n\s+case 'whoami':\r?\n\s+return require\('\.\.\/src\/account'\)\.run\(cmd, rest\);/.exec(src);
  assert.ok(m, 'the three case lines changed shape');
  assert.strictEqual((src.match(/require\('\.\.\/src\/account/g) || []).length, 2, 'only the help hook and the three cases require src/account');
  // `version` does not pull the account module in: its require is inside the cases.
  assert.strictEqual(run(['version']).status, 0);
});

const shimmed = process.platform === 'darwin' || process.platform === 'linux';
const e2e = shimmed ? test : test.skip;

e2e('e2e: login --no-browser, whoami offline, whoami --verify and logout through the real bin; the token is on the shim\'s stdin only', async () => {
  const server = await createFakeAccountServer().start();
  const home = tmp.tmpdir('acct-e2e-');
  const shim = installShim(path.join(home, 'shim'));
  const env = Object.assign({ CHEAPER_ACCOUNT_BASE: server.base }, shim.env);
  try {
    // --- login: parse the printed address, play the browser, wait for the exit ---------------------------------
    const child = spawn(process.execPath, [BIN, 'login', '--no-browser'], { stdio: ['ignore', 'pipe', 'pipe'], env: childEnv(home, env) });
    let out = '';
    child.stdout.on('data', (d) => { out += d; }); child.stderr.on('data', (d) => { out += d; });
    const exit = new Promise((res) => child.on('close', (code) => res(code)));
    let url = null;
    for (let i = 0; i < 200 && !url; i++) { await new Promise((q) => setTimeout(q, 25)); const m = /(http:\/\/127\.0\.0\.1:\d+\/authorize\?\S+)/.exec(strip(out)); if (m) url = m[1]; }
    assert.ok(url, 'the address was printed: ' + out);
    const cb = await server.approve(url);
    assert.strictEqual(cb.status, 200);
    assert.strictEqual(await exit, 0, out);
    assert.match(strip(out), /Signed in as tester@example\.com\./);

    const token = [...server.tokens.keys()][0];
    assert.ok(token && !strip(out).includes(token), 'the token was printed');
    const calls = shim.calls();
    assert.ok(calls.length >= 3, 'the shim was used');
    for (const c of calls) {
      assert.ok(!JSON.stringify(c.argv).includes(token), 'token in argv');
      assert.ok(!Object.values(c.env).some((v) => String(v).includes(token)), 'token in the child env');
      assert.ok(!JSON.stringify(c.env).includes('hunter2'));
    }
    const writes = calls.filter((c) => c.stdin && c.stdin.length);
    assert.ok(writes.length >= 1, 'non-empty companion: something was written on stdin');
    const items = Object.values(shim.items());
    assert.strictEqual(items.length, 1);
    assert.ok(items[0].startsWith('v1.'));
    assert.ok(!items[0].includes(token), 'the stored value is encoded, not the bare token');
    assert.ok(Buffer.from(items[0].slice(3).replace(/-/g, '+').replace(/_/g, '/'), 'base64').toString().includes(token), 'the encoded blob does carry it');
    // No token anywhere under HOME except the (encoded) fake keychain state inside the shim directory.
    const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(path.join(d, e.name)) : [path.join(d, e.name)]));
    for (const f of walk(home).filter((f) => !f.startsWith(path.join(home, 'shim')))) assert.ok(!fs.readFileSync(f, 'utf8').includes(token), 'token on disk in ' + f);
    assert.ok(fs.existsSync(path.join(home, '.cheaper', 'account', 'cli-state.json')), 'the non-secret device id file exists');
    assert.ok(!fs.existsSync(path.join(home, '.cheaper', 'config.json')) && !fs.existsSync(path.join(home, '.cheaper', 'dash.token')), 'config.json and dash.token are untouched');

    // --- whoami offline: ZERO requests ------------------------------------------------------------------------
    const before = server.requests.length;
    const w = spawnSync(process.execPath, [BIN, 'whoami'], { stdio: ['ignore', 'pipe', 'pipe'], encoding: 'utf8', env: childEnv(home, env) });
    assert.strictEqual(w.status, 0, w.stdout + w.stderr);
    assert.match(strip(w.stdout), /Signed in as tester@example\.com/);
    assert.strictEqual(server.requests.length, before, 'whoami made a request');

    // --- whoami --verify: one GET /me with the bearer ----------------------------------------------------------
    const v = await runAsync(['whoami', '--verify'], home, env);
    assert.strictEqual(v.status, 0, v.out);
    assert.strictEqual(server.reqs('/api/v1/me').length, 1);
    assert.strictEqual(server.reqs('/api/v1/me')[0].headers.authorization, 'Bearer ' + token);

    // --- logout --------------------------------------------------------------------------------------------------
    const lo = await runAsync(['logout'], home, env);
    assert.strictEqual(lo.status, 0, lo.out);
    assert.strictEqual(lo.out.trim(), 'Signed out.');
    assert.strictEqual(server.tokens.get(token).revoked, true);
    assert.deepStrictEqual(shim.items(), {}, 'the credential is gone');
    const after = spawnSync(process.execPath, [BIN, 'whoami'], { stdio: ['ignore', 'pipe', 'pipe'], encoding: 'utf8', env: childEnv(home, env) });
    assert.strictEqual(strip(after.stdout).trim(), 'Not signed in. Everything works without an account.');
  } finally { await server.stop(); }
});

e2e('e2e: with the credential tool missing from PATH the real bin refuses to log in: exit 1, no browser step, nothing written', async () => {
  const server = await createFakeAccountServer().start();
  const home = tmp.tmpdir('acct-nostore-');
  // A PATH with no `security` / `secret-tool`: only a directory holding a `node` stand-in is not needed, because the
  // bin is run by absolute node path; /nonexistent has nothing on it.
  try {
    const r = spawnSync(process.execPath, [BIN, 'login', '--no-browser'], { stdio: ['ignore', 'pipe', 'pipe'], encoding: 'utf8', timeout: 20000,
      env: childEnv(home, { CHEAPER_ACCOUNT_BASE: server.base, PATH: path.join(home, 'empty-path') }) });
    if (process.platform === 'darwin') {
      // macOS: `security` is invoked by name; with an empty PATH the spawn fails with ENOENT, so there is no store.
      assert.strictEqual(r.status, 1, r.stdout + r.stderr);
      assert.match(strip(r.stdout + r.stderr), /no OS keychain/);
      assert.strictEqual(server.requests.length, 0);
      assert.deepStrictEqual(fs.existsSync(path.join(home, '.cheaper')), false, 'nothing was written');
    } else {
      assert.strictEqual(r.status, 1, r.stdout + r.stderr);
      assert.match(strip(r.stdout + r.stderr), /no OS keychain/);
      assert.strictEqual(server.requests.length, 0);
    }
  } finally { await server.stop(); }
});

test.after(() => tmp.cleanup());
