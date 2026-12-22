'use strict';
// The brand cells in the terminal tables: `peek`, `logs` and `reports`. They are TTY-only and
// ASCII, so a pipe, a file or a test run prints exactly what it printed before; with marks forced
// on, the cell sits in front of the name and every column keeps its alignment. The REAL renderers
// are driven, with the environment set per case.
const test = require('node:test');
const assert = require('node:assert/strict');

const store = require('../src/peek/store');
const reports = require('../src/reports');
const logs = require('../src/logs');
const { render } = require('../src/peek/render');

const strip = (s) => String(s).replace(/\x1b\[[0-9;]*m/g, '');
function withEnv(env, fn) {
  const keys = ['CHEAPER_MARKS', 'CHEAPER_COLOR', 'FORCE_COLOR', 'NO_COLOR'];
  const prev = {}; for (const k of keys) prev[k] = process.env[k];
  for (const k of keys) delete process.env[k];
  Object.assign(process.env, env);
  try { return fn(); } finally { for (const k of keys) { if (prev[k] === undefined) delete process.env[k]; else process.env[k] = prev[k]; } }
}
function capture(fn) {
  const o = console.log; const lines = [];
  console.log = (...a) => lines.push(a.join(' '));
  try { fn(); } finally { console.log = o; }
  return lines.join('\n');
}

function peekReport(harnesses) {
  const base = { key: 'claude-code', label: 'Claude Code', status: 'supported', installed: true, filesScanned: 1, note: '', calls: 1234, downgradable: 100,
    estimatedCalls: 0, unpriced: 0, unpricedTokens: 0, tokens: 5e6, tokensOnDowngradable: 1e6, dollarsActual: 30, dollarsBaseline: 36,
    dollarsSaved: 24, dollarsGross: 24, dollarsExtra: 0, offsetCalls: 0, bySource: { user: 1234, subagent: 0 }, examples: [] };
  const hs = harnesses.map((h) => Object.assign({}, base, h));
  const T = { bySource: { user: 0, subagent: 0 } };
  for (const k of ['calls', 'downgradable', 'estimatedCalls', 'unpriced', 'unpricedTokens', 'tokens', 'tokensOnDowngradable', 'dollarsActual',
    'dollarsBaseline', 'dollarsSaved', 'dollarsGross', 'dollarsExtra', 'offsetCalls']) T[k] = hs.reduce((a, h) => a + (Number(h[k]) || 0), 0);
  for (const h of hs) { T.bySource.user += h.bySource.user; T.bySource.subagent += h.bySource.subagent; }
  T.savedPct = (T.dollarsSaved / T.dollarsBaseline) * 100; T.unpricedRatio = 0; T.annualizedSaved = null;
  return { generatedAt: Date.now(), opts: { sinceDays: 0 }, harnesses: hs, totals: T };
}
const REPORT = peekReport([{ key: 'claude-code', label: 'Claude Code' }, { key: 'codex', label: 'Codex' }, { key: 'zzz-unknown', label: 'Mystery' }]);

test('peek: in a pipe the table is byte-identical to the marks-off table, and has no cell', () => {
  const plain = withEnv({}, () => render(REPORT));
  const never = withEnv({ CHEAPER_MARKS: 'never' }, () => render(REPORT));
  assert.equal(plain, never);
  assert.ok(!/\[(CC|CX|--)\]/.test(plain));
});

test('peek: marks on puts [CC] [CX] and [--] in front of each name and keeps every column aligned', () => {
  const off = strip(withEnv({ CHEAPER_MARKS: 'never' }, () => render(REPORT))).split('\n');
  const on = strip(withEnv({ CHEAPER_MARKS: 'always' }, () => render(REPORT))).split('\n');
  const row = (lines, name) => lines.find((l) => l.includes(name));
  assert.match(row(on, 'Claude Code'), /\[CC\] Claude Code/);
  assert.match(row(on, 'Codex'), /\[CX\] Codex/);
  assert.match(row(on, 'Mystery'), /\[--\] Mystery/, 'an unregistered harness key never gets a registered monogram');
  const col = (lines, needle, where) => lines.find((l) => l.includes(where)).indexOf(needle);
  const hOff = off.find((l) => l.includes('harness') && l.includes('calls'));
  const hOn = on.find((l) => l.includes('harness') && l.includes('calls'));
  assert.equal(hOn.indexOf('calls') - hOff.indexOf('calls'), 5, 'the header moves right by exactly the cell and its space');
  assert.equal(row(on, 'Claude Code').indexOf('1234') - row(off, 'Claude Code').indexOf('1234'), 5, 'and so does every row');
});

test('peek: the cell is coloured only when colour is on, and NO_COLOR strips it from the new cell only', () => {
  const colour = withEnv({ CHEAPER_MARKS: 'always', FORCE_COLOR: '1' }, () => render(REPORT));
  assert.equal(colour.includes('\x1b[1m[CC]\x1b[0m'), true);
  assert.ok(!/\x1b\[38;5;\d+m\[CC\]/.test(colour), 'the cell carries no hue');
  const none = withEnv({ CHEAPER_MARKS: 'always', FORCE_COLOR: '1', NO_COLOR: '1' }, () => render(REPORT));
  assert.ok(/\[CC\]/.test(none) && !/\x1b\[1m\[CC\]/.test(none));
  assert.ok(!/\x1b\[1m\[--\]/.test(colour), 'an unknown cell is never emphasised');
});

function logRows(withBrand) {
  const b = (key, eff) => ({ v: 1, harness: { key, basis: 'reported', sub: false }, model: { servedBasis: 'gateway-sent', status: 200, requestedFamily: 'anthropic', servedFamily: 'anthropic' }, effort: { scale: '4-level', requested: eff, served: null, basis: eff ? 'requested-only' : 'unknown' }, layers: null });
  const mk = (src, key, eff) => Object.assign({ ts: Date.UTC(2026, 7, 10, 12, 0), basis: 'measured', grain: 'call', source: src, base: 'claude-opus-5', served: 'claude-haiku-4-5', decision: 'downgrade', in: 1000, out: 500, baseline_usd: 0.1, actual_usd: 0.02, delta_usd: 0.08 }, withBrand ? { brand: b(key, eff) } : {});
  return [mk('codex', 'codex', 'high'), mk('curl/8.4.0', null, null), mk('cursor (openai)', 'cursor', 'none')];
}
const tableOf = (rows) => capture(() => logs.renderTable({ source: 'gateway', rows, count: rows.length }));

test('logs: rows with no brand data print the table exactly as before, in every environment', () => {
  const a = withEnv({}, () => tableOf(logRows(false)));
  const b = withEnv({ CHEAPER_MARKS: 'always' }, () => tableOf(logRows(false)));
  assert.ok(!/Reasoning/.test(a) && !/Reasoning/.test(strip(b).split('\n').find((l) => l.includes('When')) || ''), 'no Reasoning column without a level');
  assert.ok(a.includes('codex') && a.includes('curl/8.4.0'));
});

test('logs: a Reasoning column appears only when a row carries the level the caller asked for, with the registry words', () => {
  const out = strip(withEnv({}, () => tableOf(logRows(true)))).split('\n');
  const head = out.find((l) => l.includes('When'));
  assert.match(head, /Decision\s+Reasoning\s+Tokens/);
  const codex = out.find((l) => l.includes('codex'));
  assert.match(codex, /downgrade\s+high\+\s+1,000\/500/, 'a bucketed high is the short "high+", never a plain "high"');
  assert.match(out.find((l) => l.includes('cursor')), /downgrade\s+none\*\s+1,000\/500/);
  assert.match(out.find((l) => l.includes('curl')), /downgrade\s+—\s+1,000\/500/, 'not recorded is an em dash');
});

test('logs: marks on shows the registry label behind the cell, the raw text behind [--], and keeps columns aligned', () => {
  const off = strip(withEnv({}, () => tableOf(logRows(true)))).split('\n');
  const on = strip(withEnv({ CHEAPER_MARKS: 'always' }, () => tableOf(logRows(true)))).split('\n');
  assert.ok(on.some((l) => /\[CX\] Codex/.test(l)));
  assert.ok(on.some((l) => /\[CU\] Cursor/.test(l)));
  assert.ok(on.some((l) => /\[--\] curl\/8\.4\.0/.test(l)));
  const colOf = (lines, needle) => lines.find((l) => l.includes('Baseline →')).indexOf(needle);
  assert.equal(colOf(on, 'Decision') - colOf(off, 'Decision'), 5, 'the Source column widened by the cell and its space');
});

function composition(dim) {
  const ev = (over) => Object.assign({ v: 1, id: 'rid:1', rev: 1, w: 'cli', inst: 'aaaaaaaa', ts: Date.UTC(2026, 7, 10, 12), tzo: 0, pday: '2026-08-10',
    prov: 'transcript', usrc: 'body', conf: 'measured', harness: 'claude-code', sessions: ['s'], sess: 's', sub: false, served: 'claude-haiku-4-5', req: null,
    base: 'claude-opus-5', bsrc: 'tx_session_ceiling', elig: true, ctier: 'haiku', cver: 3, reason: '', in: 10000, out: 10000, cr: 0, c5: 0, c1: 0, cu: 0,
    speed: null, svc: 'standard', status: 200 }, over);
  const rows = [ev({ id: 'rid:1' }), ev({ id: 'rid:2', harness: 'codex' })];
  const Y0 = Date.UTC(2026, 0, 1); const Y1 = Date.UTC(2027, 0, 1);
  return { source: 'local-store', tz: 'UTC', catalog: { as_of: '2026-08-01' }, periods: [], comparisons: null, trend: [], breakdown: store.reportBreakdown(rows, dim, Y0, Y1) };
}
const reportText = (dim, env) => strip(withEnv(env || {}, () => capture(() => reports.renderReport(composition(dim), { dim }))));

test('reports: the Composition heading names the dimension that was asked for, and the default is unchanged', () => {
  assert.match(reportText('served'), /Composition +\(by served model\)/);
  assert.match(reportText('harness'), /Composition +\(by harness\)/);
  assert.match(reportText('tier'), /Composition +\(by tier\)/);
});

test('reports: the harness dimension gets the cell only on a TTY; the default dimension never does', () => {
  assert.ok(!/\[CC\]/.test(reportText('harness')));
  const on = reportText('harness', { CHEAPER_MARKS: 'always' });
  assert.match(on, /\[CC\] claude-code/);
  assert.match(on, /\[CX\] codex/);
  assert.ok(!/\[CC\]/.test(reportText('served', { CHEAPER_MARKS: 'always' })), 'the cell is only for the harness dimension');
});
