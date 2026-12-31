'use strict';
// 014, what T003, T006 and T013 left open: status shows the runs, restore stores no choice, uninstall ends the feature
// without losing the way back, and one source can leave a loaded set. Temporary home, invented rules.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const RC = require('../src/rule_compact');
const WATCH = require('../src/rule_watch');
const { world, ruleText, read, put, cleanup } = require('./helpers/rule_models');

test.after(cleanup);

const DAY = 86400000;
const NAMES = ['billing-steps', 'tone-notes'];
async function loaded(names = NAMES) {
  const w = world(names);
  const r = await WATCH.sync({ ...w.o, auto: true });
  assert.strictEqual(r.built.filter((b) => b.result === 'installed').length, names.length, JSON.stringify(r));
  return w;
}
const excludes = (w) => JSON.parse(read(w.settings)).claudeMdExcludes || [];
const original = (w, n) => path.join(w.claude, 'rules', `${n}.md`);
const later = (w) => { w.t.now += 2 * DAY; };
// The uninstaller in its own process, on this home, with a launcher and CLI folder to lose. The login entry is stubbed.
function uninstall(w, ...args) {
  const launcher = put(path.join(w.home, '.local', 'bin', 'cheaper'), 'launcher\n', 0o755);
  put(path.join(w.home, '.cheaper', 'cli', 'bin', 'cheaper.js'), '');
  const src = path.join(__dirname, '..', 'src');
  const code = `require(${JSON.stringify(path.join(src, 'autostart'))}).disable = () => ({ ok: true, msg: 'autostart -> (stub)' });`
    + `require(${JSON.stringify(path.join(src, 'uninstall'))}).run(${JSON.stringify(args)});`;
  const env = { PATH: '/usr/bin:/bin', HOME: w.home, USERPROFILE: w.home, CLAUDE_CONFIG_DIR: w.claude };
  const r = spawnSync(process.execPath, ['-e', code], { env, cwd: w.home, encoding: 'utf8', timeout: 60000 });
  return { status: r.status, out: r.stdout + r.stderr, launcher };
}

test('status lists the runs, what they used and the skipped files', async () => {
  const w = await loaded();
  WATCH.skip(path.join(w.claude, 'CLAUDE.md'), w.o);
  const said = [];
  const real = console.log;
  console.log = (s) => said.push(String(s));
  try { RC.run(['status'], w.o); } finally { console.log = real; }
  const out = said.join('\n');
  assert.match(out, /billing-steps\.md  installed, 0 put back, \d+ tokens/);
  assert.match(out, /tokens used \d+ .*saved for each session start \d+ bytes/);
  assert.match(out, /skipped, as you asked: .*CLAUDE\.md/);
  assert.doesNotMatch(out, /invoice/);
});

test('restore puts the originals back and stores no choice', async () => {
  const w = await loaded();
  const r = RC.restore(w.o);
  assert.strictEqual(r.ok, true, r.reason);
  assert.strictEqual(r.restored.length, 2);
  assert.deepStrictEqual(excludes(w), []);
  assert.strictEqual(w.stored(), undefined);
});

test('an install that is not the user\'s choice stores none', async () => {
  const w = await loaded();
  assert.strictEqual(w.stored(), undefined);
  const stores = [];
  w.rule('billing-steps', `${ruleText('billing-steps')}\n- Send billing-steps invoice.\n`);
  later(w);
  await WATCH.sync({ ...w.o, auto: true, step: (s) => stores.push([s, w.stored()]) });
  assert.ok(stores.length, 'the install ran');
  assert.deepStrictEqual(stores.filter(([, v]) => v !== undefined), []);
});

test('uninstall rule-compact alone turns the feature off and clears its folder', async () => {
  const w = await loaded();
  const r = uninstall(w, 'rule-compact');
  assert.strictEqual(r.status, 0, r.out);
  assert.strictEqual(w.stored(), 'off');
  assert.strictEqual(fs.existsSync(w.dir), false);
  assert.ok(fs.existsSync(r.launcher), 'the command stays');
});

test('a plain uninstall removes the runs and work folders and is no choice', async () => {
  const w = await loaded();
  const r = uninstall(w);
  assert.strictEqual(r.status, 0, r.out);
  assert.strictEqual(fs.existsSync(w.dir), false);
  assert.strictEqual(w.stored(), undefined);
});

