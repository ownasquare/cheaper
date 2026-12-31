'use strict';
// Reverse of install.js. Removes each component cleanly and idempotently, and
// never touches unrelated user data (other plugins/marketplaces/hooks/settings).
const fs = require('fs');
const path = require('path');
const P = require('./paths');
const { c, removePath, readJSONForUpdate, writeJSON, whichSync, bytesUnder } = require('./util');
const { AGENT_FILES, pluginRegistered, dewireStandaloneHook, removeScriptRuleFiles, runClaude } = require('./install');
const { uninstallCliLauncher } = require('./clilink');

// --- gateway ---------------------------------------------------------------

// Confirm a PID is actually our uvicorn gateway before signalling it. gateway.pid
// is persistent (survives crashes/reboots), so a stale PID can be reused by an
// unrelated process — we must not SIGTERM that.
//
// gateway.js:237 owns this check now (it wraps identifyPid, which distinguishes
// "verified not ours" from "the check could not run" and answers false for both). This
// file used to carry a second copy of the same logic, and two copies of a
// don't-kill-the-wrong-process gate drift: only one of them got the win32 fix for
// tasklist exiting 0 on "no tasks match". Required LAZILY so `cheaper uninstall` still
// removes files if gateway.js fails to load — deleting a directory must not depend on
// the module that knows how to start a server.
function pidLooksLikeGateway(pid) {
  try { return require('./gateway').pidLooksLikeGateway(pid); }
  catch { return false; }
}

function stopGatewayIfRunning() {
  let pid = 0;
  try { pid = parseInt(fs.readFileSync(P.GATEWAY_PID, 'utf8'), 10); } catch { pid = 0; }
  // pid > 1 rejects 0/NaN and negatives (process.kill(-N) would signal a whole group).
  if (pid > 1) {
    let alive = false;
    try { process.kill(pid, 0); alive = true; } catch { alive = false; } // ESRCH => gone
    if (alive && pidLooksLikeGateway(pid)) {
      try { process.kill(pid); } catch { /* raced with exit */ }
    }
  }
  removePath(P.GATEWAY_PID);
  removePath(P.GATEWAY_LOG);
}

// --- plugin de-registration (mirror of install's registerPluginDirect) ------

function deregisterPluginDirect() {
  // Each registry file is edited independently so a malformed one (which we refuse
  // to overwrite) doesn't block de-registering from the files that parse cleanly.
  const errs = [];
  const step = (fn) => { try { fn(); } catch (e) { errs.push(e.message); } };
  step(() => {
    if (fs.existsSync(P.INSTALLED_PLUGINS)) {
      const reg = readJSONForUpdate(P.INSTALLED_PLUGINS, {});
      if (reg.plugins && P.PLUGIN_ID in reg.plugins) { delete reg.plugins[P.PLUGIN_ID]; writeJSON(P.INSTALLED_PLUGINS, reg); }
    }
  });
  step(() => {
    if (fs.existsSync(P.KNOWN_MARKETPLACES)) {
      const known = readJSONForUpdate(P.KNOWN_MARKETPLACES, {});
      if (P.MARKETPLACE_NAME in known) { delete known[P.MARKETPLACE_NAME]; writeJSON(P.KNOWN_MARKETPLACES, known); }
    }
  });
  step(() => {
    if (fs.existsSync(P.SETTINGS)) {
      const s = readJSONForUpdate(P.SETTINGS, {});
      let changed = false;
      if (s.enabledPlugins && P.PLUGIN_ID in s.enabledPlugins) { delete s.enabledPlugins[P.PLUGIN_ID]; changed = true; }
      if (s.extraKnownMarketplaces && P.MARKETPLACE_NAME in s.extraKnownMarketplaces) { delete s.extraKnownMarketplaces[P.MARKETPLACE_NAME]; changed = true; }
      if (changed) writeJSON(P.SETTINGS, s);
    }
  });
  if (errs.length) throw new Error(errs.join('; '));
}

// --- residue other tools would still carry (readiness gap G05) ---------------

