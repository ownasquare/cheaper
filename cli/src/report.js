'use strict';
// `cheaper report` — a printable, plain-ASCII picture of spend, savings and tokens.
//
// A RENDERER, NOT A CALCULATOR. Every figure on screen comes from the per-call event
// store through the functions that already own it:
//   store.reportWindow     totals, coverage, suppression, events, unpriced counters
//   store.reportBreakdown  by served model, by content tier, by harness
//   store.reportTrend      by day (each call's own local day)
//   reports.claimState     value / withheld / not covered / absent — the ONE predicate
// The only arithmetic here is presentation: a percentage of two figures the store
// returned, bar lengths, and the input/output/cache token split, which is summed with
// derive.tokensOf over exactly the rows store.windowDisposition places in the window
// (the accumulators carry only a token TOTAL; cli/test/report.test.js pins that the split
// adds back up to it).
//
// TWO BASES, NEVER SUMMED. `measured` (the gateway saw the call) and `estimated`
// (reconstructed from a transcript) are rendered as separate blocks. Adding them is the
// triple-count derive.js::foldRows forbids.
//
// "WITHOUT CHEAPER" IS spent + saved, NOT acc.baseline. foldRows adds a row's baseline
// whether or not the row was eligible for credit, while `saved` sums only eligible rows'
// deltas, so `baseline - spent` is not `saved` whenever a user-chosen top-level turn ran
// below the session ceiling. `spent + saved` is the figure whose three lines reconcile
// when a reader subtracts them, so it is the one printed, and it is labelled.
//
// PRINTABLE. Plain mode is strictly 7-bit ASCII with no escape codes, so it pipes to a
// file, a printer or an email unchanged. Colour mode is the same text with ANSI colour
// added and nothing else, so the two can never tell different stories.

const store = require('./peek/store');
const periods = require('./peek/periods');
const { tokensOf } = require('./peek/derive');
const fmt = require('./peek/render');
const { claimState, suppressionNotes } = require('./reports');
const { CATALOG_AS_OF } = require('./peek/models');
const insightsLib = require('./insights');

const SCHEMA = 'cheaper.report/1';
const PERIOD_NAMES = ['today', '7d', '30d', 'month', 'all'];
const BASES = ['measured', 'estimated'];
const BASIS_LABEL = {
  measured: 'MEASURED  (seen by the Cheaper gateway)',
  estimated: 'ESTIMATED (rebuilt from local chat transcripts)',
};
const MAX_CHART_DAYS = 31;
const MIN_WIDTH = 60;
const MAX_WIDTH = 160;
const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;

// ---- arguments ----------------------------------------------------------------------

function parseArgs(argv) {
  const o = { period: null, from: null, to: null, json: false, plain: false,
              color: false, width: null, tz: null, errors: [] };
  const val = (a, i) => (a.includes('=') ? a.slice(a.indexOf('=') + 1) : argv[i + 1]);
  for (let i = 0; i < (argv || []).length; i++) {
    const a = argv[i];
    const eq = a.includes('=');
    if (a === '--json') o.json = true;
    else if (a === '--plain' || a === '--no-color') o.plain = true;
    else if (a === '--color') o.color = true;
    else if (a === '--weekly') o.period = o.period || '7d';
    else if (a === '-p' || a === '--period' || a.startsWith('--period=')) {
      o.period = String(val(a, i) || '').toLowerCase(); if (!eq) i++;
    } else if (a === '--from' || a.startsWith('--from=')) { o.from = val(a, i); if (!eq) i++; }
    else if (a === '--to' || a.startsWith('--to=')) { o.to = val(a, i); if (!eq) i++; }
    else if (a === '--width' || a.startsWith('--width=')) {
      o.width = parseInt(val(a, i), 10); if (!eq) i++;
    } else if (a === '--tz' || a.startsWith('--tz=')) { o.tz = val(a, i); if (!eq) i++; }
    else if (PERIOD_NAMES.includes(String(a).toLowerCase()) && !o.period) o.period = a.toLowerCase();
    else o.errors.push(`unknown option: ${a}`);
  }
  if (o.period && !PERIOD_NAMES.includes(o.period)) {
    o.errors.push(`unknown period "${o.period}" (use ${PERIOD_NAMES.join(', ')}, or --from/--to)`);
  }
  for (const k of ['from', 'to']) {
    if (o[k] !== null && !ISO_DAY.test(String(o[k]))) {
      o.errors.push(`--${k} must be a day written YYYY-MM-DD`);
    }
  }
  if (o.from && o.to && o.from > o.to) o.errors.push('--from is after --to');
  return o;
}

