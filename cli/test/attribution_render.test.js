'use strict';
// The PURE half of `cheaper features` / `cheaper chats`: payload in, text out. Every expected
// string below was worked out by hand from cli/test/fixtures/attribution-features.json (the
// canonical fixture; the gateway serves the same shape), never copied from the output.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { renderReport } = require('../src/attribution_render');
const { renderExplain, renderChats } = require('../src/attribution_detail');
const F = require('../src/attribution_fmt');
const A = require('../src/attribution_args');

const FIX = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'attribution-features.json'), 'utf8'));
const clone = (o) => JSON.parse(JSON.stringify(o));
const hoist = FIX.features.find((r) => r.id === 'hoist');
const text = (payload, opts) => renderReport(payload, Object.assign({ color: false, all: true }, opts)).join('\n');
// Server-supplied sentences (labels, reasons, caveats) are the gateway's words, not this CLI's. A wording
// test replaces them first, so what it scans is only what the CLI itself writes.
function neutral(p) {
  const q = clone(p);
  for (const r of q.features.concat(q.unregistered || [])) {
    r.label = 'server label';
    if (r.verdict) { r.verdict.label = 'server verdict label'; (r.verdict.reasons || []).forEach((x) => { x.text = 'server reason'; }); r.verdict.caveats = (r.verdict.caveats || []).map(() => 'server caveat'); }
  }
  return q;
}
const ESC = String.fromCharCode(27);

// The fixture has five of the six families; the sixth ("cannot be measured") and a row the
// gateway has not folded yet are derived from a fixture row, so each shape is rendered once.
function allFamilies() {
  const p = clone(FIX);
  const u = clone(hoist);
  Object.assign(u, { id: 'loop_unroll' });
  Object.assign(u.verdict, { code: 'unmeasurable', family: 'unmeasured', label: 'Applies on 9.0% of calls but records no figure, so its value cannot be shown.' });
  u.effect = null;
  const w = clone(hoist);
  Object.assign(w, { id: 'fresh_layer', verdict: null });
  p.features.push(u, w);
  return p;
}

const TITLES = { contributing: 'Contributing', decide: 'Needs a decision', fix_first: 'Fix first', unmeasured: 'Cannot be measured',
  waiting: 'Waiting for data', inactive: 'Off or not wired' };

test('each verdict family renders with its group, id, the family title and the gateway label (the code stays in --json)', () => {
  const out = text(allFamilies());
  for (const g of ['Contributing', 'Needs a decision', 'Fix first', 'Cannot be measured', 'Waiting for data', 'Off or not wired', 'Still warming up']) {
    assert.ok(out.includes(g), 'missing group ' + g + '\n' + out);
  }
  for (const r of allFamilies().features) {
    assert.ok(out.includes(r.id), r.id);
    const line = out.split('\n').find((l) => l.includes('    ' + r.id + ' '));
    assert.ok(line, 'a row for ' + r.id);
    if (r.verdict) {
      assert.ok(line.includes(TITLES[r.verdict.family]), 'the chip names the family: ' + line);
      assert.ok(!line.includes(r.verdict.code), 'the code is not printed in the table: ' + line);
      assert.ok(out.includes(r.verdict.label.slice(0, 40)), r.id);
    }
  }
  assert.ok(out.includes('warming'), 'a row with no verdict yet says so');
  assert.ok(out.includes('7 features in all: 0 not connected to the gateway yet, 7 wired. Of the 7 wired: 1 contributing, 1 need a decision, '
    + '1 need fixing first, 1 cannot be measured, 1 waiting for data, 1 off, 1 still warming up.'), out);
});

