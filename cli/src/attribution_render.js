'use strict';
// `cheaper features` — the table. PURE: payload in, lines out, nothing printed here.
//
// What this view may and may not say (design-final section 7 and 8.6):
//   * a value figure is ALWAYS a range, always preceded by the word "estimated";
//   * the word "saved" never appears (the gateway's own labels do not use it either);
//   * nothing is added across features, and there is no total row;
//   * only a `measured` or `lab` grade may be coloured green, and colour is never the only
//     carrier of a verdict: the code is printed as text.

const F = require('./attribution_fmt');
const PR = require('./plain_reasons');

// Display only (spec 009, FR-036, FR-042): a word the gateway wrote with underscores is shown with
// spaces. `--json` keeps the raw value; feature ids are never passed through this.
const words = (s) => F.clean(s).replace(/_/g, ' ');

const FAMILIES = [
  ['contributing', 'Contributing', 'contributing'],
  ['lab_only', 'Shown by lab results only', 'shown by lab results only'],
  ['decide', 'Needs a decision', 'need a decision'],
  ['fix_first', 'Fix first', 'need fixing first'],
  ['unmeasured', 'Cannot be measured', 'cannot be measured'],
  ['waiting', 'Waiting for data', 'waiting for data'],
  ['inactive', 'Off or not wired', 'off or not wired'],
];

const NOTICE = 'Feature figures are estimates; they are never added to each other or to the routing figures. '
  + 'Answer quality is not measured here (lab only).';
// What a value range means, stated once above the table and again beside each range in `explain`.
const VALUE_LABEL = 'price range (estimator error not included)';
// Spec 009 T082: "API-equivalent" is said in words. It is the share of what the same calls would cost at the provider's
// own prices; the range is not a promise and leaves out the estimator's own error.
const LEGEND = 'Value is an estimate, shown as a range: a share of the API-equivalent spend, which is what the same calls would cost at the provider\'s own prices. It is a ' + VALUE_LABEL + '.';
// What "acted on" in the table means (the gateway calls it the fire rate: calls it did something on, out of calls it could work on).
// Two counts of "left out" (one for the list, one for the ranking) read as one number that disagrees with itself. They
// count different things, and this says so (spec 009 T082).
const RANK_SAID = 'The ranking is a separate list that orders only the features that have a result, so the two counts can differ.';
const ACTED_LEGEND ='Acted on is the share of the calls a feature could work on where it did something.';

// A lab result is evidence from tasks built to trigger the feature, not from this user's traffic,
// so it is never counted as "contributing" (critic change, 2026-12-21).
const familyOf = (row) => {
  const v = row && row.verdict;
  if (!v) return 'warming';
  return v.code === 'lab_effective' ? 'lab_only' : v.family;
};

// What the verdict chip says: the title of its family, never the code (the code stays in `--json`
// and, once, in brackets in `explain`).
const TITLE = {};
FAMILIES.forEach(([k, t]) => { TITLE[k] = t; });
function titleOf(row) {
  const f = familyOf(row);
  if (f === 'warming') return 'warming up';
  return Object.prototype.hasOwnProperty.call(TITLE, f) ? TITLE[f] : 'Other';
}

function chip(p, row) {
  const v = row.verdict;
  const t = titleOf(row);
  if (!v) return p.dim(t);
  const g = row.grade || {};
  const measured = g.value === 'measured' || g.value === 'lab';
  if (v.family === 'contributing') return measured ? p.green(t) : p.bold(t);
  if (v.family === 'decide') return p.amber(t);
  if (v.family === 'fix_first') return p.red(t);
  return p.dim(t);                         // unmeasured, waiting, inactive: neutral grey
}

function callsCell(row) {
  const e = row.exposure;
  if (!e || (!F.finite(e.seen_on) && !F.finite(e.seen_shadow))) return '— calls seen';
  return F.int((Number(e.seen_on) || 0) + (Number(e.seen_shadow) || 0)) + ' calls seen';
}

function fireCell(row) {
  const fr = row.action && row.action.fire_rate;
  return fr && F.finite(fr.point) ? 'acted on ' + F.pct(fr.point) : 'no rate yet';
}

// The only value figure in the table. No range means no sentence about value at all.
function spendCell(row) {
  if (!row.verdict) return '—';
  if (!row.effect) return 'no value record';
  const sf = row.effect.spend_fraction;
  if (!sf || !F.finite(sf.lo) || !F.finite(sf.hi)) return 'not priced';
  return 'estimated ' + F.pct(sf.lo) + ' to ' + F.pct(sf.hi) + ' of spend';
}

