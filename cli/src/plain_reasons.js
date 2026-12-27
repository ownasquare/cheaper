'use strict';
// plain_reasons.js -- one place that turns the gateway's developer-facing reasons, codes and
// notices into plain sentences for a person (spec 009, FR-030 to FR-038, FR-082, FR-084).
//
// DISPLAY ONLY. Nothing here changes, stores or sends the raw text: exports, `--json` and
// `/api/v1/*` keep it byte for byte. The functions are pure, take no imports and return plain
// text (the dashboard escapes it).
//
// The text between PLAIN_BEGIN and PLAIN_END is written in ES5 on purpose: dashboard.html and
// report.html carry a byte-for-byte COPY of it (spec 009, FR-038; lane A adds the copy in T022),
// so a change to that part is one commit with all three files.
//
// WHAT A SENTENCE MAY CLAIM. A stored reason says what the router LOOKED FOR; only the row's
// `tier` says what it CHOSE. Stored reasons are cut after 300 characters, and the outcome stands
// last, so a sentence about the size of the chosen model is printed only when `tier` agrees
// with it. Every sentence is a report in the past tense and is true for every case of its
// branch. None says what a task is, and none promises a policy.

/* PLAIN_BEGIN */
// Search patterns and the user's own words sit between two slashes after `term `, `cue `, `: `
// or `; `. They are emptied before any text of the table is looked for, so a pattern or a word
// that happens to hold such a text cannot match. Nothing else between slashes is touched
// (`risk/planning/repo-wide`, `simple/short` and model ids such as `x/y` stay).
var PLAIN_EMPTY_RE = /(term|cue|:|;) \/.*?(?:\/(?=;| next to|\)| \(|$)|$)/g;

var PLAIN_GENERAL = 'No plain reason is available for this call.';
var PLAIN_GENERAL_DETAIL = 'The exact text is in the CSV and JSON export.';
var PLAIN_NONE = 'No reason was recorded.';
// FR-092: when a reason has no sentence of its own, the call's OUTCOME is still known from the row's
// `decision` (`routed` is the event store's word for a downgrade). Each sentence is true for every case.
var PLAIN_OUTCOME = {
  kept: 'Kept the model you asked for.',
  downgrade: 'Cheaper chose a smaller model.',
  routed: 'Cheaper chose a smaller model.',
  escalate: 'Cheaper chose a larger model.'
};
var PLAIN_CUT = 'The end of this reason may be missing.';

function plainHas(t, list) {
  for (var i = 0; i < list.length; i++) { if (t.indexOf(list[i]) !== -1) return true; }
  return false;
}

