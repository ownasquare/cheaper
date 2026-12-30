'use strict';
// Spec 007 FR-019 (T030, T032): no text that a default install gives a model asks it to read, write or think less,
// to use a smaller model or to drop content. The same texts may ask for it once a person chooses.
// The list of forbidden requests is fixtures/asks_for_less.json. Scanned: what a model is given unasked (the
// policy, the reminder, the summary instructions, the descriptions that make a skill or agent start by itself,
// the plugin's description and the block written into other tools' instruction files). Skill and agent bodies
// are read only when one is started, and are not scanned.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

const PLUGIN = path.join(__dirname, '..', 'assets', 'plugin');
const LIST = require('./fixtures/asks_for_less.json');
const PATTERNS = LIST.patterns.map((p) => ({ id: p.id, re: new RegExp(p.match, 'i'), example: p.example }));
const HOOK = require(path.join(PLUGIN, 'hooks', 'thrift.js'));
const ST = require('../src/stop_trippin');
const TAGLINE = require('../src/tagline_install');

const read = (...p) => fs.readFileSync(path.join(PLUGIN, ...p), 'utf8');
const asks = (text) => PATTERNS.filter((p) => p.re.test(text)).map((p) => p.id);

function description(text) {
  const front = text.split(/^---$/m)[1] || '';
  const m = front.match(/^description:[\s\S]*?(?=\n[a-z_]+:|$(?![\s\S]))/m);
  return m ? m[0] : '';
}

function withEnv(env, fn) {
  const saved = {};
  for (const k of Object.keys(env)) {
    saved[k] = process.env[k];
    if (env[k] === undefined) delete process.env[k]; else process.env[k] = env[k];
  }
  try { return fn(); } finally {
    for (const k of Object.keys(env)) { if (saved[k] === undefined) delete process.env[k]; else process.env[k] = saved[k]; }
  }
}

const preCompact = () => HOOK.handle({ hook_event_name: 'PreCompact', trigger: 'auto', custom_instructions: null });

const SCRIPT = require(path.join(PLUGIN, 'hooks', 'script_rule.js'));

// The one named exception to FR-019 (owner, 2026-12-29, spec 016 FR-014): this text, this pattern, nothing else.
const SCRIPT_TEXTS = {
  'script rule, plugin': SCRIPT.rule('adaptive-model-router:' + SCRIPT.AGENT_NAME),
  'script rule, plain install': SCRIPT.rule(SCRIPT.AGENT_NAME),
};
const EXCEPTIONS = Object.fromEntries(Object.keys(SCRIPT_TEXTS).map((name) => [name, ['smaller_model']]));
const unexpected = (name, text) => asks(text).filter((id) => !(EXCEPTIONS[name] || []).includes(id));

function defaultTexts(home) {
  const out = {
    ...SCRIPT_TEXTS,
    'script withdrawal': SCRIPT.OFF_LINE,
    'policy': read('hooks', 'context', 'router-policy.md'),
    'reminder': HOOK.REMINDER,
    'thread rule': HOOK.THREAD_RULE,
    'pre-compact': withEnv({ CHEAPER_COMPACT_GUIDE: undefined }, preCompact),
    'plugin.json description': JSON.parse(read('.claude-plugin', 'plugin.json')).description,
  };
  for (const s of fs.readdirSync(path.join(PLUGIN, 'skills'))) out['skill ' + s] = description(read('skills', s, 'SKILL.md'));
  for (const a of fs.readdirSync(path.join(PLUGIN, 'agents'))) out['agent ' + a] = description(read('agents', a));
  ST.apply(['--all-harnesses'], home);
  for (const t of ST.targets(home)) out['rules ' + t.key] = fs.readFileSync(t.file, 'utf8');
  for (const t of TAGLINE.TARGETS) out['savings line ' + t.key] = TAGLINE.mdBlock(t.key) + TAGLINE.mdcFile(t.key);
  assert.ok(TAGLINE.TARGETS.length > 0);
  return out;
}

const tempHome = (t) => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'loss-text-'));
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  return home;
};

