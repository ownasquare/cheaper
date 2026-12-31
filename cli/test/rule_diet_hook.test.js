'use strict';
// The plugin hook's part of the rule diet (spec 013 T004). Temporary HOME and config folder in every test; CHEAPER_BIN
// points at a script that only writes a marker, so no real scan is ever started.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const HOOK = path.join(__dirname, '..', 'assets', 'plugin', 'hooks', 'thrift.js');
const T = require(HOOK);
const R = require('../src/rule_diet');

const ENV_KEYS = ['HOME', 'CLAUDE_CONFIG_DIR', 'CHEAPER_HOOK_STATE', 'CLAUDE_PLUGIN_DATA', 'CHEAPER_FEATURES_FILE',
  'CHEAPER_RULE_DIET', 'CHEAPER_LAYERS_DISABLE', 'CHEAPER_BIN', 'CHEAPER_MEMORY_BUDGET', 'CHEAPER_IDLE_ADVISOR',
  'CHEAPER_SCRIPT_RUNNER'];
const NOW = Date.parse('2026-12-29T12:00:00Z');
const DAY = 86400000;

function sandbox(t) {
  const root = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'rdh-')));
  const saved = {};
  for (const k of ENV_KEYS) { saved[k] = process.env[k]; delete process.env[k]; }
  const home = path.join(root, 'home');
  const claude = path.join(home, '.claude');
  const state = path.join(root, 'state');
  const shop = path.join(root, 'shop');
  const depot = path.join(root, 'depot');
  for (const d of [claude, shop, depot]) fs.mkdirSync(d, { recursive: true });
  const marker = path.join(root, 'marker');
  const bin = path.join(root, 'fake-cheaper.js');
  fs.writeFileSync(bin, `require('fs').appendFileSync(${JSON.stringify(marker)}, process.argv.slice(2).join(' ') + '\\n');\n`);
  Object.assign(process.env, { HOME: home, CLAUDE_CONFIG_DIR: claude, CHEAPER_HOOK_STATE: state, CHEAPER_BIN: bin,
    CHEAPER_MEMORY_BUDGET: '100000000' }); // a temp folder can sit below a real home with its own CLAUDE.md
  const realStart = T.SYNC.start;
  const started = [];
  const restoreOnly = [];
  T.SYNC.start = (command, args) => {
    started.push(args.slice(args.indexOf('--project') + 1, args.indexOf('--project') + 2)[0]);
    restoreOnly.push(args.includes('--restore-only'));
  };
  t.after(() => {
    T.SYNC.start = realStart;
    for (const k of ENV_KEYS) { if (saved[k] === undefined) delete process.env[k]; else process.env[k] = saved[k]; }
    // The real-CLI test leaves a child that may still be writing here (ENOTEMPTY on CI): retry.
    fs.rmSync(root, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 });
  });
  const record = (projects) => {
    fs.mkdirSync(path.join(home, '.cheaper'), { recursive: true });
    fs.writeFileSync(path.join(home, '.cheaper', 'rule-diet.json'), JSON.stringify({ version: 1, projects }));
  };
  const held = (...names) => ({ [shop]: { applied: { names, paths: names.map((n) => path.join(claude, 'rules', n + '.md')) } } });
  const start = (cwd, source, now) => T.handle({ hook_event_name: 'SessionStart', session_id: 's', cwd, source: source || 'startup' }, now || NOW);
  return { root, home, claude, state, shop, depot, marker, started, restoreOnly, record, held, start, realStart };
}

test('off with nothing on record starts nothing, writes no stamp and says what it said before', (t) => {
  const s = sandbox(t);
  const out = s.start(s.shop);
  assert.deepEqual(s.started, []);
  assert.ok(!fs.existsSync(path.join(s.state, 'rule-diet-started.json')));
  const script = require('../assets/plugin/hooks/script_rule');
  assert.equal(out, fs.readFileSync(path.join(path.dirname(HOOK), 'context', 'router-policy.md'), 'utf8') + '\n' + T.THREAD_RULE
    + '\n' + script.rule('adaptive-model-router:' + script.AGENT_NAME));
});

