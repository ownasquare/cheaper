'use strict';
// Faults found by the step 4 review of specs 013 and 015: can a diet lose or wrongly restore a user's settings? The G
// and M numbers are those of specs/013-rule-diet/reviews/step4-checklist.md and specs/015-mcp-diet/reviews/. The last
// part covers fixes of step 2 that had no test. Temporary homes and invented names only.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');
const R = require('./mcp_diet_rig');
const M = require('../src/mcp_diet');
const rules = require('../src/rule_diet');
const core = require('../src/diet_core');

const PT = 'parcel-tracker';
const RULE = '`ledger_export` `runNightly` `invoice.sync`\n';
const SESSION = [R.had(PT, 'tide-tables'), R.call('mcp__tide-tables__find'), R.prose('hello')];
const read = (f) => JSON.parse(fs.readFileSync(f, 'utf8'));
const off = (file) => (fs.existsSync(file) ? read(file).disabledMcpjsonServers || [] : []);
const local = (dir) => path.join(dir, '.claude', 'settings.local.json');
const at = (p, dir, more) => Object.assign({}, p.o, { projectDir: dir }, more);
const cannotLock = process.platform === 'win32' || process.getuid() === 0;

// A project of the home `r` with ten sessions; `on` leaves `parcel-tracker` out of it.
function project(r, name) {
  const p = r.project(name);
  R.git(p.dir, 'init', '-q');
  fs.writeFileSync(path.join(p.dir, '.gitignore'), '.claude/settings.local.json\n');
  p.sessions(10, SESSION);
  return p;
}

function applied(name) {
  const r = R.rig({ mode: 'on' });
  const p = project(r, name);
  M.sync(p.o);
  assert.deepEqual(off(p.file), [PT]);
  return { r, p, record: M.resolvePaths(p.o).record };
}

// Gives the home `r` a rule that no session shows a sign of, and turns the rule diet to `mode`.
function withRule(r, mode) {
  r.env.CHEAPER_RULE_DIET = mode;
  r.put(path.join(r.claudeDir, 'rules', 'billing-steps.md'), RULE);
  return r;
}

// The same with the rule diet too, which leaves the rule `billing-steps` out.
function appliedBoth() {
  const x = applied();
  withRule(x.r, 'on');
  rules.sync(x.p.o);
  assert.equal(read(x.p.file).claudeMdExcludes.length, 1);
  return x;
}

const DIETS = [
  ['MCP diet', M, /disabledMcpjsonServers: parcel-tracker/],
  ['rule diet', rules, /claudeMdExcludes: \S+billing-steps\.md/],
];

// What a sync says of that server, or of that rule.
function verdictOf(mod, p) {
  const s = mod.sync(p.o);
  return mod === M ? R.verdicts(s)[PT] : s.rules.find((x) => x.name === 'billing-steps').verdict;
}

// The entries of a settings file as lines of `list: value`, the form in which a message names them.
const entriesOf = (file) => Object.entries(read(file)).map(([k, v]) => [].concat(v).map((x) => k + ': ' + x + '\n').join('')).join('');

// Changes the one entry of the record.
function edit(record, change) {
  const rec = read(record);
  const all = Object.values(rec.projects);
  assert.equal(all.length, 1);
  change(all[0]);
  fs.writeFileSync(record, JSON.stringify(rec));
}

// The record as if the folders it names (or only `root`) had been deleted since, and `dir` had got their numbers: Linux
// file systems use a number again. The entries are an hour old then, and `dir` is new. The name of a record that was put
// aside holds the number too.
function usedNumbers(record, dir, root) {
  const id = (d) => { const st = fs.statSync(d); return st.dev + ':' + st.ino; };
  const rec = read(record);
  const hit = Object.entries(rec.projects).filter(([k, e]) => e.applied && (!root || k === root));
  assert.ok(hit.length);
  for (const [key, e] of hit) {
    Object.assign(e.applied, { rootId: id(dir), at: new Date(Date.now() - 3600e3).toISOString() });
    if (fs.existsSync(path.join(dir, '.claude'))) e.applied.dirId = id(path.join(dir, '.claude'));
    if (!e.was) continue;
    delete rec.projects[key];
    rec.projects[key.replace(/ folder \d+/, ' folder ' + fs.statSync(dir).ino)] = e;
  }
  fs.writeFileSync(record, JSON.stringify(rec));
}

