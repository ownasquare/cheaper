'use strict';
// `cheaper rules` with the switch `on`: apply, restore, keep, unkeep, locks (spec 013 T002). Temporary homes only.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const cp = require('child_process');

const R = require('../src/rule_diet');
const DAY = 86400000;
const made = [];
test.after(() => made.forEach((d) => fs.rmSync(d, { recursive: true, force: true })));

const BILLING = 'Run `ledger_export` then `runNightly` and `invoice.sync`.\n';
const TONE = '`tone_check` `draft-pass` `plainWords`\n';
const text = (t) => ({ type: 'assistant', message: { role: 'assistant', content: [{ type: 'text', text: t }] } });

const git = (dir, ...args) => cp.execFileSync('git', ['-C', dir, '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', ...args], { stdio: 'pipe' });

// A home with two rules, one project (`name`) with ten sessions that show neither rule, and the switch `on`.
function rig(o2) {
  const home = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'rda-')));
  made.push(home);
  const claudeDir = path.join(home, '.claude');
  const rules = path.join(claudeDir, 'rules');
  fs.mkdirSync(rules, { recursive: true });
  fs.writeFileSync(path.join(rules, 'billing-steps.md'), BILLING);
  fs.writeFileSync(path.join(rules, 'tone-notes.md'), TONE);
  const env = { CHEAPER_RULE_DIET: 'on' };
  const base = { home, claudeDir, env, now: Date.now() + 8 * DAY };
  const sessions = (project, records) => {
    const dir = path.join(claudeDir, 'projects', R.encode(project));
    fs.mkdirSync(dir, { recursive: true });
    for (let i = 0; i < 10; i++) {
      const f = path.join(dir, 's' + i + '.jsonl');
      fs.writeFileSync(f, JSON.stringify(records || text('hello')) + '\n');
      const at = new Date(Date.now() - i * DAY);
      fs.utimesSync(f, at, at);
    }
    return dir;
  };
  const project = (name) => {
    const dir = path.join(home, name);
    fs.mkdirSync(dir);
    sessions(dir);
    const file = path.join(dir, '.claude', 'settings.local.json');
    return { dir, file, o: Object.assign({ projectDir: dir }, base, o2) };
  };
  const rule = (n) => path.join(rules, n + '.md');
  const say = (dir, t, i) => {
    const f = path.join(claudeDir, 'projects', R.encode(dir), 'n' + (i || 0) + '.jsonl');
    fs.writeFileSync(f, JSON.stringify(text(t)) + '\n');
  };
  return { home, claudeDir, rules, base, env, project, sessions, rule, say };
}
const excluded = (file) => (fs.existsSync(file) ? JSON.parse(fs.readFileSync(file, 'utf8')).claudeMdExcludes || [] : []);
const put = (file, body, mode) => { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, body, mode ? { mode } : {}); };

test('on writes the candidates to the project file only, and an unchanged set writes nothing', () => {
  const r = rig();
  const p = r.project('shop');
  const res = R.sync(p.o);
  assert.equal(res.refused, undefined);
  assert.deepEqual(excluded(p.file), [r.rule('billing-steps'), r.rule('tone-notes')]);
  assert.ok(res.rules.every((x) => x.excluded));
  assert.ok(!fs.existsSync(path.join(r.claudeDir, 'settings.json')), 'the user settings are never written');
  assert.ok(!fs.existsSync(path.join(p.dir, '.claude', 'settings.json')));
  const before = fs.statSync(p.file).mtimeMs;
  R.sync(p.o);
  assert.equal(fs.statSync(p.file).mtimeMs, before);
});

