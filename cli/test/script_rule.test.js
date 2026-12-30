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

const feature = (dir, doc) => {
  const file = path.join(dir, 'features.json');
  if (doc === null) return { CHEAPER_FEATURES_FILE: path.join(dir, 'none.json') };
  fs.writeFileSync(file, typeof doc === 'string' ? doc : JSON.stringify(doc));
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
    const env = { ...feature(dir, c.store), ...c.env };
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
    assert.deepEqual(S.step(start(source), undefined, true), { give: 'rule', told: true });
    for (const told of [true, false, undefined]) assert.deepEqual(S.step(start(source), told, false), { give: '', told });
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
  const run = (event, env = {}, raw) => {
    const r = spawnSync(process.execPath, [HOOK], {
      input: raw !== undefined ? raw : JSON.stringify(event),
      env: { PATH: process.env.PATH, HOME: root, USERPROFILE: root, CLAUDE_CONFIG_DIR: claude, ...env },
      encoding: 'utf8', timeout: 20000,
    });
    assert.equal(r.status, 0, r.stderr);
    if (!r.stdout) return '';
    const out = JSON.parse(r.stdout).hookSpecificOutput;
    assert.equal(out.hookEventName, event.hook_event_name);
    return out.additionalContext;
  };
  return { root, claude, state, run };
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
  assert.equal(s.run(start('a')), '');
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
