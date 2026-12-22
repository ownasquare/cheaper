'use strict';
// `cheaper report` — the printable terminal report.
//
// Goldens run over a HAND-AUTHORED model, so no catalog price appears in them and a
// catalog refresh cannot break them. Real-pricing checks are RELATIONAL: the report's
// totals must equal what `cheaper peek --tagline` prints for the same chat, and the token
// split must add back up to the store's own token totals.
//
// Regenerate goldens (only after reading the diff): CHEAPER_UPDATE_GOLDEN=1 node --test test/report.test.js

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const report = require('../src/report');

const CLI = path.join(__dirname, '..', 'bin', 'cheaper.js');
const GOLDEN_DIR = path.join(__dirname, 'fixtures', 'report');
const ASCII_ONLY = /^[\x20-\x7e\n]*$/;

function acc(o) {
  return Object.assign({ saved: 0, spent: 0, baseline: 0, tokens: 0, calls: 0,
                         credited: 0, offset: 0, gross: 0, extra: 0 }, o);
}
const EMPTY = acc({});

// A model in the exact shape build() returns, with round numbers chosen by hand.
function handModel() {
  const window = {
    status: 'ok', from: Date.UTC(2026, 11, 9, 8), to: Date.UTC(2026, 11, 16, 8),
    measured: acc({ saved: 3.5, spent: 6.5, calls: 40, tokens: 2400000 }),
    estimated: acc({ saved: 12.25, spent: 30.75, calls: 210, tokens: 9800000 }),
    dollars_suppressed: false,
    events: { measured: 40, estimated: 214 },
    unpriced: { served_not_in_catalog: 4 }, unpricedCalls: 4, unpricedTokens: 120000,
    labels: [], notes: [],
  };
  const group = (key, m, e) => ({ key, grain: 'call', measured: m, estimated: e,
    dollars_suppressed: false,
    events: { measured: m.calls, estimated: e.calls }, unpricedCalls: 0, unpriced: {} });
  const day = (bucket, saved) => ({ bucket, grain: 'call', undatable: false,
    measured: EMPTY, estimated: acc({ saved, spent: saved * 2, calls: 10, tokens: 1000 }),
    dollars_suppressed: false, events: { measured: 0, estimated: 10 }, unpricedCalls: 0 });
  return {
    schema: report.SCHEMA,
    generated_at: Date.UTC(2026, 11, 15, 20),
    catalog: { as_of: '2026-12-01' },
    period: { name: '7d', label: 'Last 7 days', tz: 'America/Los_Angeles',
              from: window.from, to: window.to },
    store_events: 300,
    window,
    tokens: {
      measured: { input: 1000000, output: 400000, cacheRead: 900000, cacheWrite: 100000, total: 2400000 },
      estimated: { input: 4000000, output: 1800000, cacheRead: 3500000, cacheWrite: 620000, total: 9920000 },
    },
    breakdowns: {
      model: [
        group('claude-haiku-4-5', acc({ saved: 3.5, spent: 1.5, calls: 40, tokens: 2400000 }),
              acc({ saved: 10, spent: 4.75, calls: 150, tokens: 6000000 })),
        group('claude-opus-5', EMPTY, acc({ saved: 0, spent: 24, calls: 50, tokens: 3000000 })),
        group('a-very-long-model-identifier-that-will-not-fit', EMPTY,
              acc({ saved: 2.25, spent: 2, calls: 10, tokens: 800000 })),
      ],
      tier: [
        group('simple', EMPTY, acc({ saved: 12.25, spent: 6.75, calls: 160, tokens: 6800000 })),
        group('complex', EMPTY, acc({ saved: 0, spent: 24, calls: 50, tokens: 3000000 })),
      ],
      harness: [
        group('claude-code', acc({ saved: 3.5, spent: 6.5, calls: 40, tokens: 2400000 }),
              acc({ saved: 12.25, spent: 30.75, calls: 210, tokens: 9800000 })),
      ],
    },
    project: { recorded: false,
               reason: 'The event store records no project or path (privacy allowlist), '
                 + 'so spend cannot be grouped by project.' },
    daily: {
      days: [
        day('2026-12-09', 1), { bucket: '2026-12-10', absent: true }, day('2026-12-11', 4),
        Object.assign(day('2026-12-12', 0), { dollars_suppressed: true,
          estimated: acc({ saved: null, spent: null, calls: 0, tokens: 0 }), unpricedCalls: 10 }),
        day('2026-12-13', 2.25), day('2026-12-14', 5), day('2026-12-15', -0.5),
      ],
      total_days: 7, undated: null,
    },
  };
}

