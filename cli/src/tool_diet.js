'use strict';
// `cheaper tools`: the HOST side of the tool diet (docs/tool-diet/2026-12-21-tool-diet-design.md).
//
// Every Claude Code session starts its own copy of each MCP server of every plugin that is on.
// Measured on one Mac on 2026-12-21 (scripts/tool_diet_measure.py, 76 live sessions): Chrome DevTools
// about 153 MB and the Desktop Commander plugin about 137 MB per session that runs them (the registry
// carries those figures). This command switches such servers OFF in a harness's own configuration,
// records what it changed so `restore` puts every value back exactly, and gives a per-project way to
// turn one back on for a task. IT NEVER ACTS WITHOUT AN EXPLICIT YES (owner, 2026-12-24): `cheaper tools apply`,
// or answering yes when `cheaper install` names the servers and asks. `cheaper uninstall` undoes it.
// Opt-outs: `cheaper tools opt-out` (restores, then refuses `apply`) and CHEAPER_TOOL_DIET=off.
//
// WHAT IT WRITES, AND WHAT IT NEVER DOES
//   * Only `enabledPlugins` keys, in the user settings file (apply) or the project's untracked
//     `.claude/settings.local.json` (on/off). Every other key, the key order and the indent of the
//     file are kept; the original is copied to ~/.cheaper/tool-diet-backups first; the write is atomic.
//   * It does NOT edit the Claude desktop app's own files: the account-synced plugin list and the
//     extension settings belong to the app. For those it prints the switch the app offers.
//   * It never touches a running session: a change reaches sessions that start afterwards.
//   * It never overwrites a value the user changed since: `restore` leaves such a key alone.
//   * A settings file it cannot parse is reported and left as it is.
//
// The list of servers is cli/assets/gateway/app/tool_diet_registry.json, shared with the gateway
// layer tool_diet.py, so the two halves cannot name different servers.

const fs = require('fs');
const os = require('os');
const path = require('path');
const cp = require('child_process');
const { c } = require('./util');

const REGISTRY_FILE = path.join(__dirname, '..', 'assets', 'gateway', 'app', 'tool_diet_registry.json');
const OFF_WORDS = ['off', '0', 'false', 'no', 'disable', 'disabled'];

// ---------------------------------------------------------------------------- registry

function loadRegistry(file) {
  const out = { servers: [], thresholdMb: 50, error: null };
  try {
    const doc = JSON.parse(fs.readFileSync(file || REGISTRY_FILE, 'utf8'));
    if (typeof doc.threshold_mb === 'number') out.thresholdMb = doc.threshold_mb;
    for (const s of Array.isArray(doc.servers) ? doc.servers : []) {
      if (!s || typeof s.id !== 'string' || !s.id) continue;
      const cc = s.claude_code && typeof s.claude_code === 'object' ? s.claude_code : null;
      out.servers.push({
        id: s.id,
        label: String(s.label || s.id),
        mbPerSession: typeof s.mb_per_session === 'number' ? s.mb_per_session : null,
        mbSource: String(s.mb_source || ''),
        patterns: (Array.isArray(s.process_patterns) ? s.process_patterns : []).filter((p) => typeof p === 'string' && p),
        claudeCode: cc ? { kind: String(cc.kind || ''), key: String(cc.key || ''), switch: String(cc.switch || '') } : null,
      });
    }
  } catch (e) {
    out.error = 'registry unreadable: ' + (e && e.code ? e.code : 'bad JSON');
  }
  return out;
}

// ---------------------------------------------------------------------------- paths

function resolvePaths(opts) {
  const o = opts || {};
  const home = o.home || os.homedir();
  const claudeDir = o.claudeDir || process.env.CLAUDE_CONFIG_DIR || path.join(home, '.claude');
  const cheaperDir = o.cheaperDir || path.join(home, '.cheaper');
  const projectDir = path.resolve(o.projectDir || process.cwd());
  return {
    home,
    claudeDir,
    settings: path.join(claudeDir, 'settings.json'),
    cheaperDir,
    state: path.join(cheaperDir, 'tool-diet.json'),
    backups: path.join(cheaperDir, 'tool-diet-backups'),
    projectDir,
    projectLocal: path.join(projectDir, '.claude', 'settings.local.json'),
  };
}

