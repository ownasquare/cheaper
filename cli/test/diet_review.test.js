'use strict';
// Faults found by the step 2 review of specs 013 and 015 (docs/plugin/2026-12-29-mcp-diet.md and -rule-diet.md).
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const R = require('./mcp_diet_rig');
const M = require('../src/mcp_diet');
const core = require('../src/diet_core');

const read = (f) => JSON.parse(fs.readFileSync(f, 'utf8'));
const denied = (p) => (read(p.file).disabledMcpjsonServers || []);
const git = (dir) => { R.git(dir, 'init', '-q'); fs.writeFileSync(path.join(dir, '.gitignore'), '.claude/settings.local.json\n'); };

// A project where `tide-tables` is called and `parcel-tracker` is switched off.
function applied(over) {
  const r = R.rig(Object.assign({ mode: 'on' }, over));
  const p = r.project();
  git(p.dir);
  p.sessions(10, [R.had('parcel-tracker', 'tide-tables'), R.call('mcp__tide-tables__find')]);
  M.sync(p.o);
  assert.deepEqual(denied(p), ['parcel-tracker']);
  return { r, p };
}

test('a project that is away keeps its record, and only forgetMissing drops it', () => {
  const { r, p } = applied();
  const away = p.dir + '-away';
  fs.renameSync(p.dir, away);
  const other = r.project('other');
  const out = M.restore(other.o);
  assert.equal(out.ok, false);
  assert.match(out.results[0].reason, /forget-missing/);
  assert.equal(M.recordCount(other.o), 1);
  fs.renameSync(away, p.dir);
  assert.equal(M.restore(p.o).ok, true);
  assert.equal(fs.existsSync(p.file), false);
});

test('a renamed project is found again and restored', () => {
  const { r, p } = applied();
  const moved = p.dir + '-renamed';
  fs.renameSync(p.dir, moved);
  const o = Object.assign({}, p.o, { projectDir: moved });
  assert.equal(M.restore(o).ok, true);
  assert.equal(fs.existsSync(path.join(moved, '.claude', 'settings.local.json')), false);
  assert.equal(M.recordCount(o), 0);
  assert.ok(r.home);
});

test('one project that cannot be written does not stop the others', (t) => {
  if (process.platform === 'win32' || process.getuid() === 0) return t.skip('needs a read-only folder');
  const { r, p } = applied();
  const q = r.project('barn');
  git(q.dir);
  q.sessions(10, [R.had('parcel-tracker', 'tide-tables'), R.call('mcp__tide-tables__find')]);
  M.sync(q.o);
  fs.chmodSync(path.join(p.dir, '.claude'), 0o500);
  try {
    const out = M.restore(p.o);
    assert.deepEqual(out.results.map((x) => x.action).sort(), ['left', 'restored']);
    assert.equal(fs.existsSync(q.file), false);
  } finally { fs.chmodSync(path.join(p.dir, '.claude'), 0o700); }
});

test('a record that cannot be read is broken, not absent', (t) => {
  if (process.platform === 'win32' || process.getuid() === 0) return t.skip('needs an unreadable file');
  const { p } = applied();
  const record = M.resolvePaths(p.o).record;
  fs.chmodSync(record, 0);
  try {
    assert.equal(core.recordBroken(M.resolvePaths(p.o)), true);
    assert.equal(M.restore(p.o).ok, false);
  } finally { fs.chmodSync(record, 0o600); }
});

test('the record is on disk before the settings file is written', () => {
  const r = R.rig({ mode: 'on' });
  const p = r.project();
  git(p.dir);
  p.sessions(10, [R.had('parcel-tracker', 'tide-tables'), R.call('mcp__tide-tables__find')]);
  const rename = fs.renameSync;
  let onRecord = null;
  fs.renameSync = (a, b) => {
    if (b === p.file) onRecord = M.recordCount(p.o);
    return rename(a, b);
  };
  try { M.sync(p.o); } finally { fs.renameSync = rename; }
  assert.equal(onRecord, 1);
});

test('a restore during the first scan wins', () => {
  const r = R.rig({ mode: 'on' });
  const p = r.project();
  git(p.dir);
  p.sessions(10, [R.had('parcel-tracker', 'tide-tables'), R.call('mcp__tide-tables__find')]);
  const out = M.sync(Object.assign({}, p.o, { beforeWrite: () => M.restore(p.o) }));
  assert.equal(out.skipped, 'changed');
  assert.equal(fs.existsSync(p.file), false);
});

