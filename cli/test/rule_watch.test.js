'use strict';
// 014 T013: the look, the limits and the run by itself (SC-011), with a stand-in `claude`. Temporary home only.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const WATCH = require('../src/rule_watch');
const guard = require('../assets/plugin/hooks/rule_guard');
const { world, ruleText, read, put, cleanup } = require('./helpers/rule_models');

test.after(cleanup);

const HOUR = 3600 * 1000;
const DAY = 24 * HOUR;
const sync = (w, extra) => WATCH.sync({ ...w.o, auto: true, ...extra });
const later = (w, ms) => { w.t.now += ms; };
const results = (r) => r.built.map((b) => `${path.basename(b.path, '.md')}:${b.result}`).sort();
// The switch on by default and nothing chosen: the case every install starts in.
const byDefault = (w) => { delete w.env.CHEAPER_RULE_COMPACT; w.o.defaultOn = true; };
const seed = (w, rows) => put(path.join(w.dir, 'runs.json'), JSON.stringify(rows));

test('end to end: a new rule and an edited one are compacted with no command typed (SC-011)', async () => {
  const w = world(['billing-steps', 'tone-notes']);
  assert.deepStrictEqual(results(await sync(w)), ['billing-steps:installed', 'tone-notes:installed']);
  assert.deepStrictEqual(w.installed(), ['rules/billing-steps', 'rules/tone-notes']);
  later(w, 2 * DAY); // one build of a file in 24 hours
  w.rule('shed-rota', ruleText('shed-rota'), 0);
  w.rule('tone-notes', `${ruleText('tone-notes')}\n- Send tone-notes invoice.\n`, 0);
  assert.strictEqual((await sync(w)).why, 'nothing', 'both were saved just now');
  // A session in between holds the new text in full: the guard fills the place, the new rule loads by itself.
  guard.run({ configDir: w.claude, env: { ...w.env, CHEAPER_FEATURES_FILE: w.features, CLAUDE_PROJECT_DIR: w.project } });
  assert.strictEqual(read(w.place('tone-notes')), read(path.join(w.claude, 'rules', 'tone-notes.md')));
  assert.ok(!JSON.parse(read(w.settings)).claudeMdExcludes.some((x) => x.includes('shed-rota')));
  later(w, 2 * HOUR);
  const r = await sync(w);
  assert.deepStrictEqual(results(r), ['shed-rota:installed', 'tone-notes:installed']);
  assert.deepStrictEqual(w.installed(), ['rules/billing-steps', 'rules/shed-rota', 'rules/tone-notes']);
  assert.match(read(w.place('tone-notes')), /- Send tone-notes invoice\./);
  assert.match(read(w.place('shed-rota')), /Send shed-rota invoice day 3/);
  assert.ok(r.built.every((x) => x.tokens > 0), 'what it used is recorded');
  assert.ok(WATCH.report(w.o).tokensToday <= 300000);
  assert.strictEqual(w.stored(), undefined, 'an automatic install is not the user\'s choice');
});

test('new, changed, gone and same; a file saved 9 minutes ago waits, 11 does not', async () => {
  const w = world(['billing-steps', 'tone-notes']);
  w.rule('billing-steps', ruleText('billing-steps'), 9);
  w.rule('tone-notes', ruleText('tone-notes'), 11);
  w.o.claude = undefined;
  w.env.PATH = '/invented';
  const first = await sync(w);
  assert.strictEqual(first.why, 'no_claude');
  const by = (r) => Object.fromEntries(r.files.map((f) => [path.basename(f.path, '.md'), f]));
  assert.strictEqual(by(first)['billing-steps'].resting, false);
  assert.strictEqual(by(first)['tone-notes'].resting, true);
  assert.strictEqual(by(first)['tone-notes'].state, 'new');
  w.rule('billing-steps', `${ruleText('billing-steps')}more\n`, 20);
  fs.rmSync(w.files['tone-notes']);
  w.rule('shed-rota', ruleText('shed-rota'), 20);
  later(w, 2 * HOUR);
  const second = by(await sync(w, { claude: undefined }));
  assert.deepStrictEqual([second['billing-steps'].state, second['tone-notes'].state, second['shed-rota'].state], ['changed', 'gone', 'new']);
  later(w, 2 * HOUR);
  assert.strictEqual(by(await sync(w, { claude: undefined }))['billing-steps'].state, 'same');
  assert.strictEqual((await sync(w, { claude: undefined })).why, 'looked', 'at most once an hour');
});

test('a source that changes during the build is not installed', async () => {
  const w = world(['billing-steps']);
  w.rule('billing-steps', ruleText('billing-steps', 500));
  w.control({ touch: w.files['billing-steps'] });
  const r = await sync(w);
  assert.strictEqual(r.built.length, 1);
  assert.notStrictEqual(r.built[0].result, 'installed');
  assert.deepStrictEqual(w.installed(), []);
});

