'use strict';
// Harness adapter coverage for Grok and Copilot CLI (run with: node --test).
//
// Both tools keep one directory per session, and on real machines that tree sits behind a
// SYMLINK (~/.grok/sessions -> <volume>/grok/sessions). The old generic walker skipped
// symlinked directories and looked for `model` / top-level `usage` fields neither tool
// writes, so both reported zero calls while thousands of sessions existed. The fixtures
// here are synthetic (no real history) and are copied into a temp home with the symlinks
// recreated at runtime, so a fix that only works on a plain directory fails this suite.
//
// Model ids are asserted to be CARRIED THROUGH, not priced: the catalog is owned elsewhere.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

const FIX = path.join(__dirname, 'fixtures', 'harness-adapters');

// Isolate from the developer's machine BEFORE any peek module loads: fsutil reads
// CHEAPER_PEEK_HOME at require time, and these env vars would redirect adapters to real
// history.
const HOME = fs.mkdtempSync(path.join(os.tmpdir(), 'peek-adapters-home-'));
const EXT = fs.mkdtempSync(path.join(os.tmpdir(), 'peek-adapters-ext-'));
for (const k of ['CODEX_HOME', 'CLAUDE_CONFIG_DIR', 'GROK_HOME', 'COPILOT_HOME']) delete process.env[k];
process.env.HOME = HOME;
process.env.USERPROFILE = HOME;
process.env.CHEAPER_PEEK_HOME = HOME;
test.after(() => {
  fs.rmSync(HOME, { recursive: true, force: true });
  fs.rmSync(EXT, { recursive: true, force: true });
});

// Copy a fixture tree to the "external volume" and link it into the home, the way the
// real machine is laid out.
function install(src, linkAt) {
  const target = path.join(EXT, path.basename(src) + '-' + path.basename(path.dirname(src)));
  fs.cpSync(src, target, { recursive: true });
  fs.mkdirSync(path.dirname(linkAt), { recursive: true });
  fs.symlinkSync(target, linkAt, 'dir');
}
install(path.join(FIX, 'grok', 'sessions'), path.join(HOME, '.grok', 'sessions'));
install(path.join(FIX, 'copilot', 'session-state'), path.join(HOME, '.copilot', 'session-state'));

const { HARNESSES, collectHarness, sessionIdFor } = require('../src/peek/adapters');
const def = (k) => HARNESSES.find((h) => h.key === k);
const SENTINEL = /SENTINEL/;

test('the fixture homes really are symlinked (guards the guard)', () => {
  assert.ok(fs.lstatSync(path.join(HOME, '.grok', 'sessions')).isSymbolicLink());
  assert.ok(fs.lstatSync(path.join(HOME, '.copilot', 'session-state')).isSymbolicLink());
});

test('grok: per-turn, per-model usage is read through a symlinked sessions dir', () => {
  const r = collectHarness(def('grok'), {});
  // parent: turn1 x1 model + turn2 x2 models; child: 1 -> 4 calls.
  assert.equal(r.records.length, 4, JSON.stringify(r.note));
  assert.equal(r.filesScanned, 2);
  const models = r.records.map((x) => x.model).sort();
  assert.deepEqual(models, ['grok-4.7-build', 'grok-4.7-build', 'grok-4.7-mini', 'grok-4.7-mini']);
  for (const x of r.records) {
    assert.equal(x.harness, 'grok');
    assert.equal(x.estimated, false, 'grok reports real token counts');
    assert.ok(x.ts > 0, 'timestamp from turn endedAt');
  }
});

test('grok: cache reads are inside inputTokens and come out of fresh input', () => {
  const t1 = collectHarness(def('grok'), {}).records
    .find((x) => x.model === 'grok-4.7-build' && x.inTokens === 1200);
  assert.ok(t1);
  assert.equal(t1.outTokens, 300);
  assert.equal(t1.cacheRead, 1000);
  assert.equal(t1.inFresh, 200, '1200 input - 1000 cached = 200 fresh');
});

test('grok: prompt text is the person\'s own turn text, never tool output or synthetic rows', () => {
  const recs = collectHarness(def('grok'), {}).records;
  for (const x of recs) assert.doesNotMatch(x.text, SENTINEL);
  const parent = recs.filter((x) => x.sessionId === 'sess-parent-0001');
  assert.ok(parent.some((x) => x.text === 'rename this variable'), 'turn 1 -> prompt 1');
  assert.ok(parent.filter((x) => x.text === 'audit this code for a security vulnerability').length === 2,
    'turn 2 -> prompt 2, for both models used in that turn');
});

test('grok: a sub-agent session is attributed as subagent and follows its parent\'s scope', () => {
  const all = collectHarness(def('grok'), {}).records;
  const child = all.filter((x) => x.sessionId === 'sess-child-0002');
  assert.equal(child.length, 1);
  assert.equal(child[0].source, 'subagent');
  assert.equal(child[0].inFresh, 700, '800 input - 100 cache write = 700 fresh');
  const scoped = collectHarness(def('grok'), { session: 'sess-parent-0001' }).records;
  assert.equal(scoped.length, 4, 'parent scope includes its sub-agent session');
  const onlyChild = collectHarness(def('grok'), { session: 'sess-child-0002' }).records;
  assert.equal(onlyChild.length, 1);
});