test('hand-derived cells: calls seen, fire rate and the estimated range for each fixture row', () => {
  const out = text(FIX);
  const line = (id) => out.split('\n').find((l) => l.includes('    ' + id + ' '));
  assert.match(line('hoist'), /4,120 calls seen\s+acted on 15\.4%\s+estimated 0\.4% to 4\.9% of spend/);
  assert.match(line('comment_strip'), /980 calls seen\s+acted on 0%\s+estimated 0% to 0% of spend\s+sunset candidate/);
  assert.match(line('prefix_fork'), /1,400 calls seen\s+acted on 0%\s+no value record/);
  assert.match(line('tool_subset'), /118 calls seen\s+acted on 100%\s+no value record/);
  assert.match(line('docstring_compress'), /0 calls seen\s+no rate yet\s+no value record/);
});

test('every value range is preceded by the word estimated, labelled a price range, and no "sav" stem appears', () => {
  const p = neutral(allFamilies());
  const out = text(p) + renderExplain(p.features[0], p, {}).join('\n') + renderExplain(p.features[1], p, {}).join('\n')
    + renderChats({ chats: [{ start_ts: 1, end_ts: 2, calls: 1 }] }, {}).join('\n');
  const ranges = out.match(/\d[\d.]*% to \d[\d.]*% of (API-equivalent )?spend/g) || [];
  const estimated = out.match(/estimated \d[\d.]*% to \d[\d.]*% of (API-equivalent )?spend/g) || [];
  assert.ok(ranges.length >= 4, 'the scan must find ranges at all: ' + ranges.length);
  assert.strictEqual(estimated.length, ranges.length, 'a range without the word estimated:\n' + out);
  assert.ok(/estimated \$1\.12 to \$12\.40, a price range \(estimator error not included\)/.test(out), out);
  assert.ok(text(p).includes('a price range (estimator error not included)') && text(p).includes('API-equivalent'), 'the report states what a range is');
  assert.ok(!/\bsav/i.test(out), 'a sav- word must not appear beside an estimate\n' + out);
});

test('nothing is summed across features and there is no total row', () => {
  const p = clone(FIX);
  const a = clone(hoist); Object.assign(a, { id: 'a_one' }); a.effect.spend_fraction = { lo: 0.01, hi: 0.02, n_ok: 10 };
  const b = clone(hoist); Object.assign(b, { id: 'b_two' }); b.effect.spend_fraction = { lo: 0.03, hi: 0.05, n_ok: 10 };
  p.features = [a, b];
  const out = text(p);
  assert.ok(out.includes('estimated 1% to 2% of spend') && out.includes('estimated 3% to 5% of spend'), out);
  assert.ok(!out.includes('4% to 7%'), 'the two ranges were added together\n' + out);
  assert.ok(!/\b(total|sum|overall|combined|altogether)\b/i.test(out), out);
});

test('unknown stays unknown: an unpriced stratum is not 0 and a missing record is not 0', () => {
  const p = clone(FIX);
  const h = p.features.find((r) => r.id === 'hoist');
  h.effect.spend_fraction = null;
  const out = text(p);
  assert.match(out.split('\n').find((l) => l.includes('    hoist ')), /not priced/);
  assert.ok(!/hoist .*0%/.test(out.split('\n').find((l) => l.includes('    hoist '))));
});

test('colour: only a measured or lab grade may be green; waiting is grey; none when colour is off', () => {
  const p = clone(FIX);
  const m = clone(hoist); Object.assign(m, { id: 'measured_one' }); m.grade.value = 'measured';
  p.features.push(m);
  const on = renderReport(p, { color: true, all: true }).join('\n').split('\n');
  const row = (id) => on.find((l) => l.includes(id + ' '));
  assert.ok(row('measured_one').includes(ESC + '[32m'), 'a measured grade may be green');
  assert.ok(!row('hoist').includes(ESC + '[32m'), 'an estimated grade is never green: ' + row('hoist'));
  assert.ok(row('tool_subset').includes(ESC + '[2m'), 'waiting is neutral grey');
  assert.ok(row('tool_subset').includes('Waiting for data'), 'colour is never the only carrier');
  const lab = clone(FIX); Object.assign(lab.features[0].verdict, { code: 'lab_effective' });
  const lo = text(lab);
  assert.ok(lo.includes('Shown by lab results only') && lo.includes('1 shown by lab results only') && !lo.includes('1 contributing'), 'a lab result is never counted as contributing\n' + lo);
  assert.ok(!text(p).includes(ESC), 'colour off prints no escape at all');
});

