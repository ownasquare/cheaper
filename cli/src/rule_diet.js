'use strict';
// `cheaper rules`: the rule diet (specs/013-rule-diet, docs/plugin/2026-12-29-rule-diet.md).
//
// Claude Code loads every rule file under `<claude dir>/rules` without `paths:` frontmatter into every new session.
// This module reads a project's own history to find rules it shows no sign of, reports them (switch `shadow`), and,
// with the switch `on`, keeps them out of new sessions of that project through `claudeMdExcludes`.
//
// RULES THAT MATTER
//   * No rule file is edited or moved. Under `off` nothing is scanned.
//   * Stored data is rule names, verdicts, counts, digests of signals and of transcript paths, and project root
//     folders. Never a prompt, a matched text or a transcript path.
//   * An unread part of the history never makes a candidate; a sign found in a partial scan does keep a rule.

const fs = require('fs');
const os = require('os');
const path = require('path');
const cp = require('child_process');
const crypto = require('crypto');
const { c } = require('./util');
const { readJson, writeJsonAtomic, backup } = require('./tool_diet');

const DAY_MS = 86400000;
const WINDOW_DAYS = 30;
const MIN_SIGNALS = 3;          // proposed thresholds (FR-008)
const MIN_SESSIONS = 10;
const MIN_SPAN_DAYS = 7;
const MIN_AGE_DAYS = 7;
const FORGET_PROJECT_DAYS = 90;
const AUTO_LIMIT_MS = 120000;
const HAND_LIMIT_MS = 30 * 60000;
const SCAN_LOCK_STALE_MS = 35 * 60000;
const WRITE_LOCK_STALE_MS = 60000;
const CHUNK = 8 * 1024 * 1024;
const CHARS_PER_TOKEN = 3.5;
const PROTECTED = /security|secret|safety|privacy|permission|credential|destructive/i;
const STATES = ['off', 'shadow', 'on'];

const sha = (s) => crypto.createHash('sha256').update(String(s)).digest('hex');
const exists = (p) => { try { fs.lstatSync(p); return true; } catch { return false; } };
const truthy = (v) => /^(1|true|yes|on)$/i.test(String(v || '').trim());
const estTokens = (chars) => Math.ceil(chars / CHARS_PER_TOKEN);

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

function resolvePaths(opts) {
  const o = opts || {};
  const env = o.env || process.env;
  const home = o.home || os.homedir();
  const claudeDir = o.claudeDir || env.CLAUDE_CONFIG_DIR || path.join(home, '.claude');
  const cheaperDir = o.cheaperDir || path.join(home, '.cheaper');
  return {
    env, home, claudeDir, cheaperDir,
    platform: o.platform || process.platform,
    rulesDir: path.join(claudeDir, 'rules'),
    projectsDir: path.join(claudeDir, 'projects'),
    features: env.CHEAPER_FEATURES_FILE || path.join(cheaperDir, 'features.json'),
    record: path.join(cheaperDir, 'rule-diet.json'),
    scan: path.join(cheaperDir, 'rule-diet-scan.json'),
    backups: path.join(cheaperDir, 'rule-diet-backups'),
    scanLock: path.join(cheaperDir, 'rule-diet.lock'),
    writeLock: path.join(cheaperDir, 'rule-diet.write.lock'),
    root: resolveRoot(o.projectDir || process.cwd()),
  };
}

// FR-001: the kill switch, the stored choice, the variable (`shadow` and `on` only), off.
function mode(opts) {
  const p = resolvePaths(opts);
  if (truthy(p.env.CHEAPER_LAYERS_DISABLE)) return 'off';
  try {
    const doc = JSON.parse(fs.readFileSync(p.features, 'utf8'));
    const chosen = doc.version === 1 && doc.overrides && typeof doc.overrides === 'object' ? doc.overrides.rule_diet : undefined;
    if (STATES.includes(chosen)) return chosen;
  } catch { /* the variable alone */ }
  const v = String(p.env.CHEAPER_RULE_DIET || '').trim().toLowerCase();
  return v === 'shadow' || v === 'on' ? v : 'off';
}

