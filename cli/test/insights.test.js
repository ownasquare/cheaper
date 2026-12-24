'use strict';
// Insights for `cheaper report` (backlog B6, B9) and `cheaper estimate` (B11).
// Dollar assertions are RELATIONAL (against derive.deriveRow / pricing.costOfModel), so a
// catalog refresh cannot break them. Cache rates and counts use literal token numbers.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

process.env.CHEAPER_EVENTS_DIR = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-insights-'));

const ins = require('../src/insights');
const report = require('../src/report');
const estimate = require('../src/estimate');
const { deriveRow } = require('../src/peek/derive');
const pricing = require('../src/peek/pricing');
const store = require('../src/peek/store');

const DAY = '2026-12-10';
const T0 = Date.UTC(2026, 11, 10, 12);
let n = 0;
function row(o) {
  n += 1;
  return Object.assign({ v: 1, id: 'e' + n, rev: 1, conf: 'estimated', ts: T0 + n * 1000, tzo: 0,
    pday: DAY, harness: 'claude-code', sess: 'aaaaaaaa-1', served: 'claude-haiku-4-5',
    base: 'claude-opus-5', elig: true, in: 1000, out: 1000, cr: 0, c5: 0, c1: 0, cu: 0,
    status: 200, svc: 'standard' }, o);
}

// Session A: 6 haiku calls that each WRITE 50k of cache and read none -> churn, hit 0%.
const A = Array.from({ length: 6 }, () => row({ sess: 'aaaaaaaa-1', c5: 50000 }));
// Session B (codex): 4 small opus calls reading 9k from cache, then one huge call -> a jump.
const B = Array.from({ length: 4 }, () => row({ sess: 'bbbbbbbb-2', harness: 'codex',
  served: 'claude-opus-5', elig: false, cr: 9000 }))
  .concat([row({ sess: 'bbbbbbbb-2', harness: 'codex', served: 'claude-opus-5', elig: false,
                 in: 500000, out: 10000 })]);
// An unpriceable call: counted, never ranked.
const U = [row({ sess: 'cccccccc-3', served: 'totally-unknown-model-9' })];
const ROWS = A.concat(B, U);

test('topCalls ranks by deriveRow spend and counts the unpriceable call', () => {
  const t = ins.topCalls(ROWS, -Infinity, Infinity, 3);
  assert.strictEqual(t.unpriced, 1);
  assert.strictEqual(t.ranked, 11);
  assert.strictEqual(t.calls.length, 3);
  const big = B[B.length - 1];
  assert.strictEqual(t.calls[0].spent, deriveRow(big).spent, 'the huge call is first, at its own price');
  assert.strictEqual(t.calls[0].sess, 'bbbbbbbb');
  for (let i = 1; i < t.calls.length; i++) assert.ok(t.calls[i - 1].spent >= t.calls[i].spent);
  assert.ok(!('text' in t.calls[0]) && !('prompt' in t.calls[0]), 'no prompt text is invented');
});

test('costJumps flags the session with a call >= 3x its median, and not the flat one', () => {
  const j = ins.costJumps(ROWS, -Infinity, Infinity);
  assert.strictEqual(j.sessions.length, 1);
  assert.strictEqual(j.sessions[0].sess, 'bbbbbbbb');
  assert.strictEqual(j.sessions[0].jumps, 1);
  assert.strictEqual(j.sessions[0].calls, 5);
  // Control: without the huge call nothing jumps.
  assert.strictEqual(ins.costJumps(A.concat(B.slice(0, 4)), -Infinity, Infinity).sessions.length, 0);
});

test('cache hit rate = read / (read + write + fresh), per harness and per session; churn is flagged', () => {
  const c = ins.cacheStats(ROWS, -Infinity, Infinity);
  const codex = c.harness.find((h) => h.key === 'codex');
  const expected = (4 * 9000) / (4 * 9000 + 0 + (4 * 1000 + 500000));
  assert.ok(Math.abs(codex.hitRate - expected) < 1e-12, `${codex.hitRate} vs ${expected}`);
  const cc = c.harness.find((h) => h.key === 'claude-code');
  assert.strictEqual(cc.hitRate, 0);
  assert.deepStrictEqual(c.churn.map((s) => s.key), ['aaaaaaaa']);
  // Control: session B reads more than it writes and is not churn.
  assert.ok(!c.churn.some((s) => s.key === 'bbbbbbbb'));
  // A group that sent no input at all has no rate (null), never 0%.
  const empty = ins.cacheStats([row({ sess: 'dddddddd', in: 0, out: 5 })], -Infinity, Infinity);
  assert.strictEqual(empty.harness[0].hitRate, null);
});

