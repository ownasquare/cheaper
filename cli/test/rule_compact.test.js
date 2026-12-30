'use strict';
// `cheaper rules compact status` and `compare` (specs/014-rule-compaction T003). Temporary home, invented text.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const RC = require('../src/rule_compact');
const stores = require('../src/stores');
const BIN = path.join(__dirname, '..', 'bin', 'cheaper.js');
const strip = (s) => s.replace(/\x1b\[[0-9;]*m/g, '');

const MARK = 'ZEBRA-INVENTED';
const text = (size) => `# billing-steps ${MARK}\n`.padEnd(size, 'a ');

function world() {
  const dir = fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'rule-compact-')));
  const claude = path.join(dir, '.claude');
  const root = path.join(dir, 'proj');
  const put = (f, body) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, body); return f; };
  fs.mkdirSync(root, { recursive: true });
  const project = path.join(claude, 'projects', require('../src/diet_core').encode(root));
  const session = (id, records) => put(path.join(project, `${id}.jsonl`), records.map((r) => JSON.stringify(r)).join('\n') + '\n');
  const opts = { home: dir, env: {}, projectDir: root };
  return { dir, claude, root, put, session, opts };
}

const inst = (files, extra) => ({ type: 'attachment', attachment: { type: 'instructions', files: files.map(([p, content]) => ({ path: p, type: 'User', content })), ...extra } });

function tree(dir) {
  const out = [];
  for (const n of fs.readdirSync(dir, { withFileTypes: true })) {
    const f = path.join(dir, n.name);
    if (n.isDirectory()) out.push(...tree(f));
    else out.push(`${f}:${fs.statSync(f).size}`);
  }
  return out.sort();
}

test('sizes come from the instructions record, not from the folder, and no rule text comes out', () => {
  const w = world();
  const rule = w.put(path.join(w.claude, 'rules', 'billing-steps.md'), text(9000));
  w.put(path.join(w.claude, 'rules', 'tone-notes.md'), text(500)); // on disk, not loaded
  w.session('s-old', [inst([[rule, text(100)]])]);
  const newest = w.session('s-new', [inst([[rule, text(300)]])]);
  const past = new Date(Date.now() - 60000);
  fs.utimesSync(path.join(path.dirname(newest), 's-old.jsonl'), past, past);
  const before = tree(w.dir);
  const s = RC.status(w.opts);
  assert.strictEqual(s.session, 's-new');
  assert.strictEqual(s.basis, 'measured in the newest session');
  assert.deepStrictEqual(s.files.map((f) => [f.path, f.bytes, f.swappable]), [[rule, 300, true]]);
  assert.strictEqual(s.loadedBytes, 300);
  assert.strictEqual(s.ratio, null);
  assert.ok(!JSON.stringify(s).includes(MARK));
  assert.deepStrictEqual(tree(w.dir), before, 'status writes nothing');
});

test('without a record the files on disk are listed and named as such', () => {
  const w = world();
  const rule = w.put(path.join(w.claude, 'rules', 'billing-steps.md'), text(200));
  const s = RC.status(w.opts);
  assert.strictEqual(s.basis, 'on disk, not what loaded');
  assert.strictEqual(s.loadedBytes, null);
  assert.deepStrictEqual(s.files.map((f) => f.path), [rule]);
});