// What a command prints, and its exit code.
function run(mod, argv, o) {
  const log = console.log;
  const code = process.exitCode;
  const lines = [];
  console.log = (...a) => lines.push(a.join(' ').replace(/\x1b\[\d+m/g, ''));
  process.exitCode = undefined;
  try { mod.run(argv, o); return { text: lines.join('\n'), code: process.exitCode || 0 }; } finally { console.log = log; process.exitCode = code; }
}

// `uninstall` runs in a child whose home is the temporary one: in this process it would act on the real home.
function uninstall(r, components, env) {
  const code = 'process.stdout.write(JSON.stringify(require(' + JSON.stringify(require.resolve('../src/uninstall'))
    + ').uninstall(' + JSON.stringify({ components }) + ')))';
  const out = spawnSync(process.execPath, ['-e', code], {
    env: Object.assign({ PATH: '/usr/bin:/bin', HOME: r.home, USERPROFILE: r.home, CLAUDE_CONFIG_DIR: r.claudeDir }, env),
    cwd: r.home, encoding: 'utf8', timeout: 60000,
  });
  return Object.fromEntries(JSON.parse(out.stdout).map((x) => [x.key, x]));
}

// Runs `what` while `fs[name]` is `fake(real)`.
function patched(name, fake, what) {
  const real = fs[name];
  fs[name] = fake(real);
  try { return what(); } finally { fs[name] = real; }
}

const failsFor = (file) => (real) => (a, b) => {
  if (b === file) throw Object.assign(new Error('ENOSPC: no space left on device'), { code: 'ENOSPC' });
  return real(a, b);
};

test('G1: the CLI stays while a diet could not be restored', () => {
  const { r, p } = applied();
  const cli = path.join(r.home, '.cheaper', 'cli', 'bin', 'cheaper.js');
  r.put(cli, '// stand-in');
  fs.renameSync(p.dir, p.dir + '-away');
  let rows = uninstall(r, ['cli']);
  assert.equal(rows['mcp-diet'].ok, false);
  assert.equal(rows.cli.ok, false);
  assert.match(rows.cli.msg, /NOT removed.*`cheaper mcp restore`/);
  assert.ok(fs.existsSync(cli));
  assert.equal(M.restore(at(p, r.home, { forgetMissing: true })).ok, true);
  rows = uninstall(r, ['cli']);
  assert.equal(rows.cli.ok, true);
  assert.ok(!fs.existsSync(cli));
});

test('G2: a project behind a link to a volume that is not mounted keeps its record', () => {
  const r = R.rig({ mode: 'on' });
  const volume = path.join(r.home, 'volume');
  const p = project(r, path.join('volume', 'shop'));
  const link = path.join(r.home, 'shop-link');
  fs.symlinkSync(p.dir, link);
  const folder = path.join(r.claudeDir, 'projects', core.encode(link));
  for (let i = 0; i < 10; i++) p.write(path.join(folder, 's' + i + '.jsonl'), SESSION, i);
  M.sync(at(p, link));
  assert.deepEqual(off(p.file), [PT]);
  fs.renameSync(volume, volume + '-away');
  assert.equal(M.restore(at(p, r.home)).ok, false);
  assert.equal(M.recordCount(p.o), 1);
  fs.renameSync(volume + '-away', volume);
  assert.equal(M.restore(at(p, r.home)).ok, true);
  assert.equal(fs.existsSync(p.file), false);
});

test('G2: an empty folder in the place of a project (a mount point) keeps the record', () => {
  const { r, p } = applied();
  fs.renameSync(p.dir, p.dir + '-away');
  fs.mkdirSync(p.dir);
  const out = M.restore(at(p, r.home));
  assert.equal(out.ok, false);
  assert.match(out.results[0].reason, /not mounted/);
  fs.rmdirSync(p.dir);
  fs.renameSync(p.dir + '-away', p.dir);
  assert.equal(M.restore(at(p, r.home)).ok, true);
  assert.equal(fs.existsSync(p.file), false);
});

test('G2: nor is it the project when it has the number that the project has on its own disk', () => {
  const { r, p, record } = applied();
  fs.renameSync(p.dir, p.dir + '-away');
  fs.mkdirSync(p.dir);
  edit(record, (e) => { Object.assign(e.applied, { rootId: '1:' + fs.statSync(p.dir).ino, at: new Date(Date.now() + 1000).toISOString() }); });
  assert.equal(M.restore(at(p, r.home)).ok, false);
  assert.equal(M.recordCount(p.o), 1);
});

for (const [name, mod, entry] of DIETS) {
  test('G2: a sync inside such an empty folder does not take the entries for deleted: ' + name, () => {
    const { p } = appliedBoth();
    assert.match(entriesOf(p.file), entry);
    fs.renameSync(p.dir, p.dir + '-away');
    fs.mkdirSync(p.dir);
    mod.sync(p.o);
    fs.rmSync(p.dir, { recursive: true });
    fs.renameSync(p.dir + '-away', p.dir);
    mod.restore(p.o);
    assert.doesNotMatch(entriesOf(p.file), entry);
  });
}

test('G2: a project that only cannot be read is not forgotten', { skip: cannotLock }, () => {
  const { r, p } = applied(path.join('vault', 'shop'));
  const vault = path.join(r.home, 'vault');
  fs.chmodSync(vault, 0);
  let out;
  try { out = M.restore(at(p, r.home, { forgetMissing: true })); } finally { fs.chmodSync(vault, 0o700); }
  assert.deepEqual(out.results.map((x) => x.action), ['left']);
  assert.match(out.results[0].reason, /EACCES/);
  assert.equal(M.recordCount(p.o), 1);
});

test('G3: a restore while a sync still lists the history wins, on the first run and later', () => {
  const r = R.rig({ mode: 'on' });
  const p = project(r);
  for (const round of ['first', 'later']) {
    let hit = 0;
    const out = patched('readdirSync', (real) => (d, ...a) => {
      if (d === path.join(r.claudeDir, 'projects') && !hit++) M.restore(p.o);
      return real(d, ...a);
    }, () => M.sync(p.o));
    assert.ok(hit, round);
    assert.equal(out.skipped, 'changed', round);
    assert.equal(fs.existsSync(p.file), false, round);
    M.sync(p.o);
    assert.deepEqual(off(p.file), [PT], round);
  }
});

test('G4: a folder that got a used number does not take over another project\'s record', () => {
  const { r, p, record } = applied();
  fs.renameSync(p.dir, p.dir + '-away');
  const other = r.project('barn');
  r.put(other.file, { permissions: { allow: ['Read'] } });
  const st = fs.statSync(path.dirname(other.file));
  edit(record, (e) => { e.applied.dirId = st.dev + ':' + st.ino; });
  assert.equal(M.restore(other.o).ok, false);
  fs.renameSync(p.dir + '-away', p.dir);
  assert.equal(M.restore(p.o).ok, true);
  assert.equal(fs.existsSync(p.file), false);
});

test('G4: a renamed project is found although the device number changed', () => {
  const { p, record } = applied();
  edit(record, (e) => { for (const k of ['rootId', 'dirId']) e.applied[k] = '1:' + e.applied[k].split(':')[1]; });
  const moved = p.dir + '-renamed';
  fs.renameSync(p.dir, moved);
  assert.equal(M.restore(at(p, moved)).ok, true);
  assert.equal(fs.existsSync(local(moved)), false);
});

test('G4: a renamed project keeps the choices made at both places', () => {
  const r = R.rig({ mode: 'on' });
  const p = r.project('shop');
  p.sessions(10);
  M.keep('tide-tables', p.o);
  M.sync(p.o);
  assert.deepEqual(off(p.file), [PT]);
  const q = r.project('depot');
  M.keep(PT, q.o);
  fs.rmSync(q.dir, { recursive: true });
  fs.renameSync(p.dir, q.dir);
  M.sync(q.o);
  assert.deepEqual(M.loadRecord(M.resolvePaths(q.o)).projects[q.dir].keep.sort(), [PT, 'tide-tables']);
  assert.deepEqual(off(q.file), []);
});

test('G4: a project that was copied back from a backup is found again after a rename', () => {
  const { p } = applied();
  fs.cpSync(p.dir, p.dir + '-copy', { recursive: true });
  fs.rmSync(p.dir, { recursive: true });
  fs.renameSync(p.dir + '-copy', p.dir);
  M.sync(p.o);
  const moved = p.dir + '-renamed';
  fs.renameSync(p.dir, moved);
  assert.equal(M.restore(at(p, moved)).ok, true);
  assert.equal(fs.existsSync(local(moved)), false);
});

test('G4: keep works through another path to the same project', () => {
  const { p } = applied();
  const link = p.dir + '-link';
  fs.symlinkSync(p.dir, link);
  M.keep('tide-tables', p.o);
  assert.equal(M.keep(PT, at(p, link)).ok, true);
  assert.equal(fs.existsSync(p.file), false);
  assert.equal(M.recordCount(p.o), 0);
  assert.deepEqual(M.loadRecord(M.resolvePaths(p.o)).projects[p.dir].keep, ['tide-tables']);
});

test('G4: status in a renamed project shows Cheaper\'s own entries as its own', () => {
  const { p } = appliedBoth();
  const moved = p.dir + '-renamed';
  fs.renameSync(p.dir, moved);
  const server = M.status(at(p, moved)).servers.find((s) => s.name === PT);
  assert.equal(server.excluded, true, server.verdict);
  const rule = rules.status(at(p, moved)).rules.find((x) => x.name === 'billing-steps');
  assert.equal(rule.excluded, true, rule.verdict);
});

for (const [how, born] of [['', (st) => st.birthtimeMs], [' (creation times are 0)', () => 0], [' (creation times are those of the last change)', (st) => st.ctimeMs]]) {
  test('G4: an entry the user deleted in a renamed project is not added again' + how, () => {
    const { r, p } = applied();
    const q = project(r, 'depot');
    fs.rmSync(q.dir, { recursive: true });
    fs.renameSync(p.dir, q.dir);
    fs.writeFileSync(q.file, '{}\n');
    patched('statSync', (real) => (...a) => { const st = real(...a); if (st) st.birthtimeMs = born(st); return st; }, () => M.sync(q.o));
    assert.deepEqual(off(q.file), []);
    assert.deepEqual(M.loadRecord(M.resolvePaths(q.o)).projects[q.dir].declined, [PT]);
  });
}

test('G5: a renamed project is still restored when a new folder took its old path', () => {
  const { r, p } = applied();
  const moved = p.dir + '-old';
  fs.renameSync(p.dir, moved);
  const clone = project(r);
  assert.equal(clone.dir, p.dir);
  const out = M.restore(at(p, r.home));
  assert.equal(out.ok, false, 'nothing was restored, so nothing may say so');
  assert.match(out.results[0].reason, /another folder is at its path now/);
  assert.equal(M.recordCount(p.o), 1);
  fs.rmSync(clone.dir, { recursive: true });
  assert.match(M.restore(at(p, r.home)).results[0].reason, /the project folder is not there/);
  assert.equal(M.restore(at(p, moved)).ok, true);
  assert.equal(fs.existsSync(local(moved)), false);
  assert.equal(M.recordCount(p.o), 0);
});

test('G5: a sync in the new folder starts afresh, and both are restored', () => {
  const { r, p } = applied();
  const moved = p.dir + '-old';
  fs.renameSync(p.dir, moved);
  const clone = project(r);
  M.sync(clone.o);
  assert.deepEqual(off(clone.file), [PT], 'the user deleted nothing here');
  assert.deepEqual(M.loadRecord(M.resolvePaths(p.o)).projects[p.dir].declined || [], []);
  assert.equal(M.restore(at(p, moved)).ok, true);
  assert.equal(fs.existsSync(local(moved)), false);
  assert.equal(fs.existsSync(clone.file), false);
});

test('G5: a project that is back at its old path is restored from anywhere', () => {
  const { r, p } = applied();
  const moved = p.dir + '-old';
  fs.renameSync(p.dir, moved);
  const clone = project(r);
  M.keep('tide-tables', clone.o);
  assert.equal(M.restore(at(p, r.home)).ok, false);
  fs.renameSync(clone.dir, p.dir + '-clone');
  fs.renameSync(moved, p.dir);
  assert.equal(M.restore(at(p, r.home)).ok, true);
  assert.equal(fs.existsSync(p.file), false);
  assert.equal(M.recordCount(p.o), 0);
  assert.deepEqual(M.loadRecord(M.resolvePaths(p.o)).projects[p.dir].keep, ['tide-tables']);
});

test('G5: a choice made in the new folder does not follow the renamed project', () => {
  const { r, p } = applied();
  const moved = p.dir + '-old';
  fs.renameSync(p.dir, moved);
  const clone = project(r);
  M.keep('tide-tables', clone.o);
  fs.rmSync(clone.dir, { recursive: true });
  assert.equal(M.restore(at(p, r.home)).ok, false);
  assert.equal(M.restore(at(p, moved)).ok, true);
  assert.equal(M.loadRecord(M.resolvePaths(p.o)).projects[moved].keep, undefined);
});

test('G5: two projects that changed places each get their own record back', () => {
  const r = R.rig({ mode: 'on' });
  const a = project(r, 'app');
  const b = project(r, 'app-new');
  M.sync(a.o);
  M.sync(b.o);
  const old = a.dir + '-old';
  fs.renameSync(a.dir, old);
  fs.renameSync(b.dir, a.dir);
  for (const dir of [a.dir, old]) M.restore(at(a, dir));
  assert.deepEqual([a.dir, old].filter((d) => fs.existsSync(local(d))), []);
  assert.equal(M.recordCount(a.o), 0);
});

for (const [title, used] of [['G5: a note about the file of the renamed project does not count for the new folder\'s own file', false],
  ['G18: nor does it when the new folder has the number of a deleted one', true]]) {
  test(title, () => {
    const r = R.rig({ mode: 'on' });
    r.env.CHEAPER_RULE_DIET = 'on';
    r.put(path.join(r.claudeDir, 'rules', 'billing-steps.md'), RULE);
    const p = project(r);
    rules.sync(p.o);
    assert.equal(read(p.file).claudeMdExcludes.length, 1);
    fs.renameSync(p.dir, p.dir + '-old');
    const clone = project(r);
    r.put(clone.file, '{}\n');
    if (used) usedNumbers(rules.resolvePaths(p.o).record, clone.dir);
    M.sync(clone.o);
    assert.deepEqual(off(clone.file), [PT]);
    M.restore(clone.o);
    assert.equal(fs.existsSync(clone.file) && fs.readFileSync(clone.file, 'utf8'), '{}\n');
  });
}

test('G5: the same project is still told from another one', () => {
  // Its `.claude` folder was deleted by hand: nothing is left to restore.
  const a = applied();
  fs.rmSync(path.dirname(a.p.file), { recursive: true });
  assert.equal(M.restore(a.p.o).ok, true);
  assert.equal(M.recordCount(a.p.o), 0);
  // It was put back from a copy: another folder number, and the entry is there.
  const b = applied();
  fs.cpSync(b.p.dir, b.p.dir + '-copy', { recursive: true });
  fs.rmSync(b.p.dir, { recursive: true });
  fs.renameSync(b.p.dir + '-copy', b.p.dir);
  assert.equal(M.restore(b.p.o).ok, true);
  assert.equal(fs.existsSync(b.p.file), false);
  // A record of an older version, without the folder's number, still works.
  const c = applied();
  edit(c.record, (e) => { delete e.applied.rootId; });
  assert.equal(M.restore(c.p.o).ok, true);
  assert.equal(fs.existsSync(c.p.file), false);
});

for (const [what, remove] of [['settings file', (dir) => fs.rmSync(local(dir))],
  ['`.claude` folder', (dir) => fs.rmSync(path.join(dir, '.claude'), { recursive: true })]]) {
  test('G17: a renamed project whose ' + what + ' the user deleted is still known', () => {
    const { r, p } = appliedBoth();
    const q = project(r, 'depot');
    fs.rmSync(q.dir, { recursive: true });
    fs.renameSync(p.dir, q.dir);
    remove(q.dir);
    core.sync([rules.DIET, M.DIET], q.o);
    assert.equal(fs.existsSync(q.file), false, 'the user deleted both entries');
    for (const d of [M, rules]) {
      assert.equal(d.restore(q.o).ok, true);
      assert.equal(d.recordCount(q.o), 0);
    }
  });
}

test('G17: a project folder that is empty now is not taken for a mount point', () => {
  const { r, p } = applied();
  for (const name of fs.readdirSync(p.dir)) fs.rmSync(path.join(p.dir, name), { recursive: true });
  assert.equal(M.restore(at(p, r.home)).ok, true);
  assert.equal(M.recordCount(p.o), 0);
});

test('G18: a project that was deleted and cloned again starts afresh, also with the number of the old folder', (t) => {
  const { r, p, record } = applied();
  for (const records of [2, 3]) {
    const before = fs.statSync(p.dir).ino;
    fs.rmSync(p.dir, { recursive: true });
    const clone = project(r);
    t.diagnostic('this file system used the number ' + (fs.statSync(p.dir).ino === before ? 'again' : 'once'));
    usedNumbers(record, clone.dir);
    M.sync(clone.o);
    assert.deepEqual(off(clone.file), [PT], 'the user deleted nothing here');
    assert.equal(M.recordCount(p.o), records, 'the old folder may be on another disk, with its entries');
  }
  assert.equal(M.restore(p.o).ok, false);
  assert.equal(fs.existsSync(p.file), false);
  assert.equal(M.restore(at(p, r.home, { forgetMissing: true })).results.length, 2);
  assert.equal(M.recordCount(p.o), 0);
});

for (const [title, both, born] of [['the numbers of a deleted one', true, (st) => st.birthtimeMs], ['the number of a deleted one, where creation times are 0,', false, () => 0]]) {
  test('G18: a new project with ' + title + ' does not take over its record', () => {
    const { r, p, record } = applied();
    fs.renameSync(p.dir, p.dir + '-away');
    const barn = project(r, 'barn');
    if (both) r.put(barn.file, '{}\n');
    usedNumbers(record, barn.dir);
    patched('statSync', (real) => (...a) => { const st = real(...a); if (st) st.birthtimeMs = born(st); return st; }, () => M.sync(barn.o));
    assert.deepEqual(off(barn.file), [PT], 'the user deleted nothing here');
    assert.equal(M.recordCount(p.o), 2);
  });
}

test('G18: a project put back from a copy is not taken for a deleted one that had its number', () => {
  const r = R.rig({ mode: 'on' });
  const [a, b] = ['app', 'barn'].map((n) => project(r, n));
  for (const x of [a, b]) M.sync(x.o);
  fs.rmSync(b.dir, { recursive: true });
  fs.cpSync(a.dir, a.dir + '-copy', { recursive: true });
  fs.rmSync(a.dir, { recursive: true });
  fs.renameSync(a.dir + '-copy', a.dir);
  usedNumbers(M.resolvePaths(a.o).record, a.dir, b.dir);
  M.restore(a.o);
  assert.equal(fs.existsSync(a.file), false, 'its own entry is on record and taken back');
  const left = Object.entries(M.loadRecord(M.resolvePaths(a.o)).projects).filter(([, e]) => e.applied).map(([k]) => k);
  assert.deepEqual(left, [b.dir], 'the record of the deleted project is the one that stays');
});

for (const numbers of ['new', 'the old']) {
  test('G18: what the user deletes in a project that was put back from a copy stays deleted, with ' + numbers + ' numbers', () => {
    const { p, record } = applied();
    edit(record, (e) => { e.applied.at = new Date(Date.now() - 3600e3).toISOString(); });
    fs.cpSync(p.dir, p.dir + '-copy', { recursive: true });
    fs.rmSync(p.dir, { recursive: true });
    fs.renameSync(p.dir + '-copy', p.dir);
    if (numbers === 'the old') usedNumbers(record, p.dir);
    M.sync(p.o);
    fs.writeFileSync(p.file, '{}\n');
    M.sync(p.o);
    assert.deepEqual(off(p.file), []);
    assert.equal(M.recordCount(p.o), 0);
  });
}

test('G18: a record without the folder\'s number goes by its age', () => {
  const { r, p, record } = applied();
  edit(record, (e) => { delete e.applied.rootId; e.applied.at = new Date(Date.now() - 3600e3).toISOString(); });
  const moved = p.dir + '-old';
  fs.renameSync(p.dir, moved);
  project(r);
  assert.equal(M.restore(p.o).ok, false, 'nothing was restored, so nothing may say so');
  assert.equal(M.restore(at(p, moved)).ok, true);
  assert.equal(fs.existsSync(local(moved)), false);
});

for (const [name, mod, entry] of DIETS) {
  test('G6: a moved project is not sent to --forget-missing, and what is forgotten is named: ' + name, () => {
    const { r, p } = appliedBoth();
    fs.renameSync(p.dir, p.dir + '-renamed');
    const first = run(mod, ['restore'], at(p, r.home));
    assert.equal(first.code, 1);
    assert.match(first.text, /renamed or moved, run `cheaper (mcp|rules) restore` inside it/);
    const forgot = run(mod, ['restore', '--forget-missing'], at(p, r.home));
    assert.equal(forgot.code, 0);
    assert.match(forgot.text, entry);
    assert.doesNotMatch(forgot.text, /restored|load them/);
  });

  test('G7: a sync that could not restore a project says so: ' + name, () => {
    for (const mode of ['off', 'shadow']) {
      const { p } = appliedBoth();
      fs.writeFileSync(p.file, '{ broken');
      const out = run(mod, ['sync'], Object.assign({}, p.o, { env: { CHEAPER_MCP_DIET: mode, CHEAPER_RULE_DIET: mode } }));
      assert.match(out.text, /✗ .*not valid JSON/, mode);
      assert.equal(out.code, 1, mode);
      assert.equal(mod.recordCount(p.o), 1, mode);
    }
  });
}

test('G8: uninstalling one diet says that the switch is still on', () => {
  const on = { CHEAPER_MCP_DIET: 'on' };
  assert.match(uninstall(applied().r, ['mcp-diet'], on)['mcp-diet'].msg, /switch is still on/);
  assert.doesNotMatch(uninstall(applied().r, ['mcp-diet', 'cli'], on)['mcp-diet'].msg, /switch/);
  assert.doesNotMatch(uninstall(applied().r, ['mcp-diet'])['mcp-diet'].msg, /switch is/);
});

test('G9: a failed write leaves no copy of the settings behind', () => {
  const { p } = applied();
  fs.writeFileSync(p.file, JSON.stringify(Object.assign(read(p.file), { env: { TOKEN: 'planted' } }), null, 2));
  const out = patched('renameSync', failsFor(p.file), () => M.restore(p.o));
  assert.equal(out.ok, false);
  assert.deepEqual(fs.readdirSync(path.dirname(p.file)), ['settings.local.json']);
});

test('G9, G10: a first write that fails leaves nothing behind and is reported', () => {
  const p = project(R.rig({ mode: 'on' }));
  let out;
  assert.doesNotThrow(() => { out = patched('renameSync', failsFor(p.file), () => M.sync(p.o)); });
  assert.match(out.refused, /could not be written \(ENOSPC\)/);
  assert.equal(fs.existsSync(path.dirname(p.file)), false);
  assert.equal(M.recordCount(p.o), 0);
});

test('G10: a later write that fails keeps the entries that were on record', () => {
  const { r, p } = appliedBoth();
  const text = fs.readFileSync(p.file, 'utf8');
  r.put(path.join(r.claudeDir, 'rules', 'night-shift.md'), '`lamp_oil` `dockGate` `tide.table`\n');
  const out = patched('renameSync', failsFor(p.file), () => rules.sync(p.o));
  assert.equal(out.rules.find((x) => x.name === 'night-shift').verdict, 'candidate');
  assert.match(out.refused, /could not be written/);
  assert.deepEqual(rules.loadRecord(rules.resolvePaths(p.o)).projects[p.dir].applied.names, ['billing-steps']);
  assert.equal(fs.readFileSync(p.file, 'utf8'), text);
  rules.restore(p.o);
  M.restore(p.o);
  assert.equal(fs.existsSync(p.file), false);
});

test('G10: a project that cannot be written stops neither diet', { skip: cannotLock }, () => {
  const r = R.rig({ mode: 'on' });
  r.env.CHEAPER_RULE_DIET = 'on';
  r.put(path.join(r.claudeDir, 'rules', 'billing-steps.md'), RULE);
  const p = project(r);
  let out;
  fs.chmodSync(p.dir, 0o500);
  try { assert.doesNotThrow(() => { out = core.sync([rules.DIET, M.DIET], p.o); }); } finally { fs.chmodSync(p.dir, 0o700); }
  for (const x of out) assert.match(x.refused, /could not be written \(EACCES\)/);
});

test('G10: keep is stored although the project cannot be written', { skip: cannotLock }, () => {
  const { p } = applied();
  let out;
  fs.chmodSync(path.dirname(p.file), 0o500);
  try { assert.doesNotThrow(() => { out = run(M, ['keep', PT], p.o); }); } finally { fs.chmodSync(path.dirname(p.file), 0o700); }
  assert.match(out.text, /parcel-tracker is kept here$/m);
  assert.match(out.text, /✗ .*could not be written \(EACCES\)/);
  assert.equal(out.code, 1);
  assert.deepEqual(M.loadRecord(M.resolvePaths(p.o)).projects[p.dir].keep, [PT]);
});

test('G11: an edit made while an empty file is about to be removed is kept', () => {
  const { p } = applied();
  const theirs = '{"model":"x"}';
  let reads = 0;
  // Claude Code writes the file right after the restore read it (the read before that checks the keys).
  const out = patched('readFileSync', (real) => (f, ...a) => {
    const text = real(f, ...a);
    if (f === p.file && ++reads === 2) fs.writeFileSync(p.file, theirs);
    return text;
  }, () => M.restore(p.o));
  assert.ok(reads >= 2);
  assert.equal(fs.existsSync(p.file) && fs.readFileSync(p.file, 'utf8'), theirs);
  assert.equal(out.ok, false);
  assert.equal(M.restore(p.o).ok, true);
  assert.equal(fs.readFileSync(p.file, 'utf8'), theirs);
});

test('G12: every project keeps its own backups', () => {
  const r = R.rig();
  const P = M.resolvePaths(r.project().o);
  const files = (d) => fs.readdirSync(d, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? files(path.join(d, e.name)) : [path.join(d, e.name)]));
  const save = (file, text) => { r.put(file, text); assert.equal(core.writeSettings(P, file, { model: 'new' }, { exists: true, text }), true); };
  for (let i = 0; i < 25; i++) save(local(path.join(r.home, 'q' + i)), '{"model":"project-' + i + '"}');
  const texts = files(P.backups).map((f) => fs.readFileSync(f, 'utf8'));
  assert.deepEqual([...Array(25).keys()].filter((i) => !texts.includes('{"model":"project-' + i + '"}')), []);
  // One project's edits are still capped, and the user-level file (rule compaction) stays where it was.
  for (let i = 0; i < 25; i++) { save(local(path.join(r.home, 'q0')), '{"model":"again-' + i + '"}'); Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 2); }
  assert.equal(files(P.backups).filter((f) => fs.readFileSync(f, 'utf8').includes('again-')).length, 20);
  save(path.join(r.claudeDir, 'settings.json'), '{"model":"user"}');
  assert.equal(fs.readdirSync(P.backups).filter((n) => n.startsWith('settings.json.')).length, 1);
});

