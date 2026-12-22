'use strict';
// `cheaper login`, `cheaper logout`, `cheaper whoami`: the OPTIONAL account, CLI side (design 8, errata D2).
//
// What this module guarantees (each pinned in cli/test/account-*.test.js):
//   * Nothing here is reachable until an account base is in force. With the packaged empty base, every command
//     answers "Cheaper accounts are not open yet. Everything works without one." and exits 0 without a network
//     call or a child process.
//   * There is NO password argument and NO password prompt: this file never reads stdin and never takes an email or
//     a password. The password is typed on the account web page, in the system browser.
//   * The sign-in is PKCE S256 over a one-shot 127.0.0.1 listener (loopback.js), client id `cheaper-cli`.
//   * The token is kept only in the OS credential store (store.js), through a child process that gets it on stdin.
//     With no OS store, nothing is saved and login fails; there is no file fallback.
//   * The token is never printed, logged, put in argv or in the environment. Sentences shown to the user are fixed
//     text keyed by error code (client.js), never a server message.
//   * logout and uninstall revoke best effort (3 s) and then delete the local credential; both work offline.
//   * whoami reads local state only; `--verify` is the one call that asks the service.

const fs = require('fs');
const path = require('path');
const { c } = require('../util');
const P = require('../paths');
const cfg = require('./config');
const clientMod = require('./client');
const loopbackMod = require('./loopback');
const pkceMod = require('./pkce');
const { createStore } = require('./store');
const { openUrl } = require('./opener');

const CLOSED = 'Cheaper accounts are not open yet. Everything works without one.';
const SIGNED_OUT = 'Not signed in. Everything works without an account.';

// Terminal-safe text: no control characters or escape sequences from a server-provided string.
const safeText = (s) => String(s).replace(/[\u0000-\u001f\u007f-\u009f]/g, '?');

function accountDir() { return path.join(P.CHEAPER_DIR, 'account'); }

// The NON-SECRET device id the server minted, kept so a sign-out then sign-in re-uses the same device row (errata A4).
// ~/.cheaper/account/cli-state.json: {"v":1,"device_id":"dev_..."}; directory 0700, file 0600, never a symlink, atomic.
function readDeviceId(dir) {
  try {
    const f = path.join(dir || accountDir(), 'cli-state.json');
    if (fs.lstatSync(f).isSymbolicLink()) return null;
    const j = JSON.parse(fs.readFileSync(f, 'utf8'));
    return j && j.v === 1 && typeof j.device_id === 'string' && cfg.RX.deviceId.test(j.device_id) ? j.device_id : null;
  } catch (e) { return null; }
}

function writeDeviceId(id, dir) {
  try {
    if (!cfg.RX.deviceId.test(String(id))) return false;
    const d = dir || accountDir();
    fs.mkdirSync(d, { recursive: true, mode: 0o700 });
    const f = path.join(d, 'cli-state.json');
    try { if (fs.lstatSync(f).isSymbolicLink()) return false; } catch (e) { /* absent is fine */ }
    const tmp = f + '.' + process.pid + '.tmp';
    fs.writeFileSync(tmp, JSON.stringify({ v: 1, device_id: id }) + '\n', { mode: 0o600 });
    fs.renameSync(tmp, f);
    return true;
  } catch (e) { return false; }
}

function makeDeps(over) {
  const o = over || {};
  const env = o.env || process.env;
  const base = o.base !== undefined ? o.base : cfg.resolveBase(env);
  return {
    env, base,
    store: o.store || createStore(o.storeOptions),
    client: o.client || clientMod,
    loopback: o.loopback || loopbackMod,
    pkce: o.pkce || pkceMod,
    open: o.open || openUrl,
    out: o.out || ((s) => console.log(s)),
    err: o.err || ((s) => console.error(s)),
    stateDir: o.stateDir || null,
    platform: o.platform || process.platform,
    loginTimeoutMs: o.loginTimeoutMs,
    signal: o.signal !== undefined ? o.signal : process,
  };
}

const say = (d, lines) => { for (const l of [].concat(lines)) d.out('  ' + l); };
const fail = (d, lines) => { for (const l of [].concat(lines)) d.err('  ' + c.red(l)); };

function closed(d) { say(d, CLOSED); return 0; }