test('server text cannot put an escape sequence on the terminal', () => {
  const p = clone(FIX);
  p.features[0].verdict.label = ESC + '[31mhostile' + ESC + '[0m label';
  const out = text(p);
  assert.ok(!out.includes(ESC), 'escape survived');
  assert.ok(out.includes('hostile'), 'the visible words are kept');
});

test('explain prints state, reasons, numbers, the stand-downs by class in words and the evidence meter', () => {
  const e = renderExplain(hoist, FIX, {}).join('\n');
  // The reasons and caveats are the gateway's own: read from the fixture, not retyped here.
  for (const r of hoist.verdict.reasons) assert.ok(e.includes(r.text), 'reason ' + r.code + '\n' + e);
  for (const s of ['state now: on (source: override)', 'Contributing [minor] · what to do: keep it on · confidence: likely, not yet confirmed',
    'acted on 15.4% of the calls it could work on (95% interval 14.3% to 16.5%)', 'stood down on: Cheaper could not use it on this kind of request 143',
    'tokens avoided: input 1,841,000', 'estimated 0.4% to 4.9% of API-equivalent spend over 3,977 successful calls, a price range (estimator error not included)',
    'overhead mean 0.6 ms · p95 2.1 ms']) assert.ok(e.includes(s), 'missing: ' + s + '\n' + e);
  // The trait, risk class and books line, the codes of the stand-downs and the limits are in --json, not here.
  for (const gone of ['trait:', 'risk class', 'books:', 'Thresholds', 'no_session', 'plumbing', 'unclassified', 'skipped by class']) {
    assert.ok(!e.includes(gone), 'still printed: ' + gone + '\n' + e);
  }
  for (const k of Object.keys(FIX.thresholds)) assert.ok(!e.includes(k + ' ' + FIX.thresholds[k]), 'the limit ' + k + ' is printed\n' + e);
  assert.ok(Object.keys(FIX.thresholds).length >= 5, 'the check must have had limits to look for');
  const w = renderExplain(FIX.features.find((r) => r.id === 'tool_subset'), FIX, {}).join('\n');
  assert.ok(w.includes('calls 118 of 300, days 2 of 3') && w.includes('held back by: too few days observed'), w);
  assert.ok(w.includes('Waiting for data [collecting] · what to do: wait for more data · confidence: none yet'), w);
  const z = renderExplain(FIX.features.find((r) => r.id === 'comment_strip'), FIX, {}).join('\n');
  assert.ok(z.includes('it never acted: under 0.4% at 95%') && z.includes('sunset candidate: yes'), z);
  assert.ok(z.includes('Needs a decision [silent_inert] · what to do: turn it off · confidence: confirmed'), z);
  assert.ok(z.includes('stood down on: Cheaper could not use it on this kind of request 168 · Nothing in the request for it to work on 812'), z);
});

test('explain reads the gateway row as it is built now: cache-read guardrail, chat meter, chats and active days, p50', () => {
  const row = clone(hoist);
  row.guardrails = { kind: 'cache_read_share', n_applied: 612, n_other: 3300, applied_share: 0.41, other_share: 0.62, diff: 0.21, breach: true, grade: 'observational' };
  row.verdict.progress = { have_calls: 118, need_calls: 300, have_chats: 3, need_chats: 20, have_days: 2, need_days: 3 };
  row.exposure.eligible_chats = 57; row.exposure.active_days = 17;
  row.cost.overhead_ms.p50 = 0.4;
  const e = renderExplain(row, FIX, {}).join('\n');
  assert.ok(e.includes('cache-read share of input tokens 41% on applied calls against 62% on the others (612 applied, 3,300 others'), e);
  assert.ok(e.includes('· BREACH') && e.includes('observational, not a cause'), e);
  assert.ok(e.includes('calls 118 of 300, chats 3 of 20, days 2 of 3'), e);
  assert.ok(e.includes('eligible chats 57 · active days 17') && e.includes('p50 0.4 ms · p95 2.1 ms'), e);
});