test('a second run ends at once; the lock of a dead process is taken over', async () => {
  const w = world();
  const lock = path.join(w.dir, 'watch.lock');
  put(lock, JSON.stringify({ pid: process.pid, at: Date.now() }));
  assert.strictEqual((await sync(w)).why, 'locked');
  assert.strictEqual(w.calls().length, 0);
  put(lock, JSON.stringify({ pid: 999999999, at: Date.now() }));
  later(w, 2 * HOUR); // the refused run counted as this hour's look
  assert.strictEqual((await sync(w)).ran, true);
  // A build by hand may run for hours: its lock is not taken over while its process lives.
  put(lock, JSON.stringify({ pid: process.pid, at: Date.now() - 30 * 60 * 1000 }));
  later(w, 2 * HOUR);
  assert.strictEqual((await sync(w)).why, 'locked');
});

test('300,000 tokens in 24 hours are not passed; a day later the file is built', async () => {
  const w = world();
  seed(w, [{ at: w.t.now - HOUR, path: '/invented', result: 'installed', tokens: 290000 }]);
  const r = await sync(w);
  assert.strictEqual(w.calls().length, 0);
  assert.strictEqual(r.later.length, 2);
  later(w, DAY);
  assert.strictEqual((await sync(w)).built.length, 2);
});

test('one build of a file in 24 hours', async () => {
  const w = world();
  w.control({ garbage: true });
  assert.strictEqual((await sync(w)).built.length, 2);
  w.control({});
  later(w, 2 * HOUR);
  assert.strictEqual((await sync(w)).why, 'nothing');
  later(w, DAY);
  assert.strictEqual((await sync(w)).built.length, 2);
});

test('waits of 1, 4 and 24 hours, then a pause of 7 days', async () => {
  const w = world();
  w.control({ fail: true });
  for (const wait of [HOUR, 4 * HOUR, DAY, 7 * DAY]) {
    const at = w.t.now;
    const r = await sync(w);
    assert.strictEqual(r.built.length, 1, 'the run stops at the first failure');
    assert.strictEqual(WATCH.report(w.o).waitUntil, at + wait);
    later(w, wait - 1000);
    if (wait > HOUR) assert.strictEqual((await sync(w)).built.length, 0);
    later(w, HOUR);
  }
  assert.strictEqual(w.calls().length, 4);
});

test('a rejected digest is not tried again, one refused file does not hold back the other, and skip is kept', async () => {
  const w = world();
  w.control({ refuse: 'billing-steps' });
  assert.deepStrictEqual(results(await sync(w)), ['billing-steps:rejected', 'tone-notes:installed']);
  later(w, 2 * DAY);
  assert.strictEqual((await sync(w)).why, 'nothing');
  const calls = w.calls().length;
  w.control({});
  WATCH.skip(w.files['billing-steps'], w.o);
  w.rule('billing-steps', `${ruleText('billing-steps')}more\n`);
  later(w, 2 * DAY);
  assert.strictEqual((await sync(w)).built.length, 0);
  assert.strictEqual(w.calls().length, calls);
});

test('below 10,000 estimated tokens nothing happens', async () => {
  const w = world(['billing-steps']);
  assert.strictEqual((await sync(w)).why, 'small');
  assert.strictEqual(w.calls().length, 0);
});

test('before the first notice nothing happens; a day after it the run comes', async () => {
  const w = world();
  byDefault(w);
  const before = read(w.settings);
  assert.strictEqual((await sync(w)).why, 'no_notice');
  WATCH.noteNotice(w.o);
  later(w, DAY - HOUR);
  assert.strictEqual((await sync(w)).why, 'first_day');
  assert.deepStrictEqual([w.calls().length, read(w.settings)], [0, before]);
  later(w, 2 * HOUR);
  assert.strictEqual((await sync(w)).built.length, 2);
});

test('the switch turned off during a call ends it within 5 s and installs nothing', async () => {
  const w = world();
  w.control({ off: w.features });
  const start = Date.now();
  const r = await sync(w);
  assert.ok(Date.now() - start < 5000);
  assert.deepStrictEqual(results(r).map((x) => x.split(':')[1]), ['stopped']);
  assert.deepStrictEqual(w.installed(), []);
  assert.strictEqual(w.stored(), 'off');
});

test('the child variable starts no look and writes nothing', async () => {
  const w = world();
  w.env.CHEAPER_RULE_COMPACT_CHILD = '1';
  const started = [];
  const start = WATCH.SYNC.start;
  WATCH.SYNC.start = (...a) => started.push(a);
  try {
    assert.strictEqual(WATCH.afterCommand('status', w.o), false);
    assert.strictEqual((await sync(w)).why, 'child');
    assert.deepStrictEqual([started.length, fs.existsSync(w.dir)], [0, false]);
    delete w.env.CHEAPER_RULE_COMPACT_CHILD;
    assert.strictEqual(WATCH.afterCommand('uninstall', w.o), false, 'nothing is built after an uninstall');
    assert.strictEqual(WATCH.afterCommand('status', w.o), true);
    assert.deepStrictEqual(started[0][1].slice(1, 5), ['rules', 'compact', 'sync', '--auto']);
    await sync(w);
    assert.strictEqual(WATCH.afterCommand('status', w.o), false, 'at most once an hour');
    byDefault(w);
    later(w, 2 * HOUR);
    w.o.defaultOn = false;
    fs.rmSync(path.join(w.claude, 'cheaper-rules'), { recursive: true, force: true });
    fs.rmSync(path.join(w.dir, '..', 'rule-compact-sets'), { recursive: true, force: true });
    put(w.settings, '{}');
    assert.strictEqual(WATCH.afterCommand('status', w.o), false, 'off with no loaded set starts nothing');
  } finally {
    WATCH.SYNC.start = start;
  }
});

