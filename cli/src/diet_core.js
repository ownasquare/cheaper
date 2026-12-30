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
const { c } = require('./util');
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
    return null;
  }
}

// Every transcript of the last 30 days that is evidence for this project, newest first. `counted` marks the main
// sessions of the project and its worktrees (only they count toward the session minimum). `list.incomplete` says that
// some of the history could not be listed, so nothing may be judged unused; `list.folders` holds digests of the counted
// folders, which a diet stores so that the history of a removed worktree (`p.folders`) still counts.
// `mainOnly` leaves the subagent folders unlisted: they are by far the most folders of a long history.
function transcripts(p, now, { mainOnly = false } = {}) {
  const enc = encode(p.root);
  const trees = worktreePaths(p.root);
  const own = new Set([enc, ...(trees || []).map(encode)]);
  const base = '-' + encode(path.basename(p.root)) + '-';
  const isCounted = (n) => own.has(n) || n.startsWith(enc + '--claude-worktrees-') || (n.includes('-worktrees-') && n.includes(base))
    || !!(p.folders && p.folders.has(sha(n).slice(0, 16)));
  const since = now - WINDOW_DAYS * DAY_MS;
  const found = [];
  const folders = [];
  let incomplete = trees === null && exists(path.join(p.root, '.git'));
  const list = (d) => {
    try { return fs.readdirSync(d); } catch (e) {
      if (e.code !== 'ENOENT' && e.code !== 'ENOTDIR') incomplete = true;
      return [];
    }
  };
  const dirs = list(p.projectsDir);
  const add = (file, sub, counted) => {
    try {
      const st = fs.statSync(file);
      if (st.isFile() && st.mtimeMs >= since) {
        found.push({ file, key: sha(file).slice(0, 16), size: st.size, mtime: st.mtimeMs, day: Math.floor(st.mtimeMs / DAY_MS), sub, counted });
      }
    } catch (e) { if (e.code !== 'ENOENT') incomplete = true; }
  };
  // Subagent transcripts, at any depth below `subagents/`.
  const below = (d, depth) => {
    for (const n of list(d)) {
      if (n.endsWith('.jsonl')) add(path.join(d, n), true, false);
      else if (depth < 4) below(path.join(d, n), depth + 1);
    }
  };
  for (const d of dirs) {
    const counted = isCounted(d);
    if (!counted && !d.startsWith(enc + '-')) continue;
    if (counted) folders.push(sha(d).slice(0, 16));
    const dir = path.join(p.projectsDir, d);
    for (const n of list(dir)) {
      if (n.endsWith('.jsonl')) add(path.join(dir, n), false, counted);
      else if (!mainOnly) below(path.join(dir, n, 'subagents'), 0);
    }
  }
  found.sort((a, b) => b.mtime - a.mtime);
  return Object.assign(found, { incomplete, folders });
}

// Calls `line` for every line of the first `t.size` bytes. False when time ran out, null when the file could not be read.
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
    return null;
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
    for (const sink of sinks) sink.end(done === true);
    if (done === false) break;
    if (save && Date.now() - lastSave > 10000) { save(); lastSave = Date.now(); }
  }
}

// ---------------------------------------------------------------------------- locks

function alive(pid) {
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; }
}

