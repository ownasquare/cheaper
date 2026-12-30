'use strict';
// Behaviour of cli/assets/plugin/hooks/thrift.js, the token-thrift hooks. Each test
// runs against a throwaway HOME, CLAUDE_CONFIG_DIR and state directory, so nothing
// on the machine running the suite is read or written.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const HOOK = path.join(__dirname, '..', 'assets', 'plugin', 'hooks', 'thrift.js');
const POLICY = fs.readFileSync(path.join(__dirname, '..', 'assets', 'plugin', 'hooks', 'context', 'router-policy.md'), 'utf8');
const T = require(HOOK);
const SCRIPT = require('../assets/plugin/hooks/script_rule');
const SCRIPT_LINE = SCRIPT.rule('adaptive-model-router:' + SCRIPT.AGENT_NAME);
// The idle-thread advisor and the script runner are on by default.
const STARTED = POLICY + '\n' + T.THREAD_RULE + '\n' + SCRIPT_LINE;

const ENV_KEYS = ['HOME', 'CLAUDE_CONFIG_DIR', 'CHEAPER_HOOK_STATE', 'CLAUDE_PLUGIN_DATA', 'CHEAPER_POLICY_REFRESH',
  'CHEAPER_COMPACT_AT', 'CHEAPER_STALE_MINUTES', 'CHEAPER_MAX_TOOL_CALLS', 'CHEAPER_SESSION_TOKEN_CAP',
  'CHEAPER_TOOL_OUTPUT_CAP', 'CHEAPER_MEMORY_BUDGET', 'CHEAPER_COMPACT_GUIDE',
  'CHEAPER_IDLE_ADVISOR', 'CHEAPER_FEATURES_FILE', 'CHEAPER_RULE_DIET', 'CHEAPER_LAYERS_DISABLE', 'CHEAPER_BIN',
  'CHEAPER_SCRIPT_RUNNER'];

function sandbox(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'thrift-'));
  const saved = {};
  for (const k of ENV_KEYS) { saved[k] = process.env[k]; delete process.env[k]; }
  process.env.HOME = path.join(root, 'home');
  process.env.CLAUDE_CONFIG_DIR = path.join(root, 'home', '.claude');
  process.env.CHEAPER_HOOK_STATE = path.join(root, 'state');
  fs.mkdirSync(process.env.CLAUDE_CONFIG_DIR, { recursive: true });
  t.after(() => {
    for (const k of ENV_KEYS) { if (saved[k] === undefined) delete process.env[k]; else process.env[k] = saved[k]; }
    fs.rmSync(root, { recursive: true, force: true });
  });
  return root;
}

const NOW = Date.parse('2026-12-15T12:00:00Z');

function transcript(root, entries) {
  const f = path.join(root, 'transcript-' + Math.random().toString(36).slice(2) + '.jsonl');
  fs.writeFileSync(f, entries.map((e) => JSON.stringify(e)).join('\n') + '\n');
  return f;
}

const usage = (context, at, output = 100) => ({
  type: 'assistant', timestamp: new Date(at).toISOString(),
  message: { role: 'assistant', usage: { input_tokens: 10, cache_read_input_tokens: context - 10, cache_creation_input_tokens: 0, output_tokens: output } },
});

const prompt = (sid, extra) => Object.assign({ hook_event_name: 'UserPromptSubmit', session_id: sid, cwd: os.tmpdir() }, extra);
const parse = (out) => { try { return JSON.parse(out); } catch { return null; } };

// ---------------------------------------------------------------- policy debounce

test('SessionStart injects the policy as plain context', (t) => {
  sandbox(t);
  const out = T.handle({ hook_event_name: 'SessionStart', session_id: 's1', source: 'resume' }, NOW);
  assert.ok(POLICY.length > 1000, 'non-vacuity: the policy exists');
  assert.equal(out, STARTED);
});

