'use strict';
// Rule compaction (specs/014-rule-compaction, FR-006 `build`, FR-020, FR-026 to FR-028): the look for new and
// changed instruction files, the queue with its limits and waits, and the list of runs.
// Doc: docs/plugin/2026-12-29-rule-compaction-model-calls.md.
//
// RULES THAT MATTER
//   * In a child of our own model calls (CHEAPER_RULE_COMPACT_CHILD) nothing is looked at, started or written.
//   * Until a copy has passed and been installed, the original loads. Nothing here edits a source.
//   * Automatically, no model call and no settings change before the first notice (FR-003).
//   * The run list holds paths, digests, counts and results, never rule text or a model's reply.

const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const core = require('./diet_core');
const guard = require('../assets/plugin/hooks/rule_guard');
const writer = require('./rule_writer');

const HOUR = 3600 * 1000;
const DAY = 24 * HOUR;
const REST_MS = 10 * 60 * 1000;                 // FR-026
const RUN_MS = 20 * 60 * 1000;                  // FR-027, proposed, all of these
const DAY_TOKENS = 300000;
const FLOOR_TOKENS = 10000;
const WAITS = [HOUR, 4 * HOUR, DAY];
const PAUSE_MS = 7 * DAY;
const MAX_ROWS = 200;                           // FR-025
// Longer than any run, a build by hand included: only a dead owner frees the lock early.
const LOCK_STALE_MS = 25 * HOUR;
const PLACES = 'cheaper-compact';
const estTokens = (chars) => Math.ceil(chars / 3.5);
const estimate = (chars) => 4 * estTokens(chars); // both calls, both directions (plan step 9)

const { HARNESS_FILES } = guard;
const PROJECT_FILES = ['CLAUDE.md', 'AGENTS.md', '.claude/CLAUDE.md', '.claude/AGENTS.md'];

function context(opts) {
  const o = opts || {};
  const p = core.basePaths(o);
  const dir = path.join(p.cheaperDir, 'rule-compact');
  return {
    o, p, dir, stateFile: path.join(dir, 'watch.json'), runsFile: path.join(dir, 'runs.json'),
    lockFile: path.join(dir, 'watch.lock'), now: o.clock || Date.now,
  };
}

const readJson = (f, fallback) => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return fallback; } };
function writeJson(file, value) {
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
  const tmp = `${file}.${process.pid}.part`;
  fs.writeFileSync(tmp, `${JSON.stringify(value)}\n`, { mode: 0o600 });
  fs.renameSync(tmp, file);
}
const readState = (x) => {
  const s = readJson(x.stateFile, {});
  return { files: {}, skip: [], rejected: {}, failures: 0, waitUntil: 0, lookAt: 0, noticeAt: 0, noticeIn: {}, ...s };
};
// A `skip` or a notice written by another process meanwhile is kept.
function writeState(x, state) {
  const disk = readState(x);
  writeJson(x.stateFile, { ...state, skip: [...new Set([...disk.skip, ...state.skip])], noticeAt: state.noticeAt || disk.noticeAt,
    noticeIn: { ...disk.noticeIn, ...state.noticeIn } });
}
const runsOf = (x) => { const r = readJson(x.runsFile, []); return Array.isArray(r) ? r : []; };
const addRun = (x, row) => writeJson(x.runsFile, [...runsOf(x), row].slice(-MAX_ROWS));
const manifestOf = (p) => readJson(path.join(p.claudeDir, 'cheaper-rules', 'manifest.json'), null);
// One reader with the guard: a store that cannot be used (bad JSON, another version) holds no choice (FR-002).
const stored = (p) => {
  try { return (guard.storeDoc(fs.readFileSync(p.features)) || { overrides: {} }).overrides.rule_compact; } catch { return undefined; }
};

// ---- the switch

const isChild = (p) => Boolean(p.env[writer.CHILD]);
const env = (p) => ({ ...p.env, CHEAPER_FEATURES_FILE: p.features });
const switchOn = (x) => guard.stateOf('rule_compact', env(x.p), x.o.defaultOn === undefined ? guard.DEFAULT : x.o.defaultOn);
// The user chose `on` himself, so the day's wait after the notice does not apply.
const chosen = (p) => stored(p) === 'on'
  || (stored(p) === undefined && /^(1|true|yes|on)$/i.test(String(p.env.CHEAPER_RULE_COMPACT || '').trim()));
