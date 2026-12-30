'use strict';
// 014 T010 (FR-019): project and folder files. Temporary home, config folder and repositories, invented rules, a
// stand-in `claude`, and `folderSwap: true` (the product keeps folder files report only until seen by hand).
// `loads` below is a small model of research P9 to P12, not a real program.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const { execFileSync } = require('child_process');

const RC = require('../src/rule_compact');
const W = require('../src/rule_work');
const watch = require('../src/rule_watch');
const guard = require('../assets/plugin/hooks/rule_guard');

const sha = (x) => crypto.createHash('sha256').update(x).digest('hex');
const made = [];
test.after(() => made.forEach((d) => fs.rmSync(d, { recursive: true, force: true })));
const read = (f) => (fs.existsSync(f) ? fs.readFileSync(f, 'utf8') : null);
const put = (f, body) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, body); return f; };

// No git setting of this machine may decide a case.
const quiet = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'rcf-git-')));
made.push(quiet);
process.env.GIT_CONFIG_GLOBAL = put(path.join(quiet, 'gitconfig'), '');
process.env.GIT_CONFIG_NOSYSTEM = '1';
process.env.XDG_CONFIG_HOME = quiet;

const original = (name) => `# ${name}\n\n- Send the ${name} invoice on day 3 of each month.\n\n`
  + `History of ${name}: ${'agreed after a long talk in the spring meeting and written down for the curious. '.repeat(5)}\n`;

const git = (dir, ...args) => execFileSync('git', ['-C', dir, ...args], { stdio: 'ignore' });

// `repo`: 'ignored' (git ignores .claude/), 'shown' (it does not), or null (no git).
function world(repo = 'ignored') {
  const home = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'rcf-')));
  made.push(home);
  const claude = path.join(home, '.claude');
  const project = path.join(home, 'proj');
  fs.mkdirSync(project);
  if (repo) git(project, 'init', '-q');
  if (repo === 'ignored') put(path.join(project, '.git', 'info', 'exclude'), '.claude/\n');
  const settings = put(path.join(claude, 'settings.json'), '{\n  "theme": "dark"\n}\n');
  const o = { home, env: {}, claudeDir: claude, projectDir: project, managedFile: path.join(home, 'managed.json'), folderSwap: true };
  const file = put(path.join(project, 'CLAUDE.md'), original('CLAUDE'));
  return { home, claude, project, settings, o, file, place: path.join(project, '.claude', 'CLAUDE.md') };
}

// A work folder that passed, made with the real prepare and check.
function passed(w, source) {
  const name = path.basename(source, '.md');
  const got = W.prepare({ root: path.join(w.home, '.cheaper', 'rule-compact'), configDir: w.claude, projectDir: w.project, sourcePath: source });
  assert.ok(got.ok, got.reason);
  const dir = got.dir;
  put(path.join(dir, 'copy.md'), `${read(path.join(dir, 'copy.md'))}# ${name}\n- Send ${name} invoice day 3 of each month.\n`);
  const entries = [
    { from: 1, to: 1, how: 'verbatim', at: [2, 2] }, { from: 3, to: 3, how: 'compacted', at: [3, 3] },
    { from: 5, to: 5, how: 'moved', why: 'history' },
  ];
  put(path.join(dir, 'ledger.json'), JSON.stringify({ entries }));
  put(path.join(dir, 'writer.json'), JSON.stringify({ id: 'writer-1', model: 'invented' }));
  assert.strictEqual(W.check({ dir, configDir: w.claude }).state, 'needs_judgement');
  const answer = (e, verdict) => ({ from: e.from, to: e.to, verdict, quote: 'invoice' });
  put(path.join(dir, 'judgement.json'), JSON.stringify({
    id: 'reviewer-1', model: 'invented', copySha: sha(read(path.join(dir, 'copy.md'))),
    judgements: entries.map((e) => (e.how === 'moved' ? answer(e, 'background') : { ...answer(e, 'same'), quote: e.how === 'compacted' ? 'invoice day 3' : undefined })),
    planted: W.plantedEntries().map((e) => answer(e, W.PLANTED.losses.includes(e.from) ? 'changed' : 'same')),
  }));
  const last = W.check({ dir, configDir: w.claude });
  assert.strictEqual(last.state, 'passed', JSON.stringify(last));
  return dir;
}

