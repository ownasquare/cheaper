'use strict';
// 014 T007: the plugin hook's part of rule compaction. Temporary home, invented rules, a stand-in `claude`.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const HOOK = path.join(__dirname, '..', 'assets', 'plugin', 'hooks', 'thrift.js');
const T = require(HOOK);
const WATCH = require('../src/rule_watch');
const guard = require('../assets/plugin/hooks/rule_guard');
const { world, ruleText, read, put, cleanup } = require('./helpers/rule_models');
const RC = require('../src/rule_compact');
const core = require('../src/diet_core');

test.after(cleanup);

const HOUR = 3600 * 1000;
const DAY = 24 * HOUR;
const KEYS = ['CLAUDE_CODE_ENTRYPOINT', 'HOME', 'CLAUDE_CONFIG_DIR', 'CHEAPER_HOOK_STATE', 'CLAUDE_PLUGIN_DATA', 'CHEAPER_FEATURES_FILE',
  'CHEAPER_RULE_COMPACT', 'CHEAPER_RULE_COMPACT_CHILD', 'CHEAPER_LAYERS_DISABLE', 'CHEAPER_RULE_DIET', 'CHEAPER_MCP_DIET',
  'CHEAPER_BIN', 'CHEAPER_MEMORY_BUDGET', 'CHEAPER_IDLE_ADVISOR'];

// A world with the hook's process environment pointed at it, the switch on by default and nothing chosen.
function hooked(t, names) {
  const w = world(names);
  const saved = Object.fromEntries(KEYS.map((k) => [k, process.env[k]]));
  for (const k of KEYS) delete process.env[k];
  delete w.env.CHEAPER_RULE_COMPACT;
  w.o.defaultOn = true;
  const bin = put(path.join(w.home, 'fake-cheaper.js'), '');
  w.state = path.join(w.home, 'hook-state');
  Object.assign(process.env, { HOME: w.home, CLAUDE_CONFIG_DIR: w.claude, CHEAPER_HOOK_STATE: w.state, CHEAPER_BIN: bin,
    CHEAPER_MEMORY_BUDGET: '100000000', CLAUDE_CODE_ENTRYPOINT: 'cli' });
  const real = T.SYNC.start;
  w.started = [];
  T.SYNC.start = (command, args) => w.started.push(args.slice(1));
  T.COMPACT.defaultOn = true;
  t.after(() => {
    T.SYNC.start = real;
    T.COMPACT.defaultOn = undefined;
    for (const k of KEYS) { if (saved[k] === undefined) delete process.env[k]; else process.env[k] = saved[k]; }
  });
  let n = 0;
  w.start = (source = 'startup') => T.handle({ hook_event_name: 'SessionStart', session_id: `s${n++}`, cwd: w.project, source }, w.t.now);
  w.watch = (state) => put(path.join(w.dir, 'watch.json'), JSON.stringify(state));
  return w;
}
const told = (out) => (out.startsWith('{') ? JSON.parse(out).systemMessage : '');
const toModel = (out) => (out.startsWith('{') ? JSON.parse(out).hookSpecificOutput.additionalContext : out);

test('first notice: to the user only, names tokens, file, keys and the way to stop it; the look records it', async (t) => {
  const w = hooked(t);
  const before = read(w.settings);
  const out = w.start();
  const note = told(out);
  assert.match(note, /~1[01]k tokens/);
  assert.match(note, /rules\/billing-steps\.md/);
  assert.match(note, /claudeMdExcludes and hooks\.SessionStart/);
  assert.match(note, /settings\.json/);
  assert.match(note, /Not before 24 hours/);
  assert.match(note, /cheaper rules compact off/);
  assert.doesNotMatch(toModel(out), /compact/i);
  assert.deepStrictEqual(w.started, [['rules', 'compact', 'sync', '--auto', '--noticed', '--project', w.project]]);
  assert.strictEqual(read(w.settings), before);
  assert.strictEqual(w.calls().length, 0);
  // What the hook starts, run: the notice is on record, so the day begins; then it builds.
  const run = () => WATCH.run(w.started[0].slice(2), { ...w.o });
  assert.strictEqual((await run()).why, 'first_day');
  w.t.now += DAY + HOUR;
  assert.strictEqual((await run()).ran, true);
  const after = told(w.start());
  assert.match(after, /Rule compaction ran: .*billing-steps\.md \d+ to \d+ bytes, \d+ tokens/);
  assert.match(after, /cheaper rules compact off/);
  w.t.now += DAY + HOUR;
  assert.strictEqual(told(w.start()), '', 'a run is told once');
});

