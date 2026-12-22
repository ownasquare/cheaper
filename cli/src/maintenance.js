'use strict';
// Housekeeping for a long-lived Cheaper process (readiness gaps G01 and G24).
//
// Everything Cheaper writes on a machine grew without bound unless the user happened to type
// `cheaper compact`: the audited machine held 448 MB of event segments, none of them sealed,
// and logs that were only trimmed when an autostart command ran. This module is the one owner
// of the work that needs no human:
//
//   * AUTO-SEAL  run `cheaper compact` for finished months. Compaction is lossless (it verifies
//     count, token sums and an id digest before it removes a source) and resumable after a
//     crash; what changes is only that raw events are kept gzipped, not as plain text.
//     It is spawned as a SEPARATE low-priority process, never run inline in the supervisor, and
//     never from a hook: forget.js refuses CHEAPER_FROM_HOOK=1 because a Stop hook SIGTERMs its
//     child at 12 s, so this strips that variable from the child's environment.
//   * LOG ROTATION  copy a log that has passed the cap to `<log>.1` and truncate it in place.
//     In place, because the supervisor and the gateway hold the file open with O_APPEND, and a
//     rename would leave them writing to the renamed file for ever.
//
// Who calls it: `gateway serve` (the process launchd/systemd supervise) starts it after the
// gateway child is up, and `cheaper maintenance --run` does one pass in the foreground for
// anyone who is not on autostart (the desktop app, a cron line). A plain `cheaper gateway
// start` leaves no supervisor behind, so those machines still rely on the explicit command.
//
// CHEAPER_AUTO_COMPACT=0 switches the auto-seal off (retention itself is unchanged: raw events
// are kept, gzipped, because an audit log that discards its evidence is not an audit log).

const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawn } = require('child_process');
const P = require('./paths');

const HOUR_MS = 3600 * 1000;
const SEAL_EVERY_MS = 24 * HOUR_MS;     // after a clean run
const SEAL_RETRY_MS = 6 * HOUR_MS;      // after a failed one
const LOG_MAX_BYTES = 5 * 1024 * 1024;
const OFF_WORDS = ['0', 'false', 'off', 'no', 'disable', 'disabled'];

function statePath(dir) { return path.join(dir || P.CHEAPER_DIR, 'maintenance.json'); }

function readState(dir) {
  try {
    const j = JSON.parse(fs.readFileSync(statePath(dir), 'utf8'));
    return j && typeof j === 'object' ? j : {};
  } catch { return {}; }
}

function writeState(dir, state) {
  const p = statePath(dir);
  try {
    fs.mkdirSync(path.dirname(p), { recursive: true, mode: 0o700 });
    const tmp = `${p}.${process.pid}.tmp`;
    fs.writeFileSync(tmp, JSON.stringify(Object.assign({ v: 1 }, state)) + '\n', { mode: 0o600 });
    fs.renameSync(tmp, p);
    return true;
  } catch { return false; }
}

function autoSealEnabled(env = process.env) {
  return !OFF_WORDS.includes(String(env.CHEAPER_AUTO_COMPACT || '').trim().toLowerCase());
}

// Plain segments of finished months that THIS install wrote: the only thing `compact` will seal,
// counted by a directory listing so a machine with nothing to do never spawns a process.
function sealableSegments(now = Date.now()) {
  const events = require('./peek/events');
  const { segmentInstall } = require('./forget');
  const nowYm = new Date(now).toISOString().slice(0, 7);
  const inst = events.installId();
  return events.listSegments().filter((s) => s.ym && s.ym < nowYm && !s.gz && segmentInstall(s.name) === inst);
}

// Copy a log that passed `maxBytes` to `<log>.1` and truncate it in place. One generation is kept.
function rotateInPlace(file, maxBytes = LOG_MAX_BYTES) {
  let st;
  try { st = fs.statSync(file); } catch { return { file, state: 'absent' }; }
  if (!st.isFile() || st.size <= maxBytes) return { file, state: 'kept', size: st.size };
  try {
    fs.copyFileSync(file, `${file}.1`);
    try { fs.chmodSync(`${file}.1`, 0o600); } catch { /* best effort */ }
    fs.truncateSync(file, 0);
    return { file, state: 'rotated', size: st.size };
  } catch (e) {
    return { file, state: 'failed', size: st.size, detail: e.code || e.message };
  }
}