// F4: a set built by hand before any notice, or with the switch off, is still looked after.
test('a command starts the look for a loaded set whatever the switch and the notice say (FR-018)', async () => {
  const hooksOff = (w) => put(w.settings, JSON.stringify({ ...JSON.parse(read(w.settings)), disableAllHooks: true }));
  const cases = [
    ['no notice', () => {}, 'no_notice'],
    ['no notice, hooks switched off', hooksOff, 'hooks_off'],
    ['off by a variable', (w) => { w.env.CHEAPER_RULE_COMPACT = '0'; }, 'off'],
  ];
  const start = WATCH.SYNC.start;
  const started = [];
  WATCH.SYNC.start = (command, args) => started.push(args.slice(1));
  try {
    for (const [label, arrange, why] of cases) {
      const w = world();
      byDefault(w);
      await WATCH.build([w.files['billing-steps']], w.o);
      arrange(w);
      later(w, 2 * HOUR);
      assert.strictEqual(WATCH.afterCommand('status', w.o), true, label);
      const calls = w.calls().length;
      assert.strictEqual((await WATCH.run(started.pop().slice(2), { ...w.o })).why, why, label);
      assert.strictEqual(w.calls().length, calls, `${label}: nothing is built`);
      assert.strictEqual(WATCH.afterCommand('status', w.o), false, `${label}: once an hour`);
    }
  } finally {
    WATCH.SYNC.start = start;
  }
});

// F5 (FR-014): through the guard and a restore, not the helper alone.
test('an edit made in a copy is kept and named by the guard, and a restore keeps one too', async () => {
  const w = world(['billing-steps', 'tone-notes']);
  await sync(w);
  const RC = require('../src/rule_compact');
  const place = w.place('billing-steps');
  const copy = read(place);
  const kept = () => fs.readdirSync(guard.editedDir(w.claude)).map((n) => read(path.join(guard.editedDir(w.claude), n)));
  fs.writeFileSync(place, `${copy}My first line.\n`);
  const { line } = guard.run({ configDir: w.claude, env: { ...w.env, CHEAPER_FEATURES_FILE: w.features, CLAUDE_PROJECT_DIR: w.project } });
  assert.match(line, /an edit made in a copy was set aside/);
  assert.ok(line.includes(guard.editedDir(w.claude)), line);
  assert.deepStrictEqual(kept(), [`${copy}My first line.\n`]);
  assert.strictEqual(read(place), copy, 'the place is the copy again');
  fs.writeFileSync(place, `${copy}My second line.\n`);
  assert.strictEqual(RC.restore(w.o).ok, true);
  assert.deepStrictEqual(kept().sort(), [`${copy}My first line.\n`, `${copy}My second line.\n`]);
});

// F6 (FR-015): the hook runs a guard that has no record. It ends well, so the `echo` stays silent: it must speak itself.
test('a guard run as the hook with its record gone says what the echo says', async () => {
  const { execSync } = require('child_process');
  const w = world();
  await sync(w);
  const hook = JSON.parse(read(w.settings)).hooks.SessionStart[0].hooks[0].command;
  const run = () => execSync(hook, {
    encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], env: { ...w.env, HOME: w.home, CHEAPER_FEATURES_FILE: w.features },
  });
  assert.doesNotMatch(run(), /did not run/);
  fs.rmSync(path.join(w.claude, 'cheaper-rules', 'manifest.json'));
  const said = run();
  assert.strictEqual(said.trim(), guard.notRun(w.settings));
  fs.rmSync(path.join(w.claude, 'cheaper-rules', 'guard.js'));
  assert.strictEqual(run().trim(), said.trim());
});

test('with the plugin gone nothing new is built, and a loaded set is still looked after', async () => {
  const w = world();
  assert.strictEqual((await sync(w)).ran, true);
  w.rule('shed-rota', ruleText('shed-rota'));
  put(path.join(w.claude, 'plugins', 'installed_plugins.json'), '{"version":2,"plugins":{"other@x":[{}]}}');
  const started = [];
  const start = WATCH.SYNC.start;
  WATCH.SYNC.start = (command, args) => started.push(args.slice(1));
  try {
    later(w, 2 * HOUR);
    assert.strictEqual(WATCH.afterCommand('status', w.o), true);
    assert.ok(!started.pop().includes('--no-build'), 'a set made by command, the plugin never seen: not taken for gone');
    WATCH.noteNotice(w.o);
    assert.strictEqual(WATCH.afterCommand('status', w.o), true);
    assert.ok(started[0].includes('--no-build'));
    const calls = w.calls().length;
    assert.strictEqual((await WATCH.run(started[0].slice(2), { ...w.o })).why, 'no_plugin');
    assert.strictEqual(w.calls().length, calls);
    fs.rmSync(path.join(w.claude, 'cheaper-rules'), { recursive: true, force: true });
    put(path.join(w.dir, 'watch.json'), JSON.stringify({ noticeAt: 1 }));
    later(w, 2 * HOUR);
    assert.strictEqual(WATCH.afterCommand('status', w.o), true, 'a set without its record is looked after');
    const wired = read(w.settings);
    put(w.settings, '{}');
    assert.strictEqual(WATCH.afterCommand('status', w.o), false, 'no loaded set: no look');
    put(w.settings, wired);
    put(path.join(w.claude, 'plugins', 'installed_plugins.json'), '{"version":2,"plugins":{"adaptive-model-router@cheaper-local":[{}]}}');
    assert.strictEqual(WATCH.afterCommand('status', w.o), true);
  } finally {
    WATCH.SYNC.start = start;
  }
});