// util.writeJSON() copies a file to `<file>.bak` just before it rewrites it, so install and
// uninstall both leave a `.bak` beside the user's Claude settings and plugin registries, and the
// one left by the LAST write still holds the Cheaper wiring this uninstall just took out. It is
// not a restore point worth keeping: restoring it would re-register a plugin whose files are gone.
// It is removed ONLY when the live file no longer mentions Cheaper (so the removal succeeded) and
// the copy still does (so it is Cheaper's residue), never a `.bak` that is the user's own.
const CHEAPER_MARK = /cheaper/i;
function dropStaleBackup(file) {
  const bak = `${file}.bak`;
  let old;
  try { old = fs.readFileSync(bak, 'utf8'); } catch { return false; }
  let live = '';
  try { live = fs.readFileSync(file, 'utf8'); } catch { live = ''; }
  if (!CHEAPER_MARK.test(old) || CHEAPER_MARK.test(live)) return false;
  removePath(bak);
  return !fs.existsSync(bak);
}

function dropStaleBackups(files) {
  return files.filter((f) => dropStaleBackup(f)).length;
}

// The savings-line block `cheaper taglines` wrote into the other harnesses' instruction files
// (Codex, Grok, Pi, Copilot, Gemini, OpenCode, Cursor). Without this every chat in those tools
// keeps being told to run `cheaper peek --tagline` after the CLI is gone, and the command that
// removes the block (`cheaper taglines --remove`) is gone with it.
function uninstallTaglines() {
  const ti = require('./tagline_install');
  const removed = [];
  const failed = [];
  for (const t of ti.TARGETS) {
    try { if (ti.removeTarget(t)) removed.push(t.key); } catch (e) { failed.push(`${t.key}: ${e.message}`); }
  }
  if (failed.length) throw new Error(`taglines -> could not remove from ${failed.join('; ')}`);
  return removed.length ? `taglines -> removed from ${removed.join(', ')}` : 'taglines -> (not present)';
}

function fmtBytes(n) {
  if (n >= 1024 * 1024 * 1024) return `${(n / 1024 / 1024 / 1024).toFixed(1)} GB`;
  if (n >= 1024 * 1024) return `${Math.round(n / 1024 / 1024)} MB`;
  return `${Math.max(1, Math.round(n / 1024))} KB`;
}

// What a non-purge uninstall leaves behind, named with sizes. It used to say only "Kept your
// gateway metrics at metrics.db", while the event store beside it was 97% of the folder.
function keptSummary() {
  const total = bytesUnder(P.CHEAPER_DIR);
  if (!total) return null;
  const ev = bytesUnder(path.join(P.CHEAPER_DIR, 'events'));
  const db = bytesUnder(path.join(P.CHEAPER_DIR, 'metrics.db'));
  const parts = [];
  if (ev) parts.push(`events ${fmtBytes(ev)}`);
  if (db) parts.push(`metrics.db ${fmtBytes(db)}`);
  return `${P.CHEAPER_DIR} (${fmtBytes(total)}${parts.length ? ': ' + parts.join(', ') : ''})`;
}

// --- individual component uninstallers -------------------------------------

function uninstallSkill() {
  const dst = path.join(P.SKILLS_DIR, 'adaptive-model-router');
  if (!fs.existsSync(dst)) return 'skill  -> (not present)';
  removePath(dst);
  return `skill  -> removed ${dst}`;
}

function uninstallAgents() {
  const present = AGENT_FILES.filter((f) => fs.existsSync(path.join(P.AGENTS_DIR, f)));
  present.forEach((f) => removePath(path.join(P.AGENTS_DIR, f)));
  return present.length ? `agents -> removed ${present.map((f) => f.replace('.md', '')).join(', ')}` : 'agents -> (not present)';
}

function uninstallHook() {
  const dewired = dewireStandaloneHook();
  const hadPolicy = fs.existsSync(P.HOOK_POLICY);
  if (hadPolicy) removePath(P.HOOK_POLICY);
  const hadScript = removeScriptRuleFiles();
  if (!dewired && !hadPolicy && !hadScript) return 'hook   -> (not present)';
  const dropped = dewired ? dropStaleBackup(P.SETTINGS) : false;
  const done = [dewired && 'de-wired settings.json', hadPolicy && 'removed router-policy.md',
    hadScript && 'removed the script-runner files'].filter(Boolean).join(' + ');
  return `hook   -> ${done}` + (dropped ? ' + removed the stale settings.json.bak that still named it' : '');
}

