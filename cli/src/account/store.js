'use strict';
// Where the CLI keeps its sign-in: the OS credential store, reached through a CHILD PROCESS that receives the secret
// on STDIN. Never argv (visible to every process through the process table), never an environment variable, never a
// file the CLI writes in the clear, never ~/.cheaper/config.json or dash.token.
//
//   macOS    `security -i` reads `add-generic-password ...` from stdin. Reads use `find-generic-password -w`.
//   Linux    `secret-tool store` reads the secret from stdin; `lookup` and `clear` for the rest.
//   Windows  PowerShell `-EncodedCommand` with the secret on stdin; DPAPI (ConvertFrom-SecureString) writes an
//            ENCRYPTED blob file under ~/.cheaper/account. The blob is bound to the Windows user; it is not
//            plaintext, and `uninstall --purge` removes it with the rest of ~/.cheaper.
//
// If there is no OS store at all, the CLI does NOT save a sign-in. `kind` is null then and save() refuses. There is
// no fallback file. Every save is READ BACK and compared: `security -i` can exit 0 after a command failed inside it,
// and a store that acknowledges is not a store that holds (acknowledgement is not effect).
//
// The stored value is `v1.` + base64url(JSON {token, account, device_id, base}). It is built here and decoded here;
// the token is never returned to a caller that prints.

const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');
const { KEYCHAIN_SERVICE, RX } = require('./config');

const PREFIX = 'v1.';

function b64url(s) { return Buffer.from(s, 'utf8').toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''); }
function unb64url(s) { return Buffer.from(String(s).replace(/-/g, '+').replace(/_/g, '/'), 'base64').toString('utf8'); }

function encodeBlob(o) { return PREFIX + b64url(JSON.stringify(o)); }

// Returns the validated credential object or null. Strict on what we use, tolerant of extra keys.
function decodeBlob(text) {
  if (typeof text !== 'string') return null;
  const t = text.trim();
  if (!t.startsWith(PREFIX) || !/^[A-Za-z0-9._-]+$/.test(t)) return null;
  let o;
  try { o = JSON.parse(unb64url(t.slice(PREFIX.length))); } catch (e) { return null; }
  if (!o || typeof o !== 'object' || o.v !== 1) return null;
  if (typeof o.token !== 'string' || !RX.deviceToken.test(o.token)) return null;
  if (typeof o.base !== 'string' || !o.base) return null;
  const a = o.account;
  if (!a || typeof a.email !== 'string' || !a.email || typeof a.id !== 'string') return null;
  if (o.device_id !== null && o.device_id !== undefined && !RX.deviceId.test(String(o.device_id))) return null;
  return { token: o.token, base: o.base, deviceId: o.device_id || null,
    account: { id: a.id, email: a.email, emailVerified: a.emailVerified === true } };
}

// Default process runner: synchronous, secret on stdin only, no env override (so nothing is added to the child's
// environment), bounded in time and output. Returns {status, stdout, stderr, error}.
function defaultRun(cmd, args, opts) {
  const o = opts || {};
  const r = spawnSync(cmd, args, {
    input: o.input === undefined ? undefined : o.input,
    encoding: 'utf8',
    timeout: o.timeout || 15000,
    maxBuffer: 1024 * 1024,
    windowsHide: true,
    stdio: ['pipe', 'pipe', 'pipe'],
  });
  return { status: r.status, stdout: r.stdout || '', stderr: r.stderr || '', error: r.error || null };
}

