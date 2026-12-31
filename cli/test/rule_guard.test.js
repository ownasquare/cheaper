'use strict';
// 014 T002: the guard that decides what stands in each place. Invented texts, temporary folders only.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const crypto = require('node:crypto');
const { spawn, spawnSync } = require('node:child_process');

const GUARD = path.join(__dirname, '..', 'assets', 'plugin', 'hooks', 'rule_guard.js');
const guard = require(GUARD);

const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');
const ORIGINAL = 'Bill on the first day.\n';
const EDITED = 'Bill on the third day.\n'; // the same length on purpose
const SHORT = 'Bill day 1.\n';
const made = [];
test.after(() => made.forEach((d) => fs.rmSync(d, { recursive: true, force: true })));

function write(file, text) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
}
const read = (file) => (fs.existsSync(file) ? fs.readFileSync(file, 'utf8') : null);

/** A config folder with one loaded set: the sources, their verified copies and the places. */
function setup(sources = { 'rules/billing-steps': [ORIGINAL, SHORT] }) {
  const cfg = fs.mkdtempSync(path.join(os.tmpdir(), 'rg-'));
  made.push(cfg);
  const root = path.join(cfg, 'cheaper-rules');
  const settings = { file: path.join(cfg, 'settings.json'), paths: [], hook: `node "${path.join(root, 'guard.js')}"` };
  const manifest = { version: 1, epoch: 1, settings, sources: {} };
  const at = {};
  for (const [key, [original, short]] of Object.entries(sources)) {
    const a = {
      source: path.join(cfg, `${key}.md`),
      place: path.join(cfg, 'rules', 'cheaper-compact', `${key}.md`),
      verified: path.join(root, 'verified', `${key}.md`),
    };
    write(a.source, original);
    write(a.verified, short);
    write(a.place, short);
    settings.paths.push(a.source);
    manifest.sources[key] = {
      path: a.source, sha: sha(original), bytes: original.length, copySha: sha(short), copyBytes: short.length,
    };
    at[key] = a;
  }
  write(path.join(root, 'manifest.json'), JSON.stringify(manifest));
  write(settings.file, JSON.stringify({
    claudeMdExcludes: settings.paths,
    hooks: { SessionStart: [{ hooks: [{ type: 'command', command: settings.hook }] }] },
  }));
  const env = { CHEAPER_FEATURES_FILE: path.join(cfg, 'features.json'), CHEAPER_RULE_COMPACT: '1' };
  const run = (extra) => guard.run({ configDir: cfg, env: { ...env, ...extra } });
  return { cfg, root, settings, env, run, at, ...at['rules/billing-steps'] };
}

const STATES = {
  same: [(a) => a, ORIGINAL],
  edited: [(a) => write(a.source, EDITED), EDITED],
  'back again': [(a, c) => { write(a.source, EDITED); c.run(); write(a.source, ORIGINAL); }, ORIGINAL],
  gone: [(a) => fs.rmSync(a.source), ''],
  unreadable: [(a) => { fs.rmSync(a.source); fs.mkdirSync(a.source); }, null],
};
const DAMAGE = {
  intact: () => {},
  'copy altered': (c) => write(c.verified, 'Bill day 9.\n'),
  'copy gone': (c) => fs.rmSync(c.verified),
  'place altered': (c) => write(c.place, 'something else\n'),
  'place gone': (c) => fs.rmSync(c.place),
  'folder gone': (c) => fs.rmSync(path.join(c.cfg, 'rules', 'cheaper-compact'), { recursive: true }),
};
const SWITCH = {
  on: {},
  off: { CHEAPER_RULE_COMPACT: '0' },
  // No variable, and a store that cannot be read: nothing switches rule compaction on (FR-002).
  'unreadable store': { CHEAPER_FEATURES_FILE: '/dev/null/features.json', CHEAPER_RULE_COMPACT: undefined },
};

for (const [state, [change, present]] of Object.entries(STATES)) {
  for (const [damage, hurt] of Object.entries(DAMAGE)) {
    for (const [name, env] of Object.entries(SWITCH)) {
      test(`source ${state}, ${damage}, switch ${name}`, () => {
        const c = setup();
        change(c, c);
        hurt(c);
        const before = read(c.place);
        const out = c.run(env);
        const verifiedOk = !damage.startsWith('copy');
        const short = name === 'on' && state !== 'gone' && verifiedOk && present === ORIGINAL;
        // An unreadable source leaves its place as it is, and is named.
        const want = present === null ? before : short ? SHORT : present;
        assert.strictEqual(read(c.place), want);
        if (present === null) assert.match(out.line, /billing-steps/);
        else if (name === 'on' && !short) assert.match(out.line, /billing-steps/);
      });
    }
  }
}

