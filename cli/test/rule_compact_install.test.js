'use strict';
// 014 T004: install, self-check, off. Temporary home and config folder, invented rules, a stand-in `claude`.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');

const RC = require('../src/rule_compact');
const W = require('../src/rule_work');
const guard = require('../assets/plugin/hooks/rule_guard');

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

const install = (w, dir, extra) => RC.install(dir, { ...w.o, claude: standIn(w, 'ok'), ...extra });
const settingsOf = (w) => JSON.parse(read(w.settings));
const hooksOf = (w) => ((settingsOf(w).hooks || {}).SessionStart || []).flatMap((g) => g.hooks.map((h) => h.command));

// Never not at all: an excluded original has a place with text; excludes and hook are never one without the other.
function neverMissing(w, at) {
  const excluded = settingsOf(w).claudeMdExcludes || [];
  const hooked = hooksOf(w).some((c) => c.includes('cheaper-rules'));
  assert.strictEqual(excluded.includes(w.billing), hooked, `${at}: excludes and hook together`);
  if (excluded.includes(w.billing)) assert.ok((read(w.place('billing-steps')) || '').includes('invoice'), `${at}: the place has the rule`);
  assert.strictEqual(read(w.billing), original('billing-steps'), `${at}: the source is untouched`);
}

test('install: excludes, one hook and the copy; other keys, order, indent and mode stay', async () => {
  const w = world();
  const dir = passed(w, w.billing);
  const r = await install(w, dir);
  assert.ok(r.ok, r.reason);
  const text = read(w.settings);
  assert.deepStrictEqual(Object.keys(JSON.parse(text)), ['theme', 'claudeMdExcludes', 'hooks', 'last']);
  assert.match(text, /^ {4}"theme"/m);
  assert.strictEqual(fs.statSync(w.settings).mode & 0o777, 0o640);
  assert.deepStrictEqual(settingsOf(w).claudeMdExcludes, ['/invented/mine.md', w.billing]);
  const hook = hooksOf(w)[1];
  assert.deepStrictEqual(hooksOf(w).length, 2);
  assert.ok(hook.startsWith(`node "${path.join(w.claude, 'cheaper-rules', 'guard.js')}" || echo "`), hook);
  assert.match(read(w.place('billing-steps')), /Send billing-steps invoice day 3/);
  neverMissing(w, 'after install');
  // M20: the command covers its file; it stores no choice to compact the others.
  assert.strictEqual(fs.existsSync(path.join(w.home, '.cheaper', 'features.json')), false);
  const env = { CHEAPER_FEATURES_FILE: path.join(w.home, '.cheaper', 'features.json') };
  assert.deepStrictEqual(guard.run({ configDir: w.claude, env }), { line: '', fellBack: [], unread: [], unwritable: [] });
  assert.strictEqual(require('../src/install').isCheaperHookEntry({ hooks: [{ command: hook }] }), false);

  const second = await install(w, passed(w, w.tone));
  assert.ok(second.ok, second.reason);
  assert.deepStrictEqual(settingsOf(w).claudeMdExcludes, ['/invented/mine.md', w.billing, w.tone]);
  assert.strictEqual(hooksOf(w).length, 2, 'the hook is added once');
  assert.ok(RC.off(w.o).ok);
  assert.strictEqual(read(w.settings), SETTINGS, 'byte-identical to before the first install');
});

function snapshot(dir) {
  const out = [];
  for (const n of fs.readdirSync(dir, { withFileTypes: true })) {
    const f = path.join(dir, n.name);
    if (n.isDirectory()) out.push(f, ...snapshot(f));
    else out.push(`${f}:${n.isSymbolicLink() ? fs.readlinkSync(f) : sha(fs.readFileSync(f))}`);
  }
  return out.sort();
}