const allowed = (x, state) => chosen(x.p) || Boolean(noticeOf(x, state) && x.now() - noticeOf(x, state) >= DAY);
// FR-003: the notice was shown to the user of one config folder. `noticeAt` is that of `~/.claude`.
const usualFolder = (x) => path.resolve(x.p.claudeDir) === path.join(x.p.home, '.claude');
const noticeOf = (x, state) => (usualFolder(x) ? state.noticeAt : (state.noticeIn || {})[path.resolve(x.p.claudeDir)]) || 0;

const switchState = (opts) => (switchOn(context(opts)) ? 'on' : 'off');

/** For `build` and `install` by hand: what happens to the files they were not given. */
function byItself(opts) {
  const x = context(opts);
  const others = 'other new and changed rule files are compacted in the background';
  if (chosen(x.p)) return `By itself: you chose on, so ${others}.`;
  return allowed(x, readState(x)) ? `By itself: the first notice is more than a day old, so ${others}.`
    : 'By itself: nothing until the first notice in a Claude session and a day after it. This command covered the files named above only.';
}

// FR-025: work folders hold the user's rule text and go after 14 days, settings backups after 7 (stores.json). The
// roots are this run's own folders, never the defaults, and a folder goes only when a removal here emptied it.
function tidy(x) {
  const stores = require('./stores');
  const roots = { cheaper: x.p.cheaperDir, claude_config: x.p.claudeDir, hook_state: null };
  for (const id of ['rule_compact_work', 'rule_compact_backups']) {
    for (const file of stores.prune(id, x.now(), { roots, env: x.p.env }).removed) {
      const dir = path.dirname(file);
      if (dir !== x.dir) try { fs.rmdirSync(dir); } catch { /* holds other files */ }
    }
  }
}

// The plugin was here and is switched off or uninstalled (spec, edge cases): nothing new is built. A machine that
// never had it, or whose plugin registry cannot be read, is not taken for one.
function pluginGone(x) {
  const { PLUGIN_ID } = require('./paths');
  const settings = readJson(path.join(x.p.claudeDir, 'settings.json'), null);
  if (((settings && settings.enabledPlugins) || {})[PLUGIN_ID] === false) return true;
  const registry = readJson(path.join(x.p.claudeDir, 'plugins', 'installed_plugins.json'), null);
  if (!registry || !registry.plugins || (registry.plugins[PLUGIN_ID] || []).length) return false;
  return Boolean(noticeOf(x, readState(x))); // only the plugin's hook writes it; a build by hand writes a record too
}

/** T007 calls this when the first notice has been shown to the user. */
function noteNotice(opts) {
  const x = context(opts);
  const state = readState(x);
  if (noticeOf(x, state)) return;
  if (usualFolder(x)) writeState(x, { ...state, noticeAt: x.now() });
  else writeState(x, { ...state, noticeIn: { ...state.noticeIn, [path.resolve(x.p.claudeDir)]: x.now() } });
}

// ---- what is there (FR-026)

function ruleFiles(p) {
  const out = [];
  const seen = new Set();
  const walk = (d) => {
    let names;
    try { const real = fs.realpathSync(d); if (seen.has(real)) return; seen.add(real); names = fs.readdirSync(d).sort(); } catch { return; }
    for (const n of names) {
      const f = path.join(d, n);
      let st;
      try { st = fs.statSync(f); } catch { continue; }
      if (st.isDirectory()) { if (n !== PLACES) walk(f); } else if (n.endsWith('.md')) out.push(f);
    }
  };
  out.push(path.join(p.claudeDir, 'CLAUDE.md'));
  walk(path.join(p.claudeDir, 'rules'));
  return out;
}

function watched(p) {
  const list = ruleFiles(p).map((f) => ({ path: f, kind: 'rule' }));
  if (p.root !== p.home) list.push(...PROJECT_FILES.map((n) => ({ path: path.join(p.root, n), kind: 'project' })));
  list.push(...HARNESS_FILES.map(([harness, rel]) => ({ path: path.join(p.home, ...rel.split('/')), kind: 'harness', harness })));
  return list;
}

const digest = (f) => crypto.createHash('sha256').update(fs.readFileSync(f)).digest('hex');

