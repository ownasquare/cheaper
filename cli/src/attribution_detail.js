'use strict';
// `cheaper features explain <id>` and `cheaper chats` — the two views that print one thing in
// full. PURE, like attribution_render.js. Every number below is read from the gateway's own
// feature row; nothing is recomputed here, so the verdict logic stays in one language (Python).

const F = require('./attribution_fmt');
const { NOTICE, VALUE_LABEL } = require('./attribution_render');

const bullets = (p, list, mark) => (list || []).map((t) => '      ' + mark + ' '
  + F.clean(typeof t === 'string' ? t : (t && t.text) || '')).filter((l) => l.trim().length > 2).map((l) => p.dim(l));

function renderExplain(row, payload, opts) {
  const p = F.palette(!!(opts && opts.color));
  const v = row.verdict;
  const L = [''];
  const head = (t) => L.push('', '  ' + p.bold(t));
  L.push('  ' + p.amber('cheaper features explain ') + p.bold(F.clean(row.id)));
  L.push('  ' + F.clean(row.label) + p.dim(' · group ' + F.clean(row.group) + ' · origin ' + F.clean(row.origin)));
  L.push('  ' + p.dim('state now: ' + F.clean(row.state_now) + ' (source: ' + F.clean(row.source) + ') · trait: '
    + F.clean(row.trait) + ' · risk class: ' + F.clean(row.risk) + ' · books: ' + F.clean(row.books)));
  head('Verdict');
  if (!v) {
    L.push('    ' + p.dim('warming') + '  The gateway is still reading its ledger for this feature; run this again in a minute.');
  } else {
    L.push('    ' + v.code + ' (' + v.family + ') · action: ' + F.clean(v.action) + ' · confidence: '
      + F.clean(v.confidence) + (v.since ? ' · since ' + F.clean(v.since) : ''));
    for (const l of F.wrap(v.label, 100, 4)) L.push(l);
    L.push('    sunset candidate: ' + (v.sunset_candidate ? 'yes' : 'no')
      + ((v.sunset_blockers || []).length ? ' (blocked by: ' + v.sunset_blockers.map(F.clean).join(', ') + ')' : ''));
    if ((v.reasons || []).length) { L.push('    reasons:'); L.push(...bullets(p, v.reasons, '-')); }
    if ((v.caveats || []).length) { L.push('    caveats:'); L.push(...bullets(p, v.caveats, '-')); }
  }
  const pr = (v && v.progress) || row.progress;
  head('Evidence needed');
  // Every have_X / need_X pair the gateway publishes (calls, chats, days), in its own order.
  const meter = pr ? Object.keys(pr).filter((k) => k.startsWith('have_') && F.finite(pr['need_' + k.slice(5)]))
    .map((k) => k.slice(5) + ' ' + F.int(pr[k]) + ' of ' + F.int(pr['need_' + k.slice(5)])) : [];
  L.push(meter.length ? '    ' + meter.join(', ') : '    ' + p.dim('no evidence meter for this verdict'));
  const e = row.exposure;
  if (e) {
    head('Exposure');
    L.push(`    seen on ${F.int(e.seen_on)} · seen in shadow ${F.int(e.seen_shadow)} · eligible ${F.int(e.eligible)} · chats ${F.int(e.chats)}`);
    if (F.finite(e.eligible_chats) || F.finite(e.active_days)) {
      L.push(`    eligible chats ${F.int(e.eligible_chats)} · active days ${F.int(e.active_days)}`);
    }
    L.push(`    days observed ${F.int(e.days_observed)} · days on ${F.int(e.days_on)} · first seen ${F.clean(e.first_seen) || '—'} · last seen ${F.clean(e.last_seen) || '—'}`);
  }
  const a = row.action;
  if (a) {
    head('What it did');
    L.push(`    applied ${F.int(a.applied)} · would apply ${F.int(a.would_apply)} · observed ${F.int(a.observed)} · no change ${F.int(a.no_change)} · errors ${F.int(a.errors)} · silent ${F.int(a.silent)}`);
    const fr = a.fire_rate;
    if (fr) L.push('    fire rate ' + F.pct(fr.point) + ' (95% interval ' + F.pct((fr.wilson95 || [])[0]) + ' to '
      + F.pct((fr.wilson95 || [])[1]) + ')' + (F.finite(a.zero_upper95) ? ' · never fired: under ' + F.pct(a.zero_upper95) + ' at 95%' : ''));
    const s = a.skipped || {};
    L.push(`    skipped by class: plumbing ${F.int(s.plumbing)} · workload ${F.int(s.workload)} · unclassified ${F.int(s.unclassified)}`);
    const top = (a.skip_top || []).map((t) => F.clean(t.reason) + ' (' + F.clean(t.class) + ') ' + F.int(t.n));
    if (top.length) L.push('    top skip reasons: ' + top.join(' · '));
  }
  head('Estimated value ' + p.dim('(this feature alone; never added to another feature)'));
  const ef = row.effect;
  if (!ef) L.push('    ' + p.dim('no value record for this feature'));
  else {
    const t = ef.tokens_avoided || {};
    L.push(`    tokens avoided: input ${F.int(t.in_tok)} · output ${F.int(t.out_tok)} · cache read ${F.int(t.cache_read)} · spent ${F.int(ef.tokens_spent)} · net ${F.int(ef.net_tokens)}`);
    const sf = ef.spend_fraction, u = ef.value_usd;
    L.push('    spend: ' + (sf && F.finite(sf.lo) && F.finite(sf.hi) ? 'estimated ' + F.pct(sf.lo) + ' to ' + F.pct(sf.hi)
      + ' of API-equivalent spend over ' + F.int(sf.n_ok) + ' successful calls, a ' + VALUE_LABEL : 'not priced'));
    if (u && F.finite(u.lo) && F.finite(u.hi)) {
      L.push('    dollars: estimated ' + F.usd(u.lo) + ' to ' + F.usd(u.hi) + ', a ' + VALUE_LABEL + (u.lo === u.hi ? ' (one figure at both bounds)' : '')
        + (F.finite(u.stored) ? ' · the layer\'s own booked figure, a cross-check: ' + F.usd(u.stored) : '')
        + ' · unpriced events ' + F.int(u.unpriced_events));
      if ((u.basis || []).length) L.push('    basis: ' + u.basis.map(F.clean).join(', '));
    }
  }
  const c = row.cost && row.cost.overhead_ms;
  if (c) { head('Cost'); L.push(`    overhead mean ${F.ms(c.mean)}${F.finite(c.p50) ? ' · p50 ' + F.ms(c.p50) : ''} · p95 ${F.ms(c.p95)} · measured on ${F.int(c.n)} calls · coverage ${F.finite(c.coverage) ? F.pct(c.coverage) : '—'}`); }
  const g = row.guardrails;
  if (g) {
    head('Guardrails');
    // Two shapes: the cache-read-share check (what the gateway publishes now) and the older error-rate check.
    if (g.kind === 'cache_read_share') {
      L.push(`    cache-read share of input tokens ${F.pct(g.applied_share)} on applied calls against ${F.pct(g.other_share)} on the others`
        + ` (${F.int(g.n_applied)} applied, ${F.int(g.n_other)} others; observational, not a cause) · ${g.breach ? 'BREACH' : 'no breach'}`);
    } else {
      L.push(`    error rate on applied calls ${F.pct(g.applied_err_rate)} against ${F.pct(g.other_err_rate)} on the others (${F.int(g.n_applied)} applied) · ${g.breach ? 'BREACH' : 'no breach'}`);
    }
  }
  const gr = row.grade || {};
  head('Grades');
  L.push(`    apply ${F.clean(gr.apply)} · value ${F.clean(gr.value)} · overhead ${F.clean(gr.overhead)} · quality ${F.clean(gr.quality)} (answer quality is measured in the lab only)`);
  const lab = row.lab;
  if (lab) {
    L.push(`    lab record: ${lab.evidence ? 'present' : 'none'}${lab.stale ? ' (stale)' : ''} · positive control: ${F.clean(lab.positive_control)}`);
    if (lab.evidence) L.push('    a lab result is shown on lab tasks built to trigger the feature, not on your traffic');
  }
  const th = Object.keys((payload && payload.thresholds) || {});
  if (th.length) {
    head('Thresholds ' + p.dim('(policy v' + F.clean(payload.policy_v) + ', fixed before any data was read)'));
    L.push('    ' + th.map((k) => F.clean(k) + ' ' + F.clean(payload.thresholds[k])).join(' · '));
  }
  L.push('', '  ' + p.dim(NOTICE), '');
  return L;
}