// The self-check's stand-in: runs the SessionStart hooks, then sends the config folder's files that are left in.
function standIn(w) {
  const program = put(path.join(w.home, 'bin', 'claude'), `#!/usr/bin/env node
const fs = require('fs'), path = require('path'), cp = require('child_process');
if (process.argv[2] === '--version') { console.log('9.9.9 (Claude Code)'); process.exit(0); }
const dir = process.env.CLAUDE_CONFIG_DIR;
let s = {};
try { s = JSON.parse(fs.readFileSync(path.join(dir, 'settings.json'), 'utf8')); } catch {}
for (const g of (s.hooks || {}).SessionStart || []) for (const h of g.hooks) cp.execSync(h.command);
const walk = (d) => { let n = []; try { n = fs.readdirSync(d, { withFileTypes: true }); } catch {} return n.flatMap((e) => (e.isDirectory() ? walk(path.join(d, e.name)) : [path.join(d, e.name)])); };
const files = [path.join(dir, 'CLAUDE.md'), ...walk(path.join(dir, 'rules'))].filter((f) => !(s.claudeMdExcludes || []).includes(f));
const body = files.map((f) => { try { return fs.readFileSync(f, 'utf8'); } catch { return ''; } }).join('');
fetch(process.env.ANTHROPIC_BASE_URL + '/v1/messages', { method: 'POST', body }).then((r) => r.text()).then(() => process.exit(1));
`);
  fs.chmodSync(program, 0o755);
  return program;
}

const install = (w, dir, extra) => RC.install(dir, { ...w.o, claude: standIn(w), ...extra });
const excluded = (w) => JSON.parse(read(w.settings)).claudeMdExcludes || [];
const runGuard = (w) => guard.run({ configDir: w.claude, env: { CHEAPER_FEATURES_FILE: path.join(w.home, '.cheaper', 'features.json') } });
const reasonOf = (w, file) => RC.status(w.o).files.find((f) => f.path === file).reason || null;

// Names and contents of the folder, `.git` left out.
function tree(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).filter((n) => n.name !== '.git').flatMap((n) => {
    const f = path.join(dir, n.name);
    if (n.isSymbolicLink()) return [`${f} -> ${fs.readlinkSync(f)}`];
    return n.isDirectory() ? [`${f}/`, ...tree(f)] : [`${f}:${read(f)}`];
  }).sort();
}

// Research P9 to P12: the CLAUDE.md pair loads unless excluded; AGENTS.md starts to load when none of it does.
function loads(w) {
  const out = excluded(w);
  const claude = [w.file, w.place].filter((f) => fs.existsSync(f) && !out.includes(f));
  return { claude: claude.map((f) => read(f)).join(''), agents: claude.length === 0 };
}

test('a free sibling place that git ignores is used; the exclusion is the user\'s, absolute, never the project\'s', async () => {
  const w = world();
  const project = put(path.join(w.project, '.claude', 'settings.json'), '{"a":1}\n');
  const local = put(path.join(w.project, '.claude', 'settings.local.json'), '{"b":2}\n');
  assert.strictEqual(reasonOf(w, w.file), null);
  const r = await install(w, passed(w, w.file));
  assert.ok(r.ok, r.reason);
  assert.match(read(w.place), /Send CLAUDE invoice day 3/);
  assert.deepStrictEqual(excluded(w), [w.file]);
  assert.ok(path.isAbsolute(excluded(w)[0]));
  assert.strictEqual(read(project), '{"a":1}\n');
  assert.strictEqual(read(local), '{"b":2}\n');
  assert.strictEqual(read(w.file), original('CLAUDE'));
  assert.ok(!fs.existsSync(path.join(w.claude, 'rules', 'cheaper-compact', 'folder')), 'no place among the user rules');
  assert.deepStrictEqual(runGuard(w), { line: '', fellBack: [], unread: [], unwritable: [] });
  const s = RC.status(w.o);
  assert.ok(s.notes.some((n) => n.includes('Copilot CLI') && n.includes(w.file)), JSON.stringify(s.notes));
  assert.strictEqual(s.files.find((f) => f.path === w.place).swappable, false, 'the place is Cheaper\'s own');
});