test('G13: unkeep takes the names keep takes, and refuses one that was never kept', () => {
  const r = R.rig({ mode: 'on' });
  r.put(path.join(r.claudeDir, 'rules', 'deep', 'billing-steps.md'), RULE);
  const p = r.project();
  rules.keep('billing-steps', p.o);
  const kept = () => rules.loadRecord(rules.resolvePaths(p.o)).keep;
  assert.deepEqual(kept(), ['deep/billing-steps']);
  assert.equal(M.unkeep(PT, p.o).ok, false, 'without a record nothing is kept');
  assert.equal(rules.unkeep('biling-steps', p.o).ok, false);
  assert.equal(rules.unkeep('billing-steps', p.o).ok, true);
  assert.deepEqual(kept(), []);
  M.keep(PT, p.o);
  assert.equal(M.unkeep('parcel-trakcer', p.o).ok, false);
  assert.equal(M.unkeep('parcel tracker', p.o).ok, true);
});

test('G15: a sync whose CLI was uninstalled meanwhile writes nothing', () => {
  const p = project(R.rig({ mode: 'on' }));
  const copy = path.join(path.dirname(p.dir), 'cli-copy');
  fs.cpSync(path.join(__dirname, '..', 'src'), copy, { recursive: true });
  const installed = require(path.join(copy, 'mcp_diet.js'));
  const out = installed.sync(Object.assign({}, p.o, { beforeWrite: () => fs.rmSync(copy, { recursive: true }) }));
  assert.equal(out.skipped, 'removed');
  assert.equal(fs.existsSync(p.file), false);
});

