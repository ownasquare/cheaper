'use strict';
// Readiness gap G05: what `cheaper uninstall` used to leave in OTHER tools' files.
//
// * The savings-line block `cheaper taglines` wrote into seven other harnesses' instruction files
//   stayed, so every chat in those tools kept being told to run `cheaper peek --tagline` after the
//   command was gone (and the command that removes the block, `cheaper taglines --remove`, went
//   with it).
// * util.writeJSON's `<file>.bak` of the user's Claude settings and plugin registries kept the
//   Cheaper wiring the uninstall had just removed.
// * the closing line named `metrics.db` as the kept data while the event store beside it was 97%
//   of the folder.
//
// HOME is pointed at a scratch directory BEFORE any src module loads, because paths.js and
// tagline_install.js capture os.homedir() at require time. node:test runs each file in its own
// process, so this does not leak into other files.

const os = require('os');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const assert = require('node:assert');

const SANDBOX = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-uninst-'));
process.env.HOME = SANDBOX;
process.env.USERPROFILE = SANDBOX;
delete process.env.CLAUDE_CONFIG_DIR;

const P = require('../src/paths');
const TI = require('../src/tagline_install');
const U = require('../src/uninstall');

test.after(() => { fs.rmSync(SANDBOX, { recursive: true, force: true }); });

function wipeHome() {
  for (const n of fs.readdirSync(SANDBOX)) fs.rmSync(path.join(SANDBOX, n), { recursive: true, force: true });
}

test('taglines is an uninstall component and runs before the cli row it tells other tools to call', () => {
  const keys = U.COMPONENTS.map((c) => c.key);
  assert.ok(keys.includes('taglines'), keys.join(', '));
  assert.ok(keys.indexOf('taglines') < keys.indexOf('cli'), 'the block names `cheaper`; remove it first');
});

test('uninstall removes the savings-line block from every harness file and keeps the user\'s own text', () => {
  wipeHome();
  // The user's own Codex file with real content, the Grok file the installer created from nothing,
  // and the Cursor rule file Cheaper owns outright.
  fs.mkdirSync(path.join(SANDBOX, '.codex'), { recursive: true });
  fs.writeFileSync(path.join(SANDBOX, '.codex', 'AGENTS.md'), 'my own rule\n');
  for (const t of TI.TARGETS) TI.writeTarget(t);
  const codex = path.join(SANDBOX, '.codex', 'AGENTS.md');
  assert.ok(fs.readFileSync(codex, 'utf8').includes(TI.START), 'fixture: the block must be there first');
  assert.ok(fs.existsSync(path.join(SANDBOX, '.grok', 'AGENTS.md')));
  assert.ok(fs.existsSync(path.join(SANDBOX, '.cursor', 'rules', 'cheaper-tagline.mdc')));

  const results = U.uninstall({ components: ['taglines'] });
  assert.strictEqual(results.length, 1, JSON.stringify(results));
  assert.strictEqual(results[0].key, 'taglines');
  assert.strictEqual(results[0].ok, true, results[0].msg);
  for (const t of TI.TARGETS) assert.ok(results[0].msg.includes(t.key), `${t.key} missing from: ${results[0].msg}`);

  const left = fs.readFileSync(codex, 'utf8');
  assert.ok(!left.includes(TI.START) && !left.includes('cheaper peek --tagline'), 'the block must be gone');
  assert.strictEqual(left.trim(), 'my own rule', 'the user\'s own text must survive');
  assert.ok(!fs.existsSync(path.join(SANDBOX, '.grok', 'AGENTS.md')),
    'a file that held only our block must not be left behind empty');
  assert.ok(!fs.existsSync(path.join(SANDBOX, '.cursor', 'rules', 'cheaper-tagline.mdc')));

  const again = U.uninstall({ components: ['taglines'] });
  assert.strictEqual(again[0].ok, true);
  assert.match(again[0].msg, /not present/);
});

test('a scoped uninstall of another component leaves the savings lines alone', () => {
  wipeHome();
  const t = TI.TARGETS.find((x) => x.key === 'gemini');
  TI.writeTarget(t);
  U.uninstall({ components: ['skill'] });
  assert.ok(fs.readFileSync(t.file, 'utf8').includes(TI.START), 'only `taglines` (or no list) may remove them');
});

test('a stale .bak that still names Cheaper is removed; the user\'s own and unprovable ones are kept', () => {
  wipeHome();
  const plugins = path.join(SANDBOX, '.claude', 'plugins');
  fs.mkdirSync(plugins, { recursive: true });
  const ours = JSON.stringify({ plugins: { 'adaptive-model-router@cheaper-local': [{ scope: 'user' }] } });
  // 1. live registry no longer names us, its .bak does: residue, removed.
  fs.writeFileSync(P.INSTALLED_PLUGINS, '{"plugins":{}}\n');
  fs.writeFileSync(`${P.INSTALLED_PLUGINS}.bak`, ours);
  // 2. a .bak that never named us: the user's, kept.
  fs.writeFileSync(P.KNOWN_MARKETPLACES, '{}\n');
  fs.writeFileSync(`${P.KNOWN_MARKETPLACES}.bak`, '{"someone-else":{}}');
  // 3. the live file STILL mentions cheaper, so removal cannot be proven: kept.
  fs.writeFileSync(P.SETTINGS, '{"note":"my cheaper notes"}\n');
  fs.writeFileSync(`${P.SETTINGS}.bak`, ours);

  const results = U.uninstall({ components: ['plugin'] });
  assert.strictEqual(results[0].ok, true, results[0].msg);
  assert.match(results[0].msg, /removed 1 stale \.bak/);
  assert.ok(!fs.existsSync(`${P.INSTALLED_PLUGINS}.bak`), 'the stale copy that named the plugin must go');
  assert.ok(fs.existsSync(`${P.KNOWN_MARKETPLACES}.bak`), 'a .bak that never named Cheaper is not ours to remove');
  assert.ok(fs.existsSync(`${P.SETTINGS}.bak`), 'while the live file still mentions Cheaper, keep the copy');
});

test('the closing line names the event store and sizes, not only metrics.db', () => {
  wipeHome();
  assert.strictEqual(U.keptSummary(), null, 'nothing kept, nothing to say');
  fs.mkdirSync(path.join(P.CHEAPER_DIR, 'events'), { recursive: true });
  fs.writeFileSync(path.join(P.CHEAPER_DIR, 'events', '2026-01.aaaaaaaa.cli.jsonl'), Buffer.alloc(3 * 1024 * 1024, 0x61));
  fs.writeFileSync(path.join(P.CHEAPER_DIR, 'metrics.db'), Buffer.alloc(2048, 0x62));
  const s = U.keptSummary();
  assert.match(s, /events 3 MB/, s);
  assert.match(s, /metrics\.db 2 KB/, s);
  assert.ok(s.includes(P.CHEAPER_DIR));
});