// Per file new, changed, gone or same; the digest only when size or time moved. `resting`: unchanged for 10 minutes.
function look(x, state) {
  const out = [];
  const files = {};
  for (const item of watched(x.p)) {
    let st;
    try { st = fs.statSync(item.path); if (!st.isFile()) continue; } catch { continue; }
    const was = state.files[item.path];
    let sha = was && was.size === st.size && was.mtimeMs === st.mtimeMs ? was.sha : null;
    try { sha = sha || digest(item.path); } catch { continue; }
    files[item.path] = { size: st.size, mtimeMs: st.mtimeMs, sha, kind: item.kind };
    out.push({
      ...item, state: !was ? 'new' : was.sha !== sha ? 'changed' : 'same', sha, bytes: st.size,
      resting: x.now() - st.mtimeMs >= REST_MS,
    });
  }
  // Only what this look covers can be gone: another project's files stay on record.
  const covered = new Set(watched(x.p).map((w) => w.path));
  for (const [f, was] of Object.entries(state.files)) {
    if (files[f]) continue;
    if (was.kind === 'project' && !covered.has(f)) files[f] = was;
    else out.push({ path: f, kind: was.kind, state: 'gone' });
  }
  state.files = files;
  return out;
}

/** FR-020, for `status`: the other harnesses' files, each new, changed or same against what the last look kept. */
function others(opts) {
  const x = context(opts);
  const kept = readState(x).files;
  const out = [];
  for (const [harness, rel] of HARNESS_FILES) {
    const file = path.join(x.p.home, ...rel.split('/'));
    let body;
    try { body = fs.readFileSync(file); } catch { continue; }
    const was = kept[file];
    const sha = crypto.createHash('sha256').update(body).digest('hex');
    out.push({ path: file, harness, bytes: body.length, state: !was ? 'new' : was.sha !== sha ? 'changed' : 'same' });
  }
  return out;
}

// The rule files a copy can stand in for (FR-005, with `skip`), and the sources installed now.
function sources(x, state) {
  const { refusal } = require('./rule_compact');
  const m = manifestOf(x.p);
  const lists = leftOutLists(x, m);
  const skipped = new Set(state.skip);
  const installed = new Map(Object.values((m && m.sources) || {}).map((v) => [v.path, v.sha]));
  const list = [];
  for (const file of ruleFiles(x.p)) {
    if (!fs.existsSync(file)) continue;
    const reason = skipped.has(file) ? 'named in `cheaper rules compact skip`' : refusal(x.p, file, lists);
    if (reason) { list.push({ path: file, reason }); continue; }
    const text = fs.readFileSync(file, 'utf8');
    const sha = crypto.createHash('sha256').update(text).digest('hex');
    list.push({ path: file, sha, chars: text.length, bytes: Buffer.byteLength(text), installed: installed.get(file) === sha });
  }
  return list;
}

// What the user's and the managed settings leave out, Cheaper's own entries aside.
function leftOutLists(x, m) {
  const s = (m && m.settings) || {};
  return require('./rule_compact').exclusionsOf(x.p, x.o, [...(s.paths || []), ...(s.pending || [])]);
}

// Installed sources that are to stand alone again: gone, skipped, or no longer a file a copy can stand in for (loaded
// on demand, an import, too large, left out by a setting or with its copy left out).
function leaving(x, state) {
  const m = manifestOf(x.p);
  const skipped = new Set(state.skip);
  const lists = leftOutLists(x, m);
  const { refusal, folderBroken } = require('./rule_compact');
  const unfit = (s) => (s.folder ? guard.sourceRefusal(x.p.home, s.path, false) : refusal(x.p, s.path, lists));
  return Object.values((m && m.sources) || {})
    .filter((s) => skipped.has(s.path) || !fs.existsSync(s.path) || folderBroken(x.p, s) || unfit(s))
    .map((s) => s.path);
}

// ---- one file through the two calls and the install (FR-027)

const rcOptions = (x) => ({ ...x.o, claudeDir: x.p.claudeDir, cheaperDir: x.p.cheaperDir, env: x.p.env, now: x.now() });