// ---- periods --------------------------------------------------------------------------

function dayKey(ms, tz) {
  const p = periods.zonedParts(ms, tz);
  return `${String(p.year).padStart(4, '0')}-${String(p.month).padStart(2, '0')}-`
    + String(p.day).padStart(2, '0');
}

// Half-open [from, to) local-day windows. 7d and 30d are the last N local calendar days
// INCLUDING today, built from the same zoned helpers periods.js uses for its named
// periods (periods.js itself is not edited: it has a Python twin under a parity gate).
function resolvePeriod(o, nowMs, tz) {
  if (o.from || o.to) {
    const lo = o.from || o.to;
    const hi = o.to || o.from;
    const [y1, m1, d1] = lo.split('-').map(Number);
    const [y2, m2, d2] = hi.split('-').map(Number);
    return { name: 'custom', label: lo === hi ? lo : `${lo} to ${hi}`, tz,
             from: periods.fromZoned(y1, m1, d1, 0, 0, 0, tz),
             to: periods.fromZoned(y2, m2, d2 + 1, 0, 0, 0, tz) };
  }
  const name = o.period || 'today';
  if (name === 'today' || name === 'month' || name === 'all') {
    const b = periods.periodBounds(name, nowMs, tz);
    const label = { today: 'Today', month: 'This month', all: 'All time' }[name];
    return { name, label, tz, from: b.from, to: b.to };
  }
  const n = name === '7d' ? 7 : 30;
  const p = periods.zonedParts(nowMs, tz);
  return { name, label: `Last ${n} days`, tz,
           from: periods.fromZoned(p.year, p.month, p.day - (n - 1), 0, 0, 0, tz),
           to: periods.fromZoned(p.year, p.month, p.day + 1, 0, 0, 0, tz) };
}

// Every local day in [from, to), capped. For an unbounded period the span is taken from
// the days the trend actually holds.
function daysOf(period, trendDays) {
  let from = period.from;
  let to = period.to;
  const known = trendDays.slice().sort();
  if (!Number.isFinite(from) || !Number.isFinite(to)) {
    if (!known.length) return { days: [], total: 0 };
    const [y1, m1, d1] = known[0].split('-').map(Number);
    const [y2, m2, d2] = known[known.length - 1].split('-').map(Number);
    from = periods.fromZoned(y1, m1, d1, 0, 0, 0, period.tz);
    to = periods.fromZoned(y2, m2, d2 + 1, 0, 0, 0, period.tz);
  }
  const p = periods.zonedParts(from, period.tz);
  const days = [];
  for (let i = 0; i < 4000; i++) {
    const ms = periods.fromZoned(p.year, p.month, p.day + i, 12, 0, 0, period.tz);
    if (ms >= to) break;
    days.push(dayKey(ms, period.tz));
  }
  return { days: days.slice(-MAX_CHART_DAYS), total: days.length };
}

// ---- the model (pure) ------------------------------------------------------------------

// The input/output/cache split for the rows the window holds. derive.tokensOf is the one
// reader of a stored row's token fields; nothing is priced here.
function tokenSplit(rows, from, to) {
  const mk = () => ({ input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 });
  const out = { measured: mk(), estimated: mk() };
  for (const r of rows) {
    if (store.windowDisposition(r, from, to) !== 'in') continue;
    const t = tokensOf(r);
    const s = out[r.conf === 'measured' ? 'measured' : 'estimated'];
    s.input += t.inFresh;
    s.output += t.outTok;
    s.cacheRead += t.cacheRead;
    s.cacheWrite += t.cacheCreate5m + t.cacheCreate1h + t.cacheCreate;
  }
  for (const b of BASES) {
    const s = out[b];
    s.total = s.input + s.output + s.cacheRead + s.cacheWrite;
  }
  return out;
}