for (const [name, original] of [
  ['absent', null],
  ['an empty key', '{\n  "claudeMdExcludes": []\n}\n'],
  ['user entries', '{\n  "model": "x",\n  "claudeMdExcludes": [\n    "/elsewhere/mine.md"\n  ]\n}'],
  ['tabs', '{\n\t"env": {\n\t\t"A": "1"\n\t}\n}\n'],
]) {
  test('restore leaves the settings file byte-identical: ' + name, () => {
    const r = rig();
    const p = r.project('shop');
    if (original !== null) put(p.file, original, 0o640);
    R.sync(p.o);
    assert.equal(excluded(p.file).length, original && original.includes('mine') ? 3 : 2);
    assert.equal(R.restore(p.o).ok, true);
    if (original === null) assert.ok(!fs.existsSync(path.join(p.dir, '.claude')), 'the folder Cheaper made is gone');
    else {
      assert.equal(fs.readFileSync(p.file, 'utf8'), original);
      if (process.platform !== 'win32') assert.equal(fs.statSync(p.file).mode & 0o777, 0o640);
    }
    assert.equal(R.recordCount(p.o), 0);
  });
}

test("a user's own entry for the same rule is neither recorded nor removed", () => {
  const r = rig();
  const p = r.project('shop');
  put(p.file, JSON.stringify({ claudeMdExcludes: [r.rule('tone-notes')] }));
  R.sync(p.o);
  assert.deepEqual(R.loadRecord(R.resolvePaths(p.o)).projects[p.dir].applied.names, ['billing-steps']);
  R.restore(p.o);
  assert.deepEqual(excluded(p.file), [r.rule('tone-notes')]);
});

test('an entry the user deleted is not added again until unkeep', () => {
  const r = rig();
  const p = r.project('shop');
  R.sync(p.o);
  put(p.file, JSON.stringify({ claudeMdExcludes: [r.rule('billing-steps')] }));
  R.sync(p.o);
  R.sync(p.o);
  assert.deepEqual(excluded(p.file), [r.rule('billing-steps')]);
  R.unkeep('tone-notes', p.o);
  R.sync(p.o);
  assert.deepEqual(excluded(p.file), [r.rule('billing-steps'), r.rule('tone-notes')]);
});

test('a key the user turned into a string is left alone', () => {
  const r = rig();
  const p = r.project('shop');
  R.sync(p.o);
  put(p.file, '{"claudeMdExcludes": "mine"}');
  assert.equal(R.restore(p.o).ok, false);
  assert.equal(fs.readFileSync(p.file, 'utf8'), '{"claudeMdExcludes": "mine"}');
  assert.equal(R.recordCount(p.o), 1, 'the record is kept');
});

test('a new signal, keep, a deleted rule and a changed rule each take the entry back', () => {
  const r = rig();
  const p = r.project('shop');
  const both = () => [r.rule('billing-steps'), r.rule('tone-notes')];
  R.sync(p.o);
  r.say(p.dir, 'ran ledger_export');
  R.sync(p.o);
  assert.deepEqual(excluded(p.file), [r.rule('tone-notes')]);
  assert.equal(R.keep('tone-notes.md', p.o).ok, true);
  assert.ok(!fs.existsSync(p.file), 'keep takes it back at once');
  R.sync(p.o);
  assert.ok(!fs.existsSync(p.file));
  R.unkeep('tone-notes', p.o);
  R.sync(p.o);
  assert.deepEqual(excluded(p.file), [r.rule('tone-notes')]);
  fs.writeFileSync(r.rule('tone-notes'), '`other_one` `other_two` `other_three`\n');
  R.sync(Object.assign({}, p.o, { limitMs: 0 }));
  assert.ok(!fs.existsSync(p.file), 'a changed rule is loaded again');
  R.sync(p.o);
  assert.deepEqual(excluded(p.file), [r.rule('tone-notes')]);
  fs.unlinkSync(r.rule('tone-notes'));
  R.sync(p.o);
  assert.ok(!fs.existsSync(p.file));
  assert.equal(both().length, 2);
});

test('a partial scan takes entries back and adds none', () => {
  const r = rig();
  const p = r.project('shop');
  R.sync(p.o);
  fs.writeFileSync(r.rule('fresh-rule'), '`new_one` `new_two` `new_three`\n');
  r.say(p.dir, 'ran ledger_export');
  let n = 0;
  R.sync(Object.assign({}, p.o, { clock: () => n++, limitMs: 3 }));
  assert.deepEqual(excluded(p.file), [r.rule('tone-notes')]);
});

