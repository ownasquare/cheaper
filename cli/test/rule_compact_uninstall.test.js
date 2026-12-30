'use strict';
// 014 T006 (FR-018, SC-008): uninstall and purge restore the originals first. Temporary home and config folder,
// invented rules, a stand-in `claude`.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const { spawnSync } = require('child_process');

const RC = require('../src/rule_compact');
const W = require('../src/rule_work');

const sha = (x) => crypto.createHash('sha256').update(x).digest('hex');
const made = [];
test.after(() => made.forEach((d) => fs.rmSync(d, { recursive: true, force: true })));
const read = (f) => (fs.existsSync(f) ? fs.readFileSync(f, 'utf8') : null);
const put = (f, body, mode) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, body, mode ? { mode } : undefined); return f; };

const original = (name) => `# ${name}\n\n- Send the ${name} invoice on day 3 of each month.\n\n`
  + `History of ${name}: ${'agreed after a long talk in the spring meeting and written down for the curious. '.repeat(5)}\n`;

const SETTINGS = `{
    "theme": "dark",
    "claudeMdExcludes": [
        "/invented/mine.md"
    ],
    "hooks": {
        "SessionStart": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": "true"
                    }
                ]
            }
        ]
    },
    "last": 1
}
`;

function world() {
  const home = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'rci-')));
  made.push(home);
  const claude = path.join(home, '.claude');
  const project = path.join(home, 'proj');
  fs.mkdirSync(project);
  const rule = (name) => put(path.join(claude, 'rules', `${name}.md`), original(name));
  const settings = put(path.join(claude, 'settings.json'), SETTINGS, 0o640);
  const bin = path.join(home, 'bin');
  const o = { home, env: {}, claudeDir: claude, projectDir: project, managedFile: path.join(home, 'managed.json') };
  const w = { home, claude, project, settings, bin, o, billing: rule('billing-steps'), tone: rule('tone-notes') };
  w.place = (name) => path.join(claude, 'rules', 'cheaper-compact', 'rules', `${name}.md`);
  w.record = path.join(claude, 'cheaper-rules', 'manifest.json');
  return w;
}

// A work folder that passed, made with the real prepare and check.
function passed(w, source) {
  const name = path.basename(source, '.md');
  const made1 = W.prepare({ root: path.join(w.home, '.cheaper', 'rule-compact'), configDir: w.claude, projectDir: w.project, sourcePath: source });
  assert.ok(made1.ok, made1.reason);
  const dir = made1.dir;
  const head = read(path.join(dir, 'copy.md'));
  put(path.join(dir, 'copy.md'), `${head}# ${name}\n- Send ${name} invoice day 3 of each month.\n`);
  const entries = [
    { from: 1, to: 1, how: 'verbatim', at: [2, 2] }, { from: 3, to: 3, how: 'compacted', at: [3, 3] },
    { from: 5, to: 5, how: 'moved', why: 'history' },
  ];
  put(path.join(dir, 'ledger.json'), JSON.stringify({ entries }));
  put(path.join(dir, 'writer.json'), JSON.stringify({ id: 'writer-1', model: 'invented' }));
  const first = W.check({ dir, configDir: w.claude });
  assert.strictEqual(first.state, 'needs_judgement', JSON.stringify(first));
  const copySha = sha(read(path.join(dir, 'copy.md')));
  const answer = (e, verdict) => ({ from: e.from, to: e.to, verdict, quote: 'invoice' });
  put(path.join(dir, 'judgement.json'), JSON.stringify({
    id: 'reviewer-1', model: 'invented', copySha,
    judgements: entries.map((e) => (e.how === 'moved' ? answer(e, 'background') : { ...answer(e, 'same'), quote: e.how === 'compacted' ? 'invoice day 3' : undefined })),
    planted: W.plantedEntries().map((e) => answer(e, W.PLANTED.losses.includes(e.from) ? 'changed' : 'same')),
  }));
  const last = W.check({ dir, configDir: w.claude });
  assert.strictEqual(last.state, 'passed', JSON.stringify(last));
  return dir;
}

