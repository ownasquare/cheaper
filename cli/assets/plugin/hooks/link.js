'use strict';
// The address check, and the only code that edits Claude's address
// (spec 002, contracts/connect.md "Undoing" and "Address check in the hooks").
//
// One file, built-ins only: it has to work when the rest of Cheaper has been deleted.
// Nothing here prints; check() returns the one line a hook may show.

const fs = require('fs');
const os = require('os');
const path = require('path');

const PROVIDER = 'https://api.anthropic.com';
const KEY = 'ANTHROPIC_BASE_URL';
const DEFAULT_PORT = 8787;
const FRONT_DOOR_MS = 1000;
const PROVIDER_MS = 800;
const PROVIDER_AFTER_MS = 300;
const LOCK_STALE_MS = 10_000;
const START_EVERY_MS = 10 * 60_000;

function context(o = {}) {
  const env = o.env || process.env;
  return {
    env,
    cheaperDir: o.cheaperDir || path.join(os.homedir(), '.cheaper'),
    settingsFile: o.settingsFile || null,
    provider: o.provider || PROVIDER,
    now: o.now || Date.now,
    beforeRename: o.beforeRename || null,
    provenPort: o.provenPort || null,
  };
}

// ---- files --------------------------------------------------------------------

function readText(file) {
  try { return fs.readFileSync(file, 'utf8'); } catch (e) { return e.code === 'ENOENT' ? null : undefined; }
}

function parseObject(text) {
  try {
    const v = JSON.parse(String(text).replace(/^\uFEFF/, ''));
    return v && typeof v === 'object' && !Array.isArray(v) ? v : null;
  } catch { return null; }
}

function writeAtomic(file, text, mode, beforeRename) {
  const tmp = `${file}.tmp-${process.pid}`;
  try {
    fs.writeFileSync(tmp, text, { mode });
    fs.chmodSync(tmp, mode); // the umask may have narrowed it
    if (beforeRename && beforeRename() === false) return false;
    fs.renameSync(tmp, file);
    return true;
  } finally {
    try { fs.unlinkSync(tmp); } catch { /* renamed, or never written */ }
  }
}

function connectionFile(c) { return path.join(c.cheaperDir, 'connect.json'); }

function readConnection(c) {
  const all = parseObject(readText(connectionFile(c)));
  return all && all.claude && typeof all.claude === 'object' ? all : null;
}

function saveConnection(c, change) {
  const all = readConnection(c);
  if (!all) return;
  Object.assign(all.claude, change);
  writeAtomic(connectionFile(c), `${JSON.stringify(all, null, 2)}\n`, 0o600);
}