// Returns a release function, or null when another process holds the lock. Each holder writes its own token, and
// releases only a lock that still carries it.
function tryLock(file, staleMs) {
  const token = crypto.randomBytes(8).toString('hex');
  const readLock = (f) => { try { return fs.readFileSync(f, 'utf8'); } catch { return null; } };
  for (let i = 0; i < 2; i++) {
    try {
      fs.writeFileSync(file, JSON.stringify({ pid: process.pid, at: Date.now(), token }), { flag: 'wx', mode: 0o600 });
      return () => {
        if (!String(readLock(file)).includes(token)) return;
        try { fs.unlinkSync(file); } catch { /* gone */ }
      };
    } catch (e) {
      if (e.code !== 'EEXIST') return null;
      const text = readLock(file);
      let held = null;
      try { held = JSON.parse(text); } catch { /* half written */ }
      let age = 0;
      try { age = Date.now() - fs.statSync(file).mtimeMs; } catch { continue; }
      const stale = held ? Date.now() - held.at > staleMs || !alive(held.pid) : age > staleMs;
      if (!stale) return null;
      // Another process may have replaced the stale lock since it was read: what is moved away is checked, and a
      // live lock moved by mistake is put back.
      const aside = file + '.stale-' + token;
      try { fs.renameSync(file, aside); } catch { continue; }
      if (readLock(aside) !== text) { try { fs.linkSync(aside, file); } catch { /* a newer one is there */ } }
      try { fs.unlinkSync(aside); } catch { /* gone */ }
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

// `backup` keeps the newest copies per file name, and every project's file has the same name: each project gets a folder.
function backupsFor(p, file) {
  if (path.basename(file) !== 'settings.local.json') return p;
  const project = path.basename(path.dirname(path.dirname(file))).slice(0, 40);
  return { backups: path.join(p.backups, project + '-' + sha(file).slice(0, 8)) };
}

// Writes the settings object, keeping indent, mode and the final newline. False when the file changed since `prior`;
// throws when it cannot be written. The temporary file is a whole copy of the settings, so it never stays behind.
function writeSettings(p, file, data, prior) {
  const trailing = prior.exists && !prior.text.endsWith('\n') ? '' : '\n';
  const indent = /^([ \t]+)"/m.exec(prior.text);
  const out = JSON.stringify(data, null, indent ? indent[1] : 2) + trailing;
  let mode = 0o600;
  try { mode = fs.statSync(file).mode & 0o777; } catch { /* new file */ }
  if (prior.exists) backup(backupsFor(p, file), file, prior.text);
  const tmp = file + '.cheaper-tmp-' + process.pid;
  try {
    fs.writeFileSync(tmp, out, { mode });
    const now = readJson(file);
    if (now.exists !== prior.exists || now.text !== prior.text) return false;
    fs.renameSync(tmp, file);
  } finally { fs.rmSync(tmp, { force: true }); }
  try { fs.chmodSync(file, mode); } catch { /* best effort */ }
  return true;
}

const changedMeanwhile = (file) => file + ' changed while it was being written';
const notWritten = (file, e) => file + ' could not be written (' + (e.code || e.message) + ')';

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
      try {
        if (!a.createdFile || Object.keys(r.data).length) {
          if (!writeSettings(p, a.file, r.data, r)) return changedMeanwhile(a.file);
        } else {
          if (readJson(a.file).text !== r.text) return changedMeanwhile(a.file);
          fs.unlinkSync(a.file);
        }
      } catch (e) { return notWritten(a.file, e); }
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
      if (!a || a.file !== file || !writtenIn(a, p.root)) continue;
      if (a.createdFile) out.createdFile = true;
      if (a.createdDir) out.createdDir = true;
      for (const k of a.createdKeys || []) out.createdKeys.add(k);
      if (a.createdKey) out.createdKeys.add('claudeMdExcludes');
    }
  }
  return out;
}

