'use strict';
// The `block_handover` switch (spec 012): the plugin tells a long-running session to continue each new block
// in a fresh thread with the same title. Off by default; a hook cannot start or archive sessions itself.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

const T = require(path.join(__dirname, '..', 'assets', 'plugin', 'hooks', 'thrift.js'));
const KEYS = ['HOME', 'CLAUDE_CONFIG_DIR', 'CHEAPER_HOOK_STATE', 'CLAUDE_PLUGIN_DATA', 'CHEAPER_FEATURES_FILE',
  'CHEAPER_BLOCK_HANDOVER', 'CHEAPER_IDLE_ADVISOR'];
const NOW = Date.parse('2026-12-29T12:00:00Z');

function sandbox(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'handover-'));
  const saved = {};
  for (const k of KEYS) { saved[k] = process.env[k]; delete process.env[k]; }
  process.env.HOME = path.join(root, 'home');
  process.env.CLAUDE_CONFIG_DIR = path.join(root, 'home', '.claude');
  process.env.CHEAPER_HOOK_STATE = path.join(root, 'state');
  process.env.CHEAPER_FEATURES_FILE = path.join(root, 'features.json');
  fs.mkdirSync(process.env.CLAUDE_CONFIG_DIR, { recursive: true });
  t.after(() => {
    for (const k of KEYS) { if (saved[k] === undefined) delete process.env[k]; else process.env[k] = saved[k]; }
    fs.rmSync(root, { recursive: true, force: true });
  });
}

const choose = (state) => fs.writeFileSync(process.env.CHEAPER_FEATURES_FILE,
  JSON.stringify({ version: 1, overrides: { block_handover: state } }));
const start = (id) => T.handle({ hook_event_name: 'SessionStart', session_id: id, source: 'startup' }, NOW);
const prompt = (id) => T.handle({ hook_event_name: 'UserPromptSubmit', session_id: id, prompt: 'go' }, NOW);
const has = (out) => out.includes('[Cheaper block handover]');

test('off by default: neither session start nor a prompt mentions a handover', (t) => {
  sandbox(t);
  const out = start('a1');
  assert.ok(out.includes('[Cheaper threads]'), 'the start context was injected at all');
  assert.equal(has(out), false);
  assert.equal(has(prompt('a1')), false);
});

test('on: the session start carries the rule, and the next prompts do not repeat it', (t) => {
  sandbox(t);
  choose('on');
  assert.equal(has(start('b1')), true);
  assert.equal(has(prompt('b1')), false);
});

test('turned on while a session runs: the rule arrives once, at the next prompt', (t) => {
  sandbox(t);
  start('c1');
  choose('on');
  assert.equal(has(prompt('c1')), true);
  assert.equal(has(prompt('c1')), false);
  choose('off');
  assert.equal(has(prompt('c1')), false);
  choose('on');
  assert.equal(has(prompt('c1')), true, 'turned on again');
});

test('a compaction inside an agent neither gets the rule nor uses it up', (t) => {
  sandbox(t);
  const compact = (id, extra) => T.handle({ hook_event_name: 'SessionStart', session_id: id, source: 'compact', ...extra }, NOW);
  const agent = { agent_id: 'x1', agent_type: 'general-purpose' };
  start('e1');
  choose('on');
  const inside = compact('e1', agent);
  assert.ok(inside.includes('[Cheaper threads]'), 'the start context was injected at all');
  assert.equal(has(inside), false);
  assert.equal(has(prompt('e1')), true, 'the session still gets it');
  // The session's own compaction carries it and counts.
  assert.equal(has(compact('e1')), true);
  assert.equal(has(prompt('e1')), false);
});

test('the environment turns it on and a stored off wins', (t) => {
  sandbox(t);
  process.env.CHEAPER_BLOCK_HANDOVER = '1';
  assert.equal(has(start('d1')), true);
  choose('off');
  assert.equal(has(start('d2')), false);
});

test('the rule says what to do and stays small', () => {
  for (const must of ['~/.cheaper/handover/', 'under 2 KB', 'same', 'Do not archive it yourself', 'HANDOVER']) {
    assert.ok(T.BLOCK_RULE.replace('this exact title', 'the same title').includes(must), must);
  }
  assert.ok(T.BLOCK_RULE.length < 900, String(T.BLOCK_RULE.length));
});
