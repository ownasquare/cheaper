'use strict';
// Insights for `cheaper report`: the costliest calls, cost-per-turn jumps, prompt-cache
// hit rate and prefix churn, harness comparison, and rule-based tips.
// Backlog items B9 (#116, #121, #122, #118) and B6 (#28, the terminal half of #120).
//
// PURE functions over the stored event rows. Each row's dollars come from
// derive.deriveRow, the one per-row pricing derivation, and the window is decided by
// store.windowDisposition, the same predicate reportWindow uses. Nothing is re-priced.
//
// WHAT IS NOT HERE, AND WHY:
//   - prompt text: the store never records it (emit.js privacy allowlist), so "costliest
//     prompts" (#116) is the costliest CALLS, identified by day, harness, model and a
//     session prefix;
//   - project (#114): no project or path is stored, for the same reason;
//   - largest context parts (#57): needs prompt content.

const store = require('./peek/store');
const { deriveRow, tokensOf } = require('./peek/derive');

const JUMP_FACTOR = 3;          // a call costing at least 3x its session's median...
const JUMP_MIN_USD = 0.05;      // ...and at least 5 cents, so pennies cannot "jump"
const JUMP_MIN_CALLS = 4;       // a median of fewer priced calls is noise
const CHURN_MIN_CALLS = 5;
const CHURN_SHARE = 0.6;        // >60% of calls wrote more cache than they read
const LOW_HIT_RATE = 0.5;

function inWindow(rows, from, to) {
  return (rows || []).filter((r) => store.windowDisposition(r, from, to) === 'in');
}

const basisOf = (r) => (r.conf === 'measured' ? 'measured' : 'estimated');
const sessOf = (r) => String(r.sess || (r.sessions && r.sessions[0]) || '').slice(0, 8) || '(none)';