test('the window is the store\'s own: rows outside [from, to) are not counted', () => {
  const later = row({ ts: T0 + 40 * 86400000, pday: '2027-01-19', sess: 'eeeeeeee', in: 9e6 });
  const t = ins.topCalls(ROWS.concat([later]), T0 - 86400000, T0 + 86400000, 50);
  assert.ok(!t.calls.some((c) => c.sess === 'eeeeeeee'));
});

test('build() carries insights and tips that name what triggered them', () => {
  const state = store.loadState();
  const m = report.build(ROWS, state, { now: T0 + 3600000, tz: 'UTC', args: { period: 'all' } });
  assert.ok(m.insights && m.insights.top.calls.length);
  const tips = m.tips.join('\n');
  assert.match(tips, /estimated from transcripts/);
  assert.match(tips, /^1 call\(s\) used a model with no published rate/m,
    'only the uncatalogued call, not the 6 cache-indeterminate (catalogued) ones');
  assert.match(tips, /rewrote their prompt cache/);
  assert.match(tips, /3x or more/);
  // harness comparison: spend per call is the store's spent / priced calls, per basis.
  const hc = m.insights.harnesses.find((h) => h.harness === 'codex' && h.basis === 'estimated');
  const g = m.breakdowns.harness.find((x) => x.key === 'codex');
  assert.ok(Math.abs(hc.perCall - g.estimated.spent / g.estimated.calls) < 1e-12);
  const out = report.render(m, { width: 80, color: false });
  for (const s of ['Costliest calls', 'Harnesses compared', 'prefix churn', 'Cost jumps', 'Tips']) {
    assert.ok(out.includes(s), `missing "${s}"`);
  }
  for (const w of [60, 80, 120]) {
    const o = report.render(m, { width: w, color: false });
    assert.ok(/^[\x20-\x7e\n]*$/.test(o));
    for (const line of o.split('\n')) assert.ok(line.length <= w, `${w}: ${line}`);
  }
});

test('--weekly selects the last 7 days', () => {
  assert.strictEqual(report.parseArgs(['--weekly']).period, '7d');
  assert.strictEqual(report.parseArgs(['--weekly', '-p', '30d']).period, '30d');
});

test('estimate prices each tier at its route target via costOfModel', () => {
  const e = estimate.estimate(estimate.parseArgs(['--tokens', '400k', '--out', '20k', '--model', 'claude-opus-5']));
  assert.strictEqual(e.tokens.input, 400000);
  assert.strictEqual(e.tokens.output, 20000);
  const toks = { inFresh: 400000, outTok: 20000, cacheRead: 0, cacheCreate5m: 0, cacheCreate1h: 0, cacheCreate: 0 };
  assert.strictEqual(e.asked.cost, pricing.costOfModel('claude-opus-5', toks));
  const fam = e.families.find((f) => f.family === 'anthropic');
  for (const t of fam.tiers) assert.strictEqual(t.cost, pricing.costOfModel(t.model, toks));
  assert.deepStrictEqual(fam.tiers.map((t) => t.model),
    ['haiku', 'sonnet', 'opus'].map((k) => pricing.ROUTE_TARGET_BY_TIER.anthropic[k]));
  const txt = estimate.render(e);
  assert.ok(/^[\x20-\x7e\n]*$/.test(txt));
});

test('estimate: an unknown model is "no published rate", never $0.00; bad input is rejected', () => {
  const e = estimate.estimate(estimate.parseArgs(['--tokens', '1M', '--model', 'totally-unknown-model-9']));
  assert.strictEqual(e.asked.cost, null);
  assert.match(estimate.render(e), /no published rate/);
  assert.ok(!estimate.render(e).includes('$0.00'));
  assert.ok(estimate.parseArgs([]).errors.length, '--tokens is required');
  assert.ok(estimate.parseArgs(['--tokens', 'lots']).errors.length);
  assert.strictEqual(estimate.parseCount('1.2M'), 1200000);
  assert.strictEqual(estimate.parseCount('12,000'), 12000);
  const all = estimate.estimate(estimate.parseArgs(['--tokens', '10k']));
  assert.ok(all.families.length >= 3, 'no --model lists every family');
});