const REFUSALS = {
  'settings symlink': [(w) => { const t = path.join(w.home, 'real.json'); fs.renameSync(w.settings, t); fs.symlinkSync(t, w.settings); }, /symlink/],
  'rules folder symlink': [(w) => { const d = path.join(w.claude, 'rules'); fs.renameSync(d, path.join(w.home, 'r')); fs.symlinkSync(path.join(w.home, 'r'), d); }, /symlink/],
  'not valid JSON': [(w) => fs.writeFileSync(w.settings, '{'), /not valid JSON/],
  'another shape': [(w) => fs.writeFileSync(w.settings, '{"claudeMdExcludes": "x"}'), /not an array/],
  'hooks off for the user': [(w) => fs.writeFileSync(w.settings, '{"disableAllHooks": true}'), /switched off/],
  'hooks off by a managed rule': [(w) => put(w.o.managedFile, '{"allowManagedHooksOnly": true}'), /switched off/],
  'a foreign file among the places': [(w) => put(path.join(w.claude, 'rules', 'cheaper-compact', 'mine.md'), 'mine\n'), /not a file of Cheaper/],
  'source edited since the check': [(w) => fs.appendFileSync(w.billing, 'More.\n'), /source changed/],
  'no full judgement': [(w, dir) => { const f = path.join(dir, 'meta.json'); const m = JSON.parse(read(f)); delete m.passed; put(f, JSON.stringify(m)); }, /full judgement/],
  'copy edited after the judgement': [(w, dir) => fs.appendFileSync(path.join(dir, 'copy.md'), 'Extra.\n'), /copy changed/],
  'kill switch': [(w) => { w.o.env = { CHEAPER_LAYERS_DISABLE: '1' }; }, /CHEAPER_LAYERS_DISABLE/],
  'unreadable store': [(w) => put(path.join(w.home, '.cheaper', 'features.json'), 'nonsense'), /cannot be read/],
};

for (const [name, [change, reason]] of Object.entries(REFUSALS)) {
  test(`install refuses and leaves the bytes: ${name}`, async () => {
    const w = world();
    const dir = passed(w, w.billing);
    change(w, dir);
    const before = snapshot(w.home);
    const claude = standIn(w, 'ok');
    const stand = snapshot(w.home);
    const r = await RC.install(dir, { ...w.o, claude });
    assert.strictEqual(r.ok, false);
    assert.match(r.reason, reason);
    assert.deepStrictEqual(snapshot(w.home), stand, 'nothing was written and the program was not run');
    assert.ok(before.length > 0);
  });
}

const stopAt = (name) => (s) => { if (s === name) throw new Error(`stopped after ${s}`); };

for (const step of ['store', 'verified', 'ledger', 'guard', 'record', 'place', 'settings', 'done']) {
  test(`install stopped after ${step}: every rule still loads, and it can be run again`, async () => {
    const w = world();
    const dir = passed(w, w.billing);
    await assert.rejects(install(w, dir, { step: stopAt(step) }), /stopped after/);
    neverMissing(w, step);
    const again = await install(w, dir);
    assert.ok(again.ok, again.reason);
    neverMissing(w, 'run again');
    assert.ok(RC.off(w.o).ok);
    assert.strictEqual(read(w.settings), SETTINGS);
  });
}

for (const step of ['epoch', 'originals', 'settings', 'places', 'note', 'record']) {
  test(`off stopped after ${step}: every rule still loads, and it can be run again`, async () => {
    const w = world();
    assert.ok((await install(w, passed(w, w.billing))).ok);
    assert.throws(() => RC.off({ ...w.o, step: stopAt(step) }), /stopped after/);
    neverMissing(w, step);
    const r = RC.off(w.o);
    assert.ok(r.ok, r.reason);
    assert.strictEqual(read(w.settings), SETTINGS);
    assert.strictEqual(fs.existsSync(w.place('billing-steps')), false);
    assert.strictEqual(fs.existsSync(path.dirname(w.record)), false);
  });
}

test('off with a settings file that cannot be edited keeps places, guard and record, with the original text', async () => {
  const w = world();
  assert.ok((await install(w, passed(w, w.billing))).ok);
  fs.writeFileSync(w.settings, '{ broken');
  const r = RC.off(w.o);
  assert.strictEqual(r.ok, false);
  assert.match(r.reason, /places, the guard and the record stay/);
  assert.strictEqual(read(w.place('billing-steps')), original('billing-steps'));
  assert.ok(fs.existsSync(path.join(w.claude, 'cheaper-rules', 'guard.js')));
  assert.ok(fs.existsSync(w.record));
});

test('off stores off, leaves one line for a day, and installs nothing by itself', async () => {
  const w = world();
  assert.ok((await install(w, passed(w, w.billing))).ok);
  assert.ok(RC.off(w.o).ok);
  const note = path.join(w.claude, 'rules', 'cheaper-compact', 'cheaper-restored-note.md');
  assert.ok(read(note).includes(w.billing));
  assert.strictEqual(JSON.parse(read(path.join(w.home, '.cheaper', 'features.json'))).overrides.rule_compact, 'off');
  RC.off({ ...w.o, now: Date.now() + 23 * 3600000 });
  assert.ok(fs.existsSync(note), 'still there within the day');
  RC.off({ ...w.o, now: Date.now() + 25 * 3600000 });
  assert.strictEqual(fs.existsSync(note), false);
  assert.strictEqual(fs.existsSync(w.record), false);
});

