'use strict';
// Spec 009, FR-025: the plain sentences are a display. Files, `--json`, CSV and `/api/v1/*` keep the
// raw text, byte for byte. This test proves it from this side: the printing functions never change
// the data they were given, `--json` prints the raw payload unchanged, and no module that writes an
// export or a JSON answer reads the plain-reason functions at all.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const logsMod = require('../src/logs');
const monitor = require('../src/monitor');
const api = require('../src/api');
const P = require('../src/plain_reasons');

const RAW = 'auto-escalate: unambiguous risk term /\\bdeadlock\\b/; capped to requested \'haiku\' (upgrades disabled)';
const deepFreeze = (o) => { Object.getOwnPropertyNames(o).forEach((k) => { if (o[k] && typeof o[k] === 'object') deepFreeze(o[k]); }); return Object.freeze(o); };

function capture(fn) {
  const lines = [];
  const orig = { log: console.log, clear: console.clear };
  console.log = (...a) => { lines.push(a.join(' ')); };
  console.clear = () => {};
  const done = (r) => { console.log = orig.log; console.clear = orig.clear; return { out: lines.join('\n'), r }; };
  try {
    const r = fn();
    if (r && typeof r.then === 'function') return r.then(done, (e) => { done(); throw e; });
    return done(r);
  } catch (e) { done(); throw e; }
}

test('plainReason does not change its input, and its answer is a new object', () => {
  const row = deepFreeze({ reason: RAW, why: 'x', tier: 'passthrough', classifier_tier: 'opus', unpriced_reason: 'non_2xx' });
  const a = P.plainReason(row);
  assert.strictEqual(row.reason, RAW);
  assert.ok(a.short && Array.isArray(a.details) && a !== row);
  assert.deepStrictEqual(P.plainReason(row), a, 'the same row gives the same answer');
});

test('printing a table of calls leaves the rows, and their JSON, exactly as they were', () => {
  const data = { source: 'gateway', count: 1, rows: [{ ts: Date.UTC(2026, 11, 21), basis: 'measured', grain: 'call', source: 'claude-code',
    base: 'claude-opus-5-5', served: 'claude-opus-5-5', decision: 'kept', in_tokens: 1, out_tokens: 1, baseline_usd: null, actual_usd: null,
    delta_usd: null, unpriced_reason: 'non_2xx', reason: RAW, tier: 'passthrough' }] };
  const before = JSON.stringify(data);
  deepFreeze(data);
  const { out } = capture(() => logsMod.renderTable(data));
  assert.strictEqual(JSON.stringify(data), before, 'the table changed its input');
  assert.ok(before.includes(RAW.replace(/\\/g, '\\\\')) && before.includes('non_2xx'), 'the raw text is there to be exported');
  assert.ok(out.includes('Kept: the model you asked for was used.') && !out.includes('deadlock'), out);
});

test('cheaper monitor --json prints the payload as the gateway sent it, byte for byte', async () => {
  const m = { total: 3, downgrade_rate: 33, est_savings_pct: 10, by_tier: { haiku: { count: 1 } },
    counts: { unpriced: { non_2xx: 1, something_new: 2 } },
    recent: [{ ts: 1766300000, tier: 'passthrough', reason: RAW }] };
  const orig = api.getJson;
  api.getJson = async () => ({ ok: true, body: m });
  try {
    const { out } = await capture(() => monitor.run(['--json']));
    assert.strictEqual(out, JSON.stringify(m, null, 2), 'the JSON is not the payload');
    assert.ok(out.includes('"passthrough"') && out.includes('non_2xx') && out.includes('deadlock'), 'the raw words are in it');
  } finally { api.getJson = orig; }
});

test('rendering the monitor changes nothing in the metrics', () => {
  const m = deepFreeze({ total: 1, downgrade_rate: 0, est_savings_pct: 0, by_tier: {}, counts: { unpriced: { non_2xx: 1 } },
    recent: [{ ts: 1766300000, tier: 'passthrough', reason: RAW }] });
  const before = JSON.stringify(m);
  const { out } = capture(() => monitor.render(m));
  assert.strictEqual(JSON.stringify(m), before);
  assert.ok(out.includes('kept') && out.includes('1 call (the call did not succeed)'), out);
});

test('no module that writes an export or a JSON answer reads the plain sentences', () => {
  const dir = path.join(__dirname, '..', 'src');
  const users = [];
  (function walk(d) {
    for (const f of fs.readdirSync(d, { withFileTypes: true })) {
      const p = path.join(d, f.name);
      if (f.isDirectory()) { walk(p); continue; }
      if (!f.name.endsWith('.js')) continue;
      if (/require\(['"]\.{1,2}\/(?:\.\.\/)?(?:src\/)?plain_reasons(?:\.js)?['"]\)/.test(fs.readFileSync(p, 'utf8'))) users.push(path.relative(dir, p));
    }
  })(dir);
  assert.ok(users.length >= 3, 'the scan found the modules that print: ' + users.join(', '));
  // Printers only. Anything named for an export, a CSV, a JSON answer, the api client or the store must not appear.
  const bad = users.filter((u) => /export|csv|json|api\.js|store|derive|emit|events|metrics/i.test(u));
  assert.deepStrictEqual(bad, [], 'a module that writes data reads the plain sentences: ' + bad.join(', '));
  assert.ok(users.includes('logs.js') && users.includes('monitor.js'));
});
