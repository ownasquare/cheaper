'use strict';
// The Grok CLI's OWN cost figure, carried as a labelled, separate number (run with: node --test).
//
// WHY THIS EXISTS. Grok Build serves its models under ids such as `grok-4.7-build`. The
// catalogue has no such id and xAI publishes no price for it, so peek could not price those
// rows and (correctly) withheld every dollar. The CLI, however, writes its own per-row cost
// (`costUsdTicks`, 1 USD = 1e10 ticks) into usage.json. That is a MEASURED number from the
// vendor's own client. These tests pin how it is carried:
//
//   - it is a SEPARATE figure (`reportedCostUsd`), never added to `dollarsActual`, never
//     allowed to make an unpriced row look priced, never allowed to change a saving;
//   - it is read from the ROW only (turn- and session-level costUsdTicks are roll-ups);
//   - an absent, zero, negative, non-numeric or incomplete value is "not reported" (null),
//     never $0.00;
//   - the renderer prints it on its own labelled line, even when the catalogue dollars are
//     withheld, and prints NOTHING for a payload that does not carry it.
//
// Fixtures are synthetic and written into a temp GROK_HOME at runtime; the shared fixtures
// under test/fixtures/harness-adapters are not touched.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

// Isolate from the developer's machine BEFORE any peek module loads (fsutil reads
// CHEAPER_PEEK_HOME at require time).
const HOME = fs.mkdtempSync(path.join(os.tmpdir(), 'peek-grok-cost-home-'));
const GROK = fs.mkdtempSync(path.join(os.tmpdir(), 'peek-grok-cost-grok-'));
for (const k of ['CODEX_HOME', 'CLAUDE_CONFIG_DIR', 'COPILOT_HOME']) delete process.env[k];
process.env.HOME = HOME;
process.env.USERPROFILE = HOME;
process.env.CHEAPER_PEEK_HOME = HOME;
process.env.GROK_HOME = GROK;
test.after(() => {
  fs.rmSync(HOME, { recursive: true, force: true });
  fs.rmSync(GROK, { recursive: true, force: true });
});

const { HARNESSES, collectHarness } = require('../src/peek/adapters');
const { scan } = require('../src/peek/scan');
const { render } = require('../src/peek/render');
const grokDef = HARNESSES.find((h) => h.key === 'grok');

