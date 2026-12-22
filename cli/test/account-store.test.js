'use strict';
// store.js: the OS credential store through a child process. The fake runner records every call, so the tests can
// assert the secret travels on STDIN ONLY (never argv, never env), that every save is read back, and that with no OS
// store nothing is saved.

const test = require('node:test');
const tmp = require('./helpers/tmp');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { createStore, encodeBlob, decodeBlob } = require('../src/account/store');
const { createFakeRunner, installShim } = require('./helpers/fake-keychain');
const { spawnSync } = require('child_process');

const TOKEN = 'chd_' + 'Qw3rTy5uIo7pAs9dFg1hJk3lZx5cVb7nMq9wEr1tYuI';   // 4 + 43 characters
const CRED = { token: TOKEN, base: 'https://account.cheaper.app', deviceId: 'dev_Z9x8C7v6B5n4M3a2',
  account: { id: 'acc_Q1w2E3r4T5y6U7i8', email: 'a@example.com', emailVerified: true } };

const mk = (platform, flags, extra) => {
  const fr = createFakeRunner(platform, flags);
  const dir = tmp.tmpdir('acct-store-');
  const store = createStore(Object.assign({ platform, run: fr.run, user: 'tester', blobPath: path.join(dir, 'cli-credential.dpapi') }, extra));
  return { fr, store, dir };
};

for (const platform of ['darwin', 'linux', 'win32']) {
  test(`${platform}: save then load round-trips, and the token was only ever on stdin`, () => {
    const { fr, store } = mk(platform);
    assert.ok(store.kind, 'a store was detected');
    assert.strictEqual(store.save(CRED), true);
    const back = store.load();
    assert.deepStrictEqual(back, { token: TOKEN, base: CRED.base, deviceId: CRED.deviceId, account: CRED.account });
    // The secret appears in exactly the stdin of the write call(s) and nowhere else.
    const withToken = fr.calls.filter((c) => JSON.stringify(c.args).includes(TOKEN) || JSON.stringify(Object.assign({}, c.opts, { input: undefined })).includes(TOKEN));
    assert.deepStrictEqual(withToken.map((c) => c.cmd), [], 'the token reached argv or opts: ' + JSON.stringify(withToken.map((c) => [c.cmd, c.args])));
    const wrote = fr.calls.filter((c) => typeof c.input === 'string' && c.input.length > 0);
    assert.ok(wrote.length >= 1, 'non-empty companion: something was written to stdin');
    // The blob is base64url JSON of the credential, so the raw token text is inside the encoded stdin only as base64.
    for (const c of fr.calls) {
      assert.strictEqual(c.opts.env, undefined, 'no env override is passed to the child');
      assert.ok(!/token/i.test(JSON.stringify(c.args)), 'argv mentions a token: ' + JSON.stringify(c.args));
    }
  });

  test(`${platform}: the store READS BACK a save; a store that acknowledges but does not hold is a failed save`, () => {
    const { store } = mk(platform, { failSave: true });
    assert.strictEqual(store.save(CRED), false, 'acknowledged but nothing stored must not count as saved');
    assert.strictEqual(store.load(), null);
  });

  test(`${platform}: a store that refuses the write is a failed save`, () => {
    const { store } = mk(platform, { errorSave: true });
    assert.strictEqual(store.save(CRED), false);
  });

  test(`${platform}: clear deletes and reads back; a store that will not delete reports failure`, () => {
    const a = mk(platform);
    assert.strictEqual(a.store.save(CRED), true);
    assert.ok(a.store.load(), 'precondition: stored');
    assert.strictEqual(a.store.clear(), true);
    assert.strictEqual(a.store.load(), null);
    if (platform !== 'win32') {
      const b = mk(platform, { failClear: true });
      assert.strictEqual(b.store.save(CRED), true);
      assert.strictEqual(b.store.clear(), false, 'still stored after clear: must report it');
      assert.ok(b.store.load(), 'it really is still there');
    }
  });
}

