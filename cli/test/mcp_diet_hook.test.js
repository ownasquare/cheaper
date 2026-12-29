'use strict';
// The plugin hook's part of the MCP diet (spec 015 T006): the start, the line and the notice. Temporary homes only.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

const T = require('../assets/plugin/hooks/thrift');
const M = require('../src/mcp_diet');

const DAY = 86400000;
const NOW = Date.parse('2030-05-01T12:00:00Z');
const realStart = T.SYNC.start;

// A temporary home with two projects. The environment and `SYNC.start` are restored after each test.
function sandbox(t) {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'mdh-')));
  const home = path.join(root, 'home');
  const claude = path.join(home, '.claude');
  const shop = path.join(root, 'shop');
  const depot = path.join(root, 'depot');
  for (const d of [claude, path.join(home, '.cheaper'), shop, depot]) fs.mkdirSync(d, { recursive: true });
  const saved = Object.assign({}, process.env);
  t.after(() => {
    for (const k of Object.keys(process.env)) if (!(k in saved)) delete process.env[k];
    Object.assign(process.env, saved);
    T.SYNC.start = realStart;
    fs.rmSync(root, { recursive: true, force: true });
  });
  for (const k of Object.keys(process.env)) if (/^CHEAPER_/.test(k)) delete process.env[k];
  Object.assign(process.env, { HOME: home, USERPROFILE: home, CLAUDE_CONFIG_DIR: claude,
    CHEAPER_HOOK_STATE: path.join(root, 'state'), CHEAPER_BIN: path.join(root, 'bin.js'), CHEAPER_QUIET: '1' });
  const started = [];
  T.SYNC.start = (command, args) => started.push(args.slice(1));
  let n = 0;
  const start = (cwd, source, now) => T.handle({ hook_event_name: 'SessionStart', session_id: 's' + (n += 1), source: source || 'startup', cwd }, now || NOW);
  const record = (file, project, applied) => fs.writeFileSync(path.join(home, '.cheaper', file),
    JSON.stringify({ projects: { [project]: { applied } } }));
  const held = (...names) => ({ names, entries: names.map((name) => ({ name })) });
  return { root, home, claude, shop, depot, started, start, record, held };
}

test('both switches and both stamps give no process or one, with the right command', (t) => {
  for (const [rule, mcp, word] of [['', '', null], ['shadow', '', 'rules'], ['', 'shadow', 'mcp'], ['on', 'on', 'diets']]) {
    const s = sandbox(t);
    process.env.CHEAPER_RULE_DIET = rule;
    process.env.CHEAPER_MCP_DIET = mcp;
    s.start(s.shop);
    assert.deepEqual(s.started.map((a) => a[0]), word ? [word] : [], rule + '|' + mcp);
    if (word) assert.deepEqual(s.started[0].slice(1), ['sync', '--project', s.shop, '--auto']);
    s.start(s.shop, 'startup', NOW + 1000);
    assert.equal(s.started.length, word ? 1 : 0, 'same day');
  }
  // One stamp fresh and the other missing: only the missing one is due.
  const s = sandbox(t);
  process.env.CHEAPER_RULE_DIET = 'shadow';
  s.start(s.shop);
  process.env.CHEAPER_MCP_DIET = 'shadow';
  s.start(s.shop, 'startup', NOW + 1000);
  s.start(s.shop, 'startup', NOW + DAY + 500);
  assert.deepEqual(s.started.map((a) => a[0]), ['rules', 'mcp', 'rules']);
});

test('off with no record: no process, no file and the same output as before', (t) => {
  const s = sandbox(t);
  const out = s.start(s.shop);
  assert.deepEqual(s.started, []);
  assert.equal(fs.existsSync(path.join(s.root, 'state', 'mcp-diet-started.json')), false);
  assert.deepEqual(fs.readdirSync(path.join(s.home, '.cheaper')), []);
  assert.ok(!out.includes('[Cheaper mcp]'));
});

