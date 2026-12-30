'use strict';
// Spec 016 T002: the plugin hook's part of the script runner. Temporary HOME, config and state folder in every test.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const PLUGIN = path.join(__dirname, '..', 'assets', 'plugin');
const HOOK = path.join(PLUGIN, 'hooks', 'thrift.js');
const T = require(HOOK);
const S = require(path.join(PLUGIN, 'hooks', 'script_rule.js'));

const PLUGIN_NAME = JSON.parse(fs.readFileSync(path.join(PLUGIN, '.claude-plugin', 'plugin.json'), 'utf8')).name;
const AGENT = fs.readFileSync(path.join(PLUGIN, 'agents', 'cheaper-script-runner.md'), 'utf8');
const AGENT_NAME = (AGENT.match(/^name: (.+)$/m) || [])[1];
const LINE = S.rule(PLUGIN_NAME + ':' + AGENT_NAME);

const ENV_KEYS = ['HOME', 'CLAUDE_CONFIG_DIR', 'CHEAPER_HOOK_STATE', 'CLAUDE_PLUGIN_DATA', 'CHEAPER_FEATURES_FILE',
  'CHEAPER_SCRIPT_RUNNER', 'CHEAPER_LAYERS_DISABLE', 'CHEAPER_IDLE_ADVISOR', 'CHEAPER_POLICY_REFRESH',
  'CHEAPER_MEMORY_BUDGET', 'CHEAPER_BIN'];
const NOW = Date.parse('2026-12-29T12:00:00Z');

function sandbox(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'srh-'));
  const saved = {};
  for (const k of ENV_KEYS) { saved[k] = process.env[k]; delete process.env[k]; }
  Object.assign(process.env, { HOME: path.join(root, 'home'), CLAUDE_CONFIG_DIR: path.join(root, 'home', '.claude'),
    CHEAPER_HOOK_STATE: path.join(root, 'state'), CHEAPER_MEMORY_BUDGET: '100000000' });
  fs.mkdirSync(process.env.CLAUDE_CONFIG_DIR, { recursive: true });
  t.after(() => {
    for (const k of ENV_KEYS) { if (saved[k] === undefined) delete process.env[k]; else process.env[k] = saved[k]; }
    fs.rmSync(root, { recursive: true, force: true });
  });
  return root;
}

const start = (sid, source = 'startup') => T.handle({ hook_event_name: 'SessionStart', session_id: sid, source }, NOW);
const ask = (sid) => T.handle({ hook_event_name: 'UserPromptSubmit', session_id: sid }, NOW);
const count = (out, text) => out.split(text).length - 1;
const off = () => { process.env.CHEAPER_SCRIPT_RUNNER = 'off'; };
const on = () => { delete process.env.CHEAPER_SCRIPT_RUNNER; };

test('the line names the agent as the plugin lists it', () => {
  assert.equal(AGENT_NAME, 'cheaper-script-runner');
  assert.equal(PLUGIN_NAME, 'adaptive-model-router');
  assert.ok(LINE.includes('`adaptive-model-router:cheaper-script-runner`'));
});

test('the plugin\'s description says that a helper runs scripts by default and which switch stops it (FR-015)', () => {
  const { description } = JSON.parse(fs.readFileSync(path.join(PLUGIN, '.claude-plugin', 'plugin.json'), 'utf8'));
  assert.match(description, /By default a helper agent runs scripts/);
  assert.match(description, /script_runner switch turns that off/);
});

test('default: the line comes once at the start and never at the next prompt', (t) => {
  sandbox(t);
  assert.equal(count(start('a'), LINE), 1);
  for (let i = 0; i < 3; i++) assert.equal(count(ask('a'), LINE), 0);
});

test('resume, clear, compact and fork give it again', (t) => {
  sandbox(t);
  for (const source of ['resume', 'clear', 'compact', 'fork']) assert.equal(count(start('a', source), LINE), 1, source);
});

test('a first prompt with no start gives it once, and on in a running session gives it once', (t) => {
  sandbox(t);
  assert.equal(count(ask('fresh'), LINE), 1);
  assert.equal(count(ask('fresh'), LINE), 0);
  off();
  start('b');
  on();
  assert.equal(count(ask('b'), LINE), 1);
  assert.equal(count(ask('b'), LINE), 0);
});

test('off gives the withdrawal once, then nothing', (t) => {
  sandbox(t);
  start('a');
  off();
  assert.equal(count(ask('a'), S.OFF_LINE), 1);
  assert.equal(ask('a'), '');
});

test('told, off, then a resume or a compaction: the next prompt withdraws; after a clear nothing', (t) => {
  sandbox(t);
  for (const source of ['resume', 'compact', 'fork']) {
    on();
    start(source);
    off();
    assert.equal(count(start(source, source), LINE), 0);
    assert.equal(count(ask(source), S.OFF_LINE), 1, source);
  }
  on();
  start('c');
  off();
  start('c', 'clear');
  assert.equal(count(ask('c'), S.OFF_LINE), 0);
});

// Claude Code drops a start text that the resumed conversation already holds, so the line would not come back there.
test('withdrawn, switched on again and resumed: the next prompt gives the line and not the start', (t) => {
  sandbox(t);
  start('r');
  off();
  assert.equal(count(ask('r'), S.OFF_LINE), 1);
  on();
  const resumed = start('r', 'resume');
  assert.ok(resumed.includes('Adaptive Model Router'), 'non-vacuity: the policy is there');
  assert.equal(count(resumed, LINE), 0);
  assert.equal(count(ask('r'), LINE), 1);
  assert.equal(count(ask('r'), LINE), 0);
  assert.equal(count(start('r', 'resume'), LINE), 1, 'held: given as at every start');
});