// ---------------------------------------------------------------------------- JSON files

function readJson(file) {
  let text;
  try { text = fs.readFileSync(file, 'utf8'); } catch (e) {
    return { exists: false, ok: e && e.code === 'ENOENT', data: {}, text: '', error: e && e.code === 'ENOENT' ? null : String(e.code || e) };
  }
  try {
    const data = JSON.parse(text);
    if (!data || typeof data !== 'object' || Array.isArray(data)) return { exists: true, ok: false, data: {}, text, error: 'not a JSON object' };
    return { exists: true, ok: true, data, text, error: null };
  } catch (e) {
    return { exists: true, ok: false, data: {}, text, error: 'not valid JSON' };
  }
}

function indentOf(text) {
  const m = /^([ \t]+)"/m.exec(text || '');
  if (!m) return 2;
  return m[1][0] === '\t' ? '\t' : m[1].length;
}

function writeJsonAtomic(file, data, priorText, mode) {
  const out = JSON.stringify(data, null, indentOf(priorText)) + '\n';
  let m = mode;
  if (m === undefined) { try { m = fs.statSync(file).mode & 0o777; } catch { m = 0o600; } }
  // A settings file is often a symlink into a dotfiles repository. Renaming over the link would replace
  // it with a regular file and silently break that setup, so the real target is the file written.
  let target = file;
  try { target = fs.realpathSync(file); } catch { /* a new file: nothing to resolve */ }
  fs.mkdirSync(path.dirname(target), { recursive: true });
  const tmp = target + '.cheaper-tmp-' + process.pid;
  fs.writeFileSync(tmp, out, { mode: m });
  fs.renameSync(tmp, target);
  try { fs.chmodSync(target, m); } catch { /* best effort */ }
}

// Every edit writes one timestamped copy of the file it is about to change, and nothing ever
// removed them, so the folder grew by one file per edit for the life of the install (readiness
// gap G24). The newest BACKUP_KEEP copies of each file are kept: enough to undo the last
// several edits by hand, and a fixed ceiling instead of a growing pile of copies of the
// user's Claude settings. The stamp is an ISO time, so a plain sort is chronological.
const BACKUP_KEEP = 20;

function pruneBackups(p, base, keep = BACKUP_KEEP) {
  try {
    const mine = fs.readdirSync(p.backups).filter((n) => n.startsWith(base + '.')).sort();
    for (const n of mine.slice(0, Math.max(0, mine.length - keep))) {
      try { fs.rmSync(path.join(p.backups, n), { force: true }); } catch { /* best effort */ }
    }
  } catch { /* an unreadable folder is not a reason to fail the edit that wanted a backup */ }
}

function backup(p, file, text) {
  fs.mkdirSync(p.backups, { recursive: true, mode: 0o700 });
  const stamp = new Date().toISOString().replace(/[:.]/g, '-');
  const dest = path.join(p.backups, path.basename(file) + '.' + stamp);
  fs.writeFileSync(dest, text, { mode: 0o600 });
  pruneBackups(p, path.basename(file));
  return dest;
}

// ---------------------------------------------------------------------------- state

function emptyState() { return { version: 1, optOut: false, applied: [], projectOn: [] }; }

function loadState(p) {
  const r = readJson(p.state);
  if (!r.exists || !r.ok) return Object.assign(emptyState(), { corrupt: r.exists && !r.ok ? r.text : null });
  const st = emptyState();
  st.optOut = r.data.optOut === true;
  st.applied = Array.isArray(r.data.applied) ? r.data.applied.filter((a) => a && typeof a.key === 'string' && typeof a.file === 'string') : [];
  st.projectOn = Array.isArray(r.data.projectOn) ? r.data.projectOn.filter((a) => a && typeof a.key === 'string' && typeof a.file === 'string') : [];
  return st;
}

function saveState(p, st) {
  if (st.corrupt) { backup(p, p.state, st.corrupt); }
  const { corrupt, ...clean } = st;   // eslint-disable-line no-unused-vars
  writeJsonAtomic(p.state, clean, null, 0o600);
}

