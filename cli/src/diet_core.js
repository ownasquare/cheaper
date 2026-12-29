'use strict';
// What the two history diets share: the rule diet (rule_diet.js, spec 013) and the MCP diet (mcp_diet.js, spec 015).
// Project root, switch mode, transcripts, one read pass for any number of diets, the locks, and the edits of a
// project's untracked `.claude/settings.local.json`. Docs: docs/plugin/2026-12-29-rule-diet.md and
// docs/plugin/2026-12-29-mcp-diet.md.
//
// RULES THAT MATTER
//   * A diet removes only the entries it recorded. A file, folder or key that one diet created is noted by the other
//     when it adds to it, so the last one to leave removes what is empty.
//   * Each transcript is opened once per pass, whatever the number of diets.
//   * Stored transcript paths are digests.

const fs = require('fs');
const os = require('os');
const path = require('path');
const cp = require('child_process');
const crypto = require('crypto');
const { readJson, writeJsonAtomic, backup } = require('./tool_diet');

const DAY_MS = 86400000;
const WINDOW_DAYS = 30;
const AUTO_LIMIT_MS = 120000;
const HAND_LIMIT_MS = 30 * 60000;
const SCAN_LOCK_STALE_MS = 35 * 60000;
const WRITE_LOCK_STALE_MS = 60000;
const CHUNK = 8 * 1024 * 1024;
const STATES = ['off', 'shadow', 'on'];
// The records that hold entries in projects' settings files. A new diet adds its file here.
const RECORDS = ['rule-diet.json', 'mcp-diet.json'];

const sha = (s) => crypto.createHash('sha256').update(String(s)).digest('hex');
const exists = (p) => { try { fs.lstatSync(p); return true; } catch { return false; } };
const truthy = (v) => /^(1|true|yes|on)$/i.test(String(v || '').trim());
const isObject = (v) => !!v && typeof v === 'object' && !Array.isArray(v);

// ---------------------------------------------------------------------------- where things are

// The main checkout's root: a worktree's `.git` file points into it (Claude Code reads that file's settings there).
// File system only, so the plugin hook carries the same lines; a test runs both copies on the same folders.
function resolveRoot(cwd) {
  const start = path.resolve(cwd || '.');
  let dir = start;
  for (;;) {
    const dot = path.join(dir, '.git');
    let st = null;
    try { st = fs.statSync(dot); } catch { /* not here */ }
    if (st) {
      if (st.isDirectory()) return dir;
      let m = null;
      try { m = /^gitdir:\s*(.+?)\s*$/m.exec(fs.readFileSync(dot, 'utf8')); } catch { /* unreadable */ }
      const w = m && /^(.*)[\\/]\.git[\\/]worktrees[\\/][^\\/]+$/.exec(path.resolve(dir, m[1]));
      return w ? w[1] : dir;
    }
    const up = path.dirname(dir);
    if (up === dir) return start;
    dir = up;
  }
}

function basePaths(opts) {
  const o = opts || {};
  const env = o.env || process.env;
  const home = o.home || os.homedir();
  const claudeDir = o.claudeDir || env.CLAUDE_CONFIG_DIR || path.join(home, '.claude');
  const cheaperDir = o.cheaperDir || path.join(home, '.cheaper');
  return {
    env, home, claudeDir, cheaperDir,
    platform: o.platform || process.platform,
    projectsDir: path.join(claudeDir, 'projects'),
    features: env.CHEAPER_FEATURES_FILE || path.join(cheaperDir, 'features.json'),
    // One scan and one write at a time, for both diets. The names stay the rule diet's, so an older CLI shares them.
    scanLock: path.join(cheaperDir, 'rule-diet.lock'),
    writeLock: path.join(cheaperDir, 'rule-diet.write.lock'),
    root: resolveRoot(o.projectDir || process.cwd()),
  };
}

// The kill switch, the stored choice, the variable (`shadow` and `on` only), off.
function mode(p, id, variable) {
  if (truthy(p.env.CHEAPER_LAYERS_DISABLE)) return 'off';
  try {
    const doc = JSON.parse(fs.readFileSync(p.features, 'utf8'));
    const chosen = doc.version === 1 && doc.overrides && typeof doc.overrides === 'object' ? doc.overrides[id] : undefined;
    if (STATES.includes(chosen)) return chosen;
  } catch { /* the variable alone */ }
  const v = String(p.env[variable] || '').trim().toLowerCase();
  return v === 'shadow' || v === 'on' ? v : 'off';
}