test('each refusal has its reason', () => {
  const w = world();
  const r = (name, body) => w.put(path.join(w.claude, 'rules', name), body);
  w.put(path.join(w.claude, 'extra.md'), 'x');
  const cases = [
    [w.put(path.join(w.claude, 'CLAUDE.md'), text(50)), null],
    [r('ok.md', 'see `@../extra.md`, not an import'), null],
    [r('paths.md', '---\npaths: src/**\n---\nx'), 'paths:'],
    [r('import.md', 'read @../extra.md now'), 'import'],
    [r('big.md', 'a'.repeat(256 * 1024 + 1)), '256 KB'],
    [r('bad.md', Buffer.from([0xff, 0xfe, 0x41])), 'UTF-8'],
    [r('we[ird].md', 'x'), 'glob'],
    [r('left.md', 'x'), 'excluded'],
    [r('pattern.md', 'x'), 'excluded'],
    [w.put(path.join(w.claude, 'projects', 'p', 'memory', 'MEMORY.md'), 'x'), 'memory'],
    [w.put(path.join(w.root, 'AGENTS.md'), 'x'), 'report only'],
    [w.put(path.join(w.root, 'CLAUDE.local.md'), 'x'), 'CLAUDE.local.md'],
    [w.put(path.join(w.claude, 'rules', 'cheaper-compact', 'CLAUDE.md'), 'x'), 'place'],
  ];
  fs.symlinkSync(path.join(w.claude, 'extra.md'), path.join(w.claude, 'rules', 'link.md'));
  cases.push([path.join(w.claude, 'rules', 'link.md'), 'regular']);
  w.put(path.join(w.claude, 'settings.json'), JSON.stringify({ claudeMdExcludes: [path.join(w.claude, 'rules', 'left.md'), '**/pattern.md'] }));
  w.session('s', [inst(cases.map(([f]) => [f, 'x']))]);
  const got = new Map(RC.status(w.opts).files.map((f) => [f.path, f.reason || null]));
  assert.strictEqual(got.size, cases.length);
  for (const [f, want] of cases) {
    if (want === null) assert.strictEqual(got.get(f), null, f);
    else assert.ok((got.get(f) || '').includes(want), `${f}: ${got.get(f)}`);
  }
  const p = { claudeDir: w.claude, home: w.dir };
  for (const f of ['/Library/Application Support/ClaudeCode/CLAUDE.md', '/etc/claude-code/CLAUDE.md']) {
    assert.ok(RC.refusal(p, f, { excludes: [] }).includes('managed'), f);
  }
});

test('the ratios of the spec table: a third of what can be swapped, 48% of the whole', () => {
  const w = world();
  const place = path.join(w.claude, 'rules', 'cheaper-compact', 'rules', 'billing-steps.md');
  w.put(path.join(w.claude, 'cheaper-rules', 'manifest.json'), JSON.stringify({ sources: { 'rules/billing-steps': { bytes: 198269 } }, settings: { paths: [] } }));
  w.session('s', [inst([[place, 'a'.repeat(66090)], [path.join(w.root, 'AGENTS.md'), 'b'.repeat(53906)]])]);
  const s = RC.status(w.opts);
  assert.deepStrictEqual(s.swapped, { files: 1, sourceBytes: 198269, copyBytes: 66090 });
  assert.strictEqual(s.loadedBytes, 119996);
  assert.strictEqual(s.ratio.toFixed(3), '0.333');
  assert.strictEqual(Math.round(s.sessionRatio * 100), 48);
  assert.strictEqual(s.targetMissed, false);
  w.session('s', [inst([[place, 'a'.repeat(90000)]])]);
  assert.strictEqual(RC.status(w.opts).targetMissed, true);
  assert.strictEqual(RC.status(w.opts).switch, 'on');
  assert.strictEqual(RC.status({ ...w.opts, env: { CHEAPER_RULE_COMPACT: '0' } }).switch, 'off');
  const said = spawnSync(process.execPath, [BIN, 'rules', 'compact'], { cwd: w.root, encoding: 'utf8', env: { PATH: process.env.PATH, HOME: w.dir, CLAUDE_CONFIG_DIR: w.claude } });
  assert.ok(strip(said.stdout).includes('target missed'), said.stdout);
});

// One fresh session: a prompt, the instructions record, a first reply with the usage.
function pair(w, id, o = {}) {
  const rule = path.join(w.claude, 'rules', 'billing-steps.md');
  const usage = o.usage || { input_tokens: 10, cache_creation_input_tokens: 2000, cache_read_input_tokens: 300 };
  const files = o.files || [[rule, text(o.size || 900)], [path.join(w.claude, 'MEMORY.md'), 'notes']];
  w.session(id, [
    { type: 'user', version: o.version || '2.1.358', cwd: o.cwd || w.root, message: { content: o.prompt || 'continue the work' } },
    inst(files, o.extra),
    { type: 'assistant', version: o.version || '2.1.358', message: { model: o.model || 'claude-x', usage, content: [{ type: 'text', text: o.reply || 'ok' }] } },
    { type: 'assistant', message: { model: 'claude-x', usage: { input_tokens: 999999 }, content: [] } },
  ]);
  return id;
}