test('per-prompt policy bytes: 0 on most prompts, a <300-byte reminder every 25 (backlog B2)', (t) => {
  sandbox(t);
  T.handle({ hook_event_name: 'SessionStart', session_id: 's2', source: 'resume' }, NOW);
  let bytes = 0;
  let reminders = 0;
  for (let i = 1; i <= 50; i++) {
    const out = T.handle(prompt('s2'), NOW);
    assert.ok(!out.includes('Adaptive Model Router'), 'the full policy is never re-sent per prompt');
    if (out) { reminders += 1; assert.equal(out, T.REMINDER); }
    bytes += Buffer.byteLength(out);
  }
  assert.equal(reminders, 2, 'prompts 25 and 50 only');
  assert.ok(Buffer.byteLength(T.REMINDER) < 300, 'reminder ' + Buffer.byteLength(T.REMINDER) + ' bytes');
  const before = 50 * Buffer.byteLength(POLICY);
  assert.ok(bytes * 100 < before, `50 prompts: ${bytes} bytes now vs ${before} before`);
});

test('a prompt with no recorded session start injects the policy at once', (t) => {
  sandbox(t);
  assert.ok(T.handle(prompt('mid-session-enable'), NOW).includes('Adaptive Model Router'));
  assert.ok(!T.handle(prompt('mid-session-enable'), NOW).includes('Adaptive Model Router'), 'then debounced');
});

test('CHEAPER_POLICY_REFRESH=1 restores the old every-prompt behaviour', (t) => {
  sandbox(t);
  process.env.CHEAPER_POLICY_REFRESH = '1';
  T.handle({ hook_event_name: 'SessionStart', session_id: 's3', source: 'resume' }, NOW);
  for (let i = 0; i < 3; i++) assert.ok(T.handle(prompt('s3'), NOW).includes('Adaptive Model Router'));
});

// ---------------------------------------------------------------- nudges and caps

test('a context past the threshold gets one zero-token /compact nudge per band', (t) => {
  const root = sandbox(t);
  const f = transcript(root, [usage(130000, NOW - 60000)]);
  const first = parse(T.handle(prompt('c1', { transcript_path: f }), NOW));
  assert.ok(first && /\/compact/.test(first.systemMessage), JSON.stringify(first));
  assert.match(first.systemMessage, /~130k tokens/);
  assert.match(first.systemMessage, /can no longer see the file contents and tool output/, 'the hint says what is lost');
  assert.equal(T.handle(prompt('c1', { transcript_path: f }), NOW), '', 'not repeated in the same band');
  fs.appendFileSync(f, JSON.stringify(usage(190000, NOW - 30000)) + '\n');
  const again = parse(T.handle(prompt('c1', { transcript_path: f }), NOW));
  assert.ok(again && /~190k/.test(again.systemMessage), 'next band nudges again');
});

test('below the threshold there is no nudge', (t) => {
  const root = sandbox(t);
  const f = transcript(root, [usage(20000, NOW - 60000)]);
  T.handle({ hook_event_name: 'SessionStart', session_id: 'c2', source: 'resume' }, NOW);
  assert.equal(T.handle(prompt('c2', { transcript_path: f }), NOW), '');
});

test('a session idle past the cache lifetime gets one fresh-session nudge', (t) => {
  const root = sandbox(t);
  const f = transcript(root, [usage(50000, NOW - 2 * 3600 * 1000)]);
  T.handle({ hook_event_name: 'SessionStart', session_id: 'i1', source: 'resume' }, NOW);
  const out = parse(T.handle(prompt('i1', { transcript_path: f }), NOW));
  assert.ok(out && /fresh session/.test(out.systemMessage), JSON.stringify(out));
  assert.match(out.systemMessage, /no longer sees the file contents and tool output/);
  assert.equal(T.handle(prompt('i1', { transcript_path: f }), NOW + 1000), '', 'once per idle gap');
});

const store = (root, doc) => {
  const file = path.join(root, 'features.json');
  fs.writeFileSync(file, typeof doc === 'string' ? doc : JSON.stringify(doc));
  process.env.CHEAPER_FEATURES_FILE = file;
};
const idleFor = (minutes, creation) => {
  const e = usage(50000, NOW - minutes * 60000);
  if (creation) e.message.usage.cache_creation = creation;
  return e;
};

test('the idle notice follows the cache lifetime the transcript reports', (t) => {
  const root = sandbox(t);
  const run = (sid, line) => T.handle(prompt(sid, { transcript_path: transcript(root, [line]) }), NOW);
  T.handle({ hook_event_name: 'SessionStart', session_id: 't5', source: 'startup' }, NOW);
  assert.match(run('t5', idleFor(10, { ephemeral_5m_input_tokens: 900 })), /1\.25x the input rate/);
  T.handle({ hook_event_name: 'SessionStart', session_id: 't60', source: 'startup' }, NOW);
  assert.equal(run('t60', idleFor(10, { ephemeral_1h_input_tokens: 900 })), '', '10 min is inside a 1 h cache');
});

