'use strict';
// Feature evidence on the dashboard: the evidence drawer (S4), the Reports "Feature impact" card (S5) and the Monitor
// "Chats" list (S6). Expected figures are derived by hand from the fixture and the stubbed answers below.

const test = require('node:test');
const assert = require('node:assert');
const D = require('./helpers/attr_dashboard_driver');

const NOW = Math.floor(Date.now() / 1000);
const TIMELINE = { features: [
  { id: 'hoist', intervals: [{ mode: 'on', from: NOW - 20 * 86400, to: NOW + 86400, source: 'override' }] },
  { id: 'tool_subset', intervals: [{ mode: 'shadow', from: NOW - 20 * 86400, to: NOW + 86400, source: 'api' }] }] };
// The detail route as the API work package writes it (attribution_report.feature_detail): per-group counts, the orphaned
// ledger rows as the unattributed remainder, the full skip table, the overhead histogram as edges and counts, the state log.
const SLICES = { slices: { by: 'harness', rows: [{ key: 'claude-code', seen: 100, applied: 15, would_apply: 3, observed: 0, no_change: 70, skipped: 10, errors: 0, silent: 2, est_applied_tokens: 1200, est_would_tokens: 300, n_ok: 98 }],
    unattributed: { ledger_rows_without_call: 5 } },
  skip_reasons: [{ reason: 'no_session', class: 'plumbing', n: 143 }], overhead_hist: { edges_ms: [1, 5, 20], counts: [90, 8, 2, 1] },
  history: [{ ts: NOW - 5 * 86400, state: 'on', source: 'override' }], calibration: null };
const CHAT = (o) => Object.assign({ chat_ref: '~ab12cd34', key_kind: 'inferred', start_ts: 1766102400, end_ts: 1766106000, duration_s: 3600, calls: 12,
  first_headers_ms: 412, first_total_ms: 1803, harness: 'claude-code', harness_basis: 'inferred', served_classes: ['opus', 'sonnet'], efforts: ['high'],
  features_on: 3, features_applied: 1, est_layer_tokens: 12400, est_basis: 'x' }, o);
const day = (ts) => new Date(ts * 1000).toISOString().slice(0, 10);

async function loaded(extra) {
  const fx = D.clone(D.FIXTURE);
  if (extra) extra(fx);
  const p = D.attrPage({ routes: { '/healthz': { attribution: true }, '/api/v1/attribution/features/': () => D.clone(SLICES),
    '/api/v1/attribution/features': () => fx, '/api/v1/attribution/timeline': () => TIMELINE, '/api/v1/attribution/bases': () => ({ net_cache_estimate: { label: 'net estimate', kind: 'net' } }),
    '/api/v1/attribution/chats': () => ({ chats: [CHAT(), CHAT({ key_kind: 'header', harness_basis: 'x_cheaper_source', harness: 'codex' })] }) } });
  await p.fn.attrProbe(); await p.fn.attrFetchFeatures();
  return p;
}
const text = (h) => String(h).replace(/<[^>]*>/g, '');
// Tags become spaces here: stripping them with nothing in between glues "minor" and a following "Total" into one word,
// and a word-boundary scan then misses it (the mutation driver caught exactly that with a planted Total row).
const words = (h) => String(h).replace(/<[^>]*>/g, ' ');