function golden(width, text) {
  const f = path.join(GOLDEN_DIR, `golden-${width}.txt`);
  if (process.env.CHEAPER_UPDATE_GOLDEN) {
    fs.mkdirSync(GOLDEN_DIR, { recursive: true });
    fs.writeFileSync(f, text);
  }
  return fs.readFileSync(f, 'utf8');
}

for (const width of [60, 80, 120]) {
  test(`golden output at ${width} columns, plain`, () => {
    const out = report.render(handModel(), { width, color: false });
    assert.strictEqual(out, golden(width, out));
    for (const line of out.split('\n')) {
      assert.ok(line.length <= width, `line wider than ${width}: ${JSON.stringify(line)}`);
    }
    assert.ok(out.split('\n').length >= 30, 'the report actually rendered its sections');
  });
}

test('--plain output is 7-bit ASCII with no escape codes; colour is the same text plus ANSI', () => {
  const plain = report.render(handModel(), { width: 80, color: false });
  const colour = report.render(handModel(), { width: 80, color: true });
  assert.ok(ASCII_ONLY.test(plain), 'plain output must be printable ASCII only');
  assert.ok(!plain.includes('\x1b'));
  assert.ok(colour.includes('\x1b['), 'colour mode must actually colour');
  assert.strictEqual(colour.replace(/\x1b\[[0-9;]*m/g, ''), plain);
});

test('every section the task asks for is on the page', () => {
  const out = report.render(handModel(), { width: 120, color: false });
  for (const s of ['MEASURED', 'ESTIMATED', 'Spent', 'Without Cheaper', 'Saved',
                   'cache read', 'cache write', 'By model', 'By tier', 'By harness',
                   'By project', 'Saved by day', 'trend  [']) {
    assert.ok(out.includes(s), `missing "${s}"`);
  }
  // Without Cheaper = spent + saved, per basis, never summed across bases.
  assert.ok(out.includes('$43.00'), 'estimated: 30.75 + 12.25');
  assert.ok(out.includes('$10.00'), 'measured: 6.5 + 3.5');
  assert.ok(!out.includes('$15.75'), 'measured + estimated saved must never be printed');
  assert.ok(out.includes('28% off'), '12.25 / 43');
});

test('a withheld day prints "withheld", never $0.00 or an empty bar', () => {
  const out = report.render(handModel(), { width: 80, color: false });
  const line = out.split('\n').find((l) => l.includes('2026-12-12'));
  assert.ok(line && line.includes('withheld'), line);
  assert.ok(!line.includes('$0.00'));
  const absent = out.split('\n').find((l) => l.includes('2026-12-10'));
  assert.ok(absent && /2026-12-10\s+-$/.test(absent), 'a day with no calls is "-", not $0.00');
});

test('empty store: a clear empty state, not a page of zeros', () => {
  const m = handModel();
  m.store_events = 0;
  const out = report.render(m, { width: 60, color: false });
  assert.match(out, /No calls recorded yet/);
  assert.ok(!out.includes('$0.00'));
  assert.ok(ASCII_ONLY.test(out));
});

test('a period with no calls says so; an uncovered period says "not covered"', () => {
  const m = handModel();
  m.window = Object.assign({}, m.window, { events: { measured: 0, estimated: 0 } });
  assert.match(report.render(m, { width: 80 }), /No calls in this period/);
  m.window = { status: 'not_covered', measured: null, estimated: null,
               notes: ['Cheaper was not watching during this period. That is not the same as saving $0.'] };
  const out = report.render(m, { width: 80 });
  assert.match(out, /not covered/);
  assert.ok(!/\$0\.00(?! \.)/.test(out.replace('saving $0.', '')));
});

test('parseArgs and periods', () => {
  assert.strictEqual(report.parseArgs(['-p', '7d']).period, '7d');
  assert.strictEqual(report.parseArgs(['--period=30d']).period, '30d');
  assert.strictEqual(report.parseArgs(['month']).period, 'month');
  assert.ok(report.parseArgs(['-p', 'fortnight']).errors.length);
  assert.ok(report.parseArgs(['--from', '2026/01/01']).errors.length);
  assert.ok(report.parseArgs(['--from', '2026-02-01', '--to', '2026-01-01']).errors.length);
  const now = Date.UTC(2026, 11, 15, 20);
  const tz = 'America/Los_Angeles';
  const d7 = report.resolvePeriod({ period: '7d' }, now, tz);
  assert.strictEqual(d7.to - d7.from, 7 * 86400000);
  const today = report.resolvePeriod({ period: 'today' }, now, tz);
  assert.strictEqual(today.to, d7.to, '7d ends where today ends');
  const custom = report.resolvePeriod({ from: '2026-12-01', to: '2026-12-01' }, now, tz);
  assert.strictEqual(custom.to - custom.from, 86400000);
  assert.strictEqual(report.resolvePeriod({ period: 'all' }, now, tz).from, -Infinity);
});

test('colour is chosen only for a TTY, and never under NO_COLOR, --plain or --json', () => {
  const tty = { isTTY: true };
  assert.strictEqual(report.wantColor({}, tty, {}), true);
  assert.strictEqual(report.wantColor({}, { isTTY: false }, {}), false);
  assert.strictEqual(report.wantColor({}, tty, { NO_COLOR: '1' }), false);
  assert.strictEqual(report.wantColor({ plain: true }, tty, {}), false);
  assert.strictEqual(report.wantColor({ json: true }, tty, {}), false);
});

// ---- end to end, real pricing, isolated HOME -------------------------------------------

function writeFixture(dir, sessionId, whenMs) {
  const projDir = path.join(dir, 'claude', 'projects', '-tmp-fixture');
  const subDir = path.join(projDir, sessionId, 'subagents');
  fs.mkdirSync(subDir, { recursive: true });
  const iso = (ms) => new Date(ms).toISOString();
  const usage = (i, o) => ({ input_tokens: i, output_tokens: o, cache_read_input_tokens: 0,
    cache_creation: { ephemeral_5m_input_tokens: 0, ephemeral_1h_input_tokens: 0 } });
  const main = [
    { type: 'user', sessionId, timestamp: iso(whenMs),
      message: { role: 'user', content: 'Refactor this module and prove the fix.' } },
    { type: 'assistant', sessionId, timestamp: iso(whenMs + 1000), requestId: 'req_main_1',
      message: { id: 'msg_main_1', role: 'assistant', model: 'claude-opus-5',
                 usage: usage(1000, 2000), content: [{ type: 'text', text: 'ok' }] } },
  ];
  fs.writeFileSync(path.join(projDir, sessionId + '.jsonl'),
    main.map((o) => JSON.stringify(o)).join('\n') + '\n');
  const sub = [];
  for (let i = 0; i < 2; i++) {
    sub.push({ type: 'user', sessionId, isSidechain: true, timestamp: iso(whenMs + 2000 + i),
      message: { role: 'user', content: 'find the file' } });
    sub.push({ type: 'assistant', sessionId, isSidechain: true,
      timestamp: iso(whenMs + 3000 + i), requestId: 'req_sub_' + i,
      message: { id: 'msg_sub_' + i, role: 'assistant', model: 'claude-haiku-4-5',
                 usage: usage(1000000, 1000000), content: [{ type: 'text', text: 'found it' }] } });
  }
  fs.writeFileSync(path.join(subDir, 'agent-' + sessionId + '.jsonl'),
    sub.map((o) => JSON.stringify(o)).join('\n') + '\n');
  return path.join(projDir, sessionId + '.jsonl');
}

function cli(home, args) {
  const env = Object.assign({}, process.env, {
    CHEAPER_PEEK_HOME: home,
    CHEAPER_EVENTS_DIR: path.join(home, '.cheaper', 'events'),
    CHEAPER_LEDGER_FILE: path.join(home, 'lifetime.json'),
    CHEAPER_LEGACY_FILE: path.join(home, '.cheaper', 'legacy_chats.json'),
    CLAUDE_CONFIG_DIR: path.join(home, 'claude'),
    CHEAPER_PORT: '59998',
    CHEAPER_QUIET: '1',
  });
  delete env.NO_COLOR;
  const r = spawnSync(process.execPath, [CLI].concat(args), { env, encoding: 'utf8' });
  return { code: r.status, out: r.stdout || '', err: r.stderr || '' };
}

function localNoonToday() {
  const n = new Date();
  return new Date(n.getFullYear(), n.getMonth(), n.getDate(), 12, 0, 0, 0).getTime();
}

test('E2E: an empty store prints the empty state and a valid --json document', () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-report-empty-'));
  const r = cli(home, ['report', '--plain', '--width', '60']);
  assert.strictEqual(r.code, 0, r.err);
  assert.match(r.out, /No calls recorded yet/);
  assert.ok(ASCII_ONLY.test(r.out));
  const j = JSON.parse(cli(home, ['report', '--json']).out);
  assert.strictEqual(j.schema, 'cheaper.report/1');
  assert.strictEqual(j.store_events, 0);
});