test('every listed request is one the list can catch, and the texts shipped before are caught', () => {
  assert.ok(PATTERNS.length >= 8);
  for (const p of PATTERNS) assert.match(p.example, p.re, p.id);
  const old = Object.entries(LIST.shipped_before);
  assert.ok(old.length >= 4);
  for (const [name, text] of old) assert.ok(asks(text).length, name + ' is not caught');
  assert.ok(asks(ST.thriftBody()).length >= 5, 'the thrift section is what the list is about');
});

test('no default text asks a model for less', (t) => {
  const texts = defaultTexts(tempHome(t));
  assert.equal(texts['pre-compact'], '', 'the summary instructions are sent only when chosen');
  const names = Object.keys(texts);
  assert.ok(names.length >= 3 + 2 + 3 + 8, names.join(', '));
  for (const [name, text] of Object.entries(texts)) {
    if (name !== 'pre-compact') assert.ok(text.length > 60, name + ' was not read');
    assert.deepEqual(unexpected(name, text), [], name);
  }
});

test('the script runner line is the one named exception, for smaller_model only (spec 016 FR-014)', (t) => {
  const texts = defaultTexts(tempHome(t));
  for (const name of Object.keys(SCRIPT_TEXTS)) {
    assert.deepEqual(asks(texts[name]), ['smaller_model'], name + ' must ask for that and nothing else');
    assert.deepEqual(unexpected(name, texts[name]), []);
  }
  assert.ok(Object.keys(EXCEPTIONS).length === 2);
  assert.deepEqual(asks(texts['agent cheaper-script-runner.md']), [], 'the description gets no exception');
  assert.ok(texts['agent cheaper-script-runner.md'].length > 60, 'the description was read');
  assert.deepEqual(asks(SCRIPT.OFF_LINE), []);
  // The same sentence anywhere else still fails.
  const sentence = SCRIPT.rule(SCRIPT.AGENT_NAME);
  for (const name of ['policy', 'thread rule', 'agent router-triage.md']) {
    assert.deepEqual(unexpected(name, texts[name] + '\n' + sentence), ['smaller_model'], name);
  }
});

test('a planted sentence fails', (t) => {
  const texts = defaultTexts(tempHome(t));
  assert.ok(asks(texts.policy + '\nAnswer in the fewest words.').includes('fewest_words'));
});

test('the plan gate text asks for nothing on the list, and a default install does not send it (spec 011 FR-016)', (t) => {
  const codes = ['missing_file', 'criterion_not_measurable', 'requirement_uncovered', 'story_without_scenario',
    'task_no_file', 'task_no_test', 'open_clarification'];
  const findings = Array.from({ length: 60 }, (_, i) => ({ code: codes[i % codes.length], id: 'FR-' + i }));
  const { text } = HOOK.gateText('011-spend-notices', 0.5, 0.8, findings);
  assert.ok(text.length > 500, 'the longest text was built');
  assert.deepEqual(asks(text), []);
  const home = tempHome(t);
  const out = withEnv({ HOME: home, CLAUDE_CONFIG_DIR: path.join(home, '.claude'), CHEAPER_HOOK_STATE: path.join(home, 'state'),
    CHEAPER_FEATURES_FILE: undefined, CHEAPER_PLAN_GATE: undefined }, () => HOOK.handle({
    hook_event_name: 'UserPromptSubmit', session_id: 'default', cwd: home, prompt: '/speckit-analyze' }));
  assert.ok(out.includes('Adaptive Model Router'), 'non-vacuity: the hook ran');
  assert.ok(!/plan[ -]score|score the plan/i.test(out));
});

test('the rule diet line asks for nothing on the list (spec 013 FR-018)', (t) => {
  const home = tempHome(t);
  fs.mkdirSync(path.join(home, '.cheaper'), { recursive: true });
  const project = path.join(home, 'shop');
  fs.mkdirSync(project);
  fs.writeFileSync(path.join(home, '.cheaper', 'rule-diet.json'),
    JSON.stringify({ projects: { [project]: { applied: { names: ['billing-steps'], paths: [] } } } }));
  const line = withEnv({ HOME: home }, () => HOOK.ruleLine(project));
  assert.ok(line.includes('billing-steps'), 'non-vacuity');
  assert.deepEqual(asks(line), []);
});