function envOff(env) {
  const v = String((env || process.env).CHEAPER_TOOL_DIET || '').trim().toLowerCase();
  return OFF_WORDS.includes(v);
}

// ---------------------------------------------------------------------------- status

// PID-only: `pgrep -f -- <pattern>` prints process ids and nothing else (no `ps`, no argv).
// null = could not be counted; never a guess.
function countProcesses(pattern) {
  try {
    const out = cp.execFileSync('pgrep', ['-f', '--', pattern], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 5000 });
    return out.split('\n').filter((l) => /^\d+$/.test(l.trim())).length;
  } catch (e) {
    return e && e.status === 1 ? 0 : null;
  }
}

function enabledMap(r) {
  const m = r.ok && r.data.enabledPlugins && typeof r.data.enabledPlugins === 'object' ? r.data.enabledPlugins : {};
  return m;
}

function status(opts) {
  const o = opts || {};
  const p = resolvePaths(o);
  const reg = loadRegistry(o.registry);
  const st = loadState(p);
  const settings = readJson(p.settings);
  const proj = readJson(p.projectLocal);
  const ep = enabledMap(settings);
  const pep = enabledMap(proj);
  const count = o.countProcesses || countProcesses;
  const disabledBy = st.optOut ? 'opt-out' : (envOff(o.env) ? 'CHEAPER_TOOL_DIET' : null);
  const servers = reg.servers.map((s) => {
    const cc = s.claudeCode;
    let state = 'not-applicable';
    let how = '';
    if (cc && cc.kind === 'enabledPlugins') {
      const v = ep[cc.key];
      state = v === true ? 'on' : v === false ? 'off' : 'absent';
      how = state === 'on' ? 'cheaper tools apply' : '';
    } else if (cc) {
      state = 'app-managed';
      how = cc.switch;
    }
    const applied = cc ? st.applied.find((a) => a.key === cc.key && a.file === p.settings) || null : null;
    return {
      id: s.id, label: s.label, mbPerSession: s.mbPerSession, state, how,
      byCheaper: !!(applied && state === 'off'),
      projectOn: !!(cc && pep[cc.key] === true),
      processes: s.patterns.length ? count(s.patterns[0]) : null,
    };
  });
  const savedMb = servers.filter((s) => s.byCheaper).reduce((n, s) => n + (s.mbPerSession || 0), 0);
  return {
    enabled: !disabledBy, disabledBy, registryError: reg.error,
    claudeCode: { settings: p.settings, settingsFound: settings.exists, settingsError: settings.ok ? null : settings.error },
    servers, savedMbPerNewSession: savedMb,
    note: 'Memory figures are the registry\'s measurement (2026-12-21, 76 live sessions on one Mac), not read from this machine now.',
  };
}

// ---------------------------------------------------------------------------- apply / restore

function apply(opts) {
  const o = opts || {};
  const p = resolvePaths(o);
  const st = loadState(p);
  if (st.optOut) return { ok: true, skipped: 'opt-out', changes: [] };
  if (envOff(o.env)) return { ok: true, skipped: 'CHEAPER_TOOL_DIET', changes: [] };
  const reg = loadRegistry(o.registry);
  const settings = readJson(p.settings);
  if (!settings.exists) return { ok: true, skipped: 'no-settings-file', changes: [] };
  if (!settings.ok) return { ok: false, error: p.settings + ' is ' + settings.error + '; left as it is', changes: [] };
  const ep = enabledMap(settings);
  const changes = [];
  for (const s of reg.servers) {
    const cc = s.claudeCode;
    if (!cc || cc.kind !== 'enabledPlugins' || !cc.key) continue;
    if (s.mbPerSession !== null && s.mbPerSession < reg.thresholdMb) continue;
    // An install must not undo the user: a key Cheaper switched off before and that reads true again was
    // turned back on by them. `cheaper tools apply`, asked for by name, still switches it off.
    if (o.keepUserChoice && st.applied.some((a) => a.key === cc.key && a.file === p.settings)) continue;
    if (ep[cc.key] === true) changes.push({ id: s.id, key: cc.key, prior: true });
  }
  if (!changes.length || o.dryRun) return { ok: true, dryRun: !!o.dryRun, changes };
  const backupFile = backup(p, p.settings, settings.text);
  const data = settings.data;
  for (const ch of changes) data.enabledPlugins[ch.key] = false;
  writeJsonAtomic(p.settings, data, settings.text);
  const at = new Date().toISOString();
  for (const ch of changes) {
    st.applied = st.applied.filter((a) => !(a.key === ch.key && a.file === p.settings));
    // Every caller that writes has the person's yes (install asks; `tools apply` is asked for by name).
    st.applied.push({ harness: 'claude-code', file: p.settings, key: ch.key, prior: ch.prior, at, backup: backupFile, asked: true });
  }
  saveState(p, st);
  return { ok: true, changes, backup: backupFile };
}