function renderChats(payload, opts) {
  const o = opts || {};
  const p = F.palette(!!o.color);
  const chats = (payload.chats || []).filter((c) => c && typeof c === 'object');
  const L = ['', '  ' + p.amber('cheaper chats') + p.dim('  — when each chat started and ended, as the gateway saw it')];
  if (!chats.length) { L.push('  No chats in this range.', ''); return L; }
  const rows = chats.map((c) => {
    const inferred = c.key_kind === 'inferred' ? '~' : '';
    return [inferred + F.stamp(c.start_ts, o.tz), inferred + F.stamp(c.end_ts, o.tz), F.duration(c.duration_s),
      F.ms(c.first_headers_ms) + ' to headers, ' + F.ms(c.first_total_ms) + ' total',
      (F.clean(c.harness) || 'unknown') + (c.harness_basis === 'inferred' ? ' (inferred)' : ''), F.int(c.calls)];
  });
  const head = ['START', 'END', 'DURATION', 'FIRST RESPONSE', 'HARNESS', 'CALLS'];
  const w = head.map((h, i) => Math.max(h.length, ...rows.map((r) => r[i].length)));
  const fmt = (r) => '  ' + r.map((cell, i) => (i === 5 ? cell.padStart(w[i]) : cell.padEnd(w[i]))).join('  ');
  L.push('', p.dim(fmt(head)), ...rows.map(fmt));
  if (chats.some((c) => c.key_kind === 'inferred')) L.push('', '  ' + p.dim('~ boundaries inferred from the gaps between calls (no session header).'));
  if (payload.next_cursor) L.push('  ' + p.dim('More chats exist than are listed: narrow the range with --from and --to.'));
  L.push('  ' + p.dim('Times are gateway-side, per call. No chat text is ever stored or shown.'), '');
  return L;
}

module.exports = { renderExplain, renderChats };