test('an entry removed by hand restores the rest and stores off', async () => {
  const w = world();
  assert.ok((await install(w, passed(w, w.billing))).ok);
  assert.strictEqual(RC.settle(w.o).removed, false);
  assert.strictEqual(RC.status(w.o).handRemoved, false);
  const s = settingsOf(w);
  s.claudeMdExcludes = ['/invented/mine.md'];
  fs.writeFileSync(w.settings, `${JSON.stringify(s, null, 4)}\n`);
  assert.strictEqual(RC.status(w.o).handRemoved, true);
  const r = RC.settle(w.o);
  assert.ok(r.ok && r.removed, r.reason);
  assert.deepStrictEqual(hooksOf(w), ['true']);
  assert.strictEqual(fs.existsSync(w.record), false);
  assert.strictEqual(JSON.parse(read(path.join(w.home, '.cheaper', 'features.json'))).overrides.rule_compact, 'off');
});

test('013 sees no place: same rules and signals, and its record is byte-identical throughout', async () => {
  const w = world();
  const diet = require('../src/rule_diet');
  const rules = () => diet.loadRules({ rulesDir: path.join(w.claude, 'rules') }).map((r) => [r.name, r.signals]);
  const record = put(path.join(w.home, '.cheaper', 'rule-diet.json'), '{"version":1,"invented":true}\n');
  const before = rules();
  assert.strictEqual(before.length, 2);
  assert.ok((await install(w, passed(w, w.billing))).ok);
  assert.ok(fs.existsSync(w.place('billing-steps')));
  assert.deepStrictEqual(rules(), before);
  assert.ok(RC.off(w.o).ok);
  assert.deepStrictEqual(rules(), before);
  assert.strictEqual(read(record), '{"version":1,"invented":true}\n');
});

const ALLOWED = ['ANTHROPIC_API_KEY', 'ANTHROPIC_BASE_URL', 'CHEAPER_RULE_COMPACT', 'CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC',
  'CLAUDE_CONFIG_DIR', 'DISABLE_AUTOUPDATER', 'HOME', 'NO_PROXY', 'PATH', 'TMPDIR'];

test('self-check passes, sees no key of the user, talks to 127.0.0.1, and runs once for a version', async () => {
  const w = world();
  w.o.env = { ANTHROPIC_API_KEY: 'invented-real-key', SOMETHING_ELSE: '1' };
  const claude = standIn(w, 'ok');
  assert.ok((await RC.install(passed(w, w.billing), { ...w.o, claude })).ok);
  const runs = () => read(`${claude}.log`).trim().split('\n').map(JSON.parse);
  assert.strictEqual(runs().length, 3);
  for (const env of runs()) {
    // __CF_* is added by macOS to every child.
    assert.deepStrictEqual(Object.keys(env).filter((k) => !ALLOWED.includes(k) && !k.startsWith('__')), []);
    assert.match(env.ANTHROPIC_BASE_URL, /^http:\/\/127\.0\.0\.1:\d+$/);
    assert.notStrictEqual(env.ANTHROPIC_API_KEY, 'invented-real-key');
    assert.notStrictEqual(env.HOME, w.home);
  }
  assert.deepStrictEqual(JSON.parse(read(w.record)).checkedVersions, ['9.9.9']);
  assert.ok((await RC.install(passed(w, w.tone), { ...w.o, claude })).ok);
  assert.strictEqual(runs().length, 3, 'the same version is not checked again');
});

for (const mode of ['both', 'neither', 'stale']) {
  test(`self-check failed (${mode}): nothing is installed, and an installed set is restored`, async () => {
    const w = world();
    const dir = passed(w, w.billing);
    const r = await RC.install(dir, { ...w.o, claude: standIn(w, mode) });
    assert.strictEqual(r.selfCheck, 'failed', r.reason);
    assert.strictEqual(read(w.settings), SETTINGS);
    assert.strictEqual(fs.existsSync(w.record), false);
    assert.ok((await install(w, dir)).ok);
    const later = await RC.install(passed(w, w.tone), { ...w.o, claude: standIn(w, mode, '9.9.10') });
    assert.strictEqual(later.selfCheck, 'failed', later.reason);
    assert.match(later.reason, /was restored/);
    assert.strictEqual(read(w.settings), SETTINGS);
    assert.strictEqual(fs.existsSync(w.place('billing-steps')), false);
  });
}