// ---------------------------------------------------------------------------- history

const encode = (p) => p.replace(/[^A-Za-z0-9]/g, '-');

function worktreePaths(root) {
  try {
    const out = cp.execFileSync('git', ['-C', root, 'worktree', 'list', '--porcelain'],
      { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 5000 });
    return out.split('\n').filter((l) => l.startsWith('worktree ')).map((l) => l.slice(9));
  } catch {
    return [];
  }
}

// Every transcript of the last 30 days that is evidence for this project, newest first. `counted` marks the main
// sessions of the project and its worktrees (only they count toward the session minimum).
function transcripts(p, now) {
  const enc = encode(p.root);
  const own = new Set([enc, ...worktreePaths(p.root).map(encode)]);
  const base = '-' + encode(path.basename(p.root)) + '-';
  const isCounted = (n) => own.has(n) || n.startsWith(enc + '--claude-worktrees-') || (n.includes('-worktrees-') && n.includes(base));
  const since = now - WINDOW_DAYS * DAY_MS;
  const found = [];
  let dirs = [];
  try { dirs = fs.readdirSync(p.projectsDir); } catch { return found; }
  const list = (d) => { try { return fs.readdirSync(d); } catch { return []; } };
  const add = (file, sub, counted) => {
    try {
      const st = fs.statSync(file);
      if (st.isFile() && st.mtimeMs >= since) {
        found.push({ file, key: sha(file).slice(0, 16), size: st.size, mtime: st.mtimeMs, day: Math.floor(st.mtimeMs / DAY_MS), sub, counted });
      }
    } catch { /* gone */ }
  };
  for (const d of dirs) {
    const counted = isCounted(d);
    if (!counted && !d.startsWith(enc + '-')) continue;
    const dir = path.join(p.projectsDir, d);
    for (const n of list(dir)) {
      if (n.endsWith('.jsonl')) add(path.join(dir, n), false, counted);
      else for (const s of list(path.join(dir, n, 'subagents'))) if (s.endsWith('.jsonl')) add(path.join(dir, n, 'subagents', s), true, false);
    }
  }
  return found.sort((a, b) => b.mtime - a.mtime);
}

// Calls `line` for every line of the first `t.size` bytes. False when time ran out or the file could not be read.
function readLines(t, expired, line) {
  let fd;
  try {
    fd = fs.openSync(t.file, 'r');
    const buf = Buffer.alloc(Math.min(CHUNK, Math.max(1, t.size)));
    let carry = [];
    let at = 0;
    while (at < t.size) {
      if (expired()) return false;
      const n = fs.readSync(fd, buf, 0, Math.min(buf.length, t.size - at), at);
      if (!n) break;
      at += n;
      let from = 0;
      for (let i = buf.indexOf(10, 0); i !== -1 && i < n; i = buf.indexOf(10, from)) {
        const piece = buf.subarray(from, i);
        line((carry.length ? Buffer.concat([...carry, piece]) : piece).toString('utf8'));
        carry = [];
        from = i + 1;
      }
      if (from < n) carry.push(Buffer.from(buf.subarray(from, n)));
    }
    if (carry.length) line(Buffer.concat(carry).toString('utf8'));
    return true;
  } catch {
    return false;
  } finally {
    if (fd !== undefined) try { fs.closeSync(fd); } catch { /* ignore */ }
  }
}

// One pass for any number of diets. A scanner has `finished()`, `needs(t)` and `open(t)`, which returns a sink:
// `wants(line)`, `record(parsed, t)` and `end(complete)`. A line is parsed once, for all the sinks that want it.
function scan(scanners, list, expired, save) {
  let lastSave = Date.now();
  for (const t of list) {
    const left = scanners.filter((s) => !s.finished());
    if (!left.length) break;
    const active = left.filter((s) => s.needs(t));
    if (!active.length) continue;
    if (expired()) break;
    const sinks = active.map((s) => s.open(t));
    const done = readLines(t, expired, (text) => {
      let rec;
      for (const sink of sinks) {
        if (!sink.wants(text)) continue;
        if (rec === undefined) { try { rec = JSON.parse(text); } catch { rec = null; } }
        if (rec) sink.record(rec, t);
      }
    });
    for (const sink of sinks) sink.end(done);
    if (!done) break;
    if (save && Date.now() - lastSave > 10000) { save(); lastSave = Date.now(); }
  }
}