test('a failed restore leaves the cheaper command and names the fix', async () => {
  const w = await loaded();
  fs.writeFileSync(w.settings, '{ broken');
  const r = uninstall(w);
  assert.strictEqual(r.status, 1, r.out);
  assert.match(r.out, /cli +-> NOT removed|cli -> NOT removed/);
  assert.match(r.out, /cheaper rules compact off/);
  assert.ok(fs.existsSync(r.launcher));
  assert.ok(fs.existsSync(path.join(w.home, '.cheaper', 'cli', 'bin', 'cheaper.js')));
  assert.ok(fs.existsSync(w.dir));
});

for (const [how, change] of [
  ['deleted', (w) => fs.rmSync(original(w, 'tone-notes'))],
  ['given paths:', (w) => w.rule('tone-notes', `---\npaths: src/**\n---\n${ruleText('tone-notes')}`)],
  ['skipped', (w) => WATCH.skip(original(w, 'tone-notes'), w.o)],
]) {
  test(`a source that is ${how} leaves the set; the other stays loaded`, async () => {
    const w = await loaded();
    change(w);
    if (how !== 'skipped') { later(w); await WATCH.sync({ ...w.o, auto: true }); }
    assert.deepStrictEqual(w.installed(), ['rules/billing-steps']);
    assert.deepStrictEqual(excludes(w), [original(w, 'billing-steps')]);
    assert.strictEqual(fs.existsSync(w.place('tone-notes')), false);
    assert.ok(fs.existsSync(w.place('billing-steps')));
    assert.strictEqual(w.stored(), undefined);
    assert.strictEqual(RC.settle({ ...w.o, now: w.t.now }).removed, false, 'not taken for a removal by hand');
  });
}

test('stopped after each step, a drop never leaves a rule unloaded and finishes on the next try', async () => {
  for (const at of ['leaving', 'settings', 'places']) {
    const w = await loaded();
    const gone = original(w, 'tone-notes');
    const step = (s) => { if (s === at) throw new Error('stopped'); };
    assert.throws(() => RC.drop([gone], { ...w.o, step }), /stopped/);
    assert.ok(!excludes(w).includes(gone) || fs.existsSync(w.place('tone-notes')), at);
    assert.strictEqual(RC.settle({ ...w.o, now: w.t.now }).removed, false, at);
    assert.strictEqual(RC.drop([gone], w.o).ok, true, at);
    assert.deepStrictEqual(w.installed(), ['rules/billing-steps'], at);
    assert.ok(!excludes(w).includes(gone), at);
  }
});

test('dropping the last source restores everything, the hook included', async () => {
  const w = await loaded();
  assert.strictEqual(RC.drop(NAMES.map((n) => original(w, n)), w.o).ok, true);
  assert.strictEqual(fs.existsSync(path.join(w.claude, 'cheaper-rules', 'manifest.json')), false);
  assert.deepStrictEqual(JSON.parse(read(w.settings)), { theme: 'dark' });
});

test('an uninstall takes the mark of an install by hand away before it asks for the lock', async () => {
  const w = await loaded();
  const root = path.join(w.claude, 'cheaper-rules');
  put(path.join(root, '.installing-1'), '');
  const src = path.join(__dirname, '..', 'src');
  // What the uninstall's question about the lock finds: an install that takes the lock right after it sees the same.
  const code = `const RC = require(${JSON.stringify(path.join(src, 'rule_compact'))}); const idle = RC.idle;`
    + "RC.idle = (o) => { console.log('marks', require('fs').readdirSync(o.claudeDir + '/cheaper-rules').filter((n) => n.startsWith('.installing-')).length); return idle(o); };"
    + `require(${JSON.stringify(path.join(src, 'uninstall'))}).run(['rule-compact']);`;
  const env = { PATH: '/usr/bin:/bin', HOME: w.home, USERPROFILE: w.home, CLAUDE_CONFIG_DIR: w.claude };
  const r = spawnSync(process.execPath, ['-e', code], { env, cwd: w.home, encoding: 'utf8', timeout: 60000 });
  assert.strictEqual(r.status, 0, r.stdout + r.stderr);
  assert.match(r.stdout, /marks 0/);
  assert.doesNotMatch(r.stdout, /marks [1-9]/);
  assert.deepStrictEqual(excludes(w), []);
});