test('resuming an expired session warns before anything is typed, once', (t) => {
  const root = sandbox(t);
  const f = transcript(root, [idleFor(90, { ephemeral_1h_input_tokens: 900 })]);
  const out = parse(T.handle({ hook_event_name: 'SessionStart', session_id: 'r1', source: 'resume', transcript_path: f }, NOW));
  assert.match(out.systemMessage, /re-bills ~50k/);
  const again = parse(T.handle(prompt('r1', { transcript_path: f }), NOW));
  assert.match(again.systemMessage, /sat idle/, 'repeated at the first prompt, in case resume shows nothing');
  assert.equal(T.handle(prompt('r1', { transcript_path: f }), NOW + 1000), '', 'then once per idle gap');
});

test('the advisor switch: on by default, the stored choice wins, an unreadable store is off', (t) => {
  const root = sandbox(t);
  assert.equal(T.advisorOn(), true, 'no store');
  process.env.CHEAPER_IDLE_ADVISOR = 'off';
  assert.equal(T.advisorOn(), false);
  store(root, { version: 1, overrides: { idle_thread_advisor: 'on' } });
  assert.equal(T.advisorOn(), true, 'override beats the environment');
  delete process.env.CHEAPER_IDLE_ADVISOR;
  store(root, { version: 1, overrides: {}, profile: { id: 'quality', members: {} } });
  assert.equal(T.advisorOn(), false, 'Quality holds it off');
  store(root, '{not json');
  assert.equal(T.advisorOn(), false);
  store(root, { version: 1, overrides: { idle_thread_advisor: 'off' } });
  const f = transcript(root, [idleFor(120)]);
  const start = parse(T.handle({ hook_event_name: 'SessionStart', session_id: 'o1', source: 'resume', transcript_path: f }, NOW));
  assert.doesNotMatch(JSON.stringify(start), /Cheaper threads|sat idle/);
  assert.equal(T.handle(prompt('o1', { transcript_path: f }), NOW), '');
});

test('the session token cap is off by default and blocks the prompt when set', (t) => {
  const root = sandbox(t);
  const f = transcript(root, [usage(5000, NOW - 1000, 2000)]);
  T.handle({ hook_event_name: 'SessionStart', session_id: 'k1', source: 'resume' }, NOW);
  assert.equal(T.handle(prompt('k1', { transcript_path: f }), NOW), '', 'no cap by default');
  process.env.CHEAPER_SESSION_TOKEN_CAP = '1000';
  T.handle({ hook_event_name: 'SessionStart', session_id: 'k2', source: 'resume' }, NOW);
  const out = parse(T.handle(prompt('k2', { transcript_path: f }), NOW));
  assert.equal(out && out.decision, 'block');
  assert.match(out.reason, /CHEAPER_SESSION_TOKEN_CAP/);
});

test('the transcript is read incrementally: totals accumulate, lines are not double-counted', (t) => {
  const root = sandbox(t);
  const f = transcript(root, [usage(1000, NOW, 100)]);
  const a = T.scanTranscript(f, {});
  fs.appendFileSync(f, JSON.stringify(usage(2000, NOW, 100)) + '\n');
  const b = T.scanTranscript(f, a);
  assert.equal(b.context, 2000);
  assert.equal(b.total, a.total + 10 + Math.round(1990 / 10) + 100);
  assert.deepEqual(T.scanTranscript(f, b).total, b.total, 'no new bytes, no change');
});

test('the tool-call cap is OFF by default: 1000 calls are never denied', (t) => {
  sandbox(t);
  for (let i = 0; i < 1000; i++) assert.equal(T.handle({ hook_event_name: 'PreToolUse', session_id: 'd1', tool_name: 'Bash' }, NOW), '');
});

