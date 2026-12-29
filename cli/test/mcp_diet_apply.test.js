'use strict';
// `cheaper mcp` with the switch `on`: apply, restore, keep, unkeep, races (spec 015 T004). Temporary homes only.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');

const M = require('../src/mcp_diet');
const R = require('../src/rule_diet');
const core = require('../src/diet_core');
const { rig, verdicts, prose, call, user, had, git, DAY } = require('./mcp_diet_rig');

const PT = 'parcel-tracker';
const TT = 'tide-tables';

const read = (file) => (fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')) : {});
const off = (file) => ({ disabled: read(file).disabledMcpjsonServers || [], deny: (read(file).permissions || {}).deny || [] });

// A project with ten sessions that had both servers and used none, switch `on`.
function ready(over) {
  const r = rig(Object.assign({ mode: 'on' }, over));
  const p = r.project();
  p.sessions(10);
  return Object.assign({ r }, p);
}

test('a server of .mcp.json is listed in disabledMcpjsonServers, and nothing else is written', () => {
  const p = ready();
  M.sync(p.o);
  assert.deepEqual(off(p.file), { disabled: [PT, TT], deny: [] });
  assert.equal(fs.existsSync(path.join(p.dir, '.claude', 'settings.json')), false);
  assert.equal(fs.existsSync(path.join(p.r.claudeDir, 'settings.json')), false);
  const before = fs.statSync(p.file).mtimeMs;
  M.sync(p.o);
  assert.equal(fs.statSync(p.file).mtimeMs, before);
});

test('a user server, and a name defined in two places, are denied; a connector is left alone; ~/.claude.json is untouched', () => {
  const r = rig({ mode: 'on', servers: [PT] });
  const text = JSON.stringify({ mcpServers: { [PT]: {}, 'star-chart': {} } });
  r.put(r.claudeJson, text);
  const p = r.project();
  p.sessions(10, [had(PT, 'star-chart'), { type: 'attachment', attachment: { type: 'mcp_instructions_delta', addedNames: ['claude.ai Ledger'], addedBlocks: ['x'] } }, prose('hi')]);
  M.sync(p.o);
  assert.deepEqual(off(p.file), { disabled: [], deny: ['mcp__parcel-tracker', 'mcp__star-chart'] });
  M.restore(p.o);
  assert.equal(fs.existsSync(p.file), false);
  assert.equal(fs.readFileSync(r.claudeJson, 'utf8'), text);
});

for (const [name, original] of [
  ['absent', null],
  ['empty lists', '{\n  "disabledMcpjsonServers": [],\n  "permissions": {\n    "deny": []\n  }\n}\n'],
  ['user entries', '{\n  "model": "x",\n  "permissions": {\n    "deny": [\n      "Bash(rm:*)"\n    ]\n  },\n  "disabledMcpjsonServers": [\n    "other"\n  ]\n}'],
  ['tabs', '{\n\t"env": {\n\t\t"A": "1"\n\t}\n}\n'],
]) {
  test('after restore the settings file is byte-identical: ' + name, () => {
    const p = ready();
    if (original !== null) { fs.mkdirSync(path.dirname(p.file)); fs.writeFileSync(p.file, original); }
    M.sync(p.o);
    assert.ok(off(p.file).disabled.includes(PT));
    assert.equal(M.restore(p.o).ok, true);
    if (original === null) assert.equal(fs.existsSync(path.dirname(p.file)), false);
    else assert.equal(fs.readFileSync(p.file, 'utf8'), original);
  });
}

test('the user\'s own entries are neither recorded nor removed', () => {
  for (const own of ['mcp__tide-tables', 'mcp__*', 'mcp__tide-tables__*']) {
    const p = ready();
    fs.mkdirSync(path.dirname(p.file));
    fs.writeFileSync(p.file, JSON.stringify({ permissions: { deny: [own] }, disabledMcpjsonServers: [] }));
    const s = M.sync(p.o);
    assert.equal(verdicts(s)[TT], 'already off', own);
    M.restore(p.o);
    assert.deepEqual(off(p.file), { disabled: [], deny: [own] }, own);
  }
});

test('restore takes back its own deny entry and leaves every other mcp__ entry', () => {
  const r = rig({ mode: 'on', servers: [] });
  r.put(r.claudeJson, { mcpServers: { [PT]: {} } });
  const p = r.project();
  p.sessions(10, [had(PT), prose('hi')]);
  r.put(p.file, { permissions: { deny: ['mcp__other', 'mcp__more__find'] } });
  M.sync(p.o);
  assert.deepEqual(off(p.file).deny, ['mcp__other', 'mcp__more__find', 'mcp__parcel-tracker']);
  M.restore(p.o);
  assert.deepEqual(off(p.file).deny, ['mcp__other', 'mcp__more__find']);
});

test('an entry the user deleted is not added again until unkeep', () => {
  const p = ready();
  M.sync(p.o);
  const data = read(p.file);
  data.disabledMcpjsonServers = [TT];
  fs.writeFileSync(p.file, JSON.stringify(data, null, 2) + '\n');
  M.sync(p.o);
  assert.deepEqual(off(p.file).disabled, [TT]);
  M.unkeep('Parcel Tracker', p.o);
  M.sync(p.o);
  assert.deepEqual(off(p.file).disabled, [TT, PT]);
});

test('permissions that is not an object, or a list that is not an array, is refused and left alone', () => {
  for (const text of ['{"permissions": "none"}', '{"permissions": {"deny": "x"}}', '{"disabledMcpjsonServers": {}}']) {
    const p = ready();
    fs.mkdirSync(path.dirname(p.file));
    fs.writeFileSync(p.file, text);
    assert.match(M.sync(p.o).refused, /is not an (object|array)/);
    assert.equal(fs.readFileSync(p.file, 'utf8'), text);
  }
});

test('a tracked or unignored settings file in a repository is refused', () => {
  const p = ready();
  git(p.dir, 'init', '-q');
  assert.match(M.sync(p.o).refused, /does not ignore/);
  assert.equal(fs.existsSync(p.file), false);
});

for (const [cause, make] of [
  ['the user typed its name', (p) => p.session('t', [user('use parcel tracker')], 0)],
  ['it was kept', (p) => M.keep('parcel_tracker', p.o)],
  ['it is named in settings', (p) => p.r.put(path.join(p.dir, 'CLAUDE.md'), 'Call mcp__parcel-tracker__find.\n')],
  ['its definition is gone', (p) => p.r.put(path.join(p.dir, '.mcp.json'), { mcpServers: { [TT]: {} } })],
  ['it became protected', (p) => p.r.put(path.join(p.dir, '.mcp.json'), { mcpServers: { [PT]: {}, [PT + '__old']: {}, [TT]: {} } })],
]) {
  test('a server comes back when ' + cause, () => {
    const p = ready();
    M.sync(p.o);
    make(p);
    M.sync(p.o);
    assert.deepEqual(off(p.file).disabled, [TT]);
  });
}

test('silence never brings a server back', () => {
  const p = ready();
  M.sync(p.o);
  M.sync(Object.assign({}, p.o, { now: Date.now() + 40 * DAY }));
  assert.deepEqual(off(p.file).disabled, [PT, TT]);
});

test('keep holds for one project, and off restores every project and no rule entry', () => {
  const r = rig({ mode: 'on' });
  const a = r.project('shop');
  const b = r.project('depot');
  a.sessions(10);
  b.sessions(10);
  r.put(path.join(r.claudeDir, 'rules', 'billing-steps.md'), 'Run `ledger_export` then `runNightly` and `invoice.sync`.\n');
  r.env.CHEAPER_RULE_DIET = 'on';
  M.sync(a.o);
  M.sync(b.o);
  R.sync(a.o);
  M.keep(PT, a.o);
  assert.deepEqual(off(a.file).disabled, [TT]);
  assert.deepEqual(off(b.file).disabled, [PT, TT]);
  r.env.CHEAPER_MCP_DIET = 'off';
  M.sync(b.o);
  assert.deepEqual(off(a.file), { disabled: [], deny: [] });
  assert.equal(fs.existsSync(b.file), false);
  assert.equal(read(a.file).claudeMdExcludes.length, 1);
});

test('one pass for both diets writes both sets of entries', () => {
  const p = ready();
  p.r.put(path.join(p.r.claudeDir, 'rules', 'billing-steps.md'), 'Run `ledger_export` then `runNightly` and `invoice.sync`.\n');
  p.r.env.CHEAPER_RULE_DIET = 'on';
  core.sync([R.DIET, M.DIET], p.o);
  assert.equal(read(p.file).claudeMdExcludes.length, 1);
  assert.deepEqual(off(p.file).disabled, [PT, TT]);
});

test('a call written during the scan cancels the entry', () => {
  const p = ready();
  M.sync(Object.assign({ beforeWrite: () => p.session('late', [call('mcp__parcel-tracker__find')], 0) }, p.o));
  assert.deepEqual(off(p.file).disabled, [TT]);
});

test('a restore between the scan and the write wins', () => {
  const p = ready();
  M.sync(p.o);
  M.restore(p.o);
  const s = M.sync(Object.assign({ beforeWrite: () => M.restore(p.o) }, p.o));
  assert.equal(s.skipped, 'changed');
  assert.equal(fs.existsSync(p.file), false);
});

test('both diets write under one lock', async () => {
  const p = ready();
  p.r.put(path.join(p.r.claudeDir, 'rules', 'billing-steps.md'), 'Run `ledger_export` then `runNightly` and `invoice.sync`.\n');
  fs.mkdirSync(path.join(p.r.home, '.cheaper'), { recursive: true });
  const release = core.tryLock(path.join(p.r.home, '.cheaper', 'rule-diet.write.lock'), 60000);
  const code = 'const M=require(' + JSON.stringify(require.resolve('../src/mcp_diet')) + ');M.sync('
    + JSON.stringify(Object.assign({}, p.o, { env: { CHEAPER_MCP_DIET: 'on' } })) + ');';
  const child = spawn(process.execPath, ['-e', code], { env: { PATH: process.env.PATH, HOME: p.r.home }, stdio: 'inherit' });
  const ended = new Promise((resolve) => child.on('exit', resolve));
  await new Promise((resolve) => setTimeout(resolve, 1500));
  assert.equal(fs.existsSync(p.file), false, 'nothing is written while the lock is held');
  release();
  assert.equal(await ended, 0);
  assert.ok(fs.existsSync(p.file));
});