function settingsPath(c, connection) {
  return (connection && connection.claude.settings_file) || c.settingsFile
    || path.join(c.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude'), 'settings.json');
}

// The address in the settings file: { state: 'ok' | 'absent' | 'invalid', value }.
function readAddress(file) {
  const text = readText(file);
  if (text === null) return { state: 'absent', value: null };
  const s = parseObject(text);
  if (!s || (s.env !== undefined && (!s.env || typeof s.env !== 'object' || Array.isArray(s.env))))
    return { state: 'invalid', value: null };
  const v = s.env && s.env[KEY];
  return { state: 'ok', value: typeof v === 'string' ? v : null };
}

// ---- whose address is it -------------------------------------------------------

// The only form connect writes is http://127.0.0.1:<port>.
function loopbackPort(value) {
  const m = /^http:\/\/127\.0\.0\.1:(\d{1,5})\/?$/.exec(String(value || ''));
  return m && Number(m[1]) <= 65535 ? Number(m[1]) : null;
}

// The ports Cheaper has recorded for itself. Both files stay behind a dead gateway.
function knownPorts(c) {
  const runtime = parseObject(readText(path.join(c.cheaperDir, 'run', 'runtime.json')));
  const pid = /^port=(\d+)$/m.exec(readText(path.join(c.cheaperDir, 'gateway.pid')) || '');
  return [runtime && runtime.front_door && runtime.front_door.port, pid && pid[1], c.env.CHEAPER_PORT]
    .map(Number).filter((p) => Number.isInteger(p) && p > 0 && p <= 65535);
}

// provenPort: nothing listens on it, or Cheaper answered there. A port nobody recorded is
// still ours then: leaving a dead one in place breaks Claude.
function isOurs(c, value) {
  const port = loopbackPort(value);
  if (port === null) return false;
  const known = knownPorts(c);
  return !known.length || known.includes(port) || port === c.provenPort;
}

// ---- writing the address --------------------------------------------------------

// Where the value at `keys` sits in a text that has already parsed as JSON.
function valueSpan(text, keys) {
  let i = 0;
  let found = null;
  const ws = () => { while (/[\s\uFEFF]/.test(text[i] || '')) i++; };
  const str = () => {
    const s = i++;
    while (text[i] !== '"') i += text[i] === '\\' ? 2 : 1;
    return JSON.parse(text.slice(s, ++i));
  };
  const value = (want) => {
    ws();
    const start = i;
    const open = text[i];
    if (open === '{' || open === '[') {
      const close = open === '{' ? '}' : ']';
      i++;
      ws();
      while (text[i] !== close) {
        let next = null;
        if (open === '{') {
          const k = str();
          ws();
          i++; // ':'
          if (want && want[0] === k) next = want.slice(1);
        }
        value(next);
        ws();
        if (text[i] === ',') { i++; ws(); }
      }
      i++;
    } else if (open === '"') str();
    else while (i < text.length && !/[,}\]\s]/.test(text[i])) i++;
    if (want && !want.length) found = [start, i];
  };
  value(keys);
  return found;
}

// The new text of the settings file. Only the one value changes when the key is there.
function withAddress(text, address) {
  if (text === null) return `${JSON.stringify({ env: { [KEY]: address } }, null, 2)}\n`;
  const span = valueSpan(text, ['env', KEY]);
  if (span) {
    const spliced = text.slice(0, span[0]) + JSON.stringify(address) + text.slice(span[1]);
    const s = parseObject(spliced);
    if (s && s.env && s.env[KEY] === address) return spliced;
  }
  const s = parseObject(text);
  s.env = Object.assign({}, s.env, { [KEY]: address });
  const indent = (/\n([ \t]+)\S/.exec(text) || [])[1] || (text.includes('\n') ? '  ' : '');
  let out = JSON.stringify(s, null, indent);
  if (text.includes('\r\n')) out = out.replace(/\n/g, '\r\n');
  const end = (/\r?\n$/.exec(text) || [''])[0];
  return (text.startsWith('\uFEFF') ? '\uFEFF' : '') + out + end;
}

// Writes Claude's address. { ok, changed, reason, previous: { present, value } }.
//
// Pointing Claude AT Cheaper refuses a read-only or linked file. Pointing it back at the
// provider never does: a file the user locked after connecting must not stay broken.
function set(address, opts = {}) {
  const c = context(opts);
  const listed = settingsPath(c, readConnection(c));
  const back = address === PROVIDER;
  const fail = (reason) => ({ ok: false, changed: false, reason });
  try {
    for (let attempt = 0; attempt < 3; attempt++) {
      let file = listed;
      let mode = 0o600;
      try {
        const link = fs.lstatSync(listed).isSymbolicLink();
        if (link && !back) return fail('settings_not_writable');
        if (link) file = fs.realpathSync(listed);
        mode = fs.statSync(file).mode & 0o777;
        if (!back && !(mode & 0o200)) return fail('settings_not_writable');
      } catch (e) {
        if (e.code !== 'ENOENT') return fail('settings_not_writable');
      }
      const text = readText(file);
      if (text === undefined) return fail('settings_unreadable');
      if (readAddress(file).state === 'invalid') return fail('settings_invalid');
      const current = readAddress(file).value;
      const previous = { present: current !== null, value: current };
      if (current === address) return { ok: true, changed: false, reason: null, previous };
      fs.mkdirSync(path.dirname(file), { recursive: true });
      const wrote = writeAtomic(file, withAddress(text, address), mode, () => {
        if (c.beforeRename) c.beforeRename(attempt);
        return readText(file) === text;
      });
      if (wrote) return { ok: true, changed: true, reason: null, previous };
    }
    return fail('changed_during_write');
  } catch {
    return fail('write_failed');
  }
}