// A stand-in `claude`: runs the SessionStart hooks, then sends the rule files the settings leave in.
function standIn(w, mode, version = '9.9.9') {
  const file = path.join(w.bin, `claude-${mode}-${version}`);
  put(file, `#!/usr/bin/env node
const fs = require('fs'), path = require('path'), cp = require('child_process');
const mode = ${JSON.stringify(mode)}, log = ${JSON.stringify(`${file}.log`)};
if (process.argv[2] === '--version') { console.log(${JSON.stringify(version)} + ' (Claude Code)'); process.exit(0); }
const dir = process.env.CLAUDE_CONFIG_DIR;
fs.appendFileSync(log, JSON.stringify(process.env) + '\\n');
const calls = fs.readFileSync(log, 'utf8').trim().split('\\n').length;
let s = {};
try { s = JSON.parse(fs.readFileSync(path.join(dir, 'settings.json'), 'utf8')); } catch {}
if (!(mode === 'stale' && calls === 3)) for (const g of (s.hooks || {}).SessionStart || []) for (const h of g.hooks) cp.execSync(h.command);
const walk = (d) => { let n = []; try { n = fs.readdirSync(d, { withFileTypes: true }); } catch {} return n.flatMap((e) => (e.isDirectory() ? walk(path.join(d, e.name)) : [path.join(d, e.name)])); };
let files = [path.join(dir, 'CLAUDE.md'), ...walk(path.join(dir, 'rules'))];
if (mode !== 'both') files = files.filter((f) => !(s.claudeMdExcludes || []).includes(f));
if (mode === 'neither') files = files.filter((f) => !f.includes('cheaper-compact'));
if (mode === 'nobaseline') files = [];
const body = files.map((f) => { try { return fs.readFileSync(f, 'utf8'); } catch { return ''; } }).join('');
fetch(process.env.ANTHROPIC_BASE_URL + '/v1/messages', { method: 'POST', body }).then((r) => r.text()).then(() => process.exit(1));
`, 0o755);
  return file;
}

const install = async (w, extra) => {
  const r = await RC.install(passed(w, w.billing), { ...w.o, claude: standIn(w, 'ok'), ...extra });
  assert.ok(r.ok, r.reason);
};

function snapshot(dir) {
  const out = [];
  for (const n of fs.readdirSync(dir, { withFileTypes: true })) {
    const f = path.join(dir, n.name);
    if (n.isDirectory()) out.push(f, ...snapshot(f));
    else out.push(`${f}:${sha(fs.readFileSync(f))}`);
  }
  return out.sort();
}

// The uninstaller in its own process, on this home. The login entry is stubbed: `disable` would ask the real launchd.
function cli(w, ...args) {
  const src = path.join(__dirname, '..', 'src');
  const code = `require(${JSON.stringify(path.join(src, 'autostart'))}).disable = () => ({ ok: true, msg: 'autostart -> (stub)' });`
    + `require(${JSON.stringify(path.join(src, 'uninstall'))}).run(${JSON.stringify(args)});`;
  const env = { PATH: '/usr/bin:/bin', HOME: w.home, USERPROFILE: w.home, CLAUDE_CONFIG_DIR: w.claude };
  const r = spawnSync(process.execPath, ['-e', code], { env, cwd: w.home, encoding: 'utf8', timeout: 60000 });
  return { status: r.status, out: r.stdout + r.stderr };
}

const cheaper = (w) => path.join(w.home, '.cheaper');
const stored = (w) => JSON.parse(read(path.join(cheaper(w), 'features.json'))).overrides.rule_compact;

for (const args of [[], ['gateway', '--purge']]) {
  test(`uninstall ${args.join(' ')} leaves no entry, key, hook or file`, async () => {
    const w = world();
    const before = snapshot(w.claude);
    await install(w);
    assert.notDeepStrictEqual(snapshot(w.claude), before, 'installed');
    const r = cli(w, ...args);
    assert.strictEqual(r.status, 0, r.out);
    assert.match(r.out, /1 original\(s\) load again; restart open Claude sessions/);
    assert.strictEqual(read(w.settings), SETTINGS);
    assert.deepStrictEqual(snapshot(w.claude), before);
    if (args.includes('--purge')) assert.strictEqual(fs.existsSync(cheaper(w)), false);
    else assert.strictEqual(fs.existsSync(path.join(cheaper(w), 'features.json')), false, 'an uninstall is not the user switching the feature off');
  });
}

test('an unparsable settings file stops the purge, keeps the places and names the fix', async () => {
  const w = world();
  await install(w);
  fs.writeFileSync(w.settings, '{ broken');
  for (const args of [['gateway', '--purge'], ['rule-compact', '--purge']]) {
    const r = cli(w, ...args);
    assert.strictEqual(r.status, 1, r.out);
    assert.match(r.out, /refusing to delete/);
    assert.ok(r.out.includes(w.settings), r.out);
    assert.match(r.out, /cheaper rules compact off/);
    assert.ok(fs.existsSync(cheaper(w)), 'the purge stopped');
    assert.strictEqual(read(w.place('billing-steps')), original('billing-steps'));
    assert.ok(fs.existsSync(w.record));
    assert.ok(fs.existsSync(path.join(w.claude, 'cheaper-rules', 'guard.js')));
  }
  assert.strictEqual(read(w.settings), '{ broken');
});