test('without git a free sibling place is used, for AGENTS.md too', async () => {
  const w = world(null);
  fs.rmSync(w.file);
  const agents = put(path.join(w.project, 'AGENTS.md'), original('AGENTS'));
  const r = await install(w, passed(w, agents));
  assert.ok(r.ok, r.reason);
  assert.match(read(path.join(w.project, '.claude', 'AGENTS.md')), /Send AGENTS invoice day 3/);
  assert.deepStrictEqual(excluded(w), [agents]);
});

test('AGENTS.md beside a swapped CLAUDE.md never starts to load, at any stop of install and off', async () => {
  const w = world();
  put(path.join(w.project, 'AGENTS.md'), original('AGENTS'));
  const seen = [];
  const step = (at) => {
    const now = loads(w);
    seen.push(at);
    assert.strictEqual(now.agents, false, `${at}: AGENTS.md starts to load`);
    assert.ok(now.claude.includes('invoice'), `${at}: the rule is loaded`);
  };
  const dir = passed(w, w.file);
  assert.ok((await install(w, dir, { step })).ok);
  assert.ok(RC.off({ ...w.o, step }).ok);
  for (const at of ['record', 'place', 'settings', 'done', 'originals', 'places']) assert.ok(seen.includes(at), `${at} was checked`);
});

test('report only: taken, tracked, shown by git, a linked folder, a place left out, the home folder, .claude itself', async () => {
  const cases = {
    taken: ['ignored', (w) => put(w.place, 'mine\n'), 'is taken'],
    tracked: ['ignored', (w) => { put(w.place, 'mine\n'); git(w.project, 'add', '-f', '.claude/CLAUDE.md'); fs.rmSync(w.place); }, 'tracks'],
    shown: ['shown', () => {}, 'git would show'],
    linked: ['ignored', (w) => { fs.mkdirSync(path.join(w.home, 'other')); fs.symlinkSync(path.join(w.home, 'other'), path.join(w.project, '.claude')); }, 'symlink'],
    leftOut: ['ignored', (w) => put(path.join(w.project, '.claude', 'settings.local.json'), '{"claudeMdExcludes":["**/.claude/CLAUDE.md"]}'), 'leave out its other place'],
  };
  for (const [name, [repo, arrange, want]] of Object.entries(cases)) {
    const w = world(repo);
    const dir = passed(w, w.file);
    arrange(w);
    const before = tree(w.project);
    const settings = read(w.settings);
    const reason = reasonOf(w, w.file);
    assert.ok(reason && reason.includes(want) && reason.includes('report only'), `${name}: ${reason}`);
    const r = await install(w, dir);
    assert.strictEqual(r.ok, false, name);
    assert.ok(r.reason.includes(want), `${name}: ${r.reason}`);
    assert.deepStrictEqual(tree(w.project), before, `${name}: the folder is untouched`);
    assert.strictEqual(read(w.settings), settings, `${name}: the settings are untouched`);
  }
  const w = world(null);
  const home = put(path.join(w.home, 'CLAUDE.md'), 'x');
  const inside = put(path.join(w.project, '.claude', 'AGENTS.md'), 'x');
  const p = { claudeDir: w.claude, home: w.home, root: w.project, env: {}, cheaperDir: path.join(w.home, '.cheaper') };
  const ctx = { excludes: [], folderSwap: true };
  assert.match(RC.refusal(p, home, ctx), /config folder \(report only\)/);
  assert.match(RC.refusal(p, inside, ctx), /report only/);
});

