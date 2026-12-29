'use strict';
// `cheaper mcp` status and reporting sync (spec 015 T003). Temporary homes only, never the real ~/.claude.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const M = require('../src/mcp_diet');
const { rig, verdicts, prose, call, user, had, instructions, DAY } = require('./mcp_diet_rig');

const BIN = path.join(__dirname, '..', 'bin', 'cheaper.js');
const PT = 'parcel-tracker';

// Ten sessions that had both servers, plus one more holding `records`. The verdict of parcel-tracker.
function after(records, sub) {
  const r = rig();
  const p = r.project();
  p.sessions(10);
  if (sub) p.sub(records); else p.session('x', records, 1);
  return verdicts(M.sync(p.o))[PT];
}

test('a server that ten sessions had and none called is a candidate, and sync changes no settings file', () => {
  const p = rig().project();
  p.sessions(10);
  assert.deepEqual(verdicts(M.sync(p.o)), { 'parcel-tracker': 'candidate', 'tide-tables': 'candidate' });
  assert.deepEqual(verdicts(M.status(p.o)), { 'parcel-tracker': 'candidate', 'tide-tables': 'candidate' });
  assert.equal(fs.existsSync(path.join(p.dir, '.claude')), false);
});

test('attachments, tool results, reminders and assistant prose are not signs', () => {
  assert.equal(after([had(PT), instructions(PT, PT), { type: 'attachment', attachment: { type: 'nested_memory', content: PT }, detail: { type: 'user' } }]), 'candidate');
  assert.equal(after([user([{ type: 'tool_result', tool_use_id: 't1', content: PT }])]), 'candidate');
  assert.equal(after([user('<system-reminder>use parcel-tracker</system-reminder>')]), 'candidate');
  assert.equal(after([prose('I will leave parcel-tracker off; run mcp__parcel-tracker__find if needed.')]), 'candidate');
  assert.equal(after([user('parcel-tracker', { isMeta: true })]), 'candidate');
  assert.equal(after([user('here: <system-reminder>parcel tracker')]), 'candidate');
  assert.equal(after([user('parcel-tracker', { origin: { kind: 'task-notification' } })]), 'candidate');
});

test('a call, a subagent call, a tool search, a resource read and a typed name are each a sign', () => {
  const tool = 'mcp__parcel-tracker__find';
  assert.equal(after([call(tool)]), 'used');
  assert.equal(after([call(tool)], true), 'used');
  assert.equal(after([call('ToolSearch', { query: 'select:Read,' + tool, max_results: 5 })]), 'used');
  assert.equal(after([call('ReadMcpResourceTool', { server: PT, uri: 'x://y' })]), 'used');
  assert.equal(after([user('ask Parcel Tracker where it is')]), 'used');
  assert.equal(after([user([{ type: 'text', text: 'use parcel_tracker.' }])]), 'used');
  assert.equal(after([user('two parcels arrived, tracker unknown')]), 'candidate');
  assert.equal(after([call('Bash', { command: 'echo parcel-tracker is mentioned inside a longer command' })]), 'candidate');
});

test('prefixes: plugin and odd characters, the longest known prefix, and overlapping names', () => {
  assert.equal(M.prefixOf('plugin:lamp:tide tables'), 'mcp__plugin_lamp_tide_tables__');
  assert.equal(M.prefixOf('claude.ai Tide Tables'), 'mcp__claude_ai_Tide_Tables__');
  const known = ['notes', 'notes__old'].map((name) => ({ name, prefix: M.prefixOf(name) }));
  assert.equal(M.serverOf('mcp__notes__old__read', known).name, 'notes__old');
  assert.equal(M.serverOf('mcp__notes__read', known).name, 'notes');
  assert.equal(M.serverOf('mcp__other__read', known), null);
  const p = rig({ servers: ['notes', 'notes__old', 'notes-board'] }).project();
  p.sessions(10);
  const v = verdicts(M.sync(p.o));
  assert.equal(v.notes, 'protected');
  assert.equal(v['notes__old'], 'candidate');
  assert.equal(v['notes-board'], 'candidate');
});

test('each reason a server is not a candidate', () => {
  const r = rig({ servers: ['ccd_session', 'cheaper-helper', '0f3a9c2e-1b2d-4c5e-8f70-112233445566', 'allowed', 'matched', 'mentioned',
    'denied', 'broken', 'called', 'quiet', 'claude.ai Ledger'] });
  const p = r.project();
  p.sessions(10, [had('ccd_session', 'allowed', 'matched', 'mentioned', 'denied', 'quiet'),
    { type: 'attachment', attachment: { type: 'deferred_tools_delta', addedNames: [], failedMcpServers: [{ name: 'broken', error: 'x' }] } },
    instructions('mystery'), prose('hi')]);
  r.put(path.join(r.claudeDir, 'settings.json'), { permissions: { allow: ['mcp__allowed__find'], deny: ['mcp__denied__*'] },
    hooks: { PreToolUse: [{ matcher: 'mcp__matched__.*', hooks: [] }] } });
  r.put(path.join(p.dir, 'CLAUDE.md'), 'Use `mcp__mentioned__find` for this.\n');
  p.session('c', [call('mcp__called__find')], 1);
  const s = M.sync(p.o);
  const by = Object.fromEntries(s.servers.map((x) => [x.name, x]));
  const is = (n, v, reason) => { assert.equal(by[n].verdict, v, n); if (reason) assert.match(by[n].reason, reason, n); };
  is('ccd_session', 'protected', /session-control/);
  is('cheaper-helper', 'protected', /Cheaper/);
  is('0f3a9c2e-1b2d-4c5e-8f70-112233445566', 'protected', /opaque/);
  is('mystery', 'protected', /no known definition/);
  is('allowed', 'named in your settings');
  is('matched', 'named in your settings');
  is('mentioned', 'named in your settings');
  is('denied', 'already off');
  is('broken', 'not connected');
  is('called', 'used');
  is('quiet', 'candidate');
  assert.ok(s.servers.every((x) => x.verdict), 'every server has a verdict');
  M.keep('quiet', p.o);
  assert.equal(verdicts(M.sync(p.o)).quiet, 'kept');
});