test('the tool-call cap denies past the limit and resets on the next prompt (opt-in)', (t) => {
  sandbox(t);
  process.env.CHEAPER_MAX_TOOL_CALLS = '3';
  const call = () => T.handle({ hook_event_name: 'PreToolUse', session_id: 'p1', tool_name: 'Bash' }, NOW);
  for (let i = 0; i < 3; i++) assert.equal(call(), '');
  const denied = parse(call());
  assert.equal(denied.hookSpecificOutput.permissionDecision, 'deny');
  assert.match(denied.hookSpecificOutput.permissionDecisionReason, /CHEAPER_MAX_TOOL_CALLS/);
  T.handle(prompt('p1'), NOW);
  assert.equal(call(), '', 'a new user prompt resets the count');
  process.env.CHEAPER_MAX_TOOL_CALLS = '0';
  for (let i = 0; i < 10; i++) assert.equal(call(), '', '0 disables the cap');
});

// ---------------------------------------------------------------- output cap

test('the output cap is OFF by default: nothing is rewritten however large', (t) => {
  sandbox(t);
  const big = 'x'.repeat(200000);
  assert.equal(T.handle({ hook_event_name: 'PostToolUse', tool_name: 'Bash', tool_response: { stdout: big } }, NOW), '');
  assert.equal(T.handle({ hook_event_name: 'PostToolUse', tool_name: 'mcp__docs__fetch', tool_response: big }, NOW), '');
});

test('oversized Bash stdout is cut in the middle with a "more available" marker (opt-in)', (t) => {
  sandbox(t);
  process.env.CHEAPER_TOOL_OUTPUT_CAP = '12000';
  const lines = Array.from({ length: 5000 }, (_, i) => 'line ' + i).join('\n');
  const r = { stdout: lines + '\nFATAL: the real error', stderr: 'warn', interrupted: false };
  const out = parse(T.handle({ hook_event_name: 'PostToolUse', tool_name: 'Bash', tool_response: r }, NOW));
  const next = out.hookSpecificOutput.updatedToolOutput;
  assert.ok(next.stdout.startsWith('line 0\n'), 'keeps the head');
  assert.ok(next.stdout.endsWith('FATAL: the real error'), 'keeps the tail, where errors land');
  assert.match(next.stdout, /more available/);
  assert.ok(next.stdout.length < 12000 + 300 && next.stdout.length < r.stdout.length / 3);
  assert.equal(next.stderr, 'warn', 'other fields are passed through');
  assert.equal(T.handle({ hook_event_name: 'PostToolUse', tool_name: 'Bash', tool_response: { stdout: 'ok' } }, NOW), '');
});

test('oversized MCP text blocks are capped; other tools are untouched (opt-in)', (t) => {
  sandbox(t);
  process.env.CHEAPER_TOOL_OUTPUT_CAP = '12000';
  const big = 'x'.repeat(40000);
  const out = parse(T.handle({ hook_event_name: 'PostToolUse', tool_name: 'mcp__docs__fetch',
    tool_response: [{ type: 'text', text: big }, { type: 'image', data: 'abc' }] }, NOW));
  const next = out.hookSpecificOutput.updatedMCPToolOutput;
  assert.ok(next[0].text.length < 13000 && /more available/.test(next[0].text));
  assert.deepEqual(next[1], { type: 'image', data: 'abc' });
  assert.equal(T.handle({ hook_event_name: 'PostToolUse', tool_name: 'Read', tool_response: { content: big } }, NOW), '');
  process.env.CHEAPER_TOOL_OUTPUT_CAP = '0';
  assert.equal(T.handle({ hook_event_name: 'PostToolUse', tool_name: 'mcp__docs__fetch', tool_response: big }, NOW), '', '0 disables');
});

// ---------------------------------------------------------------- compaction

test('PreCompact supplies the guide only when chosen, and never over the user\'s own instructions', (t) => {
  sandbox(t);
  const auto = { hook_event_name: 'PreCompact', trigger: 'auto', custom_instructions: null };
  assert.equal(T.handle(auto, NOW), '', 'off by default: the guide drops file contents and tool output');
  process.env.CHEAPER_COMPACT_GUIDE = '1';
  assert.match(T.handle(auto, NOW), /Keep: the task/);
  assert.equal(T.handle({ hook_event_name: 'PreCompact', trigger: 'manual', custom_instructions: 'focus on tests' }, NOW), '');
});

// ---------------------------------------------------------------- daily audit