test('M1: a size is the names and instructions of one session, each counted once', () => {
  const tool = (n) => 'mcp__parcel-tracker__' + n;
  const tools = (...n) => ({ type: 'attachment', attachment: { type: 'deferred_tools_delta', addedNames: n.map(tool) } });
  const block = R.instructions(PT, 'y'.repeat(350));
  const size = (...records) => {
    const p = R.rig().project();
    p.sessions(2, records.concat(R.prose('hello')));
    return M.sync(p.o).servers.find((s) => s.name === PT).tokens;
  };
  const want = (extra, ...n) => Math.ceil((extra + n.map((x) => tool(x).length).reduce((a, b) => a + b, 0)) / 3.5);
  assert.equal(size(tools('find'), tools('find'), tools('find')), want(0, 'find'));
  assert.equal(size(tools('find', 'list', 'add')), want(0, 'find', 'list', 'add'));
  assert.equal(size(tools('find'), block, tools('find', 'list'), block), want(350, 'find', 'list'));
});

test('M3: an agent file names its servers in every form a list can take', () => {
  const names = [PT, 'tide-tables', 'lamp-post', 'dock #4'];
  const r = R.rig({ servers: names });
  r.put(path.join(r.claudeDir, 'settings.json'), { enabledPlugins: { 'kit@shelf': true } });
  const p = r.project();
  p.sessions(10, [R.had(...names), R.instructions('plugin:kit:star-chart'), R.prose('hello')]);
  assert.equal(R.verdicts(M.sync(p.o))[PT], 'candidate');
  r.put(path.join(r.claudeDir, 'agents', 'a.md'), ['---', 'name: a', 'mcpServers:', '  - ' + PT + ' # our depot', '  - "tide-tables" # ours',
    '  - lamp-post:', '      type: stdio', '  - "dock #4"', '  - plugin:kit:star-chart', '---', 'body', ''].join('\r\n'));
  const v = R.verdicts(M.sync(p.o));
  assert.deepEqual(Object.keys(v).filter((n) => v[n] !== 'named in your settings'), []);
  assert.equal(Object.keys(v).length, 5);
});