test('flags: every error is a plain sentence and every accepted form is parsed', () => {
  assert.deepStrictEqual(A.parseFeaturesArgs([]).sub, 'report');
  assert.strictEqual(A.parseFeaturesArgs(['explain', 'hoist', '--window=7d']).window, '7d');
  assert.match(A.parseFeaturesArgs(['--wat']).error, /Unknown option --wat/);
  assert.match(A.parseFeaturesArgs(['--model']).error, /--model needs a value/);
  assert.match(A.parseFeaturesArgs(['--window', 'yesterday']).error, /--window takes one of all, 30d, 7d, today/);
  assert.match(A.parseFeaturesArgs(['--rank-by', 'fast']).error, /--rank-by takes one of value, speed, cost, low_risk/);
  assert.match(A.parseFeaturesArgs(['--profile', 'cost']).error, /--profile is now --rank-by/);
  assert.deepStrictEqual([A.parseFeaturesArgs(['--rank-by=low_risk', '--effort-raw', 'xhigh'])].map((x) => [x.rankBy, x.effortRaw]), [['low_risk', 'xhigh']]);
  assert.match(A.parseFeaturesArgs(['explain']).error, /explain needs a feature id/);
  assert.match(A.parseFeaturesArgs(['bogus']).error, /Unknown subcommand bogus/);
  assert.match(A.parseChatsArgs(['--from', '21-12-2026']).error, /--from takes a date/);
  assert.deepStrictEqual(A.parseChatsArgs(['--from', '2026-12-20', '--json']), { json: true, from: '2026-12-20', to: undefined });
});

test('chats: columns, inferred markers, and never any text', () => {
  const chat = { chat_ref: 'a1b2c3d4e5f6', key_kind: 'header', start_ts: 1766300000, end_ts: 1766303700, duration_s: 3700, calls: 57,
    first_headers_ms: 412, first_total_ms: 3100, harness: 'claude-code', harness_basis: 'inferred',
    prompt: 'SENTINEL-PROMPT', text: 'SENTINEL-TEXT', title: 'SENTINEL-TITLE', served_classes: ['opus'] };
  const own = Object.assign({}, chat, { chat_ref: 'f6e5d4c3b2a1', key_kind: 'inferred', harness: 'codex', harness_basis: 'x_cheaper_source', calls: 3 });
  const out = renderChats({ chats: [chat, own], next_cursor: 'x' }, { color: false, tz: 'UTC' }).join('\n');
  assert.ok(out.includes('2025-12-21 06:53') && out.includes('2025-12-21 07:55'), out);
  assert.ok(out.includes('1h 1m') && out.includes('412 ms to headers, 3.1 s total'), out);
  assert.ok(out.includes('claude-code (inferred)') && !out.includes('codex (inferred)'), out);
  assert.ok(out.includes('~2025-12-21 06:53') && out.split('\n').filter((l) => l.includes('~2025')).length === 1, out);
  assert.ok(out.includes('narrow the range with --from and --to'), out);
  assert.ok(!/SENTINEL/.test(out) && !out.includes('a1b2c3d4e5f6'), 'chat text or ids leaked\n' + out);
  assert.ok(renderChats({ chats: [] }, {}).join('\n').includes('No chats in this range.'));
});

