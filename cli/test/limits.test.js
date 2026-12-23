'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const { tmpdir, cleanup } = require('./helpers/tmp');
const limits = require('../src/limits');

const GATEWAY = path.join(__dirname, '..', 'assets', 'gateway');
// The same cases the gateway's test_limits.py reads, so the two readers cannot drift apart.
const CASES = JSON.parse(fs.readFileSync(path.join(GATEWAY, 'tests', 'fixtures', 'limits_broken.json'), 'utf8'));

// id: [warn, hard, status, max_level] -- the spec's limit table, then the feature limits.
const SHIPPED = {
  wait_p95_ms: [100, 200, 'policy', 2],
  wait_one_ms: [null, 1000, 'design', 0],
  wait_s_per_usd: [60, 120, 'proposed', 0],
  mem_total_mb: [300, 500, 'proposed', 3],
  mem_growth_mb_per_1k: [1, 5, 'proposed', 3],
  cpu_idle_pct: [1, 3, 'proposed', 3],
  cpu_busy_pct: [15, 40, 'proposed', 3],
  disk_work_mb: [100, 200, 'proposed', 1],
  disk_temp_growth_mb_per_1k: [0, 1, 'proposed', 1],
  proc_count: [4, 6, 'design', 1],
  proc_orphans: [null, 1, 'design', 0],
  hook_p95_ms: [100, 250, 'proposed', 1],
  hook_one_ms: [null, 3000, 'proposed', 0],
  engine_restarts_10m: [3, 5, 'design', 3],
  f_wait_p95_ms: [null, 100, 'policy', 0],
  f_cpu_ms: [null, 20, 'proposed', 0],
  f_mem_kept_mb: [null, 10, 'proposed', 0],
  f_mem_growth_mb_per_1k: [null, 0.5, 'proposed', 0],
  light_wait_ms: [null, 20, 'proposed', 0],
  light_cpu_ms: [null, 5, 'proposed', 0],
  light_mem_mb: [null, 1, 'proposed', 0],
};

test.after(cleanup);

test('the shipped file has every limit with the figures and status of the spec', () => {
  const got = limits.load();
  assert.strictEqual(got.error, null);
  assert.deepStrictEqual(Object.keys(got.limits).sort(), Object.keys(SHIPPED).sort());
  for (const [id, [warn, hard, status, level]] of Object.entries(SHIPPED)) {
    const l = got.limits[id];
    assert.deepStrictEqual([l.warn, l.hard, l.status, l.max_level], [warn, hard, status, level], id);
    for (const field of ['unit', 'window', 'source']) assert.ok(l[field], `${id}.${field}`);
    assert.strictEqual(l.measured, null, id);
    assert.strictEqual(limits.acts(l), status !== 'proposed', id);
  }
});

test('broken files give "warn only" and never throw', () => {
  assert.ok(CASES.length >= 20);
  const dir = tmpdir('limits-');
  CASES.forEach((c, i) => {
    const file = path.join(dir, `${i}.json`);
    if (c.text !== null) fs.writeFileSync(file, c.text);
    const got = limits.load(file);
    assert.strictEqual(got.error, c.error, c.name);
    assert.deepStrictEqual(Object.keys(got.limits).sort(), Object.keys(c.expect).sort(), c.name);
    for (const [id, want] of Object.entries(c.expect)) {
      const l = got.limits[id];
      assert.deepStrictEqual(
        { acts: limits.acts(l), status: l.status, warn: l.warn, hard: l.hard, max_level: l.max_level }, want, c.name);
    }
  });
});

test('a limit that is not there does not act', () => {
  assert.strictEqual(limits.acts(undefined), false);
  assert.strictEqual(limits.acts(null), false);
});
