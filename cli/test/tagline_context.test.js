'use strict';
// G14: the end-of-chat harness-name clause. It must be OFF by default (the bytes of the line are
// exactly what they were), and when the owner turns it on it must be one ASCII sentence with no
// dollar sign, placed BEFORE the "See logs" link so the line still ends with it, only on a line
// that already prints, and acceptable to the hooks' acceptTagline() grammar.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const httpMod = require('http');

const SANDBOX = fs.mkdtempSync(path.join(os.tmpdir(), 'tagline-context-home-'));
process.env.HOME = SANDBOX;
process.env.USERPROFILE = SANDBOX;

const TAG = path.join(__dirname, '..', 'src', 'peek', 'tagline.js');
const MODS = ['fsutil', 'adapters', 'scan', 'ledger', 'tagline'];
function freshTagline() {
  for (const m of MODS) delete require.cache[require.resolve('../src/peek/' + m)];
  return require(TAG);
}

function chatLines() {
  return [
    { type: 'user', message: { role: 'user', content: 'rename foo' }, timestamp: '2026-01-01T00:00:00Z' },
    { type: 'assistant', isSidechain: false, message: { id: 't1', role: 'assistant', model: 'claude-opus-4',
      content: [{ type: 'text', text: 'ok' }], usage: { input_tokens: 1e6, output_tokens: 1e6 } }, timestamp: '2026-01-01T00:00:01Z' },
    { type: 'assistant', isSidechain: true, message: { id: 't2', role: 'assistant', model: 'claude-haiku-4-5',
      content: [{ type: 'text', text: 'ok' }], usage: { input_tokens: 1e6, output_tokens: 1e6 } }, timestamp: '2026-01-01T00:00:02Z' },
  ];
}
const summary = () => ({
  catalog: { priced: true, as_of: '2026-08-06', age_days: 1 }, total: 2, baseline_model: 'claude-opus-5', top_model: 'claude-opus-5',
  by_tier: { opus: { count: 1, in_tokens: 1e6, out_tokens: 5e5 }, haiku: { count: 1, in_tokens: 4e5, out_tokens: 1e5 } },
  dollars: { saved: 2, spent: 5, gross: 2, extra: 0, billed_top: 7, savings_pct: 28.6 },
  counts: { models_changed: 1, models_upcharged: 0, examined: 2, priced: 2, unpriced_total: 0, truncated: false },
  tokens: { downgraded: 500000 }, downgraded_by_model: { 'claude-haiku-4-5': 1 }, upcharged_by_model: {},
});
function fakeGateway(body) {
  return new Promise((resolve) => {
    const srv = httpMod.createServer((req, res) => { res.writeHead(200, { 'content-type': 'application/json' }); res.end(JSON.stringify(body)); });
    srv.listen(0, '127.0.0.1', () => resolve(srv));
  });
}

function freePort() {
  return new Promise((resolve) => {
    const srv = httpMod.createServer(() => {});
    srv.listen(0, '127.0.0.1', () => { const p = srv.address().port; srv.close(() => resolve(p)); });
  });
}

async function runTagline(env, withChat = true, withGateway = true) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tagline-context-'));
  const proj = path.join(dir, '.claude', 'projects', 'demo');
  fs.mkdirSync(proj, { recursive: true });
  const file = path.join(proj, 'sesC.jsonl');
  fs.writeFileSync(file, (withChat ? chatLines() : []).map((l) => JSON.stringify(l)).join('\n') + '\n');
  const srv = withGateway ? await fakeGateway(summary()) : null;
  const deadPort = withGateway ? null : await freePort();
  const keys = ['CHEAPER_PEEK_HOME', 'CHEAPER_LEDGER_FILE', 'CHEAPER_PORT', 'CHEAPER_TOKEN_FILE', 'CHEAPER_DASHBOARD_URL', 'CHEAPER_QUIET', 'CHEAPER_TAGLINE_CONTEXT'];
  const prev = {}; for (const k of keys) prev[k] = process.env[k];
  process.env.CHEAPER_PEEK_HOME = dir;
  process.env.CHEAPER_LEDGER_FILE = path.join(dir, 'lifetime.json');
  process.env.CHEAPER_PORT = String(srv ? srv.address().port : deadPort);
  process.env.CHEAPER_TOKEN_FILE = path.join(dir, 'no-such.token');
  delete process.env.CHEAPER_DASHBOARD_URL; delete process.env.CHEAPER_QUIET; delete process.env.CHEAPER_TAGLINE_CONTEXT;
  for (const [k, v] of Object.entries(env || {})) { if (v === undefined) delete process.env[k]; else process.env[k] = v; }
  const out = []; const oLog = console.log; const oErr = console.error;
  console.log = (s) => out.push(String(s)); console.error = () => {};
  try {
    const tag = freshTagline();
    await tag.run({ transcript: file, json: true });
    return { json: JSON.parse(out[out.length - 1]), port: process.env.CHEAPER_PORT };
  } finally {
    console.log = oLog; console.error = oErr;
    if (srv) await new Promise((r) => srv.close(r));
    for (const k of keys) { if (prev[k] === undefined) delete process.env[k]; else process.env[k] = prev[k]; }
    fs.rmSync(dir, { recursive: true, force: true });
    for (const m of MODS) delete require.cache[require.resolve('../src/peek/' + m)];
  }
}