// Under `on`, this project's file is brought to the verdicts. `wanted` are the items the verdicts ask for and `heals`
// says which recorded items must go. `persist` saves the record: it is called before the settings file is written, so
// an entry is never in a file without being on record. Returns why nothing was added, or null. The caller holds the
// write lock.
function reconcile(p, diet, entry, wanted, heals, persist) {
  const a = entry.applied;
  if (a) {
    const why = unreadableReason(a.file, diet.lists);
    if (why) return why;
    // The user deleted an entry Cheaper added: it is not added again until `unkeep`.
    const data = readJson(a.file).data;
    const items = diet.items(a);
    const gone = items.filter((x) => !(getList(data, x.list) || []).includes(x.value));
    // A record left `pending` by a run that stopped before its write lists entries the user never saw.
    if (!a.pending) entry.declined = [...new Set([...(entry.declined || []), ...gone.map((x) => x.name)])];
    delete a.pending;
    // A name may hold two entries (a rule and its copy): they go together.
    const lost = new Set(gone.map((x) => x.name));
    const drop = new Set(items.filter((x) => lost.has(x.name)).map(itemId));
    // An entry that is no longer the one asked for under that name (another list, another path) goes too.
    const asked = new Map();
    for (const x of wanted) asked.set(x.name, (asked.get(x.name) || new Set()).add(itemId(x)));
    for (const x of items) if (heals(x) || (asked.has(x.name) && !asked.get(x.name).has(itemId(x)))) drop.add(itemId(x));
    if (drop.size) {
      const failed = removeEntries(p, diet, entry, drop);
      if (failed) return failed;
    }
  }
  const declined = new Set(entry.declined || []);
  const held = new Set(entry.applied ? diet.items(entry.applied).map(itemId) : []);
  const open = wanted.filter((x) => !declined.has(x.name) && !held.has(itemId(x)));
  if (!open.length) return null;
  const file = settingsFile(p);
  const why = addRefusal(p, diet.lists, diet.label) || (diet.refuse ? diet.refuse(open) : null);
  if (why) return why;
  const prior = readJson(file);
  const data = prior.data;
  let add = open.filter((x) => !(getList(data, x.list) || []).includes(x.value));      // the user's own entry is never recorded
  // A copy goes only beside an entry that is Cheaper's.
  const mine = new Set([...(entry.applied ? diet.items(entry.applied) : []), ...add.filter((x) => !x.copy)].map((x) => x.name));
  add = add.filter((x) => !x.copy || mine.has(x.name));
  if (!add.length) return null;
  const before = entry.applied && JSON.parse(JSON.stringify(entry.applied));
  const dir = path.dirname(file);
  const newDir = !exists(dir);
  const made = entry.applied || diet.made(file, { createdFile: !prior.exists, createdDir: newDir });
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
  let failed = null;
  try {
    fs.mkdirSync(dir, { recursive: true });
    for (const x of add) diet.add(made, x);
    entry.applied = Object.assign(made, folderIds(p.root), { at: new Date().toISOString(), pending: true });
    if (persist) persist();
    if (!writeSettings(p, file, data, prior)) failed = changedMeanwhile(file);
  } catch (e) { failed = notWritten(file, e); }
  if (failed) {
    if (before) entry.applied = before; else delete entry.applied;
    if (newDir) try { fs.rmdirSync(dir); } catch { /* not made, or in use by now */ }
    if (persist) persist();
    return failed;
  }
  delete made.pending;
  return null;
}

// ---------------------------------------------------------------------------- records and runs
// A diet also gives `command`, `what`, `paths(opts)`, `mode(opts)`, `load(p)`, `folders(p)`, `prepare(p, now, list)` and
// `render(report)`.

const saveRecord = (p, rec) => writeJsonAtomic(p.record, rec, null, 0o600);

// A record that cannot be read may be the only list of entries: it is never written over or purged.
const recordBroken = (p) => !readJson(p.record).ok;

const hasApplied = (rec) => Object.values(rec.projects).some((v) => v.applied);

// Which folder an entry was written in, as `device:number`. The number stays when a folder is renamed or moved on one
// volume; the device may change when the volume is mounted again, so only the numbers are compared. A record of an older
// version has no `rootId`: an unknown id fits any folder.
function folderId(dir) {
  try { const st = fs.statSync(dir); return st.dev + ':' + st.ino; } catch { return null; }
}
const folderIds = (root) => ({ rootId: folderId(root), dirId: folderId(path.join(root, '.claude')) });
const number = (id) => String(id).split(':')[1];
const sameFolder = (a, b) => !a || !b || number(a) === number(b);