// Build the whole report from rows. No I/O, no clock, no catalog reads beyond the ones
// the store functions make — so it can be driven over a fixture.
function build(rows, state, opts = {}) {
  const now = Number.isFinite(opts.now) ? opts.now : Date.now();
  const tz = opts.tz || Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  const period = resolvePeriod(opts.args || {}, now, tz);
  const all = rows || [];
  const window = store.reportWindow(all, period.from, period.to, { state });
  const breakdowns = {
    model: store.reportBreakdown(all, 'served', period.from, period.to),
    tier: store.reportBreakdown(all, 'tier', period.from, period.to),
    harness: store.reportBreakdown(all, 'harness', period.from, period.to),
  };
  const trend = store.reportTrend(all, 'day', period.from, period.to);
  const dated = trend.filter((t) => !t.undatable);
  const span = daysOf(period, dated.map((t) => t.bucket));
  const byDay = new Map(dated.map((t) => [t.bucket, t]));
  const model = {
    schema: SCHEMA,
    generated_at: now,
    catalog: { as_of: CATALOG_AS_OF },
    period: Object.assign({}, period,
      { from: Number.isFinite(period.from) ? period.from : null,
        to: Number.isFinite(period.to) ? period.to : null }),
    store_events: all.length,
    window,
    tokens: tokenSplit(all, period.from, period.to),
    breakdowns,
    // The store keeps no filesystem path, cwd or project name (emit.js FORBIDDEN_KEYS is
    // a privacy allowlist), so there is nothing to group by. Said, not omitted.
    project: { recorded: false,
               reason: 'The event store records no project or path (privacy allowlist), '
                 + 'so spend cannot be grouped by project.' },
    daily: {
      days: span.days.map((d) => byDay.get(d) || { bucket: d, absent: true }),
      total_days: span.total,
      undated: trend.find((t) => t.undatable) || null,
    },
  };
  model.insights = insightsLib.buildInsights(all, period, breakdowns);
  model.tips = all.length ? insightsLib.tips(model) : [];
  return model;
}

// ---- rendering (pure) ------------------------------------------------------------------

