'use strict';
// `cheaper logs --json | --terminal` — the audit register, in the terminal.
//
// The no-flag default still OPENS THE BROWSER. That is muscle memory and changing it
// silently would be a worse regression than the missing feature this adds.
//
// Two sources, in this order:
//   1. the running gateway's /api/v1/logs — the authoritative fold of BOTH the
//      per-call event store and the proxy's own metrics.db;
//   2. the local event store directly, when the gateway is not running (the normal
//      case for a user who has never started the proxy).
// It never computes its own dollars from a third path: the moment two surfaces derive
// the same figure independently, they are free to disagree.

const { c } = require('./util');
const api = require('./api');
const store = require('./peek/store');
const { deriveRow } = require('./peek/derive');
const render = require('./peek/render');
const brand = require('./brand.js');
const plain = require('./plain_reasons');
// Time zone and cell widths in the printed table (spec 009 T075, FR-098). Display only.
const TW = require('./term_words');

function money(v) {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return null;
  const n = Number(v);
  const neg = n < 0;
  const a = Math.abs(n);
  return (neg ? '-' : '') + '$' + a.toLocaleString('en-US',
    { minimumFractionDigits: 2, maximumFractionDigits: a < 0.01 ? 4 : 2 });
}

// An unpriceable cell renders as an em dash, NEVER as $0.00. Zero is a measured result;
// "no figure is claimed" is not, and rendering the second as the first is the exact
// concealment this register exists to prevent.
function cost(v, why) {
  const m = money(v);
  if (m === null) return c.dim('—') + (why ? '' : '');
  return m;
}

function parseArgs(argv) {
  const o = { json: false, terminal: false, limit: 50, session: null, from: null,
              to: null, basis: null, decision: null };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--json') o.json = true;
    else if (a === '--terminal' || a === '--tty') o.terminal = true;
    else if (a === '--limit') o.limit = Math.max(1, Math.min(1000, parseInt(argv[++i], 10) || 50));
    else if (a === '--session') o.session = argv[++i];
    else if (a === '--from') o.from = argv[++i];
    else if (a === '--to') o.to = argv[++i];
    else if (a === '--basis') o.basis = argv[++i];
    else if (a === '--decision') o.decision = argv[++i];
  }
  return o;
}

// Read the local store when the gateway is down. Same shape as /api/v1/logs so the two
// render through one code path.
function localRows(o) {
  const { rows, readStats, foldStats } = store.readRows({});
  const from = o.from ? Date.parse(o.from + 'T00:00:00') : null;
  const to = o.to ? Date.parse(o.to + 'T00:00:00') : null;
  const out = [];
  for (const r of rows) {
    if (o.session && r.sess !== o.session && !(r.sessions || []).includes(o.session)) continue;
    if (Number.isFinite(from) && r.ts < from) continue;
    if (Number.isFinite(to) && r.ts >= to) continue;
    const d = deriveRow(r);
    const basis = r.conf === 'measured' ? 'measured' : 'estimated';
    if (o.basis && basis !== o.basis) continue;
    const decision = r.elig ? 'routed' : 'kept';
    if (o.decision && decision !== o.decision) continue;
    out.push({
      ts: r.ts, pday: r.pday, tzo: r.tzo,
      basis, grain: 'call',
      source: r.harness || '', session: r.sess || '',
      base: r.base || '', served: r.served || '',
      decision,
      in_tokens: r.in || 0, out_tokens: r.out || 0,
      cache_read: r.cr || 0, cache_create_5m: r.c5 || 0, cache_create_1h: r.c1 || 0,
      baseline_usd: d.baseline, actual_usd: d.spent, delta_usd: d.delta,
      unpriced_reason: d.priceable ? '' : d.reason,
      why: r.reason || (r.ctier ? `classified ${r.ctier}` : ''),
      id: r.id, request_id: /^rid:/.test(r.id) ? r.id.slice(4) : '',
    });
  }
  out.sort((a, b) => b.ts - a.ts);
  // `readStats` travels WHOLE — no hand-picked subset. The register's job is to account
  // for every row, so the reader's own refusals (`unreadable`, `corrupt`, `bad`,
  // `partialTail`, `futureSchema`) are part of the answer, not diagnostics beside it.
  // `storeHoles` below renders them; a counter published here and rendered nowhere is
  // invisible to everyone who does not pass --json.
  return { rows: out.slice(0, o.limit), total: out.length,
           source: 'local-store', store: { readStats, foldStats } };
}