test('at most once a day, only at a startup, and nothing is started at a prompt', (t) => {
  const w = hooked(t);
  assert.strictEqual(told(w.start('resume')), '');
  assert.match(told(w.start()), /Rule compaction/);
  w.started.length = 0;
  w.t.now += HOUR;
  assert.strictEqual(told(w.start()), '');
  assert.deepStrictEqual(w.started, [], 'the notice is not on record yet, so no look without it');
  w.t.now += DAY;
  assert.match(told(w.start()), /Rule compaction/, 'still not on record: said again');
  w.started.length = 0;
  T.handle({ hook_event_name: 'UserPromptSubmit', session_id: 's0', cwd: w.project, prompt: 'go on' }, w.t.now + 2 * DAY);
  assert.deepStrictEqual(w.started, []);
});

test('under the floor, in a child, switched off: no notice, no process', (t) => {
  const one = hooked(t, ['billing-steps']);
  assert.strictEqual(told(one.start()), '');
  assert.deepStrictEqual(one.started, []);
  process.env.CHEAPER_RULE_COMPACT_CHILD = '1';
  one.rule('tone-notes');
  assert.strictEqual(told(one.start()), '');
  delete process.env.CHEAPER_RULE_COMPACT_CHILD;
  T.COMPACT.defaultOn = undefined; // the shipped default is on
  process.env.CHEAPER_RULE_COMPACT = '0';
  assert.strictEqual(told(one.start()), '');
  assert.deepStrictEqual(one.started, []);
  process.env.CHEAPER_RULE_COMPACT = ''; // blank is no choice
  assert.match(told(one.start()), /Rule compaction/);
});

test('one look an hour', (t) => {
  const w = hooked(t);
  w.watch({ noticeAt: w.t.now - 2 * DAY, lookAt: w.t.now - HOUR / 6 });
  w.start();
  assert.deepStrictEqual(w.started, []);
  w.watch({ noticeAt: w.t.now - 2 * DAY, lookAt: w.t.now - 2 * HOUR });
  w.start();
  assert.deepStrictEqual(w.started, [['rules', 'compact', 'sync', '--auto', '--project', w.project]]);
});

test('one process also when the rule diet is due, and that process takes the look', (t) => {
  const w = hooked(t);
  process.env.CHEAPER_RULE_DIET = 'shadow';
  w.start();
  assert.deepStrictEqual(w.started, [['rules', 'sync', '--project', w.project, '--auto', '--compact', '--noticed']]);
  const env = { PATH: '/usr/bin:/bin', HOME: w.home, CLAUDE_CONFIG_DIR: w.claude, CHEAPER_RULE_DIET: 'shadow' };
  for (const args of [w.started[0], ['diets', ...w.started[0].slice(1)]]) {
    fs.rmSync(path.join(w.dir, 'watch.json'), { force: true });
    const r = spawnSync(process.execPath, [path.join(__dirname, '..', 'bin', 'cheaper.js'), ...args],
      { env, cwd: w.project, encoding: 'utf8', timeout: 60000 });
    assert.strictEqual(r.status, 0, r.stdout + r.stderr);
    assert.ok(JSON.parse(read(path.join(w.dir, 'watch.json'))).noticeAt > 0, args[0]);
  }
});

test('a stored off with a loaded set starts the look that restores it', (t) => {
  const w = hooked(t);
  put(path.join(w.claude, 'cheaper-rules', 'manifest.json'), '{}');
  put(w.features, JSON.stringify({ version: 1, overrides: { rule_compact: 'off' } }));
  assert.strictEqual(told(w.start()), '');
  assert.deepStrictEqual(w.started, [['rules', 'compact', 'sync', '--auto', '--project', w.project]]);
});