// One entry per row of the table in spec 009 FR-032, top to bottom. `test(t, tier)` looks at
// the emptied text. `text` is the whole sentence. A row with `tail` and `need` names its outcome:
// `tail` is added to `short` only when the row's tier is `need`; otherwise the sentence ends
// before it, and `details` always use the first half.
var PLAIN_ROWS = [
  { id: '1', test: function (t) { return plainHas(t, ['cross-vendor substitution refused', 'family, not Google']); },
    text: 'Kept: Cheaper did not swap it for another company\'s model.' },
  { id: '2', test: function (t) { return t.indexOf('is a Kimi K2-series model') !== -1; },
    text: 'Not sent: the company is retiring this model.' },
  { id: '3', test: function (t) { return t.indexOf('; refused: ') !== -1; },
    text: 'Not sent: your plan does not cover this request, or its limit is used up.' },
  { id: '4', test: function (t) {
      return /\bno [^;]*?\b(?:model|route) is both cheaper/.test(t) || t.indexOf('is not provably cheaper') !== -1
        || /costs \$[^ ]+ > requested/.test(t);
    },
    text: 'Kept: no model was known to be both cheaper and strong enough.' },
  { id: '5', test: function (t) { return t.indexOf('meta_fallback: quota exhausted on') !== -1; },
    text: 'Your quota ran out, so another company\'s model answered, as your settings allow.' },
  { id: '6', test: function (t) { return t.indexOf('pinned to the cheapest live provider') !== -1; },
    text: 'Same model, sent to the company with the lowest listed price.' },
  { id: '7', test: function (t) { return t.indexOf('falling back to sequential') !== -1; },
    text: 'Google\'s Orchestrator was not available, so a Gemini model was used.' },
  { id: '8', test: function (t, tier) {
      return tier === 'passthrough' || plainHas(t, ['passthrough', 'nothing to substitute', 'kept as requested',
        'upgrades are disabled -- kept']);
    },
    text: 'Kept: the model you asked for was used.' },
  { id: '9', test: function (t) { return t.indexOf('request names the Orchestrator') !== -1; },
    text: 'Kept: you asked for Google\'s Orchestrator.' },
  { id: '9a', test: function (t) { return t.indexOf('raised to min_tier') !== -1; },
    text: 'Your settings do not allow a model smaller than this one.' },
  { id: '9b', test: function (t) { return t.indexOf('dollar ceiling: ') !== -1; },
    text: 'A smaller model was used, so the call costs no more than the one you asked for.' },
  { id: '9c', test: function (t) { return t.indexOf('success_bias advice') !== -1; },
    text: 'A Cheaper feature that is on moved this call one size down.' },
  { id: '9d', test: function (t) { return t.indexOf('operator-chosen low-stakes model') !== -1; },
    text: 'Nothing hard was found, so the low-cost model from your settings answered.' },
  { id: '10', test: function (t) { return t.indexOf('caller-supplied task class') !== -1; },
    text: 'Your tool named the kind of task, and Cheaper chose a model for it.' },
  { id: '11', test: function (t) { return t.indexOf('capped to requested') !== -1; },
    text: 'Signs of harder work were found, but Cheaper stayed at the size you asked for.' },
  { id: '12', test: function (t) { return plainHas(t, ['auto-escalate:', 'risk vocabulary']); },
    first: 'Words in the request point to hard or risky work',
    tail: ', so a strong model was chosen.', need: 'opus' },
  { id: '12a', test: function (t) { return t.indexOf('planning cue /') !== -1; },
    first: 'Words about planning were found in the request',
    tail: ', so a strong model was chosen.', need: 'opus' },
  { id: '13', test: function (t) {
      return plainHas(t, ['no escalation signal matched', 'simple/short request', 'low-stakes request',
        'no risk/planning/repo-wide cue']);
    },
    first: 'Nothing hard was found in the request',
    tail: ', so a low-cost model was chosen.', need: 'haiku' },
  { id: '14', test: function (t) { return plainHas(t, ['moderate task signals', 'moderate signals (']); },
    first: 'Signs of a medium-size task were found',
    tail: ', so a mid-range model was chosen.', need: 'sonnet' },
  { id: '14a', test: function (t) { return t.indexOf('repo-wide cue /') !== -1; },
    first: 'Words about the whole project were found',
    tail: ', so a mid-range model was chosen.', need: 'sonnet' },
  { id: '15', test: function (t) { return t.indexOf('cheap-model triage verdict') !== -1; },
    text: 'A quick check by a small model decided which size of model to use.' },
  { id: '16', test: function (t) { return t.indexOf('kimi-k3') !== -1; },
    text: 'Chosen by Cheaper\'s rules for Kimi models.' }
];

// Only in `details`.
var PLAIN_DETAIL_ONLY = [
  { find: 'is cheapest of', text: 'Prices of several companies were compared for this model.' },
  { find: 'input tokens exceed', text: 'The request is longer than your plan with this company allows.' }
];

// FR-033: a call read from a chat file has a stored class and no reason.
var PLAIN_CLASS = {
  haiku: 'From your chat history: nothing hard was found in the request.',
  sonnet: 'From your chat history: signs of a medium-size task.',
  opus: 'From your chat history: words that point to hard or risky work.'
};