function uninstallGateway() {
  const existed = fs.existsSync(P.GATEWAY_DIR);
  stopGatewayIfRunning();
  removePath(P.GATEWAY_DIR);
  // The peek report is derived from the user's prompts (builds before the G07 fix even kept 90-character
  // snippets of them in it) and the gateway is its only reader. It is regenerable, so it is not "data
  // kept" the way metrics.db and the event store are: it goes with the gateway, in a plain uninstall as
  // well as --purge (which removes the whole folder anyway).
  const peekFile = path.join(P.CHEAPER_DIR, 'peek.json');
  const hadPeek = fs.existsSync(peekFile);
  removePath(peekFile);
  return (existed ? `gateway -> stopped + removed ${P.GATEWAY_DIR}` : 'gateway -> (not present)')
    + (hadPeek ? ' + removed peek.json (a report derived from your prompts)' : '');
}

function uninstallStopTrippin() {
  const result = require('./stop_trippin').apply(['--remove'], null);
  if (result.failed) {
    const failures = result.results.filter((r) => !r.ok)
      .map((r) => `${r.label}: ${r.error}`).join('; ');
    throw new Error(failures);
  }
  return result.changed
    ? `stop-trippin -> removed from ${result.changed} harness(es)`
    : 'stop-trippin -> (not present)';
}

// --- autostart -------------------------------------------------------------

// P1.4 — this must run BEFORE uninstallGateway, and the COMPONENTS order below is what
// guarantees it.
//
// The artifact this prevents: uninstall removes ~/.cheaper/gateway (and --purge removes
// all of ~/.cheaper, including CLI_HOME) while the LaunchAgent / systemd unit / scheduled
// task stays registered. From that moment the supervisor retries a deleted binary at
// every login, forever, and there is no `cheaper` command left on the machine to switch
// it off — the user's only remedy is to find and delete a plist they have never heard of.
// stopGatewayIfRunning() cannot save this either: it sends ONE SIGTERM, and launchd's
// KeepAlive answers a SIGTERM with a respawn.
//
// Order is deregister -> remove the entry file -> stop the process -> remove files.
function uninstallAutostart() {
  const r = require('./autostart').disable([]);
  // disable() answers ok:false when it could not CONFIRM the entry is gone, and prints
  // the manual command. Throwing turns that into the red ✗ + non-zero exit the caller
  // already produces for a failed component — "probably removed" is exactly the claim
  // this file must never make about a self-restarting service.
  if (!r.ok) throw new Error(r.msg);
  return r.msg;
}

function uninstallPlugin() {
  removePath(P.LEGACY_PLUGIN_DIR);
  let via = 'registry';
  const claudeBin = whichSync('claude');
  if (claudeBin && pluginRegistered()) {
    runClaude(claudeBin, ['plugin', 'uninstall', P.PLUGIN_ID]);
    runClaude(claudeBin, ['plugin', 'marketplace', 'remove', P.MARKETPLACE_NAME]);
    if (!pluginRegistered()) via = 'claude CLI';
  }
  // Drop our own marketplace source + cache FIRST — this is registry-independent, so
  // a malformed shared registry (which deregisterPluginDirect refuses to rewrite)
  // can't leave these orphaned on disk.
  removePath(P.MARKETPLACE_DIR);
  removePath(path.join(P.PLUGINS_CACHE, P.MARKETPLACE_NAME));
  // Belt-and-suspenders: scrub any registry residue the CLI didn't remove (or when
  // the CLI isn't present). Throws only if a registry file is malformed.
  deregisterPluginDirect();
  const dropped = dropStaleBackups([P.INSTALLED_PLUGINS, P.KNOWN_MARKETPLACES, P.SETTINGS]);
  return `plugin -> unregistered ${P.PLUGIN_ID} (via ${via})`
    + (dropped ? `, removed ${dropped} stale .bak copy(ies) that still named it` : '');
}

// The tool diet (cli/src/tool_diet.js) edits Claude Code's own settings: `enabledPlugins` keys in the
// user file, and per-project `on` keys in `<project>/.claude/settings.local.json`. Uninstall undoes ALL of
// it from the record in ~/.cheaper/tool-diet.json: a key is put back only while it still holds the value
// Cheaper wrote, and a file is deleted only when Cheaper created it and left it empty. A record whose file
// cannot be parsed is KEPT (and reported red), never dropped, so the edit can still be undone later.
function uninstallToolDiet() {
  const r = require('./tool_diet').undoAll({});
  const done = r.results.map((x) => x.key + ' ' + x.action).join('; ');
  if (r.pending) {
    throw new Error('tool-diet -> ' + r.pending + ' edit(s) could NOT be undone (a settings file is not '
      + 'valid JSON); the record is kept in ~/.cheaper/tool-diet.json. Fix the file, then run '
      + '`cheaper tools restore`.' + (done ? ' Done: ' + done : ''));
  }
  return done ? 'tool-diet -> ' + done : 'tool-diet -> (nothing switched by Cheaper)';
}