for (const [name, mod] of DIETS) {
  test('G16: an entry the user deleted stays away after 90 days without the project: ' + name, () => {
    const { r, p } = appliedBoth();
    fs.writeFileSync(p.file, '{}\n');
    mod.sync(p.o);
    const declined = () => (mod.loadRecord(mod.resolvePaths(p.o)).projects[p.dir] || {}).declined;
    const names = declined();
    assert.equal(names.length, 1);
    mod.sync(Object.assign({}, r.project('other-app').o, { now: p.o.now + 91 * R.DAY }));
    assert.deepEqual(declined(), names);
  });
}

// ---------------------------------------------------------------------------- fixes of step 2 that had no test

test('step 2: a lock whose process has ended is taken over, and a live lock moved by mistake is put back', () => {
  const file = path.join(R.rig().home, 'x.lock');
  const ended = spawnSync(process.execPath, ['-e', '']).pid;
  const lock = (pid) => JSON.stringify({ pid, at: Date.now(), token: 'of-' + pid });
  fs.writeFileSync(file, lock(ended));
  const release = core.tryLock(file, 100000);
  assert.ok(release);
  release();
  // Between the read and the move, another process takes the ended one's lock over.
  fs.writeFileSync(file, lock(ended));
  const live = lock(process.pid);
  const got = patched('renameSync', (real) => (a, b) => { if (a === file) fs.writeFileSync(file, live); return real(a, b); },
    () => core.tryLock(file, 100000));
  assert.equal(got, null);
  assert.equal(fs.readFileSync(file, 'utf8'), live);
  assert.deepEqual(fs.readdirSync(path.dirname(file)).filter((n) => n.includes('.stale-')), []);
});