// The install runs the self-check, which takes time: a stored `off` that arrives meanwhile undoes it.
async function install(x, dir, run) {
  const RC = require('./rule_compact');
  let turnedOff = false;
  const poll = setInterval(() => { if (run.stopped()) turnedOff = true; }, x.o.pollMs || 1000);
  let got;
  try { got = await RC.install(dir, { ...rcOptions(x), choose: run.hand, stillMine: run.mine, checked: run.checked }); } finally { clearInterval(poll); }
  // FR-002: only a stored `off` restores. A profile, a variable or an unreadable store leaves the set (the guard puts
  // the originals in) and stores nothing.
  if (turnedOff) {
    if (stored(x.p) === 'off') RC.off(rcOptions(x));
    return { ok: false, stopped: true, reason: 'the switch was turned off' };
  }
  return got;
}

// FR-027: an automatic run uses the login the user already has, never another key or address. A build by hand keeps
// the environment as typed.
const callEnv = (x, run) => (run.hand ? x.p.env : writer.ownLoginEnv(x.p.env));
// A device profile's settings on a Mac, for the machine and for the user. A test that names its managed file has none.
const managedPlists = (x) => x.o.managedPlists || (x.o.managedFile || x.p.platform !== 'darwin' ? []
  : ['', os.userInfo().username].map((d) => path.join('/Library/Managed Preferences', d, 'com.anthropic.claudecode.plist')));
const otherAccount = (x) => writer.otherAccount({
  env: x.p.env, home: x.p.home, configDir: x.p.claudeDir, cheaperDir: x.p.cheaperDir,
  managedFile: require('./rule_compact').managedFileOf(x.p, x.o), managedPlists: managedPlists(x),
});

// The work folders made for this file, newest first.
function workFolders(x, file) {
  let names = [];
  try { names = fs.readdirSync(x.dir).sort().reverse(); } catch { return []; }
  return names.map((n) => ({ dir: path.join(x.dir, n), meta: readJson(path.join(x.dir, n, 'meta.json'), null) }))
    .filter((w) => w.meta && w.meta.sourcePath === file);
}

// The newest work folder that passed for this file's present bytes and still passes the program's checks.
function passedBefore(x, src) {
  for (const { dir, meta } of workFolders(x, src.path)) {
    if (!meta.passed || meta.passed.sourceSha !== src.sha) continue;
    const again = require('./rule_work').check({ dir, configDir: x.p.claudeDir });
    if (again.state === 'passed') return { dir, putBack: again.putBack };
  }
  return null;
}

// The mark of a build that stopped between two calls, its copy already written and paid for.
const UNFINISHED = 'unfinished';
const unfinishedBefore = (x, src) => (workFolders(x, src.path)
  .find((w) => w.meta.sourceSha === src.sha && fs.existsSync(path.join(w.dir, UNFINISHED))) || {}).dir;

async function compactOne(x, src, run) {
  const W = require('./rule_work');
  const row = (result, extra) => ({ at: x.now(), path: src.path, sha: src.sha, result, hand: run.hand, tokens: 0, ...extra });
  // Once a run, and before the first paid call: can what comes out be installed at all?
  if (!run.checked) {
    const check = await require('./rule_compact').proveSwap({ ...rcOptions(x), claude: x.o.claude });
    if (check.result === 'failed') return row('not_installed', { why: `the self-check failed (${check.why})` });
    if (check.result !== 'passed') return row('unchecked', { why: `the self-check is inconclusive (${check.why})` });
    run.checked = check.versions;
    if (run.stopped()) return row('stopped', { why: 'the switch was turned off' });
  }
  // A copy that passed for these very bytes and was not installed is not paid for again.
  const kept = run.hand ? null : passedBefore(x, src);
  const begun = run.hand || kept ? undefined : unfinishedBefore(x, src);
  const made = kept || begun ? { ok: true, dir: kept ? kept.dir : begun } : W.prepare({
    root: x.dir, configDir: x.p.claudeDir, projectDir: x.p.root, sourcePath: src.path,
  });
  if (!made.ok) return row('not_built', { why: made.reason });
  if (begun) fs.rmSync(path.join(begun, UNFINISHED), { force: true });
  const r = kept ? { result: 'passed', tokens: 0, putBack: kept.putBack } : await writer.build(made.dir, {
    program: run.program, env: callEnv(x, run), configDir: x.p.claudeDir, stopped: run.stopped, left: run.left,
    resume: Boolean(begun), elsewhere: run.hand ? undefined : () => otherAccount(x),
    pollMs: x.o.pollMs, callMs: x.o.callMs, over: run.hand ? undefined : (n) => usedToday(x) + n >= DAY_TOKENS, writerModel: run.writerModel, reviewModel: run.reviewModel,
  });
  const used = { tokens: r.tokens, putBack: r.putBack, why: r.why, bytesBefore: src.bytes };
  if (r.result === 'unfinished' && readJson(path.join(made.dir, 'writer.json'), {}).id) {
    fs.writeFileSync(path.join(made.dir, UNFINISHED), '', { mode: 0o600 });
  }
  if (r.result !== 'passed') return row(r.result, used);
  if (run.stopped()) return row('stopped', { ...used, why: 'the switch was turned off' });
  let now;
  try { now = digest(src.path); } catch { now = null; }
  if (now !== src.sha) return row('not_built', { ...used, why: 'the source changed during the build' });
  const copyBytes = fs.statSync(path.join(made.dir, 'copy.md')).size;
  const got = await install(x, made.dir, run);
  if (!got.ok) return row(got.stopped ? 'stopped' : 'not_installed', { ...used, why: got.reason });
  return row('installed', { ...used, bytesAfter: copyBytes });
}