test('self-check with no baseline is inconclusive: nothing new, and an installed set stays', async () => {
  const w = world();
  assert.ok((await install(w, passed(w, w.billing))).ok);
  const before = [read(w.settings), read(w.record), read(w.place('billing-steps'))];
  const r = await RC.install(passed(w, w.tone), { ...w.o, claude: standIn(w, 'nobaseline', '9.9.10') });
  assert.strictEqual(r.selfCheck, 'inconclusive', r.reason);
  assert.deepStrictEqual([read(w.settings), read(w.record), read(w.place('billing-steps'))], before);
  const none = await RC.install(passed(w, w.tone), { ...w.o, env: { PATH: '' }, claude: undefined });
  assert.strictEqual(none.selfCheck, 'inconclusive', none.reason);
  assert.match(none.reason, /not found/);
});

test('a source whose copy a setting would leave out is refused (FR-016)', async () => {
  for (const file of ['settings', 'managed']) {
    const w = world();
    const claudeMd = put(path.join(w.claude, 'CLAUDE.md'), original('CLAUDE'));
    const pattern = `${path.join(w.claude, 'rules')}/**/CLAUDE.md`;
    const dir = passed(w, claudeMd);
    if (file === 'settings') put(w.settings, JSON.stringify({ claudeMdExcludes: [pattern] }));
    else put(w.o.managedFile, JSON.stringify({ claudeMdExcludes: [pattern] }));
    const r = await install(w, dir);
    assert.strictEqual(r.ok, false, file);
    assert.match(r.reason, /leave out its copy/);
    assert.strictEqual(fs.existsSync(w.record), false);
  }
});

// M2, M16: a set whose record is deleted or damaged is taken back from the second list in ~/.cheaper.
const setsDir = (w) => path.join(w.home, '.cheaper', 'rule-compact-sets');

for (const [name, spoil] of [
  ['deleted', (w) => fs.rmSync(path.join(w.claude, 'cheaper-rules'), { recursive: true })],
  ['damaged', (w) => fs.writeFileSync(w.record, '{ broken')],
]) {
  test(`off with the record ${name}: every original loads again`, async () => {
    const w = world();
    assert.ok((await install(w, passed(w, w.billing))).ok);
    assert.strictEqual(RC.lost(w.o), false);
    spoil(w);
    assert.strictEqual(RC.lost(w.o), true);
    const r = RC.off(w.o);
    assert.ok(r.ok, r.reason);
    assert.strictEqual(read(w.settings), SETTINGS);
    assert.strictEqual(fs.existsSync(w.place('billing-steps')), false);
    assert.strictEqual(fs.existsSync(setsDir(w)), false);
  });
}

test('without record and list the hook is noticed, the paths are named and nothing is changed', async () => {
  const w = world();
  assert.ok((await install(w, passed(w, w.billing))).ok);
  fs.rmSync(path.join(w.claude, 'cheaper-rules'), { recursive: true });
  fs.rmSync(setsDir(w), { recursive: true });
  const before = read(w.settings);
  const r = RC.off(w.o);
  assert.strictEqual(r.ok, false);
  assert.ok(r.reason.includes(w.settings) && r.reason.includes(w.billing) && r.reason.includes('/invented/mine.md'), r.reason);
  assert.strictEqual(read(w.settings), before);
});

test('a guard that cannot run still leaves the model a line to read the files', async () => {
  const w = world();
  assert.ok((await install(w, passed(w, w.billing))).ok);
  fs.rmSync(path.join(w.claude, 'cheaper-rules', 'guard.js'));
  const got = require('child_process').spawnSync('/bin/sh', ['-c', hooksOf(w)[1]], { env: { PATH: path.dirname(process.execPath) }, encoding: 'utf8' });
  assert.match(got.stdout, /did not run\. Read now every file/);
  assert.ok(got.stdout.includes(w.settings), got.stdout);
});