function restore(opts) {
  const p = resolvePaths(opts);
  const st = loadState(p);
  // Nothing on record: write nothing (an uninstall of a user who never used the diet creates no file).
  if (!st.applied.length && !st.corrupt) return { ok: true, results: [], pending: 0 };
  const results = [];
  const keep = [];      // records that could not be acted on: kept, so a later restore can still undo them
  const byFile = new Map();
  for (const a of st.applied) {
    // opts.keys: put back only these, and keep the record of the rest.
    if (opts && opts.keys && !opts.keys.includes(a.key)) { keep.push(a); continue; }
    if (!byFile.has(a.file)) byFile.set(a.file, []);
    byFile.get(a.file).push(a);
  }
  for (const [file, entries] of byFile) {
    const r = readJson(file);
    if (!r.exists && r.ok) {
      // The file is gone (the user removed it): there is nothing left to put back, and nothing to keep.
      for (const a of entries) results.push({ key: a.key, action: 'file-gone', file });
      continue;
    }
    if (!r.ok) {
      // Unparsable or unreadable now. Dropping the record would make the switch-off permanent, so keep it.
      for (const a of entries) { results.push({ key: a.key, action: 'unreadable', file }); keep.push(a); }
      continue;
    }
    const ep = enabledMap(r);
    let dirty = false;
    for (const a of entries) {
      if (ep[a.key] === false) {
        if (a.prior === null || a.prior === undefined) delete ep[a.key]; else ep[a.key] = a.prior;
        dirty = true;
        results.push({ key: a.key, action: 'restored', to: a.prior === null || a.prior === undefined ? 'removed' : a.prior });
      } else {
        results.push({ key: a.key, action: 'left-alone', reason: 'changed since Cheaper wrote it' });
      }
    }
    if (dirty) { backup(p, file, r.text); writeJsonAtomic(file, r.data, r.text); }
  }
  st.applied = keep;
  saveState(p, st);
  return { ok: true, results, pending: keep.length };
}

// Servers still off by a record that carries no yes: written by an install before it asked.
function unasked(opts) {
  const p = resolvePaths(opts);
  const ep = enabledMap(readJson(p.settings));
  const labels = new Map(loadRegistry(opts && opts.registry).servers
    .map((s) => [s.claudeCode && s.claudeCode.key, s.id]));
  return loadState(p).applied
    .filter((a) => !a.asked && a.file === p.settings && ep[a.key] === false)
    .map((a) => ({ key: a.key, id: labels.get(a.key) || a.key }));
}

// The person chose to leave these off: record it, so that they are not asked again.
function keepOff(keys, opts) {
  const p = resolvePaths(opts);
  const st = loadState(p);
  for (const a of st.applied) if (keys.includes(a.key) && a.file === p.settings) a.asked = true;
  saveState(p, st);
}

// How many edits Cheaper has on record and could still undo (user-level switch-offs + per-project ons).
// `cheaper uninstall --purge` asks this before it deletes ~/.cheaper, where the record lives.
function recordCount(opts) {
  const st = loadState(resolvePaths(opts));
  return st.applied.length + st.projectOn.length;
}