test('off with a record starts a sync at every start', (t) => {
  const s = sandbox(t);
  s.record('mcp-diet.json', s.shop, s.held('tide-tables'));
  s.start(s.depot);
  s.start(s.depot);
  assert.deepEqual(s.started.map((a) => a[0]), ['mcp', 'mcp']);
});

test('the line names the servers and the command, at every source, and only in that project', (t) => {
  const s = sandbox(t);
  s.record('mcp-diet.json', s.shop, s.held('parcel-tracker', 'tide-tables'));
  for (const source of ['startup', 'resume', 'compact']) {
    const out = s.start(s.shop, source);
    assert.ok(out.includes('[Cheaper mcp] Off in this project, never called in its history: parcel-tracker, tide-tables.'), source);
    assert.ok(out.includes('cheaper mcp keep <name>'), source);
  }
  assert.ok(!s.start(s.depot).includes('[Cheaper mcp]'));
});

test('the line stays within 400 characters with 60 long names', (t) => {
  const s = sandbox(t);
  s.record('mcp-diet.json', s.shop, s.held(...Array.from({ length: 60 }, (_, i) => 'a-rather-long-invented-server-name-' + i)));
  const line = T.mcpLine(s.shop);
  assert.ok(line.length <= 400, String(line.length));
  const shown = line.match(/a-rather-long-invented-server-name-\d+/g).length;
  assert.ok(shown >= 1);
  assert.ok(line.includes('and ' + (60 - shown) + ' more (cheaper mcp status)'), line);
});

test('the hook and the CLI read the switch the same way', (t) => {
  const s = sandbox(t);
  const store = path.join(s.root, 'features.json');
  process.env.CHEAPER_FEATURES_FILE = store;
  const stored = (v) => JSON.stringify({ version: 1, overrides: { mcp_diet: v } });
  for (const [file, env, kill, want] of [
    [null, '', '', 'off'], [null, 'shadow', '', 'shadow'], [null, 'ON', '', 'on'], [null, 'yes', '', 'off'],
    [stored('on'), 'shadow', '', 'on'], [stored('off'), 'on', '', 'off'], [stored('maybe'), 'on', '', 'on'],
    ['{ broken', 'shadow', '', 'shadow'], [stored('on'), 'on', '1', 'off'],
  ]) {
    if (file === null) fs.rmSync(store, { force: true }); else fs.writeFileSync(store, file);
    process.env.CHEAPER_MCP_DIET = env;
    process.env.CHEAPER_LAYERS_DISABLE = kill;
    const label = [file, env, kill].join(' | ');
    assert.equal(T.mcpDietMode(), want, 'hook ' + label);
    assert.equal(M.mode({ home: s.home, env: process.env, projectDir: s.shop }), want, 'cli ' + label);
  }
});

test('at shadow the notice leaves its MCP half out and keeps the plugin half', (t) => {
  const s = sandbox(t);
  fs.writeFileSync(path.join(s.home, '.claude.json'), JSON.stringify({ mcpServers: { 'tide-tables': {} } }));
  fs.writeFileSync(path.join(s.claude, 'settings.json'), JSON.stringify({ enabledPlugins: { 'lamp@shop': true } }));
  const folder = path.join(s.claude, 'projects', 'p');
  fs.mkdirSync(folder, { recursive: true });
  for (let i = 0; i < 6; i++) {
    const f = path.join(folder, 's' + i + '.jsonl');
    fs.writeFileSync(f, '{"x":1}\n');
    const when = (Date.now() - i * DAY) / 1000;
    fs.utimesSync(f, when, when);
  }
  const notice = (now) => JSON.parse(s.start(s.shop, 'startup', now)).systemMessage;
  assert.match(notice(Date.now()), /MCP servers tide-tables; plugins lamp/);
  process.env.CHEAPER_MCP_DIET = 'shadow';
  const later = notice(Date.now() + 8 * DAY);
  assert.match(later, /plugins lamp/);
  assert.ok(!later.includes('tide-tables'), later);
});