test('a connector and an unproven kind are only reported', () => {
  const r = rig({ servers: [] });
  const p = r.project();
  p.sessions(10, [instructions('claude.ai Ledger'), prose('hi')]);
  const [s] = M.sync(p.o).servers;
  assert.equal(s.kind, 'connector');
  assert.equal(s.verdict, 'protected');
  assert.match(s.reason, /no proven way/);
});

test('ten sessions over seven days that had the server, and no fewer', () => {
  const run = (n, age, records) => {
    const p = rig().project();
    p.sessions(n, records, age);
    return verdicts(M.sync(p.o))[PT];
  };
  assert.equal(run(10), 'candidate');
  assert.equal(run(9), 'not enough history');
  assert.equal(run(10, (i) => Math.min(i, 6)), 'not enough history');
  assert.equal(run(10, (i) => Math.min(i, 7)), 'candidate');
  const p = rig().project();
  p.sessions(10, [had('tide-tables'), prose('hi')]);
  p.session(0, [had(PT, 'tide-tables'), prose('hi')]);
  const v = verdicts(M.sync(p.o));
  assert.equal(v[PT], 'not enough history');
  assert.equal(v['tide-tables'], 'candidate');
});

test('a server no record names counts sessions from the day it was first seen', () => {
  const p = rig().project();
  p.sessions(10, [prose('hi')]);
  assert.equal(verdicts(M.sync(p.o))[PT], 'not enough history');
  const file = path.join(p.o.home, '.cheaper', 'mcp-diet.json');
  const rec = JSON.parse(fs.readFileSync(file, 'utf8'));
  const [entry] = Object.values(rec.projects);
  entry.firstSeen[PT] = new Date(Date.now() - 20 * DAY).toISOString().slice(0, 10);
  fs.writeFileSync(file, JSON.stringify(rec));
  assert.equal(verdicts(M.sync(p.o))[PT], 'candidate');
});

test('a partial scan gives no candidate', () => {
  const p = rig().project();
  p.sessions(10);
  let t = 0;
  const s = M.sync(Object.assign({ limitMs: 3, clock: () => (t += 1) }, p.o));
  assert.equal(verdicts(s)[PT], 'still reading');
});

test('sizes are estimates or unknown, and no store holds an address, a token, instruction text or a prompt', () => {
  const r = rig();
  const p = r.project();
  p.sessions(10, [had('tide-tables'), instructions('tide-tables', 'PLANTED-INSTRUCTIONS '.repeat(10)), user('PLANTED-PROMPT please'), prose('hi')]);
  const s = M.sync(p.o);
  assert.equal(s.servers.find((x) => x.name === 'tide-tables').tokens > 0, true);
  assert.equal(s.servers.find((x) => x.name === PT).tokens, null);
  assert.match(M.render(s), /parcel-tracker.*size unknown/);
  const dir = path.join(r.home, '.cheaper');
  const stored = fs.readdirSync(dir).filter((n) => fs.statSync(path.join(dir, n)).isFile()).map((n) => fs.readFileSync(path.join(dir, n), 'utf8')).join('\n');
  assert.ok(stored.includes('tide-tables'), 'something was stored');
  for (const secret of ['planted.invalid', 'planted-token-zzz', 'PLANTED-INSTRUCTIONS', 'PLANTED-PROMPT', '/opt/invented']) assert.ok(!stored.includes(secret), secret);
});

test('with the switch off nothing is scanned or written', () => {
  const r = rig({ mode: 'off' });
  const p = r.project();
  p.sessions(10);
  assert.equal(M.sync(p.o).skipped, 'off');
  assert.deepEqual(verdicts(M.status(p.o)), { 'parcel-tracker': 'not checked', 'tide-tables': 'not checked' });
  assert.equal(fs.existsSync(path.join(r.home, '.cheaper')), false);
});

test('the command prints a reason or a verdict for every server, and the usage for an unknown word', () => {
  const r = rig();
  const p = r.project();
  p.sessions(10);
  const env = { PATH: process.env.PATH, HOME: r.home, CHEAPER_MCP_DIET: 'shadow', CHEAPER_QUIET: '1' };
  const run = (...args) => spawnSync(process.execPath, [BIN, 'mcp', ...args, '--project', p.dir], { env, encoding: 'utf8' });
  assert.equal(run('sync').status, 0);
  const out = run('status').stdout;
  assert.match(out, /parcel-tracker\s+\w/);
  assert.match(out, /tide-tables\s+\w/);
  const none = run('nonsense');
  assert.equal(none.status, 1);
  assert.match(none.stdout, /usage: cheaper mcp/);
});