// A file's build counts for the day unless the service failed, the switch ended it or it is still to be finished.
const NOT_A_BUILD = ['unavailable', 'stopped', 'unchecked', 'unfinished'];
const builtToday = (x, file) => runsOf(x).some((r) => r.path === file && x.now() - r.at < DAY && !NOT_A_BUILD.includes(r.result));
const usedToday = (x) => runsOf(x).reduce((n, r) => n + (x.now() - r.at < DAY ? r.tokens || 0 : 0), 0);

async function work(x, state, list, run) {
  const done = [];
  const later = [];
  for (const src of list) {
    if (run.stopped() || run.left() < (x.o.callMs || writer.CALL_MS)) break;
    if (!run.hand && usedToday(x) + estimate(src.chars) > DAY_TOKENS) { later.push({ path: src.path, why: 'the day\'s token limit' }); continue; }
    let row;
    try { row = await compactOne(x, src, run); } catch (e) {
      row = { at: x.now(), path: src.path, sha: src.sha, result: 'not_built', hand: run.hand, tokens: 0, why: e.code || 'fault' };
    }
    if (!run.mine()) break; // uninstalled meanwhile: nothing is written back
    // Nothing was paid for: the next look tries again, and the run list says why once a day.
    if (row.result === 'unchecked') {
      // The check runs the user's program for up to 90 s: not again at every hourly look.
      state.waitUntil = x.now() + DAY;
      writeState(x, state);
      if (!runsOf(x).some((r) => r.path === src.path && r.result === 'unchecked' && x.now() - r.at < DAY)) addRun(x, row);
      done.push(row);
      break;
    }
    addRun(x, row);
    done.push(row);
    if (row.result === 'rejected' || row.result === 'dropped') state.rejected[src.path] = src.sha;
    else delete state.rejected[src.path];
    if (row.result === 'unavailable') {
      state.failures += 1;
      const pause = state.failures > WAITS.length;
      state.waitUntil = x.now() + (pause ? PAUSE_MS : WAITS[state.failures - 1]);
      state.paused = pause;
      if (pause) state.failures = 0;
      writeState(x, state);
      break;
    }
    if (row.result === 'installed' || row.result === 'rejected' || row.result === 'dropped') {
      Object.assign(state, { failures: 0, waitUntil: 0, paused: false });
    }
    writeState(x, state);
    if (row.result === 'stopped' || row.result === 'unfinished') break;
  }
  return { done, later };
}

function runOf(x, hand, extra) {
  const until = x.now() + (hand ? 24 * HOUR : RUN_MS);
  const killed = () => /^(1|true|yes|on)$/i.test(String(x.p.env.CHEAPER_LAYERS_DISABLE || '').trim());
  // By hand the command is the yes, so only a stored `off` or the kill switch ends it.
  // The run's own lock is taken away by an uninstall: whatever goes on then is stopped (FR-018).
  const mine = () => (readJson(x.lockFile, {}) || {}).pid === process.pid;
  const stopped = hand ? () => !mine() || killed() || stored(x.p) === 'off' : () => !mine() || !switchOn(x);
  return { hand, program: x.o.claude || writer.findClaude(x.p.env), stopped, mine, left: () => until - x.now(), ...extra };
}

// ---- the look (FR-026)