for (const state of ['shadow', 'on']) {
  test(state + ' starts one sync a day for each project', (t) => {
    const s = sandbox(t);
    process.env.CHEAPER_RULE_DIET = state;
    s.start(s.shop);
    s.start(s.shop, 'startup', NOW + 3600000);
    assert.deepEqual(s.started, [s.shop]);
    s.start(s.depot);
    s.start(s.shop, 'startup', NOW + DAY + 1000);
    assert.deepEqual(s.started, [s.shop, s.depot, s.shop]);
  });
}

test('off or shadow with exclusions on record starts a sync at every start', (t) => {
  const s = sandbox(t);
  s.record(s.held('billing-steps'));
  s.start(s.depot);
  s.start(s.depot);
  process.env.CHEAPER_RULE_DIET = 'shadow';
  s.start(s.depot);
  assert.equal(s.started.length, 3);
  assert.deepEqual(s.restoreOnly, [false, true, true], 'the history is read once a day; after that only the restore is wanted');
});

test('resume, compact and a missing state folder start nothing', (t) => {
  const s = sandbox(t);
  process.env.CHEAPER_RULE_DIET = 'on';
  s.start(s.shop, 'resume');
  s.start(s.shop, 'compact');
  delete process.env.CHEAPER_HOOK_STATE;
  s.start(s.shop);
  assert.deepEqual(s.started, []);
});

test('the real start is a detached process that runs `rules sync --project <root> --auto`', async (t) => {
  const s = sandbox(t);
  T.SYNC.start = s.realStart;
  process.env.CHEAPER_RULE_DIET = 'shadow';
  fs.mkdirSync(path.join(s.shop, 'src'));
  fs.mkdirSync(path.join(s.shop, '.git'));
  const r = spawnSync(process.execPath, [HOOK], {
    input: JSON.stringify({ hook_event_name: 'SessionStart', session_id: 'p', source: 'startup', cwd: path.join(s.shop, 'src') }),
    env: process.env, encoding: 'utf8', timeout: 20000,
  });
  assert.equal(r.status, 0, r.stderr);
  for (let i = 0; i < 200 && !fs.existsSync(s.marker); i++) await new Promise((done) => setTimeout(done, 50));
  assert.equal(fs.readFileSync(s.marker, 'utf8'), 'rules sync --project ' + s.shop + ' --auto\n');
});

test('the hook starts the real CLI, which scans that project', async (t) => {
  const s = sandbox(t);
  T.SYNC.start = s.realStart;
  process.env.CHEAPER_RULE_DIET = 'shadow';
  process.env.CHEAPER_BIN = path.join(__dirname, '..', 'bin', 'cheaper.js');
  fs.mkdirSync(path.join(s.claude, 'rules'));
  fs.writeFileSync(path.join(s.claude, 'rules', 'billing-steps.md'), '`ledger_export` `runNightly` `invoice.sync`\n');
  s.start(s.shop);
  const scan = path.join(s.home, '.cheaper', 'rule-diet-scan.json');
  for (let i = 0; i < 400 && !fs.existsSync(scan); i++) await new Promise((done) => setTimeout(done, 50));
  assert.ok(fs.readFileSync(scan, 'utf8').includes(s.shop), 'the scan names this project');
});

test('the hook and the CLI read the switch the same way', (t) => {
  const s = sandbox(t);
  const store = path.join(s.root, 'features.json');
  process.env.CHEAPER_FEATURES_FILE = store;
  const stored = (v) => JSON.stringify({ version: 1, overrides: { rule_diet: v } });
  for (const [file, env, kill, want] of [
    [null, '', '', 'off'], [null, 'shadow', '', 'shadow'], [null, 'on', '', 'on'], [null, 'yes', '', 'off'], [null, 'ON', '', 'on'],
    [stored('on'), 'shadow', '', 'on'], [stored('off'), 'on', '', 'off'], [stored('shadow'), '', '', 'shadow'],
    [stored('maybe'), 'on', '', 'on'], ['{ broken', 'shadow', '', 'shadow'], ['{ broken', '', '', 'off'],
    [stored('on'), 'on', '1', 'off'],
  ]) {
    if (file === null) fs.rmSync(store, { force: true }); else fs.writeFileSync(store, file);
    process.env.CHEAPER_RULE_DIET = env;
    process.env.CHEAPER_LAYERS_DISABLE = kill;
    const label = [file, env, kill].join(' | ');
    assert.equal(T.ruleDietMode(), want, 'hook ' + label);
    assert.equal(R.mode({ home: s.home, env: process.env, projectDir: s.shop }), want, 'cli ' + label);
  }
});