for (const [name, mod] of DIETS) {
  test('step 2: the scan state of a project not seen for 90 days goes, a newer one stays: ' + name, () => {
    const r = R.rig();
    r.env.CHEAPER_RULE_DIET = 'shadow';
    const p = r.project();
    p.sessions(10);
    mod.sync(p.o);
    const scan = mod.resolvePaths(p.o).scan;
    const doc = read(scan);
    for (const age of [89, 91]) doc.roots['/seen-' + age] = Object.assign({}, doc.roots[p.dir], { at: p.o.now - age * R.DAY });
    fs.writeFileSync(scan, JSON.stringify(doc));
    mod.sync(p.o);
    assert.deepEqual(Object.keys(read(scan).roots).sort(), ['/seen-89', p.dir].sort());
  });

  test('step 2: --restore-only restores and scans nothing: ' + name, () => {
    const { p } = appliedBoth();
    const scan = mod.resolvePaths(p.o).scan;
    const before = fs.readFileSync(scan, 'utf8');
    p.session(50, [R.prose('a new session')], 0);
    const out = run(mod, ['sync', '--restore-only'], Object.assign({}, p.o, { env: { CHEAPER_MCP_DIET: 'shadow', CHEAPER_RULE_DIET: 'shadow' } }));
    assert.equal(mod.recordCount(p.o), 0);
    assert.match(out.text, /restored the (rules|servers) in 1 project/);
    assert.equal(fs.readFileSync(scan, 'utf8'), before);
  });

  test('step 2: a restore says that the switch is still on: ' + name, () => {
    const { p } = appliedBoth();
    assert.match(run(mod, ['restore'], p.o).text, /the switch is still on/);
    const shadow = Object.assign({}, p.o, { env: { CHEAPER_MCP_DIET: 'shadow', CHEAPER_RULE_DIET: 'shadow' } });
    assert.doesNotMatch(run(mod, ['restore'], shadow).text, /still on/);
  });
}