// Everything Cheaper's tool diet ever wrote, undone: the user-level switch-offs (`restore`) and every
// per-project `on` (`turnOff`, which only reverts a key Cheaper set and deletes only a file Cheaper
// created and left empty). `cheaper uninstall` calls this, so uninstalling leaves no tool-diet edit behind.
function undoAll(opts) {
  const r = restore(opts);
  const p = resolvePaths(opts);
  const results = r.results.slice();
  for (const entry of loadState(p).projectOn.slice()) {
    const dir = path.dirname(path.dirname(entry.file));            // <project>/.claude/settings.local.json
    const out = turnOffEntry(entry, Object.assign({}, opts || {}, { projectDir: dir }));
    results.push({ key: entry.key, action: out.ok ? 'project-restored' : 'project-left', file: entry.file });
  }
  // `pending` = records still held (a file that could not be parsed): they were NOT undone and are kept.
  return { ok: true, results, pending: recordCount(opts) };
}

function setOptOut(opts, value) {
  const p = resolvePaths(opts);
  const r = value ? restore(opts) : { ok: true, results: [] };
  const st = loadState(p);
  st.optOut = !!value;
  saveState(p, st);
  return { ok: true, optOut: !!value, results: r.results };
}

// ---------------------------------------------------------------------------- per-task: on / off

function findServer(reg, id) {
  return reg.servers.find((s) => s.id === id || (s.claudeCode && s.claudeCode.key === id)) || null;
}

function gitIgnores(dir, file) {
  try {
    cp.execFileSync('git', ['-C', dir, 'check-ignore', '-q', file], { stdio: 'ignore', timeout: 5000 });
    return true;
  } catch (e) {
    if (e && e.status === 1) return false;
    return null;       // not a repository, or git is missing: nothing to warn about
  }
}

// The same write lock as the rule and MCP diets, which edit the same project file. Required here and not at the top:
// diet_core.js requires this module.
function locked(p, fn) {
  const core = require('./diet_core');
  fs.mkdirSync(p.cheaperDir, { recursive: true });
  return core.withWriteLock(core.basePaths({ home: p.home, cheaperDir: p.cheaperDir }), fn)
    || { ok: false, error: 'another process is writing; try again' };
}

// Turn ONE server on for ONE project, in its untracked `.claude/settings.local.json`. Claude Code's
// settings rules let a project-local `true` win over a user-level `false` (docs/tool-diet, sec 5).
function turnOn(id, opts) {
  const p = resolvePaths(opts);
  const reg = loadRegistry((opts || {}).registry);
  const s = findServer(reg, id);
  if (!s) return { ok: false, error: 'unknown server "' + id + '"; known: ' + reg.servers.map((x) => x.id).join(', ') };
  const cc = s.claudeCode;
  if (!cc || cc.kind !== 'enabledPlugins') return { ok: false, appManaged: true, error: s.label + ' is switched in the Claude desktop app, not in a settings file', how: cc ? cc.switch : '' };
  return locked(p, () => turnOnLocked(p, cc));
}

function turnOnLocked(p, cc) {
  const r = readJson(p.projectLocal);
  if (r.exists && !r.ok) return { ok: false, error: p.projectLocal + ' is ' + r.error + '; left as it is' };
  const data = r.data;
  const createdPlugins = !data.enabledPlugins || typeof data.enabledPlugins !== 'object';
  if (createdPlugins) data.enabledPlugins = {};
  const prior = Object.prototype.hasOwnProperty.call(data.enabledPlugins, cc.key) ? data.enabledPlugins[cc.key] : null;
  if (prior === true) return { ok: true, already: true, file: p.projectLocal };
  data.enabledPlugins[cc.key] = true;
  writeJsonAtomic(p.projectLocal, data, r.text, r.exists ? undefined : 0o600);
  const st = loadState(p);
  st.projectOn = st.projectOn.filter((a) => !(a.key === cc.key && a.file === p.projectLocal));
  st.projectOn.push({ harness: 'claude-code', file: p.projectLocal, key: cc.key, prior, createdFile: !r.exists, createdPlugins, at: new Date().toISOString() });
  saveState(p, st);
  return { ok: true, file: p.projectLocal, ignored: gitIgnores(p.projectDir, p.projectLocal) };
}