test('relative imports that exist are made absolute, and nothing else changes', () => {
  const c = setup();
  const home = path.join(c.cfg, 'rules');
  write(path.join(home, 'x.md'), 'x');
  write(path.join(home, 'sub', 'y.md'), 'y');
  const abs = path.join(home, 'x.md');
  const text = `Read @./x.md and @sub/y.md, ask @nobody, @~/x.md, @${abs}\n@x.md\n`
    + 'Code `@x.md` stays.\n```\n@x.md\n```\ncafé @x.md\n';
  write(c.source, text);
  c.run();
  const got = read(c.place);
  assert.ok(got.includes(`and @${path.join(home, 'sub', 'y.md')},`) === false, 'a comma belongs to the name');
  assert.strictEqual(got, `Read @${abs} and @sub/y.md, ask @nobody, @~/x.md, @${abs}\n@${abs}\n`
    + `Code \`@x.md\` stays.\n\`\`\`\n@x.md\n\`\`\`\ncafé @${abs}\n`);
});

test('a name with a non-ASCII letter is read whole', () => {
  const c = setup();
  const file = path.join(c.cfg, 'rules', '\u00e0.md'); // its second byte is 0xA0
  write(file, 'x');
  write(c.source, 'See @\u00e0.md now.\n');
  c.run();
  assert.strictEqual(read(c.place), `See @${file} now.\n`);
});

test('an exclusion or the hook entry removed by hand puts the original back', () => {
  for (const doc of [{ claudeMdExcludes: [] }, {}]) {
    const c = setup();
    const full = JSON.parse(read(c.settings.file));
    write(c.settings.file, JSON.stringify(doc.claudeMdExcludes ? { ...full, ...doc } : { claudeMdExcludes: full.claudeMdExcludes }));
    const out = c.run();
    assert.strictEqual(read(c.place), ORIGINAL);
    assert.match(out.line, /by hand/);
  }
  const c = setup();
  write(c.settings.file, '{ not json');
  c.run();
  assert.strictEqual(read(c.place), SHORT, 'a settings file that cannot be parsed proves no removal');
});

test('two processes at once write the same bytes', async () => {
  const c = setup();
  write(path.join(c.root, 'guard.js'), read(GUARD));
  write(c.source, EDITED);
  const one = () => new Promise((done) => {
    spawn(process.execPath, [path.join(c.root, 'guard.js')], { env: c.env }).on('exit', done);
  });
  assert.deepStrictEqual(await Promise.all([one(), one(), one(), one()]), [0, 0, 0, 0]);
  assert.strictEqual(read(c.place), EDITED);
  assert.deepStrictEqual(fs.readdirSync(c.root).sort(), ['guard.js', 'manifest.json', 'verified', 'written']);
});

test('the installed copy runs as a hook and prints one short line', () => {
  const c = setup();
  write(path.join(c.root, 'guard.js'), read(GUARD));
  write(c.source, EDITED);
  const got = spawnSync(process.execPath, [path.join(c.root, 'guard.js')], { env: c.env, encoding: 'utf8' });
  assert.strictEqual(got.status, 0);
  assert.strictEqual(read(c.place), EDITED);
  assert.strictEqual(got.stdout.trim().split('\n').length, 1);
  assert.match(got.stdout, /billing-steps/);
});

test('nothing is written when nothing differs', () => {
  const c = setup();
  fs.utimesSync(c.place, new Date(0), new Date(0));
  const ino = fs.statSync(c.place).ino;
  assert.strictEqual(c.run().line, '');
  assert.strictEqual(fs.statSync(c.place).mtimeMs, 0);
  assert.strictEqual(fs.statSync(c.place).ino, ino);
});

test('no .md file appears in the rules folder except the places themselves', (t) => {
  const c = setup();
  write(c.source, EDITED);
  const rules = path.join(c.cfg, 'rules', 'cheaper-compact');
  const seen = [];
  for (const [name, arg] of [['writeFileSync', 0], ['renameSync', 1], ['openSync', 0], ['copyFileSync', 1]]) {
    const real = fs[name];
    t.mock.method(fs, name, (...a) => {
      if (name !== 'openSync' || a[1] !== 'r') seen.push([name, String(a[arg])]);
      return real(...a);
    });
  }
  c.run();
  t.mock.restoreAll();
  assert.ok(seen.some(([n, p]) => n === 'renameSync' && p === c.place), 'the place was renamed into being');
  for (const [name, file] of seen) {
    if (file.startsWith(rules)) assert.deepStrictEqual([name, file], ['renameSync', c.place]);
    else if (file.startsWith(c.cfg)) assert.ok(!file.endsWith('.md'), file);
  }
});