test('the audit flags oversized always-loaded memory, once a day', (t) => {
  sandbox(t);
  process.env.CHEAPER_MEMORY_BUDGET = '100';
  const rules = path.join(process.env.CLAUDE_CONFIG_DIR, 'rules');
  fs.mkdirSync(rules, { recursive: true });
  fs.writeFileSync(path.join(rules, 'huge.md'), 'rule text '.repeat(400));
  fs.writeFileSync(path.join(rules, 'scoped.md'), '---\npaths: ["src/**"]\n---\n' + 'x'.repeat(100000));
  const out = parse(T.handle({ hook_event_name: 'SessionStart', session_id: 'a1', source: 'startup', cwd: os.tmpdir() }, NOW));
  assert.ok(out && /Always-loaded instructions/.test(out.systemMessage), JSON.stringify(out));
  assert.match(out.systemMessage, /huge\.md/);
  assert.match(out.systemMessage, /does not see that text until/);
  assert.ok(!/scoped\.md/.test(out.systemMessage), 'path-scoped rules load on demand and are not counted');
  assert.equal(out.hookSpecificOutput.additionalContext, STARTED, 'the policy still reaches the model');
  assert.equal(T.handle({ hook_event_name: 'SessionStart', session_id: 'a2', source: 'startup', cwd: os.tmpdir() }, NOW + 3600000),
    STARTED, 'second session the same day: no audit');
});

test('the audit names unused MCP servers by key and never prints a config value', (t) => {
  sandbox(t);
  const SECRET = 'not-a-real-token-7f3a';
  fs.writeFileSync(path.join(process.env.HOME, '.claude.json'), JSON.stringify({
    mcpServers: { used: { env: { API_TOKEN: SECRET } }, idle: { env: { API_TOKEN: SECRET } } },
  }));
  const proj = path.join(process.env.CLAUDE_CONFIG_DIR, 'projects', 'p');
  fs.mkdirSync(proj, { recursive: true });
  for (let i = 0; i < 6; i++) {
    const f = path.join(proj, 's' + i + '.jsonl');
    fs.writeFileSync(f, i === 0 ? '{"name":"mcp__used__search"}\n' : '{"x":1}\n');
    const when = (Date.now() - i * 86400000) / 1000;
    fs.utimesSync(f, when, when);
  }
  const out = parse(T.handle({ hook_event_name: 'SessionStart', session_id: 'u1', source: 'startup', cwd: os.tmpdir() }, NOW));
  assert.ok(out && /MCP servers idle/.test(out.systemMessage), JSON.stringify(out));
  assert.match(out.systemMessage, /cannot call their tools/);
  assert.match(out.systemMessage, /tool names and instructions/);
  assert.ok(!/schemas/.test(out.systemMessage), 'whole schemas are not claimed');
  assert.ok(!/\bused\b/.test(out.systemMessage.replace('unused', '')), 'the used server is not flagged');
  assert.ok(!JSON.stringify(out).includes(SECRET), 'config values never reach output');
});

test('with too little history nothing is called unused', (t) => {
  sandbox(t);
  fs.writeFileSync(path.join(process.env.HOME, '.claude.json'), JSON.stringify({ mcpServers: { idle: {} } }));
  assert.equal(T.handle({ hook_event_name: 'SessionStart', session_id: 'u2', source: 'startup' }, NOW), STARTED);
});

// ---------------------------------------------------------------- process contract

test('the script exits 0 and stays silent on malformed input', (t) => {
  const root = sandbox(t);
  const env = Object.assign({}, process.env, { CHEAPER_HOOK_STATE: path.join(root, 'state') });
  const bad = spawnSync(process.execPath, [HOOK], { input: '{not json', env, encoding: 'utf8' });
  assert.equal(bad.status, 0);
  assert.equal(bad.stdout, '');
  const start = spawnSync(process.execPath, [HOOK, 'SessionStart'],
    { input: JSON.stringify({ session_id: 'x', source: 'resume' }), env, encoding: 'utf8' });
  assert.equal(start.status, 0);
  assert.ok(start.stdout.includes('Adaptive Model Router'), 'event name from argv when stdin lacks it');
});

test('hooks.json wires the session, prompt, compaction and stop hooks and none at a tool call', () => {
  const h = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'assets', 'plugin', 'hooks', 'hooks.json'), 'utf8')).hooks;
  for (const evt of ['SessionStart', 'UserPromptSubmit', 'PreCompact']) {
    const cmds = h[evt].flatMap((e) => e.hooks.map((x) => x.command));
    assert.ok(cmds.some((c) => c.includes('hooks/thrift.js') && c.endsWith(evt)), evt);
  }
  assert.ok(h.UserPromptSubmit[0].hooks.some((x) => x.command.includes('inject-tagline-cmd.js')));
  assert.ok(h.Stop[0].hooks.some((x) => x.command.includes('stop-tagline.js')));
  assert.deepEqual(Object.keys(h).sort(), ['PreCompact', 'SessionStart', 'Stop', 'UserPromptSubmit'],
    'no hook at a tool call: each one is a process at every call (FR-070)');
});

