'use strict';
// Takes one fix at a time out of the source and says which tests notice. Run from the repository root of a throwaway
// copy; `--check` only checks the anchors. Rows are added as tests are.
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const root = process.env.STEP4_ROOT || process.cwd();
const CORE = 'cli/src/diet_core.js';
const MCP = 'cli/src/mcp_diet.js';
const RULE = 'cli/src/rule_diet.js';
const UN = 'cli/src/uninstall.js';
const S4 = 'cli/test/diet_step4.test.js';
const S2 = 'cli/test/diet_review.test.js';
const T14 = 'cli/test/rule_diet_apply.test.js';

const LIST = [
  // fixes of step 2
  ['lock: ended process', CORE, "|| !alive(held.pid) : age > staleMs", ": age > staleMs", /lock whose process has ended/],
  ['lock: live one put back', CORE, "if (readLock(aside) !== text) { try { fs.linkSync(aside, file); } catch { /* a newer one is there */ } }", "", /lock whose process has ended/],
  ['90 days, MCP scan', MCP, "    else if (now - r.at > FORGET_PROJECT_DAYS * DAY_MS) delete all.roots[key];\n", "", /90 days goes.*MCP diet/],
  ['90 days, rule scan', RULE, "    else if (now - r.at > FORGET_PROJECT_DAYS * DAY_MS) delete all.roots[key];\n", "", /90 days goes.*rule diet/],
  ['--restore-only', CORE, "if (state === 'off' || o.restoreOnly) x.out", "if (state === 'off') x.out", /--restore-only/],
  ['changed path', CORE, "if (heals(x) || (asked.has(x.name) && !asked.get(x.name).has(itemId(x)))) drop", "if (heals(x)) drop", /at another path now/],
  ['linked skill folder', MCP, "try { st = fs.statSync(f); } catch { continue; }", "try { st = fs.lstatSync(f); } catch { continue; }", /skill in a linked folder/],
  ['deniedMcpServers', MCP, "    for (const x of arr(d.deniedMcpServers)) if (x && typeof x.serverName === 'string') disabled.push(x.serverName);\n", "", /skill in a linked folder/],
  ['deny pattern', MCP, "\n      || (x.startsWith('mcp__') && x.endsWith('*') && !x.slice(0, -1).includes('*') && s.prefix.startsWith(x.slice(0, -1)))", "", /skill in a linked folder/],
  ['unreadable settings file', MCP, "    else if (broken) v = { verdict: 'not checked', reason: broken + ' cannot be read' };\n", "", /skill in a linked folder/],
  ['pending', CORE, "if (!a.pending) entry.declined", "entry.declined", /stopped run left/],
  ['uninstall plugin', UN, "if (keys.includes('cli') || keys.includes('plugin')) {", "if (keys.includes('cli')) {", /only the plugin restores/],
  ['unlistable history', CORE, "if (e.code !== 'ENOENT' && e.code !== 'ENOTDIR') incomplete = true;", "", /cannot be listed or read/],
  ['removed worktree', CORE, "\n    || !!(p.folders && p.folders.has(sha(n).slice(0, 16)))", "", /removed worktree still counts/],
  ['plugin server', MCP, "plugin: DENY, ", "", /plugin's server is switched off/],
  ['edit before the rename', CORE, "    if (now.exists !== prior.exists || now.text !== prior.text) return false;\n", "", /just before the settings file is replaced/],
  ['120 seconds', CORE, "const AUTO_LIMIT_MS = 120000;", "const AUTO_LIMIT_MS = 1800000;", /stops reading after 120 seconds/],
  ['forgetMissing', CORE, "if (state === 'absent' && forgetMissing) {", "if (false) {", /only forgetMissing drops it/, S2],
  ['record first, rules', RULE, "reconcile(p, entry, rules, res.verdicts, persist)", "reconcile(p, entry, rules, res.verdicts)", /rule diet too has its record/],
  ['record first, MCP', MCP, "reconcile(p, entry, known, verdicts, persist)", "reconcile(p, entry, known, verdicts)", /record is on disk before/, S2],
  ['unlistable, rules', RULE, "else if (list.incomplete || list.some(", "else if (list.some(", /cannot be listed.*rule diet/],
  ['unlistable, MCP', MCP, "else if (list.incomplete || list.some(", "else if (list.some(", /cannot be listed.*MCP diet/],
  ['signs kept, rules', RULE, " : !list.incomplete) delete", " : true) delete", /cannot be listed.*rule diet/],
  ['signs kept, MCP', MCP, " : !list.incomplete) delete", " : true) delete", /cannot be listed.*MCP diet/],
  ['wrong rule name', RULE, "if (!n) return { error: 'no rule called '", "if (false) return { error: 'no rule called '", /means no rule/],
  ['still on, rules', RULE, "if (mode(o) === 'on') console.log('  the switch is still on", "if (false) console.log('  the switch is still on", /switch is still on: rule diet/],
  ['still on, MCP', MCP, "if (mode(o) === 'on') console.log('  the switch is still on", "if (false) console.log('  the switch is still on", /switch is still on: MCP diet/],
  ['unread transcript', CORE, "sink.end(done === true)", "sink.end(done !== false)", /cannot be listed or read/],
  ['unreadable status', CORE, "} catch (e) { if (e.code !== 'ENOENT') incomplete = true; }", "} catch { /* gone */ }", /cannot be listed or read/],
  ['short server name', MCP, "(hits.length === 1 ? hits[0] : null)", "null", /short name/],
  ['ambiguous short name', MCP, "(hits.length === 1 ? hits[0] : null)", "(hits[0] || null)", /short name/],
  ['hook, restore only', 'cli/assets/plugin/hooks/thrift.js', "if ((rules || mcp) && rules !== 'full' && mcp !== 'full') args.push('--restore-only');", "", /starts a sync at every start/, 'cli/test/rule_diet_hook.test.js'],
  // fixes of step 4
  ['G1 blocked', UN, "if (!ok) blockedDiets.push", "if (false) blockedDiets.push", /^G1:/],
  ['G2 empty folder', CORE, "return fs.readdirSync(root).length ? 'there' : 'absent';", "fs.readdirSync(root); return 'there';", /G2: an empty folder/],
  ['G2 unreadable', CORE, "e.code === 'ENOENT' || e.code === 'ENOTDIR' ? 'absent' : e.code; }", "'absent'; }", /G2: a project that only cannot be read/],
  ['G3 epoch before the list', CORE, "    x.epoch = x.diet.load(x.p).epoch;\n  }\n  base.folders = new Set(live.flatMap((x) => x.diet.folders(x.p)));\n  const list = transcripts(base, now);\n", "  }\n  base.folders = new Set(live.flatMap((x) => x.diet.folders(x.p)));\n  const list = transcripts(base, now);\n  for (const x of live) x.epoch = x.diet.load(x.p).epoch;\n", /^G3:/],
  ['G4 inode only', CORE, "!a || !b || number(a) === number(b)", "!a || !b || a === b", /device number changed/],
  ['G4 choices of both', CORE, "    if (both.size) merged[k] = [...both];\n", "", /choices made at both places/],
  ['G4 old entry kept', CORE, "if (exists(from)) delete entry.applied; else delete rec.projects[from];", "delete rec.projects[from];", /another path to the same project/],
  ['G4 status, MCP', MCP, "  core.adopt(p, DIET, rec);", "  ", /status in a renamed project/],
  ['G4 status, rules', RULE, "  core.adopt(p, DIET, rec);", "  ", /status in a renamed project/],
  ['G4 more must fit', CORE, "sameFolder(a.dirId, ids.dirId) && listsEntry(diet, a, file))) continue;", "sameFolder(a.dirId, ids.dirId))) continue;", /got a used number/],
  ['G4 without the ids', CORE, "      && !(a.dirId && ids.dirId && sameFolder(a.dirId, ids.dirId) && listsEntry(diet, a, file))) continue;", "      ) continue;", /device number changed/],
  ['G4 ids refreshed', CORE, "if (differs && listsEntry(diet, a, file)) Object.assign(a, ids,", "if (false) Object.assign(a, ids,", /copied back from a backup/],
  ['G5 parked', CORE, "    if (writtenIn(a, root) || (root !== p.root && rootState(root) === 'absent')) continue;\n", "    continue;\n", /^G5:/],
  ['G5 back at its path', CORE, "if (writtenIn(entry.applied, entry.was)) moveEntry(rec, key, entry.was);", "", /back at its old path/],
  ['G5 back only to a folder', CORE, " || !exists(entry.was) ||", " ||", /does not follow the renamed/],
  ['G5 message', CORE, "entry.was && exists(entry.was) ? 'another", "entry.was ? 'another", /took its old path/],
  ['G5 lists none', CORE, "if (!other && listsEntry(diet, a, a.file) !== false) continue;", "if (!other) continue;", /^G5:/],
  ['G5 other claims it', CORE, "const other = held.some((x) => x.a !== a && x.a.rootId && writtenIn(x.a, root));", "const other = false;", /changed places/],
  ['G5 notes of this folder', CORE, "a.file !== file || !writtenIn(a, p.root)", "a.file !== file", /note about the file/],
  ['G17 the very folder', CORE, "a.dirId === ids.dirId : same)", "a.dirId === ids.dirId : false)", /^G17:/],
  ['G17 empty folder', CORE, "    if (state === 'absent' && itself(entry.applied, root) !== false) state = 'there';   // empty, and no mount point\n", "", /is empty now/],
  ['G2 number and device', CORE, "a.rootId && a.rootId === folderId(dir) ? older(dir, a) : false", "a.rootId && sameFolder(a.rootId, folderId(dir)) ? older(dir, a) : false", /on its own disk/],
  ['G18 age', CORE, "Math.floor(st.birthtimeMs) <= Date.parse(a.at) : null;", "true : null;", /^G18:/],
  ['G18 age unknown: 0', CORE, "return st.birthtimeMs && st.birthtimeMs !== st.ctimeMs ?", "return st.birthtimeMs !== st.ctimeMs ?", /creation times are 0/],
  ['G18 age unknown: last change', CORE, "return st.birthtimeMs && st.birthtimeMs !== st.ctimeMs ?", "return st.birthtimeMs ?", /last change/],
  ['G18 age unknown: no', CORE, "same === null ? ids.dirId && a.dirId === ids.dirId : same", "same === null ? false : same", /creation times are/],
  ['G18 age unknown: yes', CORE, "same === null ? ids.dirId && a.dirId === ids.dirId : same", "same === null ? true : same", /creation times are 0/],
  ['G18 parked by age', CORE, "    if (writtenIn(a, root) || (root", "    if (sameFolder(a.rootId, folderId(root)) || (root", /^G18: a project that was deleted/],
  ['G18 back by age', CORE, "if (writtenIn(entry.applied, entry.was)) moveEntry", "if (sameFolder(entry.applied.rootId, folderId(entry.was))) moveEntry", /^G18: a project that was deleted/],
  ['G18 other by age', CORE, "x.a.rootId && writtenIn(x.a, root));", "x.a.rootId && sameFolder(x.a.rootId, folderId(root)));", /not taken for a deleted one/],
  ['G18 notes by age', CORE, "a.file !== file || !writtenIn(a, p.root)", "a.file !== file || !sameFolder(a.rootId, folderId(p.root))", /nor does it/],
  ['G18 names of their own', CORE, "    for (let n = 2; rec.projects[key]; n++) key = name + ', ' + n + ')';\n", "", /^G18: a project that was deleted/],
  ['G18 time refreshed', CORE, "Object.assign(a, ids, { at: new Date().toISOString() });", "Object.assign(a, ids);", /stays deleted/],
  ['G18 differs by age', CORE, " || older(p.root, a) === false;", ";", /with the old numbers/],
  ['G2 mount point', CORE, " || (root !== p.root && rootState(root) === 'absent')", "", /G2: an empty folder/],
  ['G2 inside a mount point', CORE, "(root !== p.root && rootState(root) === 'absent')", "rootState(root) === 'absent'", /G2: a sync inside/],
  ['G6 names what is left', CORE, "+ x.entries.join(', '));", ");", /^G6:/],
  ['G7 left rows', CORE, "&& !restored.some((r) => r.action === 'left');", ";", /^G7:/],
  ['G8 switch', UN, "(alone && diet.mode({}) === 'on'", "(false", /^G8:/],
  ['G9 temporary file', CORE, "  } finally { fs.rmSync(tmp, { force: true }); }\n", "  } finally { /* nothing */ }\n", /^G9/],
  ['G10 removal', CORE, "      } catch (e) { return notWritten(a.file, e); }\n", "      } finally { /* nothing */ }\n", /^G9:|G10: keep/],
  ['G10 addition', CORE, "  } catch (e) { failed = notWritten(file, e); }\n", "  } finally { /* nothing */ }\n", /^G9, G10|^G10/],
  ['G10 earlier entries', CORE, "if (before) entry.applied = before; else delete entry.applied;", "delete entry.applied;", /later write that fails/],
  ['G10 own folder', CORE, "    if (newDir) try { fs.rmdirSync(dir); } catch { /* not made, or in use by now */ }\n", "", /first write that fails/],
  ['G11 last look', CORE, "          if (readJson(a.file).text !== r.text) return changedMeanwhile(a.file);\n", "", /^G11:/],
  ['G12 folder', CORE, "if (prior.exists) backup(backupsFor(p, file), file, prior.text);", "if (prior.exists) backup(p, file, prior.text);", /^G12:/],
  ['G13 rules', RULE, "    if (!n) return { error: word + ' is not kept;", "    if (false) return { error: word + ' is not kept;", /^G13:/],
  ['G13 MCP', MCP, "    if (!name) return { error: word + ' is not kept here;", "    if (false) return { error: word + ' is not kept here;", /^G13:/],
  ['G15 command gone', CORE, "!exists(base.cheaperDir) || !exists(__filename);", "!exists(base.cheaperDir);", /^G15:/],
  ['G16 MCP', MCP, "(v.keep || []).concat(v.declined || [])", "(v.keep || [])", /^G16:.*MCP/],
  ['G16 rules', RULE, "!v.applied && !(v.declined || []).length &&", "!v.applied &&", /^G16:.*rule/],
  ['M1 once', MCP, "parts.set(part, Math.max(parts.get(part) || 0, n));", "parts.set(part, (parts.get(part) || 0) + n);", /^M1:/],
  ['M1 per tool', MCP, "if (hit) add(hit.name, tool, tool.length);", "if (hit) add(hit.name, '', tool.length);", /^M1:/],
  ['M3 CRLF', MCP, "exec(text.replace(/\\r\\n/g, '\\n'))", "exec(text)", /^M3:/],
  ['M3 colons', MCP, "(.+?)(?::(?=\\s|$).*)?$/gm", "([^:\\n]+)/gm", /^M3:/],
  ['M3 comments', MCP, "map((x) => x.trim().replace(", "map((x) => x.replace(/\\s#.*$/, '').trim().replace(", /^M3:/],
  // 014 T014: the copy goes with the rule
  ['T014 no copy', RULE, "return copy ? [item,", "return false ? [item,", /^T014:/, T14],
  ['T014 held names', RULE, " === 'candidate' || held(r))", " === 'candidate')", /^T014: an exclusion made before/, T14],
  ['T014 both go', CORE, "items.filter((x) => lost.has(x.name)).map(itemId)", "gone.map(itemId)", /^T014: a line the user removed/, T14],
  ['T014 own entry', CORE, "add = add.filter((x) => !x.copy || mine.has(x.name));", "", /^T014: the user's own exclusion/, T14],
  // review step 5: T014 lines that had no row, and its two fixes (S1, S2)
  ['T014 survivor copy', RULE, "      if (copy && left.has(copy)) copies[n] = copy;\n", "", /^T014: keeping another rule/, T14],
  ['T014 healed is not held', RULE, "!HEAL.includes(verdicts[r.name]) && a.paths[", "a.paths[", /^T014: restore, keep and a sign of use/, T14],
  ['T014 unread record', RULE, "if (!r.ok || !isObject(sources)) {", "if (false) {", /^T014: a compaction record that cannot be read/, T14],
  ['S2 unusable sources', RULE, "if (!r.ok || !isObject(sources)) {", "if (!r.ok) {", /^T014: a compaction record that cannot be read/, T14],
  ['S1 own name', RULE, "[a.paths[i], ownOf(a.copies, n)]", "[a.paths[i], a.copies && a.copies[n]]", /^T014: a rule called like a built-in/, T14],
  ['S1 own name, unread record', RULE, "(name) => ownOf(held, name) || null", "(name) => (held || {})[name] || null", /^T014: a rule called like a built-in/, T14],
  ['T014 copy on record', RULE, "    if (x.copy) { a.copies = Object.assign({}, a.copies, { [x.name]: x.value }); return; }\n", "", /^T014: a rule with a copy is excluded at both paths/, T14],
  ['T014 subfolder', RULE, "...`${name}.md`.split('/')", "`${name}.md`.replace(/\\//g, '-')", /^T014: a rule in a subfolder/, T14],
  ['T014 both ends', RULE, "path.join(p.rulesDir, 'cheaper-compact', 'rules', ...", "path.join(p.rulesDir, 'cheaper-compact', ...", /^T014: both ends/, T14],
  ['cli takes compaction back', UN, "      keys.push('rule-compact');\n", "", /^uninstall cli restores/, 'cli/test/uninstall_cli_compact.test.js'],
  // lines that no test held
  ['status worktree, rules', RULE, "    p.folders = new Set(folders(p));\n", "", /status counts a removed worktree: rule diet/],
  ['status worktree, MCP', MCP, "    p.folders = new Set(folders(p));\n", "", /status counts a removed worktree: MCP diet/],
  ['incomplete carried', CORE, "    again.incomplete = again.incomplete || list.incomplete;\n", "", /cannot be listed at the first look/],
  ['text: candidates', MCP, "if (s.candidates.seen) lines.push", "if (false) lines.push", /candidate count/],
  ['text: switched off', MCP, "if (s.servers.some((x) => x.excluded)) lines.push", "if (false) lines.push", /candidate count/],
  ['text: refused', MCP, "if (s.refused) lines.push", "if (false) lines.push", /why nothing is switched off/],
  ['text: no servers', MCP, "if (!s.servers.length) lines.push", "if (false) lines.push", /there is no server/],
  ['text: instructions stay', MCP, "if (s.servers.some((x) => x.instructionsStay)) {", "if (false) {", /sends its instructions/],
  // step 5 S8, then the planted faults of 013 T001 to T005
  ['held same digest', RULE, "\n    && ownOf(a.sigs, r.name) === r.sig;", ";", /cannot be judged/, T14],
  ['held same path', RULE, " && a.paths[a.names.indexOf(r.name)] === r.file", "", /cannot be judged/, T14],
  ['T001 attachment read', RULE, "  const content = rec.message && rec.message.content;\n", "  const content = rec.message && rec.message.content;\n  if (rec.type === 'attachment') out.push(JSON.stringify(rec));\n", /planted in an attachment/, 'cli/test/rule_diet.test.js'],
  ['T001 coverage ignored', RULE, "list.some((t) => !covers(state, t, r.name))) v =", "false) v =", /scan cut short/, 'cli/test/rule_diet.test.js'],
  ['T002 every rule line removed', CORE, "const left = current.filter((x) => !values.has(x));", "const left = current.filter((x) => !values.has(x) && !String(x).includes('/rules/'));", /user's own|byte-identical/, T14],
  ['T002 epoch', CORE, "rec.epoch !== x.epoch || ", "", /restore made between/, T14],
  ['T003 no check before purge', UN, "if (!ok) blockedDiets.push", "if (false) blockedDiets.push", /gives a red row/, 'cli/test/rule_diet_uninstall.test.js'],
  ['T004 daily stamp', 'cli/assets/plugin/hooks/thrift.js', "  if (now - stamps[key] < DAY_MS) return restore && 'restore';\n", "", /one sync a day/, 'cli/test/rule_diet_hook.test.js'],
  ['T004 switch check', 'cli/assets/plugin/hooks/thrift.js', "  if (state === 'off' && !held) return false;\n", "", /off with nothing on record/, 'cli/test/rule_diet_hook.test.js'],
  ['T005 state branch', 'cli/assets/gateway/app/features.py', "if f.id in CLIENT_SIDE and \"shadow\" in f.states:", "if False:", /every_state|kill_switch/, 'cli/assets/gateway/tests/test_rule_diet_feature.py'],
];

const pytests = (files) => {
  const out = spawnSync('python3', ['-m', 'pytest', '-q', '-rf', '-p', 'no:cacheprovider', ...files.map((f) => path.join(root, f))], { cwd: root, encoding: 'utf8', timeout: 240000 });
  const text = out.stdout || '';
  const count = (word) => Number((new RegExp('(\\d+) ' + word).exec(text) || [])[1] || 0);
  return { why: [], total: count('passed') + count('failed'), red: [...text.matchAll(/^FAILED \S+?::(\S+)/gm)].map((m) => m[1]) };
};

const tests = (...files) => {
  if (files[0].endsWith('.py')) return pytests(files);
  const out = spawnSync(process.execPath, ['--test', '--test-reporter=tap', ...files.map((f) => path.join(root, f))], { cwd: root, encoding: 'utf8', timeout: 240000 });
  const text = out.stdout || '';
  const why = [...text.matchAll(/^ *not ok \d+ - (.*)\n([\s\S]*?)\n *\.\.\.$/gm)].map((m) => {
    const error = (/error: (?:\|-\n([\s\S]*?)\n *(?:code|name|stack):|(.*))/.exec(m[2]) || []);
    const at = /(diet_\w+\.test\.js):(\d+):\d+\)?/g;
    const lines = [...m[2].matchAll(at)].map((x) => x[1] + ':' + x[2]);
    return '   why: ' + m[1] + '\n        ' + String(error[1] || error[2] || '?').replace(/\s+/g, ' ').trim().slice(0, 220) + '  [' + [...new Set(lines)].slice(0, 4).join(', ') + ']';
  });
  return {
    why,
    total: Number((/^# tests (\d+)/m.exec(text) || [])[1] || 0),
    red: [...text.matchAll(/^ *not ok \d+ - (.*)$/gm)].map((m) => m[1]).filter((x) => !x.endsWith('.test.js')),
  };
};

// The final tests on the source as it is, as it was before the fixes of step 4, and (diet_review) before those of step 2.
if (!process.argv.includes('--check')) {
  const now = tests(S4, S2);
  console.log('SOURCE AS IT IS  ' + now.total + ' tests, ' + now.red.length + ' red ' + now.red.join(' | '));
  for (const [title, folder, files] of [['BEFORE G17 AND G18', 'g17_old', [S4]], ['BEFORE STEP 4', 'step4_old', [S4, S2]], ['BEFORE STEP 2', 'step2_old', [S2]]]) {
    const old = path.join(root, 'cli/test', folder);
    if (!fs.existsSync(old)) { console.log(title + ' not run: no ' + folder); continue; }
    const names = [CORE, MCP, RULE, UN];
    const keep = names.map((n) => fs.readFileSync(path.join(root, n)));
    names.forEach((n) => fs.copyFileSync(path.join(old, path.basename(n)), path.join(root, n)));
    let was;
    try { was = tests(...files); } finally { names.forEach((n, i) => fs.writeFileSync(path.join(root, n), keep[i])); }
    console.log(title + '    ' + was.total + ' tests, ' + was.red.length + ' red');
    was.red.forEach((x) => console.log('   red before: ' + x));
    if (process.argv.includes('--why')) was.why.forEach((x) => console.log(x));
  }
}
if (process.argv.includes('--before')) process.exit(0);

let bad = 0;
const only = process.argv.includes('--only') ? new RegExp(process.argv[process.argv.indexOf('--only') + 1]) : /./;
for (const [id, name, from, to, want, test] of LIST.filter((x) => only.test(x[0]))) {
  const file = path.join(root, name);
  const src = fs.readFileSync(file, 'utf8');
  const n = src.split(from).length - 1;
  if (n !== 1) { console.log('ANCHOR ' + n + '  ' + id); bad++; continue; }
  if (process.argv.includes('--check')) continue;
  fs.writeFileSync(file, src.replace(from, () => to));
  let r;
  try { r = tests(test || S4); } finally { fs.writeFileSync(file, src); }
  const { total, red } = r;
  const hit = red.filter((x) => want.test(x));
  const ok = total > 0 && hit.length > 0;
  if (!ok) bad++;
  console.log((ok ? 'killed   ' : 'SURVIVED ') + id + '  [' + total + ' tests, ' + red.length + ' red] ' + red.map((x) => x.slice(0, 60)).join(' | ').slice(0, 420));
}
console.log('mutations ' + LIST.filter((x) => only.test(x[0])).length + ', not killed ' + bad);
process.exitCode = bad ? 1 : 0;