// ---------------------------------------------------------------------------- locks

function alive(pid) {
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
}

// Returns a release function, or null when another process holds the lock.
function tryLock(file, staleMs) {
  for (let i = 0; i < 2; i++) {
    try {
      fs.writeFileSync(file, JSON.stringify({ pid: process.pid, at: Date.now() }), { flag: 'wx', mode: 0o600 });
      return () => { try { fs.unlinkSync(file); } catch { /* gone */ } };
    } catch (e) {
      if (e.code !== 'EEXIST') return null;
      let held = null;
      try { held = JSON.parse(fs.readFileSync(file, 'utf8')); } catch { /* half written */ }
      let age = 0;
      try { age = Date.now() - fs.statSync(file).mtimeMs; } catch { continue; }
      const stale = held ? Date.now() - held.at > staleMs || !alive(held.pid) : age > staleMs;
      if (!stale) return null;
      try { fs.unlinkSync(file); } catch { /* another process took it */ }
    }
  }
  return null;
}

// Runs `fn` while holding the write lock (waits up to 5 s). Returns null when the lock could not be had.
function withWriteLock(p, fn) {
  const until = Date.now() + 5000;
  const nap = new Int32Array(new SharedArrayBuffer(4));
  for (;;) {
    const release = tryLock(p.writeLock, WRITE_LOCK_STALE_MS);
    if (release) { try { return fn(); } finally { release(); } }
    if (Date.now() > until) return null;
    Atomics.wait(nap, 0, 0, 50);
  }
}

// ---------------------------------------------------------------------------- the project's settings file
// A settings list is a path of keys: ['claudeMdExcludes'], ['permissions', 'deny'].

const real = (p) => { try { return fs.realpathSync(p); } catch { return path.resolve(p); } };
const isLink = (p) => { try { return fs.lstatSync(p).isSymbolicLink(); } catch { return false; } };
const gitStatus = (root, args) => cp.spawnSync('git', ['-C', root, ...args], { stdio: 'ignore', timeout: 5000 }).status;
const settingsFile = (p) => path.join(p.root, '.claude', 'settings.local.json');
const getList = (data, list) => list.reduce((v, k) => (isObject(v) ? v[k] : undefined), data);

// Why the file cannot be touched at all (also on restore), or null.
function unreadableReason(file, lists) {
  if (isLink(file) || isLink(path.dirname(file))) return file + ' or its folder is a symlink';
  const r = readJson(file);
  if (!r.ok) return file + ' is ' + r.error;
  if (!r.exists) return null;
  for (const list of lists) {
    let v = r.data;
    for (let i = 0; i < list.length && v !== undefined; i++) {
      v = v[list[i]];
      if (v === undefined) break;
      const name = list.slice(0, i + 1).join('.');
      if (i < list.length - 1) { if (!isObject(v)) return name + ' in ' + file + ' is not an object'; }
      else if (!Array.isArray(v)) return name + ' in ' + file + ' is not an array';
    }
  }
  return null;
}

// Why no entry is added to this project, or null.
function addRefusal(p, lists, label) {
  if (p.platform === 'win32') return 'on Windows the ' + label + ' only reports';
  if (real(p.root) === real(p.home)) return 'this project is the home folder';
  try {
    if (process.getuid && fs.statSync(p.root).uid !== process.getuid()) return 'the project folder is not yours';
  } catch { return 'the project folder cannot be read'; }
  const why = unreadableReason(settingsFile(p), lists);
  if (why) return why;
  if (exists(path.join(p.root, '.git'))) {
    const fix = '.claude/settings.local.json';
    if (gitStatus(p.root, ['ls-files', '--error-unmatch', '--', fix]) === 0) return 'git tracks ' + fix + '; untrack it and add it to .gitignore';
    const ignored = gitStatus(p.root, ['check-ignore', '-q', '--', fix]);
    if (ignored !== 0) return ignored === 1 ? 'git does not ignore ' + fix + '; add the line `' + fix + '` to .gitignore' : 'git could not be asked about ' + fix;
  }
  return null;
}