test('work folders go after 14 days, on a look and after a command; the run list stays', async () => {
  const w = world(['billing-steps']);
  w.env.PATH = '/invented';
  w.o.claude = undefined;
  const age = (f, days) => { const at = new Date(w.t.now - days * DAY); fs.utimesSync(f, at, at); return f; };
  const old = age(put(path.join(w.dir, '20260101-aaaaaa', 'source.md'), 'invented\n'), 15);
  const fresh = age(put(path.join(w.dir, '20260102-bbbbbb', 'source.md'), 'invented\n'), 13);
  const runs = age(put(path.join(w.dir, 'runs.json'), '[]'), 30);
  await sync(w);
  assert.deepStrictEqual([fs.existsSync(path.dirname(old)), fs.existsSync(fresh), fs.existsSync(runs)], [false, true, true]);
  age(fresh, 15);
  w.env.CHEAPER_RULE_COMPACT = '0';
  WATCH.afterCommand('status', w.o);
  assert.strictEqual(fs.existsSync(fresh), false);
});

test('files of six other harnesses are reported and never built', async () => {
  const w = world();
  const six = ['.codex/AGENTS.md', '.grok/AGENTS.md', '.pi/AGENTS.md', '.copilot/AGENTS.md', '.gemini/GEMINI.md', '.config/opencode/AGENTS.md']
    .map((f) => put(path.join(w.home, f), ruleText('invented-harness')));
  const r = await sync(w);
  assert.deepStrictEqual(r.files.filter((f) => f.kind === 'harness').map((f) => f.path).sort(), six.slice().sort());
  assert.ok(r.built.every((b) => !six.includes(b.path)));
});

test('an entry removed by hand restores the set and stores off', async () => {
  const w = world();
  await sync(w);
  put(w.settings, '{}\n');
  later(w, 2 * HOUR);
  assert.strictEqual((await sync(w)).why, 'removed_by_hand');
  assert.deepStrictEqual([w.installed(), w.stored(), fs.existsSync(w.place('billing-steps'))], [[], 'off', false]);
});

test('build by hand: --dry-run stops at the estimate; the command ignores the floor and the day limit', async () => {
  const w = world(['billing-steps']);
  seed(w, [{ at: w.t.now - HOUR, path: '/invented', result: 'installed', tokens: 299000 }]);
  const said = [];
  const dry = await WATCH.build([], { ...w.o, dryRun: true, log: (l) => said.push(l) });
  assert.ok(dry.ok && dry.estimate > 10000);
  assert.strictEqual(w.calls().length, 0);
  assert.ok(!said.join('\n').includes('invoice'), 'no rule text is printed');
  const r = await WATCH.build([], w.o);
  assert.ok(r.ok, JSON.stringify(r));
  assert.deepStrictEqual(w.installed(), ['rules/billing-steps']);
});

test('nothing is paid for while the install would refuse: a broken store, hooks switched off', async () => {
  const w = world(['billing-steps']);
  w.rule('billing-steps', ruleText('billing-steps', 500));
  put(w.features, 'nonsense');
  const said = [];
  const r = await WATCH.build([], { ...w.o, log: (l) => said.push(l) });
  assert.strictEqual(r.ok, false);
  assert.match(said.join('\n'), /no tokens were used: .*cannot be read/);
  assert.strictEqual((await sync(w)).why, 'off');
  fs.rmSync(w.features);
  fs.writeFileSync(w.settings, '{"disableAllHooks": true}');
  later(w, 2 * HOUR);
  assert.strictEqual((await sync(w)).why, 'cannot_install');
  assert.strictEqual(w.calls().length, 0);
});

test('a stored off takes the installed set back at the next look (FR-002)', async () => {
  const w = world();
  await sync(w);
  put(w.features, JSON.stringify({ version: 1, overrides: { rule_compact: 'off' } }));
  later(w, 2 * HOUR);
  assert.strictEqual((await sync(w)).why, 'restored');
  assert.deepStrictEqual([w.installed(), fs.existsSync(w.place('billing-steps'))], [[], false]);
  assert.deepStrictEqual(JSON.parse(read(w.settings)), { theme: 'dark' });
});