// The logs Cheaper's own processes append to: the CLI-started gateway, the supervisor's, and the one
// the desktop app's gateway writes (cheaper-desktop/src/gateway-log.js).
function logFiles(dir) {
  const d = dir || P.CHEAPER_DIR;
  return [P.GATEWAY_LOG, path.join(d, 'autostart.log'), path.join(d, 'desktop-gateway.log')];
}

// Decide whether an auto-seal is due, and say why not when it is not.
function sealDecision({ now, env, state, segments, force }) {
  if (!autoSealEnabled(env) && !force) return { due: false, why: 'switched off (CHEAPER_AUTO_COMPACT)' };
  if (!segments.length) return { due: false, why: 'no finished month holds plain segments' };
  const last = state.autoSeal || {};
  const gap = last.ok === false ? SEAL_RETRY_MS : SEAL_EVERY_MS;
  if (!force && Number.isFinite(last.at) && now - last.at < gap) return { due: false, why: 'ran recently' };
  return { due: true, why: `${segments.length} plain segment(s) in finished months` };
}

// One pass. Never throws. Returns what it did right now plus `done`, a promise that settles when
// the compaction child (if one was started) has exited and its outcome is recorded.
function runDue(opts = {}) {
  const now = opts.now != null ? opts.now : Date.now();
  const env = opts.env || process.env;
  const dir = opts.dir || P.CHEAPER_DIR;
  const out = { logs: [], peek: { state: 'absent', removed: 0 }, seal: { started: false, why: '' }, done: Promise.resolve() };
  try {
    out.logs = (opts.logs || logFiles(dir)).map((f) => rotateInPlace(f, opts.logMaxBytes));
    // Prompt snippets an older build left in peek.json (readiness gap G07): strip them in place. Counts
    // and a state only; it is a regenerable cache, so an unparseable copy is deleted.
    out.peek = require('./peek/persist').scrubFile(path.join(dir, 'peek.json'), now);
    let segments = [];
    try { segments = sealableSegments(now); } catch { segments = []; }
    const state = readState(dir);
    const d = sealDecision({ now, env, state, segments, force: !!opts.force });
    out.seal = { started: false, why: d.why };
    if (!d.due) return out;
    const cliBin = opts.cliBin || path.join(__dirname, '..', 'bin', 'cheaper.js');
    const childEnv = Object.assign({}, env);
    delete childEnv.CHEAPER_FROM_HOOK;            // compact refuses to run from a hook: this is not one
    const t0 = Date.now();
    const child = (opts.spawn || spawn)(opts.execPath || process.execPath,
      ['--max-old-space-size=4096', cliBin, 'compact', '--json'],
      { env: childEnv, stdio: ['ignore', 'pipe', 'ignore'], windowsHide: true });
    // pid 0 would mean THIS process to setPriority, so only a real child pid is ever passed.
    try { if (child.pid > 0) os.setPriority(child.pid, 10); } catch { /* lower priority is a courtesy, not a requirement */ }
    out.seal = { started: true, why: d.why };
    out.done = new Promise((resolve) => {
      let buf = '';
      let settled = false;
      const finish = (rec) => {
        if (settled) return; settled = true;
        const next = Object.assign({}, readState(dir), { autoSeal: Object.assign({ at: now, ms: Date.now() - t0 }, rec) });
        writeState(dir, next);
        if (typeof opts.logger === 'function') {
          try { opts.logger(rec.ok ? `auto-seal: sealed ${rec.sealed} month(s)` : `auto-seal: did not finish cleanly (${rec.error || rec.errors + ' error(s)'})`); } catch { /* logging must not matter */ }
        }
        resolve(rec);
      };
      if (child.stdout) child.stdout.on('data', (b) => { if (buf.length < 1024 * 1024) buf += b.toString('utf8'); });
      child.on('error', (e) => finish({ ok: false, sealed: 0, errors: 0, error: e.code || e.message }));
      child.on('close', (code) => {
        let j = null;
        try { j = JSON.parse(buf); } catch { /* counted below */ }
        const sealed = j && Array.isArray(j.sealed) ? j.sealed.length : 0;
        const errors = j && Array.isArray(j.errors) ? j.errors.length : 0;
        finish({ ok: code === 0 && !!j && errors === 0, sealed, errors, code });
      });
    });
  } catch (e) {
    out.seal = { started: false, why: 'maintenance could not run: ' + (e.code || e.message) };
  }
  return out;
}