function turnOff(id, opts) {
  const p = resolvePaths(opts);
  const reg = loadRegistry((opts || {}).registry);
  const s = findServer(reg, id);
  if (!s || !s.claudeCode) return { ok: false, error: 'unknown server "' + id + '"' };
  const st = loadState(p);
  const entry = st.projectOn.find((a) => a.key === s.claudeCode.key && a.file === p.projectLocal);
  if (!entry) return { ok: false, error: 'Cheaper did not turn ' + s.label + ' on for this project, so it leaves the file alone' };
  return turnOffEntry(entry, opts);
}

// Revert ONE recorded per-project `on`. Only the key Cheaper set is touched, and only while it still
// holds the `true` Cheaper wrote; the file is deleted only when Cheaper created it AND nothing else is
// left in it. A file that cannot be parsed now is left alone and the record is kept for a later try.
function turnOffEntry(entry, opts) {
  const p = resolvePaths(opts);
  return locked(p, () => turnOffLocked(p, entry));
}

function turnOffLocked(p, entry) {
  const file = entry.file;
  const r = readJson(file);
  if (r.exists && !r.ok) return { ok: false, error: file + ' is ' + r.error + '; left as it is' };
  if (r.ok && r.exists) {
    const ep = enabledMap(r);
    const had = Object.prototype.hasOwnProperty.call(r.data, 'enabledPlugins');
    let dirty = false;
    if (ep[entry.key] === true) {
      if (entry.prior === null || entry.prior === undefined) delete ep[entry.key]; else ep[entry.key] = entry.prior;
      dirty = true;
    }
    // An `enabledPlugins` object Cheaper itself added (it did not exist, or held nothing but our key) goes too.
    if (dirty && had && !Object.keys(ep).length && (entry.createdFile || entry.createdPlugins)) delete r.data.enabledPlugins;
    if (entry.createdFile && !Object.keys(r.data).length) fs.unlinkSync(file);
    else if (dirty) writeJsonAtomic(file, r.data, r.text);
  }
  const st = loadState(p);
  st.projectOn = st.projectOn.filter((a) => !(a.key === entry.key && a.file === entry.file));
  saveState(p, st);
  return { ok: true, file };
}

// ---------------------------------------------------------------------------- output

function render(s) {
  const lines = [];
  lines.push('');
  lines.push('  ' + c.bold('Tool diet') + '  ' + (s.enabled ? c.green('on') : c.amber('off (' + s.disabledBy + ')')) +
    c.dim('   `cheaper tools apply` switches heavy MCP servers off; sessions that start afterwards do not launch them'));
  lines.push('  ' + c.dim('Claude Code  ' + s.claudeCode.settings + (s.claudeCode.settingsFound ? '' : '  (not found)')));
  if (s.claudeCode.settingsError) lines.push('  ' + c.red('! settings file is ' + s.claudeCode.settingsError + '; Cheaper leaves it alone'));
  for (const v of s.servers) {
    const st = v.state === 'off' ? (v.byCheaper ? c.green('off (by Cheaper)') : c.green('off'))
      : v.state === 'on' ? c.amber('on') : v.state === 'app-managed' ? c.dim('app-managed') : c.dim(v.state);
    const mb = v.mbPerSession === null ? '' : '~' + v.mbPerSession + ' MB/session';
    const proc = v.processes === null ? 'processes: unknown' : v.processes + ' process(es) running now';
    lines.push('    ' + v.label.padEnd(44) + st.padEnd(26) + mb.padEnd(18) + c.dim(proc) + (v.projectOn ? c.amber('  on for this project') : ''));
    if (v.state === 'app-managed') lines.push('      ' + c.dim('switch: ' + v.how));
  }
  lines.push('  ' + (s.savedMbPerNewSession > 0
    ? 'New sessions start about ' + c.green(s.savedMbPerNewSession + ' MB') + ' lighter because of this.'
    : 'Nothing is switched off by Cheaper right now.') + ' ' + c.dim(s.note));
  lines.push('  ' + c.dim('undo: cheaper tools restore    opt out: cheaper tools opt-out    one task needs a server: cheaper tools on <id>'));
  lines.push('');
  return lines.join('\n');
}