const quoteSec = (s) => '"' + String(s).replace(/\\/g, '\\\\').replace(/"/g, '\\"') + '"';

function psQuote(s) { return "'" + String(s).replace(/'/g, "''") + "'"; }
function psEncoded(script) { return Buffer.from(script, 'utf16le').toString('base64'); }

function createStore(o) {
  o = o || {};
  const platform = o.platform || process.platform;
  const run = o.run || defaultRun;
  const user = o.user || (function () { try { return os.userInfo().username; } catch (e) { return 'cheaper'; } })();
  const blobPath = o.blobPath || path.join(os.homedir(), '.cheaper', 'account', 'cli-credential.dpapi');
  const svc = KEYCHAIN_SERVICE;
  const PS = ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass'];
  let kindCache;

  const missing = (r) => !!(r && r.error && (r.error.code === 'ENOENT' || r.error.code === 'EACCES'));

  function detect() {
    if (kindCache !== undefined) return kindCache;
    if (platform === 'darwin') {
      kindCache = missing(run('security', ['help'], { timeout: 8000 })) ? null : 'macos-keychain';
    } else if (platform === 'linux') {
      kindCache = missing(run('secret-tool', ['lookup', 'service', svc + '-probe', 'account', user], { timeout: 8000 })) ? null : 'secret-service';
    } else if (platform === 'win32') {
      kindCache = missing(run('powershell.exe', [...PS, '-EncodedCommand', psEncoded('exit 0')], { timeout: 15000 })) ? null : 'dpapi';
    } else kindCache = null;
    return kindCache;
  }

  function rawLoad() {
    const kind = detect();
    if (kind === 'macos-keychain') {
      const r = run('security', ['find-generic-password', '-a', user, '-s', svc, '-w']);
      return r.status === 0 && !r.error ? r.stdout.replace(/\r?\n$/, '') : null;
    }
    if (kind === 'secret-service') {
      const r = run('secret-tool', ['lookup', 'service', svc, 'account', user]);
      return r.status === 0 && !r.error ? r.stdout.replace(/\r?\n$/, '') : null;
    }
    if (kind === 'dpapi') {
      if (!fs.existsSync(blobPath)) return null;
      const script = '$ErrorActionPreference="Stop";'
        + '$t=(Get-Content -LiteralPath ' + psQuote(blobPath) + ' -Raw).Trim();'
        + '$s=ConvertTo-SecureString $t;'
        + '$b=[Runtime.InteropServices.Marshal]::SecureStringToBSTR($s);'
        + '[Console]::Out.Write([Runtime.InteropServices.Marshal]::PtrToStringBSTR($b))';
      const r = run('powershell.exe', [...PS, '-EncodedCommand', psEncoded(script)]);
      return r.status === 0 && !r.error ? r.stdout.trim() : null;
    }
    return null;
  }

  function rawSave(value) {
    const kind = detect();
    if (kind === 'macos-keychain') {
      // The secret travels on stdin as one interactive command. The value is base64url text, so it needs no
      // escaping beyond the quotes; the user name is quoted and escaped.
      const line = 'add-generic-password -U -a ' + quoteSec(user) + ' -s ' + quoteSec(svc) + ' -w ' + quoteSec(value) + '\n';
      const r = run('security', ['-i'], { input: line });
      return r.status === 0 && !r.error;
    }
    if (kind === 'secret-service') {
      const r = run('secret-tool', ['store', '--label=Cheaper account', 'service', svc, 'account', user], { input: value });
      return r.status === 0 && !r.error;
    }
    if (kind === 'dpapi') {
      fs.mkdirSync(path.dirname(blobPath), { recursive: true, mode: 0o700 });
      const script = '$ErrorActionPreference="Stop";'
        + '$v=[Console]::In.ReadToEnd().Trim();'
        + '$s=ConvertTo-SecureString $v -AsPlainText -Force;'
        + 'ConvertFrom-SecureString $s | Set-Content -LiteralPath ' + psQuote(blobPath) + ' -Encoding ASCII';
      const r = run('powershell.exe', [...PS, '-EncodedCommand', psEncoded(script)], { input: value });
      return r.status === 0 && !r.error;
    }
    return false;
  }

  function rawClear() {
    const kind = detect();
    if (kind === 'macos-keychain') {
      run('security', ['delete-generic-password', '-a', user, '-s', svc]);
    } else if (kind === 'secret-service') {
      run('secret-tool', ['clear', 'service', svc, 'account', user]);
    } else if (kind === 'dpapi') {
      try { fs.rmSync(blobPath, { force: true }); } catch (e) { /* the read-back below reports it */ }
    }
  }

  return {
    // null when this computer has no OS credential store the CLI can use.
    get kind() { return detect(); },
    // Returns the decoded credential or null (absent, unreadable or corrupt: all mean "not signed in").
    load() { return decodeBlob(rawLoad()); },
    // Saves and READS BACK. Returns true only when the store holds exactly what was written.
    save(cred) {
      if (!detect()) return false;
      const value = encodeBlob({ v: 1, token: cred.token, base: cred.base, device_id: cred.deviceId || null,
        account: { id: cred.account.id, email: cred.account.email, emailVerified: cred.account.emailVerified === true } });
      if (!rawSave(value)) return false;
      return rawLoad() === value;
    },
    // Deletes and READS BACK. Returns true when nothing is stored afterwards.
    clear() {
      if (!detect()) return true;
      rawClear();
      return rawLoad() === null;
    },
  };
}

module.exports = { createStore, encodeBlob, decodeBlob, defaultRun, PREFIX };