// A `claude` that runs `body` first (JavaScript; `call` is true for a model call), then the stand-in.
function wrapped(w, body) {
  return put(path.join(w.home, 'bin', 'claude-wrapped'), `#!/usr/bin/env node
const fs = require('fs'), cp = require('child_process');
const argv = process.argv.slice(2);
const call = argv.includes('--json-schema');
${body}
const r = cp.spawnSync(${JSON.stringify(w.o.claude)}, argv, { stdio: 'inherit' });
process.exit(r.status === null ? 1 : r.status);
`, 0o755);
}
// Runs once, in the install's self-check.
const inSelfCheck = (code) => `if (!call && argv[0] !== '--version' && !fs.existsSync(__filename + '.done')) {
  fs.writeFileSync(__filename + '.done', '');
  ${code}
}`;

test('a switch that goes off by a profile during the install stores nothing (FR-002)', async () => {
  const w = world();
  byDefault(w);
  WATCH.noteNotice(w.o);
  later(w, 2 * DAY);
  const quality = JSON.stringify({ version: 1, overrides: {}, profile: { id: 'quality', members: {} } });
  const claude = wrapped(w, inSelfCheck(`fs.writeFileSync(${JSON.stringify(w.features)}, ${JSON.stringify(quality)});
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 500);`));
  const r = await sync(w, { claude });
  // The check before the first paid call sees it: nothing is built, and nothing is stored.
  assert.deepStrictEqual(r.built.map((b) => b.result), ['stopped']);
  assert.strictEqual(w.stored(), undefined, 'a profile is not the user\'s choice of off');
  assert.deepStrictEqual([w.calls().length, w.installed().length], [0, 0]);
});

test('an uninstall during the self-check is not undone by the install', async () => {
  const w = world(['billing-steps']);
  w.rule('billing-steps', ruleText('billing-steps', 500));
  const before = read(w.settings);
  const root = path.join(w.claude, 'cheaper-rules');
  // As an uninstall does: the run's lock and the set's folder go.
  const claude = wrapped(w, inSelfCheck(`for (const d of ${JSON.stringify([w.dir, root])}) fs.rmSync(d, { recursive: true, force: true });`));
  const r = await sync(w, { claude });
  assert.deepStrictEqual(r.built, []);
  assert.strictEqual(w.calls().length, 0);
  assert.strictEqual(read(w.settings), before);
  assert.ok(!fs.existsSync(root) && !fs.existsSync(w.place('billing-steps')));
});

test('on Windows nothing is built, and status says so (FR-020)', async () => {
  const w = world();
  w.o.platform = 'win32';
  assert.strictEqual((await sync(w)).why, 'windows');
  assert.strictEqual((await WATCH.build([], w.o)).ok, false);
  assert.strictEqual(w.calls().length, 0);
  assert.ok(require('../src/rule_compact').status(w.o).notes.some((n) => n.includes('Windows')));
});

test('an automatic run gets no API key or token; a build by hand keeps them (FR-027)', async () => {
  for (const hand of [false, true]) {
    const w = world();
    w.env.ANTHROPIC_API_KEY = 'invented-not-a-key';
    w.env.ANTHROPIC_AUTH_TOKEN = 'invented-not-a-token';
    const seen = path.join(w.home, 'seen.txt');
    const claude = wrapped(w, `if (call) fs.appendFileSync(${JSON.stringify(seen)},
  [Boolean(process.env.ANTHROPIC_API_KEY), Boolean(process.env.ANTHROPIC_AUTH_TOKEN)].join() + '\\n');`);
    if (hand) await WATCH.build([], { ...w.o, claude }); else await sync(w, { claude });
    const rows = read(seen).trim().split('\n');
    assert.ok(rows.length >= 2, 'the model was called');
    assert.deepStrictEqual([...new Set(rows)], [`${hand},${hand}`]);
  }
});

// F1: only what is needed to find the program and the stored login goes with an automatic call, so a variable nobody
// has listed yet cannot bill another account.
test('an automatic call gets no variable it does not need; a build by hand gets them all (FR-027)', async () => {
  const other = ['CLAUDE_CODE_OAUTH_TOKEN', 'ANTHROPIC_PROFILE', 'INVENTED_PROVIDER_TOKEN'];
  const needed = ['PATH', 'HOME', 'USER', 'CLAUDE_CONFIG_DIR', 'HTTPS_PROXY', 'NODE_EXTRA_CA_CERTS', 'LC_ALL'];
  for (const hand of [false, true]) {
    const w = world();
    for (const name of [...other, ...needed.filter((n) => n !== 'PATH')]) w.env[name] = 'invented';
    w.env.CLAUDE_CONFIG_DIR = w.claude;
    const seen = path.join(w.home, 'seen.txt');
    const claude = wrapped(w, `if (call) fs.appendFileSync(${JSON.stringify(seen)},
  JSON.stringify(${JSON.stringify([...other, ...needed])}.filter((n) => process.env[n] !== undefined)) + '\\n');`);
    if (hand) await WATCH.build([], { ...w.o, claude }); else await sync(w, { claude });
    const rows = read(seen).trim().split('\n').map((l) => JSON.parse(l));
    assert.ok(rows.length >= 2, 'the model was called');
    for (const row of rows) assert.deepStrictEqual(row, hand ? [...other, ...needed] : needed, `by hand: ${hand}`);
  }
});

