#!/usr/bin/env node
'use strict';
// THE OWNER'S KEYCHAIN SMOKE TEST (a release-time step, docs/account/2026-12-21-account-overview.md).
//
// Runs the CLI's real credential store once, on THIS machine, against its real OS store (macOS `security -i`, Linux
// `secret-tool`, Windows DPAPI through PowerShell), with a throwaway item whose account name is random and whose
// secret is a random fake token. It saves, reads back, deletes, and reads back again, and prints PASS or FAIL per
// step. It never prints the token and never touches a real sign-in (a different account name than any real user).
//
//   node scripts/account_keychain_smoke.js
//
// Exit 0 only when every step passed. On macOS a keychain prompt may appear the first time; allow it, or run it from
// a logged-in desktop session. The automated tests use fake credential tools; THIS script is how a human proves the
// real ones, so until it has been run on an OS the claim for that OS is `unverified`.

const { createStore } = require('../cli/src/account/store');
const { randomToken } = require('../cli/src/account/pkce');

const user = 'cheaper-smoke-' + randomToken(6);
const token = 'chd_' + randomToken(32);
const cred = { token, base: 'https://account.cheaper.app', deviceId: 'dev_smoketest0001',
  account: { id: 'acc_smoketest', email: 'smoke@example.com', emailVerified: false } };

let failed = 0;
const step = (name, ok, note) => { if (!ok) failed++; console.log((ok ? 'PASS ' : 'FAIL ') + name + (note ? ' (' + note + ')' : '')); };

const store = createStore({ user });
console.log('platform: ' + process.platform + '; store: ' + (store.kind || 'none'));
if (!store.kind) {
  step('an OS credential store exists on this computer', false, 'the CLI will refuse to sign in here; that is the designed behaviour');
  process.exit(1);
}
step('an OS credential store exists', true, store.kind);
step('save (the secret goes to the tool on stdin)', store.save(cred) === true);
const back = store.load();
step('read back the same credential', !!back && back.token === token && back.account.email === 'smoke@example.com');
step('delete', store.clear() === true);
step('read back after delete is empty', store.load() === null);
console.log(failed ? `\n${failed} step(s) FAILED: this OS is unverified for the CLI sign-in.` : '\nAll steps passed on this OS.');
process.exit(failed ? 1 : 0);