// The two history diets add entries to projects' untracked `.claude/settings.local.json`: `claudeMdExcludes` by the
// rule diet (rule_diet.js), `disabledMcpjsonServers` and `permissions.deny` by the MCP diet (mcp_diet.js). Uninstall
// removes only the entries each one recorded; a file that cannot be edited keeps its record and is reported red.
const DIETS = [
  { key: 'rule-diet', module: './rule_diet', command: 'cheaper rules', record: '~/.cheaper/rule-diet.json',
    still: 'rules still excluded', back: 'rules load again', none: 'no rule excluded by Cheaper', held: 'rules excluded' },
  { key: 'mcp-diet', module: './mcp_diet', command: 'cheaper mcp', record: '~/.cheaper/mcp-diet.json',
    still: 'servers still off', back: 'MCP servers load again', none: 'no MCP server switched off by Cheaper', held: 'MCP servers switched off' },
];

function uninstallDiet(d, { alone } = {}) {
  const diet = require(d.module);
  const r = diet.restore({});
  const done = r.results.filter((x) => x.action === 'restored').length;
  if (!r.ok) {
    const why = r.results.filter((x) => x.action === 'left').map((x) => x.root + ': ' + x.reason).join('; ') || r.error;
    throw new Error(d.key + ' -> ' + d.still + '. ' + why + '. The record is kept in ' + d.record + '; fix that, then run `'
      + d.command + ' restore`.');
  }
  return d.key + ' -> ' + (done ? d.back + ' in ' + done + ' project(s)' : '(' + d.none + ')')
    // The plugin and the command stay, so the next session start would do it all again.
    + (alone && diet.mode({}) === 'on' ? '; the switch is still on, so the next sync undoes this: set it to off' : '');
}

// Rule compaction (rule_compact.js, spec 014 FR-018) excludes originals in the user's settings and loads copies. The
// restore stores no choice: an uninstall is not the user switching it off, except `uninstall rule-compact` alone,
// where the plugin and command stay and would otherwise offer to build again. Throws while originals stay excluded.
function uninstallRuleCompact({ turnOff } = {}) {
  const base = require('./diet_core').basePaths({});
  const runs = path.join(base.cheaperDir, 'rule-compact');
  const RC = require('./rule_compact');
  let found = fs.existsSync(runs);
  let restored = 0;
  let unstored;
  // First: a run that is going on finds its lock gone and writes nothing more.
  removePath(path.join(runs, 'watch.lock'));
  // Every config folder that holds a set, not only the one this command runs with.
  for (const claudeDir of new Set([base.claudeDir, ...RC.setDirs({})].map((d) => path.resolve(d)))) {
    const root = path.join(claudeDir, 'cheaper-rules');
    const record = path.join(root, 'manifest.json');
    const places = path.join(claudeDir, 'rules', 'cheaper-compact');
    found = found || fs.existsSync(root) || fs.existsSync(places);
    // The mark of an install by hand goes before the lock is asked for: an install that takes the lock after that finds
    // no mark and writes nothing, and one that already holds it is seen by `idle`.
    let marks = [];
    try { marks = fs.readdirSync(root).filter((n) => n.startsWith('.installing-')); } catch { /* absent */ }
    for (const n of marks) removePath(path.join(root, n));
    if (!RC.idle({ claudeDir })) throw new Error(`rule-compact -> another process is writing in ${claudeDir}; try again.`);
    const lost = RC.lost({ claudeDir });
    if (turnOff || lost || fs.existsSync(record)) {
      const r = turnOff ? RC.off({ claudeDir }) : RC.restore({ claudeDir });
      if (!r.ok || fs.existsSync(record)) {
        throw new Error(`rule-compact -> NOT restored in ${claudeDir}: ${r.reason}. Fix that and run \`cheaper rules compact off\`.`);
      }
      found = found || lost;
      restored += r.restored.length;
      unstored = unstored || r.unstored;
    }
    // No record from here on, so no settings entry: what is left (the one-day line, a stopped install) goes at once.
    removePath(path.join(places, 'cheaper-restored-note.md'));
    try { fs.rmdirSync(places); } catch { /* absent, or holds files that are not ours */ }
    // Only what Cheaper writes there: a file of the user's own keeps the folder.
    const own = /^(verified|ledger|written|guard\.js|manifest\.json|\.DS_Store|\.lock|\.(installing|tmp)-.*)$/;
    let names = [];
    try { names = fs.readdirSync(root); } catch { /* absent */ }
    for (const name of names.filter((n) => own.test(n))) removePath(path.join(root, name));
    try { fs.rmdirSync(root); } catch { /* absent, or holds files that are not ours */ }
  }
  removePath(runs); // stores.json: the run list, the stamps and the work folders go with an uninstall
  if (!found) return { changed: false, msg: 'rule-compact -> (not installed by Cheaper)' };
  return { changed: true, msg: `rule-compact -> ${restored ? restored + ' original(s) load again' : 'leftover files removed'}`
    + `; restart open Claude sessions${unstored ? '; NOT stored as off: ' + unstored : ''}` };
}

