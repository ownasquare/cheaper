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
const logsMod = require('../src/logs');
const monitor = require('../src/monitor');
const P = require('../src/plain_reasons');
const CORPUS = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'reason_corpus.json'), 'utf8'));
const strip = (s) => String(s).replace(/\x1b\[[0-9;]*m/g, '');
function capture(fn) {
  const lines = [];
  const orig = { log: console.log, clear: console.clear };
  console.log = (...a) => { lines.push(a.join(' ')); };
  console.clear = () => {};
  try { fn(); } finally { console.log = orig.log; console.clear = orig.clear; }
  return lines.map(strip).join('\n');
}

const FIX = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'attribution-features.json'), 'utf8'));
const SKIP = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'assets', 'gateway', 'app', 'skip_reasons.json'), 'utf8'));
const clone = (o) => JSON.parse(JSON.stringify(o));
const hoist = FIX.features.find((r) => r.id === 'hoist');

// FR-089: words a person must not read in terminal output. Whole words, any case. The list is the
// fixture that lane A's tests of the dashboard and the printed report read as well.
const INTERNAL = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'internal_words.json'), 'utf8')).words;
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
  return renderReport(q, { color: false, all: true }).join('\n') + '\n' + rows.map((r) => renderExplain(r, q, {}).join('\n')).join('\n');
};
// Feature ids are what one types, and the one bracket in `explain` holds the code `--verdict` takes.
function withoutAllowed(out, p) {
  let s = out;
  for (const r of p.features.concat(p.unregistered || [])) s = s.split(r.id).join('ID');
  return s.replace(/\[[a-z0-9_]+\]/g, '[CODE]');
}