// Stored credential, only when it was issued for the base now in force.
function current(d) {
  const cred = d.store.load();
  return cred && cred.base === d.base ? cred : null;
}

async function login(argv, d) {
  if (!d.base) return closed(d);
  // The only option is --no-browser. Anything else is refused WITHOUT being echoed: a user who types a password
  // as an argument must not see it printed back.
  if (argv.some((a) => a !== '--no-browser')) {
    fail(d, ['`cheaper login` takes no options except --no-browser.',
      'Passwords are typed on the web page that opens, never here.']);
    return 1;
  }
  const noBrowser = argv.includes('--no-browser');

  // No OS credential store means no saved sign-in, so do not start one: nothing is issued, nothing to revoke.
  if (!d.store.kind) {
    fail(d, ['This computer has no OS keychain Cheaper can use, so it cannot keep a sign-in. Nothing was saved.']);
    return 1;
  }
  const existing = current(d);
  if (existing) {
    say(d, ['Already signed in as ' + safeText(existing.account.email) + '.', 'Run `cheaper logout` first to use a different account.']);
    return 0;
  }

  const k = d.pkce.generate();
  let lb;
  try { lb = await d.loopback.listen({ state: k.state, timeoutMs: d.loginTimeoutMs }); }
  catch (e) { fail(d, ['Could not open a local port to finish signing in.']); return 1; }

  const q = new URLSearchParams({
    response_type: 'code', client_id: cfg.CLIENT_ID, redirect_uri: lb.redirectUri, state: k.state,
    code_challenge: k.challenge, code_challenge_method: 'S256', platform: cfg.platformEnum(d.platform),
  });
  const authUrl = d.base + '/authorize?' + q.toString();

  let interrupted = false;
  const onInt = () => { interrupted = true; lb.close(); };
  if (d.signal && d.signal.once) d.signal.once('SIGINT', onInt);
  const done = () => { if (d.signal && d.signal.removeListener) d.signal.removeListener('SIGINT', onInt); };

  if (noBrowser) {
    say(d, ['Open this address in a browser on this computer to finish signing in:', '', '  ' + authUrl, '',
      'Waiting for you (up to 10 minutes). Press Ctrl-C to cancel.']);
  } else {
    say(d, ['Opening your browser to finish signing in. Type your email and password there.']);
    const showFallback = () => say(d, ['Could not open a browser. Open this address in one on this computer:', '', '  ' + authUrl, '']);
    let opened = false;
    // The opener reports a missing launcher asynchronously (xdg-open on a headless box), through the second argument.
    try { opened = d.open(authUrl, showFallback) !== false; } catch (e) { opened = false; }
    if (!opened) showFallback();
    say(d, ['Waiting for you (up to 10 minutes). Press Ctrl-C to cancel.']);
  }

  const r = await lb.result;
  done();
  if (interrupted || r.cancelled) { fail(d, ['Sign-in cancelled.']); return 1; }
  if (r.timeout) { fail(d, ['Sign-in timed out. Run `cheaper login` to try again.']); return 1; }
  if (r.denied) { fail(d, ['Sign-in was cancelled in the browser.']); return 1; }

  const x = await d.client.exchangeCode({ base: d.base, code: r.code, verifier: k.verifier, redirectUri: lb.redirectUri,
    deviceId: readDeviceId(d.stateDir), platform: d.platform });
  if (!x.ok) {
    if (x.strayToken) await d.client.revoke({ base: d.base, token: x.strayToken, timeoutMs: cfg.REVOKE_TIMEOUT_MS });
    fail(d, [x.message, 'Run `cheaper login` to try again.']);
    return 1;
  }
  writeDeviceId(x.device.id, d.stateDir);   // non-secret; lets a later sign-in re-use this device row

  const saved = d.store.save({ token: x.token, base: d.base, deviceId: x.device.id, account: x.account });
  if (!saved) {
    // The token exists on the server but cannot be kept here. Give it back rather than leave it orphaned.
    const rv = await d.client.revoke({ base: d.base, token: x.token, timeoutMs: cfg.REVOKE_TIMEOUT_MS });
    fail(d, ['Cheaper could not save your sign-in to the OS keychain, so nothing was saved.'
      + (rv.ok ? ' This computer\'s access was revoked.' : ' Remove this computer at ' + d.base + '/account.')]);
    return 1;
  }
  say(d, ['Signed in as ' + safeText(x.account.email) + '.'
    + (x.account.emailVerified ? '' : ' Your email is not confirmed yet; check your inbox.')]);
  return 0;
}