function median(xs) {
  if (!xs.length) return null;
  const s = xs.slice().sort((a, b) => a - b);
  const m = Math.floor(s.length / 2);
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

// Top N calls by spend. A call whose served model has no published rate cannot be
// ranked and is counted, not dropped.
function topCalls(rows, from, to, n = 5) {
  const priced = [];
  let unpriced = 0;
  for (const r of inWindow(rows, from, to)) {
    const d = deriveRow(r);
    if (d.spent === null || d.spent === undefined) { unpriced += 1; continue; }
    priced.push({ pday: r.pday || null, ts: Number.isFinite(Number(r.ts)) ? Number(r.ts) : null,
                  harness: r.harness || '(unknown)', served: r.served || '(unknown)',
                  sess: sessOf(r), basis: basisOf(r), tokens: d.tokens, spent: d.spent });
  }
  priced.sort((a, b) => b.spent - a.spent || (a.ts || 0) - (b.ts || 0));
  return { calls: priced.slice(0, n), ranked: priced.length, unpriced };
}

// Sessions with a cost-per-turn jump: a priced call at least JUMP_FACTOR times the
// session's median priced call, and at least JUMP_MIN_USD.
function costJumps(rows, from, to) {
  const bySess = new Map();
  for (const r of inWindow(rows, from, to)) {
    const d = deriveRow(r);
    if (d.spent === null || d.spent === undefined) continue;
    const k = String(r.sess || '');
    if (!k) continue;
    if (!bySess.has(k)) bySess.set(k, []);
    bySess.get(k).push({ ts: Number(r.ts) || 0, spent: d.spent, harness: r.harness });
  }
  const out = [];
  for (const [k, calls] of bySess) {
    if (calls.length < JUMP_MIN_CALLS) continue;
    const med = median(calls.map((c) => c.spent));
    const jumps = calls.filter((c) => c.spent >= JUMP_MIN_USD
      && med !== null && c.spent >= JUMP_FACTOR * Math.max(med, 1e-9));
    if (!jumps.length) continue;
    out.push({ sess: k.slice(0, 8), harness: calls[0].harness || '(unknown)',
               calls: calls.length, median: med, jumps: jumps.length,
               max: Math.max(...jumps.map((j) => j.spent)) });
  }
  out.sort((a, b) => b.max - a.max);
  return { factor: JUMP_FACTOR, minUsd: JUMP_MIN_USD, minCalls: JUMP_MIN_CALLS, sessions: out };
}

// Prompt-cache hit rate = cache_read / (cache_read + cache_write + fresh input), the
// backlog's definition. Reported per harness and per session; null (never 0) when a
// group sent no input tokens at all.
function cacheStats(rows, from, to) {
  const groups = { harness: new Map(), session: new Map() };
  const mk = () => ({ calls: 0, read: 0, write: 0, fresh: 0, churnCalls: 0 });
  for (const r of inWindow(rows, from, to)) {
    const t = tokensOf(r);
    const write = t.cacheCreate5m + t.cacheCreate1h + t.cacheCreate;
    for (const [dim, key] of [['harness', r.harness || '(unknown)'], ['session', String(r.sess || '')]]) {
      if (dim === 'session' && !key) continue;
      const g = groups[dim];
      if (!g.has(key)) g.set(key, Object.assign(mk(), { harness: r.harness || '(unknown)' }));
      const s = g.get(key);
      s.calls += 1;
      s.read += t.cacheRead;
      s.write += write;
      s.fresh += t.inFresh;
      if (write > t.cacheRead) s.churnCalls += 1;
    }
  }
  const rate = (s) => {
    const den = s.read + s.write + s.fresh;
    return den > 0 ? s.read / den : null;
  };
  const harness = [...groups.harness].map(([key, s]) => Object.assign({ key, hitRate: rate(s) }, s))
    .sort((a, b) => b.calls - a.calls);
  const sessions = [...groups.session].map(([key, s]) => Object.assign(
    { key: key.slice(0, 8), hitRate: rate(s),
      churn: s.calls >= CHURN_MIN_CALLS && s.churnCalls / s.calls > CHURN_SHARE }, s));
  const churn = sessions.filter((s) => s.churn).sort((a, b) => b.write - a.write);
  const worst = sessions.filter((s) => s.hitRate !== null && s.calls >= CHURN_MIN_CALLS)
    .sort((a, b) => a.hitRate - b.hitRate).slice(0, 5);
  return { definition: 'cache_read / (cache_read + cache_write + fresh_input)',
           churnRule: `>= ${CHURN_MIN_CALLS} calls and > ${Math.round(CHURN_SHARE * 100)}% of `
             + 'calls wrote more cache than they read',
           harness, sessions: sessions.length, worst, churn };
}

// Harness comparison (#122): calls, spend, saved and spend per call, PER BASIS, read
// straight off the store's harness breakdown. Spend per call is the only division here.
function harnessComparison(breakdown) {
  const out = [];
  for (const g of breakdown || []) {
    for (const b of ['measured', 'estimated']) {
      const acc = g[b];
      const seen = g.events ? Number(g.events[b]) : 0;
      if (!(seen > 0) || !acc) continue;
      const calls = Number(acc.calls) || 0;
      const spent = acc.spent;
      out.push({ harness: g.key, basis: b, seen, priced: calls,
                 spent, saved: acc.saved, withheld: g.dollars_suppressed === true,
                 perCall: (spent !== null && spent !== undefined && calls > 0) ? spent / calls : null });
    }
  }
  return out;
}

// Rule-based tips (#118). Each tip names the fact that triggered it.
function tips(m) {
  const T = [];
  const w = m.window || {};
  const pct = (x) => `${Math.round(x * 100)}%`;
  const est = w.estimated || {};
  const meas = w.measured || {};
  if ((Number(w.events && w.events.estimated) > 0) && !(Number(w.events && w.events.measured) > 0)) {
    T.push('Every figure here is estimated from transcripts. Run `cheaper gateway start` and route '
      + 'your harness through it to measure real routing instead.');
  }
  // Only the two CATALOG reasons. A cache-state-indeterminate row is catalogued and a
  // refresh cannot price it (reports.js::suppressionNotes makes the same distinction).
  const why = w.unpriced || {};
  const noRate = (Number(why.served_not_in_catalog) || 0) + (Number(why.baseline_not_in_catalog) || 0);
  if (noRate > 0) {
    T.push(`${noRate} call(s) used a model with no published rate. `
      + 'Run `cheaper catalog refresh` so they can be priced.');
  }
  const models = (m.breakdowns && m.breakdowns.model) || [];
  for (const b of ['estimated', 'measured']) {
    const total = Number(w[b] && w[b].spent) || 0;   // the window's own figure
    const top = models.filter((g) => g[b] && Number.isFinite(Number(g[b].spent)))
      .sort((x, y) => y[b].spent - x[b].spent)[0];
    if (top && total > 0 && top[b].spent / total > 0.5 && /opus|fable|pro|sol|large/i.test(top.key)) {
      T.push(`${pct(top[b].spent / total)} of ${b} spend went to ${top.key}. Send sub-agent and `
        + 'search work to a cheaper tier (Cheaper\'s router does this when the gateway is on).');
      break;
    }
  }
  const ins = m.insights || {};
  const low = ((ins.cache && ins.cache.harness) || [])
    .filter((h) => h.hitRate !== null && h.hitRate < LOW_HIT_RATE && h.calls >= CHURN_MIN_CALLS);
  for (const h of low.slice(0, 2)) {
    T.push(`${h.key} reused only ${pct(h.hitRate)} of its input from the prompt cache. Keep the `
      + 'start of the prompt (system prompt, tools, instructions) identical between turns.');
  }
  const churn = (ins.cache && ins.cache.churn) || [];
  if (churn.length) {
    T.push(`${churn.length} session(s) rewrote their prompt cache on most calls (e.g. ${churn[0].key}). `
      + 'Something early in the prompt is changing every turn: a timestamp, a reordered tool list '
      + 'or an edited instruction.');
  }
  const jumps = (ins.jumps && ins.jumps.sessions) || [];
  if (jumps.length) {
    T.push(`${jumps.length} session(s) had a call costing ${JUMP_FACTOR}x or more than the session's `
      + `median (largest in ${jumps[0].sess}). Long pasted context or a runaway tool loop is the `
      + 'usual cause; start a fresh chat or compact.');
  }
  if (!T.length && (Number(est.calls) > 0 || Number(meas.calls) > 0)) {
    T.push('Nothing stands out this period.');
  }
  return T;
}

function buildInsights(rows, period, breakdowns) {
  return {
    top: topCalls(rows, period.from, period.to, 5),
    jumps: costJumps(rows, period.from, period.to),
    cache: cacheStats(rows, period.from, period.to),
    harnesses: harnessComparison(breakdowns && breakdowns.harness),
  };
}

module.exports = { topCalls, costJumps, cacheStats, harnessComparison, tips, buildInsights,
                   JUMP_FACTOR, JUMP_MIN_USD, JUMP_MIN_CALLS, CHURN_MIN_CALLS, CHURN_SHARE };