// Writes the settings object, keeping indent, mode and the final newline. False when the file changed since `prior`.
function writeSettings(p, file, data, prior) {
  const trailing = prior.exists && !prior.text.endsWith('\n') ? '' : '\n';
  const indent = /^([ \t]+)"/m.exec(prior.text);
  const out = JSON.stringify(data, null, indent ? indent[1] : 2) + trailing;
  let mode = 0o600;
  try { mode = fs.statSync(file).mode & 0o777; } catch { /* new file */ }
  if (prior.exists) backup(p, file, prior.text);
  const tmp = file + '.cheaper-tmp-' + process.pid;
  fs.writeFileSync(tmp, out, { mode });
  const now = readJson(file);
  if (now.exists !== prior.exists || now.text !== prior.text) { fs.unlinkSync(tmp); return false; }
  fs.renameSync(tmp, file);
  try { fs.chmodSync(file, mode); } catch { /* best effort */ }
  return true;
}

// `diet.items(applied)` lists what a record holds as {name, list, value}; the diet also gives `lists`, `made`, `add`,
// `retain` and `createdKeys` for its own record shape.
const itemId = (x) => x.list.join('.') + '\n' + x.value;

// Removes the recorded items `drop` (a Set of item ids) that are still in the file, then the keys, file and folder that
// a diet created and that are now empty. Updates `entry.applied`. Returns null, or why nothing was written.
function removeEntries(p, diet, entry, drop) {
  const a = entry.applied;
  const why = unreadableReason(a.file, diet.lists);
  if (why) return why;
  const r = readJson(a.file);
  const items = diet.items(a);
  const gone = items.filter((x) => drop.has(itemId(x)));
  if (r.exists) {
    const created = new Set(diet.createdKeys(a));
    let changed = false;
    for (const list of diet.lists) {
      const values = new Set(gone.filter((x) => x.list.join('.') === list.join('.')).map((x) => x.value));
      const current = getList(r.data, list);
      if (!Array.isArray(current) || !values.size) continue;
      const left = current.filter((x) => !values.has(x));
      if (left.length === current.length) continue;
      changed = true;
      const parent = list.length > 1 ? getList(r.data, list.slice(0, -1)) : r.data;
      const leaf = list[list.length - 1];
      if (!left.length && created.has(list.join('.'))) {
        delete parent[leaf];
        const top = list[0];
        if (list.length > 1 && created.has(top) && isObject(r.data[top]) && !Object.keys(r.data[top]).length) delete r.data[top];
      } else parent[leaf] = left;
    }
    if (changed) {
      if (a.createdFile && !Object.keys(r.data).length) fs.unlinkSync(a.file);
      else if (!writeSettings(p, a.file, r.data, r)) return a.file + ' changed while it was being written';
    }
  }
  const keep = new Set(items.map((x, i) => i).filter((i) => !drop.has(itemId(items[i]))));
  if (keep.size) entry.applied = diet.retain(a, keep);
  else {
    delete entry.applied;
    if (a.createdDir) try { fs.rmdirSync(path.dirname(a.file)); } catch { /* not empty */ }
  }
  return null;
}

// What the other diets noted as created by them in this file.
function otherNotes(p, file) {
  const out = { createdFile: false, createdDir: false, createdKeys: new Set() };
  for (const name of RECORDS) {
    const record = path.join(p.cheaperDir, name);
    if (record === p.record) continue;
    const r = readJson(record);
    const projects = r.exists && r.ok && isObject(r.data.projects) ? r.data.projects : {};
    for (const entry of Object.values(projects)) {
      const a = entry && entry.applied;
      if (!a || a.file !== file) continue;
      if (a.createdFile) out.createdFile = true;
      if (a.createdDir) out.createdDir = true;
      for (const k of a.createdKeys || []) out.createdKeys.add(k);
      if (a.createdKey) out.createdKeys.add('claudeMdExcludes');
    }
  }
  return out;
}