test('a place that cannot be written is named with its original', () => {
  const c = setup();
  write(c.source, EDITED);
  fs.rmSync(c.place);
  fs.mkdirSync(c.place);
  const { line } = c.run();
  assert.ok(line.includes(c.source), line);
  assert.match(line, /read this now/i);
  assert.ok(line.length <= 600 && !line.includes('\n'));
});

test('a broken manifest gives no write and no throw; no manifest says nothing', () => {
  for (const bad of ['{', 'null', '{"version":1,"sources":{"../up":{}}}', '{"version":2,"sources":{}}']) {
    const c = setup();
    write(path.join(c.root, 'manifest.json'), bad);
    write(c.source, EDITED);
    const out = c.run();
    assert.strictEqual(read(c.place), SHORT, bad);
    assert.match(out.line, /cannot be read/);
  }
  const c = setup();
  fs.rmSync(path.join(c.root, 'manifest.json'));
  assert.strictEqual(c.run().line, '');
});

test('a manifest whose epoch moved during the run stops the writes', (t) => {
  const c = setup();
  write(c.source, EDITED);
  const file = path.join(c.root, 'manifest.json');
  const real = fs.readFileSync;
  let reads = 0;
  t.mock.method(fs, 'readFileSync', (p, ...a) => {
    if (p === file && (reads += 1) > 1) return real(p, 'utf8').replace('"epoch":1', '"epoch":2');
    return real(p, ...a);
  });
  c.run();
  t.mock.restoreAll();
  assert.strictEqual(read(c.place), SHORT);
});

test('the switch: one table for the two features', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'rg-s-'));
  made.push(dir);
  const file = path.join(dir, 'features.json');
  const of = (env, def, id = 'rule_compact') => guard.stateOf(id, { CHEAPER_FEATURES_FILE: file, ...env }, def);
  assert.strictEqual(guard.DEFAULT, true, 'on, as the registry row');
  assert.strictEqual(of({}, true), true);
  assert.strictEqual(of({}, false), false);
  assert.strictEqual(of({ CHEAPER_RULE_COMPACT: '' }, true), true, 'a blank variable is no choice');
  assert.strictEqual(of({ CHEAPER_RULE_COMPACT: ' ' }, false), false);
  assert.strictEqual(of({ CHEAPER_IDLE_ADVISOR: '' }, true, 'idle_thread_advisor'), false);
  assert.strictEqual(of({ CHEAPER_RULE_COMPACT: 'yes' }, false), true);
  assert.strictEqual(of({ CHEAPER_RULE_COMPACT: '1', CHEAPER_LAYERS_DISABLE: '1' }, true), false);
  assert.strictEqual(of({ CHEAPER_LAYERS_DISABLE: '1' }, true, 'idle_thread_advisor'), true);
  const store = (doc) => write(file, JSON.stringify({ version: 1, overrides: {}, ...doc }));
  store({ overrides: { rule_compact: 'off' } });
  assert.strictEqual(of({ CHEAPER_RULE_COMPACT: '1' }, true), false);
  store({ overrides: { rule_compact: 'on' } });
  assert.strictEqual(of({ CHEAPER_RULE_COMPACT: '0' }, false), true);
  store({ overrides: { rule_compact: 'maybe' } });
  assert.strictEqual(of({}, true), false, 'an unknown word');
  for (const members of [null, []]) { // no profile to features.py, so none here
    store({ profile: { id: 'quality', members } });
    assert.strictEqual(of({}, true), true, JSON.stringify(members));
  }
  store({ profile: { id: 'quality', members: {} } });
  assert.strictEqual(of({}, true), false);
  assert.strictEqual(of({ CHEAPER_RULE_COMPACT: '1' }, true), true);
  write(file, '{');
  assert.strictEqual(of({}, true), false);
  // As features.py: with a store that cannot be used, no variable switches rule compaction on.
  const notUtf8 = Buffer.concat([Buffer.from('{"version":1,"overrides":{},"x":"'), Buffer.from([0xff]), Buffer.from('"}')]);
  const broken = ['{', 'null', JSON.stringify({ version: 2, overrides: {} }), JSON.stringify({ version: 1, overrides: [] }), notUtf8];
  for (const body of broken) {
    write(file, body);
    assert.strictEqual(of({}, true), false, String(body));
    assert.strictEqual(of({ CHEAPER_RULE_COMPACT: '1' }, true), false, String(body));
    assert.strictEqual(of({ CHEAPER_IDLE_ADVISOR: '1' }, true, 'idle_thread_advisor'), true, 'the other switch is as before');
  }
});