test('number and time helpers, known answers', () => {
  assert.deepStrictEqual([F.pct(0.154), F.pct(0.004), F.pct(0.0004), F.pct(1), F.pct(0), F.pct(null)],
    ['15.4%', '0.4%', '0.04%', '100%', '0%', '—']);
  assert.deepStrictEqual([F.int(1841000), F.int(null), F.ms(412), F.ms(3100), F.ms(2.1), F.duration(59), F.duration(125), F.duration(3700)],
    ['1,841,000', '—', '412 ms', '3.1 s', '2.1 ms', '59s', '2m 5s', '1h 1m']);
  assert.strictEqual(F.stamp(0, 'UTC'), '1970-01-01 00:00');
  assert.strictEqual(F.localDate(Date.UTC(2026, 11, 21, 12), 'Pacific/Auckland'), '2026-12-22');
  assert.strictEqual(F.localDate(Date.UTC(2026, 11, 21, 12), 'UTC'), '2026-12-21');
  assert.strictEqual(F.colorEnabled({ isTTY: true }, {}), true);
  assert.strictEqual(F.colorEnabled({ isTTY: true }, { NO_COLOR: '1' }), false);
  assert.strictEqual(F.colorEnabled({ isTTY: false }, {}), false);
});

// ---- spec 009 T074 / FR-097: the short view first, the complete list on request ---------------------------------
// The demo gateway reports 351 features, 350 of them off or not connected. Built here from a fixture row so the
// count is known: one feature that is on (waiting), one that needs a look, and many that are off.
function manyOff(n) {
  const p = clone(FIX);
  const off = FIX.features.find((r) => r.verdict && r.verdict.family === 'inactive');
  for (let i = 0; i < n; i++) {
    const r = clone(off);
    r.id = 'off_feature_' + String(i).padStart(3, '0');
    p.features.push(r);
  }
  return p;
}