test('a look brings an earlier hook entry and guard to today\'s, and with hooks off restores', async () => {
  const w = world();
  assert.ok((await install(w, passed(w, w.billing))).ok);
  const guardFile = path.join(w.claude, 'cheaper-rules', 'guard.js');
  const now = hooksOf(w)[1];
  const earlier = now.split(' || ')[0];
  for (const f of [w.settings, w.record]) put(f, read(f).split(JSON.stringify(now).slice(1, -1)).join(JSON.stringify(earlier).slice(1, -1)));
  fs.writeFileSync(guardFile, '// an earlier guard\n');
  assert.deepStrictEqual(hooksOf(w), ['true', earlier]);
  assert.strictEqual(RC.settle(w.o).removed, false, 'the earlier entry is still Cheaper\'s');
  assert.ok(RC.upkeep(w.o).ok);
  assert.deepStrictEqual(hooksOf(w), ['true', now]);
  assert.strictEqual(read(guardFile), read(require.resolve('../assets/plugin/hooks/rule_guard')));
  put(w.o.managedFile, '{"allowManagedHooksOnly": true}');
  assert.strictEqual(RC.upkeep(w.o).hooksOff, w.o.managedFile);
  assert.strictEqual(read(w.settings), SETTINGS);
});

// M9: a killed install is unfinished, not taken out by hand.
for (const step of ['record', 'place']) {
  test(`a first install stopped after ${step} is not read as a removal by hand, and the next look clears it`, async () => {
    const w = world();
    await assert.rejects(install(w, passed(w, w.billing), { step: stopAt(step) }), /stopped after/);
    assert.strictEqual(RC.settle(w.o).removed, false);
    assert.ok(RC.upkeep(w.o).ok);
    assert.strictEqual(fs.existsSync(w.place('billing-steps')), false);
    assert.strictEqual(fs.existsSync(w.record), false);
    assert.strictEqual(fs.existsSync(path.join(w.home, '.cheaper', 'features.json')), false, 'no off was stored');
  });
}

test('a later install stopped before the settings write leaves no rule loading twice', async () => {
  const w = world();
  assert.ok((await install(w, passed(w, w.billing))).ok);
  await assert.rejects(install(w, passed(w, w.tone), { step: stopAt('place') }), /stopped after/);
  assert.ok(RC.upkeep(w.o).ok);
  assert.strictEqual(fs.existsSync(w.place('tone-notes')), false);
  assert.ok(fs.existsSync(w.place('billing-steps')));
  assert.deepStrictEqual(Object.keys(JSON.parse(read(w.record)).sources), ['rules/billing-steps']);
});

// M8: an `off` typed while the self-check of a command by hand runs is the newer word.
test('off typed during the self-check of an install by hand wins', async () => {
  const w = world();
  const dir = passed(w, w.billing);
  const features = path.join(w.home, '.cheaper', 'features.json');
  const claude = standIn(w, 'ok');
  put(claude, read(claude).replace('const dir = process.env.CLAUDE_CONFIG_DIR;',
    `fs.writeFileSync(${JSON.stringify(features)}, '{"version":1,"overrides":{"rule_compact":"off"}}');\nconst dir = process.env.CLAUDE_CONFIG_DIR;`), 0o755);
  const r = await RC.install(dir, { ...w.o, claude });
  assert.strictEqual(r.ok, false);
  assert.match(r.reason, /switch(ed)? (was turned )?off/);
  assert.strictEqual(read(w.settings), SETTINGS);
});

test('an `off` typed during an install by hand wins, also when an `off` was stored before (FR-002)', async () => {
  for (const again of [false, true]) {
    const w = world();
    const features = path.join(w.home, '.cheaper', 'features.json');
    const off = JSON.stringify({ version: 1, overrides: { rule_compact: 'off' } });
    put(features, off);
    const claude = standIn(w, 'ok');
    // As a command writes it: a new file in the place of the old one.
    if (again) put(claude, read(claude).replace("const dir = process.env.CLAUDE_CONFIG_DIR;", `const dir = process.env.CLAUDE_CONFIG_DIR;
fs.writeFileSync(${JSON.stringify(`${features}.new`)}, ${JSON.stringify(off)}); fs.renameSync(${JSON.stringify(`${features}.new`)}, ${JSON.stringify(features)});`), 0o755);
    // The switch is on by default, so without the stored `off` the feature is on.
    const r = await RC.install(passed(w, w.billing), { ...w.o, claude, defaultOn: true });
    assert.strictEqual(r.ok, !again, r.reason);
    assert.strictEqual(JSON.parse(read(features)).overrides.rule_compact, again ? 'off' : undefined);
    if (again) assert.strictEqual(read(w.settings), SETTINGS);
  }
});