test('E2E: report totals equal the `peek --tagline` figures for the same chat', () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-report-e2e-'));
  const transcript = writeFixture(home, '7d0e1c2b-aaaa-bbbb-cccc-dddddddddddd', localNoonToday());
  const t = cli(home, ['peek', '--tagline', '--transcript', transcript, '--format', 'plain', '--json']);
  assert.strictEqual(t.code, 0, t.err);
  const tag = JSON.parse(t.out);
  assert.ok(tag.result, 'the tagline priced the chat');
  assert.strictEqual(tag.events.written, 3);

  for (const period of ['today', '7d', '30d', 'month', 'all']) {
    const r = cli(home, ['report', '--json', '-p', period]);
    assert.strictEqual(r.code, 0, r.err);
    const j = JSON.parse(r.out);
    // --json schema
    for (const k of ['schema', 'period', 'store_events', 'window', 'tokens', 'breakdowns',
                     'project', 'daily', 'catalog']) assert.ok(k in j, `--json lacks "${k}"`);
    for (const k of ['model', 'tier', 'harness']) assert.ok(Array.isArray(j.breakdowns[k]));
    assert.strictEqual(j.period.name, period);
    const e = j.window.estimated;
    assert.ok(e && e.calls === 3, `${period}: all three calls are in the window`);
    // THE PARITY: same chat, same store, same figures.
    assert.ok(Math.abs(e.saved - tag.result.dollarsSaved) < 1e-9,
      `${period}: report saved ${e.saved} != tagline ${tag.result.dollarsSaved}`);
    assert.ok(Math.abs(e.spent - tag.result.totalSpent) < 1e-9,
      `${period}: report spent ${e.spent} != tagline ${tag.result.totalSpent}`);
    // Token split adds back to the store's own totals (no cache on this fixture, so the
    // tagline's in+out total is comparable too).
    const s = j.tokens.estimated;
    assert.strictEqual(s.input + s.output + s.cacheRead + s.cacheWrite, s.total);
    assert.strictEqual(s.total, e.tokens + j.window.unpricedTokens);
    assert.strictEqual(s.total, tag.result.totalTokens);
    assert.strictEqual(j.window.events.measured, 0, 'no gateway calls in this fixture');
  }

  const plain = cli(home, ['report', '--plain', '-p', '7d', '--width', '80']);
  assert.strictEqual(plain.code, 0, plain.err);
  assert.ok(ASCII_ONLY.test(plain.out), 'piped output is plain ASCII');
  assert.match(plain.out, /ESTIMATED/);
  assert.match(plain.out, /claude-haiku-4-5/);
  const money = tag.result.dollarsSaved;
  const shown = '$' + (Math.round(money * 100) / 100).toLocaleString('en-US',
    { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  if (money < 100) assert.ok(plain.out.includes(shown), `report shows ${shown}`);
});

test('E2E: bad arguments exit 2 with a usage line', () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-report-args-'));
  const r = cli(home, ['report', '-p', 'fortnight']);
  assert.strictEqual(r.code, 2);
  assert.match(r.err, /unknown period/);
});
