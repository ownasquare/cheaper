'use strict';
// Spec 009, lane B, T011 (FR-030 to FR-038, FR-082, FR-084): the plain-reason functions.
//
// The list of real reasons is cli/test/fixtures/reason_corpus.json, made by
// cli/assets/gateway/tests/test_reason_corpus.py from the real writers. Every entry of it goes
// through plainReason here. The checks that matter most:
//   * each entry gets a sentence of its own (never the general one);
//   * no sentence names a size of model other than the one the call really got (the entry's
//     `tier`), and without a tier none names a size (a reason is cut after 300 characters, so
//     the outcome cannot be read from it);
//   * no internal word is left, and no raw text is repeated.
// Every "never" has a non-empty companion: the check also asserts that what it guards against
// was reachable, and a planted fault of each kind is caught.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const P = require('../src/plain_reasons');
const classify = require('../src/peek/classify');

const CORPUS = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'reason_corpus.json'), 'utf8'));
const SKIP = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'assets', 'gateway', 'app', 'skip_reasons.json'), 'utf8'));
const ROW_IDS = ['1', '2', '3', '4', '5', '6', '7', '8', '9', '9a', '9b', '9c', '9d', '10', '11', '12', '12a',
  '13', '14', '14a', '15', '16'];

// What a person must never read (FR-031, FR-089). Whole words, any case.
const WORDS = ['haiku', 'sonnet', 'opus', 'tier', 'passthrough', 'triage', 'floor', 'sku', 'cap', 'usage_source',
  'fold', 'quarantined', 'segment', 'tombstone', 'plumbing', 'unclassified', 'counterfactual', 'chat-grain',
  'disjoint', 'instrumentation', 'positive control', 'non-2xx'];