// FR-034
var PLAIN_UNPRICED = {
  non_2xx: 'No price: the call did not succeed.',
  undated: 'No price: the call has no usable date.',
  undatable: 'No price: the call has no usable date.',
  served_not_in_catalog: 'No price: the price list has none for this model on that day.',
  model_not_in_catalog: 'No price: the price list has none for one of this call\'s models on that day.',
  cost_unavailable: 'No price: the price list gave no figure for this call.',
  estimated_usage: 'No price: the provider did not report the tokens.',
  baseline_not_in_catalog: 'No comparison: the price list has none for the model you asked for.',
  cache_state_indeterminate: 'No comparison: after the change of model, the cost of the cache cannot be known.',
  no_baseline: 'No comparison: the model you asked for is not known.'
};

// FR-036
var PLAIN_STAND_DOWN = {
  plumbing: 'Cheaper could not use it on this kind of request',
  workload: 'Nothing in the request for it to work on',
  error: 'It failed and was skipped'
};
var PLAIN_STAND_DOWN_OTHER = 'Other reason';
var PLAIN_RANK = {
  not_ranked_state: 'no result to rank yet',
  overhead_unmeasured: 'its delay is not measured',
  overhead_too_high: 'it adds too much delay',
  quality_not_measured: 'its effect on answers is not measured',
  not_a_row: 'not readable'
};
var PLAIN_RANK_OTHER = 'left out of the ranking';

// FR-084: the first label in this order is the mark; the others stand behind the same icon.
var PLAIN_PERIODS = [
  { label: 'store_newer_than_reader', mark: 'Cannot be read',
    text: 'These records were written by a newer Cheaper. Update it to see this period.' },
  { label: 'state_unreadable', mark: 'Cannot be read',
    text: 'Cheaper\'s record of what it watched could not be read, so no total is given.' },
  { label: 'not_covered', mark: 'Not covered',
    text: 'Cheaper was not watching then. That is not the same as saving $0.' },
  { label: 'dollars_suppressed', mark: 'Amount not shown',
    text: 'More than a fifth of the tokens could not be priced, so no amount is given. The numbers of calls and tokens are exact.' },
  { label: 'partial_coverage', mark: 'Partly covered',
    text: 'Cheaper watched only a part of this period. The figures are for that part.' },
  { label: 'incomplete', mark: 'Calls without a date',
    text: 'Some calls have no usable date and are left out of every period.' },
  { label: 'provisional', mark: 'Still changing', text: 'A chat in this period is still open.' },
  { label: 'tombstoned', mark: 'Chats left out',
    text: 'Chats you took out with cheaper forget are not counted.' },
  { label: 'dated_by_frozen_day', mark: 'Dated by day',
    text: 'Some calls have a day but no time. They are counted on that day.' }
];
var PLAIN_PERIOD_OTHER = 'See note';

function plainText(v) { return typeof v === 'string' ? v : ''; }

// FR-036: size and group values. Raw text and counts are never touched; only the display.
function plainValue(text) {
  var s = plainText(text).replace(/^\s+|\s+$/g, '');
  if (s === 'passthrough') return 'kept';
  if (s === '' || s === '(unclassified)' || s === '(unknown)' || s === '(none)') return 'not recorded';
  return plainText(text);
}

function plainUnpriced(code) {
  var c = plainText(code);
  if (!c) return '';
  return Object.prototype.hasOwnProperty.call(PLAIN_UNPRICED, c) ? PLAIN_UNPRICED[c] : 'No price for this call.';
}

function plainStandDown(klass) {
  var k = plainText(klass);
  return Object.prototype.hasOwnProperty.call(PLAIN_STAND_DOWN, k) ? PLAIN_STAND_DOWN[k] : PLAIN_STAND_DOWN_OTHER;
}