for (const state of ['off', 'shadow']) {
  test(state + ' from one project restores every recorded project', () => {
    const r = rig();
    const a = r.project('shop');
    const b = r.project('depot');
    R.sync(a.o);
    R.sync(b.o);
    assert.equal(excluded(a.file).length + excluded(b.file).length, 4);
    R.sync(Object.assign({}, a.o, { env: state === 'off' ? {} : { CHEAPER_RULE_DIET: state } }));
    assert.ok(!fs.existsSync(a.file) && !fs.existsSync(b.file));
    assert.equal(R.recordCount(a.o), 0);
  });
}

test('a subfolder and a linked worktree write the main checkout file, and two projects stay apart', () => {
  const r = rig();
  const main = r.project('shop');
  git(main.dir, 'init', '-q');
  put(path.join(main.dir, '.gitignore'), '.claude/settings.local.json\n');
  git(main.dir, 'add', '.gitignore');
  git(main.dir, 'commit', '-qm', 'start');
  const lane = path.join(r.home, 'lane');
  git(main.dir, 'worktree', 'add', '-q', lane);
  fs.mkdirSync(path.join(main.dir, 'src', 'deep'), { recursive: true });
  const other = r.project('depot');
  for (const from of [path.join(main.dir, 'src', 'deep'), lane]) {
    assert.equal(R.resolvePaths(Object.assign({}, main.o, { projectDir: from })).root, main.dir);
  }
  R.sync(Object.assign({}, main.o, { projectDir: lane }));
  assert.equal(excluded(main.file).length, 2);
  assert.ok(!fs.existsSync(path.join(lane, '.claude')));
  assert.ok(!fs.existsSync(other.file));
});

function refusal(name, setup, reason, over) {
  test('nothing is added: ' + name, () => {
    const r = rig();
    const p = r.project('shop');
    setup(r, p);
    const before = fs.existsSync(p.file) ? fs.readFileSync(p.file) : null;
    const res = R.sync(Object.assign({}, p.o, over));
    assert.match(res.refused, reason);
    assert.deepEqual(fs.existsSync(p.file) ? fs.readFileSync(p.file) : null, before);
    assert.equal(R.recordCount(p.o), 0);
  });
}
refusal('the file is not JSON', (r, p) => put(p.file, '{ nope'), /not valid JSON/);
refusal('the key is not an array', (r, p) => put(p.file, '{"claudeMdExcludes": {}}'), /not an array/);
refusal('the file is a symlink', (r, p) => {
  put(path.join(r.home, 'real.json'), '{}');
  fs.mkdirSync(path.dirname(p.file));
  fs.symlinkSync(path.join(r.home, 'real.json'), p.file);
}, /symlink/);
refusal('the .claude folder is a symlink', (r, p) => {
  fs.mkdirSync(path.join(r.home, 'dot'));
  fs.symlinkSync(path.join(r.home, 'dot'), path.dirname(p.file));
}, /symlink/);
refusal('git tracks the file', (r, p) => {
  git(p.dir, 'init', '-q');
  put(p.file, '{}');
  git(p.dir, 'add', '-f', p.file);
}, /tracks/);
refusal('git does not ignore the file', (r, p) => { git(p.dir, 'init', '-q'); }, /add the line `\.claude\/settings\.local\.json` to \.gitignore/);
refusal('Windows', () => {}, /Windows/, { platform: 'win32' });
refusal('a rule path with glob characters', (r) => fs.writeFileSync(r.rule('odd[1]'), '`odd_one` `odd_two` `odd_three`\n'), /glob/);

test('nothing is added when the project is the home folder', () => {
  const r = rig();
  r.sessions(r.home);
  const res = R.sync(Object.assign({ projectDir: r.home }, r.base));
  assert.match(res.refused, /home folder/);
  assert.ok(!fs.existsSync(path.join(r.claudeDir, 'settings.local.json')));
});