test('the clause is off by default, so the line is byte-identical to before', async () => {
  const tag = freshTagline();
  assert.strictEqual(tag.CONTEXT_DEFAULT, false);
  const a = await runTagline({});
  const b = await runTagline({ CHEAPER_TAGLINE_CONTEXT: 'off' });
  assert.ok(a.json.full.length > 0, 'the line prints');
  assert.strictEqual(a.json.full.replace(/:\d+\//, ':PORT/'), b.json.full.replace(/:\d+\//, ':PORT/'));
  assert.ok(!/Harness:/.test(a.json.full), a.json.full);
});

test('turned on, it adds one sentence BEFORE the link, so the line still ends with the link', async () => {
  const off = await runTagline({});
  const on = await runTagline({ CHEAPER_TAGLINE_CONTEXT: 'on' });
  assert.ok(on.json.full.includes(' Harness: Claude Code. See logs: http://localhost:'), on.json.full);
  assert.match(on.json.full, / See logs: http:\/\/localhost:\d+\/dashboard$/);
  // removing the clause gives back the off line exactly
  assert.strictEqual(on.json.full.replace(' Harness: Claude Code.', '').replace(/:\d+\//, ':PORT/'), off.json.full.replace(/:\d+\//, ':PORT/'));
  assert.strictEqual(on.json.line, off.json.line, 'the per-chat line is untouched');
  assert.ok(on.json.full.startsWith('Cheaper.app'), 'the brand token stays first');
});

test('the clause satisfies the hooks\' grammar: ASCII, one line, no dollar sign, every dollar a full amount', async () => {
  const on = await runTagline({ CHEAPER_TAGLINE_CONTEXT: 'on' });
  const s = on.json.full;
  assert.ok(!/\n/.test(s));
  const clause = ' Harness: Claude Code.';
  assert.ok(/^[\x20-\x7e]+$/.test(clause) && !clause.includes('$'));
  const AMOUNT = /\$\d{1,3}(?:,\d{3})*(?:\.\d{2})?(?![\d.,])/g; // the hooks' own amount grammar
  assert.strictEqual((s.match(/\$/g) || []).length, (s.match(AMOUNT) || []).length, s);
  assert.ok(/Cheaper\.app/.test(s));
});

test('an empty chat stays empty even with the clause on', async () => {
  // No chat and no gateway: nothing to say, so the clause adds nothing to an empty line.
  const on = await runTagline({ CHEAPER_TAGLINE_CONTEXT: 'on' }, false, false);
  assert.strictEqual(on.json.full, '', JSON.stringify(on.json.full));
});

test('contextClause names every registered harness by the registry label and refuses anything unsafe', () => {
  const tag = freshTagline();
  const on = { CHEAPER_TAGLINE_CONTEXT: 'on' };
  assert.strictEqual(tag.contextClause({ only: 'codex' }, on), ' Harness: Codex.');
  assert.strictEqual(tag.contextClause({ only: 'pi' }, on), ' Harness: PI.dev.');
  assert.strictEqual(tag.contextClause({ only: 'cursor' }, on), ' Harness: Cursor.');
  assert.strictEqual(tag.contextClause({}, on), ' Harness: Claude Code.');
  assert.strictEqual(tag.contextClause({ only: 'codex' }, {}), '');
  assert.strictEqual(tag.contextClause({ only: 'codex' }, { CHEAPER_TAGLINE_CONTEXT: 'off' }), '');
  assert.strictEqual(tag.contextClause({ only: 'pay $5' }, on), '', 'a dollar sign is refused');
  assert.strictEqual(tag.contextClause({ only: 'caf\u00e9' }, on), '', 'non-ASCII is refused');
});