test('step 2: the rule diet too has its record on disk before the settings file is written', () => {
  const { r, p } = applied();
  withRule(r, 'on');
  let onRecord = null;
  patched('renameSync', (real) => (a, b) => { if (b === p.file) onRecord = rules.recordCount(p.o); return real(a, b); }, () => rules.sync(p.o));
  assert.equal(read(p.file).claudeMdExcludes.length, 1);
  assert.equal(onRecord, 1);
});

test('step 2: keep refuses a name that means no rule', () => {
  const { p } = appliedBoth();
  assert.match(rules.keep('biling-steps', p.o).error, /no rule called biling-steps; rules: billing-steps/);
  assert.equal(read(p.file).claudeMdExcludes.length, 1);
});

test('step 2: a rule that is at another path now gets its new path, and the old one goes', () => {
  const { p } = appliedBoth();
  const f = rules.resolvePaths(p.o).record;
  const now = read(p.file).claudeMdExcludes[0];
  const old = '/elsewhere/rules/billing-steps.md';
  fs.writeFileSync(f, fs.readFileSync(f, 'utf8').split(now).join(old));
  fs.writeFileSync(p.file, fs.readFileSync(p.file, 'utf8').split(now).join(old));
  rules.sync(p.o);
  assert.deepEqual(read(p.file).claudeMdExcludes, [now]);
  assert.deepEqual(read(f).projects[p.dir].applied.paths, [now]);
});

test('step 2: a skill in a linked folder, a denied server and a deny pattern count; a broken settings file stops the verdict', () => {
  const verdict = (prepare) => {
    const r = R.rig();
    const p = r.project();
    p.sessions(10);
    prepare(r, path.join(r.claudeDir, 'settings.json'));
    return R.verdicts(M.sync(p.o))[PT];
  };
  assert.equal(verdict(() => {}), 'candidate');
  assert.equal(verdict((r) => {
    r.put(path.join(r.home, 'dotfiles', 'kit', 'SKILL.md'), 'Call mcp__parcel-tracker__find first.\n');
    fs.mkdirSync(path.join(r.claudeDir, 'skills'));
    fs.symlinkSync(path.join(r.home, 'dotfiles', 'kit'), path.join(r.claudeDir, 'skills', 'kit'));
  }), 'named in your settings');
  assert.equal(verdict((r, f) => r.put(f, { deniedMcpServers: [{ serverName: PT }] })), 'already off');
  assert.equal(verdict((r, f) => r.put(f, { permissions: { deny: ['mcp__parcel*'] } })), 'already off');
  assert.equal(verdict((r, f) => r.put(f, '{ broken')), 'not checked');
});

test('step 2: a record that a stopped run left before its write is not read as deleted by the user', () => {
  const { p, record } = applied();
  edit(record, (e) => { e.applied.pending = true; });
  fs.writeFileSync(p.file, '{}\n');
  M.sync(p.o);
  assert.deepEqual(off(p.file), [PT]);
  assert.deepEqual(M.loadRecord(M.resolvePaths(p.o)).projects[p.dir].declined || [], []);
});

test('step 2: uninstalling only the plugin restores the diets', () => {
  const { r, p } = appliedBoth();
  const rows = uninstall(r, ['plugin']);
  assert.equal(rows['mcp-diet'].ok && rows['rule-diet'].ok, true);
  assert.equal(fs.existsSync(p.file), false);
});

const USED = [R.call('mcp__parcel-tracker__find'), R.prose('see `ledger_export`')];

for (const [name, mod] of DIETS) {
  test('step 2: history that cannot be listed or read makes no candidate, and what was seen there still counts: ' + name, { skip: cannotLock }, () => {
    // A folder that cannot be listed, one whose files cannot be looked at, and a transcript that cannot be opened.
    for (const [what, mode] of [['folder', 0], ['folder', 0o400], ['file', 0]]) {
      const p = withRule(R.rig(), 'shadow').project();
      p.sessions(10);
      const file = p.write(path.join(p.folder + '--claude-worktrees-lane', 's.jsonl'), USED, 0);
      const target = what === 'file' ? file : path.dirname(file);
      const locked = () => {
        const open = fs.statSync(target).mode & 0o777;
        fs.chmodSync(target, mode);
        try { return verdictOf(mod, p); } finally { fs.chmodSync(target, open); }
      };
      const label = what + ' with mode ' + mode.toString(8);
      assert.equal(locked(), 'still reading', label);
      assert.equal(verdictOf(mod, p), 'used', label);
      assert.equal(locked(), 'used', label);
    }
  });
}

for (const [name, mod] of DIETS) {
  test('step 2: the history of a removed worktree still counts: ' + name, () => {
    const r = withRule(R.rig(), 'shadow');
    const p = project(r);
    R.git(p.dir, 'commit', '-q', '--allow-empty', '-m', 'first');
    const lane = path.join(r.home, 'elsewhere', 'lane');
    R.git(p.dir, 'worktree', 'add', '-q', lane);
    p.write(path.join(r.claudeDir, 'projects', core.encode(lane), 's.jsonl'), USED, 0);
    assert.equal(verdictOf(mod, p), 'used');
    R.git(p.dir, 'worktree', 'remove', lane);
    assert.equal(verdictOf(mod, p), 'used');
  });
}