const COMPONENTS = [
  { key: 'tool-diet', label: 'Tool diet', fn: uninstallToolDiet },
  { key: 'rule-diet', label: 'Rule diet', fn: (o) => uninstallDiet(DIETS[0], o) },
  { key: 'mcp-diet', label: 'MCP diet', fn: (o) => uninstallDiet(DIETS[1], o) },
  { key: 'rule-compact', label: 'Rule compaction', fn: (o) => uninstallRuleCompact(o).msg },
  { key: 'stop-trippin', label: 'Stop Trippin', fn: uninstallStopTrippin },
  // BEFORE the cli row: the block this removes tells other tools to run `cheaper`.
  { key: 'taglines', label: 'Savings lines in other tools', fn: uninstallTaglines },
  { key: 'plugin', label: 'Plugin', fn: uninstallPlugin },
  { key: 'skill', label: 'Skill', fn: uninstallSkill },
  { key: 'agents', label: 'Agents', fn: uninstallAgents },
  { key: 'hook', label: 'Hook', fn: uninstallHook },
  // BEFORE gateway, and that is the entire point — see uninstallAutostart. A supervisor
  // that is still registered when the files it points at are deleted is the worst
  // artifact this uninstaller could leave behind.
  { key: 'autostart', label: 'Autostart', fn: uninstallAutostart },
  { key: 'gateway', label: 'Gateway', fn: uninstallGateway },
  { key: 'cli', label: 'CLI', fn: uninstallCliLauncher },
];

// The two components whose FILES the login entry actually names: autostart.js bakes
// ~/.cheaper/cli/bin/cheaper.js into ProgramArguments[1] and points it at
// ~/.cheaper/gateway. Deleting either while the entry is still registered is what
// produces the crash-looping login item. plugin/skill/agents/hook are not named by any
// supervisor, so a failed deregistration must NOT hold them hostage.
const POINTED_AT_BY_AUTOSTART = ['gateway', 'cli'];

// The command that actually clears the entry on THIS machine. A refusal that says
// "remove it by hand" without saying how just relocates the dead end, and the user has
// by definition never heard of the plist. Falls back to the cheaper-level command if
// autostart.js cannot be loaded, because a message is better than a crash inside an
// error path.
function manualDeregisterCommand() {
  try {
    const A = require('./autostart');
    const r = A.removalCommands(A.makeCtx());
    return `${r.cheaper}   (or by hand: ${r.manual})`;
  } catch { return 'cheaper autostart disable'; }
}

// Is a login entry registered right now? Filesystem-only, so it never shells out during
// an uninstall that may be running unattended.
function autostartPresent() {
  try { return require('./autostart').isRegisteredOnDisk(); } catch { return false; }
}