test('the hook and the CLI find the same project root', (t) => {
  const s = sandbox(t);
  const main = path.join(s.root, 'main');
  const lane = path.join(s.root, 'lane');
  const sub = path.join(s.root, 'sub');
  fs.mkdirSync(path.join(main, '.git', 'worktrees', 'lane'), { recursive: true });
  fs.mkdirSync(path.join(main, 'a', 'b'), { recursive: true });
  fs.mkdirSync(lane);
  fs.writeFileSync(path.join(lane, '.git'), 'gitdir: ' + path.join(main, '.git', 'worktrees', 'lane') + '\n');
  fs.mkdirSync(sub);
  fs.writeFileSync(path.join(sub, '.git'), 'gitdir: ../main/.git/modules/sub\n');
  const link = path.join(s.root, 'link');
  fs.symlinkSync(main, link);
  for (const [from, want] of [[link, link], [main, main], [path.join(main, 'a', 'b'), main], [lane, main], [sub, sub], [s.shop, s.shop]]) {
    assert.equal(T.resolveRoot(from), want, 'hook ' + from);
    assert.equal(R.resolveRoot(from), want, 'cli ' + from);
  }
});

test('session start names the rules excluded in this project, at every source, and nowhere else', (t) => {
  const s = sandbox(t);
  s.record(s.held('billing-steps', 'tone-notes'));
  for (const source of ['startup', 'resume', 'compact']) {
    const out = s.start(s.shop, source);
    assert.ok(out.includes('[Cheaper rules] Not loaded in this project, no sign of use in its history: billing-steps, tone-notes.'), source);
    assert.ok(out.includes(path.join(s.claude, 'rules') + path.sep + '<name>.md first.'), source);
  }
  assert.ok(!s.start(s.depot).includes('[Cheaper rules]'));
  s.record({});
  assert.ok(!s.start(s.shop).includes('[Cheaper rules]'));
});

test('the line stays within 600 characters and counts what it left out', (t) => {
  const s = sandbox(t);
  const names = Array.from({ length: 60 }, (_, i) => 'a-rather-long-invented-rule-name-number-' + i);
  s.record(s.held(...names));
  const line = T.ruleLine(s.shop);
  assert.ok(line.length <= 600, String(line.length));
  const shown = line.match(/a-rather-long-invented-rule-name-number-\d+/g).length;
  assert.ok(shown >= 1);
  assert.ok(line.includes('and ' + (60 - shown) + ' more (cheaper rules status)'), line);
});

test('the memory notice leaves out excluded files and counts rules in subfolders', (t) => {
  const s = sandbox(t);
  const rules = path.join(s.claude, 'rules');
  fs.mkdirSync(path.join(rules, 'deep', 'er'), { recursive: true });
  fs.writeFileSync(path.join(rules, 'billing-steps.md'), 'x'.repeat(3500));
  fs.writeFileSync(path.join(rules, 'tone-notes.md'), 'x'.repeat(3500));
  fs.writeFileSync(path.join(rules, 'deep', 'er', 'nightly-notes.md'), 'x'.repeat(3500));
  const names = () => T.alwaysLoadedMemory(s.shop).filter((f) => f.file.startsWith(rules)).map((f) => path.basename(f.file)).sort();
  assert.deepEqual(names(), ['billing-steps.md', 'nightly-notes.md', 'tone-notes.md']);
  const put = (file, list) => {
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, JSON.stringify({ claudeMdExcludes: list }));
  };
  put(path.join(s.shop, '.claude', 'settings.local.json'), [path.join(rules, 'billing-steps.md')]);
  assert.deepEqual(names(), ['nightly-notes.md', 'tone-notes.md']);
  put(path.join(s.claude, 'settings.json'), ['**/deep/**']);
  assert.deepEqual(names(), ['tone-notes.md']);
  put(path.join(s.shop, '.claude', 'settings.json'), [rules + '/*.md']);
  assert.deepEqual(names(), []);
});