// Segments the reader could not account for, as printable lines.
//
// events.js::readSegment counts `unreadable` (the bytes could not be obtained) and
// `corrupt` (the bytes were read but the gzip did not inflate) precisely so a truncated
// read cannot pass for a complete one — and `readAll` increments `segments` BEFORE it
// attempts the read, so without these lines a month nobody could open is indistinguishable
// from a month with no calls. This register prints "showing N of M": both N and M are
// derived only from segments that WERE read, so an unaccounted segment makes both of them
// understatements of an unknown size. That has to be said on the same screen.
//
// Empty when the rows came from the gateway: the local store was never read, so there is
// nothing to report about it, and inventing a clean bill of health for a file we did not
// open would be its own false claim.
//
// Spec 009, FR-082: the sentences are made from the counts, by plain_reasons.js, and never from
// the old text (which spoke of segments, archives that did not inflate and partial lines). The
// counts come from the local reader (`store.readStats`) or from the gateway's own answer
// (`fold`, `read`), the same two blocks the dashboard footer reads.
function storeHoles(data) {
  const st = (data && data.store && data.store.readStats) || null;
  const rd = (data && data.read && typeof data.read === 'object') ? data.read : null;
  const fold = (data && data.fold && typeof data.fold === 'object') ? data.fold : null;
  if (!st && !rd && !fold) return [];
  const pick = (a, b) => Number((st && st[a]) || (rd && rd[b]) || 0);
  return plain.plainStoreNotices({
    quarantined: fold && fold.quarantined,
    unreadable: pick('unreadable', 'unreadable'),
    corrupt: pick('corrupt', 'corrupt'),
    bad: pick('bad', 'bad'),
    futureSchema: pick('futureSchema', 'future_schema'),
    partialTail: pick('partialTail', 'partial_tail'),
  });
}

// The three lines above the table (spec 009 T083). Baseline is the model that was asked for; Served is the one that
// answered; Baseline $ and Actual $ are what each would have cost. The decision words are the register's own.
const HEAD_LINES = [
  'Baseline is the model you asked for. Served is the model that answered. Baseline $ and Actual $ are what each one costs for the call.',
  'Decision: kept = the same model, downgrade = a smaller one, escalate = a larger one, unknown = the outcome was not recorded.',
  'Tokens are shown as input / output.',
];

async function fetchRows(o) {
  const res = await api.getJson('/api/v1/logs' + api.qs({
    limit: o.limit, session: o.session, from: o.from, to: o.to,
    basis: o.basis, decision: o.decision,
    // Asks the gateway for the derived `brand` object per row (harness, provider, reasoning). An
    // older gateway ignores it and the rows simply have none.
    include: 'brand',
  }));
  if (res.ok && res.body && Array.isArray(res.body.rows)) {
    return Object.assign({ source: 'gateway' }, res.body);
  }
  return Object.assign(localRows(o), { gatewayNote: api.explain(res) });
}