test('a second sync ends at once, and a stale lock is taken over', () => {
  const r = rig();
  const p = r.project('shop');
  const lock = path.join(r.home, '.cheaper', 'rule-diet.lock');
  put(lock, JSON.stringify({ pid: process.pid, at: Date.now() }));
  assert.equal(R.sync(p.o).skipped, 'busy');
  assert.ok(!fs.existsSync(p.file));
  put(lock, JSON.stringify({ pid: process.pid, at: Date.now() - 36 * 60000 }));
  assert.equal(R.sync(p.o).skipped, undefined);
  assert.equal(excluded(p.file).length, 2);
  assert.ok(!fs.existsSync(lock));
});

test('a restore made between the scan and the write wins', () => {
  const r = rig();
  const p = r.project('shop');
  R.sync(p.o);
  const res = R.sync(Object.assign({}, p.o, { beforeWrite: () => R.restore(p.o) }));
  assert.equal(res.skipped, 'changed');
  assert.ok(!fs.existsSync(p.file));
  assert.equal(R.recordCount(p.o), 0);
});

test('a ~/.cheaper removed during the scan is not created again', () => {
  const r = rig();
  const p = r.project('shop');
  const dir = path.join(r.home, '.cheaper');
  const res = R.sync(Object.assign({}, p.o, { beforeWrite: () => fs.rmSync(dir, { recursive: true, force: true }) }));
  assert.equal(res.skipped, 'removed');
  assert.ok(!fs.existsSync(dir) && !fs.existsSync(p.file));
});

test('restore with nothing on record creates no file', () => {
  const r = rig();
  const p = r.project('shop');
  assert.deepEqual(R.restore(p.o).results, []);
  assert.ok(!fs.existsSync(path.join(r.home, '.cheaper')));
});

// 014 T014 (FR-016): while rule compaction has a copy of a rule, its exclusion carries the copy's path too.

const place = (r, n) => path.join(r.rules, 'cheaper-compact', 'rules', n + '.md');
const manifest = (r) => path.join(r.claudeDir, 'cheaper-rules', 'manifest.json');
const installed = (r, ...names) => put(manifest(r), JSON.stringify({ sources: Object.fromEntries(names.map((n) => ['rules/' + n, { path: r.rule(n) }])) }));
const appliedTo = (r, p) => Object.values(R.loadRecord(R.resolvePaths(p.o)).projects)[0].applied;
const sorted = (file) => excluded(file).slice().sort();
const bothOf = (r) => [place(r, 'billing-steps'), r.rule('billing-steps'), r.rule('tone-notes')].sort();

// How many times `fn` replaces the settings file.
function writes(file, fn) {
  const rename = fs.renameSync;
  let n = 0;
  fs.renameSync = (from, to) => { if (to === file) n += 1; return rename(from, to); };
  try { fn(); } finally { fs.renameSync = rename; }
  return n;
}

test('T014: a rule with a copy is excluded at both paths in one write, under one name', () => {
  const r = rig();
  const p = r.project('shop');
  installed(r, 'billing-steps');
  assert.equal(writes(p.file, () => R.sync(p.o)), 1);
  assert.deepEqual(sorted(p.file), bothOf(r));
  const a = appliedTo(r, p);
  assert.deepEqual(a.names, ['billing-steps', 'tone-notes']);            // the line to the model lists these
  assert.deepEqual(a.paths, [r.rule('billing-steps'), r.rule('tone-notes')]);
  assert.deepEqual(a.copies, { 'billing-steps': place(r, 'billing-steps') });
  assert.equal(writes(p.file, () => R.sync(p.o)), 0);
});