// Start the periodic pass. Timers are unref'd: they never keep a process alive on their own.
function start(opts = {}) {
  const firstDelay = opts.firstDelayMs != null ? opts.firstDelayMs : 2 * 60 * 1000;
  const every = opts.everyMs != null ? opts.everyMs : HOUR_MS;
  let busy = false;
  let stopped = false;
  let timer = null;
  const tick = () => {
    if (busy || stopped) return null;
    busy = true;
    const r = runDue(opts);
    r.done.then(() => { busy = false; }, () => { busy = false; });
    return r;
  };
  const arm = (ms) => {
    if (stopped) return;
    timer = setTimeout(() => { tick(); arm(every); }, ms);
    if (timer.unref) timer.unref();
  };
  arm(firstDelay);
  return { tick, stop() { stopped = true; if (timer) clearTimeout(timer); } };
}

// ---- `cheaper maintenance [--run] [--force] [--json]` -------------------------------------
function status(opts = {}) {
  const dir = opts.dir || P.CHEAPER_DIR;
  const env = opts.env || process.env;
  const now = opts.now != null ? opts.now : Date.now();
  let segments = [];
  try { segments = sealableSegments(now); } catch { /* reported as zero */ }
  const state = readState(dir);
  const d = sealDecision({ now, env, state, segments, force: false });
  return {
    autoSealEnabled: autoSealEnabled(env),
    sealableSegments: segments.length,
    sealableBytes: segments.reduce((n, s) => n + (s.size || 0), 0),
    due: d.due, why: d.why,
    last: state.autoSeal || null,
    logs: (opts.logs || logFiles(dir)).map((f) => { try { return { file: f, size: fs.statSync(f).size }; } catch { return { file: f, size: null }; } }),
  };
}

async function run(argv = []) {
  const json = argv.includes('--json');
  const now = Date.now();
  // `--run` is an explicit ask: it ignores the once-a-day gap (and the off switch, which only
  // governs the automatic pass).
  if (argv.includes('--run')) {
    const r = runDue({ force: true });
    const rec = await r.done;
    const after = status({});
    if (json) { console.log(JSON.stringify({ ran: r.seal, logs: r.logs, peek: r.peek, result: rec || null, status: after }, null, 2)); return; }
    console.log('');
    console.log(`  maintenance: ${r.seal.started ? 'ran compact (' + r.seal.why + ')' : 'nothing to seal — ' + r.seal.why}`);
    if (r.peek.state === 'scrubbed') console.log(`  peek.json: removed ${r.peek.removed} stored prompt snippet(s)`);
    else if (r.peek.state === 'deleted') console.log('  peek.json: could not be parsed, so it was deleted (it is rebuilt on the next refresh)');
    if (rec) console.log(`  ${rec.ok ? 'sealed ' + rec.sealed + ' month(s)' : 'did not finish cleanly: ' + (rec.error || rec.errors + ' error(s)')}`);
    for (const l of r.logs) if (l.state === 'rotated') console.log(`  rotated ${l.file} (${l.size} bytes) to ${l.file}.1`);
    console.log('');
    if (rec && !rec.ok) process.exitCode = 1;
    return;
  }
  const s = status({ now });
  if (json) { console.log(JSON.stringify(s, null, 2)); return; }
  console.log('');
  console.log(`  auto-seal   ${s.autoSealEnabled ? 'on' : 'off (CHEAPER_AUTO_COMPACT)'}   ${s.due ? 'due' : 'not due'} — ${s.why}`);
  console.log(`  plain segments in finished months: ${s.sealableSegments} (${s.sealableBytes} bytes)`);
  if (s.last) console.log(`  last run    ${new Date(s.last.at).toISOString()}  ${s.last.ok ? 'ok' : 'FAILED'}  sealed ${s.last.sealed}`);
  console.log('');
}

module.exports = {
  start, runDue, run, status, rotateInPlace, sealableSegments, sealDecision, readState, writeState, logFiles,
  autoSealEnabled, statePath, LOG_MAX_BYTES, SEAL_EVERY_MS, SEAL_RETRY_MS,
};