/** One look and, when everything allows it, one run. `auto` keeps the hour between looks and every limit. */
async function sync(opts) {
  const x = context(opts);
  const no = (why, extra) => ({ ran: false, why, built: [], files: [], ...extra });
  if (isChild(x.p)) return no('child');
  tidy(x);
  const RC = require('./rule_compact');
  RC.sweep(rcOptions(x));
  // A record that was deleted or damaged by hand: everything comes back from the second list, as for a removed entry.
  if (RC.lost(rcOptions(x))) {
    if (x.o.auto && x.now() - readState(x).lookAt < HOUR) return no('looked');
    const back = RC.restore(rcOptions(x));
    if (back.ok) return { ...no('record_lost'), restore: RC.off(rcOptions(x)) };
    // Nothing could be taken back, so no choice is stored; asked again in an hour, not at every command.
    fs.mkdirSync(x.dir, { recursive: true, mode: 0o700 });
    writeState(x, { ...readState(x), lookAt: x.now() });
    return no('record_lost', { restore: back });
  }
  // Spec, "by hand": an entry removed from the settings restores the rest and stores `off`.
  if (manifestOf(x.p)) {
    if (RC.settle(rcOptions(x)).removed) return no('removed_by_hand');
    if (stored(x.p) === 'off') return { ...no('restored'), restore: RC.off(rcOptions(x)) };
    const kept = RC.upkeep(rcOptions(x));
    if (kept.hooksOff) {
      if (!kept.ok) writeState(x, { ...readState(x), lookAt: x.now() }); // could not restore: again in an hour
      return { ...no('hooks_off'), restore: kept };
    }
  }
  if (!switchOn(x)) {
    // The look of a loaded set counts for the hour, or every command would start one.
    if (manifestOf(x.p)) writeState(x, { ...readState(x), lookAt: x.now() });
    return no('off');
  }
  if (x.o.auto && x.now() - readState(x).lookAt < HOUR) return no('looked');
  fs.mkdirSync(x.dir, { recursive: true, mode: 0o700 });
  const release = core.tryLock(x.lockFile, LOCK_STALE_MS);
  if (!release) {
    writeState(x, { ...readState(x), lookAt: x.now() }); // one process an hour, not one per command
    return no('locked');
  }
  try {
    const state = readState(x);
    state.lookAt = x.now();
    const out = leaving(x, state);
    if (out.length) RC.drop(out, rcOptions(x));
    const files = look(x, state);
    writeState(x, state);
    // FR-020: on Windows nothing is built, so no token is spent on a copy that install would refuse.
    if (x.p.platform === 'win32') return no('windows', { files });
    if (x.o.noBuild) return no('no_plugin', { files }); // the loaded set was kept right above
    if (!allowed(x, state)) return no(noticeOf(x, state) ? 'first_day' : 'no_notice', { files });
    const list = sources(x, state).filter((s) => !s.reason);
    const tokens = list.reduce((n, s) => n + estTokens(s.chars), 0);
    if (tokens < FLOOR_TOKENS) return no('small', { files });
    if (x.now() < state.waitUntil) return no(state.paused ? 'paused' : 'waiting', { files, until: state.waitUntil });
    const resting = new Set(files.filter((f) => f.resting).map((f) => f.path));
    const due = list.filter((s) => !s.installed && resting.has(s.path) && state.rejected[s.path] !== s.sha && !builtToday(x, s.path));
    const run = runOf(x, false);
    if (!due.length) return no('nothing', { files });
    const elsewhere = otherAccount(x);
    if (elsewhere) return no('another_account', { files, detail: elsewhere });
    // No call is paid for while the install would refuse the result.
    const refused = RC.preflight(rcOptions(x), due.map((s) => s.path));
    if (refused) return no('cannot_install', { files, detail: refused });
    if (!run.program) return no('no_claude', { files });
    const { done, later } = await work(x, state, due, run);
    return { ran: true, files, built: done, later };
  } finally {
    release();
  }
}

// Replaced by tests to see what would be started without starting it.
const SYNC = { start(command, args, childEnv) {
  const { spawn } = require('child_process');
  const child = spawn(command, args, { detached: true, stdio: 'ignore', env: childEnv });
  child.on('error', () => { /* the next command tries again */ });
  child.unref();
} };