// Is the folder `dir` older than the entries on record in `a`? Linux file systems give the number of a deleted folder to
// a new one, and only its age tells the two apart. Null when that is not known: Node then says 0, or the last change.
function older(dir, a) {
  let st;
  try { st = fs.statSync(dir); } catch { return null; }
  return st.birthtimeMs && st.birthtimeMs !== st.ctimeMs ? Math.floor(st.birthtimeMs) <= Date.parse(a.at) : null;
}
const writtenIn = (a, dir) => sameFolder(a.rootId, folderId(dir)) && older(dir, a) !== false;
// The very folder, by device and number: true, false, or null when its age is not known.
const itself = (a, dir) => (a.rootId && a.rootId === folderId(dir) ? older(dir, a) : false);

// Does this settings file list an entry of the record? Null when the file cannot be read.
function listsEntry(diet, a, file) {
  const r = readJson(file);
  return r.ok ? diet.items(a).some((x) => [].concat(getList(r.data, x.list) || []).includes(x.value)) : null;
}

// Puts the entry of `from` under the path `to`, with the choices made at both.
function moveEntry(rec, from, to) {
  const own = rec.projects[to];
  const entry = rec.projects[from];
  const merged = Object.assign({}, own, entry);
  for (const k of ['keep', 'declined']) {
    const both = new Set([...((own && own[k]) || []), ...(entry[k] || [])]);
    if (both.size) merged[k] = [...both];
  }
  delete merged.was;
  if (exists(from)) delete entry.applied; else delete rec.projects[from];
  rec.projects[to] = merged;
}

// The record follows the folder, not the path. The caller saves `rec` (`status` does not).
function adopt(p, diet, rec) {
  const held = Object.entries(rec.projects).filter(([, e]) => e.applied).map(([root, entry]) => ({ root, entry, a: entry.applied }));
  // Another folder is at a recorded path: the entry is put under a name that is no path, so it counts as a project that
  // is not there until its own folder is found. An empty folder may be a mount point: the project is just not there.
  for (const { root, entry, a } of held) {
    if (writtenIn(a, root) || (root !== p.root && rootState(root) === 'absent')) continue;
    // The same project copied back from a backup or another disk is a new folder, and its file still lists the entries.
    const other = held.some((x) => x.a !== a && x.a.rootId && writtenIn(x.a, root));
    if (!other && listsEntry(diet, a, a.file) !== false) continue;
    const name = root + ' (moved, folder ' + (number(a.rootId) || 'unknown');
    let key = name + ')';
    for (let n = 2; rec.projects[key]; n++) key = name + ', ' + n + ')';
    rec.projects[key] = Object.assign({}, entry, { was: root });
    delete entry.applied;
  }
  // Its own folder is at the old path again: whichever project this command runs in, the entry goes back there.
  for (const [key, entry] of Object.entries(rec.projects)) {
    if (!entry.was || !entry.applied || !exists(entry.was) || (rec.projects[entry.was] || {}).applied) continue;
    if (writtenIn(entry.applied, entry.was)) moveEntry(rec, key, entry.was);
  }
  const own = rec.projects[p.root];
  const file = settingsFile(p);
  const ids = folderIds(p.root);
  if (own && own.applied) {
    const a = own.applied;
    const differs = a.rootId !== ids.rootId || a.dirId !== ids.dirId || older(p.root, a) === false;
    if (differs && listsEntry(diet, a, file)) Object.assign(a, ids, { at: new Date().toISOString() });
    return;
  }
  for (const [root, entry] of Object.entries(rec.projects)) {
    const a = entry.applied;
    if (!a) continue;
    // The very folder counts also when the user deleted the entries or all of `.claude`. Where its age is not known,
    // `.claude` must have its old number too. On a volume that got another device number, or for a project put back from
    // a copy, it is the same `.claude` and an entry in it.
    const same = itself(a, p.root);
    if (!(same === null ? ids.dirId && a.dirId === ids.dirId : same)
      && !(a.dirId && ids.dirId && sameFolder(a.dirId, ids.dirId) && listsEntry(diet, a, file))) continue;
    Object.assign(a, ids, { file });
    moveEntry(rec, root, p.root);
    return;
  }
}