// ---------------------------------------------------------------------------- rules and signals

function frontmatter(text) {
  if (!text.startsWith('---')) return '';
  const end = text.indexOf('\n---', 3);
  return end === -1 ? '' : text.slice(3, end);
}

// Identifiers in code spans and code blocks: 5 or more characters with an inner `_ . -` or a lower-to-upper change.
function identifiers(text) {
  const code = [];
  const rest = text.replace(/^[ \t]*(```|~~~)[^\n]*\n([\s\S]*?)^[ \t]*\1[ \t]*$/gm, (m, f, body) => { code.push(body); return ''; });
  for (const m of rest.matchAll(/`([^`\n]+)`/g)) code.push(m[1]);
  const out = new Set();
  for (const chunk of code) {
    for (const raw of chunk.match(/[A-Za-z0-9_.-]+/g) || []) {
      const word = raw.replace(/^[._-]+|[._-]+$/g, '');
      if (word.length >= 5 && (/[_.-]/.test(word) || /[a-z][A-Z]/.test(word))) out.add(word.toLowerCase());
    }
  }
  return out;
}

function ruleFiles(dir) {
  const out = [];
  const seen = new Set();
  const walk = (d) => {
    let names;
    try { names = fs.readdirSync(d).sort(); } catch { return; }
    let real;
    try { real = fs.realpathSync(d); } catch { return; }
    if (seen.has(real)) return;
    seen.add(real);
    for (const n of names) {
      const f = path.join(d, n);
      let st;
      try { st = fs.statSync(f); } catch { continue; }
      if (st.isDirectory()) walk(f);
      else if (n.endsWith('.md')) out.push({ file: f, st });
    }
  };
  walk(dir);
  return out;
}

function loadRules(p) {
  const rules = [];
  const counts = new Map();
  for (const { file, st } of ruleFiles(p.rulesDir)) {
    let text;
    try { text = fs.readFileSync(file, 'utf8'); } catch { continue; }
    const fm = frontmatter(text);
    const found = identifiers(text);
    for (const s of found) counts.set(s, (counts.get(s) || 0) + 1);
    const name = path.relative(p.rulesDir, file).split(path.sep).join('/').replace(/\.md$/, '');
    rules.push({
      name, file, chars: text.length, birth: st.birthtimeMs, changed: st.ctimeMs, found,
      onDemand: /^paths\s*:/m.test(fm),
      marked: /^cheaper\s*:\s*["']?keep["']?\s*$/m.test(fm),
    });
  }
  for (const r of rules) {
    const own = path.posix.basename(r.name).toLowerCase();
    r.signals = [...r.found].filter((s) => counts.get(s) <= 2 && s !== own).sort();
    r.needles = [own, ...r.signals];
    r.sig = sha(r.needles.join('\n')).slice(0, 16);
    delete r.found;
  }
  return rules;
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

function strings(value, out) {
  if (typeof value === 'string') out.push(value);
  else if (value && typeof value === 'object') for (const v of Object.values(value)) strings(v, out);
}

const stripReminders = (t) => t.replace(/<system-reminder>[\s\S]*?(<\/system-reminder>|$)/g, '');

// FR-005, an allow-list read by field: the texts of one transcript record that are evidence. Everything else,
// above all attachments and tool results (which hold the rule text), gives none.
function evidence(rec, sub) {
  const out = [];
  if (!rec || typeof rec !== 'object') return out;
  const content = rec.message && rec.message.content;
  if (rec.type === 'assistant') {
    if (typeof content === 'string') out.push(content);
    else if (Array.isArray(content)) {
      for (const b of content) {
        if (b && b.type === 'text' && typeof b.text === 'string') out.push(b.text);
        else if (b && b.type === 'tool_use') strings(b.input, out);
      }
    }
  } else if (rec.type === 'user' && !sub) {
    const origin = rec.origin && typeof rec.origin === 'object' ? rec.origin.kind : rec.origin;
    if (rec.isMeta || rec.isCompactSummary || rec.isSidechain || rec.toolUseResult !== undefined) return out;
    if (origin !== undefined && origin !== null && origin !== 'human') return out;
    if (typeof content === 'string') out.push(stripReminders(content));
    else if (Array.isArray(content) && !content.some((b) => b && b.type === 'tool_result')) {
      for (const b of content) if (b && b.type === 'text' && typeof b.text === 'string') out.push(stripReminders(b.text));
    }
  }
  return out;
}

// Reads one transcript and adds the names of the rules with a sign to `found`. Returns false when time ran out.
function readTranscript(t, rules, expired, found) {
  let fd;
  let any = false;
  const pending = rules.filter((r) => !found.has(r.name));
  const line = (text) => {
    if (!text.includes('"type":"assistant"') && !text.includes('"type":"user"')) return;
    let rec;
    try { rec = JSON.parse(text); } catch { return; }
    const parts = evidence(rec, t.sub);
    if (!parts.length) return;
    any = true;
    const hay = parts.join('\n').toLowerCase();
    for (const r of pending) if (!found.has(r.name) && r.needles.some((n) => hay.includes(n))) found.add(r.name);
  };
  try {
    fd = fs.openSync(t.file, 'r');
    const buf = Buffer.alloc(Math.min(CHUNK, Math.max(1, t.size)));
    let carry = [];
    let at = 0;
    while (at < t.size) {
      if (expired()) return { done: false, any };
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
    return { done: true, any };
  } catch {
    return { done: false, any };
  } finally {
    if (fd !== undefined) try { fs.closeSync(fd); } catch { /* ignore */ }
  }
}

// ---------------------------------------------------------------------------- saved state

function loadRecord(p) {
  const r = readJson(p.record);
  const d = r.exists && r.ok ? r.data : {};
  const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});
  return {
    version: 1, epoch: Number.isInteger(d.epoch) ? d.epoch : 0,
    keep: Array.isArray(d.keep) ? d.keep.filter((n) => typeof n === 'string') : [],
    firstSeen: obj(d.firstSeen), projects: obj(d.projects),
  };
}

const saveRecord = (p, rec) => writeJsonAtomic(p.record, rec, null, 0o600);

// A record that cannot be read may be the only list of exclusions: it is never written over or purged.
const recordBroken = (p) => { const r = readJson(p.record); return r.exists && !r.ok; };

function loadScan(p) {
  const r = readJson(p.scan);
  const roots = r.exists && r.ok && r.data.roots && typeof r.data.roots === 'object' ? r.data.roots : {};
  return { version: 1, roots };
}

const emptyRoot = () => ({ gen: 0, rules: {}, files: {} });

// A changed or new rule takes a new number, so entries read before it no longer cover it.
function syncRules(state, rules) {
  const changed = rules.filter((r) => !state.rules[r.name] || state.rules[r.name].sig !== r.sig);
  if (changed.length) {
    state.gen += 1;
    for (const r of changed) state.rules[r.name] = { sig: r.sig, gen: state.gen };
  }
  const names = new Set(rules.map((r) => r.name));
  for (const n of Object.keys(state.rules)) if (!names.has(n)) delete state.rules[n];
}

const covers = (state, t, name) => {
  const e = state.files[t.key];
  return !!e && e.size === t.size && e.gen >= state.rules[name].gen;
};

function seenNames(state) {
  const seen = new Set();
  for (const e of Object.values(state.files)) {
    for (const n of e.seen || []) if (state.rules[n] && e.gen >= state.rules[n].gen) seen.add(n);
  }
  return seen;
}

// Drops entries of transcripts that left the window, vanished or shrank.
function pruneFiles(state, list) {
  const live = new Map(list.map((t) => [t.key, t]));
  for (const [k, e] of Object.entries(state.files)) {
    if (!live.has(k) || e.size > live.get(k).size) delete state.files[k];
  }
}

function scanFiles(state, rules, list, expired, save) {
  const judged = rules.filter((r) => !r.onDemand);
  const seen = seenNames(state);
  let lastSave = Date.now();
  for (const t of list) {
    const unseen = judged.filter((r) => !seen.has(r.name));
    if (!unseen.length) break;
    if (unseen.every((r) => covers(state, t, r.name))) continue;
    if (expired()) break;
    const found = new Set();
    const res = readTranscript(t, judged, expired, found);
    const prior = state.files[t.key];
    if (!res.done && prior) for (const n of prior.seen || []) if (state.rules[n] && prior.gen >= state.rules[n].gen) found.add(n);
    // A transcript read in part never covers a rule (size -1), and its signs still count.
    state.files[t.key] = {
      size: res.done ? t.size : -1, day: t.day, counted: !!(t.counted && !t.sub && (res.any || (prior && prior.counted))),
      gen: state.gen, seen: [...found],
    };
    for (const n of found) seen.add(n);
    if (!res.done) break;
    if (Date.now() - lastSave > 10000) { save(); lastSave = Date.now(); }
  }
}

// ---------------------------------------------------------------------------- verdicts

function history(state, list) {
  let total = 0;
  let read = 0;
  let sessions = 0;
  const days = [];
  for (const t of list) {
    total += t.size;
    const e = state.files[t.key];
    if (e && e.size === t.size) read += t.size;
    if (e && e.counted) { sessions += 1; days.push(e.day); }
  }
  return {
    sessions, days: days.length ? Math.max(...days) - Math.min(...days) : 0,
    readShare: total ? Math.round((read / total) * 1000) / 1000 : 1,
  };
}

function judge(rules, state, list, rec, now) {
  const seen = seenNames(state);
  const h = history(state, list);
  const out = {};
  for (const r of rules) {
    const first = Date.parse(rec.firstSeen[r.name] || '');
    const old = [r.birth, r.changed, first].some((t) => t > 0 && now - t >= MIN_AGE_DAYS * DAY_MS);
    let v = 'candidate';
    if (r.onDemand) v = 'loads on demand';
    else if (PROTECTED.test(r.name) || r.marked) v = 'protected';
    else if (rec.keep.includes(r.name)) v = 'kept';
    else if (seen.has(r.name)) v = 'used';
    else if (r.signals.length < MIN_SIGNALS) v = 'cannot judge';
    else if (list.some((t) => !covers(state, t, r.name))) v = 'still reading';
    else if (h.sessions < MIN_SESSIONS || h.days < MIN_SPAN_DAYS) v = 'not enough history';
    else if (!old) v = 'too new';
    out[r.name] = v;
  }
  return { verdicts: out, history: h };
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

const KEY = 'claudeMdExcludes';
const GLOB = /[*?[\]{}]/;
// Verdicts that take an exclusion back. "still reading" and "not enough history" only stop a new one.
const HEAL = ['used', 'protected', 'kept', 'loads on demand', 'cannot judge'];

const real = (p) => { try { return fs.realpathSync(p); } catch { return path.resolve(p); } };
const isLink = (p) => { try { return fs.lstatSync(p).isSymbolicLink(); } catch { return false; } };

const gitStatus = (root, args) => cp.spawnSync('git', ['-C', root, ...args], { stdio: 'ignore', timeout: 5000 }).status;

// Why the file cannot be touched at all (also on restore), or null.
function unreadableReason(file) {
  if (isLink(file) || isLink(path.dirname(file))) return file + ' or its folder is a symlink';
  const r = readJson(file);
  if (!r.ok) return file + ' is ' + r.error;
  if (r.exists && r.data[KEY] !== undefined && !Array.isArray(r.data[KEY])) return KEY + ' in ' + file + ' is not an array';
  return null;
}

// FR-011: why no exclusion is added to this project, or null.
function addRefusal(p) {
  if (p.platform === 'win32') return 'on Windows the rule diet only reports';
  if (real(p.root) === real(p.home)) return 'this project is the home folder';
  try {
    if (process.getuid && fs.statSync(p.root).uid !== process.getuid()) return 'the project folder is not yours';
  } catch { return 'the project folder cannot be read'; }
  const file = path.join(p.root, '.claude', 'settings.local.json');
  const why = unreadableReason(file);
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

const without = (applied, drop) => {
  const keepIdx = applied.names.map((n, i) => i).filter((i) => !drop.has(applied.paths[i]));
  const names = keepIdx.map((i) => applied.names[i]);
  const sigs = {};
  for (const n of names) if (applied.sigs && applied.sigs[n]) sigs[n] = applied.sigs[n];
  return Object.assign({}, applied, { names, paths: keepIdx.map((i) => applied.paths[i]), sigs });
};

// Removes the recorded paths `drop` (a Set) that are still in the file, then the key, file and folder that Cheaper
// created and that are now empty. Updates `entry.applied`. Returns null, or why nothing was written.
function removeEntries(p, entry, drop) {
  const a = entry.applied;
  const why = unreadableReason(a.file);
  if (why) return why;
  const r = readJson(a.file);
  if (r.exists && Array.isArray(r.data[KEY])) {
    const left = r.data[KEY].filter((x) => !(drop.has(x) && a.paths.includes(x)));
    if (left.length !== r.data[KEY].length) {
      if (!left.length && a.createdKey) delete r.data[KEY];
      else r.data[KEY] = left;
      if (a.createdFile && !Object.keys(r.data).length) fs.unlinkSync(a.file);
      else if (!writeSettings(p, a.file, r.data, r)) return a.file + ' changed while it was being written';
    }
  }
  const next = without(a, drop);
  if (next.names.length) entry.applied = next;
  else {
    delete entry.applied;
    if (a.createdDir) try { fs.rmdirSync(path.dirname(a.file)); } catch { /* not empty */ }
  }
  return null;
}

const hasApplied = (rec) => Object.values(rec.projects).some((v) => v.applied);

// Every recorded exclusion of every project (or only the rules `names`). A file that cannot be edited keeps its record.
function removeEverywhere(p, rec, names) {
  const results = [];
  for (const [root, entry] of Object.entries(rec.projects)) {
    const a = entry.applied;
    if (!a) continue;
    const paths = a.paths.filter((x, i) => !names || names.includes(a.names[i]));
    if (!paths.length) continue;
    const why = removeEntries(p, entry, new Set(paths));
    results.push({ root, action: why ? 'left' : 'restored', reason: why || undefined });
  }
  return results;
}

// Under `on`, this project's file is brought to the verdicts. Returns why nothing was added, or null.
function reconcile(p, rec, entry, rules, verdicts) {
  const file = path.join(p.root, '.claude', 'settings.local.json');
  const byName = new Map(rules.map((r) => [r.name, r]));
  const a = entry.applied;
  if (a) {
    const why = unreadableReason(a.file);
    if (why) return why;
    // The user deleted an entry Cheaper added: it is not added again until `unkeep`.
    const current = readJson(a.file).data[KEY] || [];
    const gone = new Set(a.paths.filter((x) => !current.includes(x)));
    const declined = a.names.filter((n, i) => gone.has(a.paths[i]));
    entry.declined = [...new Set([...(entry.declined || []), ...declined])];
    const drop = new Set(gone);
    a.names.forEach((n, i) => {
      const r = byName.get(n);
      if (!r || HEAL.includes(verdicts[n]) || (a.sigs && a.sigs[n] !== r.sig)) drop.add(a.paths[i]);
    });
    if (drop.size) {
      const failed = removeEntries(p, entry, drop);
      if (failed) return failed;
    }
  }
  const declined = new Set(entry.declined || []);
  const excluded = new Set(entry.applied ? entry.applied.paths : []);
  const wanted = rules.filter((r) => verdicts[r.name] === 'candidate' && !declined.has(r.name) && !excluded.has(r.file));
  if (!wanted.length) return null;
  const why = addRefusal(p) || (wanted.some((r) => GLOB.test(r.file)) ? 'a rule path has glob characters' : null);
  if (why) return why;
  const prior = readJson(file);
  const data = prior.data;
  const list = Array.isArray(data[KEY]) ? data[KEY] : [];
  const add = wanted.filter((r) => !list.includes(r.file));    // the user's own entry is never recorded
  if (!add.length) return null;
  const made = entry.applied || {
    file, names: [], paths: [], sigs: {}, createdKey: data[KEY] === undefined, createdFile: !prior.exists,
    createdDir: !exists(path.dirname(file)),
  };
  fs.mkdirSync(path.dirname(file), { recursive: true });
  data[KEY] = list.concat(add.map((r) => r.file));
  if (!writeSettings(p, file, data, prior)) return file + ' changed while it was being written';
  for (const r of add) {
    made.names.push(r.name);
    made.paths.push(r.file);
    made.sigs[r.name] = r.sig;
  }
  made.at = new Date().toISOString();
  entry.applied = made;
  return null;
}

// A change the user asked for: it moves `epoch`, so a scan that is running writes nothing.
function byUser(o, change) {
  const p = resolvePaths(o);
  if (!exists(p.record) && !change.creates) return { ok: true, results: [], pending: 0 };
  if (recordBroken(p)) return { ok: false, results: [], pending: 1, error: p.record + ' is not readable JSON; fix it first' };
  fs.mkdirSync(p.cheaperDir, { recursive: true });
  const out = withWriteLock(p, () => {
    const rec = loadRecord(p);
    rec.epoch += 1;
    const results = change.run(p, rec);
    saveRecord(p, rec);
    return { ok: !results.some((r) => r.action === 'left'), results, pending: recordCount(o) };
  });
  return out || { ok: false, results: [], pending: recordCount(o), error: 'another process is writing; try again' };
}

const restore = (opts) => byUser(opts, { run: (p, rec) => removeEverywhere(p, rec) });

const cleanName = (n) => String(n || '').replace(/\.md$/, '');

function keep(name, opts) {
  const n = cleanName(name);
  return byUser(opts, { creates: true, run: (p, rec) => {
    if (!rec.keep.includes(n)) rec.keep.push(n);
    return removeEverywhere(p, rec, [n]);
  } });
}

function unkeep(name, opts) {
  const n = cleanName(name);
  return byUser(opts, { run: (p, rec) => {
    rec.keep = rec.keep.filter((x) => x !== n);
    for (const e of Object.values(rec.projects)) if (e.declined) e.declined = e.declined.filter((x) => x !== n);
    return [];
  } });
}

// Projects that still hold an exclusion by Cheaper.
function recordCount(opts) {
  const p = resolvePaths(opts);
  if (recordBroken(p)) return 1;
  return Object.values(loadRecord(p).projects).filter((v) => v.applied).length;
}

// ---------------------------------------------------------------------------- status and sync

function ruleRows(rules, verdicts, excluded) {
  return rules.map((r) => ({
    name: r.name, verdict: verdicts[r.name], tokens: estTokens(r.chars), excluded: excluded.has(r.name), signals: r.signals.length,
  }));
}

function report(p, state, rules, verdicts, h) {
  const rec = loadRecord(p);
  const entry = rec.projects[p.root] || {};
  const excluded = new Set((entry.applied && entry.applied.names) || []);
  const rows = ruleRows(rules, verdicts, excluded);
  const always = rows.filter((r) => r.verdict !== 'loads on demand');
  const sum = (list) => list.reduce((n, r) => n + r.tokens, 0);
  return {
    ok: true, state, root: p.root, history: h, rules: rows,
    tokens: {
      estimate: true, loaded: sum(always.filter((r) => !r.excluded)), excluded: sum(always.filter((r) => r.excluded)),
      candidate: sum(always.filter((r) => r.verdict === 'candidate')),
    },
  };
}

function status(opts) {
  const o = opts || {};
  const p = resolvePaths(o);
  const state = mode(o);
  const rules = loadRules(p);
  const verdicts = {};
  let h = null;
  if (state === 'off') for (const r of rules) verdicts[r.name] = 'not checked';
  else {
    const now = o.now || Date.now();
    const scan = loadScan(p).roots[p.root] || emptyRoot();
    const list = transcripts(p, now);
    syncRules(scan, rules);
    pruneFiles(scan, list);
    const res = judge(rules, scan, list, loadRecord(p), now);
    Object.assign(verdicts, res.verdicts);
    h = res.history;
  }
  const out = report(p, state, rules, verdicts, h);
  if (state === 'on') out.refused = addRefusal(p) || undefined;
  return out;
}

// One run of the scan, then a report. `auto` is the detached run the plugin hook starts.
function sync(opts) {
  const o = opts || {};
  const p = resolvePaths(o);
  const state = mode(o);
  if (recordBroken(p)) return { ok: false, state, skipped: 'the record ' + p.record + ' is not readable JSON' };
  // `off` and `shadow` hold no exclusion: every recorded project is restored, whichever project this is.
  let restored;
  if (state !== 'on' && exists(p.record) && hasApplied(loadRecord(p))) {
    restored = withWriteLock(p, () => {
      const rec = loadRecord(p);
      const results = removeEverywhere(p, rec);
      saveRecord(p, rec);
      return results;
    }) || [];
  }
  if (state === 'off') return { ok: true, state, skipped: 'off', restored };
  fs.mkdirSync(p.cheaperDir, { recursive: true });
  const release = tryLock(p.scanLock, SCAN_LOCK_STALE_MS);
  if (!release) return { ok: true, state, skipped: 'busy' };
  try {
    const clock = o.clock || Date.now;
    const until = clock() + (o.limitMs !== undefined ? o.limitMs : (o.auto ? AUTO_LIMIT_MS : HAND_LIMIT_MS));
    const now = o.now || Date.now();
    const startEpoch = loadRecord(p).epoch;
    const rules = loadRules(p);
    const list = transcripts(p, now);
    const scan = loadScan(p);
    const root = scan.roots[p.root] || emptyRoot();
    scan.roots[p.root] = root;
    syncRules(root, rules);
    pruneFiles(root, list);
    const save = () => { if (exists(p.cheaperDir)) writeJsonAtomic(p.scan, scan, null, 0o600); };
    scanFiles(root, rules, list, () => clock() >= until, save);
    if (o.beforeWrite) o.beforeWrite();                 // tests: what happens between the scan and the write
    if (!exists(p.cheaperDir)) return { ok: true, state, skipped: 'removed' };
    save();
    const out = withWriteLock(p, () => {
      const rec = loadRecord(p);
      // A restore or keep made during the scan, or a switch turned since, wins over this run.
      if (rec.epoch !== startEpoch || mode(o) !== state || !exists(p.cheaperDir)) return { ok: true, state, skipped: 'changed' };
      const today = new Date(now).toISOString().slice(0, 10);
      for (const r of rules) if (!rec.firstSeen[r.name]) rec.firstSeen[r.name] = today;
      for (const n of Object.keys(rec.firstSeen)) if (!rules.some((r) => r.name === n)) delete rec.firstSeen[n];
      const res = judge(rules, root, list, rec, now);
      const entry = rec.projects[p.root] || {};
      const refused = state === 'on' ? reconcile(p, rec, entry, rules, res.verdicts) : null;
      rec.projects[p.root] = Object.assign(entry, { at: new Date(now).toISOString(), history: res.history, verdicts: res.verdicts });
      for (const [key, v] of Object.entries(rec.projects)) {
        if (!v.applied && now - Date.parse(v.at || '') > FORGET_PROJECT_DAYS * DAY_MS) delete rec.projects[key];
      }
      saveRecord(p, rec);
      return Object.assign(report(p, state, rules, res.verdicts, res.history), { refused: refused || undefined, restored });
    });
    return out || { ok: true, state, skipped: 'busy' };
  } finally {
    release();
  }
}

// ---------------------------------------------------------------------------- output

function render(s) {
  const lines = ['', '  ' + c.bold('Rule diet') + '  ' + (s.state === 'off' ? c.dim('off') : c.green(s.state))];
  lines.push('  ' + c.dim('project  ' + s.root));
  if (s.history) {
    lines.push('  ' + c.dim('history  ' + s.history.sessions + ' session(s) over ' + s.history.days + ' day(s), '
      + Math.floor(s.history.readShare * 100) + '% of the bytes read' + (s.history.readShare < 1 ? '  (run `cheaper rules sync` to read on)' : '')));
  }
  if (s.refused) lines.push('  ' + c.amber('! nothing is excluded here: ' + s.refused));
  if (!s.rules.length) lines.push('  no rules');
  for (const r of s.rules) {
    lines.push('    ' + r.name.padEnd(36) + (r.excluded ? 'excluded' : r.verdict).padEnd(22) + c.dim('~' + r.tokens + ' tokens (estimate)'));
  }
  lines.push('  ' + c.dim('tokens, estimate (characters / 3.5): ' + s.tokens.loaded + ' loaded, ' + s.tokens.excluded
    + ' excluded, ' + s.tokens.candidate + ' candidate'));
  lines.push('');
  return lines.join('\n');
}

function flag(argv, name) { const i = argv.indexOf(name); return i === -1 ? null : (argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[i + 1] : true); }

const USAGE = '  usage: cheaper rules [status|sync|restore|keep <name>|unkeep <name>] [--json] [--project <dir>]';

function said(r, text) {
  if (r.error) console.log('  ' + c.red('✗ ') + r.error);
  for (const x of r.results) if (x.action === 'left') console.log('  ' + c.red('✗ ') + x.root + ': ' + x.reason);
  if (!r.ok) process.exitCode = 1;
  else console.log('  ' + c.green('✓ ') + text);
}

function run(argv, opts) {
  const a = argv || [];
  const sub = a[0] && !a[0].startsWith('--') ? a[0] : 'status';
  const o = Object.assign({}, opts || {});
  const pd = flag(a, '--project');
  if (typeof pd === 'string') o.projectDir = pd;
  if (sub === 'status') {
    const s = status(o);
    console.log(a.includes('--json') ? JSON.stringify(s, null, 2) : render(s));
    return;
  }
  if (sub === 'sync') {
    o.auto = a.includes('--auto');
    if (o.auto) { try { os.setPriority(19); } catch { /* best effort */ } }
    const s = sync(o);
    if (a.includes('--json')) console.log(JSON.stringify(s, null, 2));
    else if (s.restored && s.skipped) console.log('  ' + c.dim('restored the rules in ' + s.restored.filter((x) => x.action === 'restored').length + ' project(s)'));
    else if (s.skipped) console.log('  ' + c.dim('nothing done: ' + (s.skipped === 'off' ? 'the rule diet switch is off' : s.skipped)));
    else console.log(render(s));
    return;
  }
  if (sub === 'restore') {
    const r = restore(o);
    said(r, r.results.length ? 'restored the rules in ' + r.results.filter((x) => x.action === 'restored').length + ' project(s); new sessions load them' : 'nothing to restore');
    return;
  }
  if (sub === 'keep' || sub === 'unkeep') {
    if (!a[1] || a[1].startsWith('--')) { console.log(USAGE); process.exitCode = 1; return; }
    const r = sub === 'keep' ? keep(a[1], o) : unkeep(a[1], o);
    said(r, sub === 'keep' ? cleanName(a[1]) + ' is kept' : cleanName(a[1]) + ' can be excluded again');
    return;
  }
  console.log(USAGE);
  process.exitCode = 1;
}

module.exports = {
  run, status, sync, mode, resolveRoot, resolvePaths, loadRules, identifiers, evidence, transcripts, loadRecord, saveRecord,
  withWriteLock, tryLock, render, encode, restore, keep, unkeep, recordCount, addRefusal,
};
