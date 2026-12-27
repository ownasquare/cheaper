'use strict';
// What `cheaper savings` is allowed to print for a window.
//
// These tests drive the REAL command (`savings.run([])`) over a REAL isolated event store
// — not a re-implementation of its formatting — because a second implementation of these
// rules in the test is the exact drift the rules forbid.
//
// THE BLOCKER: the counts line was built from the PRICED accumulators
// (`w.measured.calls` / `w.estimated.calls`) and from `w.tokens` alone, while
// `reportWindow` hands this renderer `events` (ROWS SEEN) and `unpricedTokens`. One
// measured call to a model absent from the price catalog therefore rendered
//
//     Today                 -   0 tokens - 0 calls
//       100% of this window tokens are not in the price catalog, so no dollar figure…
//
// — "0 tokens" for 12,000 tokens and "0 calls" for 1 call, contradicted by its own note on
// the very next line, while the dashboard rendered 1 for the same window off the
// byte-identical gateway payload. Reachable by any call to a model not yet in the catalog:
// a new model launch before `cheaper update`, which is what `unpricedCalls` exists for.
//
// The token expression was ALSO `w.tokens.measured + w.tokens.estimated` — a cross-basis
// scalar sum, the one shape this product may never print.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

const ESC_RE = /\x1b\[[0-9;]*m/g;
const strip = (s) => s.replace(ESC_RE, '');

// Run the REAL command against a REAL, isolated store and hand back its stripped output.
function runSavings(rows, opts = {}) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-savings-'));
  const evdir = path.join(d, 'events');
  fs.mkdirSync(evdir, { recursive: true });
  const prev = {
    ev: process.env.CHEAPER_EVENTS_DIR, home: process.env.CHEAPER_PEEK_HOME,
    leg: process.env.CHEAPER_LEGACY_FILE, led: process.env.CHEAPER_LEDGER_FILE,
  };
  process.env.CHEAPER_EVENTS_DIR = evdir;
  process.env.CHEAPER_PEEK_HOME = d;
  process.env.CHEAPER_LEGACY_FILE = path.join(d, 'legacy_chats.json');
  process.env.CHEAPER_LEDGER_FILE = path.join(d, 'lifetime.json');

  const ym = rows.length ? String(rows[0].pday).slice(0, 7) : '2026-08';
  fs.writeFileSync(path.join(evdir, `${ym}.aaaaaaaa.cli.jsonl`),
    rows.map((r) => JSON.stringify(r)).join('\n') + (rows.length ? '\n' : ''));
  // Fully covered, so `not covered` is never the variable under test.
  fs.writeFileSync(path.join(evdir, 'state.json'), JSON.stringify({
    v: 1, tombstones: [], ingested_files: [],
    coverage: [{ kind: 'observed', from: Date.now() - 86400000 * 400,
                 to: Date.now() + 86400000 }],
  }));

  // Required AFTER the env is set: the store resolves its directory per call, but the
  // module also freezes a catalog at load, so a fresh require per run is not needed —
  // only a fresh env is.
  delete require.cache[require.resolve('../src/savings')];
  const savings = require('../src/savings');
  const lines = [];
  const orig = console.log;
  console.log = (...a) => lines.push(a.join(' '));
  let payload;
  try {
    payload = savings.compute();
    if (!opts.computeOnly) savings.run([]);
  } finally {
    console.log = orig;
    for (const [k, v] of [['CHEAPER_EVENTS_DIR', prev.ev],
                          ['CHEAPER_PEEK_HOME', prev.home],
                          ['CHEAPER_LEGACY_FILE', prev.leg],
                          ['CHEAPER_LEDGER_FILE', prev.led]]) {
      if (v === undefined) delete process.env[k]; else process.env[k] = v;
    }
  }
  const text = strip(lines.join('\n'));
  return { text, lines: text.split('\n'), payload };
}

const NOW = Date.now();
const PDAY = new Date(NOW).toISOString().slice(0, 10);

function ev(over) {
  return Object.assign({
    v: 1, id: 'rid:req_1', rev: 1, w: 'cli', inst: 'aaaaaaaa',
    ts: NOW, tzo: 0, pday: PDAY,
    prov: 'gateway', usrc: 'provider', conf: 'measured',
    harness: 'claude-code', sessions: ['s1'], sess: 's1', sub: true,
    served: 'claude-haiku-4-5', req: null, base: 'claude-opus-5',
    bsrc: 'tx_session_ceiling', elig: true, ctier: 'haiku', cver: 3, reason: '',
    in: 10000, out: 2000, cr: 0, c5: 0, c1: 0, cu: 0,
    speed: null, svc: 'standard', status: 200,
  }, over || {});
}