function plainRankSkip(code) {
  var k = plainText(code);
  return Object.prototype.hasOwnProperty.call(PLAIN_RANK, k) ? PLAIN_RANK[k] : PLAIN_RANK_OTHER;
}

// labels: the labels of one period. notes: the gateway's own notes, used only for a label
// this table does not know. Returns the one mark to show and one sentence per label.
function plainPeriod(labels, notes) {
  var have = {};
  var list = Array.isArray(labels) ? labels : [];
  var unknown = [];
  for (var i = 0; i < list.length; i++) {
    var l = plainText(list[i]);
    var known = false;
    for (var j = 0; j < PLAIN_PERIODS.length; j++) { if (PLAIN_PERIODS[j].label === l) known = true; }
    if (known) have[l] = true; else if (l) unknown.push(l);
  }
  var mark = '';
  var sentences = [];
  for (var k = 0; k < PLAIN_PERIODS.length; k++) {
    if (have[PLAIN_PERIODS[k].label]) {
      if (!mark) mark = PLAIN_PERIODS[k].mark;
      sentences.push(PLAIN_PERIODS[k].text);
    }
  }
  if (unknown.length) {
    if (!mark) mark = PLAIN_PERIOD_OTHER;
    var ns = Array.isArray(notes) ? notes : [];
    var any = false;
    for (var n = 0; n < ns.length; n++) { if (plainText(ns[n])) { sentences.push(ns[n]); any = true; } }
    if (!any) sentences.push('The gateway has a note for this period.');
  }
  return { mark: mark, sentences: sentences };
}

function plainCount(n, one, many) {
  return n === 1 ? one : many;
}

// FR-099: the one sentence that says how the feature counts relate, for the Features tab and `cheaper features`.
// `listed` is every feature the gateway lists; `notConnected` is the rows with the verdict code not_wired.
function plainFeatureCounts(listed, notConnected) {
  var n = Number(listed) || 0, k = Number(notConnected) || 0;
  return n + (n === 1 ? ' feature' : ' features') + ' in all: ' + k + ' not connected to the gateway yet, ' + Math.max(0, n - k) + ' wired.';
}

// FR-082. counts: { quarantined, unreadable, corrupt, bad, futureSchema, partialTail } are
// numbers, `capped` and `olderGateway` are true or false. Only a positive count gives a sentence.
// The sentences are made from the counts and never from the old text.
function plainStoreNotices(counts) {
  var c = counts || {};
  function plainNum(v) { var x = Number(v); return isFinite(x) && x > 0 ? Math.floor(x) : 0; }
  var out = [];
  var n = plainNum(c.quarantined);
  if (n) out.push(plainCount(n, n + ' record is left out: it is not certain enough to count.',
    n + ' records are left out: they are not certain enough to count.'));
  n = plainNum(c.unreadable);
  if (n) out.push(plainCount(n,
    n + ' file of records could not be opened, so calls are missing here. How many is not known.',
    n + ' files of records could not be opened, so calls are missing here. How many is not known.'));
  n = plainNum(c.corrupt);
  if (n) out.push(plainCount(n,
    n + ' file of records is damaged, so calls are missing here. How many is not known.',
    n + ' files of records are damaged, so calls are missing here. How many is not known.'));
  n = plainNum(c.bad);
  if (n) out.push(plainCount(n, n + ' line could not be read and was left out.',
    n + ' lines could not be read and were left out.'));
  n = plainNum(c.futureSchema);
  if (n) out.push(plainCount(n,
    n + ' record was written by a newer Cheaper and is not counted. Update it: npm i -g cheaper',
    n + ' records were written by a newer Cheaper and are not counted. Update it: npm i -g cheaper'));
  n = plainNum(c.partialTail);
  if (n) out.push(plainCount(n,
    'The last line of ' + n + ' file was still being written. It is read next time.',
    'The last line of ' + n + ' files was still being written. It is read next time.'));
  if (c.capped) out.push('More than 20,000 calls match. The exact number is not counted.');
  if (c.olderGateway) out.push('This gateway is older and shows only its own calls. Restart it: cheaper gateway restart');
  return out;
}