// FR-016: what a project leaves out in its own settings. The pattern matches the copy too, the path does not.
function project(file, excludes) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'rg-p-'));
  made.push(dir);
  write(path.join(dir, '.claude', file), JSON.stringify({ claudeMdExcludes: excludes }));
  return dir;
}

test('a rule the project leaves out by path gets the guard line', () => {
  for (const file of ['settings.json', 'settings.local.json']) {
    const c = setup();
    const out = c.run({ CLAUDE_PROJECT_DIR: project(file, [c.source]) });
    assert.match(out.line, /do not apply.*rules\/billing-steps/, file);
    assert.strictEqual(read(c.place), SHORT, 'the place stays as it is');
  }
  const c = setup();
  write(path.join(c.root, 'guard.js'), read(GUARD));
  const env = { ...c.env, CLAUDE_PROJECT_DIR: project('settings.json', [c.source]) };
  const got = spawnSync(process.execPath, [path.join(c.root, 'guard.js')], { env, encoding: 'utf8' });
  assert.match(got.stdout, /do not apply.*billing-steps/, 'the installed hook reads the project too');
});

test('a managed exclusion and a brace pattern that miss the copy get the line', () => {
  const c = setup();
  const braces = `${path.join(c.cfg, 'rules')}/{billing-steps,invented}.md`;
  assert.match(c.run({ CLAUDE_PROJECT_DIR: project('settings.json', [braces]) }).line, /do not apply.*billing-steps/);
  assert.strictEqual(c.run({ CLAUDE_PROJECT_DIR: project('settings.json', ['**/{billing-steps,invented}.md']) }).line, '', 'by name');
  const managedFile = path.join(c.cfg, 'managed.json');
  write(managedFile, JSON.stringify({ claudeMdExcludes: [c.source] }));
  assert.match(guard.run({ configDir: c.cfg, env: c.env, managedFile }).line, /do not apply.*billing-steps/);
});

test('a rule the project leaves out by a name pattern gets no line', () => {
  for (const pattern of ['**/billing-steps.md', '**/rules/**']) {
    const c = setup();
    assert.strictEqual(c.run({ CLAUDE_PROJECT_DIR: project('settings.json', [pattern]) }).line, '', pattern);
  }
});

test('a pattern that misses the copy counts as by path', () => {
  const c = setup();
  const pattern = path.join(c.cfg, 'rules', '*.md');
  assert.match(c.run({ CLAUDE_PROJECT_DIR: project('settings.json', [pattern]) }).line, /do not apply.*billing-steps/);
});

test('the user settings, seen from the folder above them, are not a project\'s', () => {
  const c = setup();
  const dir = project('unused.json', []);
  fs.rmSync(path.join(dir, '.claude'), { recursive: true });
  fs.symlinkSync(c.cfg, path.join(dir, '.claude'));
  assert.strictEqual(c.run({ CLAUDE_PROJECT_DIR: dir }).line, '');
});

test('SC-009: 40 sources, 256 KB together, median of 10 runs', () => {
  const text = 'a rule line\n'.repeat(Math.floor((256 * 1024) / 40 / 12));
  const c = setup(Object.fromEntries(Array.from({ length: 40 }, (_, i) => [`rules/r${i}`, [text, `${i}\n`]]).concat([['rules/billing-steps', [ORIGINAL, SHORT]]])));
  // With a project that leaves some rules out, which is the costlier path.
  const excludes = c.settings.paths.slice(0, 10).concat(Array.from({ length: 10 }, (_, i) => `**/none${i}.md`));
  const env = { CLAUDE_PROJECT_DIR: project('settings.json', excludes) };
  const times = [];
  for (let i = 0; i < 10; i += 1) {
    const from = process.hrtime.bigint();
    c.run(env);
    times.push(Number(process.hrtime.bigint() - from) / 1e6);
  }
  const median = times.sort((a, b) => a - b)[5];
  console.log(`SC-009 guard median ${median.toFixed(2)} ms (limit 20)`);
  assert.ok(median <= 20, `${median} ms`);
});

