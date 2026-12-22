'use strict';
// Readiness gap G07, second half: ~/.cheaper/peek.json must not keep prompt text.
//
// The first half (peek_privacy.test.js) redacted credentials out of the 90-character snippet and made
// the file private. The snippet itself was still written to disk although product copy says Cheaper
// "classifies prompt text only", and nothing reads it back: the dashboard shows an example's route,
// saving, source and reason, and the terminal and desktop views print it from the live scan.
//
// What is on trial, each with a test that fails if it is broken:
//   * the writer: a refresh leaves none of a prompt's words anywhere under ~/.cheaper (a CANARY check
//     over every file, gzip members included, so a differently named key or a new file is caught);
//   * the instrument: the live scan DOES see the canary, so a pass is not an empty scan;
//   * the clean-up: a file an older build wrote is stripped in place by the maintenance pass, a
//     corrupt one is deleted, a clean one is left alone, and `cheaper doctor` says which it found;
//   * uninstall: a plain uninstall of the gateway removes the report, and --purge removes the folder.
//
// HOME is pointed at a scratch directory BEFORE any src module loads (paths.js captures it at require).

const os = require('os');
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const test = require('node:test');
const assert = require('node:assert');

const SANDBOX = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-noprompt-'));
process.env.HOME = SANDBOX;
process.env.USERPROFILE = SANDBOX;
process.env.CHEAPER_PEEK_HOME = SANDBOX;
delete process.env.CLAUDE_CONFIG_DIR;

const P = require('../src/paths');
const persist = require('../src/peek/persist');
const launch = require('../src/launch');
const maintenance = require('../src/maintenance');
const doctor = require('../src/doctor');
const U = require('../src/uninstall');
const autostart = require('../src/autostart');
const account = require('../src/account');
const { scan } = require('../src/peek/scan');

const CANARIES = ['ZEBRAQUILL', 'MARMALADEFOX'];
const PEEK = () => path.join(P.CHEAPER_DIR, 'peek.json');

test.after(() => { fs.rmSync(SANDBOX, { recursive: true, force: true }); });

function claudeFixture() {
  const proj = path.join(SANDBOX, '.claude', 'projects', 'demo');
  fs.mkdirSync(proj, { recursive: true });
  const turn = (id, prompt, t) => [
    { type: 'user', message: { role: 'user', content: prompt }, timestamp: `2026-01-01T00:0${t}:00Z` },
    { type: 'assistant', isSidechain: false,
      message: { id, role: 'assistant', model: 'claude-opus-4', content: [{ type: 'text', text: 'done' }],
                 usage: { input_tokens: 1_000_000, output_tokens: 1_000_000 } },
      timestamp: `2026-01-01T00:0${t}:01Z` },
  ];
  const lines = [
    ...turn('msg_A', `rename foo to bar ${CANARIES[0]}`, 0),
    ...turn('msg_B', `fix the typo in the readme ${CANARIES[1]}`, 1),
  ];
  fs.writeFileSync(path.join(proj, 'session.jsonl'), lines.map((l) => JSON.stringify(l)).join('\n') + '\n');
}

function holdsCanary(buf) {
  const s = buf.toString('latin1');
  return CANARIES.filter((c) => s.includes(c));
}

// Every file under dir, a .gz decompressed, as { file, hits }. Returns the inspected count too.
function walk(dir) {
  const out = [];
  const go = (d) => {
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const f = path.join(d, e.name);
      if (e.isDirectory()) { go(f); continue; }
      if (!e.isFile()) continue;
      let buf = fs.readFileSync(f);
      if (f.endsWith('.gz')) { try { buf = zlib.gunzipSync(buf); } catch { /* inspect the raw bytes */ } }
      out.push({ file: f, hits: holdsCanary(buf) });
    }
  };
  if (fs.existsSync(dir)) go(dir);
  return out;
}

// What an older build wrote: example rows with `text`, and a prompt under another forbidden key.
function oldReport() {
  return {
    v: 1,
    totals: { calls: 2, dollarsSaved: 153, downgradable: 2 },
    harnesses: [{
      key: 'claude-code', calls: 2, dollarsSaved: 153,
      examples: [
        { from: 'opus', to: 'haiku', saved: 87, source: 'user', reason: 'simple/short request', text: `rename foo to bar ${CANARIES[0]}` },
        { from: 'opus', to: 'haiku', saved: 66, source: 'user', reason: 'simple/short request', text: `fix the typo ${CANARIES[1]}` },
      ],
      examplesUnroutable: [{ from: 'opus', to: 'haiku', saved: 0, source: 'user', reason: 'simple/short request', text: CANARIES[0] }],
    }],
    note: { deep: [{ prompt: CANARIES[1], kept: 'yes' }] },
  };
}
function withoutPromptKeys(v) {
  if (Array.isArray(v)) return v.map(withoutPromptKeys);
  if (v && typeof v === 'object') {
    const o = {};
    for (const k of Object.keys(v)) if (!['text', 'prompt', 'snippet'].includes(k)) o[k] = withoutPromptKeys(v[k]);
    return o;
  }
  return v;
}
function plant(report, mode) {
  fs.mkdirSync(P.CHEAPER_DIR, { recursive: true });
  fs.writeFileSync(PEEK(), JSON.stringify(report), { mode });
  fs.chmodSync(PEEK(), mode);
}