test('drawer: eight sections (the last, "Technical details", is closed too), only the first open; a toggle is made in place and does not rewrite the drawer', async () => {
  const p = await loaded();
  p.dom.ids(p.fn.attrRowExtra({ id: 'hoist', editable: true, states: ['off', 'on'], state: 'on' }));
  const h = p.fn.attrDrawerHtml('hoist');
  assert.strictEqual((h.match(/class="ev-sec-h"/g) || []).length, 8);
  assert.strictEqual((h.match(/aria-expanded="true"/g) || []).length, 1);
  assert.strictEqual((h.match(/class="ev-sec-b" id="[^"]+" hidden/g) || []).length, 7);
  for (const t of ['Did it do anything?', 'What it is worth, estimated', 'When it was on', 'Where it worked', 'Speed', 'Skips', 'Evidence', 'Technical details']) assert.ok(h.includes(t), t);
  assert.ok(h.indexOf('Evidence') < h.indexOf('Technical details'), 'Technical details is the last part');
  p.fn.attrToggleOpen('hoist', null);
  const drawer = p.dom.els['ev-drawer-hoist'], w = drawer.writes, body = p.dom.mk('ev-sec-hoist-3'), btn = p.dom.mk('btn');
  body.hidden = true;
  p.fn.attrOnBodyClick({ target: { closest: (s) => (s === 'button[data-ev-sec]' ? Object.assign(btn, { getAttribute: () => 'hoist:3' }) : null) } });
  assert.strictEqual(body.hidden, false); assert.strictEqual(btn.attrs['aria-expanded'], 'true');
  assert.strictEqual(drawer.writes, w, 'the focused chevron survives: nothing was rewritten');
  assert.strictEqual(p.get('attrSecOpen')['hoist:3'], true);
});

test('drawer section 1: every count with its denominator, and the zero bound when nothing fired', async () => {
  const p = await loaded();
  const t = text(p.fn.attrDrawerHtml('hoist'));
  for (const s of ['Applied 612', 'Would apply (shadow) 63', 'Observed 0', 'No change needed 2,120', 'Cheaper could not use it on this kind of request 143', 'It failed and was skipped 0', 'Said nothing 0', 'Of 4,120 calls seen, 3,977 were eligible']) assert.ok(t.includes(s), s);
  const z = text(p.fn.attrDrawerHtml('comment_strip'));
  assert.ok(z.includes('Of 980 calls seen, 812 were eligible') && z.includes('Did not fire on 812 eligible calls: under 0.4% at 95% confidence.'));
  assert.ok(!/under .* at 95%/.test(t), 'no zero bound for a feature that fired');
});

test('drawer section 2: a price range that says estimated, never "saved"; a feature with no value record says so instead of showing zero', async () => {
  const p = await loaded();
  await p.fn.attrFetchBases();
  const t = text(p.fn.attrDrawerHtml('hoist'));
  assert.ok(t.includes('Value: estimated $1.12 to $12.40 (a price range; estimator error is not included). Stored figure $4.31'));
  assert.ok(t.includes('Basis: net estimate (net).') && t.includes('In shadow it would have changed an estimated 63k tokens. Those were not applied.'));
  assert.ok(!/sav/i.test(t), 'the stem "sav" never sits beside an estimate');
  assert.ok(text(p.fn.attrDrawerHtml('prefix_fork')).includes('No value record exists for this feature, so no figure is shown.'));
  const m = await loaded((fx) => { fx.features[0].grade.value = 'measured'; });
  assert.ok(m.fn.attrDrawerHtml('hoist').includes('What it is worth, measured'));
});

test('drawer sections 3 to 7: switch history, the breakdown with its unattributed row, speed, skips and the evidence record', async () => {
  const p = await loaded();
  p.set('attrOpen', { hoist: true });
  await Promise.all([p.fn.attrFetchTimeline(), p.fn.attrFetchBases(), p.fn.attrFetchDetail('hoist', 'harness')]);
  const t = text(p.fn.attrDrawerHtml('hoist'));
  assert.ok(t.includes(`On: ${day(NOW - 20 * 86400)} to ${day(NOW + 86400)} (override)`), 'S4(3): intervals from /timeline');
  assert.ok(t.includes(`Switched to on on ${day(NOW - 5 * 86400)} (override)`), 'S4(3): the state log from the detail route');
  assert.ok(/claude-code1001531,200/.test(t) && t.includes('Unattributed5 ledger rows have no matching call record'), 'S4(4): the group row and the unattributed remainder');
  assert.ok(t.includes('p95 added2.1 ms') && t.includes('up to 1.0 ms: 90 calls') && t.includes('up to 5.0 ms: 8 calls') && t.includes('up to 20 ms: 2 calls') && t.includes('slower: 1 calls'), 'S4(5): the histogram');
  assert.ok(t.includes('no session') && t.includes('Cheaper could not use it on this kind of request') && t.includes('143'), 'S4(6)');
  assert.ok(t.includes('Lab recordnone') && t.includes('Policy / instrumentation1 / 1'), 'S4(7)');
  const bare = p.fn.attrSlicesTable({ slices: { rows: [{ key: 'x', seen: 1, applied: 0 }] } });
  assert.ok(/not reported by this gateway/.test(bare), 'a missing unattributed row is never invented as zero');
  assert.ok(/no breakdown/.test(p.fn.attrSlicesTable({})));
});

test('drawer: a waiting feature shows its evidence-needed meter, and a changed breakdown view asks for that view', async () => {
  const p = await loaded();
  const t = p.fn.attrDrawerHtml('tool_subset');
  assert.ok(t.includes('Calls 118 of 300') && t.includes('Days 2 of 3') && t.includes('style="width:39%"'));
  p.fn.attrOnBodyChange({ target: { getAttribute: () => 'tool_subset', value: 'day' } });
  p.fn.attrOnBodyChange({ target: { getAttribute: () => 'tool_subset', value: 'bogus' } });
  assert.ok(p.calls.api.some((c) => c.path === '/api/v1/attribution/features/tool_subset?by=day'));
  assert.ok(!p.calls.api.some((c) => /by=bogus/.test(c.path)));
});

test('S5: the impact card has no total, keeps absence visible in a collapsed group, and expands a row into four breakdowns', async () => {
  const p = await loaded((fx) => { fx.features.push({ id: 'applies_quietly', label: 'Applies quietly', verdict: { code: 'unmeasurable', family: 'unmeasured', label: 'x', reasons: [], caveats: [] }, grade: {}, exposure: { seen_on: 40, seen_shadow: 0 } }); });
  await p.fn.attrFetchTimeline();
  const card = p.dom.mk('evImpact');
  p.fn.attrRenderImpact();
  const h = card.innerHTML;
  assert.strictEqual(card.hidden, false);
  assert.ok(h.includes('Feature impact') && h.includes('Estimated price range') && h.includes('Layer figures are estimates and are never added to each other or to routing figures.'));
  assert.ok(!/\btotals?\b/i.test(words(h)) && !/sav/i.test(words(h)), 'no total row, no total word, no savings word beside an estimate');
  assert.ok(words(h).length > 1500 && /Verdict/.test(words(h)), 'the scan inspected the whole card');
  assert.strictEqual((h.match(/data-ev-imp="/g) || []).length, 4, 'the wired features with a call seen are listed (one has none: it stands behind Show all); the unwired are not');
  assert.ok(/Show all \(1\)/.test(h), 'the one wired feature with no call seen is behind Show all');
  assert.ok(h.includes('Not measurable (1)') && h.includes('aria-expanded="false"><span class="ev-chev" aria-hidden="true">\u25BE</span>Not measurable'));
  assert.ok(h.includes('data-ev-imp="hoist"') && !h.includes('data-ev-imp="applies_quietly"'), 'the unmeasurable row is not listed until the group opens');
  assert.ok(h.includes('Last 14 days: on 14, shadow 0, off 0') && h.includes('Last 14 days: on 0, shadow 14, off 0'), 'ribbons from /timeline');
  assert.ok(h.includes('4,120 calls (96%)') && h.includes('15.4% (14.3% to 16.5%)') && h.includes('estimated 0.4% to 4.9% of API-equivalent spend'));
  p.fn.attrOnImpactClick({ target: { closest: (s) => (s === 'button[data-ev-grp]' ? p.dom.mk('g') : null) } });
  assert.ok(card.innerHTML.includes('data-ev-imp="applies_quietly"'));
  const before = p.calls.api.length, btn = p.dom.mk('b2');
  p.fn.attrOnImpactClick({ target: { closest: (s) => (s === 'button[data-ev-imp]' ? Object.assign(btn, { getAttribute: () => 'hoist' }) : null) } });
  await new Promise((r) => setTimeout(r, 10));
  assert.deepStrictEqual(p.calls.api.slice(before).map((c) => c.path.replace(/\?.*/, '?')), ['/api/v1/attribution/features/hoist?', '/api/v1/attribution/features/hoist?', '/api/v1/attribution/features/hoist?', '/api/v1/attribution/features/hoist?']);
  assert.deepStrictEqual(p.calls.api.slice(before).map((c) => /by=(\w+)/.exec(c.path)[1]), ['harness', 'served', 'effort', 'day']);
});

test('S6: chats are numbers, enums and short ids; an inferred chat carries a tilde and "inferred"; nothing in a chat is text', async () => {
  const p = await loaded();
  await p.fn.attrFetchChats();
  const el = p.dom.mk('evChats');
  p.fn.attrRenderChats();
  const h = el.innerHTML, rows = h.match(/<tr><td>[\s\S]*?<\/tr>/g);
  assert.strictEqual(rows.length, 2);
  assert.ok(rows[0].includes('class="ev-tilde ev-tip"') && rows[0].includes('>~<') && rows[0].includes('<span class="ev-inf">inferred</span>'));
  assert.ok(!rows[1].includes('ev-tilde') && !rows[1].includes('ev-inf'), 'a header-keyed chat with a confirmed harness is exact');
  assert.ok(text(rows[0]).includes(`${day(1766102400)} 00:00`), 'start is a local date and time (TZ is UTC in this test)');
  assert.ok(text(rows[0]).includes('1h') && text(rows[0]).includes('headers 412 ms, complete 1803 ms'), 'duration 3600 s and the first response');
  assert.ok(text(rows[0]).includes('opus, sonnet') && text(rows[0]).includes('about 12.4k'));
  assert.ok(!/ab12cd34|chat_ref|\btotals?\b/i.test(h), 'no chat reference and no total word is shown');
  const bad = p.fn.attrChatRowHtml(CHAT({ harness: '<img src=x>', served_classes: ['<b>', 'opus'], start_ts: 'x' }));
  assert.ok(!/<img|<b>/.test(bad) && bad.includes('opus') && bad.includes('\u2014'));
});

// Spec 009 T023 (FR-003, FR-020): the Feature impact block is an accordion section, closed at first, and lists only features
// with at least one call seen; the rest stand behind "Show all (N)".
test('S5 (spec 009): the impact section is closed at first, lists features with calls, and "Show all (N)" brings the others', async () => {
  const p = await loaded((fx) => {
    const quiet = D.clone(fx.features[0]);
    quiet.id = 'never_seen'; quiet.label = 'Never seen'; quiet.exposure = { seen_on: 0, seen_shadow: 0 };
    fx.features.push(quiet);
  });
  await p.fn.attrFetchTimeline();
  const card = p.dom.mk('evImpact');
  p.fn.attrRenderImpact();
  let h = card.innerHTML;
  assert.match(h, /<button type="button" class="acc-t" data-ev-impsec="1" aria-expanded="false" aria-controls="evImpBody">/);
  assert.match(h, /<div class="acc-b" id="evImpBody" hidden>/, 'a closed section keeps its body hidden');
  assert.ok((h.match(/data-ev-imp="/g) || []).length >= 4, 'features with calls are listed');
  assert.ok(!h.includes('data-ev-imp="never_seen"'), 'a feature with no call seen is not listed');
  const left = Number((/Show all \((\d+)\)/.exec(h) || [])[1]);
  assert.ok(left >= 2, 'the number behind the button counts the fixture feature with no call and the planted one: ' + left);
  const listedBefore = (h.match(/data-ev-imp="/g) || []).length;
  const btn = (attr) => ({ hasAttribute: (a) => a === attr, getAttribute: () => '1', focus() {}, setAttribute() {} });
  p.fn.attrOnImpactClick({ target: { closest: (s) => (s === 'button[data-ev-impall]' ? btn('data-ev-impall') : null) } });
  h = card.innerHTML;
  assert.ok(h.includes('data-ev-imp="never_seen"'), 'Show all lists it');
  assert.ok(h.includes('Show only features with calls'));
  assert.ok((h.match(/data-ev-imp="/g) || []).length >= listedBefore + 1, 'Show all lists features that were left out');
  p.fn.attrOnImpactClick({ target: { closest: (s) => (s === 'button[data-ev-impsec]' ? btn('data-ev-impsec') : null) } });
  h = card.innerHTML;
  assert.match(h, /data-ev-impsec="1" aria-expanded="true"/);
  assert.match(h, /<div class="acc-b" id="evImpBody">/);
});