test('grok: --current resolves to the newest top-level session, the same id the ledger keys on', () => {
  const r = collectHarness(def('grok'), { current: true });
  assert.ok(r.records.length >= 1);
  const id = sessionIdFor(def('grok'), { current: true });
  assert.equal(id, 'sess-parent-0001', 'never the sub-agent session');
});

test('copilot: one record per session.usage_record, deduped, through a symlinked dir', () => {
  const r = collectHarness(def('copilot'), {});
  // 4 usage_record lines, one a duplicate of u-1 -> 3 calls. Streamed assistant.message
  // chunks and the cumulative usage_checkpoint are not calls.
  assert.equal(r.records.length, 3, JSON.stringify(r.note));
  assert.deepEqual(r.records.map((x) => x.model),
    ['gpt-6-luna', 'claude-opus-5-5', 'mai-code-2-flash']);
  for (const x of r.records) {
    assert.equal(x.harness, 'copilot');
    assert.equal(x.estimated, false);
    assert.equal(x.sessionId, 'cop-sess-0001');
  }
});

test('copilot: tokens and cache split; prompt is data.content, not transformedContent', () => {
  const [a, b] = collectHarness(def('copilot'), {}).records;
  assert.equal(a.inTokens, 5000);
  assert.equal(a.outTokens, 400);
  assert.equal(a.cacheRead, 3000);
  assert.equal(a.cacheCreate, 500);
  assert.equal(a.inFresh, 1500);
  assert.equal(a.text, 'rename this variable');
  assert.equal(b.text, 'audit this code for a security vulnerability');
  for (const x of collectHarness(def('copilot'), {}).records) assert.doesNotMatch(x.text, SENTINEL);
});

test('copilot: --session and --current scope to the session directory id', () => {
  assert.equal(collectHarness(def('copilot'), { session: 'cop-sess-0001' }).records.length, 3);
  assert.equal(collectHarness(def('copilot'), { session: 'nope' }).records.length, 0);
  assert.equal(sessionIdFor(def('copilot'), { current: true }), 'cop-sess-0001');
});

test('scan() surfaces the new records, with model ids carried through', () => {
  delete require.cache[require.resolve('../src/peek/scan')];
  const { scan } = require('../src/peek/scan');
  const g = scan({ only: 'grok' }).harnesses[0];
  const c = scan({ only: 'copilot' }).harnesses[0];
  assert.equal(g.calls, 4);
  assert.equal(c.calls, 3);
});

test('a --transcript path keys Grok and Copilot by session directory, not file name', () => {
  const g = path.join(HOME, '.grok', 'sessions', '%2Ftmp%2Fexample-project', 'sess-parent-0001', 'chat_history.jsonl');
  assert.equal(sessionIdFor(def('grok'), { transcript: g }), 'sess-parent-0001');
  const c = path.join(HOME, '.copilot', 'session-state', 'cop-sess-0001', 'events.jsonl');
  assert.equal(sessionIdFor(def('copilot'), { transcript: c }), 'cop-sess-0001');
});

test('a history over the 300-file cap says how many files it left out', () => {
  // The cap existed before this suite; what it pins is that hitting it is REPORTED.
  // Measured 2026-12-15: one day of Claude Code history on the owner's machine was 186
  // transcripts, so two days crosses 300.
  const dir = path.join(HOME, '.claude', 'projects', 'p');
  fs.mkdirSync(dir, { recursive: true });
  const line = JSON.stringify({ type: 'assistant', message: { id: 'm', model: 'claude-opus-5-5', usage: { input_tokens: 1, output_tokens: 1 } } });
  for (let i = 0; i < 302; i++) fs.writeFileSync(path.join(dir, `s${i}.jsonl`), line.replace('"m"', `"m${i}"`) + '\n');
  const r = collectHarness(def('claude-code'), {});
  assert.equal(r.filesScanned, 300);
  assert.match(r.note, /^2 older file\(s\) not read \(cap 300\)/);
  assert.equal(r.records[0].model, 'claude-opus-5-5', 'model id carried through');
  const scoped = collectHarness(def('claude-code'), { session: 's5' });
  assert.equal(scoped.note, '', 'a scoped read is not reported as capped');
  fs.rmSync(path.join(HOME, '.claude'), { recursive: true, force: true });
});