test('as shipped a free place is still report only, and nothing is written', async () => {
  const w = world();
  const dir = passed(w, w.file);
  delete w.o.folderSwap;
  assert.match(reasonOf(w, w.file), /^report only: not yet seen/);
  const before = tree(w.project);
  assert.strictEqual((await install(w, dir)).ok, false);
  assert.deepStrictEqual(tree(w.project), before);
  assert.deepStrictEqual(excluded(w), []);
});

test('off removes the place and leaves the folder as it was, with and without a .claude of its own', async () => {
  for (const own of [false, true]) {
    const w = world();
    if (own) put(path.join(w.project, '.claude', 'notes.txt'), 'mine\n');
    const before = tree(w.project);
    const settings = read(w.settings);
    assert.ok((await install(w, passed(w, w.file))).ok);
    assert.notDeepStrictEqual(tree(w.project), before);
    const r = RC.off(w.o);
    assert.ok(r.ok, r.reason);
    assert.deepStrictEqual(r.restored, [w.file]);
    assert.deepStrictEqual(tree(w.project), before, `own .claude: ${own}`);
    assert.strictEqual(read(w.settings), settings);
  }
});

test('an edited original comes back in the same run; the copy returns; a gone one takes its place along', async () => {
  const w = world();
  assert.ok((await install(w, passed(w, w.file))).ok);
  const copy = read(w.place);
  for (const text of ['# edited once\n', '# edited twice\n']) {
    put(w.file, text);
    assert.deepStrictEqual(runGuard(w).unwritable, []);
    assert.strictEqual(read(w.place), text);
  }
  put(w.file, original('CLAUDE'));
  runGuard(w);
  assert.strictEqual(read(w.place), copy);
  fs.rmSync(w.file);
  runGuard(w);
  assert.ok(!fs.existsSync(w.place), 'no empty CLAUDE.md stays behind to keep AGENTS.md out');
});

test('a file someone else put in the place stays; the original is named and the next look ends the swap', async () => {
  const w = world();
  assert.ok((await install(w, passed(w, w.file))).ok);
  put(w.place, 'mine now\n');
  const r = runGuard(w);
  assert.deepStrictEqual(r.unwritable, [w.file]);
  assert.ok(r.line.includes(w.file), r.line);
  assert.strictEqual(read(w.place), 'mine now\n');
  await watch.sync(w.o);
  assert.deepStrictEqual(excluded(w), []);
  assert.strictEqual(read(w.place), 'mine now\n');
});

test('when git starts to show the place, the next look takes it away', async () => {
  const w = world();
  assert.ok((await install(w, passed(w, w.file))).ok);
  put(path.join(w.project, '.git', 'info', 'exclude'), '');
  await watch.sync(w.o);
  assert.deepStrictEqual(excluded(w), []);
  assert.ok(!fs.existsSync(path.join(w.project, '.claude')));
});

test('compare takes the place as its original', async () => {
  const w = world();
  assert.ok((await install(w, passed(w, w.file))).ok);
  const sessions = path.join(w.claude, 'projects', require('../src/diet_core').encode(w.project));
  const session = (id, file) => put(path.join(sessions, `${id}.jsonl`), [
    { type: 'user', version: '2.1.358', cwd: w.project, message: { content: 'go on' } },
    { type: 'attachment', attachment: { type: 'instructions', files: [{ path: file, type: 'Project', content: 'x' }] } },
    { type: 'assistant', version: '2.1.358', message: { model: 'claude-x', usage: { input_tokens: 5 }, content: [] } },
  ].map((r) => JSON.stringify(r)).join('\n') + '\n');
  session('before', w.file);
  session('after', w.place);
  const r = RC.compare('before', 'after', w.o);
  assert.ok(r.ok, r.reason);
});