test('T014: an exclusion made before the install gets the copy in one write, also when history no longer judges it', () => {
  const r = rig();
  const p = r.project('shop');
  R.sync(p.o);
  assert.equal(appliedTo(r, p).copies, undefined);                       // the record as it was before T014
  fs.rmSync(path.join(r.claudeDir, 'projects'), { recursive: true });
  installed(r, 'billing-steps');
  assert.equal(writes(p.file, () => R.sync(p.o)), 1);
  assert.deepEqual(sorted(p.file), bothOf(r));
  fs.rmSync(manifest(r));                                               // compaction restored
  assert.equal(writes(p.file, () => R.sync(p.o)), 1);
  assert.deepEqual(sorted(p.file), [r.rule('billing-steps'), r.rule('tone-notes')]);
  assert.deepEqual(appliedTo(r, p).copies, {});
});

test('T014: restore, keep and a sign of use take both paths back', () => {
  const undo = [
    ['restore', (r, p) => R.restore(p.o), []],
    ['keep', (r, p) => R.keep('billing-steps', p.o), ['tone-notes']],
    ['used', (r, p) => { r.say(p.dir, 'now `runNightly`'); R.sync(p.o); }, ['tone-notes']],
  ];
  for (const [what, act, left] of undo) {
    const r = rig();
    const p = r.project('shop');
    installed(r, 'billing-steps');
    R.sync(p.o);
    assert.deepEqual(sorted(p.file), bothOf(r), what);
    act(r, p);
    assert.deepEqual(excluded(p.file), left.map((n) => r.rule(n)), what);
  }
});

test('T014: a line the user removed takes its copy with it and is not added again', () => {
  for (const gone of ['rule', 'copy']) {
    const r = rig();
    const p = r.project('shop');
    installed(r, 'billing-steps');
    R.sync(p.o);
    const value = gone === 'rule' ? r.rule('billing-steps') : place(r, 'billing-steps');
    put(p.file, JSON.stringify({ claudeMdExcludes: excluded(p.file).filter((x) => x !== value) }));
    R.sync(p.o);
    R.sync(p.o);
    assert.deepEqual(excluded(p.file), [r.rule('tone-notes')], gone);
  }
});

test('T014: the user\'s own exclusion of a rule gets no copy from Cheaper', () => {
  const r = rig();
  const p = r.project('shop');
  put(p.file, JSON.stringify({ claudeMdExcludes: [r.rule('billing-steps')] }));
  installed(r, 'billing-steps');
  R.sync(p.o);
  assert.deepEqual(excluded(p.file), [r.rule('billing-steps'), r.rule('tone-notes')]);
  R.restore(p.o);
  assert.deepEqual(excluded(p.file), [r.rule('billing-steps')]);
});

// Review step 5 (2026-12-30). A copy's path that stays in a project's file after the record let go of it would keep
// that rule out of the project for good, and `restore` would still say "restored".

test('T014: keeping another rule leaves a copy on record, and restore then takes both paths back', () => {
  const r = rig();
  const p = r.project('shop');
  installed(r, 'billing-steps', 'tone-notes');
  R.sync(p.o);
  assert.equal(excluded(p.file).length, 4);
  R.keep('tone-notes', p.o);
  assert.deepEqual(sorted(p.file), [place(r, 'billing-steps'), r.rule('billing-steps')].sort());
  assert.deepEqual(appliedTo(r, p).copies, { 'billing-steps': place(r, 'billing-steps') });
  assert.equal(R.restore(p.o).ok, true);
  assert.ok(!fs.existsSync(p.file), 'no path of a copy stays behind');
});

test('T014: a compaction record that cannot be read changes nothing', () => {
  // The last two parse, but rule compaction reads them as broken and leaves its copies in their places.
  for (const body of ['{ not json', '[]', '{"sources": []}', '{}']) {
    const r = rig();
    const p = r.project('shop');
    installed(r, 'billing-steps');
    R.sync(p.o);
    put(manifest(r), body);
    assert.equal(writes(p.file, () => R.sync(p.o)), 0, body);
    assert.deepEqual(sorted(p.file), bothOf(r), body);
    assert.deepEqual(appliedTo(r, p).copies, { 'billing-steps': place(r, 'billing-steps') }, body);
  }
});