// Under `on`, this project's file is brought to the verdicts. `wanted` are the items the verdicts ask for and `heals`
// says which recorded items must go. Returns why nothing was added, or null. The caller holds the write lock.
function reconcile(p, diet, entry, wanted, heals) {
  const a = entry.applied;
  if (a) {
    const why = unreadableReason(a.file, diet.lists);
    if (why) return why;
    // The user deleted an entry Cheaper added: it is not added again until `unkeep`.
    const data = readJson(a.file).data;
    const items = diet.items(a);
    const gone = items.filter((x) => !(getList(data, x.list) || []).includes(x.value));
    entry.declined = [...new Set([...(entry.declined || []), ...gone.map((x) => x.name)])];
    const drop = new Set(gone.map(itemId));
    for (const x of items) if (heals(x)) drop.add(itemId(x));
    if (drop.size) {
      const failed = removeEntries(p, diet, entry, drop);
      if (failed) return failed;
    }
  }
  const declined = new Set(entry.declined || []);
  const held = new Set(entry.applied ? diet.items(entry.applied).map((x) => x.name) : []);
  const open = wanted.filter((x) => !declined.has(x.name) && !held.has(x.name));
  if (!open.length) return null;
  const file = settingsFile(p);
  const why = addRefusal(p, diet.lists, diet.label) || (diet.refuse ? diet.refuse(open) : null);
  if (why) return why;
  const prior = readJson(file);
  const data = prior.data;
  const add = open.filter((x) => !(getList(data, x.list) || []).includes(x.value));    // the user's own entry is never recorded
  if (!add.length) return null;
  const made = entry.applied || diet.made(file, { createdFile: !prior.exists, createdDir: !exists(path.dirname(file)) });
  const created = [];
  for (const x of add) {
    let parent = data;
    x.list.forEach((key, i) => {
      if (parent[key] === undefined) {
        parent[key] = i < x.list.length - 1 ? {} : [];
        created.push(x.list.slice(0, i + 1).join('.'));
      }
      if (i < x.list.length - 1) parent = parent[key];
    });
    parent[x.list[x.list.length - 1]].push(x.value);
  }
  const other = otherNotes(p, file);
  made.createdFile = made.createdFile || other.createdFile;
  made.createdDir = made.createdDir || other.createdDir;
  diet.addCreated(made, created.concat([...other.createdKeys]));
  fs.mkdirSync(path.dirname(file), { recursive: true });
  if (!writeSettings(p, file, data, prior)) return file + ' changed while it was being written';
  for (const x of add) diet.add(made, x);
  made.at = new Date().toISOString();
  entry.applied = made;
  return null;
}

// ---------------------------------------------------------------------------- records and runs
// A diet also gives `paths(opts)`, `mode(opts)`, `load(p)` and `prepare(p, now, list)`.

const saveRecord = (p, rec) => writeJsonAtomic(p.record, rec, null, 0o600);

// A record that cannot be read may be the only list of entries: it is never written over or purged.
const recordBroken = (p) => { const r = readJson(p.record); return r.exists && !r.ok; };

const hasApplied = (rec) => Object.values(rec.projects).some((v) => v.applied);

// Every recorded entry of every project (or only those of `names`). A file that cannot be edited keeps its record.
function removeEverywhere(p, diet, rec, names) {
  const results = [];
  for (const [root, entry] of Object.entries(rec.projects)) {
    if (!entry.applied) continue;
    const drop = diet.items(entry.applied).filter((x) => !names || names.includes(x.name)).map(itemId);
    if (!drop.length) continue;
    const why = removeEntries(p, diet, entry, new Set(drop));
    results.push({ root, action: why ? 'left' : 'restored', reason: why || undefined });
  }
  return results;
}

// Projects that still hold an entry by this diet.
function recordCount(diet, opts) {
  const p = diet.paths(opts);
  if (recordBroken(p)) return 1;
  return Object.values(diet.load(p).projects).filter((v) => v.applied).length;
}