test('the instrument: the live scan sees the canary prompts, so a clean file is not an empty scan', () => {
  claudeFixture();
  const rep = scan({ only: 'claude-code' });
  const h = rep.harnesses.find((x) => x.key === 'claude-code');
  assert.ok(h && h.examples.length >= 2, `expected two example rows, got ${h && h.examples.length}`);
  const seen = h.examples.map((e) => e.text).join(' ');
  for (const c of CANARIES) assert.ok(seen.includes(c), `the live report does not carry ${c}: this test could not fail`);
});

test('a refresh leaves no prompt word in peek.json, and the example rows keep everything else', () => {
  claudeFixture();
  fs.rmSync(PEEK(), { force: true });
  launch.refreshPeek();
  assert.ok(fs.existsSync(PEEK()), 'refreshPeek wrote nothing (the scan may have failed)');
  assert.deepStrictEqual(holdsCanary(fs.readFileSync(PEEK())), [], 'prompt text reached peek.json');
  const j = JSON.parse(fs.readFileSync(PEEK(), 'utf8'));
  const h = j.harnesses.find((x) => x.key === 'claude-code');
  assert.ok(h.examples.length >= 2, 'the examples are gone altogether: only the prompt text should be');
  for (const e of h.examples) {
    assert.ok(!('text' in e), 'an example still has a text key');
    assert.ok(typeof e.saved === 'number' && e.from && e.to && e.source && e.reason, `an example lost a field: ${JSON.stringify(Object.keys(e))}`);
  }
  assert.ok(j.totals && j.totals.calls >= 2, 'totals were lost');
});

test('nothing under ~/.cheaper holds a prompt word after a refresh (every file, gzip members included)', () => {
  claudeFixture();
  launch.refreshPeek();
  const seen = walk(P.CHEAPER_DIR);
  assert.ok(seen.length >= 1 && seen.some((s) => s.file === PEEK()), 'the walk did not reach peek.json');
  const bad = seen.filter((s) => s.hits.length);
  assert.deepStrictEqual(bad.map((s) => path.relative(P.CHEAPER_DIR, s.file)), [], 'prompt text found on disk');
});

test('forDisk drops the keys at any depth, keeps every other value, and never mutates its input', () => {
  const input = {
    a: 0, b: '', c: null, d: [1, 'x', { text: 'gone', keep: false }],
    harnesses: [{ examples: [{ saved: 1, text: 'gone', snippet: 'gone' }], prompt: 'gone' }],
    nested: { deeper: { text: 'gone', n: 5 } },
  };
  const before = JSON.stringify(input);
  const out = persist.forDisk(input);
  assert.strictEqual(JSON.stringify(input), before, 'the live report was mutated: the terminal view prints from it afterwards');
  assert.ok(!JSON.stringify(out).includes('gone'), JSON.stringify(out));
  assert.deepStrictEqual(out, {
    a: 0, b: '', c: null, d: [1, 'x', { keep: false }],
    harnesses: [{ examples: [{ saved: 1 }] }],
    nested: { deeper: { n: 5 } },
  });
});

test('maintenance strips a file an older build wrote: counts only, content kept, mode 0600', async () => {
  plant(oldReport(), 0o644);
  const r = maintenance.runDue({ dir: P.CHEAPER_DIR, logs: [], env: { CHEAPER_AUTO_COMPACT: '0' } });
  await r.done;
  assert.deepStrictEqual({ state: r.peek.state, removed: r.peek.removed }, { state: 'scrubbed', removed: 4 });
  assert.deepStrictEqual(holdsCanary(fs.readFileSync(PEEK())), []);
  assert.deepStrictEqual(JSON.parse(fs.readFileSync(PEEK(), 'utf8')), withoutPromptKeys(oldReport()));
  if (process.platform !== 'win32') assert.strictEqual(fs.statSync(PEEK()).mode & 0o777, 0o600);
});