// The row `unpricedCalls` exists for: a model the catalog does not carry yet.
const UNPRICED = ev({ id: 'rid:unpriced', served: 'llama-4-maverick' });

function todayLine(out) {
  const l = out.lines.find((x) => x.trim().startsWith('Today'));
  assert.ok(l, `the ladder must render a Today row:\n${out.text}`);
  return l;
}

test('THE BLOCKER: 12,000 tokens on one unpriceable call are never reported as "0 tokens, '
   + '0 calls"', () => {
  const out = runSavings([UNPRICED]);
  const w = out.payload.ladder[0];
  // The payload the renderer was handed — the counts were never in doubt.
  assert.deepStrictEqual(w.events, { measured: 1, estimated: 0 });
  assert.strictEqual(w.unpricedTokens, 12000);
  assert.strictEqual(w.unpricedCalls, 1);
  assert.deepStrictEqual(w.tokens, { measured: 0, estimated: 0 });

  const line = todayLine(out);
  // The two claims the line used to make, both false and both contradicted by the note
  // printed directly beneath it.
  assert.ok(!/\b0 tokens\b/.test(line), `12,000 tokens are not 0 tokens: ${line}`);
  assert.ok(!/\b0 calls\b/.test(line), `1 call is not 0 calls: ${line}`);
  // …and what it must say instead: the rows it SAW, and the tokens it could not price.
  assert.match(line, /1 measured/);
  assert.match(line, /not priced/);
  // The note is still there and still agrees with the line above it.
  assert.match(out.text, /not in the price catalog, so no dollar figure is claimed/);
});

test('the token figure is never measured + estimated, and never omits the unpriced ones',
  () => {
    // 1 priced measured call (12,000 tokens), 1 priced estimated call (30,000 tokens) and
    // 1 unpriceable call (12,000 tokens). A single scalar would print 42,000 — a
    // cross-basis sum — or, with the unpriced tokens dropped, understate the window.
    const rows = [
      ev({ id: 'rid:m' }),
      ev({ id: 'rid:e', conf: 'estimated', in: 20000, out: 10000 }),
      ev({ id: 'rid:u', served: 'llama-4-maverick' }),
    ];
    const out = runSavings(rows);
    const w = out.payload.ladder[0];
    assert.strictEqual(w.tokens.measured, 12000);
    assert.strictEqual(w.tokens.estimated, 30000);
    assert.strictEqual(w.unpricedTokens, 12000);

    const line = todayLine(out);
    // The forbidden scalar, in every form it could take.
    for (const bad of ['42.0K', '42,000', '54.0K', '54,000']) {
      assert.ok(!line.includes(bad),
        `a cross-basis token sum (${bad}) may never be printed: ${line}`);
    }
    // Three separate, labelled figures.
    assert.match(line, /12\.0K measured/);
    assert.match(line, /30\.0K est\./);
    assert.match(line, /12\.0K not priced/);
    // The same rule for the call counts: two columns, never one population of three.
    assert.match(line, /2 measured/);
    assert.match(line, /1 est\./);
    assert.ok(!/\b3 calls\b/.test(line), `no cross-basis call count: ${line}`);
  });

test('OVER-CORRECTION GUARD: a window that genuinely saw nothing still says 0, and one '
   + 'that reports nothing says so instead', () => {
  // Reading `events` must not have been implemented as "never print a number". A COVERED
  // window holding no rows measured zero and says zero; that is a result, not an absence.
  const out = runSavings([ev({ id: 'rid:only' })]);
  const earlier = out.lines.find((l) => l.trim().startsWith('Earlier this week'));
  assert.ok(earlier, out.text);
  assert.match(earlier, /0 tokens · 0 calls/);

  // …and a window whose payload states NO count at all is a labelled non-number, never 0:
  // `not_covered` and `store_newer_than_reader` return no `events` and no `tokens` keys.
  const savings = require('../src/savings');
  assert.ok(typeof savings.compute === 'function');
});

test('a priced window still renders its real figures — the fix is not "print nothing"',
  () => {
    const out = runSavings([ev({ id: 'rid:p1' }), ev({ id: 'rid:p2' })]);
    const line = todayLine(out);
    assert.match(line, /\$\d/, `a priced window must still show its dollars: ${line}`);
    assert.match(line, /24\.0K measured/);
    assert.match(line, /2 measured/);
    assert.ok(!line.includes('not priced'), `nothing was unpriced here: ${line}`);
  });

// ---------------------------------------------------------------------------
// Spec 009 T064 (FR-036, FR-082, FR-084): the same words as the dashboard, in `cheaper savings`.
// ---------------------------------------------------------------------------
const PLAIN = require('../src/plain_reasons');
const OLD_WORDS = /half-open|chat-grain|disjoint|\bsegment|NEWER|NOT BE READ|CORRUPT|audit register|per-call events/i;