test('macOS: the interactive command is one add-generic-password on stdin, quoted, with the stored account and service', () => {
  const { fr, store } = mk('darwin');
  store.save(CRED);
  const add = fr.calls.find((c) => c.cmd === 'security' && c.args[0] === '-i');
  assert.ok(add, 'security -i was used');
  assert.deepStrictEqual(add.args, ['-i'], 'nothing but -i on the command line');
  assert.match(add.input, /^add-generic-password -U -a "tester" -s "cheaper-account" -w "v1\.[A-Za-z0-9_-]+"\n$/);
  // The stored value never begins with '-' (it would be parsed as an option).
  assert.ok(!/-w "-/.test(add.input));
});

test('macOS: a user name with a quote or a backslash is escaped, not injected', () => {
  const { fr, store } = mk('darwin', null, { user: 'te"st\\er' });
  store.save(CRED);
  const add = fr.calls.find((c) => c.args[0] === '-i');
  assert.ok(add.input.includes('-a "te\\"st\\\\er"'), add.input.slice(0, 80));
});

test('Linux: secret-tool store gets the secret on stdin only', () => {
  const { fr, store } = mk('linux');
  store.save(CRED);
  const st = fr.calls.find((c) => c.args[0] === 'store');
  assert.ok(st && st.input.startsWith('v1.'));
  assert.deepStrictEqual(st.args.slice(1), ['--label=Cheaper account', 'service', 'cheaper-account', 'account', 'tester']);
});

test('Windows: PowerShell gets an -EncodedCommand with the secret on stdin, and the blob on disk is not the plaintext', () => {
  const { fr, store, dir } = mk('win32');
  assert.strictEqual(store.save(CRED), true);
  const save = fr.calls.find((c) => c.cmd === 'powershell.exe' && typeof c.input === 'string' && c.input.startsWith('v1.'));
  assert.ok(save, 'a save call carried the secret on stdin');
  assert.ok(save.args.includes('-EncodedCommand'));
  assert.ok(!save.args.join(' ').includes(save.input), 'the secret is not in the command line');
  const script = Buffer.from(save.args[save.args.indexOf('-EncodedCommand') + 1], 'base64').toString('utf16le');
  assert.match(script, /ConvertFrom-SecureString/);
  assert.ok(!script.includes(TOKEN) && !script.includes(save.input), 'the script text carries no secret');
  const blob = fs.readFileSync(path.join(dir, 'cli-credential.dpapi'), 'utf8');
  assert.ok(!blob.includes(TOKEN) && !blob.includes('v1.'), 'the blob on disk is not the plaintext secret');
});

test('NO OS store (an unsupported platform, or the tool missing): kind is null, save refuses, load is null, clear is a no-op success', () => {
  for (const platform of ['freebsd', 'aix']) {
    const { fr, store } = mk(platform);
    assert.strictEqual(store.kind, null);
    assert.strictEqual(store.save(CRED), false);
    assert.strictEqual(store.load(), null);
    assert.strictEqual(store.clear(), true);
    assert.ok(fr.calls.every((c) => !JSON.stringify(c).includes(TOKEN)));
  }
  // The tool is missing on a supported platform: the runner reports ENOENT.
  const missing = createStore({ platform: 'linux', user: 'u', run: () => ({ status: null, stdout: '', stderr: '', error: Object.assign(new Error('x'), { code: 'ENOENT' }) }) });
  assert.strictEqual(missing.kind, null);
  assert.strictEqual(missing.save(CRED), false);
  // Non-empty companion: with the tool present the same call saves.
  assert.strictEqual(mk('linux').store.save(CRED), true);
});

test('there is no file fallback: with no OS store, saving writes nothing to disk', () => {
  const dir = tmp.tmpdir('acct-nofile-');
  const store = createStore({ platform: 'freebsd', run: createFakeRunner('freebsd').run, user: 'u', blobPath: path.join(dir, 'x') });
  assert.strictEqual(store.save(CRED), false);
  assert.deepStrictEqual(fs.readdirSync(dir), []);
});

test('decodeBlob accepts only a well-formed credential; corrupt or hostile values read as "not signed in"', () => {
  const good = encodeBlob({ v: 1, token: TOKEN, base: CRED.base, device_id: CRED.deviceId, account: CRED.account });
  assert.ok(decodeBlob(good));
  const bad = [undefined, null, '', 'v1.', 'v2.' + good.slice(3), good.slice(0, -4), good + '!', 'v1.' + Buffer.from('{"v":1}').toString('base64'),
    encodeBlob({ v: 1, token: 'chd_short', base: CRED.base, account: CRED.account }),
    encodeBlob({ v: 1, token: TOKEN, base: '', account: CRED.account }),
    encodeBlob({ v: 1, token: TOKEN, base: CRED.base, account: { id: 'a' } }),
    encodeBlob({ v: 2, token: TOKEN, base: CRED.base, account: CRED.account }),
    encodeBlob({ v: 1, token: TOKEN, base: CRED.base, device_id: 'not-a-device', account: CRED.account })];
  for (const b of bad) assert.strictEqual(decodeBlob(b), null, String(b).slice(0, 40));
});

test('a corrupt value in the store reads as not signed in (load is null), never as a crash', () => {
  const { fr, store } = mk('darwin');
  fr.state.items['tester\u0000cheaper-account'] = 'garbage';
  assert.strictEqual(store.load(), null);
});

// ---- the owner's release-time smoke script, exercised against the PATH shim ---------------------------------------
const shimmed = process.platform === 'darwin' || process.platform === 'linux';
const withShim = shimmed ? test : test.skip;
const SMOKE = path.join(__dirname, '..', '..', 'scripts', 'account_keychain_smoke.js');

function smoke(flags) {
  const dir = tmp.tmpdir('acct-smoke-');
  const shim = installShim(path.join(dir, 'shim'));
  const env = Object.assign({}, process.env, shim.env, flags ? { FAKE_KEYCHAIN_FLAGS: JSON.stringify(flags) } : {});
  const r = spawnSync(process.execPath, [SMOKE], { encoding: 'utf8', env, timeout: 60000 });
  return { r, shim, out: (r.stdout || '') + (r.stderr || '') };
}

withShim('smoke script: a working store passes every step, never prints a token, and leaves nothing behind', () => {
  const { r, shim, out } = smoke(null);
  assert.strictEqual(r.status, 0, out);
  assert.match(out, /PASS save/); assert.match(out, /PASS read back the same credential/); assert.match(out, /PASS delete/);
  assert.match(out, /All steps passed/);
  assert.ok(!/chd_/.test(out), 'the smoke script printed a token');
  assert.deepStrictEqual(shim.items(), {}, 'the throwaway item was deleted');
  assert.ok(shim.calls().some((c) => c.stdin && c.stdin.startsWith('add-generic-password') || c.name === 'secret-tool' && c.stdin), 'the secret went on stdin (non-empty companion)');
});

withShim('smoke script: a store that acknowledges a write but does not hold it FAILS (exit 1, named step)', () => {
  const { r, out } = smoke({ failSave: true });
  assert.strictEqual(r.status, 1, out);
  assert.match(out, /FAIL save/);
  assert.match(out, /unverified for the CLI sign-in/);
});

withShim('smoke script: a store that will not delete FAILS the delete step', () => {
  const { r, out } = smoke({ failClear: true });
  assert.strictEqual(r.status, 1, out);
  assert.match(out, /FAIL delete/);
});

test.after(() => tmp.cleanup());
