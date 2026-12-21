'use strict';
// scripts/sync-prices.js sends its parity probes to a Python child over stdin as UTF-8. The
// child used to read them with sys.stdin.read(), which decodes with the process's LOCALE code
// page: cp1252 on a stock Windows runner, UTF-8 everywhere else. A non-ASCII probe id then
// arrived as mojibake, Python answered under a key JavaScript never asked about, and the gate
// reported "python returned nothing for <id>" for an id both runtimes agree on.
//
// It is the same defect K1 fixed in check-policy-parity.js (docs/model-routing-installer/
// 2026-12-21-k1-windows-parity-gate.md). It was latent here only because every probe id was
// ASCII; parityProbes() now carries two non-ASCII look-alikes, so a wrong decoding is visible.
//
// Forcing the Windows code page on the child reproduces the Windows job on ANY OS, so this
// test is red against the unfixed script on a Mac or Linux box and green against the fix.

const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const { spawnSync } = require('child_process');

const SCRIPT = path.join(__dirname, '..', 'scripts', 'sync-prices.js');

function check(env) {
  return spawnSync(process.execPath, [SCRIPT, '--check'], {
    encoding: 'utf8',
    env: Object.assign({}, process.env, env),
  });
}

test('the price gate agrees under a Windows-style cp1252 Python stdin', () => {
  const r = check({ PYTHONIOENCODING: 'cp1252', PYTHONUTF8: '0' });
  const out = r.stdout + r.stderr;
  assert.strictEqual(r.status, 0, 'the gate failed under cp1252 stdin:\n' + out);
  assert.match(out, /cross-runtime parity: \d+ ids agree/);
  assert.doesNotMatch(out, /python returned nothing|PARITY:/);
});

test('the same gate agrees in the default environment, and counts the non-ASCII probes', () => {
  const r = check({});
  const out = r.stdout + r.stderr;
  assert.strictEqual(r.status, 0, out);
  const m = /cross-runtime parity: (\d+) ids agree/.exec(out);
  assert.ok(m, out);
  // A non-empty companion to the checks above: the probe set must really include the two
  // non-ASCII ids, or the cp1252 test would pass over ASCII-only input and prove nothing.
  const src = require('fs').readFileSync(SCRIPT, 'utf8');
  assert.match(src, /claude-opus-5\\u00a0/);
  assert.match(src, /cl\\u00e1ude-opus-5/);
});