test('an unreadable transcript does not stop the scan', (t) => {
  if (process.platform === 'win32' || process.getuid() === 0) return t.skip('needs an unreadable file');
  const r = R.rig();
  const p = r.project();
  p.sessions(10, [R.had('parcel-tracker'), R.call('mcp__parcel-tracker__find')], (i) => i + 1);
  const bad = p.session(99, [R.prose('x')], 0);
  fs.chmodSync(bad, 0);
  try {
    assert.equal(R.verdicts(M.sync(p.o))['parcel-tracker'], 'used');
  } finally { fs.chmodSync(bad, 0o600); }
});

test('history that cannot be listed makes no candidate', () => {
  const r = R.rig();
  const p = r.project();
  // A `.git` that git cannot read: the worktrees cannot be listed.
  fs.writeFileSync(path.join(p.dir, '.git'), 'gitdir: /nowhere/at/all\n');
  p.sessions(10, [R.had('parcel-tracker'), R.prose('x')]);
  assert.equal(R.verdicts(M.sync(p.o))['parcel-tracker'], 'still reading');
});

test('a call in a nested subagent transcript counts', () => {
  const r = R.rig();
  const p = r.project();
  p.sessions(10, [R.had('parcel-tracker'), R.prose('x')]);
  p.write(path.join(p.folder, 's0', 'subagents', 'workflows', 'w1', 'a.jsonl'), [R.call('mcp__parcel-tracker__find')], 0);
  assert.equal(R.verdicts(M.sync(p.o))['parcel-tracker'], 'used');
});

test('hook servers and agent mcpServers count as named', () => {
  const r = R.rig();
  const p = r.project();
  p.sessions(10, [R.had('parcel-tracker', 'tide-tables'), R.prose('x')]);
  r.put(path.join(r.claudeDir, 'settings.json'), { hooks: { PostToolUse: [{ hooks: [{ type: 'mcp_tool', server: 'parcel-tracker', tool: 'find' }] }] } });
  r.put(path.join(r.claudeDir, 'agents', 'a.md'), '---\nname: a\nmcpServers:\n  - tide-tables\n---\nbody\n');
  const v = R.verdicts(M.sync(p.o));
  assert.equal(v['parcel-tracker'], 'named in your settings');
  assert.equal(v['tide-tables'], 'named in your settings');
});

test('keep refuses a name that means no server', () => {
  const r = R.rig();
  const p = r.project();
  const out = M.keep('parcel-trakcer', p.o);
  assert.equal(out.ok, false);
  assert.match(out.error, /parcel-tracker/);
  assert.equal(M.keep('parcel tracker', p.o).ok, true);
});

test('a server now defined in the user file too moves to the deny list', () => {
  const { r, p } = applied();
  r.put(r.claudeJson, { mcpServers: { 'parcel-tracker': { command: '/opt/invented/bin' } } });
  M.sync(p.o);
  const s = read(p.file);
  assert.deepEqual(s.permissions.deny, ['mcp__parcel-tracker']);
  assert.equal(s.disabledMcpjsonServers, undefined);
});

test('a candidate that is used afterwards is counted', () => {
  const r = R.rig();
  const p = r.project();
  p.sessions(10, [R.had('parcel-tracker', 'tide-tables'), R.call('mcp__tide-tables__find')]);
  assert.deepEqual(M.sync(p.o).candidates, { seen: 1, usedAfter: 0 });
  p.session(20, [R.call('mcp__parcel-tracker__find')], 0);
  M.sync(p.o);
  assert.deepEqual(M.sync(p.o).candidates, { seen: 1, usedAfter: 1 });
});

test('a lock is released only by its holder', () => {
  const r = R.rig();
  const file = path.join(r.home, 'x.lock');
  const first = core.tryLock(file, 1000);
  fs.writeFileSync(file, JSON.stringify({ pid: process.pid, at: Date.now(), token: 'someone-else' }));
  first();
  assert.equal(fs.existsSync(file), true);
  assert.equal(core.tryLock(file, 100000), null);
});

test('uninstalling the plugin alone restores the diets first', () => {
  const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'uninstall.js'), 'utf8');
  assert.match(src, /keys\.includes\('cli'\) \|\| keys\.includes\('plugin'\)/);
});
