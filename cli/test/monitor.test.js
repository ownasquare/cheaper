'use strict';
// `cheaper monitor --terminal` prints every exclusion counted in `counts.unpriced`
// (generic over the dict's keys) plus, separately, `counts.billed_top_missing` — the
// priced rows the vs-all-frontier baseline could not cover. Both are EXCLUSIONS and the
// project rule is that every exclusion is counted AND visible, never a silently
// shrinking denominator.

const test = require('node:test');
const assert = require('node:assert');
const monitor = require('../src/monitor');

function captureRender(m) {
  const lines = [];
  const origLog = console.log;
  const origClear = console.clear;
  console.log = (...args) => { lines.push(args.join(' ')); };
  console.clear = () => {};
  try {
    monitor.render(m);
  } finally {
    console.log = origLog;
    console.clear = origClear;
  }
  // Strip ANSI escapes so substring assertions don't have to know about color codes.
  return lines.map((l) => l.replace(/\x1b\[[0-9;]*m/g, '')).join('\n');
}

function baseMetrics(overrides) {
  return Object.assign({
    total: 10, downgrade_rate: 50, est_savings_pct: 40,
    by_tier: {}, counts: {}, recent: [],
  }, overrides);
}

test('monitor prints every counts.unpriced reason generically, including undatable', () => {
  const out = captureRender(baseMetrics({
    counts: { unpriced: { estimated_usage: 2, non_2xx: 1, model_not_in_catalog: 0, undatable: 3 } },
  }));
  // model_not_in_catalog is 0 and must be OMITTED (the `.filter((k) => u[k])` guard) —
  // printing a reason with a zero count would misreport "we don't know" as an active
  // exclusion when nothing was actually excluded for that reason.
  assert.ok(out.includes('not priced:'), 'expected a "not priced:" line\n' + out);
  // Spec 009, FR-041: each group is named in words, from the gateway's own code.
  assert.ok(out.includes('2 calls (the provider did not report the tokens)'), out);
  assert.ok(out.includes('1 call (the call did not succeed)'), out);
  assert.ok(out.includes('3 calls (the call has no usable date)'), 'the undatable reason must be counted and visible\n' + out);
  assert.ok(!out.includes('price list has none for one of'), 'a zero-count reason must not be printed\n' + out);
  for (const code of ['estimated usage', 'non 2xx', 'undatable', 'model not in catalog']) {
    assert.ok(!out.includes(code), 'the code is not printed: ' + code + '\n' + out);
  }
});

test('monitor names a code nobody has described in a sentence, not as the code', () => {
  const out = captureRender(baseMetrics({ counts: { unpriced: { something_new_9: 2 } } }));
  assert.ok(out.includes('2 calls (no price could be worked out)'), out);
  assert.ok(!out.includes('something_new_9') && !out.includes('something new 9'), out);
});

test('monitor: recent calls show the plain sentence, and a kept call reads "kept"', () => {
  const raw = 'auto-escalate: unambiguous risk term /\\bdeadlock\\b/; capped to requested \'haiku\' (upgrades disabled)';
  const out = captureRender(baseMetrics({ recent: [
    { ts: 1766300000, tier: 'passthrough', reason: raw },
    { ts: 1766300001, tier: 'opus', reason: 'auto-escalate: unambiguous risk term /\\bdeadlock\\b/' },
    { ts: 1766300002, tier: 'haiku', reason: 'no escalation signal matched (0/2 moderate)' },
    { ts: 1766300003, tier: '', reason: '' },
  ] }));
  assert.ok(/kept {7,}Kept: the model you asked for was used\./.test(out), out);
  assert.ok(out.includes('Words in the request point to hard or risky work, so a strong model was chosen.'), out);
  assert.ok(out.includes('Nothing hard was found in the request, so a low-cost model was chosen.'), out);
  assert.ok(out.includes('not recorded') && out.includes('No reason was recorded.'), out);
  for (const bad of ['passthrough', 'unambiguous', 'deadlock', 'auto-escalate', 'no escalation signal']) {
    assert.ok(!out.includes(bad), 'raw text printed: ' + bad + '\n' + out);
  }
  assert.ok(out.split('\n').filter((l) => /Kept:|Words in|Nothing hard|No reason/.test(l)).length === 4, 'four rows were looked at');
});

test('monitor states counts.billed_top_missing — an exclusion from the all-frontier baseline', () => {
  const out = captureRender(baseMetrics({ counts: { billed_top_missing: 7 } }));
  assert.ok(out.includes('7 priced call(s) have no all-frontier'),
    'billed_top_missing must be counted and visible\n' + out);
  assert.ok(out.includes('vs-all-frontier baseline'), out);
});

test('monitor prints neither line when there is nothing to exclude', () => {
  const out = captureRender(baseMetrics({ counts: { unpriced: {}, billed_top_missing: 0 } }));
  assert.ok(!out.includes('not priced:'), out);
  assert.ok(!out.includes('all-frontier'), out);
});