test('T014: a rule called like a built-in property keeps its exclusion', () => {
  const builtIn = (r) => fs.writeFileSync(r.rule('constructor'), '`alpha_one` `beta-two` `gammaThree`\n');
  const r = rig();
  builtIn(r);
  const p = r.project('shop');
  installed(r, 'billing-steps');
  R.sync(p.o);
  assert.equal(writes(p.file, () => R.sync(p.o)), 0);
  assert.ok(excluded(p.file).includes(r.rule('constructor')));
  assert.deepEqual(Object.values(R.loadRecord(R.resolvePaths(p.o)).projects)[0].declined || [], [], 'the user deleted nothing');
  // The same name while compaction's record cannot be read: no path is made up for it.
  const r2 = rig();
  builtIn(r2);
  const p2 = r2.project('shop');
  R.sync(p2.o);
  put(manifest(r2), '{ not json');
  assert.equal(R.sync(p2.o).refused, undefined);
  assert.equal(excluded(p2.file).length, 3);
});

test('T014: a rule in a subfolder gets its copy\'s path, and --forget-missing names every path', () => {
  const r = rig();
  put(r.rule('team/deploy-notes'), '`delta_four` `epsilon-five` `zetaSix`\n');
  const p = r.project('shop');
  const other = r.project('other');                 // made first: a new folder may get the number of a deleted one
  installed(r, 'team/deploy-notes');
  R.sync(p.o);
  assert.ok(excluded(p.file).includes(path.join(r.rules, 'cheaper-compact', 'rules', 'team', 'deploy-notes.md')));
  fs.rmSync(p.dir, { recursive: true });
  const res = R.restore(Object.assign({}, other.o, { forgetMissing: true }));
  assert.equal(res.results[0].action, 'forgotten');
  assert.equal(res.results[0].entries.length, 4);
  assert.ok(res.results[0].entries.some((x) => x.endsWith(place(r, 'team/deploy-notes'))));
});

// Both ends of 014 FR-016: the guard that loads the copies must find the diet's exclusion of one where the guard puts it.
test('T014: both ends: the guard of rule compaction finds the copy left out where the diet excluded it', () => {
  const guard = require('../assets/plugin/hooks/rule_guard');
  const r = rig();
  const p = r.project('shop');
  const userSettings = path.join(r.claudeDir, 'settings.json');
  const source = { path: r.rule('billing-steps'), sha: 'x', copySha: 'x' };
  put(manifest(r), JSON.stringify({ version: 1, epoch: 1, settings: { file: userSettings, paths: [], hook: 'h' }, sources: { 'rules/billing-steps': source } }));
  const env = { CLAUDE_PROJECT_DIR: p.dir, CHEAPER_LAYERS_DISABLE: '1', CHEAPER_FEATURES_FILE: path.join(r.home, 'none.json') };
  const told = () => /in this project these rules do not apply/.test(guard.run({ configDir: r.claudeDir, env }).line);
  put(p.file, JSON.stringify({ claudeMdExcludes: [r.rule('billing-steps')] }));
  assert.equal(told(), true, 'the original alone: the guard says so');
  fs.rmSync(p.file);
  R.sync(p.o);
  assert.deepEqual(sorted(p.file), bothOf(r));
  assert.equal(told(), false);
});

test('an exclusion that cannot be judged is not added again after the rule changed or the config folder moved', () => {
  const r = rig();
  const p = r.project('shop');
  R.sync(p.o);
  fs.writeFileSync(r.rule('tone-notes'), '`other_one` `other_two` `other_three`\n');
  R.sync(Object.assign({}, p.o, { limitMs: 0 }));
  assert.deepEqual(excluded(p.file), [r.rule('billing-steps')], 'changed rule');

  const moved = path.join(r.home, 'claude-moved');
  fs.cpSync(r.claudeDir, moved, { recursive: true, preserveTimestamps: true });
  R.sync(Object.assign({}, p.o, { claudeDir: moved, limitMs: 0 }));
  assert.deepEqual(excluded(p.file).filter((f) => f.startsWith(moved)), [], 'moved config folder');
});
