'use strict';
// Spec 009, lane B: what a person reads in the terminal holds no internal word (FR-036, FR-042,
// FR-089). This file holds the part for `cheaper features` and `cheaper features explain` (T013);
// the parts for `cheaper logs`, `cheaper monitor` and the start messages are added to it by T012
// and T014.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { renderReport } = require('../src/attribution_render');
const { renderExplain } = require('../src/attribution_detail');

const FIX = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'attribution-features.json'), 'utf8'));
const SKIP = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'assets', 'gateway', 'app', 'skip_reasons.json'), 'utf8'));
const clone = (o) => JSON.parse(JSON.stringify(o));
const hoist = FIX.features.find((r) => r.id === 'hoist');

// FR-089: words a person must not read in terminal output. Whole words, any case. (The same list is
// used by the dashboard test of lane A; it is a fixture there.)
const INTERNAL = ['usage_source', 'sku', 'fold', 'quarantined', 'segment', 'tombstone', 'plumbing', 'unclassified', 'passthrough',
  'triage', 'floor', 'counterfactual', 'chat-grain', 'disjoint', 'instrumentation', 'positive control', 'non-2xx'];
const internalWord = (s) => INTERNAL.find((w) => new RegExp('(^|[^A-Za-z0-9_-])' + w.replace('-', '\\-') + '($|[^A-Za-z0-9_-])', 'i').test(s));

// The gateway's own sentences (labels, reasons, caveats) are its words, not this CLI's: replace them,
// so that what is scanned is only what the CLI itself writes.
function neutral(p) {
  const q = clone(p);
  for (const r of q.features.concat(q.unregistered || [])) {
    r.label = 'server label';
    if (r.verdict) {
      r.verdict.label = 'server verdict label';
      (r.verdict.reasons || []).forEach((x) => { x.text = 'server reason'; });
      r.verdict.caveats = (r.verdict.caveats || []).map(() => 'server caveat');
    }
  }
  return q;
}
const all = (p, extra) => {
  const q = neutral(p);
  const rows = q.features.concat(extra || []);
  return renderReport(q, { color: false }).join('\n') + '\n' + rows.map((r) => renderExplain(r, q, {}).join('\n')).join('\n');
};
// Feature ids are what one types, and the one bracket in `explain` holds the code `--verdict` takes.
function withoutAllowed(out, p) {
  let s = out;
  for (const r of p.features.concat(p.unregistered || [])) s = s.split(r.id).join('ID');
  return s.replace(/\[[a-z0-9_]+\]/g, '[CODE]');
}

test('the table names the family of each verdict, never its code', () => {
  const out = renderReport(FIX, { color: false }).join('\n');
  for (const r of FIX.features) {
    if (!r.verdict) continue;
    const line = out.split('\n').find((l) => l.includes('    ' + r.id + ' '));
    assert.ok(line, r.id);
    assert.ok(!line.includes(r.verdict.code), r.id + ': ' + line);
  }
  assert.ok(!out.includes('silent_inert') && !out.includes('blocked_plumbing') && !out.includes('never_on'), out);
  assert.ok(FIX.features.length >= 5, 'the scan had rows to look at');
});

test('explain prints the code once, in brackets, and the action, confidence and blockers in words', () => {
  const N = neutral(FIX);
  let looked = 0;
  for (const r of N.features) {
    if (!r.verdict) continue;
    looked += 1;
    const e = renderExplain(r, N, {}).join('\n');
    assert.strictEqual(e.split('[' + r.verdict.code + ']').length, 2, r.id + ' prints the code once in brackets\n' + e);
    assert.strictEqual(e.split(r.verdict.code).length, 2, r.id + ' prints the code nowhere else\n' + e);
    for (const raw of [r.verdict.action, r.verdict.confidence].concat(r.verdict.sunset_blockers || [])) {
      if (/_/.test(raw)) assert.ok(!e.includes(raw), r.id + ' prints ' + raw + '\n' + e);
    }
  }
  assert.ok(looked >= 4, 'rows looked at: ' + looked);
  const e = renderExplain(N.features.find((r) => r.id === 'prefix_fork'), N, {}).join('\n');
  assert.ok(e.includes('Fix first [blocked_plumbing] · what to do: fix how Cheaper reaches it · confidence: confirmed'), e);
  assert.ok(e.includes('held back by: it needs a fix first'), e);
});