function sortRows(rows, rankIds) {
  const rank = new Map((rankIds || []).map((id, i) => [id, i]));
  return rows.slice().sort((a, b) => {
    const ra = rank.has(a.id) ? rank.get(a.id) : Infinity;
    const rb = rank.has(b.id) ? rank.get(b.id) : Infinity;
    if (ra !== rb) return ra < rb ? -1 : 1;
    return a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
  });
}

function windowText(scope) {
  const s = scope || {};
  if (s.from || s.to) return 'from ' + (s.from || 'the start') + ' to ' + (s.to || 'now');
  const w = s.window || 'all';
  return w === 'all' ? 'all time' : 'last ' + w;
}

function filterText(scope) {
  const f = (scope && scope.filters) || {};
  const out = Object.keys(f).filter((k) => f[k] && f[k] !== 'any').map((k) => k + '=' + words(f[k]));
  return out.length ? out.join(', ') : 'none';
}

function summaryLine(rows) {
  const n = {};
  let warming = 0;
  for (const r of rows) { const f = familyOf(r); if (r.verdict && r.verdict.code === 'not_wired') continue; if (f === 'warming') warming += 1; else n[f] = (n[f] || 0) + 1; }
  const parts = FAMILIES.filter(([k]) => n[k]).map(([k, , w]) => n[k] + ' ' + (k === 'inactive' ? 'off' : w));
  if (warming) parts.push(warming + ' still warming up');
  // FR-099: one sentence for how the counts relate, shared with the Features tab (plain_reasons.js). `not_wired` is
  // the gateway's verdict code for a feature nothing in the gateway calls; the other features are wired.
  const notWired = rows.filter((r) => r.verdict && r.verdict.code === 'not_wired').length;
  return PR.plainFeatureCounts(rows.length, notWired) + ' Of the ' + F.int(rows.length - notWired) + ' wired: '
    + (parts.join(', ') || 'none with a verdict yet') + '.';
}

// The three lines of the short view (spec 009 FR-097): how many features are on, which of them need a look, and
// what to type for the rest. "On" means the gateway gave the feature a verdict other than "off or not wired", or has
// not folded it yet; the count is read from the same family as the group titles, so it cannot disagree with them.
function plural(n, one, many) { return F.int(n) + ' ' + (n === 1 ? one : many); }

function attentionLines(rows, p) {
  const off = rows.filter((r) => familyOf(r) === 'inactive');
  const on = rows.length - off.length;
  const need = rows.filter((r) => ['decide', 'fix_first'].includes(familyOf(r)));
  const lines = [];
  lines.push('  ' + (rows.length ? plural(on, 'feature is on or has something to report', 'features are on or have something to report')
    + (off.length ? '; ' + plural(off.length, 'is', 'are') + ' off or not connected to the gateway, so ' + (off.length === 1 ? 'it is' : 'they are')
      + ' left out of this list.' : '.') : 'No features were reported.'));
  if (need.length) {
    const ids = need.slice(0, 8).map((r) => r.id).join(', ') + (need.length > 8 ? ', and ' + (need.length - 8) + ' more' : '');
    lines.push('  ' + p.amber(plural(need.length, 'feature needs', 'features need') + ' a look: ') + ids);
  } else if (rows.length) {
    lines.push('  ' + p.dim('No feature needs a decision or fixing.'));
  }
  return { lines, off: off.length };
}