test('another address or key for claude: an automatic run makes no call and says why (FR-027)', async () => {
  const cases = [
    ['the shell', (w) => { w.env.ANTHROPIC_BASE_URL = 'http://models.invented-host.test'; }, 'ANTHROPIC_BASE_URL'],
    ['a provider switch', (w) => { w.env.CLAUDE_CODE_USE_BEDROCK = '1'; }, 'CLAUDE_CODE_USE_BEDROCK'],
    ['a port Cheaper did not record', (w) => { w.env.ANTHROPIC_BASE_URL = 'http://127.0.0.1:4999'; }, 'ANTHROPIC_BASE_URL'],
    ['the settings file, address', (w) => put(w.settings, '{"env":{"ANTHROPIC_BASE_URL":"http://models.invented-host.test"}}'), 'ANTHROPIC_BASE_URL'],
    ['the settings file, key', (w) => put(w.settings, '{"env":{"ANTHROPIC_API_KEY":"invented-not-a-key"}}'), 'ANTHROPIC_API_KEY'],
    ['the settings file, helper', (w) => put(w.settings, '{"apiKeyHelper":"/invented/helper"}'), 'apiKeyHelper'],
    ...['CLAUDE_CODE_OAUTH_TOKEN', 'ANTHROPIC_PROFILE', 'ANTHROPIC_FEDERATION_RULE_ID', 'ANTHROPIC_ORGANIZATION_ID',
      'ANTHROPIC_IDENTITY_TOKEN_FILE'].map((name) => [`the settings file, ${name}`,
      (w) => put(w.settings, JSON.stringify({ env: { [name]: 'invented-not-a-value' } })), name]),
    ['managed settings', (w) => put(w.o.managedFile, '{"env":{"ANTHROPIC_AUTH_TOKEN":"invented-not-a-token"}}'), 'ANTHROPIC_AUTH_TOKEN'],
  ];
  for (const [label, arrange, name] of cases) {
    const w = world();
    arrange(w);
    const r = await sync(w);
    assert.strictEqual(r.why, 'another_account', label);
    assert.ok(r.detail.includes(name) && !/invented-not-a|models\.invented/.test(r.detail), `${label}: names the key, never a value`);
    assert.strictEqual(w.calls().length, 0, label);
    assert.ok(WATCH.report(w.o).noAutoBuild.includes(name), `${label}: status says it`);
  }
});

test('Cheaper\'s own gateway and the provider address do not stop the run, and no address goes with a call (FR-027)', async () => {
  const w = world();
  put(path.join(w.home, '.cheaper', 'gateway.pid'), 'pid=1\nport=4123\n');
  put(w.settings, '{"env":{"ANTHROPIC_BASE_URL":"http://127.0.0.1:4123"}}');
  w.env.ANTHROPIC_BASE_URL = 'http://localhost:4123';
  assert.strictEqual((await sync(w)).built.length, 2);
  assert.ok(w.calls().length >= 4);
  assert.deepStrictEqual([...new Set(w.calls().map((c) => c.address))], [null]);
  const other = world();
  put(other.settings, '{"env":{"ANTHROPIC_BASE_URL":"https://api.anthropic.com/"}}');
  assert.strictEqual((await sync(other)).built.length, 2);
});

test('a setting that comes to leave out a copy takes that source back at the next look (FR-016)', async () => {
  const w = world(['billing-steps', 'tone-notes']);
  await sync(w);
  const settings = JSON.parse(read(w.settings));
  settings.claudeMdExcludes.push(`${path.join(w.claude, 'rules', 'cheaper-compact')}/**/billing-steps.md`);
  put(w.settings, JSON.stringify(settings));
  later(w, 2 * HOUR);
  await sync(w);
  assert.deepStrictEqual(w.installed(), ['rules/tone-notes']);
  assert.ok(!JSON.parse(read(w.settings)).claudeMdExcludes.includes(w.files['billing-steps']), 'the original loads again');
});

test('a look takes a set without its record back, and one with hooks switched off (FR-018)', async () => {
  for (const spoil of [
    (w) => fs.rmSync(path.join(w.claude, 'cheaper-rules'), { recursive: true }),
    (w) => put(w.settings, JSON.stringify({ ...JSON.parse(read(w.settings)), disableAllHooks: true })),
  ]) {
    const w = world();
    await sync(w);
    assert.ok(w.installed().length);
    spoil(w);
    later(w, 2 * HOUR);
    assert.match((await sync(w)).why, /^(record_lost|hooks_off)$/);
    assert.strictEqual(JSON.parse(read(w.settings)).claudeMdExcludes, undefined);
    assert.strictEqual(fs.existsSync(w.place('billing-steps')), false);
  }
});

// M6: the lock of a run is taken away by an uninstall.
test('an uninstall during a model call ends the run and nothing is written back', async () => {
  const w = world();
  const lock = path.join(w.dir, 'watch.lock');
  w.control({ touch: lock, hang: true });
  const running = sync(w);
  while (!w.calls().length) await new Promise((r) => setTimeout(r, 50));
  fs.rmSync(w.dir, { recursive: true, force: true });
  const r = await running;
  assert.deepStrictEqual(r.built, []);
  assert.strictEqual(fs.existsSync(path.join(w.dir, 'runs.json')), false);
  assert.deepStrictEqual(w.installed(), []);
});