test('a user who never used it gets no new file', () => {
  const w = world();
  const before = snapshot(w.claude);
  const r = cli(w);
  assert.strictEqual(r.status, 0, r.out);
  assert.match(r.out, /rule-compact -> \(not installed by Cheaper\)/);
  assert.deepStrictEqual(snapshot(w.claude), before);
  assert.strictEqual(fs.existsSync(path.join(cheaper(w), 'features.json')), false);
  const purged = cli(w, 'gateway', '--purge');
  assert.strictEqual(purged.status, 0, purged.out);
  assert.doesNotMatch(purged.out, /rule-compact/);
  assert.deepStrictEqual(snapshot(w.claude), before);
});

test('the line left by an earlier off goes at once', async () => {
  const w = world();
  const before = snapshot(w.claude);
  await install(w);
  assert.ok(RC.off(w.o).ok);
  const r = cli(w, 'rule-compact');
  assert.strictEqual(r.status, 0, r.out);
  assert.match(r.out, /leftover files removed/);
  assert.deepStrictEqual(snapshot(w.claude), before);
});

test('what a stopped install left behind goes too', async () => {
  const w = world();
  const before = snapshot(w.claude);
  const step = (s) => { if (s === 'guard') throw new Error('stopped'); };
  await assert.rejects(install(w, { step }), /stopped/);
  const r = cli(w, 'rule-compact');
  assert.strictEqual(r.status, 0, r.out);
  assert.deepStrictEqual(snapshot(w.claude), before);
});

test('uninstall rule-compact with a feature store that cannot be used reports the restore, not a failure', async () => {
  const w = world();
  await install(w);
  put(path.join(w.home, '.cheaper', 'features.json'), 'nonsense');
  const r = cli(w, 'rule-compact');
  assert.strictEqual(r.status, 0, r.out);
  assert.doesNotMatch(r.out, /NOT restored/);
  assert.deepStrictEqual([w.record, path.join(w.claude, 'rules', 'cheaper-compact'), path.join(w.home, '.cheaper', 'rule-compact')]
    .map((f) => fs.existsSync(f)), [false, false, false]);
});

// M13: one uninstall takes back the sets of every config folder.
test('uninstall restores the set of a second config folder too', async () => {
  const w = world();
  await install(w);
  const other = path.join(w.home, 'other-claude');
  const rule = put(path.join(other, 'rules', 'billing-steps.md'), original('billing-steps'));
  const settings = put(path.join(other, 'settings.json'), SETTINGS);
  const w2 = { ...w, claude: other, billing: rule, o: { ...w.o, claudeDir: other } };
  await install(w2);
  assert.notStrictEqual(read(settings), SETTINGS);
  const r = cli(w);
  assert.strictEqual(r.status, 0, r.out);
  assert.match(r.out, /2 original\(s\) load again/);
  assert.strictEqual(read(settings), SETTINGS);
  assert.strictEqual(read(w.settings), SETTINGS);
  assert.strictEqual(fs.existsSync(path.join(other, 'cheaper-rules')), false);
});

test('uninstall with the record folder deleted by hand still restores', async () => {
  const w = world();
  await install(w);
  fs.rmSync(path.join(w.claude, 'cheaper-rules'), { recursive: true });
  const r = cli(w);
  assert.strictEqual(r.status, 0, r.out);
  assert.strictEqual(read(w.settings), SETTINGS);
});

test('a file of the user inside cheaper-rules/ outlives an uninstall', () => {
  const fs = require('node:fs'), os = require('node:os'), path = require('node:path');
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'rcs-own-'));
  const root = path.join(home, '.claude', 'cheaper-rules');
  fs.mkdirSync(path.join(root, 'verified'), { recursive: true });
  fs.writeFileSync(path.join(root, 'mine.md'), 'mine');
  for (const left of ['.installing-1', '.tmp-1-ab']) fs.writeFileSync(path.join(root, left), '');
  const code = `require(${JSON.stringify(path.join(__dirname, '..', 'src', 'uninstall'))}).COMPONENTS.find((c) => c.key === 'rule-compact').fn({})`;
  require('node:child_process').execFileSync(process.execPath, ['-e', code], { env: { PATH: process.env.PATH, HOME: home, CLAUDE_CONFIG_DIR: path.join(home, '.claude') } });
  assert.deepStrictEqual(fs.readdirSync(root), ['mine.md']);
  fs.rmSync(home, { recursive: true, force: true });
});