async function logout(argv, d) {
  if (!d.base) return closed(d);
  if (argv.length) { fail(d, ['`cheaper logout` takes no options.']); return 1; }
  const cred = d.store.load();
  if (!cred) { say(d, SIGNED_OUT); return 0; }
  // Revoke only against an origin this client would accept, never one read back from storage unchecked.
  const target = cfg.validateBase(cred.base);
  let revoked = false;
  if (target) revoked = (await d.client.revoke({ base: target, token: cred.token, timeoutMs: cfg.REVOKE_TIMEOUT_MS })).ok;
  if (!d.store.clear()) {
    fail(d, ['Could not remove the saved sign-in from the OS keychain.'
      + (revoked ? '' : ' Revoke this computer at ' + (target || d.base) + '/account.')]);
    return 1;
  }
  say(d, ['Signed out.']);
  if (!revoked) say(d, ['Could not reach the account service to revoke this computer. Its access ends on its own,',
    'or remove it at ' + (target || d.base) + '/account.']);
  return 0;
}

async function whoami(argv, d) {
  if (!d.base) return closed(d);
  const verify = argv.includes('--verify');
  if (argv.some((a) => a !== '--verify')) { fail(d, ['`cheaper whoami` takes only --verify.']); return 1; }
  const cred = current(d);
  if (!cred) { say(d, SIGNED_OUT); return 0; }
  const show = (a) => say(d, ['Signed in as ' + safeText(a.email), 'Email confirmed: ' + (a.emailVerified ? 'yes' : 'no')]);
  if (!verify) { show(cred.account); return 0; }
  const m = await d.client.me({ base: d.base, token: cred.token });
  if (m.ok) {
    show(m.account);
    say(d, ['Checked with the account service just now.']);
    return 0;
  }
  if (m.code === 'unauthorized') {
    d.store.clear();
    fail(d, ['This sign-in has expired or was removed. Run `cheaper login` to sign in again.']);
    return 1;
  }
  fail(d, [m.message + ' Showing what is saved on this computer:']);
  show(cred.account);
  return 1;
}

const COMMANDS = { login, logout, whoami };

// Dispatcher entry used by bin/cheaper.js. Sets the exit code; never throws.
async function run(command, argv, over) {
  const d = makeDeps(over);
  const fn = COMMANDS[command];
  let code = 1;
  try { code = fn ? await fn(argv || [], d) : 1; }
  catch (e) { fail(d, ['Something went wrong. Nothing was changed.']); code = 1; }
  process.exitCode = code;
  return code;
}

// `cheaper uninstall` / `--purge`: when a credential exists and a base is in force, a best-effort 3-second revoke,
// then the local credential is deleted. Silent (null) when there is no base or no credential, and then it opens no
// socket (test: cli/test/account-uninstall.test.js).
async function uninstallSignOut(over) {
  const d = makeDeps(over);
  if (!d.base) return null;
  let cred = null;
  try { cred = d.store.load(); } catch (e) { cred = null; }
  if (!cred) return null;
  const target = cfg.validateBase(cred.base);
  let revoked = false;
  if (target) revoked = (await d.client.revoke({ base: target, token: cred.token, timeoutMs: cfg.REVOKE_TIMEOUT_MS })).ok;
  const where = (target || d.base) + '/account';
  if (!d.store.clear()) {
    return { ok: false, msg: 'account -> could not remove the saved sign-in from the OS keychain; delete the "cheaper-account" item by hand'
      + (revoked ? '' : ' and revoke this computer at ' + where) };
  }
  return { ok: true, msg: revoked ? 'account -> signed out (this computer was revoked on the server)'
    : 'account -> signed out here; the account service could not be reached, so revoke this computer at ' + where };
}

// Purge path of the synchronous uninstall(): local only, no network, silent.
function clearCredentialSync(over) {
  try {
    const d = makeDeps(over);
    if (!d.base) return false;
    return d.store.clear();
  } catch (e) { return false; }
}

module.exports = { run, login, logout, whoami, uninstallSignOut, clearCredentialSync, makeDeps, readDeviceId, writeDeviceId,
  safeText, CLOSED, SIGNED_OUT };
