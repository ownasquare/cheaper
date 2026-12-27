'use strict';
// Spec 009 T075 (FR-098): what the terminal reports print about time, plurals, commands, footnotes and long names.
// Every expected string is worked out by hand from the inputs below, never copied from the output. These tests drive
// the REAL renderers (`logs.renderTable`, `reports.renderReport`, `monitor.render`) and the pure helpers in
// `cli/src/term_words.js`.

const test = require('node:test');
const assert = require('node:assert');

const TW = require('../src/term_words');
const logs = require('../src/logs');
const reports = require('../src/reports');
const monitor = require('../src/monitor');

const strip = (s) => s.replace(/\x1b\[[0-9;]*m/g, '');
function capture(fn) {
  const log = console.log;
  const clear = console.clear;
  const lines = [];
  console.log = (...a) => lines.push(a.join(' '));
  console.clear = () => {};
  try { fn(); } finally { console.log = log; console.clear = clear; }
  return strip(lines.join('\n'));
}

test('term_words: plurals are the right number, and the verb after them follows', () => {
  assert.strictEqual(TW.plainPlurals('2 call(s) did not'), '2 calls did not');
  assert.strictEqual(TW.plainPlurals('1 call(s) did not'), '1 call did not');
  assert.strictEqual(TW.plainPlurals('1 call(s) are not in the price catalog'), '1 call is not in the price catalog');
  assert.strictEqual(TW.plainPlurals('3 call(s) are not'), '3 calls are not');
  assert.strictEqual(TW.plainPlurals('2 of 6 call(s) in this window'), '2 of 6 calls in this window');
  assert.strictEqual(TW.plainPlurals('1 of 1 call(s) in this window'), '1 of 1 call in this window');
  assert.strictEqual(TW.plainPlurals('7 priced call(s) have no rate'), '7 priced calls have no rate');
  assert.strictEqual(TW.plainPlurals('1 priced call(s) have no rate'), '1 priced call has no rate');
  assert.strictEqual(TW.plainPlurals('1,200 call(s)'), '1,200 calls');
  assert.strictEqual(TW.plainPlurals('2 window(s) below'), '2 windows below');
  assert.strictEqual(TW.plainPlurals('nothing to change'), 'nothing to change');
});

test('term_words: a command in backticks leaves its sentence and comes back on its own', () => {
  const a = TW.splitCommands('1 call is not in the price catalog (models: x) — refresh with `cheaper update`. 1 call did not succeed.');
  assert.strictEqual(a.text, '1 call is not in the price catalog (models: x). 1 call did not succeed.');
  assert.deepStrictEqual(a.commands, ['cheaper update']);
  const b = TW.splitCommands('46% of tokens are not in the price catalog, so no dollar figure is claimed. Refresh with `cheaper update`.');
  assert.strictEqual(b.text, '46% of tokens are not in the price catalog, so no dollar figure is claimed.');
  assert.deepStrictEqual(b.commands, ['cheaper update']);
  const c = TW.splitCommands('a `word` stays');
  assert.deepStrictEqual([c.text, c.commands], ['a word stays', []]);
  assert.ok(!/`/.test(a.text + b.text + c.text), 'no backtick is left');
});

test('term_words: a time is written in the zone it names, and a name is whole or ends in an ellipsis', () => {
  const t = Date.UTC(2026, 11, 26, 8, 30);                         // 08:30 UTC is 00:30 in Los Angeles (UTC-8 in December)
  assert.strictEqual(TW.stampIn(t, 'America/Los_Angeles'), '2026-12-26 00:30');
  assert.strictEqual(TW.stampIn(t, 'UTC'), '2026-12-26 08:30');
  assert.strictEqual(TW.stampIn(t, undefined), '2026-12-26 08:30', 'no zone named: UTC, as these tables always printed');
  assert.strictEqual(TW.stampIn(NaN, 'UTC'), '—');
  assert.strictEqual(TW.zoneNote('Europe/Paris', true), "time zone Europe/Paris (this computer's)");
  assert.strictEqual(TW.zoneNote('Europe/Paris', false), 'time zone Europe/Paris');
  assert.strictEqual(TW.fit('claude-haiku-4-5', 33), 'claude-haiku-4-5');
  assert.strictEqual(TW.fit('abcdefghij', 6), 'abcde…');
  const seen = new Map();
  assert.deepStrictEqual(TW.once(['↳ Partly covered', '  one sentence'], seen), ['↳ Partly covered', '  one sentence']);
  assert.deepStrictEqual(TW.once(['↳ Partly covered', '  one sentence'], seen), ['↳ Partly covered (explained above)']);
  assert.deepStrictEqual(TW.once(['↳ Other', '  another'], seen), ['↳ Other', '  another'], 'a different block is printed whole');
  assert.deepStrictEqual(TW.once(['↳ Mark only'], seen), ['↳ Mark only'], 'a one-line block is never shortened');
});

// ---- cheaper logs --terminal --------------------------------------------------------------------------------------
const LONG_BASE = 'claude-opus-5-20261201-extended';
const LONG_SERVED = 'claude-haiku-4-5-20261201-extended';
function logRow(over) {
  return Object.assign({ ts: Date.UTC(2026, 11, 26, 8, 30), basis: 'measured', grain: 'call', source: 'claude-code', base: LONG_BASE,
    served: LONG_SERVED, decision: 'downgrade', in: 1000, out: 500, baseline_usd: 0.1, actual_usd: 0.02, delta_usd: 0.08 }, over || {});
}
const table = (rows, tz) => capture(() => logs.renderTable({ source: 'gateway', rows, count: rows.length }, { tz }));

test('logs: the time zone is named once in the header, times are read in it, and "Δ $" is the word Saved', () => {
  const out = table([logRow()], 'America/Los_Angeles');
  const lines = out.split('\n');
  assert.ok(lines.some((l) => l.includes("times are in the time zone America/Los_Angeles (this computer's)") && l.includes('source: gateway')), out);
  assert.strictEqual(lines.filter((l) => l.includes('America/Los_Angeles')).length, 1, 'named once');
  const row = lines.find((l) => l.includes('claude-code'));
  assert.ok(row.startsWith('  2026-12-26 00:30'), row);
  assert.ok(/Saved \$/.test(lines.find((l) => l.includes('When'))) && !out.includes('Δ'), out);
});

test('logs: a model name is printed whole, in both halves of the pair', () => {
  const out = table([logRow(), logRow({ ts: Date.UTC(2026, 11, 26, 8, 20), base: 'a', served: 'b' })], 'UTC');
  const row = out.split('\n').find((l) => l.includes('claude-code') && l.includes('extended'));
  assert.ok(row && row.includes(LONG_BASE + ' → ' + LONG_SERVED), 'the pair was cut: ' + row);
  assert.ok(!out.includes('…'), 'nothing was cut, so no ellipsis: ' + out);
  const header = out.split('\n').find((l) => l.includes('When'));
  const shortRow = out.split('\n').find((l) => l.includes('a → b'));
  assert.strictEqual(header.indexOf('Decision'), shortRow.indexOf('downgrade'), 'the columns still line up');
});

test('logs: the none* mark has its footnote on screen, and the footnote is absent when no mark is', () => {
  const b = (eff) => ({ v: 1, harness: { key: 'codex', basis: 'reported', sub: false }, model: { servedBasis: 'gateway-sent', status: 200, requestedFamily: 'anthropic', servedFamily: 'anthropic' },
    effort: { scale: '4-level', requested: eff, served: null, basis: 'requested-only' }, layers: null });
  const marked = table([logRow({ brand: b('none') })], 'UTC');
  assert.ok(/none\*/.test(marked), 'the mark is on screen: ' + marked);
  assert.ok(marked.includes('* No reasoning level was asked for, or none was captured.'), marked);
  const plainLevel = table([logRow({ brand: b('high') })], 'UTC');
  assert.ok(!/none\*/.test(plainLevel) && !plainLevel.includes('* No reasoning level'), 'no mark, no footnote: ' + plainLevel);
});

test('logs: a minus sign in the Saved column is explained only when one is on screen', () => {
  const neg = table([logRow({ delta_usd: -2, actual_usd: 2.1 })], 'UTC');
  assert.ok(neg.includes('-$2.00') && neg.includes('A minus sign in the Saved column means the call cost more than the baseline.'), neg);
  assert.ok(!table([logRow()], 'UTC').includes('A minus sign'), 'no minus sign, no note');
});

// ---- cheaper reports --terminal -----------------------------------------------------------------------------------
const NOTE = '2 of 6 call(s) in this window (46% of its tokens) could not be priced, so no dollar figure is claimed. '
  + '1 call(s) are not in the price catalog (models: some-model) — refresh with `cheaper update`. 1 call(s) did not return a 2xx status.';
function period(label, from, to, over) {
  return Object.assign({ key: label, label, from, to, status: 'ok', events: { measured: 1, estimated: 0 },
    measured: { saved: 1, calls: 1 }, estimated: { saved: 0, calls: 0 }, notes: [], labels: [] }, over || {});
}
function reportOf(over) {
  const day = Date.UTC(2026, 11, 26, 8);                           // midnight in Los Angeles
  return Object.assign({ source: 'gateway', tz: 'America/Los_Angeles', catalog: { as_of: '2026-12-24' }, periods: [
    period('Today', day, day + 86400000),
    period('Earlier this week', day - 5 * 86400000, day, { dollars_suppressed: true, status: 'suppressed', labels: ['dollars_suppressed'], notes: [NOTE],
      measured: { saved: null, calls: 0 }, estimated: { saved: null, calls: 0 } }),
    period('Earlier this month', day - 25 * 86400000, day - 5 * 86400000, { labels: ['partial_coverage'], notes: ['Only part of this period is covered.'] }),
    period('Earlier this quarter', day - 80 * 86400000, day - 25 * 86400000, { labels: ['partial_coverage'], notes: ['Only part of this period is covered.'] }),
  ], comparisons: null, breakdown: [], trend: [] }, over || {});
}
const printed = (rep, opts) => capture(() => reports.renderReport(rep, opts));

test('reports: the header names the zone, and the bounds are read in it, not in UTC', () => {
  const out = printed(reportOf(), { tzOwn: true });
  assert.ok(out.includes("source: gateway · time zone America/Los_Angeles (this computer's) · prices as of 2026-12-24"), out);
  const today = out.split('\n').find((l) => l.includes('Today'));
  assert.ok(today.includes('2026-12-26 00:00 → 2026-12-27 00:00'), 'local midnight, not 08:00: ' + today);
  assert.ok(!out.includes('window (local)') && out.includes('from → to'), out);
  const named = printed(reportOf(), { tzOwn: false });
  assert.ok(named.includes('time zone America/Los_Angeles ·') && !named.includes("this computer's"), 'a zone asked for with --tz is not called the computer\'s');
});

test('reports: no "call(s)" or "window(s)", no backticked command, and a command stands on its own line', () => {
  const out = printed(reportOf(), { tzOwn: true });
  assert.ok(!/\(s\)/.test(out), 'a (s) is left: ' + out.match(/.*\(s\).*/));
  assert.ok(!/`/.test(out), 'a backtick is left');
  assert.ok(out.includes('2 of 6 calls in this window'), out);
  assert.ok(out.includes('1 call is not in the price catalog'), out);
  assert.ok(out.split('\n').some((l) => l.trim() === 'Run: cheaper update'), out);
  assert.ok(out.includes('1 period below withholds its dollars'), 'the count of periods agrees with its verb: ' + out);
});

test('reports: a sentence shared by several periods is printed once, then "(explained above)"', () => {
  const out = printed(reportOf(), { tzOwn: true });
  assert.strictEqual(out.split('\n').filter((l) => l.includes('Only part of this period is covered.')).length, 1, out);
  assert.strictEqual(out.split('\n').filter((l) => l.includes('(explained above)')).length, 1, out);
});

test('reports: a long name in the breakdown is shortened with an ellipsis, a short one is whole', () => {
  const g = (key) => ({ key, measured: { saved: 1, calls: 1 }, estimated: { saved: 0, calls: 0 }, events: { measured: 1, estimated: 0 } });
  const long = 'claude-opus-5-20261201-extended-context-variant';
  const out = printed(reportOf({ breakdown: [g(long), g('claude-haiku-4-5')] }), {});
  assert.ok(out.includes('claude-haiku-4-5'), out);
  assert.ok(out.includes(long.slice(0, 32) + '…') && !out.includes(long.slice(0, 33) + ' '), 'the cut is marked: ' + out);
});

test('reports: an undated bucket counts its calls as one or many, never "call(s)"', () => {
  const t = (n) => ({ bucket: 'undated', undatable: true, unpricedCalls: n, measured: { saved: 0, calls: 0 }, estimated: { saved: 0, calls: 0 } });
  assert.ok(printed(reportOf({ trend: [t(1)] }), {}).includes('· 1 call attributed to no day'));
  assert.ok(printed(reportOf({ trend: [t(3)] }), {}).includes('· 3 calls attributed to no day'));
});

test('reports: the printed report asks for this computer\'s zone unless --tz is given, and --json asks for none', () => {
  assert.deepStrictEqual(reports.terminalZone({ tz: null, json: false }), { tz: TW.machineZone(), own: true });
  assert.deepStrictEqual(reports.terminalZone({ tz: 'Asia/Tokyo', json: false }), { tz: 'Asia/Tokyo', own: false });
  assert.deepStrictEqual(reports.terminalZone({ tz: null, json: true }), { tz: null, own: false }, '--json keeps the bytes it always had');
  assert.deepStrictEqual(reports.terminalZone({ tz: 'Asia/Tokyo', json: true }), { tz: 'Asia/Tokyo', own: false });
});

// ---- cheaper monitor ----------------------------------------------------------------------------------------------
test('monitor: the header names the zone its times are read in, and a count of one is singular', () => {
  const m = (n) => ({ total: 2, downgrade_rate: 0, est_savings_pct: 0, by_tier: {}, recent: [], counts: { billed_top_missing: n } });
  const one = capture(() => monitor.render(m(1)));
  assert.ok(one.includes("times are in the time zone " + TW.machineZone() + " (this computer's)"), one);
  assert.ok(one.includes('1 priced call has no all-frontier rate'), one);
  assert.ok(capture(() => monitor.render(m(7))).includes('7 priced calls have no all-frontier'));
  assert.ok(!/\(s\)/.test(one));
});

// ---- spec 009 addendum: the outcome sentence, said-nothing-once, and the shared words (FR-092, FR-098) -----------------
test('term_words: sayOnce prints a sentence that says nothing once, then a dash, and leaves other sentences alone', () => {
  const none = ['Nothing here.'];
  const seen = new Set();
  assert.strictEqual(TW.sayOnce('Nothing here.', none, seen), 'Nothing here.');
  assert.strictEqual(TW.sayOnce('Nothing here.', none, seen), '—');
  assert.strictEqual(TW.sayOnce('Kept the model you asked for.', none, seen), 'Kept the model you asked for.');
  assert.strictEqual(TW.sayOnce('Kept the model you asked for.', none, seen), 'Kept the model you asked for.');
});

test('logs: a row whose reason has no sentence of its own says what the call decided, not one generic sentence', () => {
  const r = (decision, i) => logRow({ ts: Date.UTC(2026, 11, 26, 8, 30 + i), decision, reason: 'zzz unmatched', base: 'a', served: 'b' });
  const out = table([r('kept', 0), r('downgrade', 1), r('routed', 2), r('escalate', 3)], 'UTC');
  for (const want of ['Kept: the model you asked for was used.', 'Cheaper chose a smaller model.', 'Cheaper chose a larger model.']) {
    assert.ok(out.includes('↳ ' + want), 'missing "' + want + '": ' + out);
  }
  assert.ok(!out.includes('No plain reason is available'), 'a row with a decision printed the generic sentence: ' + out);
});

test('logs: a reason that says nothing is printed once, then a dash', () => {
  const r = (i) => logRow({ ts: Date.UTC(2026, 11, 26, 8, 30 + i), decision: 'unknown', reason: 'retry storm', base: 'a', served: 'b' });
  const out = table([r(0), r(1), r(2)], 'UTC');
  const lines = out.split('\n').filter((l) => l.includes('↳'));
  assert.deepStrictEqual(lines.map((l) => l.trim()), ['↳ No plain reason is available for this call.', '↳ —', '↳ —'], out);
});

test('monitor: a feed row with no decision says nothing once, then a dash, and a row with one says what happened', () => {
  const m = { total: 3, downgrade_rate: 0, est_savings_pct: 0, by_tier: {}, counts: {}, recent: [
    { ts: 1798341502, tier: 'sonnet', reason: 'retry storm' }, { ts: 1798341202, tier: 'haiku', reason: 'retry storm' },
    { ts: 1798340902, tier: 'opus', reason: 'retry storm', decision: 'kept' }] };
  const out = capture(() => monitor.render(m));
  const rows = out.split('\n').filter((l) => /\d:\d\d:\d\d/.test(l));
  assert.strictEqual(rows.length, 3, out);
  assert.ok(rows[0].includes('No plain reason is available for this call.'), rows[0]);
  assert.ok(rows[1].trim().endsWith('—') && !rows[1].includes('No plain reason'), rows[1]);
  assert.ok(rows[2].includes('Kept the model you asked for.'), rows[2]);
});

test('reports: a period whose amount is not shown says "not shown" in its cell, never "withheld"', () => {
  const out = printed(reportOf());
  const row = out.split('\n').find((l) => l.includes('Earlier this week'));
  assert.ok(row && /\bnot shown\b/.test(row) && !/withheld/.test(row), row);
  assert.ok(out.includes('↳ Amount not shown'), out);
});

// ---- Third reading test (spec 009 T081, T083): what the words mean, said once ------------------------------------------
test('T081 reports: "withheld", "not shown" and "events" are said in one plain sentence, only when a period is withheld', () => {
  const out = printed(reportOf());
  assert.ok(out.includes('In plain words: withheld means the amount is not shown, because more than a fifth of that period\'s tokens could not be priced.'), out);
  assert.ok(out.includes('(events are calls)'), out);
  assert.ok(!printed(reportOf({ periods: [period('Today', 0, 1)] })).includes('In plain words'), 'no withheld period, no explanation');
  // The footnote the page carries stays word for word: html.test.js pins the two together.
  assert.ok(out.includes('Compare on events or tokens, which are never withheld.'), out);
});

test('T081 reports: the comparison caption says what n is, and the footer says what measured and estimated are', () => {
  const win = (n) => ({ status: 'ok', events: { measured: n, estimated: 0 }, measured: { saved: 1, calls: n }, estimated: { saved: 0, calls: 0 } });
  const out = printed(reportOf({ comparisons: { week: { current: win(3), previous: win(1) } } }));
  assert.ok(out.includes('n = the calls behind each figure. A big change on a few calls means little.'), out);
  assert.ok(!out.includes('400%') && !out.includes('reads as noise'), 'the old caption is gone: ' + out);
  assert.ok(out.includes('measured = counted by the Cheaper gateway from the usage the provider reported.'), out);
  assert.ok(out.includes('estimated = worked out afterwards from chat history files on this computer.'), out);
  assert.ok(!/\bbases?\b|SEPARATE/.test(out), 'a developer word is left: ' + out.match(/.*\b(bases?|SEPARATE)\b.*/));
});

test('T081-T083: none of the new sentences holds a word of the internal-words list (FR-089)', () => {
  const fs = require('fs');
  const path = require('path');
  const words = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'internal_words.json'), 'utf8')).words;
  assert.ok(words.length >= 10, 'the list was read');
  const R = require('../src/attribution_render');
  const S = require('../src/savings');
  const said = [].concat(logs.HEAD_LINES, S.SOURCE_SAID, S.KEY_LINES, R.LEGEND, R.ACTED_LEGEND, R.RANK_SAID,
    printed(reportOf()).split('\n').filter((l) => l.includes('In plain words') || l.includes('n = the calls') || l.includes('measured =') || l.includes('estimated =')));
  assert.ok(said.length >= 10, 'the scan found the sentences: ' + said.length);
  for (const s of said) {
    for (const w of words) {
      const re = new RegExp('(^|[^A-Za-z0-9_])' + w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '([^A-Za-z0-9_]|$)', 'i');
      assert.ok(!re.test(s), 'the word "' + w + '" is in: ' + s);
    }
    assert.ok(!/[A-Za-z]_[A-Za-z]/.test(s), 'a word with an underscore is in: ' + s);
  }
  // Positive control: the same scan does catch a planted word.
  assert.ok(new RegExp('(^|[^A-Za-z0-9_])floor([^A-Za-z0-9_]|$)', 'i').test('the floor of the range'), 'the detector can fail');
});

test('T083 logs: the head lines say what Baseline, Served, Decision and Tokens mean, above the table, with the footnotes still there', () => {
  const out = table([logRow({ decision: 'unknown' })], 'UTC');
  for (const line of logs.HEAD_LINES) assert.ok(out.includes(line), 'missing: ' + line);
  assert.ok(out.includes('Baseline is the model you asked for. Served is the model that answered.'), out);
  assert.ok(out.includes('unknown = the outcome was not recorded'), out);
  const lines = out.split('\n');
  assert.ok(lines.findIndex((l) => l.includes('Baseline is the model')) < lines.findIndex((l) => /^\s+When\b/.test(l)), 'the explanation comes first');
  assert.ok(!table([], 'UTC').includes('Baseline is the model'), 'an empty range prints no table, so no table key');
});
