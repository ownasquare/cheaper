'use strict';
// The Opus solver offers itself unasked only to a session known to run a weaker model. Handing work from a stronger
// (or unknown) model to Opus can lose quality. See docs/quality/text-for-the-model.md.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

// Sandbox before paths.js is loaded: it reads these once.
const SANDBOX = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-opus-offer-'));
process.env.HOME = SANDBOX;
process.env.USERPROFILE = SANDBOX;
process.env.CLAUDE_CONFIG_DIR = path.join(SANDBOX, '.claude');
const P = require('../src/paths');
const { COMPONENTS } = require('../src/install');
test.after(() => fs.rmSync(SANDBOX, { recursive: true, force: true }));

const ASSET = path.join(__dirname, '..', 'assets', 'plugin', 'agents', 'router-solver-opus.md');

function problems(text) {
  const d = (text.split(/^---$/m)[1] || '').replace(/\s+/g, ' ');
  const out = [];
  if (!/Choose it unasked only when you know the session's own model is weaker than Opus \(Haiku or Sonnet\)/.test(d)) out.push('no weaker-model condition');
  if (!/a stronger model, or you do not know which model it runs, do not choose it unasked/.test(d)) out.push('stronger or unknown not excluded');
  if (!/The user can always ask for it/.test(d)) out.push('explicit choice not stated');
  if (/Use whenever|Send those here DIRECTLY/i.test(d)) out.push('still offers itself on any session');
  return out;
}

const BEFORE = `---
name: router-solver-opus
description: |-
  Top-tier solver for the adaptive model router. Use whenever a task is
  correctness-critical or subtle. Send those here DIRECTLY; they are auto-escalate categories.
model: opus
---
`;

test('the check rejects the description shipped before', () => {
  assert.equal(problems(BEFORE).length, 4);
});

test('the Opus solver offers itself only to a weaker session', () => {
  const text = fs.readFileSync(ASSET, 'utf8');
  assert.deepEqual(problems(text), []);
  assert.match(text, /^name: router-solver-opus$/m);
  assert.match(text, /^model: opus$/m);
});

test('install writes that text over an older copy', () => {
  const installed = path.join(P.AGENTS_DIR, 'router-solver-opus.md');
  fs.mkdirSync(P.AGENTS_DIR, { recursive: true });
  fs.writeFileSync(installed, BEFORE);
  COMPONENTS.find((c) => c.key === 'agents').fn();
  assert.equal(fs.readFileSync(installed, 'utf8'), fs.readFileSync(ASSET, 'utf8'));
});