/** After a `cheaper` command: at most one detached look an hour. Writes nothing itself. */
function afterCommand(command, opts) {
  const x = context(opts);
  // Never after `uninstall`: it must not build again, or bring back the folder a purge removed.
  if (command === 'rules' || command === 'uninstall' || isChild(x.p)) return false;
  tidy(x); // switched off with nothing loaded, no look ever starts
  require('./rule_compact').sweep(rcOptions(x));
  const gone = pluginGone(x);
  const lost = require('./rule_compact').lost(rcOptions(x));
  if (gone && !manifestOf(x.p) && !lost) return false;
  if (lost && x.now() - readState(x).lookAt < HOUR) return false;
  const installed = Boolean(manifestOf(x.p));
  if (!lost && !(installed && stored(x.p) === 'off')) {
    // A loaded set is looked after whatever the switch and the notice say: restoring it, finishing a stopped install
    // and seeing hooks switched off are not building, and the look builds nothing without them.
    const state = readState(x);
    if (!installed && !(switchOn(x) && allowed(x, state))) return false;
    if (x.now() - state.lookAt < HOUR) return false;
  }
  const bin = path.join(__dirname, '..', 'bin', 'cheaper.js');
  const args = [bin, 'rules', 'compact', 'sync', '--auto', ...(gone ? ['--no-build'] : []), '--project', x.p.root];
  SYNC.start(process.execPath, args, { ...x.p.env, CHEAPER_QUIET: '1' });
  return true;
}

// ---- by hand: build and skip (FR-006)

function skip(file, opts) {
  const x = context(opts);
  const state = readState(x);
  if (file && x.o.undo) {
    // Written as it is: writeState keeps every skip it finds on disk.
    writeJson(x.stateFile, { ...state, skip: state.skip.filter((f) => f !== path.resolve(file)) });
  } else if (file) {
    writeState(x, { ...state, skip: [...new Set([...state.skip, path.resolve(file)])] });
    require('./rule_compact').drop([path.resolve(file)], rcOptions(x)); // an installed copy goes at once
  }
  return readState(x).skip;
}

/** `cheaper rules compact build [file...]`: typing it is the yes; ignores the waits and limits, not the lock. */
async function build(files, opts) {
  const x = context(opts);
  const log = x.o.log || console.log;
  const fail = (reason) => { log(reason); return { ok: false, reason, built: [] }; };
  if (isChild(x.p)) return { ok: false, reason: 'child', built: [] };
  if (x.p.platform === 'win32') return fail('On Windows rule compaction only reports; nothing is built.');
  const state = readState(x);
  const all = sources(x, state);
  const named = files.map((f) => path.resolve(f));
  const list = named.length ? all.filter((s) => named.includes(s.path)) : all.filter((s) => !s.reason && !s.installed);
  for (const f of named) if (!all.some((s) => s.path === f)) log(`  ${f}: not a user CLAUDE.md or user rule`);
  for (const s of list.filter((v) => v.reason)) log(`  ${s.path}: not built, ${s.reason}`);
  const due = list.filter((s) => !s.reason);
  if (!due.length) return fail('Nothing to build.');
  const writerModel = x.o.writerModel || writer.MODEL;
  const reviewModel = x.o.reviewModel || writer.MODEL;
  for (const s of due) log(`  ${s.path}  ${s.bytes} bytes, about ${estimate(s.chars)} tokens (estimated)`);
  const total = due.reduce((n, s) => n + estimate(s.chars), 0);
  log(`Writer ${writerModel}, reviewer ${reviewModel}. About ${total} of your own tokens (estimated, both calls).`);
  if (x.o.dryRun) return { ok: true, dryRun: true, built: [], estimate: total };
  const refused = require('./rule_compact').preflight(rcOptions(x), due.map((s) => s.path));
  if (refused) return fail(`Nothing was built, and no tokens were used: ${refused}`);
  // Off, the guard would put the originals in the place of whatever was built.
  if (!switchOn(x)) return fail(`Nothing was built: ${require('./rule_compact').SWITCHED_OFF}.`);
  fs.mkdirSync(x.dir, { recursive: true, mode: 0o700 });
  const release = core.tryLock(x.lockFile, LOCK_STALE_MS);
  if (!release) return fail('Another run is going on; try again when it has ended.');
  try {
    writeState(x, { ...readState(x), lookAt: x.now() });
    const run = runOf(x, true, { writerModel, reviewModel });
    if (run.stopped()) return fail('Rule compaction is switched off.');
    if (!run.program) return fail('The claude program was not found on your PATH.');
    const { done } = await work(x, readState(x), due, run);
    for (const r of done) {
      log(`  ${r.path}: ${r.result}${r.why ? ` (${r.why})` : ''}, ${r.tokens} tokens${r.result === 'installed' ? `, ${r.bytesBefore} bytes to ${r.bytesAfter}` : ''}`);
    }
    log(byItself(opts));
    return { ok: done.length === due.length && done.every((r) => r.result === 'installed'), built: done };
  } finally {
    release();
  }
}