// Turns Claude's address back to the provider and records why. Never deletes the key,
// because a running session keeps a deleted value.
function undo(why, opts = {}) {
  const c = context(opts);
  const connection = readConnection(c);
  if (!connection) return { ok: true, changed: false, reason: 'not_connected' };
  const off = why === 'user' || why === 'uninstall' ? { enabled: false } : {};
  const address = readAddress(settingsPath(c, connection));
  let result = { ok: true, changed: false, reason: null };
  if (address.state === 'invalid') result = { ok: false, changed: false, reason: 'settings_invalid' };
  else if (isOurs(c, address.value)) result = set(PROVIDER, opts);
  try {
    // What the user wants is recorded even when the file could not be edited.
    if (!result.ok) saveConnection(c, off);
    else {
      const changed = result.changed ? { changed_at: c.now() } : {};
      saveConnection(c, { ...off, ...changed, wired: false, last_undo: { at: c.now(), why } });
    }
  } catch { /* the address is safe; the record is not worth failing for */ }
  return result;
}

// ---- the lock -------------------------------------------------------------------

// run/connect.lock, shared with connect.js. Returns a release function, or null.
function lock(opts = {}) {
  const c = context(opts);
  const file = path.join(c.cheaperDir, 'run', 'connect.lock');
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      fs.mkdirSync(path.dirname(file), { recursive: true });
      fs.closeSync(fs.openSync(file, 'wx', 0o600));
      return () => { try { fs.unlinkSync(file); } catch { /* already gone */ } };
    } catch (e) {
      if (e.code !== 'EEXIST') return null;
      try {
        if (Date.now() - fs.statSync(file).mtimeMs < LOCK_STALE_MS) return null;
        fs.unlinkSync(file);
      } catch { /* released meanwhile: try once more */ }
    }
  }
  return null;
}

// ---- asking ---------------------------------------------------------------------

// 'ok' (with providerOk), 'dead' (nothing listens) or 'stuck' (open, no valid answer).
function askFrontDoor(port) {
  const http = require('http');
  return new Promise((resolve) => {
    let connected = false;
    let req = null;
    let timer = null;
    const done = (v) => {
      clearTimeout(timer);
      if (req) req.destroy();
      resolve(v);
    };
    const failed = () => done({ state: connected ? 'stuck' : 'dead' });
    timer = setTimeout(failed, FRONT_DOOR_MS);
    req = http.get({ host: '127.0.0.1', port, path: '/healthz', agent: false }, (res) => {
      let body = '';
      res.on('data', (d) => { body += d; if (body.length > 1e6) done({ state: 'stuck' }); });
      res.on('error', failed);
      res.on('aborted', failed);
      res.on('end', () => {
        const h = parseObject(body);
        const valid = res.statusCode === 200 && h && h.ok === true && typeof h.mode === 'string'
          && typeof h.code_sha === 'string' && h.code_sha
          && h.front_door && typeof h.front_door.provider_ok === 'boolean';
        done(valid ? { state: 'ok', providerOk: h.front_door.provider_ok } : { state: 'stuck' });
      });
    });
    req.on('socket', (s) => s.once('connect', () => { connected = true; }));
    req.on('error', failed);
  });
}

// Any HTTP answer from the provider's address counts. No login is sent.
function askProvider(address) {
  let req = null;
  let timer = null;
  let settle = () => {};
  const promise = new Promise((resolve) => {
    settle = (v) => {
      clearTimeout(timer);
      if (req) req.destroy();
      resolve(v);
    };
    try {
      const url = new URL(address);
      const lib = require(url.protocol === 'https:' ? 'https' : 'http');
      timer = setTimeout(() => settle(false), PROVIDER_MS);
      req = lib.request(url, { method: 'HEAD', agent: false }, () => settle(true));
      req.on('error', () => settle(false));
      req.end();
    } catch { settle(false); }
  });
  return { promise, cancel: () => settle(false) };
}

// ---- the check -------------------------------------------------------------------