test('compare sums the three input fields of the first request', () => {
  const w = world();
  pair(w, 'a');
  pair(w, 'b', { size: 300, usage: { input_tokens: 10, cache_creation_input_tokens: 700, cache_read_input_tokens: 100 } });
  const r = RC.compare('a', 'b', w.opts);
  assert.strictEqual(r.ok, true, r.reason);
  assert.deepStrictEqual(r.billedInput, { original: 2310, compact: 810, drop: 1500 });
  assert.ok(r.notCompared.includes('the list of tools'));
  assert.ok(!JSON.stringify(r).includes(MARK) && !JSON.stringify(r).includes('continue the work'));
});

test('a copy in its place counts as the source', () => {
  const w = world();
  const place = path.join(w.claude, 'rules', 'cheaper-compact', 'rules', 'billing-steps.md');
  pair(w, 'a');
  pair(w, 'b', { files: [[place, 'short'], [path.join(w.claude, 'MEMORY.md'), 'notes']] });
  assert.strictEqual(RC.compare('a', 'b', w.opts).ok, true);
});

test('a pair that differs in anything else is refused', () => {
  const w = world();
  const rule = path.join(w.claude, 'rules', 'billing-steps.md');
  const memory = path.join(w.claude, 'MEMORY.md');
  pair(w, 'a');
  const cases = [
    [{ model: 'claude-y' }, 'models'],
    [{ version: '2.1.999' }, 'versions'],
    [{ cwd: path.join(w.dir, 'other') }, 'projects'],
    [{ prompt: 'something else' }, 'prompts'],
    [{ files: [[rule, 's'], [memory, 'changed']] }, 'changed'],
    [{ files: [[rule, 's']] }, 'came or went'],
    [{ files: [[rule, 's'], [memory, 'notes'], [path.join(w.claude, 'rules', 'new.md'), 'n']] }, 'came or went'],
    [{ extra: { more: 1 } }, 'more than their files'],
  ];
  for (const [o, want] of cases) {
    pair(w, 'b', o);
    const r = RC.compare('a', 'b', w.opts);
    assert.strictEqual(r.ok, false, want);
    assert.ok(r.reason.includes(want), `${want}: ${r.reason}`);
  }
  assert.ok(RC.compare('a', 'absent', w.opts).reason.includes('no session file'));
});

const KINDS = ['number', 'command', 'exception', 'prohibition'];
const questions = Array.from({ length: 12 }, (x, i) => ({ id: `q${i + 1}`, kind: KINDS[i % 4], expect: `invented answer ${i + 1};` }));
const reply = (skip, add = '') => questions.filter((q) => !skip.includes(q.id)).map((q) => q.expect).join('\n') + add;

test('12 answers are scored against fixed strings, and a lost question fails with equal totals', () => {
  const w = world();
  const answers = w.put(path.join(w.dir, 'answers.json'), JSON.stringify({ questions, nextStep: 'run the invented step' }));
  const score = (first, second) => {
    pair(w, 'a', { reply: first });
    pair(w, 'b', { reply: second });
    return RC.compare('a', 'b', { ...w.opts, answers }).answers;
  };
  const full = score(reply([], ' run the invented step'), reply([], ' Run  the invented STEP'));
  assert.deepStrictEqual([full.original, full.compact, full.passed], [12, 12, true]);
  const lost = score(reply(['q2'], ' run the invented step'), reply(['q3'], ' run the invented step'));
  assert.deepStrictEqual([lost.original, lost.compact, lost.lost, lost.passed], [11, 11, ['q3'], false]);
  assert.strictEqual(score(reply([], ' run the invented step'), reply([])).passed, false, 'the next step was lost');
  w.put(answers, JSON.stringify({ questions: questions.slice(0, 11) }));
  assert.ok(RC.compare('a', 'b', { ...w.opts, answers }).reason.includes('3 of each kind'));
});