// A change the user asked for: it moves `epoch`, so a scan that is running writes nothing.
function byUser(diet, opts, change) {
  const p = diet.paths(opts);
  if (!exists(p.record) && !change.creates) return { ok: true, results: [], pending: 0 };
  if (recordBroken(p)) return { ok: false, results: [], pending: 1, error: p.record + ' is not readable JSON; fix it first' };
  fs.mkdirSync(p.cheaperDir, { recursive: true });
  const out = withWriteLock(p, () => {
    const rec = diet.load(p);
    rec.epoch += 1;
    const results = change.run(p, rec);
    saveRecord(p, rec);
    return { ok: !results.some((r) => r.action === 'left'), results, pending: recordCount(diet, opts) };
  });
  return out || { ok: false, results: [], pending: recordCount(diet, opts), error: 'another process is writing; try again' };
}

// One run of the scan for each diet, sharing the lock, the time limit and the reads. Returns a result per diet.
// `prepare` returns `{ scanner, save(), commit(rec, now), relist(list) }`; a diet with `relist` gets the transcripts
// listed again after the scan and reads the ones that changed before it writes.
function sync(diets, opts) {
  const o = opts || {};
  const all = diets.map((diet) => ({ diet, p: diet.paths(o), state: diet.mode(o), out: null }));
  for (const x of all) {
    const { diet, p, state } = x;
    if (recordBroken(p)) { x.out = { ok: false, state, skipped: 'the record ' + p.record + ' is not readable JSON' }; continue; }
    // `off` and `shadow` hold no entry: every recorded project is restored, whichever project this is.
    if (state !== 'on' && exists(p.record) && hasApplied(diet.load(p))) {
      x.restored = withWriteLock(p, () => {
        const rec = diet.load(p);
        const results = removeEverywhere(p, diet, rec);
        saveRecord(p, rec);
        return results;
      }) || [];
    }
    if (state === 'off') x.out = { ok: true, state, skipped: 'off', restored: x.restored };
  }
  const live = all.filter((x) => !x.out);
  if (live.length) {
    const p = live[0].p;
    fs.mkdirSync(p.cheaperDir, { recursive: true });
    const release = tryLock(p.scanLock, SCAN_LOCK_STALE_MS);
    if (!release) for (const x of live) x.out = { ok: true, state: x.state, skipped: 'busy' };
    else try { scanAndWrite(live, p, o); } finally { release(); }
  }
  return all.map((x) => x.out);
}

function scanAndWrite(live, base, o) {
  const clock = o.clock || Date.now;
  const until = clock() + (o.limitMs !== undefined ? o.limitMs : (o.auto ? AUTO_LIMIT_MS : HAND_LIMIT_MS));
  const expired = () => clock() >= until;
  const now = o.now || Date.now();
  const list = transcripts(base, now);
  for (const x of live) {
    x.epoch = x.diet.load(x.p).epoch;
    x.run = x.diet.prepare(x.p, now, list);
  }
  const save = () => { if (exists(base.cheaperDir)) for (const x of live) x.run.save(); };
  scan(live.map((x) => x.run.scanner), list, expired, save);
  if (o.beforeWrite) o.beforeWrite();                 // tests: what happens between the scan and the write
  const late = live.filter((x) => x.run.relist);
  if (late.length) {
    const again = transcripts(base, now);
    for (const x of late) x.run.relist(again);
    scan(late.map((x) => x.run.scanner), again, expired);
  }
  if (!exists(base.cheaperDir)) { for (const x of live) x.out = { ok: true, state: x.state, skipped: 'removed' }; return; }
  save();
  for (const x of live) {
    const out = withWriteLock(x.p, () => {
      const rec = x.diet.load(x.p);
      // A restore or keep made during the scan, or a switch turned since, wins over this run.
      if (rec.epoch !== x.epoch || x.diet.mode(o) !== x.state || !exists(x.p.cheaperDir)) return { ok: true, state: x.state, skipped: 'changed' };
      return Object.assign(x.run.commit(rec, now, x.state), { restored: x.restored });
    });
    x.out = out || { ok: true, state: x.state, skipped: 'busy' };
  }
}

module.exports = {
  DAY_MS, STATES, sha, exists, resolveRoot, basePaths, mode, encode, transcripts, readLines, scan,
  tryLock, withWriteLock, settingsFile, getList, unreadableReason, writeSettings, addRefusal, removeEntries, reconcile,
  saveRecord, recordBroken, hasApplied, removeEverywhere, recordCount, byUser, sync,
};