function installedCli(c) {
  const bin = path.join(c.cheaperDir, 'cli', 'bin', 'cheaper.js');
  return fs.existsSync(bin) ? bin : null;
}

function detached(c, bin, args) {
  const child = require('child_process').spawn(process.execPath, [bin, ...args],
    { detached: true, stdio: 'ignore', windowsHide: true, env: c.env });
  child.on('error', () => {});
  child.unref();
}

function through(c) {
  const v = c.env[KEY];
  if (!v || String(v).replace(/\/$/, '') === PROVIDER) return 'provider';
  return loopbackPort(v) !== null ? 'cheaper' : 'other';
}

const WHY = {
  provider_unreachable: 'its gateway cannot reach the provider',
  front_door_dead: 'its gateway is not running',
  front_door_stuck: 'its gateway is not answering',
  node_moved: 'the Node program it starts with is gone. Run `cheaper connect` to repair it',
};

// Run from a hook at SessionStart, UserPromptSubmit and StopFailure.
// Resolves { state, why?, message?, route? } and never rejects.
async function check(event, opts = {}) {
  let message = null;
  try {
    let c = context(opts);
    const connection = readConnection(c);
    if (!connection || connection.claude.enabled !== true) return { state: 'off' };
    const claude = connection.claude;
    const route = { through: through(c) };
    const value = readAddress(settingsPath(c, connection)).value;
    const port = loopbackPort(value) || knownPorts(c)[0] || DEFAULT_PORT;

    const asking = askFrontDoor(port);
    let probe = null;
    const early = setTimeout(() => { probe = askProvider(c.provider); }, PROVIDER_AFTER_MS);
    const front = await asking;
    clearTimeout(early);
    const proven = front.state === 'stuck' ? null : port;
    c = context({ ...opts, provenPort: proven });
    const wired = isOurs(c, value);

    if (front.state === 'ok' && front.providerOk) {
      if (probe) probe.cancel();
      if (wired) return { state: 'wired', route };
      const bin = event === 'SessionStart' ? installedCli(c) : null;
      if (bin) detached(c, bin, ['connect', '--repair', '--json']);
      return { state: 'unwired', route, repairing: !!bin };
    }

    // A listener on a port that is not ours is somebody else's. Leave their address alone.
    if (front.state === 'stuck' && loopbackPort(value) !== null && !wired) {
      if (probe) probe.cancel();
      return { state: 'not_ours', route };
    }

    const reachable = await (probe || askProvider(c.provider)).promise;
    let why = null;
    if (front.state === 'ok') why = 'provider_unreachable';
    else if (claude.node_path && !fs.existsSync(claude.node_path)) why = 'node_moved';
    else why = front.state === 'dead' ? 'front_door_dead' : 'front_door_stuck';

    let state = reachable ? 'unwired' : 'offline';
    const stopped = !!claude.last_undo && claude.last_undo.why === 'stop';
    if (reachable && wired) {
      const release = lock(opts);
      if (!release) state = 'busy';
      else {
        try {
          const r = undo(why, { ...opts, provenPort: proven });
          if (!r.ok) state = 'undo_failed';
          else state = r.changed ? 'undone' : 'unwired';
          if (r.changed) message = `Cheaper set Claude's address back to the provider: ${WHY[why]}.`;
        } finally { release(); }
      }
    }

    if (front.state !== 'ok' && !stopped) startOnce(c, opts, front.state);
    return { state, why: reachable ? why : null, message, route };
  } catch {
    return { state: 'error', message };
  }
}

function startOnce(c, opts, state) {
  const bin = installedCli(c);
  const release = bin && lock(opts);
  if (!release) return;
  try {
    const connection = readConnection(c);
    const tried = connection && connection.claude.start_tried_at;
    if (!connection || (tried && c.now() - tried < START_EVERY_MS)) return;
    saveConnection(c, { start_tried_at: c.now() }); // first, so a failed spawn is not retried at once
    detached(c, bin, state === 'dead' ? ['gateway', 'start'] : ['gateway', 'restart', '--stuck']);
  } finally { release(); }
}

module.exports = { check, set, undo, lock, PROVIDER };