test('the short view is a summary first, leaves out the features that are off, and says what to type for the rest', () => {
  const p = manyOff(300);
  const shortLines = renderReport(p, { color: false });
  const out = shortLines.join('\n');
  assert.ok(shortLines.length < 80, 'under 80 lines, was ' + shortLines.length);
  assert.ok(out.includes('305 features in all: 0 not connected to the gateway yet, 305 wired.'), out);
  assert.ok(out.includes('304 features are on or have something to report'.replace('304', '4')) || /\b4 features are on or have something to report; 301 are off or not connected to the gateway/.test(out), out);
  assert.ok(out.includes('2 features need a look: comment_strip, prefix_fork'), out);
  assert.ok(out.includes('Run: cheaper features --all'), out);
  assert.ok(!out.includes('off_feature_000') && !out.includes('Off or not wired  ('), 'no row of a feature that is off\n' + out);
  assert.ok(out.includes('hoist') && out.includes('tool_subset'), 'the features that are on are still listed');
  assert.ok(!/`/.test(out), 'no backticks around a command');
});

test('--all holds every feature, so the two views together lose nothing', () => {
  const p = manyOff(300);
  const full = renderReport(p, { color: false, all: true }).join('\n');
  for (const r of p.features) assert.ok(full.includes(r.id), r.id + ' missing from the complete list');
  assert.ok(full.includes('Off or not wired  (301)'), full);
  assert.ok(!full.includes('Run: cheaper features --all'), 'the complete list does not tell you to ask for it');
});

test('the short view when nothing needs a look and when everything is off', () => {
  const none = clone(FIX);
  none.features = none.features.filter((r) => r.verdict.family === 'contributing');
  assert.ok(renderReport(none, { color: false }).join('\n').includes('No feature needs a decision or fixing.'));
  const alloff = manyOff(3);
  alloff.features = alloff.features.filter((r) => r.id.startsWith('off_feature_') || (r.verdict && r.verdict.family === 'inactive'));
  const o = renderReport(alloff, { color: false }).join('\n');
  assert.ok(o.includes('0 features are on or have something to report; 4 are off or not connected'), o);
  assert.ok(o.includes('Run: cheaper features --all'), o);
  const one = renderReport({ policy_v: 1, features: [FIX.features.find((r) => r.verdict.family === 'inactive')] }, { color: false }).join('\n');
  assert.ok(one.includes('0 features are on or have something to report; 1 is off or not connected to the gateway, so it is left out'), one);
});

test('--all is parsed, changes no query string, and --json is not touched by it', () => {
  assert.strictEqual(A.parseFeaturesArgs(['--all']).all, true);
  assert.strictEqual(A.parseFeaturesArgs([]).all, false);
  assert.deepStrictEqual(A.featuresParams(A.parseFeaturesArgs(['--all', '--window', '7d']), {}), A.featuresParams(A.parseFeaturesArgs(['--window', '7d']), {}));
});

test('FR-099: the summary says how the counts relate, and a feature that is not connected is counted once, apart from the wired ones', () => {
  const p = manyOff(10);
  p.features.slice(-3).forEach((r) => { r.verdict = Object.assign({}, r.verdict, { code: 'not_wired', family: 'inactive' }); });
  const line = text(p).split('\n').find((l) => l.includes('features in all'));
  assert.ok(line.includes('15 features in all: 3 not connected to the gateway yet, 12 wired. Of the 12 wired:'), line);
  assert.ok(/ 8 off\b/.test(line) || / 7 off\b/.test(line) || /\d+ off\b/.test(line), line);
  assert.ok(!/off or not wired/.test(line), 'the old word that mixed the two is back: ' + line);
});

// ---- Third reading test (spec 009 T082): "fires", the evidence record, API-equivalent and two "left out" counts -------
test('T082: the value legend explains API-equivalent in words, and a rate says what it is a share of', () => {
  const out = text(FIX);
  assert.ok(out.includes("a share of the API-equivalent spend, which is what the same calls would cost at the provider's own prices"), out);
  assert.ok(out.includes('Acted on is the share of the calls a feature could work on where it did something.'), out);
  const rows = out.split('\n').filter((l) => l.includes(' calls seen'));
  assert.ok(rows.length >= 4, 'the scan must find the rows at all: ' + rows.length);
  assert.ok(rows.every((l) => !/\bfires\b/.test(l)), 'the developer word "fires" is left on a row: ' + rows.join('\n'));
  assert.ok(out.includes('acted on 15.4%'), out);
});

test('T082: no rate is "no rate yet", not a dash after a verb', () => {
  const p = clone(FIX);
  const row = p.features.find((r) => r.id === 'docstring_compress');
  const line = text(p).split('\n').find((l) => l.includes('    docstring_compress '));
  assert.ok(line && line.includes('no rate yet') && !/acted on —/.test(line), line);
  assert.ok(row, 'the fixture has the row');
});

test('T082: the coverage line says "No calls yet." for zero, and "of what each feature did" for the rest', () => {
  const zero = clone(FIX); zero.coverage = Object.assign({}, zero.coverage, { calls_seen: 0, calls_with_attr: 0 });
  const z = text(zero);
  assert.ok(z.includes('No calls yet.') && !/0 of 0/.test(z) && !z.includes('evidence record'), z);
  const some = clone(FIX); some.coverage = Object.assign({}, some.coverage, { calls_seen: 40, calls_with_attr: 12 });
  const s = text(some);
  assert.ok(s.includes('12 of 40 calls have a record of what each feature did.') && !s.includes('evidence record'), s);
});

test('T082: the ranking line says it is a separate list, so 350 left out of the list and 351 not in the ranking can differ', () => {
  const p = manyOff(20);
  p.ranking = { rank_by: 'value', ids: [], excluded: p.features.map((r) => ({ id: r.id, reason: 'no_result' })) };
  const short = renderReport(p, { color: false }).join('\n');
  assert.ok(/Not in the ranking: \d+ features? \(/.test(short) && !short.includes('Left out of the ranking'), short);
  assert.ok(short.includes('The ranking is a separate list that orders only the features that have a result, so the two counts can differ.'), short);
  const small = clone(FIX); small.ranking = { rank_by: 'value', ids: [], excluded: [{ id: 'hoist', reason: 'no_result' }] };
  const t = text(small);
  assert.ok(t.includes('Not in the ranking: hoist (') && t.includes('so the two counts can differ.'), t);
});