test('each tool-call limit has one hook file with only its own event', () => {
  for (const [file, evt, matcher] of [['limit-tool-calls', 'PreToolUse', undefined], ['limit-tool-output', 'PostToolUse', 'Bash|mcp__.*']]) {
    const h = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'assets', 'plugin', 'hooks', file + '.json'), 'utf8')).hooks;
    assert.deepEqual(Object.keys(h), [evt]);
    assert.equal(h[evt][0].matcher, matcher);
    assert.ok(h[evt][0].hooks[0].command.endsWith('hooks/thrift.js" ' + evt), h[evt][0].hooks[0].command);
  }
});

test('a limit that is on without its hook is named at session start', (t) => {
  const root = sandbox(t);
  const plugin = path.join(root, 'plugin');
  fs.cpSync(path.join(__dirname, '..', 'assets', 'plugin'), plugin, { recursive: true });
  const manifest = path.join(plugin, '.claude-plugin', 'plugin.json');
  const start = (env, hooks) => {
    const pj = JSON.parse(fs.readFileSync(manifest, 'utf8'));
    delete pj.hooks;
    fs.writeFileSync(manifest, JSON.stringify(Object.assign(pj, hooks ? { hooks } : {})));
    const r = spawnSync(process.execPath, [path.join(plugin, 'hooks', 'thrift.js'), 'SessionStart'],
      { input: '{"session_id":"l","source":"resume"}', env: Object.assign({}, process.env, env), encoding: 'utf8' });
    assert.equal(r.status, 0, r.stderr);
    assert.ok(r.stdout.includes('Adaptive Model Router'), 'the policy is still injected');
    const out = parse(r.stdout);
    return (out && out.systemMessage) || '';
  };
  assert.equal(start({}), '', 'no limit, no line');
  assert.equal(start({ CHEAPER_MAX_TOOL_CALLS: '0', CHEAPER_TOOL_OUTPUT_CAP: '0' }), '');
  const calls = start({ CHEAPER_MAX_TOOL_CALLS: '5' });
  assert.match(calls, /CHEAPER_MAX_TOOL_CALLS is set but not enforced until `cheaper install plugin` has run/);
  assert.ok(!calls.includes('OUTPUT_CAP'));
  assert.match(start({ CHEAPER_TOOL_OUTPUT_CAP: '12000' }, ['./hooks/limit-tool-calls.json']), /CHEAPER_TOOL_OUTPUT_CAP is set but not/);
  assert.equal(start({ CHEAPER_MAX_TOOL_CALLS: '5' }, ['./hooks/limit-tool-calls.json']), '', 'registered: nothing to say');
});

// ---------------------------------------------------------------- fail-open and containment

function run(args, input, env) {
  return spawnSync(process.execPath, [HOOK].concat(args), { input, env, encoding: 'utf8', timeout: 20000 });
}

test('every event exits 0 when the state directory cannot be written', (t) => {
  const root = sandbox(t);
  const blocker = path.join(root, 'a-file');
  fs.writeFileSync(blocker, 'x'); // a file where the state directory should be: mkdir must fail
  const env = Object.assign({}, process.env, { CHEAPER_HOOK_STATE: path.join(blocker, 'sub') });
  for (const evt of ['SessionStart', 'UserPromptSubmit', 'PreToolUse', 'PostToolUse', 'PreCompact']) {
    const r = run([evt], JSON.stringify({ hook_event_name: evt, session_id: 'w', source: 'startup', tool_name: 'Bash',
      tool_response: { stdout: 'x'.repeat(50000) } }), Object.assign({ CHEAPER_MAX_TOOL_CALLS: '1', CHEAPER_TOOL_OUTPUT_CAP: '10' }, env));
    assert.equal(r.status, 0, evt + ': ' + r.stderr);
    assert.ok(!/"permissionDecision":"deny"/.test(r.stdout) || evt === 'PreToolUse', evt);
  }
  assert.ok(run(['SessionStart'], '{"source":"resume"}', env).stdout.includes('Adaptive Model Router'),
    'the policy still reaches the model when state cannot be kept');
});