test('with the switch off a loaded set still starts the hourly look; without one, nothing does', (t) => {
  const w = hooked(t);
  process.env.CHEAPER_RULE_COMPACT = '0';
  w.start();
  assert.deepStrictEqual(w.started, []);
  put(path.join(w.claude, 'cheaper-rules', 'manifest.json'), '{}');
  assert.strictEqual(told(w.start()), '');
  assert.deepStrictEqual(w.started, [['rules', 'compact', 'sync', '--auto', '--project', w.project]]);
});

test('the switch: hook, guard and CLI give the same answer', async (t) => {
  const w = hooked(t);
  const doc = (o, extra) => JSON.stringify({ version: 1, overrides: o, ...extra });
  const quality = { profile: { id: 'quality', members: {} } };
  const table = [
    [null, {}, true], [null, { CHEAPER_RULE_COMPACT: 'maybe' }, false],
    [doc({ rule_compact: 'on' }), { CHEAPER_LAYERS_DISABLE: '1' }, false],
    [doc({ rule_compact: 'off' }), { CHEAPER_RULE_COMPACT: '1' }, false],
    [doc({ rule_compact: 'on' }), { CHEAPER_RULE_COMPACT: '0' }, true],
    [doc({ rule_compact: 'sideways' }), {}, false], ['{ broken', {}, false],
    ['{ broken', { CHEAPER_RULE_COMPACT: '1' }, false], [JSON.stringify({ version: 1, overrides: [] }), {}, false],
    [doc({}, quality), {}, false], [doc({}, quality), { CHEAPER_RULE_COMPACT: 'yes' }, true],
  ];
  for (const [stored, vars, on] of table) {
    const label = `${stored} ${JSON.stringify(vars)}`;
    fs.rmSync(w.features, { force: true });
    if (stored !== null) put(w.features, stored);
    fs.rmSync(w.state, { recursive: true, force: true });
    fs.rmSync(w.dir, { recursive: true, force: true });
    // An earlier row's look may have installed a set: start each row without one.
    for (const d of ['cheaper-rules', 'rules/cheaper-compact']) fs.rmSync(path.join(w.claude, d), { recursive: true, force: true });
    put(w.settings, '{}');
    for (const k of ['CHEAPER_RULE_COMPACT', 'CHEAPER_LAYERS_DISABLE']) delete process.env[k];
    Object.assign(process.env, vars);
    const env = { ...w.env, ...vars, CHEAPER_FEATURES_FILE: w.features };
    assert.strictEqual(guard.stateOf('rule_compact', env, true), on, `guard ${label}`);
    assert.strictEqual(told(w.start()) !== '', on, `hook ${label}`);
    const cli = await WATCH.sync({ ...w.o, env: { ...w.env, ...vars } });
    assert.strictEqual(cli.why !== 'off', on, `cli ${label}`);
    assert.strictEqual(T.advisorOn(), guard.stateOf('idle_thread_advisor', env, true), `advisor ${label}`);
  }
});

test('the memory total counts a loaded copy once and its excluded original not at all', (t) => {
  const w = hooked(t, ['billing-steps']);
  const original = path.join(w.claude, 'rules', 'billing-steps.md');
  put(w.place('billing-steps'), 'short copy\n');
  put(w.settings, JSON.stringify({ claudeMdExcludes: [original] }));
  const files = T.alwaysLoadedMemory(w.project).map((f) => f.file).filter((f) => f.startsWith(w.claude));
  assert.deepStrictEqual(files, [w.place('billing-steps')]);
});

test('a link that points nowhere in the rules folder hides no other rule', (t) => {
  const w = hooked(t); // two rules: one alone is under the notice's 10,000-token floor
  const rules = path.join(w.claude, 'rules');
  // Both sort before the rule, as the walk reads a folder in name order.
  for (const name of ['a-gone', 'a-gone.md']) fs.symlinkSync(path.join(w.home, 'nowhere'), path.join(rules, name));
  const files = T.alwaysLoadedMemory(w.project).map((f) => f.file).filter((f) => f.startsWith(w.claude));
  assert.deepStrictEqual(files.sort(), ['billing-steps.md', 'tone-notes.md'].map((n) => path.join(rules, n)));
  assert.match(told(w.start()), /rules\/billing-steps\.md/);
});