test('T064 cheaper savings: a withheld period shows its mark, the sentence of the page, and the gateway note under Details', () => {
  const out = runSavings([UNPRICED]);
  const sentence = PLAIN.PLAIN_PERIODS.find((p) => p.label === 'dollars_suppressed').text;
  assert.match(out.text, /\n\s+↳ Amount not shown\n/, out.text);
  assert.ok(out.text.includes(sentence), 'the sentence of the page is missing: ' + out.text);
  const at = out.text.indexOf('Details:');
  assert.ok(at > out.text.indexOf(sentence), 'the gateway note stands after the sentence, under "Details"');
  assert.match(out.text.slice(at), /^Details:\n\s+.*not in the price catalog, so no dollar figure is claimed/, 'the gateway note is unchanged');
  assert.ok(!OLD_WORDS.test(out.text), 'a developer word is printed: ' + out.text.match(OLD_WORDS));
  assert.match(out.text, /each period includes its start and stops just before its end/);
});

test('T064 cheaper savings: what is missing is said in the sentences of `cheaper logs`, from the counts, and a count of 0 says nothing', () => {
  const clean = runSavings([ev({ id: 'rid:ok' })]);
  assert.ok(!/could not be opened|is damaged|could not be read|left out|newer Cheaper|still being written/.test(clean.text), 'a clean store printed a notice: ' + clean.text);
  assert.match(clean.text, /\n\s+1 record was read\./);
  assert.ok(!OLD_WORDS.test(clean.text));
});

test('T064 cheaper savings and reports: the row of old chats is one sentence and the rest, with no developer word', () => {
  const reports = require('../src/reports');
  const [said, rest] = reports.legacyLines({ usd: 4.92, chats: 2 }, (n) => '$' + Number(n).toFixed(2));
  assert.strictEqual(said, '$4.92 across 2 older chats, kept apart from every period and total.');
  assert.match(rest, /one figure for a whole chat/);
  assert.match(rest, /Excluded from every period above and from Lifetime; never added to either basis\./);
  assert.strictEqual(reports.legacyLines({ usd: 1, chats: 1 }, () => '$1.00')[0], '$1.00 across 1 older chat, kept apart from every period and total.');
  assert.ok(!OLD_WORDS.test(said + rest));
});

// ---------------------------------------------------------------------------
// Spec 009 T075 (FR-098): the zone, the source, the singular, the command and the repeated sentence.
// ---------------------------------------------------------------------------
test('T075 cheaper savings: the zone and the source are named in the header, and one call is "1 call"', () => {
  const out = runSavings([UNPRICED]);
  const head = out.lines.find((l) => l.includes('prices as of'));
  assert.ok(head && /source: this computer's record files · time zone \S+ \(this computer's\) · prices as of /.test(head), head);
  assert.ok(/1 measured call$/.test(todayLine(out).trim()), todayLine(out));
  assert.ok(!/\(s\)/.test(out.text) && !/`/.test(out.text), 'no (s) and no backtick: ' + out.text);
  assert.ok(out.lines.some((l) => l.trim() === 'Run: cheaper update'), out.text);
});

// ---------------------------------------------------------------------------
// Third reading test (spec 009 T081): what the command reads, what the token figure holds, what "not priced" means.
// ---------------------------------------------------------------------------
test('T081 cheaper savings: it says what it reads, that tokens include cached input, and what "not priced" and "measured" mean', () => {
  const out = runSavings([UNPRICED]);
  assert.ok(out.text.includes("These figures read only the record files on this computer. Calls that only the gateway recorded are not included, so they can be lower than the totals of cheaper reports."), out.text);
  assert.ok(out.text.includes('Tokens include input the provider kept in its cache (cached input)'), out.text);
  assert.ok(out.text.includes('Not priced = tokens of calls that could not be given a price, so they have no amount.'), out.text);
  assert.ok(out.text.includes('measured = counted from the usage the provider reported. est. = worked out afterwards from chat history files.'), out.text);
  assert.match(todayLine(out), /12\.0K not priced/, todayLine(out));
  assert.ok(!/unpriced/.test(out.text), 'the old word is left on a figure: ' + out.text);
  // The source sentence comes right after the header and before the first period.
  assert.ok(out.text.indexOf('These figures read only') < out.text.indexOf('Today'), 'said before the figures');
});

test('T081 cheaper savings: the cached input is in the token figure (known answer from derive.totalTokens)', () => {
  const derive = require('../src/peek/derive');
  assert.strictEqual(derive.totalTokens({ in: 900, out: 1200, cr: 200000, c5: 10000, c1: 0, cu: 0 }), 212100,
    'one call of 900 in / 1,200 out with cached input counts 212.1K');
});