function plainRowShort(r, tier) {
  if (r.text) return r.text;
  return r.first + (tier === r.need ? r.tail : '.');
}
function plainRowDetail(r) {
  return r.text ? r.text : r.first + '.';
}

// A row of the register -> { short, details }. Reads `reason`, `why`, `classifier_tier`, `tier`,
// `decision` and `unpriced_reason`. `short` is one sentence of at most 90 characters; `details` is a list.
function plainReason(row) {
  var r = row && typeof row === 'object' ? row : {};
  var raw = plainText(r.reason) || plainText(r.why);
  var tier = plainText(r.tier).toLowerCase();
  var unpriced = plainUnpriced(r.unpriced_reason);
  var details = [];
  var short = '';
  var cls = /^classified (haiku|sonnet|opus)\b/.exec(raw);
  var classTier = cls ? cls[1] : (!raw ? plainText(r.classifier_tier).toLowerCase() : '');
  if (cls || (!raw && PLAIN_CLASS.hasOwnProperty(classTier))) {
    short = PLAIN_CLASS[classTier] || PLAIN_GENERAL;
  } else if (raw) {
    var t = raw.replace(PLAIN_EMPTY_RE, '$1 /');
    var first = null;
    for (var i = 0; i < PLAIN_ROWS.length; i++) {
      if (PLAIN_ROWS[i].test(t, tier)) {
        if (!first) first = PLAIN_ROWS[i];
        var d = plainRowDetail(PLAIN_ROWS[i]);
        if (details.indexOf(d) === -1) details.push(d);
      }
    }
    for (var j = 0; j < PLAIN_DETAIL_ONLY.length; j++) {
      if (t.indexOf(PLAIN_DETAIL_ONLY[j].find) !== -1) details.push(PLAIN_DETAIL_ONLY[j].text);
    }
    if (first) {
      short = plainRowShort(first, tier);
    } else {
      var dec = plainText(r.decision || r.decision_type).toLowerCase();
      short = Object.prototype.hasOwnProperty.call(PLAIN_OUTCOME, dec) ? PLAIN_OUTCOME[dec] : PLAIN_GENERAL;
      details.push(PLAIN_GENERAL_DETAIL);
    }
    if (raw.length >= 300) details.push(PLAIN_CUT);
  } else if (unpriced) {
    short = unpriced;
    unpriced = '';
  } else {
    short = PLAIN_NONE;
  }
  if (unpriced && details.indexOf(unpriced) === -1) details.push(unpriced);
  return { short: short, details: details };
}
/* PLAIN_END */

// FR-043 (not part of the copy for the page): a message about a failure that names a log file says,
// in this order, what happened, what to do next, and only then where the log is. The caller colours
// and indents the lines. The content of the log file is never read or printed.
function failureLines(what, next, logFile) {
  var out = [String(what)];
  if (next) out.push('Next: ' + next);
  if (logFile) out.push('The log file is ' + logFile);
  return out;
}

module.exports = {
  failureLines: failureLines,
  plainReason: plainReason,
  plainUnpriced: plainUnpriced,
  plainStandDown: plainStandDown,
  plainRankSkip: plainRankSkip,
  plainPeriod: plainPeriod,
  plainStoreNotices: plainStoreNotices,
  plainFeatureCounts: plainFeatureCounts,
  plainValue: plainValue,
  PLAIN_ROWS: PLAIN_ROWS,
  PLAIN_PERIODS: PLAIN_PERIODS,
  PLAIN_GENERAL: PLAIN_GENERAL,
  PLAIN_NONE: PLAIN_NONE,
  PLAIN_OUTCOME: PLAIN_OUTCOME,
  PLAIN_CUT: PLAIN_CUT,
  PLAIN_EMPTY_RE: PLAIN_EMPTY_RE
};