// M8: an entry taken out by hand while a run goes on is not put back.
test('a removal by hand during an automatic run ends it and stores off', async () => {
  const w = world();
  await sync(w);
  w.rule('shed-rota', ruleText('shed-rota', 500), 60);
  const claude = wrapped(w, inSelfCheck(`fs.writeFileSync(${JSON.stringify(w.settings)}, '{}');`));
  later(w, 2 * DAY);
  const record = path.join(w.claude, 'cheaper-rules', 'manifest.json');
  put(record, JSON.stringify({ ...JSON.parse(read(record)), checkedVersions: [] }));
  await sync(w, { claude });
  assert.deepStrictEqual(w.installed(), []);
  assert.strictEqual(w.stored(), 'off');
  assert.strictEqual(JSON.parse(read(w.settings)).claudeMdExcludes, undefined);
});

// M20 (FR-003): a build by hand is no yes for the other files.
test('after a build by hand of one file nothing else is built before the notice and its day', async () => {
  const w = world(['billing-steps', 'tone-notes']);
  byDefault(w);
  const said = [];
  await WATCH.build([w.files['billing-steps']], { ...w.o, log: (l) => said.push(l) });
  assert.match(said.join('\n'), /By itself: nothing until the first notice/);
  assert.deepStrictEqual(w.installed(), ['rules/billing-steps']);
  assert.strictEqual(w.stored(), undefined);
  later(w, 2 * DAY);
  assert.strictEqual((await sync(w)).why, 'no_notice');
  assert.deepStrictEqual(w.installed(), ['rules/billing-steps']);
});

// F2 (FR-003): off by a variable or a profile, a command for one file is refused. It stores no `on`, which would open
// the run for every other file with no notice.
test('off by a variable or the Quality profile, a build or install by hand is refused and stores nothing', async () => {
  const RC = require('../src/rule_compact');
  const quality = (overrides) => JSON.stringify({ version: 1, overrides, profile: { id: 'quality', members: {} } });
  const ways = [
    ['a variable', (w) => { w.env.CHEAPER_RULE_COMPACT = '0'; }, undefined],
    ['the Quality profile', (w) => { byDefault(w); put(w.features, quality({})); }, undefined],
    ['a stored off under Quality', (w) => { byDefault(w); put(w.features, quality({ rule_compact: 'off' })); }, 'off'],
  ];
  for (const [label, switchOff, stored] of ways) {
    const w = world();
    await sync(w);
    const dirs = fs.readdirSync(w.dir).map((n) => path.join(w.dir, n)).filter((d) => fs.existsSync(path.join(d, 'meta.json')));
    RC.restore(w.o);
    later(w, DAY + HOUR);
    switchOff(w);
    const calls = w.calls().length;
    const said = [];
    assert.strictEqual((await WATCH.build([w.files['billing-steps']], { ...w.o, log: (l) => said.push(l) })).ok, false, label);
    assert.match(said.join('\n'), /is off here/, label);
    const got = await RC.install(dirs[0], w.o);
    assert.deepStrictEqual([got.ok, /is off here/.test(got.reason)], [false, true], `${label}: ${got.reason}`);
    assert.deepStrictEqual([w.calls().length, w.installed(), w.stored()], [calls, [], stored], label);
  }
});

test('a build by hand after the notice and its day says that the other files are compacted too', async () => {
  const w = world(['billing-steps', 'tone-notes']);
  byDefault(w);
  WATCH.noteNotice(w.o);
  later(w, 2 * DAY);
  const said = [];
  await WATCH.build([w.files['billing-steps']], { ...w.o, log: (l) => said.push(l) });
  assert.match(said.join('\n'), /By itself: the first notice is more than a day old, so other new and changed/);
});

// M13: the notice shown for one config folder is not one for another.
test('a notice stands for the config folder it was shown in only', async () => {
  const w = world();
  byDefault(w);
  WATCH.noteNotice(w.o);
  later(w, 2 * DAY);
  const other = path.join(w.home, 'other-claude');
  for (const n of ['seed-notes', 'tool-shed']) {
    const f = put(path.join(other, 'rules', `${n}.md`), ruleText(n));
    const at = new Date(w.t.now - HOUR);
    fs.utimesSync(f, at, at);
  }
  assert.strictEqual((await sync(w, { claudeDir: other })).why, 'no_notice');
});

// M7: a result that could not be installed is not paid for, neither once nor again.
test('no call is made while the self-check is inconclusive, and a .DS_Store refuses nothing', async () => {
  const w = world();
  const claude = wrapped(w, `if (!call && argv[0] !== '--version') process.exit(0);`);
  const r = await sync(w, { claude });
  assert.deepStrictEqual(r.built.map((b) => b.result), ['unchecked']);
  assert.strictEqual(w.calls().length, 0);
  later(w, 2 * HOUR);
  assert.strictEqual((await sync(w)).why, 'waiting', 'the check is not run again within the day');
  put(path.join(w.claude, 'rules', 'cheaper-compact', '.DS_Store'), 'x');
  later(w, DAY);
  assert.deepStrictEqual(results(await sync(w)), ['billing-steps:installed', 'tone-notes:installed']);
});