test('the table names the family of each verdict, never its code', () => {
  const out = renderReport(FIX, { color: false, all: true }).join('\n');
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
    assert.ok(!line.includes(code), code + ' is printed\n' + line);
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
  const out = renderReport(p, { color: false, all: true }).join('\n');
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
  assert.ok(renderReport(p, { color: false, all: true }).join('\n').includes('g (left out of the ranking)'));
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

// ---- `cheaper logs` and `cheaper monitor` (T012, FR-036, FR-040, FR-041, FR-082, FR-083, FR-089) --------------
const NOW = Date.UTC(2026, 11, 21, 12);
function logRow(over) {
  return Object.assign({ ts: NOW, basis: 'measured', grain: 'call', source: 'claude-code', base: 'claude-opus-5-5', served: 'claude-haiku-5-5',
    decision: 'downgrade', in_tokens: 100, out_tokens: 50, baseline_usd: 0.5, actual_usd: 0.1, delta_usd: -0.4, unpriced_reason: '',
    reason: 'no escalation signal matched (0/2 moderate)', tier: 'haiku' }, over || {});
}
const logsText = (data) => capture(() => logsMod.renderTable(data));

test('logs: the first line is the heading and its note, and the plain reason stands under each row', () => {
  const out = logsText({ source: 'gateway', count: 2, rows: [
    logRow({}),
    logRow({ decision: 'kept', served: 'claude-opus-5-5', tier: 'passthrough', reason: 'auto-escalate: unambiguous risk term /\\bdeadlock\\b/; capped to requested \'haiku\' (upgrades disabled)' }),
  ] });
  const lines = out.split('\n').filter((l) => l.trim());
  assert.strictEqual(lines[0].trim(), 'cheaper logs  — Every recorded call, each at the price of its own day');
  assert.ok(out.includes('↳ Nothing hard was found in the request, so a low-cost model was chosen.'), out);
  assert.ok(out.includes('↳ Kept: the model you asked for was used.'), out);
  for (const raw of ['unambiguous', 'deadlock', 'auto-escalate', 'no escalation signal', 'SKU', 'priced at its own day and']) {
    assert.ok(!out.includes(raw), 'printed: ' + raw + '\n' + out);
  }
});

test('logs: a row without a reason says so, and a "no price" code is a sentence', () => {
  const out = logsText({ source: 'gateway', count: 3, rows: [
    logRow({ reason: '', tier: '' }),
    logRow({ reason: '', why: '', tier: '', unpriced_reason: 'non_2xx', baseline_usd: null, actual_usd: null, delta_usd: null }),
    logRow({ unpriced_reason: 'baseline_not_in_catalog', baseline_usd: null, delta_usd: null }),
  ] });
  assert.strictEqual(out.split('No reason was recorded.').length, 3, out);
  assert.ok(out.includes('↳ No price: the call did not succeed.'), out);
  assert.ok(out.includes('↳ No comparison: the price list has none for the model you asked for.'), out);
  assert.ok(!/non_2xx|non 2xx|no figure claimed|baseline_not_in_catalog/.test(out), out);
});

test('logs: a call read from a chat file reads from its stored class, with no size claimed', () => {
  const out = logsText({ source: 'local-store', total: 2, rows: [
    logRow({ reason: undefined, why: 'classified opus (v3)', tier: undefined, decision: 'routed' }),
    logRow({ reason: undefined, why: 'simple/short request', tier: undefined, decision: 'routed' }),
  ] });
  assert.ok(out.includes('↳ From your chat history: words that point to hard or risky work.'), out);
  assert.ok(out.includes('↳ Nothing hard was found in the request.') && !out.includes('low-cost model was chosen'), out);
  assert.ok(!out.includes('classified') && !out.includes('v3'), out);
});

test('logs and monitor: every entry of the list of real reasons prints a plain sentence and no internal word', () => {
  const rows = CORPUS.reasons.map((e) => logRow({ reason: e.reason, tier: e.tier, decision: e.tier === 'passthrough' ? 'kept' : 'downgrade' }));
  const outLogs = logsText({ source: 'gateway', count: rows.length, rows });
  const outMon = capture(() => monitor.render({ total: rows.length, downgrade_rate: 1, est_savings_pct: 1, by_tier: {}, counts: {},
    recent: CORPUS.reasons.slice(0, 10).map((e) => ({ ts: 1766300000, tier: e.tier, reason: e.reason })) }));
  assert.ok(outLogs.split('↳').length - 1 >= 116, 'one line under each of the entries: ' + (outLogs.split('↳').length - 1));
  assert.ok(outMon.split('\n').length > 10);
  for (const [name, out] of [['logs', outLogs], ['monitor', outMon]]) {
    assert.strictEqual(internalWord(out), undefined, name + ' prints an internal word: ' + internalWord(out));
    assert.ok(!/\w_\w/.test(out.split('\n').filter((l) => !/^\s*\d{4}-|^\s*\d+:\d+/.test(l)).join('\n').replace(/claude[\w.-]*|gateway|:\d+|time zone [\w\/+-]+/g, '')), name + ' prints a word with an underscore');
    assert.ok(!/ \/\\b|\\b\/|risk term|\(\?:/.test(out), name + ' prints a search pattern');
  }
  // The checker has teeth: a planted raw reason is caught.
  assert.ok(internalWord('x passthrough y') && /\\b/.test('\\bdeadlock\\b'));
});

test('logs: each store notice has its count and its sentence, from the reader and from the gateway', () => {
  const stats = { unreadable: 2, corrupt: 3, bad: 4, futureSchema: 5, partialTail: 6 };
  const want = P.plainStoreNotices(stats);
  assert.deepStrictEqual(logsMod.storeHoles({ store: { readStats: stats } }), want);
  assert.strictEqual(want.length, 5);
  const gw = logsMod.storeHoles({ fold: { quarantined: 7 }, read: { partial_tail: 1, future_schema: 2 } });
  assert.deepStrictEqual(gw, ['7 records are left out: they are not certain enough to count.',
    '2 records were written by a newer Cheaper and are not counted. Update it: npm i -g cheaper',
    'The last line of 1 file was still being written. It is read next time.']);
  assert.deepStrictEqual(logsMod.storeHoles({}), []);
  assert.deepStrictEqual(logsMod.storeHoles({ store: { readStats: {} } }), []);
  const out = logsText({ source: 'local-store', total: 0, rows: [], store: { readStats: stats } });
  for (const s of want) assert.ok(out.includes(s), s + '\n' + out);
  assert.ok(out.includes('No calls could be read in this range — see the notices above.'), out);
  assert.strictEqual(internalWord(out), undefined);
  // A capped count is said once, in words.
  const capped = logsText({ source: 'gateway', count: '20000+', count_capped: true, rows: [logRow({})] });
  assert.ok(capped.includes('More than 20,000 calls match. The exact number is not counted.'), capped);
  assert.ok(!logsText({ source: 'gateway', count: 1, rows: [logRow({})] }).includes('More than 20,000'));
});

// ---- start messages (T014, FR-043) ---------------------------------------------------------------------------
test('a failure message that names a log file: what happened, what to do, then the path, and never the log itself', () => {
  const l = P.failureLines('The gateway stopped right after it started.', 'run cheaper gateway start again.', '/home/x/.cheaper/gateway.log');
  assert.deepStrictEqual(l, ['The gateway stopped right after it started.', 'Next: run cheaper gateway start again.',
    'The log file is /home/x/.cheaper/gateway.log']);
  assert.deepStrictEqual(P.failureLines('Only a sentence.'), ['Only a sentence.']);
  assert.deepStrictEqual(P.failureLines('A', null, '/p'), ['A', 'The log file is /p']);
  // The messages of the three start files hold no path-first wording and read no file.
  const src = ['gateway.js', 'launch.js', 'autostart.js'].map((f) => fs.readFileSync(path.join(__dirname, '..', 'src', f), 'utf8'));
  assert.ok(src.every((s) => s.includes('failureLines')), 'each file builds its failure messages with failureLines');
  assert.ok(!/— see \$\{|c\.dim\('  Check the log:  '\)|exited immediately|could not restrict/.test(src.join('\n')), 'an old message shape is still there');
  assert.ok(!src.some((s) => /readFileSync\([^)]*(GATEWAY_LOG|logPath)/.test(s)), 'a start file reads a log file');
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