// Programmatic entry point (used by the desktop app). Returns per-component results.
function uninstall({ components, purge } = {}) {
  const keys = components && components.length ? components.slice() : COMPONENTS.map((x) => x.key);
  const results = [];

  // Without the CLI or the plugin nothing would ever take the diets' entries back, so they are restored too.
  if (keys.includes('cli') || keys.includes('plugin')) {
    for (const d of DIETS) {
      try { if (!keys.includes(d.key) && require(d.module).recordCount({})) keys.push(d.key); } catch { /* reported by --purge */ }
    }
  }

  // Rule compaction likewise (014 FR-018a): without the CLI nothing could take its set back. The plugin is not needed
  // for that, so `uninstall plugin` leaves it loaded.
  if (keys.includes('cli') && !keys.includes('rule-compact')) {
    const claudeDir = require('./diet_core').basePaths({}).claudeDir;
    const RC = require('./rule_compact');
    if (fs.existsSync(path.join(claudeDir, 'cheaper-rules', 'manifest.json')) || RC.setDirs({}).length || RC.lost({})) {
      keys.push('rule-compact');
    }
  }

  // Set to disable()'s own failure text the moment a deregistration row comes back
  // ok:false. --purge already refuses outright in that state (below); the ORDINARY
  // `cheaper uninstall` used to print the red ✗ and then delete ~/.cheaper/gateway and
  // ~/.cheaper/cli/bin/cheaper.js anyway — the exact files the still-registered
  // LaunchAgent names. The user was left with a login entry retrying a deleted binary at
  // every login and no `cheaper` command left to switch it off: the worst artifact this
  // uninstaller can produce, reached from its most common invocation. So the purge
  // refusal applies here too, scoped to the components the entry actually points at.
  let autostartBlocked = null;
  // Set when the rule-compaction restore failed: `cheaper rules compact off` is the way back, so the command stays.
  let compactBlocked = null;
  const turnOff = keys.includes('rule-compact') && !keys.includes('cli') && !purge;
  // Likewise the diets that could not take back all their entries: only `<command> restore` can do it later.
  const blockedDiets = [];
  const alone = !keys.includes('cli') && !keys.includes('plugin') && !purge;

  // A SCOPED uninstall can still orphan the supervisor: `cheaper uninstall gateway`
  // names one component, so the autostart entry is not in `keys`, and the loop below
  // would delete ~/.cheaper/gateway out from under a login entry that keeps trying to
  // run it. Deregister it first, on its own row, with its own outcome — rather than
  // silently doing nothing because the user did not think to name it.
  if (!keys.includes('autostart') && (keys.includes('gateway') || keys.includes('cli')) && autostartPresent()) {
    let r;
    // disable() REPORTS a failed removal as ok:false and does NOT throw, so the literal
    // `ok: true` that used to sit here could never be falsified: the row printed a green ✓
    // above the words "autostart -> NOT confirmed removed (launchd still lists it)", and
    // run()'s `results.some(r => !r.ok)` saw nothing, so the command exited 0 on a machine
    // whose supervisor was still live. The catch remains for a disable() that genuinely
    // throws (a broken autostart.js), which is a different failure with the same verdict.
    try { r = require('./autostart').disable([]); }
    catch (e) { r = { ok: false, msg: e.message }; }
    results.push({
      key: 'autostart', ok: r.ok,
      msg: r.msg + '   (deregistered first: it points at the files being removed)',
    });
    if (!r.ok) autostartBlocked = r.msg;
  }

  for (const comp of COMPONENTS.filter((x) => keys.includes(x.key))) {
    if (autostartBlocked && POINTED_AT_BY_AUTOSTART.includes(comp.key)) {
      results.push({
        key: comp.key, ok: false,
        msg: `${comp.key} -> NOT removed: the autostart entry is still registered and could not be `
          + `removed (${autostartBlocked}). Deleting it now would leave a login entry retrying a `
          + `deleted file at every login, with no \`cheaper\` command left to disable it. `
          + `Files left in place are recoverable; that login item is not. Deregister it first: `
          + manualDeregisterCommand(),
      });
      continue;
    }
    if (compactBlocked && comp.key === 'cli') {
      results.push({ key: comp.key, ok: false,
        msg: 'cli -> NOT removed: originals are still left out of Claude Code (' + compactBlocked + ')' });
      continue;
    }
    if (blockedDiets.length && comp.key === 'cli') {
      results.push({ key: comp.key, ok: false,
        msg: 'cli -> NOT removed: entries of Cheaper are still in your projects, and only '
          + blockedDiets.map((d) => '`' + d.command + ' restore`').join(' and ') + ' can take them back (see above)' });
      continue;
    }
    let ok = true, msg;
    try { msg = comp.fn({ turnOff, alone }); }
    catch (e) { ok = false; msg = e.message; }
    results.push({ key: comp.key, ok, msg });
    // uninstallAutostart() converts disable()'s ok:false into a throw, so a red autostart
    // row IS the "could not confirm the supervisor is gone" state — and gateway + cli come
    // after autostart in COMPONENTS for exactly this reason.
    if (!ok && comp.key === 'autostart') autostartBlocked = msg;
    if (!ok && comp.key === 'rule-compact') compactBlocked = msg;
    if (!ok) blockedDiets.push(...DIETS.filter((d) => d.key === comp.key));
  }

  if (purge) {
    // --purge deletes ~/.cheaper OUTRIGHT, including CLI_HOME (paths.js:29) — the very
    // script a LaunchAgent's ProgramArguments names. Doing that while an entry is
    // registered produces a login item that crash-loops on a missing file with no
    // `cheaper` binary left to remove it. So: deregister first, and if that cannot be
    // CONFIRMED, refuse the purge outright. Leaving ~/.cheaper in place is recoverable;
    // an unkillable login item is not.
    if (autostartPresent()) {
      let removed = null;
      try { removed = require('./autostart').disable([]); }
      catch (e) { removed = { ok: false, msg: e.message }; }
      if (!removed.ok) {
        results.push({
          key: 'purge', ok: false,
          msg: `refusing to delete ${P.CHEAPER_DIR}: the autostart entry is still registered and could `
            + `not be removed (${removed.msg}). Purging now would leave a login entry pointing at a `
            + `deleted CLI, with nothing left to disable it. Remove it by hand, then re-run --purge.`,
        });
        return results;
      }
      // This `ok: true` is NOT a hardcoded claim: the `if (!removed.ok) return` three lines
      // above already proved disable() succeeded, so reaching here IS the evidence. Leave it
      // as it is — replacing it with `removed.ok` would read as a real check while only ever
      // being able to be true.
      results.push({ key: 'autostart', ok: true, msg: `${removed.msg}   (deregistered before --purge)` });
    }
    // --purge deletes ~/.cheaper/tool-diet.json, the ONLY record of what the tool diet switched off in
    // Claude Code's settings. Undo it first (a scoped `uninstall gateway --purge` never ran the tool-diet
    // row), and refuse the purge while any edit is still on record: deleting it would make the edit permanent.
    let tdLeft = 0;
    try {
      const td = require('./tool_diet');
      if (td.recordCount({})) {
        const r = td.undoAll({});
        tdLeft = r.pending;
        if (!keys.includes('tool-diet')) {
          results.push({ key: 'tool-diet', ok: !r.pending,
            msg: 'tool-diet -> ' + (r.results.map((x) => x.key + ' ' + x.action).join('; ') || 'nothing to undo')
              + '   (undone before --purge)' });
        }
      }
    } catch (e) { tdLeft = -1; }
    if (tdLeft) {
      results.push({
        key: 'purge', ok: false,
        msg: `refusing to delete ${P.CHEAPER_DIR}: it holds the only record of the tool-diet edits to your `
          + `Claude Code settings, and they could not all be undone (a settings file is not valid JSON). `
          + `Fix that file, run \`cheaper tools restore\`, then re-run --purge.`,
      });
      return results;
    }
    // Likewise the diets' records, each the only record of its entries in projects' settings.
    for (const d of DIETS) {
      let left = 0;
      try {
        const diet = require(d.module);
        if (diet.recordCount({})) {
          const r = diet.restore({});
          left = r.pending;
          if (r.ok && !keys.includes(d.key)) {
            results.push({ key: d.key, ok: true, msg: d.key + ' -> ' + d.back + '   (restored before --purge)' });
          }
        }
      } catch (e) { left = -1; }
      if (left) {
        results.push({
          key: 'purge', ok: false,
          msg: `refusing to delete ${P.CHEAPER_DIR}: it holds the only record of the ${d.held} in your projects, `
            + `and they could not all be restored. Run \`${d.command} restore\`, fix the file it names, then re-run --purge.`,
        });
        return results;
      }
    }
    // Rule compaction's record is in the config folder, but the CLI that can restore it is in ~/.cheaper: restore it
    // first (a scoped uninstall never ran its row), and stop the purge while an original is still excluded.
    try {
      const rc = uninstallRuleCompact();
      if (rc.changed && !keys.includes('rule-compact')) {
        results.push({ key: 'rule-compact', ok: true, msg: rc.msg + '   (restored before --purge)' });
      }
    } catch (e) {
      results.push({
        key: 'purge', ok: false,
        msg: `refusing to delete ${P.CHEAPER_DIR}: ${e.message}. Fix the file it names, run `
          + '`cheaper rules compact off`, then re-run --purge.',
      });
      return results;
    }
    // The optional account's sign-in lives in the OS credential store, which removing ~/.cheaper does not reach. Delete it
    // here too: local only, no network, and a no-op (no process spawned) unless an account base is in force. The
    // best-effort server-side revoke happens in run() below, before this point, because it needs the network.
    try { require('./account').clearCredentialSync(); } catch (e) { /* best effort: purge never depends on the account */ }
    removePath(P.CHEAPER_DIR);
    // removePath() is best-effort BY CONTRACT — util.js:25-28 swallows every error — so the
    // literal `ok: true` that used to sit here could never be falsified. A purge blocked by
    // permissions, an open handle, or a locked file still printed "✓ removed ~/.cheaper
    // (incl. metrics.db)" and, because run()'s `results.some(r => !r.ok)` saw nothing, exited
    // 0 — telling a provisioning script the machine was wiped while ~/.cheaper and metrics.db
    // were both still on disk. Verify at the call site rather than changing removePath():
    // its other callers (gateway.pid, gateway.log) depend on the best-effort contract.
    if (fs.existsSync(P.CHEAPER_DIR)) {
      let left = null;
      try { left = fs.readdirSync(P.CHEAPER_DIR); } catch { /* unreadable as well as undeletable */ }
      const survivors = left === null
        ? 'and its contents could not even be listed'
        : left.length
          ? `it still holds: ${left.slice(0, 8).join(', ')}${left.length > 8 ? `, +${left.length - 8} more` : ''}`
          : 'it is now empty, but the directory itself is still there';
      const byHand = process.platform === 'win32'
        ? `rmdir /s /q "${P.CHEAPER_DIR}"`
        : `rm -rf ${P.CHEAPER_DIR}`;
      results.push({
        key: 'purge', ok: false,
        msg: `could NOT remove ${P.CHEAPER_DIR} — ${survivors}. Something is holding it: a `
          + `running gateway with the file open, a permissions problem on the directory, or a `
          + `file you locked. Close anything using it and remove it by hand: ${byHand}`,
      });
    } else {
      results.push({ key: 'purge', ok: true, msg: `removed ${P.CHEAPER_DIR} (incl. metrics.db)` });
    }
  }
  return results;
}