test('with no state directory configured nothing is written and nothing but the policy is sent', (t) => {
  const root = sandbox(t);
  const env = Object.assign({}, process.env);
  delete env.CHEAPER_HOOK_STATE; delete env.CLAUDE_PLUGIN_DATA;
  env.HOME = path.join(root, 'home');
  env.CHEAPER_MAX_TOOL_CALLS = '1';
  const before = fs.readdirSync(root).sort();
  assert.ok(run(['SessionStart'], '{"session_id":"n","source":"startup"}', env).stdout.includes('Adaptive Model Router'));
  for (let i = 0; i < 3; i++) {
    assert.equal(run(['UserPromptSubmit'], '{"hook_event_name":"UserPromptSubmit","session_id":"n"}', env).stdout, '');
    assert.equal(run(['PreToolUse'], '{"hook_event_name":"PreToolUse","session_id":"n","tool_name":"Bash"}', env).stdout, '', 'no state, so no cap');
  }
  assert.deepEqual(fs.readdirSync(root).sort(), before, 'no file or directory appeared');
  assert.ok(!fs.existsSync(path.join(root, 'home', '.cheaper')), 'nothing written under ~/.cheaper');
});

test('state files stay inside the configured data directory and hold no prompt text', (t) => {
  const root = sandbox(t);
  const f = transcript(root, [usage(1000, NOW - 1000)]);
  T.handle(prompt('z1', { transcript_path: f, prompt: 'SECRET-PROMPT-TEXT-123' }), NOW);
  const dir = process.env.CHEAPER_HOOK_STATE;
  const files = fs.readdirSync(dir);
  assert.ok(files.length >= 1, 'non-vacuity: a state file was written');
  for (const n of files) assert.ok(!fs.readFileSync(path.join(dir, n), 'utf8').includes('SECRET-PROMPT-TEXT-123'));
  assert.deepEqual(fs.readdirSync(root).filter((n) => n.startsWith('home') === false && n !== 'state' && !n.startsWith('transcript-')), []);
});

test('stdin garbage, empty stdin, and unknown events all exit 0 without blocking output', (t) => {
  const root = sandbox(t);
  const env = Object.assign({}, process.env, { CHEAPER_HOOK_STATE: path.join(root, 'state') });
  for (const input of ['', '{not json', 'null', '[]', '{"hook_event_name":"Nope"}', '{"hook_event_name":"PreToolUse","session_id":{"a":1},"tool_name":null}',
    '{"hook_event_name":"PostToolUse","tool_name":"Bash","tool_response":null}', '{"hook_event_name":"UserPromptSubmit","transcript_path":123}']) {
    const r = run([], input, env);
    assert.equal(r.status, 0, JSON.stringify(input) + ' ' + r.stderr);
    assert.ok(!/"decision":"block"|"permissionDecision"/.test(r.stdout), JSON.stringify(input));
  }
});

test('no network or write-outside code is imported by the hook script, and the only processes are the scorer and the rule sync', () => {
  const src = fs.readFileSync(HOOK, 'utf8');
  assert.ok(src.length > 1000, 'non-vacuity');
  assert.deepEqual([...new Set([...src.matchAll(/require\('([^']+)'\)/g)].map((m) => m[1]))].sort(),
    ['./rule_guard', './script_rule', 'child_process', 'crypto', 'fs', 'os', 'path']);
  // Spec 016: './script_rule' is the plugin's own sibling, loaded inside try/catch.
  // Spec 014 T007: './rule_guard' is the plugin's own sibling, used only for the switch.
  // Spec 011 SC-001: the plan gate's local scorer; spec 013 FR-017: one detached `cheaper rules sync`.
  assert.equal([...src.matchAll(/\bspawnSync\(/g)].length, 2, 'only the two scorer calls');
  assert.equal([...src.matchAll(/\bspawn\(/g)].length, 1, 'only the rule sync');
  assert.ok(!/\b(exec|execSync|execFile|execFileSync|fork)\(/.test(src), 'no other way to start a process');
  assert.ok(!/\bfetch\(|https?:\/\/|XMLHttpRequest|WebSocket/.test(src.replace(/\/\/.*$/gm, '')), 'no network use');
});
