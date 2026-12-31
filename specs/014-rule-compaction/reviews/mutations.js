'use strict';
// The planted faults of tasks.md (T001, T002, T004, T005, T013), and one for each fix of the max review (M) and the
// Fable review (F): each is put into the source, its tests run, at least one must fail, and the source is restored. Run from the root of a throwaway copy (heavy-run makes one).
// `--check` only checks the anchors.
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const L = 'cli/src/rule_ledger.js';
const G = 'cli/assets/plugin/hooks/rule_guard.js';
const C = 'cli/src/rule_compact.js';
const W = 'cli/src/rule_work.js';
const A = 'cli/src/rule_watch.js';
const R = 'cli/src/rule_writer.js';
const H = 'cli/assets/plugin/hooks/thrift.js';
const t = (n) => `cli/test/${n}.test.js`;
// The write of the place and its read-back, whatever its arguments are.
const PLACE = /  putFile\(place, item\.copy,.*\n(?:.*\n){3}/;

// [name, file, [[from, to], ...], tests]
const LIST = [
  ['T001 the reader search returns nothing', L, [['search = quotedHits', 'search = () => []']], [t('rule_ledger')]],
  ['T001 the except class is ignored', L, [['except: /\\b(?:unless|except|without|other than)\\b/i', 'except: /(?!)/']], [t('rule_ledger')]],
  ['T002 the source digest is not compared', G, [['sha(source) === entry.sha', 'source.length > 0']], [t('rule_guard')]],
  ['T002 the copy digest check is skipped', G, [['copy && sha(copy) === entry.copySha', 'copy']], [t('rule_guard')]],
  ['T004 settings written before the places', C, 'move-place', [t('rule_compact_install')]],
  ['T004 places removed without reading back', C, [['if (why || stillWired(p, m)) {', 'if (false) {']], [t('rule_compact_install')]],
  ['T005 a word match is taken as a quote', W, [["return range.includes(quote) ? 'same' : 'missing';", "return quote.split(/\\s+/).some((x) => range.includes(x)) ? 'same' : 'missing';"]], [t('rule_work')]],
  ['T005 a line comes back without its heading', W, [['if (!above) { back.add(head.j); more = true; }', '']], [t('rule_work')]],
  ['T013 a missing answer is the same', W, [["if (got.length !== 1) return 'missing';", "if (got.length !== 1) return 'same';"]], [t('rule_writer'), t('rule_work')]],
  ['T013 no daily limit', A, [['if (!run.hand && usedToday(x) + estimate(src.chars) > DAY_TOKENS)', 'if (false)'], ['over: run.hand ? undefined : (n) => usedToday(x) + n >= DAY_TOKENS,', 'over: undefined,']], [t('rule_watch')]],
  ['M1 a source whose copy is left out is taken', C, [["if (kind !== 'folder' && [...ctx.excludes, ...managed].some(hits(placeOf(p, placeKey(p, file))))) {", 'if (false) {']], [t('rule_compact_install'), t('rule_watch')]],
  ['M1 the guard does not name a left-out copy', G, [['if (dropped(place)) copyLeftOut.push(entry.path);', 'if (false) copyLeftOut.push(entry.path);']], [t('rule_guard')]],
  ['M2 a lost record is not made again', C, [['if (stillSet(set, now)) {', 'if (false) {']], [t('rule_watch'), t('rule_compact_uninstall')]],
  ['M3 hooks switched off restore nothing', C, [['if (hooksOff) return { ...restore(p, o), hooksOff };', '']], [t('rule_watch')]],
  ['M4 another account does not stop a run', A, [['const elsewhere = otherAccount(x);', 'const elsewhere = null;']], [t('rule_watch')]],
  ['M5 an unattended session takes the notice', H, [['const watched = WATCHED.includes(process.env.CLAUDE_CODE_ENTRYPOINT);', 'const watched = true;']], [t('rule_compact_hook')]],
  ['M6 an uninstall does not stop a run', A, [[': () => !mine() || !switchOn(x);', ': () => !switchOn(x);'], ['if (!run.mine()) break;', '']], [t('rule_watch')]],
  ['M7 a passed copy is paid for again', A, [['const kept = run.hand ? null : passedBefore(x, src);', 'const kept = null;']], [t('rule_watch')]],
  ['M8 an off typed during an install is lost', C, [["if (!offBefore && storedOff(p)) return fail('the switch was turned off', { stopped: true });", '']], [t('rule_watch'), t('rule_compact_install'), t('rule_compact_ends')]],
  ['M9 a stopped install is not finished', C, [['if ((m.settings.pending || []).length) {', 'if (false) {']], [t('rule_watch'), t('rule_compact_install'), t('rule_compact_ends')]],
  ['M10 and F5 an edit in a copy is written over', G, [['const kept = keepEdit(root, dir, key, entry);', 'const kept = null;']], [t('rule_guard'), t('rule_watch')]],
  ['M11 a slow file counts as the service', R, [["return no('too_slow', 'the call took too long');", "return no('unavailable', 'the call took too long');"]], [t('rule_watch'), t('rule_writer')]],
  ['M12 a binding line may be moved', L, [["if (e.how === 'moved' && e.why !== 'repetition') {", 'if (false) {']], [t('rule_ledger'), t('rule_work')]],
  ['M13 one notice for every folder', A, [['(usualFolder(x) ? state.noticeAt : (state.noticeIn || {})[path.resolve(x.p.claudeDir)]) || 0;', 'state.noticeAt || 0;']], [t('rule_watch')]],
  ['M14 a name with two dots is cut', L, [['[A-Za-z0-9_-]+(?:\\.[A-Za-z0-9_-]+)*\\.(?:md|', '[A-Za-z0-9_-]+\\.(?:md|']], [t('rule_ledger')]],
  ['M15 the line off leaves stays', A, [['RC.sweep(rcOptions(x));', '']], [t('rule_watch')]],
  ['F1 the call gets the whole environment', R, [['return Object.fromEntries(Object.entries(env).filter(([name]) => PASSED.test(name)));', 'return { ...env };']], [t('rule_watch')]],
  ['F1 a token in the settings file is let through', R, [['|CLAUDE_CODE_OAUTH_[A-Z_]+', '']], [t('rule_watch')]],
  ['F2 and M20 a command by hand stores on', C, [['return SWITCHED_OFF;', "return storeChoice(p, 'on');"]], [t('rule_watch')]],
  ['F2 a build by hand runs while off', A, [['if (!switchOn(x)) return fail(', 'if (false) return fail(']], [t('rule_watch')]],
  ['F3 a call is started to be cut', R, [['if (o.left && o.left() < (o.callMs || CALL_MS)) return', 'if (false) return']], [t('rule_watch')]],
  ['F3 the writer is asked again', R, [['if (!o.resume) {', 'if (true) {']], [t('rule_watch')]],
  ['F4 a command starts no look before the notice', A, [['if (!installed && !(switchOn(x) && allowed(x, state))) return false;', 'if (!(switchOn(x) && allowed(x, state))) return false;']], [t('rule_watch')]],
  ['F4 the hook starts no look while off', H, [['look: due && installed };', "look: due && installed && stored === 'off' };"]], [t('rule_compact_hook')]],
  ['F6 a guard with no record says nothing', G, [["const line = fs.existsSync(path.join(__dirname, 'manifest.json'))", 'const line = true']], [t('rule_watch')]],
  ['F8 the set-aside edits come first', G, [['const parts = [];', 'const parts = edited.length ? [`set aside: ${listed(edited)}`] : [];']], [t('rule_guard')]],
  ['M21 a work folder is pruned file by file', 'cli/src/stores.js', [["new Set(['rule_compact_work'])", 'new Set()']], [t('rule_compact_open')]],
  ['M19 `off` that was not stored passes', C, [['const r = { ...got, ok: got.ok && !got.unstored };', 'const r = { ...got };']], [t('rule_compact_open')]],
  ['M19 an uninstall does not say that `off` was not stored', 'cli/src/uninstall.js', [["${unstored ? '; NOT stored as off: ' + unstored : ''}", '']], [t('rule_compact_open')]],
  ['M17 a source that no copy can stand in for stays in the set', A, [['folderBroken(x.p, s) || unfit(s))', 'folderBroken(x.p, s))']], [t('rule_compact_open')]],
  ['FR-008 an added variable name is let through', L, [["add('variable_invented', at);", '{}']], [t('rule_compact_open')]],
  ['T003 sizes are taken from the folder', C, [['const files = (loaded ? loaded.files : diskFiles(p)).map(', 'const files = diskFiles(p).map(']], [t('rule_compact')]],
  ['T003 the cache fields are left out', C, [[' + (u.cache_creation_input_tokens || 0) + (u.cache_read_input_tokens || 0);', ';']], [t('rule_compact')]],
  ['T010 a CLAUDE.md is excluded with its sibling place empty', C, [["putFile(place, item.copy, item.folder ? undefined : at.root);", "if (!item.folder) putFile(place, item.copy, at.root);"], ['if (sha(fs.readFileSync(place)) !== sha(item.copy) || ', 'if ((!item.folder && sha(fs.readFileSync(place)) !== sha(item.copy)) || ']], [t('rule_compact_folder')]],
  ['T014 the copy path is written in a second step', 'cli/src/rule_diet.js', [['  return core.reconcile(p, DIET, entry, wanted, (x) => {', '  core.reconcile(p, DIET, entry, wanted.filter((x) => !x.copy), () => false, persist);\n  return core.reconcile(p, DIET, entry, wanted, (x) => {']], [t('rule_diet_apply')]],
  ['E6 an active federation profile is let through', R, [['const profile = otherProfile(home, known);', 'const profile = null;']], [t('rule_login_env')]],
  ['E2 a call reads the settings of its folder', R, [["'--setting-sources', 'user', ", '']], [t('rule_login_env'), t('rule_writer')]],
  ['E5 a drop-in settings file is not read', R, [["...names.filter((n) => n.endsWith('.json')).map((n) => path.join(dropIns, n))", '']], [t('rule_login_env')]],
  ['E5 a device profile is not read', R, [['plists: managedPlists || []', 'plists: []']], [t('rule_login_env')]],
  ['E4 only the key helper is refused', R, [['OTHER_KEYS.find((k) => isSet(doc[k]))', "(isSet(doc.apiKeyHelper) && 'apiKeyHelper')"]], [t('rule_login_env')]],
  ['E3 a sign-in address in the settings is let through', R, [['|CLAUDE_CODE_(CUSTOM_OAUTH_URL|PROVIDER_MANAGED_BY_HOST)', '']], [t('rule_login_env')]],
  ['E8 a profile named off counts as none', R, [['/_USE_|_MANAGED_BY_/.test(name) && ', '']], [t('rule_login_env')]],
  ['E9 a setup changed during a run is not seen', R, [['const elsewhere = o.elsewhere && o.elsewhere();', 'const elsewhere = null;']], [t('rule_login_env')]],
  ['F8 an uninstall leaves the mark of an install', 'cli/src/uninstall.js', [['for (const n of marks) removePath(path.join(root, n));', '']], [t('rule_compact_ends')]],
  ['F8 a second off during an install is lost', C, [['if (offBefore && storedOff(p) && storeStamp(p) !== storeBefore) {', 'if (false) {']], [t('rule_compact_install')]],
  ['T008 status says an installed source can be swapped', C, [["f.installed ? '  swapped: a copy of it is installed' : '  can be swapped'", "'  can be swapped'"]], [t('rule_compact_open')]],
];

const run = (files) => {
  const r = spawnSync(process.execPath, ['--test', '--test-reporter=tap', ...files], { encoding: 'utf8', timeout: 600000 });
  const text = r.stdout || '';
  return {
    total: Number((/^# tests (\d+)/m.exec(text) || [])[1] || 0),
    red: [...text.matchAll(/^ *not ok \d+ - (.*)$/gm)].map((m) => m[1]).filter((x) => !x.endsWith('.test.js')),
  };
};

const check = process.argv.includes('--check');
let bad = 0;
for (const [name, file, pairs, files] of LIST) {
  const src = fs.readFileSync(path.resolve(file), 'utf8');
  let next = src;
  let found = true;
  let edits = pairs;
  if (pairs === 'move-place') {
    const block = (PLACE.exec(src) || [''])[0];
    edits = [[block, ''], ["\n  step('settings');\n  ", `\n  step('settings');\n${block}  `]];
    found = Boolean(block);
  }
  for (const [from, to] of edits) {
    if (next.split(from).length !== 2) found = false;
    next = next.replace(from, () => to);
  }
  if (!found) { console.log(`ANCHOR   ${name}`); bad++; continue; }
  if (check) continue;
  fs.writeFileSync(file, next);
  let r;
  try { r = run(files); } finally { fs.writeFileSync(file, src); }
  const ok = r.total > 0 && r.red.length > 0;
  if (!ok) bad++;
  console.log(`${ok ? 'killed  ' : 'SURVIVED'} ${name}  [${r.total} tests, ${r.red.length} red] ${r.red.slice(0, 4).join(' | ')}`);
}
console.log(`faults ${LIST.length}, not killed ${bad}`);
process.exitCode = bad ? 1 : 0;