function renderTable(data, opts) {
  const rows = data.rows || [];
  // Times are printed in this computer's zone, the zone the dashboard's Logs tab uses, and the zone is named once here
  // (spec 009 FR-098). They were cut from an ISO string, so they were UTC and said nothing about it. The instant is
  // the same; only the clock it is read on changes. `opts.tz` is for a test.
  const tz = (opts && opts.tz) || TW.machineZone();
  console.log('');
  // FR-083: the heading and its note, the same words as the dashboard's Logs tab.
  console.log('  ' + c.amber('cheaper logs') + c.dim('  — Every recorded call, each at the price of its own day'));
  console.log('  ' + c.dim(`source: ${data.source}` + (data.gatewayNote ? ` (${data.gatewayNote})` : '')
    + ` · times are in the ${TW.zoneNote(tz, true)}`));
  console.log('');
  // Printed BEFORE the table and before the empty state: "No events in this range" is an
  // affirmative claim, and a segment the reader could not open is the evidence that would
  // refute it. See storeHoles().
  const holes = storeHoles(data);
  for (const h of holes) console.log('  ' + c.amber(h));
  if (holes.length) console.log('');
  if (!rows.length) {
    // The empty state matters: a measured-only table renders blank on a machine that
    // has never proxied anything, and a blank table reads as "you saved nothing".
    console.log('  ' + (holes.length
      ? c.dim('No calls could be read in this range — see the notices above.')
      : c.dim('No events in this range.')));
    console.log('  ' + c.dim('  measured rows need the gateway in the request path:'));
    console.log('     ' + c.bold('export ANTHROPIC_BASE_URL=http://localhost:8787'));
    console.log('  ' + c.dim('  estimated rows appear after an end-of-chat tagline runs, or run:'));
    console.log('     ' + c.bold('cheaper import --since 2026-07-01 --dry-run'));
    console.log('');
    return;
  }
  const H = ['When', 'Basis', 'Grain', 'Source', 'Baseline → Served', 'Decision',
             'Tokens', 'Baseline $', 'Actual $', 'Saved $'];
  //           When Basis Grain Source Pair Decision Tokens Base$ Act$ Saved$
  // Each width is >= the widest value that column can hold, +1 for the gap. `Decision`
  // must fit "downgrade" (9) and `Grain` must fit "call" (4) — at exactly the content
  // width the columns collided and rendered "GrainSource" and "downgrade0/0".
  const W = [18, 10, 6, 14, 36, 11, 18, 12, 12, 12];
  // A model name is printed whole. The pair column grows to the longest pair (up to 70 characters, after which an
  // ellipsis marks the cut); it used to be cut at 35 characters in the middle of a name.
  const pairs = rows.map((r) => `${r.base || '?'} → ${r.served || '?'}`);
  W[4] = Math.max(W[4], Math.min(70, Math.max(0, ...pairs.map((s) => s.length)) + 1));
  // Brand additions, both off unless there is something real to show, so a pipe or a row with no
  // brand data prints exactly what it always did: a harness cell ([CX]) only on a TTY, and a
  // Reasoning column only when at least one row carries the level the caller asked for.
  const caps = brand.termCaps();
  const marksOn = caps.marks && brand.ready();
  if (marksOn) W[3] += brand.MARK_W;
  const hasReasoning = brand.ready() && rows.some((r) => r.brand && r.brand.effort && r.brand.effort.requested);
  if (hasReasoning) { H.splice(6, 0, 'Reasoning'); W.splice(6, 0, 11); }
  W[3] = Math.max(W[3], Math.min(30, Math.max(0, ...rows.map((r) => String(r.source || '').length)) + 1 + (marksOn ? brand.MARK_W : 0)));
  const sourceCell = (r) => {
    const raw = String(r.source || '');
    if (!marksOn) return TW.fit(raw, W[3] - 1);
    let ent = null;
    if (r.brand && r.brand.harness && r.brand.harness.key) ent = brand.harnessByKey(r.brand.harness.key);
    else { const h = brand.harnessOfRow({ harness: r.harness, source: raw }); if (h.entity && h.entity.known) ent = h.entity; }
    const room = W[3] - 1 - brand.MARK_W;
    if (ent) return brand.cell('harness', ent.key, caps) + ' ' + TW.fit(ent.label, room);
    return brand.cell('harness', '', caps) + ' ' + TW.fit(raw, room);
  };
  const reasoningCell = (r) => brand.compactReasoning({ requested_effort: r.brand && r.brand.effort ? r.brand.effort.requested : null });
  // Padding is computed on the VISIBLE length: an ANSI colour code is zero-width on
  // screen but not to String#padEnd, which is what skewed every coloured column.
  const vis = (s) => String(s).replace(/\[[0-9;]*m/g, '').length;
  const pad = (s, w) => String(s) + ' '.repeat(Math.max(1, w - vis(s)));
  const saidNothing = new Set();
  // What the column heads mean, said once above the table (spec 009 T083): the baseline, the decision words, and the
  // token pair. The words come from the registry's own meanings; nothing here changes a row.
  for (const line of HEAD_LINES) console.log('  ' + c.dim(line));
  console.log('');
  console.log('  ' + c.dim(H.map((h, i) => h.padEnd(W[i])).join('')));
  console.log('  ' + c.dim('─'.repeat(W.reduce((a, b) => a + b, 0))));
  let anyNegative = false;
  for (const r of rows) {
    const when = TW.stampIn(r.ts, tz);
    const d = r.delta_usd;
    const deltaCell = (d === null || d === undefined)
      ? c.dim('—')
      : (d < 0 ? c.red(money(d)) : c.green(money(d)));
    const pair = `${r.base || '?'} → ${r.served || '?'}`;
    if (d !== null && d !== undefined && d < 0) anyNegative = true;
    // The API names these `in`/`out`; the legacy /logs names them `in_tokens`/
    // `out_tokens`. Reading only one printed "0/0" on every row.
    const nIn = Number(r.in !== undefined && r.in !== null ? r.in : r.in_tokens) || 0;
    const nOut = Number(r.out !== undefined && r.out !== null ? r.out : r.out_tokens) || 0;
    const toks = `${nIn.toLocaleString('en-US')}/${nOut.toLocaleString('en-US')}`;
    console.log('  '
      + pad(when, W[0])
      // basis + grain are NON-HIDEABLE. A later "simplify the table" change that drops
      // them would silently re-mix measured and estimated figures in one column.
      + pad(r.basis === 'measured' ? c.green('measured') : c.dim('estimated'), W[1])
      + pad(r.grain || 'call', W[2])
      + pad(sourceCell(r), W[3])
      + pad(TW.fit(pair, W[4] - 1), W[4])
      + pad(r.decision || '', W[5])
      + (hasReasoning ? pad(reasoningCell(r), W[6]) : '')
      + pad(toks, W[hasReasoning ? 7 : 6])
      + pad(cost(r.baseline_usd), W[hasReasoning ? 8 : 7])
      + pad(cost(r.actual_usd), W[hasReasoning ? 9 : 8])
      + deltaCell);
    // FR-040: the plain reason under each row, and the "no price" sentence instead of its code. A
    // call read from a chat file has no size of its own, so only a kept call gets one (it is the
    // one thing the register knows for sure). A row with no reason says so.
    const tier = r.tier !== undefined && r.tier !== null ? r.tier : (r.decision === 'kept' ? 'passthrough' : '');
    // The decision is passed so a reason with no sentence of its own still says what happened (FR-092); a
    // reason that says nothing is printed once, then a dash.
    const why = plain.plainReason({ reason: r.reason, why: r.why, tier, classifier_tier: r.classifier_tier, decision: r.decision });
    console.log('    ' + c.dim('↳ ' + TW.sayOnce(why.short, [plain.PLAIN_GENERAL], saidNothing)));
    if (r.unpriced_reason) console.log('    ' + c.dim('↳ ' + plain.plainUnpriced(r.unpriced_reason)));
  }
  console.log('');
  // The footnotes of the marks in the table, each printed only when its mark is on screen (spec 009 FR-098).
  if (hasReasoning && rows.some((r) => /\*$/.test(reasoningCell(r)))) {
    console.log('  ' + c.dim('* No reasoning level was asked for, or none was captured.'));
  }
  if (anyNegative) console.log('  ' + c.dim('A minus sign in the Saved column means the call cost more than the baseline.'));
  const shown = rows.length;
  // The API reports `count` (already "20000+" when capped); the legacy /logs reports
  // `total`. Reading only `total` printed "showing 6 of 0".
  const total = data.count !== undefined ? data.count : data.total;
  const totalTxt = typeof total === 'string' ? total
    : (total === undefined || total === null ? '?' : total.toLocaleString('en-US'));
  // Both `shown` and `total` are counted over the segments that WERE read, so an
  // unaccounted segment makes each of them a floor rather than a count. Saying "of 412"
  // beside a segment nobody could open asserts a completeness the reader does not have.
  console.log('  ' + c.dim(`showing ${shown} of ${totalTxt}`)
    + (holes.length ? c.amber('  (some calls could not be read — see above)') : ''));
  if (data.count_capped || data.truncated) console.log('  ' + c.dim(plain.plainStoreNotices({ capped: true })[0]));
  console.log('  ' + c.dim('Full audit export:  ') + c.bold('cheaper export --format csv --out audit.csv'));
  console.log('');
}

async function run(argv = [], opts = {}) {
  const o = parseArgs(argv);
  // Unchanged default: open the browser at the Logs tab.
  if (!o.json && !o.terminal) return require('./launch').run(argv, { tab: 'logs' });
  const data = await fetchRows(o);
  if (o.json) { console.log(JSON.stringify(data, null, 2)); return; }
  renderTable(data);
}

// `storeHoles` and `renderTable` are exported for the SAME reason reports.js exports
// `renderReport`: so cli/test/peek.test.js can drive the REAL renderer over a fixture
// instead of re-implementing its rules. A second implementation of "what counts as an
// unaccounted segment" is exactly the drift these counters exist to prevent.
module.exports = { run, parseArgs, localRows, renderTable, storeHoles, HEAD_LINES };
