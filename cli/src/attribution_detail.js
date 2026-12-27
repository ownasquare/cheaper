'use strict';
// `cheaper features explain <id>` and `cheaper chats` — the two views that print one thing in
// full. PURE, like attribution_render.js. Every number below is read from the gateway's own
// feature row; nothing is recomputed here, so the verdict logic stays in one language (Python).

const F = require('./attribution_fmt');
const PR = require('./plain_reasons');
const { NOTICE, VALUE_LABEL, titleOf, words } = require('./attribution_render');

// Spec 009, FR-042: what the gateway writes as a code is read here as words. `--json` keeps the
// codes; a code that is not in a table is shown with its underscores turned into spaces.
const ACTION = {
  keep: 'keep it on', tune: 'tune it', turn_off: 'turn it off', try_on: 'try turning it on', leave_off: 'leave it off',
  wait: 'wait for more data', fix_plumbing: 'fix how Cheaper reaches it', fix_booking: 'fix how its figures are recorded',
  fix_events: 'fix its event records', investigate: 'look into it', make_measurable: 'make it measurable',
  try_in_shadow: 'try it in shadow mode', collect_more: 'collect more data', none: 'nothing to do'
};
const CONFIDENCE = { confirmed: 'confirmed', candidate: 'likely, not yet confirmed', none: 'none yet' };
// What holds a feature back from being removed: each is a thing still missing, or the reason the verdict
// does not allow removal.
const BLOCKER = {
  min_days: 'too few days observed', min_age: 'too new', min_chats: 'too few chats', min_active_days: 'too few active days',
  instr_v: 'records from an older counter version', codec_v: 'records in another format',
  unknown_actions: 'actions Cheaper does not know', uncalibrated: 'an estimate that is not calibrated yet',
  bad_input: 'records that could not be read', blocked: 'it needs a fix first', waiting: 'it is still waiting for data',
  inactive: 'it is off or not wired', unmeasured: 'it cannot be measured', contributing: 'it is contributing',
  not_sunset_code: 'its verdict does not allow removal'
};
const inWords = (table, key) => (Object.prototype.hasOwnProperty.call(table, F.clean(key)) ? table[F.clean(key)] : words(key));

// FR-036: stand-down codes by class, four texts, the counts of one class added.
function standDownLine(a) {
  const total = {};
  const add = (klass, n) => { const t = PR.plainStandDown(klass); total[t] = (total[t] || 0) + (Number(n) || 0); };
  const s = a.skipped && typeof a.skipped === 'object' ? a.skipped : null;
  if (s && Object.keys(s).length) {
    Object.keys(s).forEach((k) => add(k, s[k]));
    // `skipped` carries plumbing, workload and unclassified; a stand-down for an error is only in the top list.
    (a.skip_top || []).filter((t) => t && t.class === 'error').forEach((t) => add('error', t.n));
  } else {
    (a.skip_top || []).filter((t) => t && typeof t === 'object').forEach((t) => add(t.class, t.n));
  }
  const parts = Object.keys(total).filter((t) => total[t] > 0).map((t) => t + ' ' + F.int(total[t]));
  return parts.length ? 'stood down on: ' + parts.join(' · ') : 'stood down on no call';
}

const bullets = (p, list, mark) => (list || []).map((t) => '      ' + mark + ' '
  + F.clean(typeof t === 'string' ? t : (t && t.text) || '')).filter((l) => l.trim().length > 2).map((l) => p.dim(l));

function renderExplain(row, payload, opts) {
  const p = F.palette(!!(opts && opts.color));
  const v = row.verdict;
  const L = [''];
  const head = (t) => L.push('', '  ' + p.bold(t));
  L.push('  ' + p.amber('cheaper features explain ') + p.bold(F.clean(row.id)));
  L.push('  ' + F.clean(row.label) + p.dim(' · group ' + words(row.group) + ' · origin ' + words(row.origin)));
  // The trait, the risk class and the books are in `--json`; they are bookkeeping, not an answer.
  L.push('  ' + p.dim('state now: ' + words(row.state_now) + ' (source: ' + words(row.source) + ')'));
  head('Verdict');
  if (!v) {
    L.push('    ' + p.dim('warming') + '  The gateway is still reading its ledger for this feature; run this again in a minute.');
  } else {
    // The code is printed once, in brackets, because `--verdict` takes it.
    L.push('    ' + titleOf(row) + ' [' + F.clean(v.code) + '] · what to do: ' + inWords(ACTION, v.action) + ' · confidence: '
      + inWords(CONFIDENCE, v.confidence) + (v.since ? ' · since ' + F.clean(v.since) : ''));
    for (const l of F.wrap(v.label, 100, 4)) L.push(l);
    L.push('    sunset candidate: ' + (v.sunset_candidate ? 'yes' : 'no')
      + ((v.sunset_blockers || []).length ? ' (held back by: ' + v.sunset_blockers.map((b) => inWords(BLOCKER, b)).join(', ') + ')' : ''));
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
    if (fr) L.push('    acted on ' + F.pct(fr.point) + ' of the calls it could work on (95% interval ' + F.pct((fr.wilson95 || [])[0]) + ' to '
      + F.pct((fr.wilson95 || [])[1]) + ')' + (F.finite(a.zero_upper95) ? ' · it never acted: under ' + F.pct(a.zero_upper95) + ' at 95%' : ''));
    L.push('    ' + standDownLine(a));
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
      if ((u.basis || []).length) L.push('    basis: ' + u.basis.map(words).join(', '));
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
  L.push(`    apply ${words(gr.apply)} · value ${words(gr.value)} · overhead ${words(gr.overhead)} · quality ${words(gr.quality)} (answer quality is measured in the lab only)`);
  const lab = row.lab;
  if (lab) {
    L.push(`    lab result: ${lab.evidence ? 'present' : 'none'}${lab.stale ? ' (stale)' : ''} · lab check that the feature fires: ${words(lab.positive_control)}`);
    if (lab.evidence) L.push('    a lab result is shown on lab tasks built to trigger the feature, not on your traffic');
  }
  // The thresholds the verdict was made with (spec 009, FR-042) are in `--json`, not in this text.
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