const ANSI = /\x1b\[[0-9;]*m/g;
const plain = (s) => String(s).replace(ANSI, '');
const near = (a, b) => Math.abs(a - b) < 1e-9;

// One modelUsage row. `ticks` omitted => the field is absent.
function row({ inp = 1000, out = 100, cr = 0, calls = 1, ticks, incomplete } = {}) {
  const r = { inputTokens: inp, outputTokens: out, cachedReadTokens: cr, cacheCreationTokens: 0,
              reasoningTokens: 0, totalTokens: inp + out, modelCalls: calls };
  if (ticks !== undefined) r.costUsdTicks = ticks;
  if (incomplete !== undefined) r.usageIsIncomplete = incomplete;
  return r;
}

// Replace the temp Grok home with exactly these sessions: [{ id, turns:[{ at, usage:{model:row},
// turnTicks?, sessionTicks? }] }].
function writeHome(sessions) {
  fs.rmSync(path.join(GROK, 'sessions'), { recursive: true, force: true });
  for (const s of sessions) {
    const dir = path.join(GROK, 'sessions', '%2Ftmp%2Fexample', s.id);
    fs.mkdirSync(dir, { recursive: true });
    const turns = s.turns.map((t, i) => {
      const o = { turnNumber: i + 1, endedAt: t.at || '2026-12-15T10:01:00Z',
                  primaryModelId: Object.keys(t.usage)[0], modelUsage: t.usage };
      if (t.turnTicks !== undefined) o.costUsdTicks = t.turnTicks;     // a ROLL-UP of the rows
      return o;
    });
    const u = { sessionId: s.id, session: { modelUsage: {} }, turns };
    if (s.sessionTicks !== undefined) u.session.costUsdTicks = s.sessionTicks; // a ROLL-UP too
    fs.writeFileSync(path.join(dir, 'usage.json'), JSON.stringify(u));
  }
}

const TICKS = 1e10; // 1 USD

// ---- the collector ---------------------------------------------------------

test('collector: a row\'s costUsdTicks becomes reportedCostUsd at 1e10 ticks per dollar', () => {
  writeHome([{ id: 's1', turns: [{ usage: { 'grok-4.7-build': row({ ticks: 15080000 }) } }] }]);
  const [r] = collectHarness(grokDef, {}).records;
  // 15,080,000 ticks is the real figure xAI returned for one call (== $0.001508).
  assert.ok(near(r.reportedCostUsd, 0.001508), String(r.reportedCostUsd));
});

test('collector: only the ROW is read; turn- and session-level costUsdTicks are roll-ups and ignored', () => {
  writeHome([{
    id: 's1', sessionTicks: 35 * TICKS,
    turns: [
      { turnTicks: 20 * TICKS, usage: { 'grok-4.7-build': row({ ticks: 2 * TICKS }) } },
      { turnTicks: 15 * TICKS, usage: { 'grok-4.7-build': row({ ticks: 0.5 * TICKS }), 'grok-4.7': row({ ticks: 1 * TICKS }) } },
    ],
  }]);
  const recs = collectHarness(grokDef, {}).records;
  assert.equal(recs.length, 3);
  const sum = recs.reduce((a, x) => a + x.reportedCostUsd, 0);
  assert.ok(near(sum, 3.5), `a roll-up was read too: ${sum}`);
});

test('collector: absent, zero, negative and non-numeric costs are NOT REPORTED (null), never $0.00', () => {
  const bad = [undefined, 0, -1, -1e9, NaN, Infinity, '15080000', '1e9', true, false, null, {}, [5e9]];
  for (const ticks of bad) {
    const usage = { 'grok-4.7-build': row() };
    if (ticks !== undefined) usage['grok-4.7-build'].costUsdTicks = ticks;
    writeHome([{ id: 's1', turns: [{ usage }] }]);
    const [r] = collectHarness(grokDef, {}).records;
    assert.strictEqual(r.reportedCostUsd, null, `ticks=${JSON.stringify(ticks)} became ${r.reportedCostUsd}`);
  }
});

test('collector: a row flagged usageIsIncomplete reports no cost', () => {
  writeHome([{ id: 's1', turns: [{ usage: {
    'grok-4.7-build': row({ ticks: 2 * TICKS, incomplete: true }),
    'grok-4.7': row({ ticks: 1 * TICKS, incomplete: false }) } }] }]);
  const byModel = Object.fromEntries(collectHarness(grokDef, {}).records.map((r) => [r.model, r.reportedCostUsd]));
  assert.strictEqual(byModel['grok-4.7-build'], null);
  assert.ok(near(byModel['grok-4.7'], 1));
});

test('collector: the token fields are exactly what they were (the cost is purely additive)', () => {
  writeHome([{ id: 's1', turns: [{ usage: { 'grok-4.7-build': row({ inp: 1200, out: 300, cr: 1000, ticks: 2 * TICKS }) } }] }]);
  const [r] = collectHarness(grokDef, {}).records;
  assert.equal(r.inTokens, 1200); assert.equal(r.outTokens, 300);
  assert.equal(r.cacheRead, 1000); assert.equal(r.inFresh, 200);
  assert.equal(r.estimated, false);
});

// ---- scan(): a separate accumulator, every catalogue figure unchanged -------

const MIXED = (withTicks) => [{ id: 's1', turns: [
  { usage: {
    'grok-4.7-build': row({ inp: 900000, out: 90000, cr: 400000, ticks: withTicks ? 3 * TICKS : undefined }),
    // a catalogued model, small, so the unpriced share stays well over 20% of tokens
    'grok-4.7': row({ inp: 5000, out: 500, ticks: withTicks ? 0.01 * TICKS : undefined }) } },
  { usage: { 'grok-4.7-build': row({ inp: 800000, out: 70000, ticks: withTicks ? 2 * TICKS : undefined }) } },
] }];

test('scan: every catalogue-derived figure is IDENTICAL with and without the CLI cost', () => {
  writeHome(MIXED(false));
  const without = scan({ only: 'grok' });
  writeHome(MIXED(true));
  const withCost = scan({ only: 'grok' });
  const strip = (o) => {
    const c = JSON.parse(JSON.stringify(o));
    for (const k of Object.keys(c)) if (/^reportedCost/.test(k)) delete c[k];
    return c;
  };
  assert.deepStrictEqual(strip(withCost.harnesses[0]), strip(without.harnesses[0]));
  assert.deepStrictEqual(strip(withCost.totals), strip(without.totals));
  // guard the guard: the catalogue side really did something (a priced row exists)...
  assert.ok(without.harnesses[0].dollarsActual > 0, 'a catalogued grok-4.7 row should price');
  // ...and the CLI-cost side really did something.
  assert.ok(withCost.harnesses[0].reportedCostUsd > 0);
});

test('scan: the CLI cost is its own accumulator, with calls and tokens, and never joins dollarsActual', () => {
  writeHome(MIXED(true));
  const h = scan({ only: 'grok' }).harnesses[0];
  assert.ok(near(h.reportedCostUsd, 3 + 0.01 + 2), String(h.reportedCostUsd));
  assert.equal(h.reportedCostCalls, 3);
  assert.equal(h.reportedCostTokens, (900000 + 90000) + (5000 + 500) + (800000 + 70000));
  // dollarsActual is the catalogue price of the ONE priceable row: nowhere near $5.01.
  assert.ok(h.dollarsActual < 0.1, `dollarsActual absorbed the reported cost: ${h.dollarsActual}`);
});

test('scan: -build rows stay UNPRICED even though the CLI reported a cost for them', () => {
  writeHome(MIXED(true));
  const h = scan({ only: 'grok' }).harnesses[0];
  assert.equal(h.calls, 3);
  assert.equal(h.unpriced, 2, 'the two grok-4.7-build rows have no catalogue price');
});

test('scan: totals carry the sum, and a harness with no reported cost adds nothing', () => {
  writeHome(MIXED(true));
  const rep = scan({});
  assert.ok(near(rep.totals.reportedCostUsd, 5.01));
  assert.equal(rep.totals.reportedCostCalls, 3);
  writeHome(MIXED(false));
  const none = scan({});
  assert.equal(none.totals.reportedCostCalls, 0);
  assert.equal(none.totals.reportedCostUsd, 0);
});

// ---- render ----------------------------------------------------------------

test('render: the CLI cost prints on its own labelled line even while catalogue dollars are WITHHELD', () => {
  writeHome(MIXED(true));
  const out = plain(render(scan({ only: 'grok' })));
  const spent = out.split('\n').find((l) => /Spent on record/.test(l));
  assert.match(spent, /withheld/, 'the catalogue dollars must stay withheld');
  const line = out.split('\n').find((l) => /Reported · Grok/.test(l));
  assert.ok(line, `no reported line in:\n${out}`);
  assert.match(line, /\$5\.01/);
  assert.match(line, /3 of 3 calls/);
  assert.match(line, /not a catalogue price/);
  assert.doesNotMatch(line, /\b(paid|pay|spent)\b/i, 'it is the harness figure, not a claim about what was paid');
});

test('render: a payload without the fields prints NO reported line (old builds, desktop payloads)', () => {
  writeHome(MIXED(true));
  const rep = JSON.parse(JSON.stringify(scan({ only: 'grok' })));
  for (const o of [rep.totals, ...rep.harnesses]) for (const k of Object.keys(o)) if (/^reportedCost/.test(k)) delete o[k];
  assert.doesNotMatch(plain(render(rep)), /Reported ·/);
});

test('render: zero reported calls prints NO reported line, never $0.00', () => {
  writeHome(MIXED(false));
  const out = plain(render(scan({ only: 'grok' })));
  assert.doesNotMatch(out, /Reported ·/);
});