const ANSI = {
  amber: (s) => `\x1b[38;5;208m${s}\x1b[0m`,
  green: (s) => `\x1b[32m${s}\x1b[0m`,
  red: (s) => `\x1b[31m${s}\x1b[0m`,
  dim: (s) => `\x1b[2m${s}\x1b[0m`,
  bold: (s) => `\x1b[1m${s}\x1b[0m`,
};
const PLAIN = { amber: (s) => s, green: (s) => s, red: (s) => s, dim: (s) => s, bold: (s) => s };
const vis = (s) => String(s).replace(/\x1b\[[0-9;]*m/g, '').length;
const padR = (s, n) => String(s) + ' '.repeat(Math.max(0, n - vis(s)));
const padL = (s, n) => ' '.repeat(Math.max(0, n - vis(s))) + String(s);
function clip(s, n) {
  s = String(s);
  return s.length <= n ? s : (n <= 1 ? s.slice(0, n) : s.slice(0, n - 1) + '~');
}

// Token counts in 7-bit: render.js prints an em dash for a non-number.
function tok(n) { return Number.isFinite(Number(n)) ? fmt.tokens(Number(n)) : '-'; }
function pct(ratio) { return String(fmt.pctOf(ratio)).replace('—', '-'); }

// One money cell under the shared claim predicate. A withheld, not-covered or absent
// figure never prints as $0.00.
function moneyCell(win, basis, v, k) {
  const st = claimState(win, basis, v);
  if (st === 'withheld') return { text: 'withheld', col: k.amber, st };
  if (st === 'not_covered') return { text: 'not covered', col: k.dim, st };
  if (st !== 'value') return { text: '-', col: k.dim, st };
  const m = fmt.money(v);
  if (m === null) return { text: '-', col: k.dim, st: 'absent' };
  return { text: m, col: Number(v) < 0 ? k.red : k.green, st };
}

function bar(len, k, color) { return len > 0 ? color('#'.repeat(len)) : ''; }

function seenOf(win, basis) {
  const e = win && win.events ? Number(win.events[basis]) : NaN;
  return Number.isFinite(e) ? e : 0;
}

function renderTotals(m, k, W, L) {
  const win = m.window;
  for (const b of BASES) {
    if (!seenOf(win, b)) continue;
    const acc = win[b] || {};
    const spent = acc.spent;
    const saved = acc.saved;
    const both = Number.isFinite(Number(spent)) && Number.isFinite(Number(saved))
      && spent !== null && saved !== null;
    const without = both ? Number(spent) + Number(saved) : null;
    L.push('');
    L.push('  ' + k.bold(clip(BASIS_LABEL[b], W - 2)));
    L.push('  ' + k.dim(`${seenOf(win, b)} calls seen, ${Number(acc.calls) || 0} priced`));
    const line = (label, cell, tail) => {
      const t = '    ' + padR(label, 18) + padL(cell.col(cell.text), 12) + (tail || '');
      L.push(vis(t) <= W ? t : t.slice(0, W));
    };
    const sc = moneyCell(win, b, spent, k);
    const wc = moneyCell(win, b, without, k);
    const vc = moneyCell(win, b, saved, k);
    line('Spent', sc);
    line('Without Cheaper', wc, k.dim(W >= 80 ? '   (spent + saved)' : ''));
    let tail = '';
    if (vc.st === 'value' && without !== null && without > 0) {
      tail = '   ' + (Number(saved) < 0 ? k.red : k.green)(pct(Math.abs(saved) / without)
        + (Number(saved) < 0 ? ' more' : ' off'));
    }
    line(Number(saved) < 0 && vc.st === 'value' ? 'Cost MORE' : 'Saved', vc, tail);
    const t = m.tokens[b];
    const parts = [`in ${tok(t.input)}`, `out ${tok(t.output)}`,
                   `cache read ${tok(t.cacheRead)}`, `cache write ${tok(t.cacheWrite)}`];
    let tl = '    ' + padR('Tokens', 18);
    for (const p of parts) {
      if (vis(tl) + p.length + 2 > W) { L.push(tl.replace(/\s+$/, '')); tl = ' '.repeat(22); }
      tl += p + '  ';
    }
    L.push(tl.replace(/\s+$/, ''));
  }
}

function renderBreakdown(title, groups, k, W, L) {
  for (const b of BASES) {
    const rows = (groups || []).filter((g) => g.events && Number(g.events[b]) > 0);
    if (!rows.length) continue;
    L.push('');
    L.push('  ' + k.bold(title) + k.dim(` - ${b}`));
    const totalTok = rows.reduce((s, g) => s + (Number(g[b] && g[b].tokens) || 0), 0);
    // Below 80 columns the spent column goes, so the name stays readable.
    const showSpent = W >= 80;
    const fixed = 7 + (showSpent ? 11 : 0) + 11 + 6 + 2;
    const nameW = Math.max(14, Math.min(28, W - 2 - fixed - 12));
    const barW = Math.max(6, W - (2 + nameW + fixed));
    L.push('  ' + k.dim(padR('name', nameW) + padL('calls', 7)
      + (showSpent ? padL('spent', 11) : '')
      + padL('saved', 11) + padL('tok%', 6) + '  share'));
    for (const g of rows.slice(0, 10)) {
      const acc = g[b] || {};
      const cell = { status: g.dollars_suppressed ? 'suppressed' : 'ok',
                     dollars_suppressed: g.dollars_suppressed === true,
                     measured: g.measured, estimated: g.estimated, events: g.events,
                     unpricedCalls: g.unpricedCalls, unpriced_calls: g.unpriced_calls };
      const sp = moneyCell(cell, b, acc.spent, k);
      const sv = moneyCell(cell, b, acc.saved, k);
      const share = totalTok > 0 ? (Number(acc.tokens) || 0) / totalTok : NaN;
      const len = Number.isFinite(share) ? Math.round(share * barW) : 0;
      const line = '  ' + padR(clip(g.key, nameW - 1), nameW) + padL(String(g.events[b]), 7)
        + (showSpent ? padL(sp.col(sp.text), 11) : '') + padL(sv.col(sv.text), 11)
        + padL(Number.isFinite(share) ? pct(share) : '-', 6) + '  '
        + bar(Math.max(share > 0 ? 1 : 0, len), k, k.amber);
      L.push(line.replace(/\s+$/, ''));
    }
    if (rows.length > 10) L.push('  ' + k.dim(`... and ${rows.length - 10} more`));
  }
}

function renderDaily(m, k, W, L) {
  const days = m.daily.days;
  if (!days.length) return;
  for (const b of BASES) {
    if (!days.some((d) => !d.absent && d.events && Number(d.events[b]) > 0)) continue;
    L.push('');
    L.push('  ' + k.bold('Saved by day') + k.dim(` - ${b}, each call's own local day`));
    if (m.daily.total_days > days.length) {
      L.push('  ' + k.dim(`showing the last ${days.length} of ${m.daily.total_days} days`));
    }
    const valOf = (d) => {
      if (d.absent || !d.events || !(Number(d.events[b]) > 0)) return undefined;
      const st = claimState(d, b, d[b] ? d[b].saved : null);
      if (st === 'withheld') return null;
      return st === 'value' ? Number(d[b].saved) : undefined;
    };
    const vals = days.map(valOf);
    const max = Math.max(0, ...vals.filter((v) => typeof v === 'number').map(Math.abs));
    // Sparkline: one ASCII glyph per day. ' ' no calls, '?' withheld, '-' a loss.
    const ramp = '._-=+*#@';
    const spark = vals.map((v) => {
      if (v === undefined) return ' ';
      if (v === null) return '?';
      if (v < 0) return '-';
      if (max === 0) return '.';
      return ramp[Math.min(ramp.length - 1, Math.floor((v / max) * (ramp.length - 1)))];
    }).join('');
    L.push('  ' + k.dim('trend  ') + '[' + k.green(clip(spark, W - 12)) + ']');
    const barW = Math.max(8, W - (2 + 11 + 12 + 2));
    for (let i = 0; i < days.length; i++) {
      const d = days[i];
      const v = vals[i];
      let cell;
      let b2 = '';
      if (v === undefined) cell = k.dim('-');
      else if (v === null) cell = k.amber('withheld');
      else {
        cell = (v < 0 ? k.red : k.green)(fmt.money(v));
        const len = max > 0 ? Math.round((Math.abs(v) / max) * barW) : 0;
        b2 = bar(v === 0 ? 0 : Math.max(1, len), k, v < 0 ? k.red : k.green);
      }
      L.push(('  ' + padR(d.bucket, 11) + padL(cell, 10) + '  ' + b2).replace(/\s+$/, ''));
    }
  }
  const u = m.daily.undated;
  if (u) {
    const n = Number(u.unpricedCalls);
    L.push('  ' + k.amber('undated') + k.dim(` ${Number.isFinite(n) ? n : 'unknown'} call(s)`
      + ' could be placed on no day and are unpriced'));
  }
}

function renderInsights(m, k, W, L) {
  const ins = m.insights;
  const top = ins.top || { calls: [] };
  if (top.calls.length) {
    L.push('');
    L.push('  ' + k.bold('Costliest calls') + k.dim(' - no prompt text is stored, so calls are named by day, model and session'));
    const modelW = Math.max(14, Math.min(30, W - 50));
    L.push('  ' + k.dim(padR('day', 11) + padR('model', modelW) + padR('session', 10)
      + padL('tokens', 8) + padL('spent', 10) + '  basis'));
    for (const c of top.calls) {
      L.push(('  ' + padR(c.pday || '-', 11) + padR(clip(c.served, modelW - 1), modelW)
        + padR(c.sess, 10) + padL(tok(c.tokens), 8) + padL(fmt.money(c.spent) || '-', 10)
        + '  ' + k.dim(c.basis === 'measured' ? 'meas' : 'est')).replace(/\s+$/, ''));
    }
    if (top.unpriced) L.push('  ' + k.dim(`${top.unpriced} unpriced call(s) could not be ranked`));
  }
  const hs = ins.harnesses || [];
  const cache = ins.cache || { harness: [] };
  if (hs.length || cache.harness.length) {
    L.push('');
    L.push('  ' + k.bold('Harnesses compared') + k.dim(' - spend per priced call, and prompt-cache hit rate'));
    L.push('  ' + k.dim(padR('harness', 16) + padR('basis', 6) + padL('calls', 7) + padL('$/call', 10)
      + padL('saved', 11) + padL('cache hit', 11)));
    const hit = new Map(cache.harness.map((h) => [h.key, h.hitRate]));
    for (const h of hs) {
      const saved = h.withheld ? k.amber('withheld') : (fmt.money(h.saved) || '-');
      const per = h.withheld || h.perCall === null ? '-' : (fmt.money(h.perCall) || '-');
      const hr = hit.has(h.harness) && hit.get(h.harness) !== null ? pct(hit.get(h.harness)) : '-';
      L.push('  ' + padR(clip(h.harness, 15), 16) + padR(h.basis === 'measured' ? 'meas' : 'est', 6)
        + padL(String(h.seen), 7) + padL(per, 10) + padL(saved, 11) + padL(hr, 11));
    }
    if (cache.churn && cache.churn.length) {
      L.push('  ' + k.amber(`prefix churn: ${cache.churn.length} session(s)`)
        + k.dim(clip(` (${cache.churn.slice(0, 3).map((s) => s.key).join(', ')})`, W - 32)));
    }
  }
  const j = ins.jumps || { sessions: [] };
  if (j.sessions.length) {
    L.push('');
    L.push('  ' + k.bold('Cost jumps') + k.dim(clip(` - a call >= ${j.factor}x its session median and >= $${j.minUsd.toFixed(2)}`, W - 14)));
    for (const s of j.sessions.slice(0, 5)) {
      L.push('  ' + padR(s.sess, 10) + padR(clip(s.harness, 13), 14)
        + k.dim(`${s.jumps} jump(s) in ${s.calls} calls, median `) + (fmt.money(s.median) || '-')
        + k.dim(', max ') + k.red(fmt.money(s.max) || '-'));
    }
  }
  if ((m.tips || []).length) {
    L.push('');
    L.push('  ' + k.bold('Tips'));
    for (const t of m.tips) for (const [i, s] of wrap(t, W - 2, '    ').entries()) L.push(i ? s : '  * ' + s.slice(4));
  }
}

function wrap(text, W, indent) {
  const out = [];
  let line = indent;
  for (const w of String(text).split(/\s+/)) {
    if (vis(line) + w.length + 1 > W && line.trim()) { out.push(line.replace(/\s+$/, '')); line = indent; }
    line += w + ' ';
  }
  if (line.trim()) out.push(line.replace(/\s+$/, ''));
  return out;
}

function render(m, opts = {}) {
  const W = Math.max(MIN_WIDTH, Math.min(MAX_WIDTH, Number(opts.width) || 80));
  const k = opts.color ? ANSI : PLAIN;
  const L = [];
  const p = m.period;
  const iso = (ms) => (ms === null ? 'open' : new Date(ms).toISOString().slice(0, 16).replace('T', ' '));
  L.push('');
  L.push('  ' + k.amber('cheaper report') + k.dim(clip(`  - ${p.label}`, W - 16)));
  L.push('  ' + k.dim(clip(`${iso(p.from)} to ${iso(p.to)} UTC, tz ${p.tz}`, W - 2)));
  L.push('  ' + k.dim(clip(`prices as of ${(m.catalog || {}).as_of}`, W - 2)));
  L.push('  ' + '='.repeat(W - 2));

  const win = m.window || {};
  if (!m.store_events) {
    L.push('');
    for (const s of wrap('No calls recorded yet. Cheaper writes one event per call when a '
      + 'chat ends (the savings tagline) or when the gateway routes a call.', W, '  ')) L.push(s);
    L.push('  ' + k.dim('Try: cheaper peek   (what your existing logs would have saved)'));
    L.push('');
    return L.join('\n');
  }
  if (win.status === 'not_covered') {
    L.push('');
    L.push('  ' + k.dim('not covered'));
    for (const s of wrap((win.notes || [])[0] || 'Cheaper was not watching during this period.', W, '  ')) L.push(s);
    L.push('');
    return L.join('\n');
  }
  if (!seenOf(win, 'measured') && !seenOf(win, 'estimated')) {
    L.push('');
    L.push('  No calls in this period.' + k.dim(clip('  Try a longer one: -p 30d or -p all', W - 27)));
    L.push('');
    return L.join('\n');
  }

  renderTotals(m, k, W, L);
  renderBreakdown('By model', m.breakdowns.model, k, W, L);
  renderBreakdown('By tier', m.breakdowns.tier, k, W, L);
  renderBreakdown('By harness', m.breakdowns.harness, k, W, L);
  L.push('');
  L.push('  ' + k.bold('By project') + k.dim(' - not recorded'));
  for (const s of wrap(m.project.reason, W, '  ')) L.push(k.dim(s));
  renderDaily(m, k, W, L);
  if (m.insights) renderInsights(m, k, W, L);

  const notes = suppressionNotes(win).slice();
  if (notes.length) {
    L.push('');
    for (const n of notes) for (const s of wrap('note: ' + n, W, '  ')) L.push(k.dim(s));
  }
  L.push('');
  for (const s of wrap('Measured and estimated are separate totals and are never added '
    + 'together. "withheld" means calls were seen but too little could be priced to '
    + 'claim a figure; it is not $0.00.', W, '  ')) L.push(k.dim(s));
  L.push('');
  // Hard guarantee: nothing wider than the terminal, nothing outside 7-bit ASCII.
  return L.map((s) => (vis(s) > W ? s.slice(0, W) : s)).join('\n')
    .replace(/[^\x00-\x7e]/g, '?');
}

// ---- entry point ---------------------------------------------------------------------

function wantColor(o, stream, env) {
  if (o.plain || o.json) return false;
  if (env.NO_COLOR !== undefined && env.NO_COLOR !== '') return false;
  if (o.color) return true;
  return !!(stream && stream.isTTY);
}

function run(argv = [], io = {}) {
  const out = io.stdout || process.stdout;
  const env = io.env || process.env;
  const o = parseArgs(argv);
  if (o.errors.length) {
    (io.stderr || process.stderr).write(o.errors.map((e) => 'cheaper report: ' + e).join('\n')
      + '\nUsage: cheaper report [-p today|7d|30d|month|all] [--from YYYY-MM-DD --to YYYY-MM-DD]'
      + ' [--plain|--json] [--width N]\n');
    process.exitCode = 2;
    return null;
  }
  store.ensureLegacyImported();
  const { rows } = store.readRows({});
  const state = store.loadState();
  const m = build(rows, state, { now: io.now, tz: o.tz, args: o });
  if (o.json) { out.write(JSON.stringify(m, null, 2) + '\n'); return m; }
  const width = o.width || (out.isTTY && out.columns) || 80;
  out.write(render(m, { width, color: wantColor(o, out, env) }) + '\n');
  return m;
}

module.exports = { run, build, render, parseArgs, resolvePeriod, tokenSplit, wantColor,
                   SCHEMA, PERIOD_NAMES };