test('the MCP diet line asks for one command and nothing on the list (spec 015 FR-013)', (t) => {
  const home = tempHome(t);
  fs.mkdirSync(path.join(home, '.cheaper'), { recursive: true });
  const project = path.join(home, 'shop');
  fs.mkdirSync(project);
  fs.writeFileSync(path.join(home, '.cheaper', 'mcp-diet.json'),
    JSON.stringify({ projects: { [project]: { applied: { entries: [{ name: 'tide-tables' }] } } } }));
  const line = withEnv({ HOME: home }, () => HOOK.mcpLine(project));
  assert.ok(line.includes('tide-tables'), 'non-vacuity');
  assert.deepEqual(asks(line), []);
});

test('the policy keeps the escalation of risky work and the savings line word for word', () => {
  const lines = read('hooks', 'context', 'router-policy.md').split('\n');
  const line = (start) => lines.find((l) => l.startsWith(start)) || '';
  assert.match(line('AUTO-ESCALATE'), /^AUTO-ESCALATE categories go straight to a stronger-model subagent .*pay it every time\.$/);
  assert.match(line('A partial answer'), /escalate instead\./);
  assert.match(line('Correctness outranks cost'), /spend the money\.$/);
  assert.match(line('End every completed reply'), /with the Cheaper\.app savings line\..*never invent one\./);
  assert.match(lines.join('\n'), /in parallel in one turn\. Never poll/);
});

test('each less-saving text still works when a person chooses it', (t) => {
  const home = tempHome(t);
  assert.match(withEnv({ CHEAPER_COMPACT_GUIDE: '1' }, preCompact), /Keep: the task[\s\S]*Drop: raw tool output/);
  ST.apply(['--all-harnesses', '--thrift'], home);
  for (const target of ST.targets(home)) {
    const text = fs.readFileSync(target.file, 'utf8');
    if (target.key === 'claude') assert.ok(!text.includes('Spend fewer tokens'), 'Claude gets it from the skill');
    else assert.ok(text.includes(ST.thriftBody()), target.key);
  }
  assert.match(read('skills', 'token-thrift', 'SKILL.md'), /^description: Use only when the user asks/m);
});

test('the rule compaction texts ask for nothing on the list, and a default install sends none (spec 014)', (t) => {
  const GUARD = require(path.join(PLUGIN, 'hooks', 'rule_guard.js'));
  const WORK = require('../src/rule_work');
  const home = tempHome(t);
  const claude = path.join(home, '.claude');
  const rules = path.join(claude, 'rules');
  fs.mkdirSync(rules, { recursive: true });
  const source = path.join(rules, 'billing-steps.md');
  fs.writeFileSync(source, '# billing-steps\n\n- Send the invoice on day 3.\n');
  const env = { CHEAPER_FEATURES_FILE: path.join(home, 'features.json') };
  assert.equal(GUARD.run({ configDir: claude, env }).line, '', 'a default install has no set and says nothing');
  const made = WORK.prepare({ root: path.join(home, 'work'), configDir: claude, projectDir: home, sourcePath: source });
  assert.ok(made.ok, made.reason);
  const header = fs.readFileSync(path.join(made.dir, 'copy.md'), 'utf8').split('\n')[0];
  assert.match(header, /billing-steps\.md/);
  // A record whose hook entry is gone and whose source changed: the line with its parts.
  const root = path.join(claude, 'cheaper-rules');
  fs.mkdirSync(root);
  fs.writeFileSync(path.join(root, 'manifest.json'), JSON.stringify({ version: 1, epoch: 1,
    settings: { file: path.join(claude, 'settings.json'), paths: [source], hook: 'node guard.js' },
    sources: { 'rules/billing-steps': { path: source, sha: 'old', copySha: 'old' } } }));
  const line = GUARD.run({ configDir: claude, env: { ...env, CHEAPER_RULE_COMPACT: '1' } }).line;
  assert.match(line, /removed by hand/);
  assert.deepEqual(asks(header), []);
  assert.deepEqual(asks(line), []);
});
