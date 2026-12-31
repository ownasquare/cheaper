'use strict';
// The planted faults of tasks.md (T001, T002, T004) and one for each test that the max review added (M1 to M15 in
// max-checklist.md): each is put into the source, the named tests run, at least one must fail, and the source is
// restored. The same tests must pass first, without a fault. T005's three faults belong to pytest and are not here.
// Run from the root of a throwaway copy (heavy-run makes one). `--check` only checks the anchors.
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const RULE = 'cli/assets/plugin/hooks/script_rule.js';
const HOOK = 'cli/assets/plugin/hooks/thrift.js';
const AGENT = 'cli/assets/plugin/agents/cheaper-script-runner.md';
const PLUGIN = 'cli/assets/plugin/.claude-plugin/plugin.json';
const INSTALL = 'cli/src/install.js';
const shared = 'cli/test/script_rule.test.js';
const plugin = 'cli/test/script_rule_hook.test.js';
const install = 'cli/test/script_rule_install.test.js';
const handover = 'cli/test/block_handover.test.js';

// [name, file, [[from, to], ...], tests]
const LIST = [
  ['T001 the agent on another model', AGENT, [['model: haiku', 'model: sonnet']], [shared]],
  ['T001 a damaged features file reads as on', RULE, [["return fromEnv ?? (e.code === 'ENOENT');", 'return fromEnv ?? true;']], [shared]],
  ['T001 a resume with the switch off forgets that the session was told', RULE, [["|| event.source === 'clear';", "|| event.source === 'clear' || event.source === 'resume';"]], [shared, plugin]],
  ['T002 what was told is not recorded', HOOK, [['if (next.told !== undefined) s.scriptTold = next.told;', '']], [plugin]],
  ['T002 the record is reset on a resume', HOOK, [['  const script = scriptStep(ev, st);', "  if (ev.source === 'resume') delete st.scriptTold;\n  const script = scriptStep(ev, st);"]], [plugin]],
  ['T004 only the policy command counts as ours', INSTALL, [['[cheaperHookCmd(), ...HOOK_EVENT_NAMES.map(P.scriptRuleCmd)]', '[cheaperHookCmd()]']], [install]],
  ['M11 a shared entry goes whole', INSTALL, [['const hooks = e.hooks.filter((h) => !isCheaperHook(h));', 'const hooks = [];']], [install]],
  ['T004 no check for the enabled plugin', RULE, [['|| !sid || pluginEnabled(env)) return', '|| !sid) return']], [shared, install]],
  ['audit the helper may run more than it was given', AGENT, [['Run exactly the commands', 'Run the commands']], [shared]],
  ['audit the answer drops the failing names', AGENT, [['the names of the failing tests or steps', 'what failed']], [shared]],
  ['audit a refused permission does not stop the helper', AGENT, [['say which command was refused', 'say so']], [shared]],
  ['audit the description no longer names the switch', PLUGIN, [['the script_runner switch turns that off', 'a switch turns that off']], [shared]],
  ['M1 a pipe may hide the exit code', AGENT, [['no pipe, ', '']], [shared]],
  ['M1 a time-out of a direct call has no answer', AGENT, [[', and a time-out is `UNKNOWN`', '']], [shared]],
  ['M1 the wait ends at a line of the run itself', AGENT,[['"^\\[(exited|killed)"', '"(exited|killed)"']], [shared]],
  ['M2 PASS for a run that did not reach its end', AGENT, [['the run reached its end, ', '']], [shared]],
  ['M2 the wait never ends for a killed run', AGENT, [['(exited|killed)', '(exited)']], [shared]],
  ['M3 the log may go into the repository', AGENT, [[' outside the repository', '']], [shared]],
  ['M4 an event inside an agent counts as the session\'s', RULE, [["  if (event.agent_id) return { give: '', told };\n", '']], [shared, plugin]],
  ['M5 plain install: the instruction without its record', RULE, [["return wrote ? rule(AGENT_NAME) : '';", 'return rule(AGENT_NAME);']], [shared]],
  ['M6 plain install: no withdrawal without a record', RULE, [["return next.give === 'off' ? OFF_LINE : '';", "return next.give === 'off' && wrote ? OFF_LINE : '';"]], [shared]],
  ['M6 plugin prompt: the instruction without its record', HOOK, [["if (script.give !== 'rule' || wrote) context", 'context']], [plugin]],
  ['M6 plugin prompt: no withdrawal without a record', HOOK, [["if (script.give !== 'rule' || wrote) context", 'if (wrote) context']], [plugin]],
  ['M7 a stray separator at every prompt', HOOK, [['context = [context, script.text].filter(Boolean).join(', 'context = [context, script.text].join(']], [plugin]],
  ['M8 the hook is no default part', INSTALL, [["const DEFAULT_KEYS = ['skill', 'agents', 'hook', ", "const DEFAULT_KEYS = ['skill', 'agents', "]], [install]],
  ['M13 the plugin does not name the switch', PLUGIN, [['; the script_runner switch turns that off', '']], [plugin]],
  ['M14 a resume after a withdrawal gives it at the start', RULE, [["    if (on && told === false && event.source === 'resume') return { give: '', told };\n", '']], [shared, plugin]],
  ['M15 a damaged byte in the features file passes as a character', RULE, [['fatal: true', 'fatal: false']], [shared]],
  ['M16 a compaction inside an agent uses up the block rule', HOOK, [['  if (!ev.agent_id) st.handoverTold =', '  st.handoverTold =']], [handover]],
  ['M16 an agent is given the block rule', HOOK, [['!inAgent && switches().block_handover', 'switches().block_handover']], [handover]],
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
if (!check) {
  const clean = run([shared, plugin, install, handover]);
  console.log(`without a fault  [${clean.total} tests, ${clean.red.length} red] ${clean.red.join(' | ')}`);
  if (!clean.total || clean.red.length) { console.log('stopped: the tests must pass first'); process.exit(1); }
}
for (const [name, file, pairs, files] of LIST) {
  const src = fs.readFileSync(path.resolve(file), 'utf8');
  let next = src;
  let found = true;
  for (const [from, to] of pairs) {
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
console.log(`faults ${LIST.length}, ${check ? 'anchors missing' : 'not killed'} ${bad}`);
process.exitCode = bad ? 1 : 0;
