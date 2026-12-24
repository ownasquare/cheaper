'use strict';
// The registry of processes Cheaper starts, and the reaper (spec 002, contracts/machine.md "Registries", data-model.md
// "ProcessRecord"). One file per process: run/processes/<pid>.json.
//
// A signal is sent only to a process that has a record AND still has the start time the record names, so a pid the
// system has given to something else is never touched. Nothing here reads another program's arguments: the one use of
// `ps` asks for the start date and nothing else.
const fs = require('fs');
const path = require('path');
const { execFileSync } = require('child_process');
const P = require('./paths');
const limits = require('./limits');

const ROLES = ['front-door', 'engine', 'shadow', 'seal'];
const MAX_LIFE_S = { shadow: 3600, seal: 3600 };
const TOLERANCE_S = 2;
const GRACE_MS = 5000;
// Linux reports start times in USER_HZ ticks, which is 100 on the machines Cheaper supports. Node cannot ask.
const TICKS_PER_S = 100;
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

const isPid = (v) => Number.isInteger(v) && v > 0;

function run(exec, file, args, env) {
  return String(exec(file, args, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 5000,
    windowsHide: true, ...(env ? { env } : {}) })).trim();
}

// When the system says `pid` started, in whole seconds since 1970; null when that cannot be read.
function startTime(pid, { platform = process.platform, exec = execFileSync, readFile = fs.readFileSync } = {}) {
  if (!isPid(pid)) return null;
  try {
    if (platform === 'linux') {
      const stat = String(readFile(`/proc/${pid}/stat`, 'utf8'));
      // The program name sits in parentheses and may hold spaces and parentheses, so count from the last one.
      const ticks = Number(stat.slice(stat.lastIndexOf(')') + 1).trim().split(/\s+/)[19]);
      const boot = /^btime (\d+)$/m.exec(String(readFile('/proc/stat', 'utf8')));
      return boot && Number.isFinite(ticks) ? Math.floor(Number(boot[1]) + ticks / TICKS_PER_S) : null;
    }
    if (platform === 'win32') {
      const ms = Date.parse(run(exec, 'powershell.exe', ['-NoProfile', '-NonInteractive', '-Command',
        `(Get-Process -Id ${pid}).StartTime.ToUniversalTime().ToString('o')`]));
      return Number.isFinite(ms) ? Math.floor(ms / 1000) : null;
    }
    const out = run(exec, '/bin/ps', ['-o', 'lstart=', '-p', String(pid)], { TZ: 'UTC', LC_ALL: 'C' });
    const m = /^\w{3} +(\w{3}) +(\d+) +(\d\d):(\d\d):(\d\d) +(\d{4})$/.exec(out);
    if (!m || !MONTHS.includes(m[1])) return null;
    return Date.UTC(+m[6], MONTHS.indexOf(m[1]), +m[2], +m[3], +m[4], +m[5]) / 1000;
  } catch {
    return null;
  }
}

function isAlive(pid) {
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
}

function folder(dir) { return path.join(dir || P.CHEAPER_DIR, 'run', 'processes'); }

// Write the record of a process just started. `child` is a ChildProcess or {pid}. Returns the record, or null when
// there is no pid or the file cannot be written.
function record(role, child, { dir, parent = process.pid, max_life_s = MAX_LIFE_S[role] ?? null,
  startTime: started = startTime } = {}) {
  if (!ROLES.includes(role)) throw new Error(`unknown process role: ${role}`);
  const pid = child && child.pid;
  if (!isPid(pid)) return null;
  const rec = { v: 1, pid, started: started(pid), role, parent, max_life_s };
  const file = path.join(folder(dir), `${pid}.json`);
  const tmp = `${file}.tmp`;
  try {
    fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
    fs.writeFileSync(tmp, JSON.stringify(rec) + '\n', { mode: 0o600 });
    fs.renameSync(tmp, file);
    return rec;
  } catch {
    try { fs.unlinkSync(tmp); } catch { /* it was never made */ }
    return null;
  }
}

function parse(file, pid) {
  try {
    const r = JSON.parse(fs.readFileSync(file, 'utf8'));
    const ok = r && r.v === 1 && r.pid === pid && pid > 1 && ROLES.includes(r.role) && isPid(r.parent)
      && (r.started === null || Number.isInteger(r.started))
      && (r.max_life_s === null || Number.isFinite(r.max_life_s));
    return ok ? r : null;
  } catch {
    return null;
  }
}

// 'gone' the pid is free, 'reused' it is another process now, 'unknown' its start cannot be compared, 'alive'.
function stateOf(rec, deps) {
  if (!deps.alive(rec.pid)) return 'gone';
  const now = deps.startTime(rec.pid);
  if (now === null || rec.started === null) return 'unknown';
  return Math.abs(now - rec.started) > TOLERANCE_S ? 'reused' : 'alive';
}

const defaults = (o) => ({ alive: isAlive, startTime, kill: (pid, sig) => process.kill(pid, sig),
  sleep: (ms) => new Promise((done) => setTimeout(done, ms)), graceMs: GRACE_MS, ...o });

// Every record with its state; a file that is not a record is 'broken'.
function list({ dir, ...options } = {}) {
  const deps = defaults(options);
  let names;
  try { names = fs.readdirSync(folder(dir)); } catch { return []; }
  const out = [];
  for (const name of names) {
    const m = /^(\d+)\.json$/.exec(name);
    if (!m) continue;
    const file = path.join(folder(dir), name);
    const rec = parse(file, Number(m[1]));
    out.push(rec ? { ...rec, file, state: stateOf(rec, deps) } : { pid: Number(m[1]), file, state: 'broken' });
  }
  return out;
}

// False while more processes than `proc_count.warn` are alive: then no helper and no sealing process is started.
function room({ limitsFile, ...options } = {}) {
  const limit = limits.load(limitsFile).limits.proc_count;
  if (!limits.acts(limit) || limit.warn === null) return true;
  return list(options).filter((r) => r.state === 'alive' || r.state === 'unknown').length <= limit.warn;
}

const drop = (r) => { try { fs.unlinkSync(r.file); } catch { /* someone else removed it */ } };

// End each recorded process whose parent is gone or whose time is up: identity check, SIGTERM, 5 seconds, SIGKILL.
// The front door has no parent rule: whoever started it is meant to leave it running.
async function reap({ dir, now = Date.now(), ...options } = {}) {
  const deps = defaults(options);
  const result = { ended: [], dropped: [] };
  const signal = (r, sig) => { try { deps.kill(r.pid, sig); return true; } catch { return false; } };
  const due = [];
  for (const r of list({ dir, ...options })) {
    if (r.state === 'gone' || r.state === 'reused' || r.state === 'broken') {
      drop(r);
      result.dropped.push(r.pid);
    } else if (r.state === 'alive' && r.pid !== process.pid) {
      const orphan = r.role !== 'front-door' && !deps.alive(r.parent);
      const expired = r.max_life_s !== null && now / 1000 - r.started >= r.max_life_s;
      if ((orphan || expired) && signal(r, 'SIGTERM')) due.push(r);
    }
  }
  if (!due.length) return result;
  await deps.sleep(deps.graceMs);
  for (const r of due) {
    const state = stateOf(r, deps);
    // Asked again, because the pid may have passed to another process while we waited.
    if (state === 'unknown' || (state === 'alive' && !signal(r, 'SIGKILL'))) continue;
    drop(r);
    result.ended.push(r.pid);
  }
  return result;
}

module.exports = { record, reap, list, room, startTime, folder, ROLES, TOLERANCE_S, GRACE_MS };