test('a copy that passed and could not be installed is installed later without a call', async () => {
  const w = world();
  const claude = wrapped(w, `if (call) { fs.mkdirSync(${JSON.stringify(path.join(w.claude, 'rules', 'cheaper-compact'))}, { recursive: true }); fs.writeFileSync(${JSON.stringify(path.join(w.claude, 'rules', 'cheaper-compact', 'mine.md'))}, 'mine'); }`);
  await sync(w, { claude });
  assert.deepStrictEqual(w.installed(), []);
  const calls = w.calls().length;
  fs.rmSync(path.join(w.claude, 'rules', 'cheaper-compact', 'mine.md'));
  later(w, DAY + HOUR);
  const r = await sync(w);
  assert.ok(w.installed().length >= 1);
  assert.strictEqual(r.built[0].tokens, 0);
  assert.ok(w.calls().length <= calls + 2, 'at most the file that was never built');
});

// M7, M11: a call that is cut off or answers nothing was still paid for, and a slow file does not stop the others.
test('a slow call counts an estimate against that file and the next file is built', async () => {
  const w = world();
  const claude = wrapped(w, `if (call && argv[0] !== '--version' && !fs.existsSync(__filename + '.slow')) {
    fs.writeFileSync(__filename + '.slow', ''); Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 30000); process.exit(1); }`);
  const r = await sync(w, { claude, callMs: 4000 });
  assert.deepStrictEqual(r.built.map((b) => b.result).sort(), ['installed', 'too_slow']);
  assert.ok(r.built.find((b) => b.result === 'too_slow').tokens > 0);
});

// F3: a call that the end of the run would cut is not started. The next look makes it, and only it.
test('a run whose time or day is over between two calls pays the writer once (FR-027)', async () => {
  const MINUTE = 60 * 1000;
  const cases = [
    // Each call takes 11 of the run's 20 minutes, so the reviewer no longer fits.
    ['the run time', (w) => ({ clock: () => w.t.now + w.calls().length * 11 * MINUTE }), 2 * HOUR],
    // The writer's reply takes the day past its limit.
    ['the day limit', (w) => { w.control({ usage: 300000 }); return {}; }, DAY + HOUR],
  ];
  for (const [label, arrange, wait] of cases) {
    const w = world(['billing-steps']);
    w.rule('billing-steps', ruleText('billing-steps', 500));
    const extra = arrange(w);
    const roles = () => w.calls().map((c) => c.role);
    assert.deepStrictEqual(results(await sync(w, extra)), ['billing-steps:unfinished'], label);
    assert.deepStrictEqual(roles(), ['writer'], label);
    w.control({});
    later(w, wait);
    assert.deepStrictEqual(results(await sync(w, extra)), ['billing-steps:installed'], label);
    assert.deepStrictEqual(roles(), ['writer', 'reviewer'], label);
  }
});

test('a profile switched on during a later build leaves the installed set (FR-002)', async () => {
  const w = world();
  await sync(w);
  delete w.env.CHEAPER_RULE_COMPACT;
  w.o.defaultOn = true;
  WATCH.noteNotice(w.o);
  w.rule('shed-rota', ruleText('shed-rota', 500), 60);
  later(w, 2 * DAY);
  const quality = JSON.stringify({ version: 1, overrides: {}, profile: { id: 'quality', members: {} } });
  const claude = wrapped(w, `if (call) { fs.writeFileSync(${JSON.stringify(w.features)}, ${JSON.stringify(quality)});
  Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 500); }`);
  const r = await sync(w, { claude });
  assert.deepStrictEqual(r.built.map((b) => b.result), ['stopped']);
  assert.strictEqual(w.installed().length, 2, 'the set stays');
  assert.strictEqual(w.stored(), undefined);
});

test('the line off leaves goes after a day by a look or a command (FR-018)', async () => {
  for (const by of ['look', 'command']) {
    const w = world();
    await sync(w);
    require('../src/rule_compact').off({ ...w.o, env: w.env });
    const note = path.join(w.claude, 'rules', 'cheaper-compact', 'cheaper-restored-note.md');
    assert.ok(fs.existsSync(note), by);
    const old = new Date(w.t.now - 2 * DAY);
    fs.utimesSync(note, old, old);
    if (by === 'look') await sync(w);
    else WATCH.afterCommand('status', w.o);
    assert.strictEqual(fs.existsSync(note), false, by);
  }
});

test('skip --undo takes a file back, and a store of another version starts no restore', async () => {
  const w = world();
  await sync(w);
  const file = w.files['billing-steps'];
  assert.strictEqual(WATCH.skip(file, w.o).length, 1);
  assert.strictEqual(WATCH.skip(file, { ...w.o, undo: true }).length, 0);
  later(w, DAY + HOUR);
  await sync(w);
  const before = w.installed().length;
  put(w.features, JSON.stringify({ version: 2, overrides: { rule_compact: 'off' } }));
  later(w, 2 * HOUR);
  await sync(w);
  assert.strictEqual(w.installed().length, before, 'an unusable store leaves the set in place (FR-002)');
});