test('the module needs nothing outside Node', () => {
  const names = [...fs.readFileSync(GUARD, 'utf8').matchAll(/require\('([^']+)'\)/g)].map((m) => m[1]);
  assert.ok(names.length >= 3);
  for (const name of names) assert.ok(name.startsWith('node:'), name);
});

// A pattern over the rules folder leaves CLAUDE.md's copy out, while Cheaper's own entry leaves the original out.
test('a setting that leaves out only the copy names the original to read now', () => {
  const pattern = (c) => `${path.join(c.cfg, 'rules')}/**`;
  const c = setup({ CLAUDE: [ORIGINAL, SHORT] });
  const original = path.join(c.cfg, 'CLAUDE.md');
  const line = c.run({ CLAUDE_PROJECT_DIR: project('settings.json', [pattern(c)]) }).line;
  assert.match(line, /read these files now/);
  assert.ok(line.includes(original), line);
  // The same pattern among the user's own entries, beside Cheaper's.
  write(c.settings.file, JSON.stringify({
    claudeMdExcludes: [...c.settings.paths, pattern(c)],
    hooks: { SessionStart: [{ hooks: [{ type: 'command', command: c.settings.hook }] }] },
  }));
  assert.match(c.run({ CLAUDE_PROJECT_DIR: project('settings.json', []) }).line, /read these files now/);
});

// F8: the line is cut, so the files to read now stand before the list of set-aside edits.
test('long set-aside paths do not push the files to read now out of the line', () => {
  const names = ['one', 'two', 'three'].map((n) => `rules/${n}-${'long-name-'.repeat(8)}`);
  const c = setup(Object.fromEntries(['CLAUDE', ...names].map((key) => [key, [ORIGINAL, SHORT]])));
  for (const key of names) fs.appendFileSync(c.at[key].place, 'My new rule.\n');
  write(c.settings.file, JSON.stringify({
    claudeMdExcludes: [...c.settings.paths, `${path.join(c.cfg, 'rules', 'cheaper-compact')}/CLAUDE.md`],
    hooks: { SessionStart: [{ hooks: [{ type: 'command', command: c.settings.hook }] }] },
  }));
  const { line } = c.run({ CLAUDE_PROJECT_DIR: c.cfg });
  assert.ok(line.includes(`read these files now: ${c.at.CLAUDE.source}`), line);
  assert.match(line, /an edit made in a copy was set aside/);
});

test('an edit made in a copy is kept, said, and survives a restore (FR-014)', () => {
  const G = require('../assets/plugin/hooks/rule_guard');
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'rule-edit-'));
  const root = path.join(dir, 'cheaper-rules');
  const entry = { path: path.join(dir, 'CLAUDE.md'), copySha: require('crypto').createHash('sha256').update('short\n').digest('hex') };
  const place = G.placeFor(dir, 'CLAUDE', entry);
  fs.mkdirSync(path.dirname(place), { recursive: true });
  fs.writeFileSync(entry.path, 'long\n');
  fs.writeFileSync(place, 'short\n');
  assert.strictEqual(G.keepEdit(root, dir, 'CLAUDE', entry), null, 'the copy is ours');
  fs.writeFileSync(place, 'long\n');
  assert.strictEqual(G.keepEdit(root, dir, 'CLAUDE', entry), null, 'the source is ours');
  fs.writeFileSync(place, 'short\nMy new rule.\n');
  const kept = G.keepEdit(root, dir, 'CLAUDE', entry);
  assert.strictEqual(path.dirname(kept), G.editedDir(dir));
  assert.strictEqual(fs.readFileSync(kept, 'utf8'), 'short\nMy new rule.\n');
  fs.rmSync(dir, { recursive: true, force: true });
});

test('a settings pattern with a group is read as the program reads it (FR-016)', () => {
  const re = require('../assets/plugin/hooks/rule_guard').globRe;
  assert.ok(re('/a/+(rules|notes)/x.md').test('/a/rules/x.md'));
  assert.ok(re('/a/@(CLAUDE).md').test('/a/CLAUDE.md'));
  assert.ok(re('/a/?(x)b.md').test('/a/b.md'));
  assert.ok(!re('/a/+(rules)/x.md').test('/a/other/x.md'));
});

test('a source that is gone is said to be gone, not used in full', () => {
  const c = setup();
  c.run();
  fs.rmSync(c.source);
  const out = c.run();
  assert.match(out.line, /no longer there/);
  assert.ok(!/full text used/.test(out.line));
});