test('a start inside an agent of the session gives the policy and no line, and the session is still told', (t) => {
  sandbox(t);
  off();
  start('a');
  on();
  const inside = T.handle({ hook_event_name: 'SessionStart', session_id: 'a', source: 'compact', agent_id: 'x1',
    agent_type: 'general-purpose' }, NOW);
  assert.ok(inside.includes('Adaptive Model Router'), 'non-vacuity: the policy is there');
  assert.equal(count(inside, '[Cheaper script runner]'), 0);
  assert.equal(count(ask('a'), LINE), 1);
});

test('no state folder, one that cannot be written, and no session id give the policy and no line', (t) => {
  const root = sandbox(t);
  const policyOnly = (out) => {
    assert.ok(out.includes('Adaptive Model Router'), 'non-vacuity: the policy is there');
    assert.equal(count(out, '[Cheaper script runner]'), 0);
  };
  delete process.env.CHEAPER_HOOK_STATE;
  policyOnly(start('a'));
  fs.writeFileSync(path.join(root, 'a-file'), 'x');
  process.env.CHEAPER_HOOK_STATE = path.join(root, 'a-file', 'sub');
  policyOnly(start('a'));
  policyOnly(ask('a')); // a first prompt gives the policy too, and the line only with a record
  process.env.CHEAPER_HOOK_STATE = path.join(root, 'state');
  policyOnly(T.handle({ hook_event_name: 'SessionStart', source: 'startup' }, NOW));
});

test('the withdrawal comes although its record cannot be written (FR-008a)', (t) => {
  const root = sandbox(t);
  start('w');
  const file = path.join(root, 'state', 'session-w.json');
  fs.mkdirSync(file + '.' + process.pid + '.tmp'); // the name of the hook's temporary file: no write, the old record stays
  off();
  for (let i = 0; i < 2; i++) assert.equal(count(ask('w'), S.OFF_LINE), 1, 'not recorded, so given again');
  assert.equal(JSON.parse(fs.readFileSync(file, 'utf8')).scriptTold, true);
});

// The same hook, run from a copy of the plugin whose shared file is changed by `change`.
function copyRun(root, name, change) {
  const dir = path.join(root, name);
  fs.cpSync(PLUGIN, dir, { recursive: true });
  change(path.join(dir, 'hooks', 'script_rule.js'));
  return (event, env) => {
    const r = spawnSync(process.execPath, [path.join(dir, 'hooks', 'thrift.js')], {
      input: JSON.stringify(event), env: { ...process.env, ...env }, encoding: 'utf8', timeout: 20000,
    });
    assert.equal(r.status, 0, r.stderr);
    return r.stdout;
  };
}

test('off from the start is byte for byte the hook without the feature; a missing or broken shared file keeps the rest', (t) => {
  const root = sandbox(t);
  const whole = copyRun(root, 'whole', () => {});
  const without = copyRun(root, 'without', (file) => fs.rmSync(file));
  const broken = copyRun(root, 'broken', (file) => fs.writeFileSync(file, "throw new Error('broken');\n"));
  let n = 0;
  for (const source of ['startup', 'resume', 'clear', 'compact', 'fork']) {
    const event = () => ({ hook_event_name: 'SessionStart', session_id: 'e' + (n++), source });
    const state = (name) => ({ CHEAPER_HOOK_STATE: path.join(root, 'state-' + name + '-' + source) });
    const offOut = whole(event(), { ...state('off'), CHEAPER_SCRIPT_RUNNER: 'off' });
    const gone = without(event(), state('gone'));
    assert.ok(gone.includes('Adaptive Model Router'), 'non-vacuity');
    assert.equal(offOut, gone, source);
    assert.equal(broken(event(), state('broken')), gone, source);
    assert.notEqual(whole(event(), state('on')), gone, 'non-vacuity: on differs');
  }
});

test('off: every prompt is byte for byte the hook without the feature (FR-009)', (t) => {
  const root = sandbox(t);
  const whole = copyRun(root, 'whole', () => {});
  const without = copyRun(root, 'without', (file) => fs.rmSync(file));
  // A start, three prompts of which the second is due for the reminder, and a first prompt with no start before it.
  const talk = (run, name, env) => [['SessionStart', 's'], ...Array(3).fill(['UserPromptSubmit', 's']), ['UserPromptSubmit', 'new']]
    .map(([event, sid]) => run({ hook_event_name: event, session_id: sid, source: 'clear' },
      { CHEAPER_HOOK_STATE: path.join(root, 'state-' + name), CHEAPER_POLICY_REFRESH: '2', ...env }));
  const gone = talk(without, 'gone');
  assert.deepEqual(gone.map((x) => (x.includes('Adaptive Model Router') ? 'policy' : x)),
    ['policy', '', T.REMINDER + '\n', '', 'policy'], 'non-vacuity');
  assert.deepEqual(talk(whole, 'off', { CHEAPER_SCRIPT_RUNNER: 'off' }), gone);
  assert.notDeepEqual(talk(whole, 'on'), gone, 'non-vacuity: on differs');
});

test('a Quality profile without a choice gives nothing', (t) => {
  const root = sandbox(t);
  const file = path.join(root, 'features.json');
  fs.writeFileSync(file, JSON.stringify({ version: 1, overrides: {}, profile: { id: 'quality', members: {} } }));
  process.env.CHEAPER_FEATURES_FILE = file;
  assert.equal(count(start('q'), '[Cheaper script runner]'), 0);
});
