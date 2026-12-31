'use strict';
// Spec 016 T001: the shared file of the script runner (text, switch reader, standalone hook) and the agent file.
// Every test uses a temporary home; nothing on this machine is read or written.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const { spawnSync } = require('child_process');

const PLUGIN = path.join(__dirname, '..', 'assets', 'plugin');
const HOOK = path.join(PLUGIN, 'hooks', 'script_rule.js');
const S = require(HOOK);
const P = require('../src/paths');
const AGENT = fs.readFileSync(path.join(PLUGIN, 'agents', 'cheaper-script-runner.md'), 'utf8');

function home(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'script-rule-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  return root;
}

const PLUGIN_RULE = S.rule('adaptive-model-router:' + S.AGENT_NAME);
const PLAIN_RULE = S.rule(S.AGENT_NAME);

test('the instruction is at most 800 characters and its two forms differ in the name only', () => {
  assert.ok(PLUGIN_RULE.length <= 800, String(PLUGIN_RULE.length));
  assert.ok(PLAIN_RULE.length <= 800 && PLAIN_RULE.length > 400, String(PLAIN_RULE.length));
  assert.equal(PLUGIN_RULE, PLAIN_RULE.replace('`' + S.AGENT_NAME + '`', '`adaptive-model-router:' + S.AGENT_NAME + '`'));
  assert.notEqual(PLUGIN_RULE, PLAIN_RULE);
  assert.ok(S.OFF_LINE.length <= 160, String(S.OFF_LINE.length));
});

test('the instruction says every clause of FR-004', () => {
  for (const clause of [
    /has to be run, or its output or log read, start the/,
    /exact commands, the folder/,
    /any rule the run must follow/,
    /do not also run or read them yourself/,
    /under about 8 KB/,
    /already on the cheapest tier/,
    /cannot start an agent/,
    /does not end by itself/,
    /instructions name another agent for this/,
    /On a failure, find and fix the cause here/,
    /already runs without a model/,
  ]) assert.match(PLAIN_RULE, clause);
});

test('no versioned model id in the shared file or the agent', () => {
  for (const [name, text] of [['hook', fs.readFileSync(HOOK, 'utf8')], ['agent', AGENT]]) {
    assert.ok(text.length > 500, name);
    assert.doesNotMatch(text, /claude-[a-z]+-\d|haiku-\d|sonnet-\d|opus-\d/, name);
  }
});