// Regression: `peek --tagline --transcript <file>` is what the UserPromptSubmit hook runs
// on every turn, under an 8 s timeout. It used to walk the WHOLE history root to find
// the chat's sub-agent files by substring, so on a machine with a large ~/.claude it ran
// past the timeout and the hook published nothing (inject_tagline.test.js:78 failed on
// origin/dev 4f08981). Claude Code keeps a chat's sub-agents in the sibling <id>/ folder,
// so that folder is all a transcript read may touch.
test('--transcript reads the file and its sibling <id>/ folder, never the history root', () => {
  const cfg = fs.mkdtempSync(path.join(os.tmpdir(), 'peek-transcript-cfg-'));
  const proj = path.join(cfg, 'projects', 'demo');
  const mk = (model) => JSON.stringify({ type: 'assistant', message: { id: 'm-' + model, role: 'assistant', model,
    content: [{ type: 'text', text: 'ok' }], usage: { input_tokens: 10, output_tokens: 10 } },
    timestamp: '2026-12-15T00:00:00Z' }) + '\n';
  const put = (rel, model) => { const f = path.join(cfg, 'projects', rel); fs.mkdirSync(path.dirname(f), { recursive: true }); fs.writeFileSync(f, mk(model)); };
  put('demo/sess.jsonl', 'claude-opus-5-5');                       // the transcript
  put('demo/sess/subagents/agent-1.jsonl', 'claude-haiku-5-5');    // its own sub-agent
  put('other/sessions/a.jsonl', 'decoy-substring-model');          // path contains "sess"
  put('other/sess-old.jsonl', 'decoy-prefix-model');               // a different chat
  const saved = process.env.CLAUDE_CONFIG_DIR;
  process.env.CLAUDE_CONFIG_DIR = cfg;
  const listed = [];
  const orig = fs.readdirSync;
  fs.readdirSync = function (p, ...a) { listed.push(String(p)); return orig.call(this, p, ...a); };
  try {
    const r = collectHarness(def('claude-code'), { transcript: path.join(proj, 'sess.jsonl') });
    assert.deepEqual(r.records.map((x) => x.model).sort(), ['claude-haiku-5-5', 'claude-opus-5-5']);
    assert.ok(listed.length >= 1, 'the sibling folder was listed');
    for (const p of listed) {
      assert.ok(p.startsWith(path.join(proj, 'sess')), 'listed outside the chat: ' + p);
    }
  } finally {
    fs.readdirSync = orig;
    if (saved === undefined) delete process.env.CLAUDE_CONFIG_DIR; else process.env.CLAUDE_CONFIG_DIR = saved;
    fs.rmSync(cfg, { recursive: true, force: true });
  }
});

// Live Grok sessions (measured 2026-12-15, structure only): a prompt's prompt_index is its
// turn's turnNumber - 1, turn numbers have gaps, and older prompts drop out of
// chat_history. Position pairing gave most turns the wrong prompt and leaked LATER prompts
// back onto earlier turns. This session mirrors that shape.
test('grok: a turn gets the prompt with its prompt_index, else an earlier one, never a later one', () => {
  const gh = fs.mkdtempSync(path.join(os.tmpdir(), 'peek-grok-idx-'));
  const mkSession = (id, rows, turnNumbers) => {
    const d = path.join(gh, 'sessions', '%2Ftmp%2Fidx-project', id);
    fs.mkdirSync(d, { recursive: true });
    fs.writeFileSync(path.join(d, 'chat_history.jsonl'), rows.map((r) => JSON.stringify(r)).join('\n') + '\n');
    fs.writeFileSync(path.join(d, 'usage.json'), JSON.stringify({ sessionId: id, turns: turnNumbers.map((n) => ({
      turnNumber: n, endedAt: '2026-12-15T10:0' + n + ':00Z',
      modelUsage: { 'grok-4.7-build': { inputTokens: 100, outputTokens: 10, cachedReadTokens: 0, cacheCreationTokens: 0 } } })) }));
  };
  mkSession('idx-a', [
    { type: 'system', content: 'SYSTEM-PROMPT-SENTINEL' },
    { type: 'user', content: 'first request' },                                   // unindexed head
    { type: 'user', synthetic_reason: 'system_reminder', content: 'SYNTHETIC-PROMPT-SENTINEL' },
    { type: 'user', prompt_index: 5, content: [{ type: 'text', text: 'sixth request' }] },
    { type: 'user', prompt_index: 6, content: 'seventh request' },
  ], [1, 2, 3, 4, 5, 6, 7]);
  mkSession('idx-b', [
    { type: 'user', content: 'opening request' },
    { type: 'user', prompt_index: 4, content: 'fifth request' },
  ], [1, 4, 5]);
  const saved = process.env.GROK_HOME;
  process.env.GROK_HOME = gh;
  try {
    const recs = collectHarness(def('grok'), {}).records;
    const byTurn = (id) => recs.filter((x) => x.sessionId === id).sort((a, b) => a.ts - b.ts).map((x) => x.text);
    assert.deepEqual(byTurn('idx-a'), ['first request', 'first request', 'first request', 'first request',
      'first request', 'sixth request', 'seventh request']);
    assert.deepEqual(byTurn('idx-b'), ['opening request', 'opening request', 'fifth request']);
    for (const x of recs) assert.doesNotMatch(x.text, SENTINEL);
  } finally {
    if (saved === undefined) delete process.env.GROK_HOME; else process.env.GROK_HOME = saved;
    fs.rmSync(gh, { recursive: true, force: true });
  }
});
