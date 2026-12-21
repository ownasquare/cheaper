'use strict';
// runBudget in cli/scripts/thread-watchdog.js reaches session_budget.py through the interpreter that
// src/gateway.js resolves, never a literal `python3`. cli/test/parity_gate_launcher.test.js fails any script
// that spawns one, and it failed dev CI from commit 97b2bbf until this fix. These tests pin the three shapes:
// the launcher's own args come first, no Python is reported not thrown, and the source holds no literal spawn.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const W = require('../scripts/thread-watchdog.js');

const BUDGET = path.join(__dirname, '..', '..', '.claude', 'hooks', 'session_budget.py');
// A stand-in launcher that echoes the argv it was given, so the argument order is observable on any OS.
const ECHO = { cmd: process.execPath, args: ['-e', 'process.stdout.write(JSON.stringify(process.argv.slice(1)))', '--'] };

test('runBudget threads the launcher prefix args first, then the script, then its own args', () => {
  const r = W.runBudget(['check', '--json'], () => ECHO);
  assert.equal(r.status, 0, String(r.stderr));
  assert.deepEqual(JSON.parse(r.stdout), [BUDGET, 'check', '--json']);
});

test('runBudget passes reserve arguments through in order', () => {
  const r = W.runBudget(['reserve', '--count', '3', '--who', 'watchdog'], () => ECHO);
  assert.equal(r.status, 0, String(r.stderr));
  assert.deepEqual(JSON.parse(r.stdout), [BUDGET, 'reserve', '--count', '3', '--who', 'watchdog']);
});

test('runBudget with no usable Python reports a failure instead of throwing', () => {
  const r = W.runBudget(['check', '--json'], () => null);
  assert.equal(r.status, 1);
  assert.equal(r.stdout, '');
  assert.match(r.stderr, /no usable Python 3/);
});

test('thread-watchdog.js holds no literal interpreter spawn (the shape the launcher guard forbids)', () => {
  const src = fs.readFileSync(path.join(__dirname, '..', 'scripts', 'thread-watchdog.js'), 'utf8');
  const LITERAL = /\b(?:spawn|spawnSync|exec|execSync|execFile|execFileSync)\s*\(\s*['"`](?:python[0-9.]*|py)\b/;
  assert.ok(src.length > 1000, 'the script was read');
  assert.doesNotMatch(src, LITERAL);
  // Positive control: the pattern matches the call it forbids.
  assert.match("spawnSync('python3', [x])", LITERAL);
});