// 'there'; 'absent' (also an empty folder, which may be a mount point); or the error code of a folder that cannot be read.
function rootState(root) {
  try { return fs.readdirSync(root).length ? 'there' : 'absent'; } catch (e) { return e.code === 'ENOENT' || e.code === 'ENOTDIR' ? 'absent' : e.code; }
}

// Every recorded entry of every project (or only those of `names`). A file that cannot be edited keeps its record, and
// so does a project whose folder is not there: it may be on a volume that is not mounted. `forgetMissing` drops those,
// and names what may still be in their files. Call `adopt` first.
function removeEverywhere(p, diet, rec, names, forgetMissing) {
  const results = [];
  for (const [root, entry] of Object.entries(rec.projects)) {
    if (!entry.applied) continue;
    const items = diet.items(entry.applied).filter((x) => !names || names.includes(x.name));
    if (!items.length) continue;
    let state = rootState(root);
    if (state === 'absent' && itself(entry.applied, root) !== false) state = 'there';   // empty, and no mount point
    if (state === 'absent' && forgetMissing) {
      delete entry.applied;
      if (entry.was) delete rec.projects[root];
      results.push({ root, action: 'forgotten', entries: items.map((x) => x.list.join('.') + ': ' + x.value) });
      continue;
    }
    let why = null;
    if (state === 'there') why = removeEntries(p, diet, entry, new Set(items.map(itemId)));
    else if (state !== 'absent') why = 'the project folder cannot be read (' + state + ')';
    else {
      why = (entry.was && exists(entry.was) ? 'another folder is at its path now' : 'the project folder is not there (renamed, moved, deleted or not mounted)')
        + '. If it was renamed or moved, run `' + diet.command + ' restore` inside it; if it is gone for good, run `'
        + diet.command + ' restore --forget-missing`';
    }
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

const BUSY = 'another process is writing; try again';

// A change the user asked for: it moves `epoch`, so a scan that is running writes nothing.
function byUser(diet, opts, change) {
  const p = diet.paths(opts);
  if (!exists(p.record) && !change.creates) return { ok: true, results: [], pending: 0 };
  if (recordBroken(p)) return { ok: false, results: [], pending: 1, error: p.record + ' is not readable JSON; fix it first' };
  fs.mkdirSync(p.cheaperDir, { recursive: true });
  const out = withWriteLock(p, () => {
    const rec = diet.load(p);
    rec.epoch += 1;
    adopt(p, diet, rec);
    const results = change.run(p, rec);
    if (results.error) return { ok: false, results: [], pending: 0, error: results.error };
    saveRecord(p, rec);
    return { ok: !results.some((r) => r.action === 'left'), results, pending: recordCount(diet, opts) };
  });
  return out || { ok: false, results: [], pending: recordCount(diet, opts), error: BUSY };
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
        adopt(p, diet, rec);
        const results = removeEverywhere(p, diet, rec);
        saveRecord(p, rec);
        return results;
      });
    }
    if (state === 'off' || o.restoreOnly) x.out = { ok: true, state, skipped: state === 'off' ? 'off' : 'restore only' };
  }
  const live = all.filter((x) => !x.out);
  if (live.length) {
    const p = live[0].p;
    fs.mkdirSync(p.cheaperDir, { recursive: true });
    const release = tryLock(p.scanLock, SCAN_LOCK_STALE_MS);
    if (!release) for (const x of live) x.out = { ok: true, state: x.state, skipped: 'busy' };
    else try { scanAndWrite(live, p, o); } finally { release(); }
  }
  // What could not be restored is an error of the whole run (null: the write lock was not to be had).
  return all.map(({ out, restored }) => {
    if (restored === undefined) return out;
    const ok = out.ok && !!restored && !restored.some((r) => r.action === 'left');
    return Object.assign(out, { ok, restored: restored || [] }, restored ? {} : { error: BUSY });
  });
}