test('98 stand-down codes give four texts, and the counts of one class are added', () => {
  const codes = Object.keys(SKIP.reasons);
  assert.ok(codes.length >= 90, 'codes: ' + codes.length);
  const seen = new Set();
  const classes = new Set();
  for (const code of codes) {
    const klass = SKIP.reasons[code].class;
    classes.add(klass);
    const row = clone(hoist);
    row.action.skipped = {};
    row.action.skip_top = [{ reason: code, class: klass, n: 1 }];
    const e = renderExplain(row, FIX, {}).join('\n');
    const line = e.split('\n').find((l) => l.includes('stood down on'));
    assert.ok(line, code);
    assert.ok(!e.includes(code) || code.length < 5, code + ' is printed\n' + line);
    seen.add(line.trim());
  }
  assert.ok(classes.size >= 3, 'the codes were of several classes: ' + [...classes]);
  assert.strictEqual(seen.size, 4, JSON.stringify([...seen], null, 1));
  // Two codes of one class are one line with one added count.
  const row = clone(hoist);
  row.action.skipped = {};
  row.action.skip_top = [{ reason: 'no_session', class: 'plumbing', n: 3 }, { reason: 'provider', class: 'plumbing', n: 4 },
    { reason: 'nothing_to_strip', class: 'workload', n: 2 }, { reason: 'x_y', class: 'error', n: 5 }, { reason: 'zzz', class: 'unclassified', n: 6 }];
  const e = renderExplain(row, FIX, {}).join('\n');
  assert.ok(e.includes('stood down on: Cheaper could not use it on this kind of request 7 · Nothing in the request for it to work on 2 · '
    + 'It failed and was skipped 5 · Other reason 6'), e);
  // With totals from the gateway, the totals are used and an error is added from the top list.
  const t = clone(hoist);
  t.action.skipped = { plumbing: 100, workload: 5, unclassified: 2 };
  t.action.skip_top = [{ reason: 'a', class: 'error', n: 9 }, { reason: 'no_session', class: 'plumbing', n: 100 }];
  assert.ok(renderExplain(t, FIX, {}).join('\n').includes('stood down on: Cheaper could not use it on this kind of request 100 · '
    + 'Nothing in the request for it to work on 5 · Other reason 2 · It failed and was skipped 9'));
  const none = clone(hoist);
  none.action.skipped = { plumbing: 0, workload: 0, unclassified: 0 };
  none.action.skip_top = [];
  assert.ok(renderExplain(none, FIX, {}).join('\n').includes('stood down on no call'));
});

test('the five ranking codes give five texts', () => {
  const p = clone(FIX);
  const codes = ['not_ranked_state', 'overhead_unmeasured', 'overhead_too_high', 'quality_not_measured', 'not_a_row'];
  p.ranking = { rank_by: 'low_risk', ids: ['hoist'], excluded: codes.map((c, i) => ({ id: 'f' + i, reason: c })) };
  const out = renderReport(p, { color: false }).join('\n');
  const line = out.split('\n').find((l) => l.includes('Left out of the ranking'));
  assert.ok(line, out);
  for (const t of ['no result to rank yet', 'its delay is not measured', 'it adds too much delay', 'its effect on answers is not measured', 'not readable']) {
    assert.ok(line.includes(t), t + ' in ' + line);
  }
  for (const c of codes) assert.ok(!out.includes(c), c + ' is printed');
  assert.ok(out.includes('ranked by: low risk') && !out.includes('low_risk'));
  assert.ok(!out.includes('instrumentation'), 'the header names no internal version');
  // A code nobody has described is still a sentence, not an underscore.
  p.ranking.excluded = [{ id: 'g', reason: 'something_new' }];
  assert.ok(renderReport(p, { color: false }).join('\n').includes('g (left out of the ranking)'));
});

test('apart from feature ids and the one bracket in explain, no word with an underscore is printed, and no internal word', () => {
  const p = allShapes();
  const out = all(p);
  const clean = withoutAllowed(out, neutral(p));
  const bad = clean.split('\n').filter((l) => /\w_\w/.test(l));
  assert.deepStrictEqual(bad, [], 'a word with an underscore:\n' + bad.join('\n'));
  assert.strictEqual(internalWord(clean), undefined, 'an internal word: ' + internalWord(clean));
  assert.ok(out.length > 4000 && out.includes('stood down on'), 'the scan read the output: ' + out.length);
  // The checkers themselves can fail.
  assert.ok(internalWord('it is a plumbing issue'));
  assert.ok(/\w_\w/.test(withoutAllowed('x skip_top y', { features: [] })));
});

// Rows of every shape the gateway sends: a verdict of each family, a row not folded yet, a row with no
// action block, one with lab and guardrail blocks, and an unregistered one.
function allShapes() {
  const p = clone(FIX);
  const lab = clone(hoist);
  Object.assign(lab, { id: 'lab_one', lab: { evidence: true, stale: true, positive_control: 'fired_ok' } });
  lab.grade = { apply: 'applies_often', value: 'lab', overhead: 'low_cost', quality: 'lab_only' };
  lab.guardrails = { kind: 'cache_read_share', n_applied: 1, n_other: 2, applied_share: 0.4, other_share: 0.6, breach: true };
  lab.verdict.action = 'a_new_action';
  lab.verdict.confidence = 'a_new_level';
  lab.verdict.sunset_blockers = ['a_new_blocker', 'min_days', 'instr_v'];
  if (lab.effect && lab.effect.value_usd) lab.effect.value_usd.basis = ['list_prices'];
  const warming = clone(hoist);
  Object.assign(warming, { id: 'fresh_layer', verdict: null });
  p.features.push(lab, warming);
  p.ranking = { rank_by: 'low_risk', ids: ['hoist'], excluded: [{ id: 'comment_strip', reason: 'overhead_too_high' }] };
  p.features[0].group = 'token_savings';
  p.features[0].origin = 'built_in';
  return p;
}
