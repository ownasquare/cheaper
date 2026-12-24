'use strict';
// compaction.js (#91): one threshold written into each harness's own documented setting.
// Every case runs in a sandbox HOME. The properties pinned here:
//   * no --at means nothing is written;
//   * each harness gets its own unit (Claude: "70", Gemini: 0.7, OpenCode: "30%" free);
//   * the user's other settings survive, and a file with comments is never rewritten;
//   * --remove restores the value that was there before, and leaves a value the user
//     changed afterwards alone.

const os = require('os');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const assert = require('node:assert');

const HOME = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-compaction-'));
process.env.HOME = HOME;
process.env.USERPROFILE = HOME;
process.env.CLAUDE_CONFIG_DIR = path.join(HOME, '.claude');
test.after(() => fs.rmSync(HOME, { recursive: true, force: true }));

const C = require('../src/compaction');
const P = {
  claude: path.join(HOME, '.claude', 'settings.json'),
  gemini: path.join(HOME, '.gemini', 'settings.json'),
  opencode: path.join(HOME, '.config', 'opencode', 'opencode.json'),
  state: path.join(HOME, '.cheaper', 'compaction-state.json'),
};
const read = (f) => JSON.parse(fs.readFileSync(f, 'utf8'));
const write = (f, o) => { fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, typeof o === 'string' ? o : JSON.stringify(o, null, 2)); };
const quiet = (fn) => { const l = console.log; const e = console.error; console.log = () => {}; console.error = () => {}; try { return fn(); } finally { console.log = l; console.error = e; } };

// Claude and Gemini are "installed"; OpenCode is not (no ~/.config/opencode).
write(P.claude, { env: { FOO: 'bar' }, model: 'opus' });
write(P.gemini, { model: { compressionThreshold: 0.5, name: 'gemini-x' } });

test('with no --at it only reports: nothing is written', () => {
  const before = [fs.readFileSync(P.claude, 'utf8'), fs.readFileSync(P.gemini, 'utf8')];
  const rows = quiet(() => C.run([]));
  assert.ok(rows.length >= 3, 'every writable harness is listed');
  assert.deepStrictEqual(rows.map((r) => r.action), ['report', 'report', 'report']);
  assert.strictEqual(rows.find((r) => r.key === 'gemini').current, 0.5);
  assert.deepStrictEqual([fs.readFileSync(P.claude, 'utf8'), fs.readFileSync(P.gemini, 'utf8')], before);
  assert.strictEqual(fs.existsSync(P.state), false);
});

test('--dry-run with --at writes nothing either', () => {
  const rows = quiet(() => C.run(['--at', '70', '--dry-run']));
  assert.strictEqual(rows.find((r) => r.key === 'claude-code').action, 'set');
  assert.strictEqual(read(P.claude).env.CLAUDE_AUTOCOMPACT_PCT_OVERRIDE, undefined);
  assert.strictEqual(fs.existsSync(P.state), false);
});

test('--at 70 writes each detected harness in its own unit and keeps other settings', () => {
  const rows = quiet(() => C.run(['--at', '70']));
  const claude = read(P.claude);
  assert.strictEqual(claude.env.CLAUDE_AUTOCOMPACT_PCT_OVERRIDE, '70');
  assert.strictEqual(claude.env.FOO, 'bar');
  assert.strictEqual(claude.model, 'opus');
  const gemini = read(P.gemini);
  assert.strictEqual(gemini.model.compressionThreshold, 0.7);
  assert.strictEqual(gemini.model.name, 'gemini-x');
  // OpenCode is not detected, so it is skipped and no file is created for it.
  assert.strictEqual(rows.find((r) => r.key === 'opencode').action, 'skip-not-detected');
  assert.strictEqual(fs.existsSync(P.opencode), false);
});

test('OpenCode takes the complement: compaction.buffer is the share kept free', () => {
  quiet(() => C.run(['--at', '70', '--harness', 'opencode']));
  assert.strictEqual(read(P.opencode).compaction.buffer, '30%');
});

test('a settings file with comments is reported and never rewritten', () => {
  const jsonc = '{\n  // my notes\n  "model": "x"\n}\n';
  write(P.opencode, jsonc);
  const rows = quiet(() => C.run(['--at', '60', '--harness', 'opencode']));
  assert.strictEqual(rows[0].action, 'skip-unparseable');
  assert.strictEqual(fs.readFileSync(P.opencode, 'utf8'), jsonc);
  fs.rmSync(P.opencode);
});

test('--remove restores the earlier value and removes keys Cheaper created', () => {
  // Second --at must not overwrite the ORIGINAL pre-Cheaper value in the state file.
  quiet(() => C.run(['--at', '80']));
  const rows = quiet(() => C.run(['--remove']));
  const by = Object.fromEntries(rows.map((r) => [r.key, r.action]));
  assert.strictEqual(by.gemini, 'restored');
  assert.strictEqual(read(P.gemini).model.compressionThreshold, 0.5);
  assert.strictEqual(by['claude-code'], 'removed');
  const claude = read(P.claude);
  assert.strictEqual(claude.env.CLAUDE_AUTOCOMPACT_PCT_OVERRIDE, undefined);
  assert.strictEqual(claude.env.FOO, 'bar', 'the user\'s env block survives');
});

test('--remove leaves a value the user changed after Cheaper wrote it', () => {
  quiet(() => C.run(['--at', '75', '--harness', 'gemini']));
  const g = read(P.gemini); g.model.compressionThreshold = 0.9; write(P.gemini, g);
  const rows = quiet(() => C.run(['--remove', '--harness', 'gemini']));
  assert.strictEqual(rows[0].action, 'left-user-value');
  assert.strictEqual(read(P.gemini).model.compressionThreshold, 0.9);
});

test('bad input exits non-zero and writes nothing', () => {
  for (const args of [['--at', '0'], ['--at', '100'], ['--at', '7.5'], ['--at', '70', '--harness', 'codex']]) {
    process.exitCode = 0;
    quiet(() => C.run(args));
    assert.strictEqual(process.exitCode, 1, args.join(' '));
  }
  process.exitCode = 0;
  assert.strictEqual(read(P.gemini).model.compressionThreshold, 0.9);
});

test('setting a threshold says in one sentence what gets lost (spec 007 FR-023)', () => {
  const said = [];
  const log = console.log;
  console.log = (s) => said.push(String(s));
  try {
    C.run(['--at', '70', '--dry-run']);
    assert.ok(said.join('\n').includes(C.LOST), said.join('\n'));
    said.length = 0;
    C.run([]);
    assert.ok(!said.join('\n').includes(C.LOST), 'a report sets nothing');
  } finally { console.log = log; }
  assert.match(C.LOST, /file contents and tool output/);
});