function scanAndWrite(live, base, o) {
  const clock = o.clock || Date.now;
  const until = clock() + (o.limitMs !== undefined ? o.limitMs : (o.auto ? AUTO_LIMIT_MS : HAND_LIMIT_MS));
  const expired = () => clock() >= until;
  const now = o.now || Date.now();
  // Read before the history is listed, which takes a while: a restore or keep from here on wins over this run.
  for (const x of live) {
    if (!exists(x.p.record)) withWriteLock(x.p, () => { if (!exists(x.p.record)) saveRecord(x.p, x.diet.load(x.p)); });
    x.epoch = x.diet.load(x.p).epoch;
  }
  base.folders = new Set(live.flatMap((x) => x.diet.folders(x.p)));
  const list = transcripts(base, now);
  for (const x of live) x.run = x.diet.prepare(x.p, now, list);
  const save = () => { if (exists(base.cheaperDir)) for (const x of live) x.run.save(); };
  scan(live.map((x) => x.run.scanner), list, expired, save);
  if (o.beforeWrite) o.beforeWrite();                 // tests: what happens between the scan and the write
  const late = live.filter((x) => x.run.relist);
  if (late.length) {
    const again = transcripts(base, now);
    again.incomplete = again.incomplete || list.incomplete;
    for (const x of late) x.run.relist(again);
    scan(late.map((x) => x.run.scanner), again, expired);
  }
  // Uninstalled meanwhile (the data folder or this command): nothing could take an entry back.
  const removed = () => !exists(base.cheaperDir) || !exists(__filename);
  if (removed()) { for (const x of live) x.out = { ok: true, state: x.state, skipped: 'removed' }; return; }
  save();
  for (const x of live) {
    const out = withWriteLock(x.p, () => {
      const rec = x.diet.load(x.p);
      adopt(x.p, x.diet, rec);
      // A restore or keep made during the scan, or a switch turned since, wins over this run.
      if (rec.epoch !== x.epoch || x.diet.mode(o) !== x.state || removed()) return { ok: true, state: x.state, skipped: 'changed' };
      return x.run.commit(rec, now, x.state);
    });
    x.out = out || { ok: true, state: x.state, skipped: 'busy' };
  }
}

// ---------------------------------------------------------------------------- output

// What a restore did, a line each. Empty when it did nothing because of what `said` prints in red.
function restoredText(diet, results) {
  const done = results.filter((x) => x.action === 'restored').length;
  const lines = done ? ['restored the ' + diet.what + ' in ' + done + ' project(s); new sessions load them'] : [];
  for (const x of results) {
    if (x.action !== 'forgotten') continue;
    lines.push('forgot ' + x.root + '. If you still have that folder, delete this from its .claude/settings.local.json: ' + x.entries.join(', '));
  }
  return results.length ? lines : ['nothing to restore'];
}

// Prints what was done and, in red, what was not (exit code 1).
function said(r, lines) {
  if (!r.error) for (const x of lines) console.log('  ' + c.green('✓ ') + x);
  if (r.error) console.log('  ' + c.red('✗ ') + r.error);
  for (const x of r.results) if (x.action === 'left') console.log('  ' + c.red('✗ ') + x.root + ': ' + x.reason);
  if (!r.ok) process.exitCode = 1;
}

function printSync(diet, s, json) {
  if (json) console.log(JSON.stringify(s, null, 2));
  else {
    if (!s.skipped) console.log(diet.render(s));
    if (s.restored) said({ ok: s.ok, error: s.error, results: s.restored }, restoredText(diet, s.restored));
    else if (s.skipped) console.log('  ' + c.dim('nothing done: ' + (s.skipped === 'off' ? 'the ' + diet.label + ' switch is off' : s.skipped)));
  }
  if (!s.ok) process.exitCode = 1;
}

module.exports = {
  DAY_MS, STATES, sha, exists, resolveRoot, basePaths, mode, encode, transcripts, readLines, scan,
  tryLock, withWriteLock, settingsFile, getList, unreadableReason, writeSettings, addRefusal, removeEntries, reconcile,
  saveRecord, recordBroken, hasApplied, removeEverywhere, recordCount, byUser, adopt, sync, restoredText, said, printSync,
};