function internalProblem(s) {
  for (const w of WORDS) {
    if (new RegExp('(^|[^A-Za-z0-9_-])' + w.replace(/[-]/g, '\\-') + '($|[^A-Za-z0-9_-])', 'i').test(s)) return 'word: ' + w;
  }
  if (/[\\_;<>]/.test(s)) return 'a backslash, underscore, semicolon or tag';
  if (/\//.test(s)) return 'a slash (a pattern)';
  if (/\bv\d+\b/.test(s)) return 'a version';
  if (/\b(?:Error|Exception|Traceback)\b/.test(s)) return 'an exception text';
  return null;
}
// Which size of model a sentence names, if any.
function namedSize(s) {
  const m = /\b(strong|low-cost|mid-range) model was chosen/.exec(s);
  if (!m) return null;
  return { strong: 'opus', 'low-cost': 'haiku', 'mid-range': 'sonnet' }[m[1]];
}
function sizeProblem(texts, tier) {
  for (const t of texts) {
    const n = namedSize(t);
    if (n && n !== tier) return `"${t}" names ${n}, the call got ${tier || 'no size'}`;
  }
  return null;
}
const texts = (r) => [r.short].concat(r.details);

test('the list holds what the spec asks for, and is not empty', () => {
  assert.ok(CORPUS.reasons.length >= 100, 'entries: ' + CORPUS.reasons.length);
  assert.ok(CORPUS.reasons.filter((e) => e.from === 'call').length >= 80);
  assert.ok(CORPUS.reasons.filter((e) => e.cut).length >= 8);
  assert.strictEqual(CORPUS.unpriced.store.length, 7);
  assert.strictEqual(CORPUS.unpriced.metrics.length, 5);
  assert.ok(SKIP && Object.keys(SKIP.reasons).length >= 90);
});

test('every entry of the list gives its own sentence, short enough, with no internal word', () => {
  let n = 0;
  for (const e of CORPUS.reasons) {
    const r = P.plainReason({ reason: e.reason, tier: e.tier });
    assert.ok(r.short && r.short !== P.PLAIN_GENERAL && r.short !== P.PLAIN_NONE, `${e.id}: no sentence of its own: ${r.short}`);
    assert.ok(r.short.length <= 90, `${e.id}: ${r.short.length} characters`);
    assert.ok(r.details.length >= 1, `${e.id}: no details`);
    for (const t of texts(r)) assert.strictEqual(internalProblem(t), null, `${e.id}: ${internalProblem(t)} in "${t}"`);
    n += 1;
  }
  assert.strictEqual(n, CORPUS.reasons.length);
});

test('no sentence names another size than the one the call got', () => {
  let named = 0;
  for (const e of CORPUS.reasons) {
    const r = P.plainReason({ reason: e.reason, tier: e.tier });
    assert.strictEqual(sizeProblem(texts(r), e.tier), null, e.id);
    if (namedSize(r.short)) named += 1;
  }
  assert.ok(named >= 10, 'the check must have seen sentences that name a size: ' + named);
});

test('without a size of the call, no sentence names one (peek, and a row without a tier)', () => {
  for (const e of CORPUS.reasons) {
    for (const row of [{ reason: e.reason }, { reason: e.reason, tier: '' }, { reason: e.reason, tier: null }]) {
      const r = P.plainReason(row);
      assert.strictEqual(sizeProblem(texts(r), ''), null, e.id);
      assert.ok(texts(r).every((t) => !namedSize(t)), e.id);
    }
  }
});

test('a planted wrong size is caught', () => {
  assert.ok(sizeProblem(['Nothing hard was found in the request, so a low-cost model was chosen.'], 'opus'));
  assert.strictEqual(sizeProblem(['Nothing hard was found in the request, so a low-cost model was chosen.'], 'haiku'), null);
  // A planted fault in the table itself: a row that names the wrong size is reported on the real list.
  const row = P.PLAIN_ROWS.filter((r) => r.id === '12')[0];
  const saved = row.need;
  try {
    row.need = 'haiku';
    let bad = 0;
    for (const e of CORPUS.reasons) {
      if (sizeProblem(texts(P.plainReason({ reason: e.reason, tier: e.tier })), e.tier)) bad += 1;
    }
    assert.ok(bad >= 1, 'the planted fault was not seen');
  } finally { row.need = saved; }
});

test('the 22 rows of the table, in order, each with its own sentence', () => {
  const cases = [
    ['1', 'requested model is a \'openai\' model and this route map serves \'anthropic\' -- cross-vendor substitution refused, passthrough', 'passthrough', 'Kept: Cheaper did not swap it for another company\'s model.'],
    ['1', 'x is a family, not Google: never re-routed', '', 'Kept: Cheaper did not swap it for another company\'s model.'],
    ['2', 'kimi-k2.7-code is a Kimi K2-series model: closed to new accounts 2026-10-31. Use kimi-k3.1-pro.', 'passthrough', 'Not sent: the company is retiring this model.'],
    ['3', 'no escalation signal matched (0/2 moderate); refused: Coding Plan bans direct API calls', 'passthrough', 'Not sent: your plan does not cover this request, or its limit is used up.'],
    ['4', 'no configured model is both cheaper than requested and at/above the \'opus\' quality floor -- passthrough', 'passthrough', 'Kept: no model was known to be both cheaper and strong enough.'],
    ['4', 'target \'x\' is not provably cheaper on the reviewed catalog', 'passthrough', 'Kept: no model was known to be both cheaper and strong enough.'],
    ['4', 'gemini-4-neon costs $4.5 > requested gemini-4-hydrogen $3 per 1M/1M basket -- passthrough', 'passthrough', 'Kept: no model was known to be both cheaper and strong enough.'],
    ['5', 'no escalation signal matched (0/2 moderate); meta_fallback: quota exhausted on anthropic, substituted meta/llama-4-scout', 'haiku', 'Your quota ran out, so another company\'s model answered, as your settings allow.'],
    ['6', 'hf: pinned to the cheapest live provider \'acme/x\' in today\'s price sheet -- no saving claimed', 'passthrough', 'Same model, sent to the company with the lowest listed price.'],
    ['7', 'orchestrate: handoff 400 recorded, falling back to sequential gemini-4-carbon high', 'opus', 'Google\'s Orchestrator was not available, so a Gemini model was used.'],
    ['8', 'meta_fallback is off -- passthrough', 'passthrough', 'Kept: the model you asked for was used.'],
    ['8', 'requested model is already a Meta model -- nothing to substitute', '', 'Kept: the model you asked for was used.'],
    ['8', 'no escalation signal matched (0/2 moderate); open-weight q kept as requested (provider chosen by price)', 'haiku', 'Kept: the model you asked for was used.'],
    ['8', 'K3 advised (max-effort) but the caller named kimi-k3.1-pro and upgrades are disabled -- kept', 'sonnet', 'Kept: the model you asked for was used.'],
    ['8', 'auto-escalate: unambiguous risk term /\\bdeadlock\\b/', 'passthrough', 'Kept: the model you asked for was used.'],
    ['9', 'orchestrate: request names the Orchestrator; planner=gemini-4-carbon', 'opus', 'Kept: you asked for Google\'s Orchestrator.'],
    ['9a', 'no escalation signal matched (0/2 moderate); raised to min_tier \'sonnet\'', 'sonnet', 'Your settings do not allow a model smaller than this one.'],
    ['9b', 'moderate task signals: /\\brefactor\\b/; dollar ceiling: claude-haiku-5-5 costs <= requested', 'haiku', 'A smaller model was used, so the call costs no more than the one you asked for.'],
    ['9c', 'moderate task signals: /\\brefactor\\b/; success_bias advice: one step down to \'haiku\'', 'haiku', 'A Cheaper feature that is on moved this call one size down.'],
    ['9d', 'low-stakes request (no escalation or moderate signal); operator-chosen low-stakes model acme/small-1', 'haiku', 'Nothing hard was found, so the low-cost model from your settings answered.'],
    ['10', 'triage: caller-supplied task class (e.g. a triage pass)', 'sonnet', 'Your tool named the kind of task, and Cheaper chose a model for it.'],
    ['11', 'auto-escalate: unambiguous risk term /\\bdeadlock\\b/; capped to requested \'sonnet\' (upgrades disabled)', 'sonnet', 'Signs of harder work were found, but Cheaper stayed at the size you asked for.'],
    ['12', 'auto-escalate: unambiguous risk term /\\bdeadlock\\b/', 'opus', 'Words in the request point to hard or risky work, so a strong model was chosen.'],
    ['12', 'auto-escalate: unambiguous risk term /\\bdeadlock\\b/', 'sonnet', 'Words in the request point to hard or risky work.'],
    ['12', 'hard: risk vocabulary (auto-escalate: independent risk domains: security+legal)', 'opus', 'Words in the request point to hard or risky work, so a strong model was chosen.'],
    ['12a', 'plan: planning cue /Design/', 'opus', 'Words about planning were found in the request, so a strong model was chosen.'],
    ['12a', 'plan: planning cue /Design/', 'sonnet', 'Words about planning were found in the request.'],
    ['13', 'no escalation signal matched (0/2 moderate)', 'haiku', 'Nothing hard was found in the request, so a low-cost model was chosen.'],
    ['13', 'no escalation signal matched (0/2 moderate)', 'opus', 'Nothing hard was found in the request.'],
    ['13', 'simple/short request', '', 'Nothing hard was found in the request.'],
    ['13', 'triage: no risk/planning/repo-wide cue (no escalation signal matched (0/2 moderate))', 'sonnet', 'Nothing hard was found in the request.'],
    ['14', 'moderate task signals: /\\brefactor\\b/; /\\bendpoint\\b/', 'sonnet', 'Signs of a medium-size task were found, so a mid-range model was chosen.'],
    ['14', 'implement: moderate signals (moderate task signals: /\\brefactor\\b/)', 'haiku', 'Signs of a medium-size task were found.'],
    ['14a', 'repo_iteration: repo-wide cue /across the entire codebase/', 'sonnet', 'Words about the whole project were found, so a mid-range model was chosen.'],
    ['14a', 'repo_iteration: repo-wide cue /across the entire codebase/', 'opus', 'Words about the whole project were found.'],
    ['15', 'cheap-model triage verdict', 'sonnet', 'A quick check by a small model decided which size of model to use.'],
    ['16', 'keeping default \'high\'; kimi-k3.1-pro: default for coding and agentic work', 'sonnet', 'Chosen by Cheaper\'s rules for Kimi models.']
  ];
  const seen = new Set();
  for (const [id, reason, tier, want] of cases) {
    const r = P.plainReason({ reason, tier });
    assert.strictEqual(r.short, want, `row ${id}: ${reason} (${tier})`);
    seen.add(id);
  }
  assert.deepStrictEqual(ROW_IDS.filter((id) => !seen.has(id)), [], 'rows without a case');
  assert.deepStrictEqual(P.PLAIN_ROWS.map((r) => r.id), ROW_IDS, 'the table is the 22 rows, in the order of the spec');
});

test('outcomes stand above causes: a hard request passed on unchanged reads Kept; a comparison never says Same model', () => {
  const kept = P.plainReason({ reason: 'auto-escalate: unambiguous risk term /\\bdeadlock\\b/; capped to requested \'haiku\' (upgrades disabled)', tier: 'passthrough' });
  assert.strictEqual(kept.short, 'Kept: the model you asked for was used.');
  assert.ok(kept.details.includes('Words in the request point to hard or risky work.'), 'the cause stands in the details');
  const cmp = P.plainReason({ reason: 'auto-escalate: x; provider sail is cheapest of 3 (sail $1.00, fast $2.00, list $3.00)', tier: 'opus' });
  assert.ok(!/Same model/.test(cmp.short));
  assert.ok(cmp.details.includes('Prices of several companies were compared for this model.'));
  const long = P.plainReason({ reason: 'x'.repeat(10) + 'passthrough' + 'y'.repeat(290), tier: 'haiku' });
  assert.ok(long.details.includes(P.PLAIN_CUT));
});

test('details-only texts, and the texts that say nothing', () => {
  const r = P.plainReason({ reason: 'no escalation signal matched (0/2 moderate); ~9000000 input tokens exceed the 512000 Antigravity cap; serving on the API credential', tier: 'haiku' });
  assert.ok(r.details.includes('The request is longer than your plan with this company allows.'));
  for (const quiet of ['effort capped from \'xhigh\' to requested \'low\' (upgrades disabled)', 'openrouter slug a/b',
    'served on qwen4-max, the top of the Qwen ladder', 'q is never selected for new tasks (spec)']) {
    const q = P.plainReason({ reason: 'no escalation signal matched (0/2 moderate); ' + quiet, tier: 'haiku' });
    assert.strictEqual(q.details.length, 1, quiet + ' -> ' + JSON.stringify(q.details));
  }
});

test('a pattern or the user\'s own words that hold a text of the table change nothing', () => {
  const a = P.plainReason({ reason: 'auto-escalate: unambiguous risk term /\\bpassthrough; capped to requested; dollar ceiling: x\\b/; unambiguous risk term /\\bdeadlock\\b/', tier: 'opus' });
  assert.strictEqual(a.short, 'Words in the request point to hard or risky work, so a strong model was chosen.');
  assert.deepStrictEqual(a.details, ['Words in the request point to hard or risky work.']);
  const b = P.plainReason({ reason: 'repo_iteration: repo-wide cue /entire codebase; raised to min_tier; refused: /', tier: 'sonnet' });
  assert.strictEqual(b.short, 'Words about the whole project were found, so a mid-range model was chosen.');
  assert.strictEqual(b.details.length, 1);
  const c = P.plainReason({ reason: 'moderate task signals: /\\bcapped to requested\\b/; /\\bwrite tests?\\b/; multi-step request', tier: 'sonnet' });
  assert.strictEqual(c.short, 'Signs of a medium-size task were found, so a mid-range model was chosen.');
  const d = P.plainReason({ reason: 'plan: planning cue /design; passthrough/ (x)', tier: 'opus' });
  assert.strictEqual(d.short, 'Words about planning were found in the request, so a strong model was chosen.');
  // A pattern cut by storage: no closing slash at all.
  const cut = P.plainReason({ reason: 'auto-escalate: unambiguous risk term /\\bsanitiz(?:e|es|ed|ing)\\b[^.?!\\n]{0,30}\\b(?:inputs?|user|untrusted|quer(?:y|ies)|html|sql|data)\\b/; unambiguous risk term /\\bpassthrough', tier: 'opus' });
  assert.strictEqual(cut.short, 'Words in the request point to hard or risky work, so a strong model was chosen.');
  // What survives the emptying: slashes between words, and ids.
  assert.strictEqual(P.plainReason({ reason: 'triage: no risk/planning/repo-wide cue (no escalation signal matched (0/2 moderate))', tier: 'haiku' }).short,
    'Nothing hard was found in the request, so a low-cost model was chosen.');
  assert.strictEqual(P.plainReason({ reason: 'simple/short request', tier: 'haiku' }).short,
    'Nothing hard was found in the request, so a low-cost model was chosen.');
  assert.strictEqual(P.plainReason({ reason: 'hf: pinned to the cheapest live provider \'x/y\' in today\'s price sheet', tier: '' }).short,
    'Same model, sent to the company with the lowest listed price.');
  assert.ok(P.plainReason({ reason: 'openai/gpt-5 kept as requested', tier: '' }).short.startsWith('Kept'));
});

test('every row of the table is reached by an entry of the list', () => {
  const hit = new Set();
  for (const e of CORPUS.reasons) {
    const t = e.reason.replace(P.PLAIN_EMPTY_RE, '$1 /');
    for (const row of P.PLAIN_ROWS) if (row.test(t, e.tier)) hit.add(row.id);
  }
  assert.deepStrictEqual(ROW_IDS.filter((id) => !hit.has(id)), []);
});

test('a reason without text: the stored class, then the price code, then nothing', () => {
  assert.strictEqual(P.plainReason({ reason: '', why: 'classified haiku (v3)' }).short, 'From your chat history: nothing hard was found in the request.');
  assert.strictEqual(P.plainReason({ why: 'classified sonnet' }).short, 'From your chat history: signs of a medium-size task.');
  assert.strictEqual(P.plainReason({ classifier_tier: 'opus' }).short, 'From your chat history: words that point to hard or risky work.');
  assert.strictEqual(P.plainReason({ unpriced_reason: 'non_2xx' }).short, 'No price: the call did not succeed.');
  assert.strictEqual(P.plainReason({}).short, 'No reason was recorded.');
  assert.strictEqual(P.plainReason(null).short, 'No reason was recorded.');
  const both = P.plainReason({ reason: 'no escalation signal matched (0/2 moderate)', tier: 'haiku', unpriced_reason: 'served_not_in_catalog' });
  assert.ok(both.details.includes('No price: the price list has none for this model on that day.'));
  const cls = P.plainReason({ why: 'classified haiku', unpriced_reason: 'no_baseline' });
  assert.ok(cls.details.includes('No comparison: the model you asked for is not known.'));
});

test('unknown, empty, long, HTML and exception texts never reach the page', () => {
  const g = P.PLAIN_GENERAL;
  for (const raw of ['something nobody wrote', '<script>alert(1)</script>', 'TypeError: x is not a function\n    at f (/a/b.js:1:2)',
    'Traceback (most recent call last): boom', 'x'.repeat(400)]) {
    const r = P.plainReason({ reason: raw, tier: 'haiku' });
    assert.strictEqual(r.short, g, raw.slice(0, 20));
    for (const t of texts(r)) {
      assert.ok(!t.includes('<') && !t.includes('Traceback') && !t.includes('TypeError'), t);
    }
  }
  assert.ok(P.plainReason({ reason: 'x'.repeat(400) }).details.includes(P.PLAIN_CUT));
  assert.strictEqual(P.plainReason({ reason: 5 }).short, 'No reason was recorded.');
  // A sentence that only says where the exact text is adds nothing, so there is no detail and the page draws no info icon.
  assert.deepStrictEqual(P.plainReason({ reason: 'zzz' }).details, []);
});

test('no sentence repeats the raw text', () => {
  let n = 0;
  for (const e of CORPUS.reasons) {
    const r = P.plainReason({ reason: e.reason, tier: e.tier });
    for (const t of texts(r)) {
      for (let i = 0; i + 24 <= e.reason.length; i += 8) {
        assert.ok(!t.includes(e.reason.slice(i, i + 24)), `${e.id}: "${t}" repeats the raw text`);
      }
    }
    n += 1;
  }
  assert.ok(n > 100);
});

test('a planted raw reason is caught by the checker itself', () => {
  assert.ok(internalProblem('unambiguous risk term /\\bdeadlock\\b/'));
  assert.ok(internalProblem('classified opus (v3)'));
  assert.ok(internalProblem('served: non_2xx'));
  assert.ok(internalProblem('Kept: passthrough'));
  assert.ok(internalProblem('a; b'));
  assert.strictEqual(internalProblem('Kept: the model you asked for was used.'), null);
});

test('the "no price" codes: the twelve of the writers each give their own text', () => {
  const codes = CORPUS.unpriced.store.concat(CORPUS.unpriced.metrics);
  const seen = new Map();
  for (const c of codes) {
    const s = P.plainUnpriced(c);
    assert.ok(s && s !== 'No price for this call.', c);
    assert.strictEqual(internalProblem(s), null, c);
    seen.set(s, (seen.get(s) || []).concat(c));
  }
  // undated and undatable say the same thing, in one sentence.
  assert.strictEqual(P.plainUnpriced('undated'), P.plainUnpriced('undatable'));
  assert.ok(seen.size >= 9);
  assert.strictEqual(P.plainUnpriced('something_new'), 'No price for this call.');
  assert.strictEqual(P.plainUnpriced(''), '');
  for (const c of ['baseline_not_in_catalog', 'cache_state_indeterminate', 'no_baseline']) {
    assert.ok(P.plainUnpriced(c).startsWith('No comparison:'), c);
  }
  for (const c of ['non_2xx', 'undated', 'undatable', 'served_not_in_catalog', 'model_not_in_catalog', 'cost_unavailable', 'estimated_usage']) {
    assert.ok(P.plainUnpriced(c).startsWith('No price:'), c);
  }
});

test('the stand-down codes give four texts, and the ranking codes five', () => {
  const four = new Set();
  const classes = {};
  for (const r of CORPUS.stand_down.reasons) {
    const s = P.plainStandDown(r.class);
    four.add(s);
    classes[r.class] = (classes[r.class] || 0) + 1;
    assert.strictEqual(internalProblem(s), null);
  }
  assert.strictEqual(four.size, 4, JSON.stringify([...four]));
  assert.ok(CORPUS.stand_down.reasons.length >= 90);
  assert.ok(Object.keys(classes).length >= 3, JSON.stringify(classes));
  assert.deepStrictEqual(CORPUS.stand_down.reasons.map((r) => r.code), Object.keys(SKIP.reasons).sort());
  assert.strictEqual(P.plainStandDown('plumbing'), 'Cheaper could not use it on this kind of request');
  assert.strictEqual(P.plainStandDown('workload'), 'Nothing in the request for it to work on');
  assert.strictEqual(P.plainStandDown('error'), 'It failed and was skipped');
  assert.strictEqual(P.plainStandDown('unclassified'), 'Other reason');
  assert.strictEqual(P.plainStandDown(undefined), 'Other reason');
  const five = CORPUS.rank.map((c) => P.plainRankSkip(c));
  assert.strictEqual(new Set(five).size, 5);
  assert.deepStrictEqual(five, ['no result to rank yet', 'its delay is not measured', 'it adds too much delay',
    'its effect on answers is not measured', 'not readable']);
  assert.ok(five.every((s) => internalProblem(s) === null));
});

test('the nine period labels: a mark and a sentence each, the first of the table is the mark', () => {
  const marks = new Set();
  for (const l of CORPUS.periods) {
    const p = P.plainPeriod([l]);
    assert.ok(p.mark && p.mark !== 'See note', l);
    assert.strictEqual(p.sentences.length, 1, l);
    assert.strictEqual(internalProblem(p.mark), null);
    assert.strictEqual(internalProblem(p.sentences[0]), null, l);
    marks.add(p.mark);
  }
  assert.ok(marks.size >= 7);
  const two = P.plainPeriod(['provisional', 'not_covered']);
  assert.strictEqual(two.mark, 'Not covered');
  assert.deepStrictEqual(two.sentences, ['Cheaper was not watching then. That is not the same as saving $0.', 'A chat in this period is still open.']);
  assert.deepStrictEqual(P.plainPeriod(['not_covered', 'provisional']), two, 'the order of the input does not matter');
  const tenth = P.plainPeriod(['a_label_from_the_future'], ['The gateway\'s own note.']);
  assert.strictEqual(tenth.mark, 'See note');
  assert.deepStrictEqual(tenth.sentences, ['The gateway\'s own note.']);
  assert.strictEqual(P.plainPeriod(['a_label_from_the_future']).sentences.length, 1);
  assert.deepStrictEqual(P.plainPeriod([]), { mark: '', sentences: [] });
  assert.deepStrictEqual(P.plainPeriod(undefined), { mark: '', sentences: [] });
  assert.strictEqual(P.plainPeriod(['dollars_suppressed']).mark, 'Amount not shown');
  assert.strictEqual(P.plainPeriod(['store_newer_than_reader', 'state_unreadable']).sentences.length, 2);
});

test('store notices are made from the counts, and only from the counts', () => {
  assert.deepStrictEqual(P.plainStoreNotices({}), []);
  assert.deepStrictEqual(P.plainStoreNotices(null), []);
  assert.deepStrictEqual(P.plainStoreNotices({ unreadable: 0, corrupt: -1, bad: 'x' }), []);
  const all = P.plainStoreNotices({ quarantined: 3, unreadable: 2, corrupt: 4, bad: 5, futureSchema: 6, partialTail: 7, capped: true, olderGateway: true });
  assert.deepStrictEqual(all, [
    '3 records are left out: they are not certain enough to count.',
    '2 files of records could not be opened, so calls are missing here. How many is not known.',
    '4 files of records are damaged, so calls are missing here. How many is not known.',
    '5 lines could not be read and were left out.',
    '6 records were written by a newer Cheaper and are not counted. Update it: npm i -g cheaper',
    'The last line of 7 files was still being written. It is read next time.',
    'More than 20,000 calls match. The exact number is not counted.',
    'This gateway is older and shows only its own calls. Restart it: cheaper gateway restart']);
  const one = P.plainStoreNotices({ quarantined: 1, unreadable: 1, corrupt: 1, bad: 1, futureSchema: 1, partialTail: 1 });
  assert.deepStrictEqual(one, [
    '1 record is left out: it is not certain enough to count.',
    '1 file of records could not be opened, so calls are missing here. How many is not known.',
    '1 file of records is damaged, so calls are missing here. How many is not known.',
    '1 line could not be read and was left out.',
    '1 record was written by a newer Cheaper and is not counted. Update it: npm i -g cheaper',
    'The last line of 1 file was still being written. It is read next time.']);
  for (const s of all.concat(one)) {
    for (const w of ['segment', 'fold', 'quarantined', 'partial line', 'CORRUPT', 'NEWER', 'could NOT BE READ']) {
      assert.ok(!s.includes(w), `${s} holds ${w}`);
    }
  }
});

test('size and group values: kept, and not recorded', () => {
  assert.strictEqual(P.plainValue('passthrough'), 'kept');
  assert.strictEqual(P.plainValue(' passthrough '), 'kept');
  for (const v of ['(unclassified)', '(unknown)', '(none)', '', '  ', null, undefined]) assert.strictEqual(P.plainValue(v), 'not recorded', String(v));
  for (const v of ['haiku', 'sonnet', 'opus', 'Claude Code', 'claude-opus-5']) assert.strictEqual(P.plainValue(v), v);
});

// ---- classify.js: the reasons peek writes -------------------------------------------------
const T = {
  hard: 'Find the race condition and the deadlock in this lock free queue and prove that the fix is correct.',
  weak: 'Review the authentication and the legal liability of this contract.',
  moderate: 'Refactor this module, write tests for it and then integrate it with the endpoint.',
  easy: 'Rename this variable.',
  long: 'filler '.repeat(700) + 'rename it'
};
function classifyReasons() {
  const out = [];
  const add = (r) => out.push({ reason: r.reason, tier: r.tier == null ? 'passthrough' : r.tier });
  const pricey = { models: { haiku: 'claude-haiku-5-5', sonnet: 'claude-opus-5-5', opus: 'claude-opus-5-5' } };
  for (const [text, model, cfg] of [
    [T.hard, 'claude-opus-5', {}], [T.hard, 'claude-sonnet-5', {}], [T.hard, 'claude-haiku-5', {}],
    [T.weak, 'claude-opus-5', {}], [T.moderate, 'claude-sonnet-5', {}], [T.easy, 'claude-opus-5', {}],
    [T.long, 'claude-opus-5', {}], [T.easy, 'claude-opus-5', { triageTier: 'sonnet' }],
    [T.easy, 'claude-opus-5', { minTier: 'sonnet' }], [T.moderate, 'claude-sonnet-5', pricey],
    [T.easy, 'claude-haiku-5-5', { models: { haiku: 'claude-opus-5-5', sonnet: 'claude-opus-5-5', opus: 'claude-opus-5-5' } }],
    [T.easy, 'gpt-5-mini', {}], [T.hard, 'claude-haiku-5', { allowUpgradeAboveRequested: true }]
  ]) add(classify.routeDecision(text, model, cfg));
  for (const [text, model] of [[T.hard, 'claude-sonnet-5'], [T.hard, 'claude-haiku-5'], [T.moderate, 'claude-haiku-5'], [T.easy, 'claude-opus-5']]) {
    const e = classify.effectiveTier(text, model);
    out.push({ reason: e.reason, tier: e.tier });
  }
  return out;
}

test('classify.js: every reason peek writes gets its own sentence, and peek names no size', () => {
  const list = classifyReasons();
  assert.ok(list.length >= 15);
  for (const e of list) {
    const withTier = P.plainReason({ reason: e.reason, tier: e.tier });
    assert.notStrictEqual(withTier.short, P.PLAIN_GENERAL, e.reason);
    assert.strictEqual(sizeProblem(texts(withTier), e.tier), null, e.reason);
    for (const t of texts(withTier)) assert.strictEqual(internalProblem(t), null, t);
    const peek = P.plainReason({ reason: e.reason });
    assert.notStrictEqual(peek.short, P.PLAIN_GENERAL, e.reason);
    assert.ok(texts(peek).every((t) => !namedSize(t)), 'peek is a what-if view: it chose nothing');
  }
});

test('classify.js: every text it can write is in a reason the test made', () => {
  const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'peek', 'classify.js'), 'utf8');
  const made = classifyReasons().map((e) => e.reason).join('\n');
  const frags = [];
  for (const line of src.split('\n')) {
    if (!/\breason\b/.test(line) || /^\s*(\/\/|\*)/.test(line)) continue;
    const re = /(['"`])((?:\\.|(?!\1).)*)\1/g;
    let m;
    while ((m = re.exec(line))) {
      for (const part of m[2].split(/\$\{[^}]*\}/)) {
        const t = part.trim();
        if (t.length >= 8 && /[A-Za-z]/.test(t)) frags.push(part);
      }
    }
  }
  assert.ok(frags.length >= 6, 'the reader found almost nothing: ' + frags.length);
  const missing = frags.filter((f) => !made.includes(f));
  assert.deepStrictEqual(missing, [], 'classify.js can write a text this test never produced');
});