// ---- what it used (FR-028) and the command

/** The runs, the day's tokens, files rebuilt too often and any wait, for `status` and the notice. */
function report(opts) {
  const x = context(opts);
  const state = readState(x);
  const rows = runsOf(x);
  const recent = rows.filter((r) => r.result === 'installed' && x.now() - r.at < 14 * DAY);
  const count = new Map();
  for (const r of recent) count.set(r.path, (count.get(r.path) || 0) + 1);
  const saved = new Map(rows.filter((r) => r.result === 'installed').map((r) => [r.path, r.bytesBefore - r.bytesAfter]));
  return {
    noAutoBuild: otherAccount(x),
    runs: rows, tokensToday: usedToday(x), tokensUsed: rows.reduce((n, r) => n + (r.tokens || 0), 0),
    bytesSavedPerStart: [...saved.values()].reduce((n, v) => n + v, 0),
    changesTooOften: [...count].filter(([, n]) => n >= 3).map(([f]) => f),
    waitUntil: state.waitUntil > x.now() ? state.waitUntil : 0, paused: Boolean(state.paused && state.waitUntil > x.now()),
    skipped: state.skip,
  };
}

const USAGE = '  usage: cheaper rules compact build [<file>...] [--dry-run] [--writer-model <m>] [--review-model <m>]'
  + ' | skip [<file>] | sync   [--project <dir>]';

function parse(args, o) {
  const rest = [];
  const valued = { '--project': 'projectDir', '--writer-model': 'writerModel', '--review-model': 'reviewModel' };
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (a === '--auto') o.auto = true;
    else if (a === '--noticed') o.noticed = true; // the plugin hook showed the first notice
    else if (a === '--dry-run') o.dryRun = true;
    else if (a === '--no-build') o.noBuild = true; // the plugin is gone: keep the loaded set right, build nothing
    else if (a === '--undo') o.undo = true; // skip --undo <file>
    else if (valued[a]) {
      const v = args[++i];
      if (!v || v.startsWith('--')) return null;
      o[valued[a]] = v;
    } else if (a.startsWith('--')) return null;
    else rest.push(a);
  }
  return rest;
}

async function run(argv, opts) {
  const [verb, ...tail] = argv;
  const o = { ...opts };
  const rest = parse(tail, o);
  const log = o.log || console.log;
  if (verb === 'build' && rest) {
    const r = await build(rest, o);
    if (!r.ok) process.exitCode = 1;
    return r;
  }
  if (verb === 'skip' && rest && rest.length <= 1) {
    const list = skip(rest[0], o);
    log(list.length ? `Not compacted, as you asked:\n${list.map((f) => `  ${f}`).join('\n')}` : 'No file is skipped.');
    return list;
  }
  if (verb === 'sync' && rest && !rest.length) {
    if (o.auto) try { os.setPriority(10); } catch { /* it runs at the usual priority */ }
    if (o.noticed && !isChild(core.basePaths(o))) noteNotice(o);
    const r = await sync(o);
    log(r.ran ? `Looked; ${r.built.length} file(s) worked on.` : `Looked; nothing was built (${r.why}).`);
    return r;
  }
  log(USAGE);
  process.exitCode = 1;
  return null;
}

/** The hook's `--compact` beside a diet run: the same look, in that process. */
function alongside(argv, opts) {
  const at = argv.indexOf('--project');
  const flags = ['--auto', '--noticed'].filter((f) => argv.includes(f));
  return run(['sync', ...flags, ...(at < 0 ? [] : ['--project', argv[at + 1]])], opts);
}

module.exports = { byItself, run, alongside, sync, build, skip, afterCommand, noteNotice, report, switchState, others, SYNC };