test('the command routes: compact here, 013 as before, rule_work only for prepare and check', () => {
  const w = world();
  w.put(path.join(w.claude, 'rules', 'billing-steps.md'), text(120));
  const env = { PATH: process.env.PATH, HOME: w.dir, USERPROFILE: w.dir, CLAUDE_CONFIG_DIR: w.claude };
  const cli = (...args) => {
    const probe = `process.on('exit',()=>{ if (Object.keys(require.cache).some((k)=>k.endsWith('rule_work.js'))) console.log('LOADED-WORK'); });`;
    const hook = w.put(path.join(w.dir, 'probe.js'), probe);
    const r = spawnSync(process.execPath, ['-r', hook, BIN, ...args], { env, cwd: w.root, encoding: 'utf8' });
    return { status: r.status, out: strip(r.stdout + r.stderr) };
  };
  const status = cli('rules', 'compact');
  assert.strictEqual(status.status, 0, status.out);
  assert.ok(status.out.includes('Rule compaction') && status.out.includes('on disk, not what loaded'), status.out);
  assert.ok(!status.out.includes(MARK) && !status.out.includes('LOADED-WORK'), status.out);
  const diet = cli('rules', 'status');
  assert.ok(diet.out.includes('Rule diet') && !diet.out.includes('LOADED-WORK'), diet.out);
  const check = cli('rules', 'compact', 'check', path.join(w.dir, 'no-such-folder'));
  assert.ok(check.out.includes('LOADED-WORK'), check.out);
  assert.strictEqual(check.status, 1, check.out);
  assert.ok(cli('rules', 'compact', 'wombat').out.includes('usage: cheaper rules compact'));
  assert.ok(cli('rules', '--help').out.includes('rules compact'));
});

test('the command prints no rule text, prompt or reply, and compare writes nothing', () => {
  const w = world();
  const answers = w.put(path.join(w.dir, 'answers.json'), JSON.stringify({ questions }));
  pair(w, 'a', { prompt: 'ZEBRA-PROMPT', reply: reply([], ' ZEBRA-REPLY') });
  pair(w, 'b', { prompt: 'ZEBRA-PROMPT', reply: reply([], ' ZEBRA-REPLY'), size: 300 });
  const before = tree(w.dir);
  const env = { PATH: process.env.PATH, HOME: w.dir, USERPROFILE: w.dir, CLAUDE_CONFIG_DIR: w.claude };
  for (const extra of [[], ['--json']]) {
    for (const args of [[], ['compare', 'a', 'b', '--answers', answers]]) {
      const r = spawnSync(process.execPath, [BIN, 'rules', 'compact', ...args, ...extra], { env, cwd: w.root, encoding: 'utf8' });
      assert.strictEqual(r.status, 0, r.stdout + r.stderr);
      assert.ok(r.stdout.length > 100 && !/ZEBRA|invented answer/.test(r.stdout), r.stdout);
    }
  }
  assert.deepStrictEqual(tree(w.dir), before);
});

test('the work folders are a listed store with a 14 day limit', () => {
  const w = world();
  const hit = stores.match(path.join(w.dir, '.cheaper', 'rule-compact', 'id', 'copy.md'), { home: w.dir, env: {} });
  assert.strictEqual(hit && hit.id, 'rule_compact_work');
  assert.strictEqual(hit.limit.age_days, 14);
});

test('status lists no subagent folder and stops reading a long history without a record', () => {
  const w = world();
  const rule = w.put(path.join(w.claude, 'rules', 'billing-steps.md'), text(200));
  const newest = w.session('s-new', [inst([[rule, text(300)]])]);
  w.put(path.join(path.dirname(newest), 's-new', 'subagents', 'a', 'sub.jsonl'), '{}\n');
  const listed = [];
  const real = fs.readdirSync;
  fs.readdirSync = (d, ...rest) => { listed.push(String(d)); return real.call(fs, d, ...rest); };
  try { assert.strictEqual(RC.status(w.opts).session, 's-new'); } finally { fs.readdirSync = real; }
  assert.ok(listed.includes(path.dirname(newest)), 'the project folder was listed');
  assert.deepStrictEqual(listed.filter((d) => d.includes(`${path.sep}subagents`)), []);
  // The record lies behind 40 newer sessions without one: not looked for.
  const old = new Date(Date.now() - 3600000);
  fs.utimesSync(newest, old, old);
  for (let i = 0; i < 40; i++) w.session(`bare-${i}`, [{ type: 'user' }]);
  assert.strictEqual(RC.status(w.opts).basis, 'on disk, not what loaded');
});