// ---- the copied part must stay copyable ----------------------------------------------------
test('the part between the markers is ES5 text with no imports, so the page can carry a copy', () => {
  const src = fs.readFileSync(path.join(__dirname, '..', 'src', 'plain_reasons.js'), 'utf8');
  assert.strictEqual(src.split('/* PLAIN_BEGIN */').length, 2);
  assert.strictEqual(src.split('/* PLAIN_END */').length, 2);
  const part = src.split('/* PLAIN_BEGIN */')[1].split('/* PLAIN_END */')[0];
  const code = part.split('\n').filter((l) => !/^\s*\/\//.test(l)).join('\n');
  assert.ok(code.length > 3000);
  for (const bad of [/=>/, /`/, /\blet\b/, /\bconst\b/, /\brequire\s*\(/, /\bimport\b/, /\bclass\s+[A-Za-z_$][\w$]*\s*(\{|extends)/, /\.\.\./]) {
    assert.ok(!bad.test(code), 'not ES5 text: ' + bad);
  }
});

// ---- the copies in the pages are byte for byte the source (FR-038) --------------------------
// Lane A owns this file from T022 on: a change to the copied part is ONE commit with every page that carries it.
function copiedPart(text) {
  const a = text.split('/* PLAIN_BEGIN */');
  const b = text.split('/* PLAIN_END */');
  assert.strictEqual(a.length, 2, 'the page must carry exactly one PLAIN_BEGIN marker');
  assert.strictEqual(b.length, 2, 'the page must carry exactly one PLAIN_END marker');
  return a[1].split('/* PLAIN_END */')[0];
}

test('dashboard.html carries a byte-for-byte copy of the part between the markers', () => {
  const src = copiedPart(fs.readFileSync(path.join(__dirname, '..', 'src', 'plain_reasons.js'), 'utf8'));
  const page = copiedPart(fs.readFileSync(path.join(__dirname, '..', 'assets', 'gateway', 'app', 'dashboard.html'), 'utf8'));
  assert.ok(src.length > 8000, 'the part that is copied is almost empty: ' + src.length);
  assert.strictEqual(page, src);
});

test('report.html, once it carries the copy (T063), carries exactly the same bytes', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'assets', 'gateway', 'app', 'report.html'), 'utf8');
  if (!html.includes('/* PLAIN_BEGIN */')) return;       // not copied yet: lane A's T063 adds it, and this test then binds it
  const src = copiedPart(fs.readFileSync(path.join(__dirname, '..', 'src', 'plain_reasons.js'), 'utf8'));
  assert.strictEqual(copiedPart(html), src);
});

test('a planted difference in the page copy is caught by the comparison', () => {
  const src = copiedPart(fs.readFileSync(path.join(__dirname, '..', 'src', 'plain_reasons.js'), 'utf8'));
  const page = fs.readFileSync(path.join(__dirname, '..', 'assets', 'gateway', 'app', 'dashboard.html'), 'utf8');
  const planted = page.replace('Kept: the model you asked for was used.', 'Kept: the model you asked for was used!');
  assert.notStrictEqual(planted, page, 'the planted change did not apply');
  assert.notStrictEqual(copiedPart(planted), src);
});

// ---------------------------------------------------------------------------
// Spec 009 T069 (FR-092): a reason with no sentence of its own still says what the call did.
// ---------------------------------------------------------------------------
test('a reason with no plain sentence reads the call outcome from its decision, and the generic text only without one', () => {
  const unknown = 'something nobody wrote';
  const want = { kept: 'Kept the model you asked for.', downgrade: 'Cheaper chose a smaller model.',
    routed: 'Cheaper chose a smaller model.', escalate: 'Cheaper chose a larger model.' };
  for (const [decision, text] of Object.entries(want)) {
    const r = P.plainReason({ reason: unknown, decision });
    assert.strictEqual(r.short, text, decision);
    assert.ok(r.short.length <= 90 && r.short !== P.PLAIN_GENERAL);
    assert.strictEqual(internalProblem(r.short), null);
    assert.strictEqual(namedSize(r.short), null, 'an outcome never names a size');
  }
  assert.strictEqual(P.plainReason({ reason: unknown, decision_type: 'kept' }).short, want.kept);
  assert.strictEqual(P.plainReason({ reason: unknown, decision: 'KEPT' }).short, want.kept);
  // No decision, or one we do not know: the generic text, and it is the new wording.
  for (const row of [{ reason: unknown }, { reason: unknown, decision: '' }, { reason: unknown, decision: 'mystery' }, { reason: unknown, decision: 5 }]) {
    assert.strictEqual(P.plainReason(row).short, 'No plain reason is available for this call.');
  }
  assert.strictEqual(P.PLAIN_GENERAL, 'No plain reason is available for this call.');
  // A reason that has a sentence keeps it: the decision never overrides the cause.
  assert.strictEqual(P.plainReason({ reason: 'no escalation signal matched (0/2 moderate)', tier: 'haiku', decision: 'kept' }).short,
    'Nothing hard was found in the request, so a low-cost model was chosen.');
  // The real list still maps in full, with or without a decision.
  for (const e of CORPUS.reasons) {
    assert.notStrictEqual(P.plainReason({ reason: e.reason, tier: e.tier, decision: 'kept' }).short, P.PLAIN_GENERAL, e.id);
  }
});