test('the agent: fields, tools, the condition and the body (FR-001 to FR-003)', () => {
  const front = AGENT.split(/^---$/m)[1];
  const field = (name) => (front.match(new RegExp('^' + name + ': (.*)$', 'm')) || [])[1];
  assert.equal(field('name'), S.AGENT_NAME);
  assert.equal(field('model'), 'haiku');
  assert.equal(field('effort'), 'low');
  assert.equal(field('omitClaudeMd'), 'true');
  assert.equal(field('tools'), 'Bash, Read');
  assert.match(field('description'), /only when Cheaper's script runner line is in this session or the user asks/);
  const body = AGENT.split(/^---$/m).slice(2).join('---');
  for (const word of ['PASS', 'FAIL', 'NOT RUN', 'UNKNOWN']) assert.ok(body.includes('`' + word + '`'), word);
  assert.match(body, /Never edit/);
  assert.match(body, /Never diagnose/);
  assert.match(body, /longer than one shell call/);
  assert.match(body, /Never report as passed something you did not read/);
});

test('the agent: whose exit code counts, where the log is, and a run that was cut short (FR-002)', (t) => {
  const body = AGENT.split(/^---$/m).slice(2).join('---').replace(/\s+/g, ' ');
  assert.match(body, /background option \(`run_in_background`\) and its longest time limit/);
  assert.match(body, /a log outside the repository/);
  assert.match(body, /add nothing to the command, no pipe, no redirect and no `; echo`/);
  assert.match(body, /If the tool has no such option, call the command directly: no error then means exit code 0, and a time-out is `UNKNOWN`/);
  assert.match(body, /The tool's own notice that the command ended counts too/);
  assert.match(body, /Do not answer before the end/);
  assert.match(body, /`PASS` only when the run reached its end, its exit code is 0 and its output reports no failure/);
  assert.match(body, /ends with `\[killed\]`, or that has neither an exit code nor a final summary of the whole run, is from a run that was cut short: `UNKNOWN`/);
  // The wait it gives, on logs as Claude Code 2.1.346 writes them.
  const wait = (body.match(/`until (grep [^`]* <log>); do sleep \d+; done; (tail [^`]* <log>)`/) || []).slice(1);
  assert.equal(wait.length, 2, 'the body gives a wait and the last lines');
  if (process.platform === 'win32') return;
  const log = path.join(home(t), 'run.log');
  const sh = (command) => spawnSync('/bin/sh', ['-c', command.replace('<log>', () => log)], { encoding: 'utf8', timeout: 20000 });
  for (const [text, ended] of [['', false], ['9 passed\n', false], ['a step that exited with code 1\n', false],
    ['9 passed\n\n[exited with code 0]\n', true], ['1 failed\n\n[exited with code 7]\n', true], ['5 passed\n\n[killed]\n', true]]) {
    fs.writeFileSync(log, text);
    assert.equal(sh(wait[0]).status === 0, ended, JSON.stringify(text));
    if (ended) assert.ok(sh(wait[1]).stdout.endsWith(text.slice(-10)), JSON.stringify(text));
  }
});

test('the agent: what it runs, what each answer holds and when it stops (FR-002, edge cases)', () => {
  const body = AGENT.split(/^---$/m).slice(2).join('---').replace(/\s+/g, ' ');
  assert.match(body, /Run exactly the commands you were given, in the folder you were given/);
  assert.match(body, /say that you read only a part/);
  for (const item of [/the exit code, when there is one/, /pass, fail and skip counts/, /the names of the failing tests or steps/,
    /the first error lines, as printed/, /the path of the log/]) assert.match(body, item);
  assert.match(body, /Never retry in a loop, and never try another way around a refused permission: say which command was refused and stop/);
});

test('the plugin description names the helper, that it runs by default and its switch (FR-015)', () => {
  const file = path.join(__dirname, '..', 'assets', 'plugin', '.claude-plugin', 'plugin.json');
  const { description } = JSON.parse(fs.readFileSync(file, 'utf8'));
  assert.match(description, /By default a helper agent runs scripts and reports the result; the script_runner switch turns that off/);
});

test('cheapest is tied to the price catalog (FR-005, FR-006)', () => {
  const catalog = require(path.join(__dirname, '..', 'assets', 'gateway', 'app', 'model_prices.json'));
  const cheap = catalog.representative.anthropic.cheap;
  assert.match(cheap, /haiku/);
  const routable = catalog.models.filter((m) => m.family === 'anthropic' && m.routingEligible === true);
  assert.ok(routable.length >= 3, 'non-vacuity: ' + routable.length);
  const rep = routable.find((m) => m.id === cheap);
  assert.ok(rep, 'the representative may be routed to');
  assert.equal(rep.tier, 'haiku');
  for (const m of routable) assert.ok(m.in >= rep.in && m.out >= rep.out, m.id);
});

const feature = (dir, doc, encoding = 'utf8') => {
  const file = path.join(dir, 'features.json');
  if (doc === null) return { CHEAPER_FEATURES_FILE: path.join(dir, 'none.json') };
  fs.writeFileSync(file, typeof doc === 'string' ? doc : JSON.stringify(doc), encoding);
  return { CHEAPER_FEATURES_FILE: file };
};
const stored = (extra, overrides = {}) => Object.assign({ version: 1, overrides }, extra);
const quality = (members) => ({ profile: { id: 'quality', members } });

/** [store, extra environment, expected]. The pytest twin (test_script_runner_feature.py) reads the same list. */
const CASES = require('./fixtures/script_runner_cases.json');

test('the switch, FR-007, over the shared case table', (t) => {
  const dir = home(t);
  assert.ok(CASES.length >= 20);
  assert.ok(CASES.some((c) => c.on) && CASES.some((c) => !c.on), 'both answers');
  for (const c of CASES) {
    const env = { ...feature(dir, c.store, c.encoding), ...c.env };
    assert.equal(S.isOn(env), c.on, c.name);
  }
});

test('step follows every row of the table in plan section 1', () => {
  const start = (source) => ({ hook_event_name: 'SessionStart', source });
  const prompt = { hook_event_name: 'UserPromptSubmit' };
  for (const source of ['startup', 'clear', undefined]) {
    assert.deepEqual(S.step(start(source), true, true), { give: 'rule', told: true });
    assert.deepEqual(S.step(start(source), true, false), { give: '', told: false });
  }
  for (const source of ['resume', 'compact', 'fork']) {
    for (const told of [true, undefined]) assert.deepEqual(S.step(start(source), told, true), { give: 'rule', told: true });
    for (const told of [true, false, undefined]) assert.deepEqual(S.step(start(source), told, false), { give: '', told });
  }
  assert.deepEqual(S.step(start('resume'), false, true), { give: '', told: false }, 'left to the next prompt');
  for (const source of ['compact', 'fork']) assert.deepEqual(S.step(start(source), false, true), { give: 'rule', told: true });
  for (const event of [start('startup'), start('resume'), start('compact'), prompt]) {
    for (const told of [true, false, undefined]) {
      for (const on of [true, false]) assert.deepEqual(S.step({ ...event, agent_id: 'x1' }, told, on), { give: '', told });
    }
  }
  assert.deepEqual(S.step(prompt, true, true), { give: '', told: true });
  assert.deepEqual(S.step(prompt, true, false), { give: 'off', told: false });
  for (const told of [false, undefined]) {
    assert.deepEqual(S.step(prompt, told, true), { give: 'rule', told: true });
    assert.equal(S.step(prompt, told, false).give, '');
  }
});

test('the plugin id is the one the installer registers', () => {
  assert.equal(S.PLUGIN_ID, P.PLUGIN_ID);
});

// Max review M12: the routing skill said "three agents ship" after this feature added a fourth, which it does not use.
test('the routing skill counts its three routing agents, and the script runner is the only other agent', () => {
  const agents = fs.readdirSync(path.join(PLUGIN, 'agents')).filter((f) => f.endsWith('.md')).sort();
  assert.deepEqual(agents.filter((f) => !f.startsWith('router-')), [S.AGENT_NAME + '.md']);
  assert.equal(agents.filter((f) => f.startsWith('router-')).length, 3);
  const skill = fs.readFileSync(path.join(PLUGIN, 'skills', 'adaptive-model-router', 'SKILL.md'), 'utf8');
  assert.match(skill, /Three ready-made routing agents ship in `agents\/`/);
  assert.doesNotMatch(skill, /ready-made agents/);
});

// ---------------------------------------------------------------- standalone, through a real process

function sandbox(t, { agent = true, plugin } = {}) {
  const root = home(t);
  const claude = path.join(root, '.claude');
  fs.mkdirSync(path.join(claude, 'agents'), { recursive: true });
  if (agent) fs.writeFileSync(path.join(claude, 'agents', S.AGENT_NAME + '.md'), AGENT);
  if (plugin !== undefined) {
    fs.writeFileSync(path.join(claude, 'settings.json'), JSON.stringify({ enabledPlugins: { [S.PLUGIN_ID]: plugin } }));
  }
  const state = path.join(root, '.cheaper', 'script-rule.json');
  const node = (args, input, env) => {
    const r = spawnSync(process.execPath, args, {
      input, env: { PATH: process.env.PATH, HOME: root, USERPROFILE: root, CLAUDE_CONFIG_DIR: claude, ...env },
      encoding: 'utf8', timeout: 20000,
    });
    assert.equal(r.status, 0, r.stderr);
    return r.stdout;
  };
  const run = (event, env = {}, raw) => {
    const printed = node([HOOK], raw !== undefined ? raw : JSON.stringify(event), env);
    if (!printed) return '';
    const out = JSON.parse(printed).hookSpecificOutput;
    assert.equal(out.hookEventName, event.hook_event_name);
    return out.additionalContext;
  };
  // The same with a record that can be read and not written: a folder has the name of the hook's temporary file.
  const unwritable = (event, env = {}) => node(['-e', `require('fs').mkdirSync(${JSON.stringify(state)} + '.' + process.pid + '.tmp');
    process.stdout.write(require(${JSON.stringify(HOOK)}).standalone(${JSON.stringify(event)}));`], '', env);
  return { root, claude, state, run, unwritable };
}

const start = (sid, source = 'startup') => ({ hook_event_name: 'SessionStart', session_id: sid, source });
const ask = (sid) => ({ hook_event_name: 'UserPromptSubmit', session_id: sid });
const OFF = { CHEAPER_SCRIPT_RUNNER: 'off' };

test('standalone: given once at start, not at prompts, withdrawn once, given again', (t) => {
  const s = sandbox(t);
  assert.equal(s.run(start('a')), PLAIN_RULE);
  assert.equal(s.run(ask('a')), '');
  assert.equal(s.run(ask('a'), OFF), S.OFF_LINE);
  assert.equal(s.run(ask('a'), OFF), '');
  assert.equal(s.run(ask('a')), PLAIN_RULE, 'turned on in a running session');
  assert.equal(s.run(ask('a')), '');
  assert.equal(s.run(start('b'), OFF), '');
});

test('standalone: a resume or a compaction after an off still gets the withdrawal, a clear does not', (t) => {
  const s = sandbox(t);
  for (const [sid, source] of [['r', 'resume'], ['c', 'compact']]) {
    s.run(start(sid));
    assert.equal(s.run(start(sid, source), OFF), '');
    assert.equal(s.run(ask(sid), OFF), S.OFF_LINE, source);
  }
  s.run(start('z'));
  s.run(start('z', 'clear'), OFF);
  assert.equal(s.run(ask('z'), OFF), '');
});

test('standalone: withdrawn, switched on again and resumed, the next prompt gives it and not the start', (t) => {
  const s = sandbox(t);
  s.run(start('r'));
  assert.equal(s.run(ask('r'), OFF), S.OFF_LINE);
  assert.equal(s.run(start('r', 'resume')), '');
  assert.equal(s.run(ask('r')), PLAIN_RULE);
  assert.equal(s.run(ask('r')), '');
  assert.equal(s.run(start('r', 'resume')), PLAIN_RULE, 'the session holds it: given as at every start');
});

test('standalone: a start inside an agent of the session gives nothing, and the session is still told', (t) => {
  const s = sandbox(t);
  s.run(start('m'), OFF);
  assert.equal(s.run({ ...start('m', 'compact'), agent_id: 'x1', agent_type: 'general-purpose' }), '');
  assert.equal(s.run(ask('m')), PLAIN_RULE);
  assert.equal(s.run({ ...start('n'), agent_type: 'reviewer' }), PLAIN_RULE, 'a session run as an agent has a type and no id');
});

test('standalone: no agent file, or the plugin enabled, gives nothing; a disabled or absent plugin does not', (t) => {
  assert.equal(sandbox(t, { agent: false }).run(start('a')), '');
  assert.equal(sandbox(t, { plugin: true }).run(start('a')), '');
  assert.equal(sandbox(t, { plugin: false }).run(start('a')), PLAIN_RULE);
  assert.equal(sandbox(t).run(start('a')), PLAIN_RULE);
});

test('standalone: bad input, no session id and a home that cannot be written give nothing', (t) => {
  const s = sandbox(t);
  assert.equal(s.run(start('a'), {}, '{not json'), '');
  assert.equal(s.run({ hook_event_name: 'SessionStart' }), '');
  assert.ok(!fs.existsSync(s.state));
  fs.writeFileSync(path.join(s.root, '.cheaper'), 'a file where the folder should be');
  const on = { CHEAPER_SCRIPT_RUNNER: 'on' }; // the features file cannot be read there, which alone reads as off
  assert.equal(S.isOn({ ...on, CHEAPER_FEATURES_FILE: path.join(s.root, '.cheaper', 'features.json') }), true);
  assert.equal(s.run(start('a'), on), '');
});

test('standalone: with a record that cannot be written the instruction is not given and the withdrawal is (FR-008a)', (t) => {
  const s = sandbox(t);
  assert.equal(s.run(start('w')), PLAIN_RULE);
  const before = fs.readFileSync(s.state, 'utf8');
  assert.equal(s.unwritable(start('n')), '');
  assert.equal(s.unwritable(ask('n')), '');
  assert.equal(s.unwritable(ask('w'), OFF), S.OFF_LINE);
  assert.equal(fs.readFileSync(s.state, 'utf8'), before, 'nothing was recorded');
  assert.equal(s.run(ask('w'), OFF), S.OFF_LINE, 'so it is given again');
  assert.equal(s.run(start('n')), PLAIN_RULE, 'non-vacuity: the same start with a record');
});

test('standalone: a damaged state counts as empty; newest 50 sessions, mode 0600, no session id stored', (t) => {
  const s = sandbox(t);
  fs.mkdirSync(path.dirname(s.state), { recursive: true });
  fs.writeFileSync(s.state, '{broken');
  assert.equal(s.run(start('secret-session-0')), PLAIN_RULE);
  for (let i = 1; i <= S.KEEP; i++) s.run(start('secret-session-' + i));
  const doc = JSON.parse(fs.readFileSync(s.state, 'utf8'));
  assert.equal(Object.keys(doc).length, S.KEEP);
  const digest = (sid) => crypto.createHash('sha256').update(sid).digest('hex');
  assert.ok(!(digest('secret-session-0') in doc), 'the oldest was dropped');
  assert.ok(digest('secret-session-' + S.KEEP) in doc);
  if (process.platform !== 'win32') assert.equal(fs.statSync(s.state).mode & 0o777, 0o600);
  assert.ok(!fs.readFileSync(s.state, 'utf8').includes('secret-session'));
});