test('the floor counts only files the CLI would compact', (t) => {
  const w = hooked(t, []);
  const big = ruleText('billing-steps', 500);
  const rule = (name, body) => put(path.join(w.claude, 'rules', name), body);
  put(path.join(w.claude, 'rules', 'other.txt'), 'invented\n');
  rule('importing.md', `${big}\nSee @other.txt\n`);
  rule('huge.md', 'x'.repeat(256 * 1024 + 1));
  fs.symlinkSync(put(path.join(w.home, 'elsewhere.md'), big), path.join(w.claude, 'rules', 'linked.md'));
  rule('latin.md', Buffer.concat([Buffer.from(big), Buffer.from([0xff])]));
  rule('a[1].md', big);
  for (const f of fs.readdirSync(path.join(w.claude, 'rules')).filter((n) => n.endsWith('.md'))) {
    assert.ok(RC.refusal(core.basePaths(w.o), path.join(w.claude, 'rules', f), { excludes: [] }), `the CLI refuses ${f}`);
  }
  assert.strictEqual(told(w.start()), '', 'no notice over files that cannot be compacted');
});

test('another harness file is named in the notice when it is new or changed, and in status', (t) => {
  const w = hooked(t);
  const codex = put(path.join(w.home, '.codex', 'AGENTS.md'), 'invented\n');
  assert.match(told(w.start()), /Watched only, never compacted: ~\/\.codex\/AGENTS\.md \(new, 9 bytes\)/);
  assert.deepStrictEqual(RC.status(w.o).others.map((f) => [f.harness, f.bytes]), [['codex', 9]]);
  w.watch({ noticeAt: w.t.now });
  w.t.now += DAY + HOUR;
  assert.strictEqual(told(w.start()), '', 'unchanged is not told again');
  fs.appendFileSync(codex, 'more\n');
  w.t.now += DAY + HOUR;
  assert.match(told(w.start()), /AGENTS\.md \(changed, 14 bytes\)/);
});

// T015: Codex loads an override in place of AGENTS.md, and `status` says why nothing is compacted there.
test('a Codex override is watched too, and status says why it is watched only', (t) => {
  const w = hooked(t);
  put(path.join(w.home, '.codex', 'AGENTS.override.md'), 'invented\n');
  const status = RC.status(w.o);
  assert.deepStrictEqual(status.others.map((f) => [f.harness, path.basename(f.path)]), [['codex', 'AGENTS.override.md']]);
  assert.match(RC.renderStatus(status), /Why watched only: no other harness/);
  assert.doesNotMatch(RC.renderStatus({ ...status, others: [] }), /Why watched only/);
});

// M5: `claude -p` shows the notice to nobody.
test('an unattended session neither gives the first notice nor uses up a run notice', (t) => {
  const w = hooked(t);
  for (const entry of ['sdk-cli', 'sdk-ts', '']) {
    process.env.CLAUDE_CODE_ENTRYPOINT = entry;
    assert.strictEqual(told(w.start()), '', entry);
    assert.deepStrictEqual(w.started, [], `${entry}: nothing records a notice`);
  }
  put(path.join(w.dir, 'runs.json'), JSON.stringify([{ at: w.t.now - HOUR, path: '/invented/a.md', result: 'installed', bytesBefore: 2, bytesAfter: 1 }]));
  w.watch({ noticeAt: w.t.now - 2 * DAY, lookAt: w.t.now });
  assert.strictEqual(told(w.start()), '');
  process.env.CLAUDE_CODE_ENTRYPOINT = 'claude-desktop';
  assert.match(told(w.start()), /Rule compaction ran/);
});

test('the notice names the model and the day\'s limit of the CLI', (t) => {
  const w = hooked(t);
  const limit = Number(/const DAY_TOKENS = (\d+);/.exec(read(require.resolve('../src/rule_watch')))[1]);
  assert.ok(told(w.start()).includes(`(Opus) to write shorter copies, which uses your tokens (by itself at most ${limit / 1000}k a day)`));
});