async function run(argv) {
  const stopAliases = new Set([
    'stop-trippin', 'stop-strippin', 'stop-tripping', 'trippin',
    'stoptrippin', 'stopstrippin', 'striptrippin', 'tripover',
  ]);
  const preset = new Set(argv.filter((a) => !a.startsWith('-'))
    .map((a) => stopAliases.has(String(a).toLowerCase()) ? 'stop-trippin' : a));
  const purge = argv.includes('--purge');
  const components = preset.size ? [...preset] : null;

  console.log(c.amber('\n  Cheaper uninstaller') + c.dim('  — remove adaptive model routing\n'));
  // The optional Cheaper account (src/account): when a sign-in is stored and an account base is in force, give this
  // computer's access back to the server (3 s, best effort) and delete the local credential BEFORE the files go.
  // Silent, offline and instant otherwise: no base or no credential means no network and no output. A scoped
  // uninstall of other components leaves a sign-in alone.
  let acct = null;
  if (purge || !components || components.includes('cli')) {
    try { acct = await require('./account').uninstallSignOut(); } catch (e) { acct = null; }
  }
  const results = uninstall({ components, purge });
  if (acct) results.unshift({ key: 'account', ok: acct.ok, msg: acct.msg });
  for (const r of results) {
    console.log('  ' + (r.ok ? c.green('✓') : c.red('✗')) + ' ' + r.msg);
  }
  // A red ✗ is invisible to a script, which reads only the exit code — and the row most
  // likely to be red now is "refused to purge while a login entry is still registered".
  // Exiting 0 there would tell a provisioning script the machine was cleaned.
  if (results.some((r) => !r.ok)) process.exitCode = 1;
  if (!purge) {
    const kept = keptSummary();
    if (kept) {
      console.log(c.dim('\n  Kept your usage data in ') + kept +
        c.dim('  (use ') + 'cheaper uninstall --purge' + c.dim(' to remove everything).'));
    }
  }
  console.log(c.dim('   • Restart open Claude sessions for the removal to take effect.\n'));
}

module.exports = { run, uninstall, COMPONENTS, keptSummary, dropStaleBackup, dropStaleBackups };