test('step 2: a plugin\'s server is switched off by a deny entry, and keep takes its short name when only one has it', () => {
  const r = R.rig({ mode: 'on' });
  const kit = path.join(r.home, 'kit');
  r.put(path.join(r.claudeDir, 'settings.json'), { enabledPlugins: { 'kit@shelf': true } });
  r.put(path.join(r.claudeDir, 'plugins', 'installed_plugins.json'), { plugins: { 'kit@shelf': [{ installPath: kit }] } });
  r.put(path.join(kit, '.mcp.json'), { mcpServers: { 'star-chart': { command: '/opt/invented/bin' } } });
  const p = project(r);
  p.sessions(10, [R.had(PT), R.call('mcp__parcel-tracker__find'), R.instructions('plugin:kit:star-chart')]);
  M.sync(p.o);
  assert.deepEqual(read(p.file).permissions, { deny: ['mcp__plugin_kit_star-chart'] });
  M.restore(p.o);
  assert.equal(fs.existsSync(p.file), false);
  M.sync(p.o);
  assert.equal(M.keep('star chart', p.o).ok, true);
  assert.equal(fs.existsSync(p.file), false);
  assert.deepEqual(M.loadRecord(M.resolvePaths(p.o)).projects[p.dir].keep, ['plugin:kit:star-chart']);
  p.session(60, [R.instructions('claude.ai Star Chart')], 0);
  M.sync(p.o);
  assert.match(M.keep('star chart', p.o).error, /no MCP server called star chart/, 'two servers have that name now');
});

test('step 2: an edit made just before the settings file is replaced is kept', () => {
  const theirs = '{"model":"theirs"}';
  for (const before of [null, '{"model":"mine"}']) {
    const r = R.rig({ mode: 'on' });
    const p = project(r);
    if (before) r.put(p.file, before);
    // Claude Code writes the file while Cheaper's new text is still in its temporary file.
    const out = patched('writeFileSync', (real) => (f, ...a) => {
      real(f, ...a);
      if (String(f).startsWith(p.file + '.cheaper-tmp-')) real(p.file, theirs);
    }, () => M.sync(p.o));
    assert.match(out.refused, /changed while it was being written/);
    assert.equal(fs.readFileSync(p.file, 'utf8'), theirs);
    assert.deepEqual(fs.readdirSync(path.dirname(p.file)), ['settings.local.json']);
    assert.equal(M.recordCount(p.o), 0);
  }
});

test('step 2: a run started by the hook stops reading after 120 seconds, one by hand reads on', () => {
  const p = R.rig().project();
  p.sessions(10);
  const verdict = (auto) => {
    let t = 0;                                         // every look at the clock takes 20 seconds
    return R.verdicts(M.sync(Object.assign({}, p.o, { auto, clock: () => (t += 20000) })))[PT];
  };
  assert.equal(verdict(true), 'still reading');
  assert.equal(verdict(false), 'candidate');
});

// Lines that no test held (step 4 left them open): what `status` and the second listing see, and the text of `cheaper mcp`.

for (const [name, mod] of DIETS) {
  test('step 4: status counts a removed worktree: ' + name, () => {
    const r = withRule(R.rig(), 'shadow');
    const p = project(r);
    R.git(p.dir, 'commit', '-q', '--allow-empty', '-m', 'first');
    const lane = path.join(r.home, 'elsewhere', 'lane');
    R.git(p.dir, 'worktree', 'add', '-q', lane);
    p.write(path.join(r.claudeDir, 'projects', core.encode(lane), 's.jsonl'), USED, 0);
    assert.equal(verdictOf(mod, p), 'used');
    R.git(p.dir, 'worktree', 'remove', lane);
    const s = mod.status(p.o);
    assert.equal(mod === M ? R.verdicts(s)[PT] : s.rules.find((x) => x.name === 'billing-steps').verdict, 'used');
  });
}

test('step 4: history that cannot be listed at the first look makes no candidate, though the second look can', { skip: cannotLock }, () => {
  const p = project(R.rig());
  const folder = path.dirname(p.write(path.join(p.folder + '--claude-worktrees-lane', 's.jsonl'), [R.prose('hello')], 0));
  const open = fs.statSync(folder).mode & 0o777;
  fs.chmodSync(folder, 0);
  let first;
  try { first = M.sync(Object.assign({}, p.o, { beforeWrite: () => fs.chmodSync(folder, open) })); } finally { fs.chmodSync(folder, open); }
  assert.equal(R.verdicts(first)[PT], 'still reading');
  assert.equal(R.verdicts(M.sync(p.o))[PT], 'candidate');
});

test('step 4: cheaper mcp text: a switched-off server, the candidate count and how to get it back', () => {
  const { p } = applied();
  const text = M.render(M.status(p.o));
  assert.match(text, /parcel-tracker +off here/);
  assert.ok(text.includes('candidates so far: 1, used afterwards: 0'), text);
  assert.ok(text.includes('a switched-off server cannot show a call'), text);
});

test('step 4: cheaper mcp text: why nothing is switched off, and that there is no server', () => {
  const r = R.rig({ mode: 'on' });
  const p = r.project();
  R.git(p.dir, 'init', '-q');
  p.sessions(10, SESSION);
  const refused = M.sync(p.o);
  assert.ok(refused.refused, 'the settings file is not ignored by git, so nothing may be added');
  assert.ok(M.render(refused).includes('nothing is switched off here: ' + refused.refused));
  assert.ok(M.render(M.status(R.rig({ servers: [] }).project().o)).includes('no MCP servers seen'));
});

test('step 4: cheaper mcp text: a denied plugin server still sends its instructions', () => {
  const r = R.rig({ mode: 'on' });
  const kit = path.join(r.home, 'kit');
  r.put(path.join(r.claudeDir, 'settings.json'), { enabledPlugins: { 'kit@shelf': true } });
  r.put(path.join(r.claudeDir, 'plugins', 'installed_plugins.json'), { plugins: { 'kit@shelf': [{ installPath: kit }] } });
  r.put(path.join(kit, '.mcp.json'), { mcpServers: { 'star-chart': { command: '/opt/invented/bin' } } });
  const p = project(r);
  p.sessions(10, [R.had(PT), R.call('mcp__parcel-tracker__find'), R.instructions('plugin:kit:star-chart')]);
  assert.ok(M.render(M.sync(p.o)).includes('A server switched off by permissions.deny still starts'));
});