function renderReport(payload, opts) {
  const o = opts || {};
  const p = F.palette(!!o.color);
  const rows = (payload.features || []).filter((r) => r && r.id);
  const unreg = (payload.unregistered || []).filter((r) => r && r.id);
  const cov = payload.coverage || {};
  const idW = Math.min(32, Math.max(10, ...rows.concat(unreg).map((r) => String(r.id).length)));
  const callW = Math.max(...rows.concat(unreg).map((r) => callsCell(r).length), 14);
  const lines = [''];
  lines.push('  ' + p.amber('cheaper features') + p.dim('  — what each feature did on your traffic'
    + ` (policy v${payload.policy_v})`));
  lines.push('  ' + p.dim('window: ' + windowText(payload.scope) + ' · filters: ' + filterText(payload.scope)
    + (payload.ranking && payload.ranking.rank_by ? ' · ranked by: ' + words(payload.ranking.rank_by) : '')));
  lines.push('  ' + summaryLine(rows));
  const att = o.all ? null : attentionLines(rows, p);
  if (att) lines.push(...att.lines);
  lines.push('  ' + p.dim(LEGEND));
  lines.push('  ' + p.dim(ACTED_LEGEND));
  if (F.finite(cov.calls_seen)) {
    // No calls at all is "No calls yet.", not "0 of 0" (spec 009 T082).
    lines.push('  ' + p.dim(Number(cov.calls_seen) === 0 ? 'No calls yet.' : F.int(cov.calls_with_attr) + ' of ' + F.int(cov.calls_seen)
      + ' calls have a record of what each feature did.'));
  }
  if (cov.cache && cov.cache.warm === false) {
    lines.push('  ' + p.amber('The gateway is still reading its ledger for the first time; run this again in a minute.'));
  }
  if (cov.row_caps && cov.row_caps.truncated) {
    lines.push('  ' + p.amber('The scan hit its row cap: figures cover the newest rows only.'));
  }
  const block = (title, list) => {
    if (!list.length) return;
    lines.push('', '  ' + p.bold(title) + p.dim('  (' + list.length + ')'));
    for (const r of list) {
      const title = titleOf(r);
      const tag = r.verdict && r.verdict.sunset_candidate ? '  ' + p.amber('sunset candidate') : '';
      lines.push('    ' + String(r.id).slice(0, idW).padEnd(idW) + '  ' + chip(p, r)
        + ' '.repeat(Math.max(1, 27 - title.length)) + callsCell(r).padStart(callW) + '  '
        + fireCell(r).padEnd(14) + '  ' + spendCell(r) + tag);
      const label = r.verdict ? r.verdict.label : 'The gateway is still reading its ledger for this feature.';
      for (const l of F.wrap(label, 100, 6)) lines.push(p.dim(l));
    }
  };
  for (const [fam, title] of FAMILIES) {
    // The short view leaves out the group that is off or not connected: it is one sentence above, and the rows
    // (one near-identical pair of lines each) are what made this command 700 lines long.
    if (!o.all && fam === 'inactive') continue;
    block(title, sortRows(rows.filter((r) => familyOf(r) === fam), (payload.ranking || {}).ids));
  }
  block('Still warming up', rows.filter((r) => familyOf(r) === 'warming'));
  block('Not in the registry (learned strategies, removed layers)', sortRows(unreg, []));
  const exAll = ((payload.ranking || {}).excluded || []);
  if (!o.all && exAll.length > 8) {
    // The short view counts them by reason: eight names and "343 more" is the same line the long list is made of.
    const by = new Map();
    for (const e of exAll) {
      const why = PR.plainRankSkip(F.clean(e.reason));
      by.set(why, (by.get(why) || 0) + 1);
    }
    const parts = [...by.entries()].sort((a, b) => b[1] - a[1]).map(([why, n]) => F.int(n) + (n === 1 ? ' feature (' : ' features (') + why + ')');
    lines.push('', '  ' + p.dim('Not in the ranking: ' + parts.join(', ') + '.'));
    lines.push('  ' + p.dim(RANK_SAID));
  }
  const ex = (o.all || exAll.length <= 8) ? exAll.slice(0, 8) : [];
  if (ex.length) {
    lines.push('', '  ' + p.dim('Not in the ranking: '
      + ex.map((e) => F.clean(e.id) + ' (' + PR.plainRankSkip(F.clean(e.reason)) + ')').join(', ')
      + (payload.ranking.excluded.length > ex.length ? ', and ' + (payload.ranking.excluded.length - ex.length) + ' more' : '')));
    lines.push('  ' + p.dim(RANK_SAID));
  }
  if ((o.notes || []).length) lines.push('', ...o.notes.map((n) => '  ' + p.dim(F.clean(n))));
  lines.push('', '  ' + p.dim(NOTICE));
  if (att && att.off) {
    lines.push('', '  ' + p.dim('The complete list also holds the features that are off or not connected.'));
    lines.push('  ' + p.dim('Run: ') + p.bold('cheaper features --all'));
  }
  lines.push('  ' + p.dim('One feature in detail: cheaper features explain <id>'), '');
  return lines;
}

module.exports = { renderReport, FAMILIES, NOTICE, VALUE_LABEL, LEGEND, ACTED_LEGEND, RANK_SAID, familyOf, titleOf, words, chip, callsCell, fireCell, spendCell, sortRows,
  windowText, filterText };