test('a clean file is left alone (not even rewritten), a missing one is not an error', async () => {
  plant(withoutPromptKeys(oldReport()), 0o600);
  const t = new Date(Date.now() - 3600 * 1000);
  fs.utimesSync(PEEK(), t, t);
  const m0 = fs.statSync(PEEK()).mtimeMs;
  const r = maintenance.runDue({ dir: P.CHEAPER_DIR, logs: [], env: { CHEAPER_AUTO_COMPACT: '0' } });
  await r.done;
  assert.strictEqual(r.peek.state, 'clean');
  assert.strictEqual(fs.statSync(PEEK()).mtimeMs, m0, 'a clean file was rewritten');
  fs.rmSync(PEEK(), { force: true });
  const r2 = maintenance.runDue({ dir: P.CHEAPER_DIR, logs: [], env: { CHEAPER_AUTO_COMPACT: '0' } });
  await r2.done;
  assert.strictEqual(r2.peek.state, 'absent');
});

test('a corrupt file is deleted (it cannot be proved clean), unless it is fresh enough to be a writer mid-way', async () => {
  fs.mkdirSync(P.CHEAPER_DIR, { recursive: true });
  fs.writeFileSync(PEEK(), `{"harnesses":[{"examples":[{"text":"${CANARIES[0]}`);
  const fresh = persist.scrubFile(PEEK());
  assert.strictEqual(fresh.state, 'busy');
  assert.ok(fs.existsSync(PEEK()), 'a file written a moment ago was deleted');
  const old = new Date(Date.now() - 10 * 60 * 1000);
  fs.utimesSync(PEEK(), old, old);
  assert.strictEqual(persist.scrubFile(PEEK()).state, 'deleted');
  assert.ok(!fs.existsSync(PEEK()));
});

test('doctor names the count, never the content, and turns ok once the file is stripped', async () => {
  const opts = { dir: P.CHEAPER_DIR, report: async () => ({ items: [] }), probeHealth: async () => null, isOurGateway: () => false, logs: [], env: {} };
  const byId = (rep, id) => rep.checks.find((k) => k.id === id);
  plant(oldReport(), 0o600);
  const bad = await doctor.collect(opts);
  const w = byId(bad, 'peek.prompt');
  assert.ok(w && w.level === 'warn', JSON.stringify(w));
  assert.match(w.title, /\b4\b/);
  assert.match(w.fix, /cheaper maintenance --run/);
  assert.deepStrictEqual(holdsCanary(Buffer.from(JSON.stringify(bad))), [], 'the doctor report repeated prompt text');
  assert.strictEqual(persist.scrubFile(PEEK()).state, 'scrubbed');
  assert.strictEqual(byId(await doctor.collect(opts), 'peek.prompt').level, 'ok');
  fs.rmSync(PEEK(), { force: true });
  assert.strictEqual(byId(await doctor.collect(opts), 'peek.prompt'), undefined, 'no file, no verdict');
});

// ---- uninstall -----------------------------------------------------------------------------
// uninstall() deregisters the real login item through launchctl unless autostart is stubbed, and the label
// is global to the user, not to HOME. So both are replaced for these tests, and the first one fails if the
// stubs were not in force.
function stubSideEffects() {
  const saved = { is: autostart.isRegisteredOnDisk, dis: autostart.disable, clr: account.clearCredentialSync };
  autostart.isRegisteredOnDisk = () => false;
  autostart.disable = () => { throw new Error('the test must never deregister a login item'); };
  account.clearCredentialSync = () => {};
  return () => { autostart.isRegisteredOnDisk = saved.is; autostart.disable = saved.dis; account.clearCredentialSync = saved.clr; };
}

test('uninstall of the gateway removes peek.json, and the row says so', () => {
  const restore = stubSideEffects();
  try {
    plant(oldReport(), 0o600);
    const rows = U.uninstall({ components: ['gateway'] });
    assert.strictEqual(rows.length, 1);
    assert.ok(rows[0].ok, rows[0].msg);
    assert.match(rows[0].msg, /removed peek\.json/);
    assert.ok(!fs.existsSync(PEEK()), 'peek.json survived the uninstall');
    const none = U.uninstall({ components: ['gateway'] });
    assert.ok(!/peek\.json/.test(none[0].msg), 'the row names a file that was not there');
  } finally { restore(); }
});

test('--purge removes the whole folder, peek.json included, and says so', () => {
  const restore = stubSideEffects();
  try {
    plant(oldReport(), 0o600);
    assert.strictEqual(path.dirname(PEEK()), P.CHEAPER_DIR, 'peek.json is not under the folder --purge deletes');
    fs.writeFileSync(path.join(P.CHEAPER_DIR, 'other.txt'), 'x');
    const rows = U.uninstall({ components: ['gateway'], purge: true });
    const purge = rows.find((r) => r.key === 'purge');
    assert.ok(purge && purge.ok, JSON.stringify(rows));
    assert.ok(!fs.existsSync(P.CHEAPER_DIR), '~/.cheaper survived --purge');
  } finally { restore(); }
});