// One plain line, for a harness hook to append: nothing when Cheaper switched nothing off. The memory
// is the registry's measurement and the line says so; it is never a figure read from this machine.
function line(s) {
  const off = s.servers.filter((v) => v.byCheaper);
  if (!s.enabled || !off.length || !(s.savedMbPerNewSession > 0)) return '';
  return 'Cheaper.app tool diet: ' + off.map((v) => v.id).join(', ') + ' off, so new sessions start about ' +
    s.savedMbPerNewSession + ' MB lighter (a registry estimate, not read from this machine).';
}

function say(r, okText) {
  if (!r.ok) { console.log('  ' + c.red('✗ ') + r.error + (r.how ? '\n    ' + r.how : '')); process.exitCode = 1; return; }
  console.log('  ' + c.green('✓ ') + okText);
}

function flag(argv, name) { const i = argv.indexOf(name); return i === -1 ? null : (argv[i + 1] && !argv[i + 1].startsWith('--') ? argv[i + 1] : true); }

function run(argv, opts) {
  const a = argv || [];
  const sub = a[0] && !a[0].startsWith('--') ? a[0] : 'status';
  const o = Object.assign({}, opts || {});
  const pd = flag(a, '--project');
  if (typeof pd === 'string') o.projectDir = pd;
  if (sub === 'status') {
    const s = status(o);
    if (a.includes('--json')) console.log(JSON.stringify(s, null, 2));
    else if (a.includes('--line')) { const l = line(s); if (l) console.log(l); }
    else console.log(render(s));
    return;
  }
  if (sub === 'apply') {
    const r = apply(Object.assign({ dryRun: a.includes('--dry-run') }, o));
    if (r.skipped) console.log('  ' + c.dim('tool diet is off (' + r.skipped + '): nothing changed'));
    else if (!r.ok) say(r, '');
    else if (!r.changes.length) console.log('  ' + c.dim('nothing to switch off: no heavy server is enabled in the Claude Code settings file'));
    else console.log('  ' + c.green(r.dryRun ? 'would switch off: ' : '✓ switched off: ') + r.changes.map((x) => x.id).join(', ') +
      c.dim(r.dryRun ? '' : '   new sessions only; undo with `cheaper tools restore`'));
    return;
  }
  if (sub === 'restore') { const r = restore(o); say(r, r.results.length ? r.results.map((x) => x.key + ' ' + x.action).join('; ') : 'nothing to restore'); return; }
  if (sub === 'opt-out') { const r = setOptOut(o, true); say(r, 'opted out; anything Cheaper switched off is back as it was. `cheaper tools opt-in` undoes this.'); return; }
  if (sub === 'opt-in') { const r = setOptOut(o, false); say(r, 'opted in; `cheaper tools apply` switches the heavy servers off (`cheaper install tool-diet` asks first)'); return; }
  if (sub === 'on' || sub === 'off') {
    if (!a[1] || a[1].startsWith('--')) { console.log('  usage: cheaper tools ' + sub + ' <server id> [--project <dir>]'); process.exitCode = 1; return; }
    const r = sub === 'on' ? turnOn(a[1], o) : turnOff(a[1], o);
    say(r, sub === 'on'
      ? (r.already ? 'already on for this project' : 'on for this project only: ' + r.file + (r.ignored === false ? '\n    ! that file is not git-ignored here; add it to .gitignore so it is not committed' : '') +
        '\n    new sessions in this folder load it; `cheaper tools off ' + a[1] + '` puts it back')
      : 'back to the user-level setting for this project');
    return;
  }
  console.log('  usage: cheaper tools [status|apply|restore|on <id>|off <id>|opt-out|opt-in] [--json] [--project <dir>] [--dry-run]');
  process.exitCode = 1;
}

module.exports = {
  run, status, apply, restore, unasked, keepOff, undoAll, recordCount, turnOn, turnOff, setOptOut, loadRegistry, resolvePaths, render, line,
  countProcesses, envOff, REGISTRY_FILE, backup, pruneBackups, BACKUP_KEEP, readJson, writeJsonAtomic,
};
