'use strict';
// harnesses.js: detection must find the tools that are really there and nothing
// else, and a harness may only be called routable through an endpoint the gateway
// actually serves. Every case runs against a sandbox HOME and a sandbox PATH, so the
// machine running the test cannot leak into the result.

const os = require('os');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const assert = require('node:assert');

const SANDBOX = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-harness-cov-'));
const BIN = path.join(SANDBOX, 'bin');
fs.mkdirSync(BIN);
// HOME and PATH must be set BEFORE fsutil.js / harnesses.js load: fsutil resolves ~ once.
process.env.HOME = SANDBOX;
process.env.USERPROFILE = SANDBOX;
process.env.CLAUDE_CONFIG_DIR = path.join(SANDBOX, '.claude');
process.env.CHEAPER_PEEK_HOME = SANDBOX;
delete process.env.CODEX_HOME;
process.env.PATH = BIN + path.delimiter + '/usr/bin' + path.delimiter + '/bin';

const H = require('../src/harnesses');

function fakeBin(name, target) {
  const p = path.join(BIN, name);
  if (target) fs.symlinkSync(target, p);
  else { fs.writeFileSync(p, '#!/bin/sh\nexit 0\n'); fs.chmodSync(p, 0o755); }
  return p;
}
const mk = (...parts) => fs.mkdirSync(path.join(SANDBOX, ...parts), { recursive: true });
const byKey = () => Object.fromEntries(H.detectHarnesses().map((h) => [h.key, h]));

test('an empty machine detects nothing (positive control below proves the probe works)', () => {
  const all = H.detectHarnesses();
  assert.ok(all.length >= 20, 'the registry rendered at all: ' + all.length);
  assert.deepStrictEqual(all.filter((h) => h.installed).map((h) => h.key), []);
});

test('the old ambiguous `agent` row is gone: a binary named agent detects no harness', () => {
  // On the owner's Mac `agent` is a symlink to the Grok CLI. It used to report "Agent".
  fakeBin('agent');
  const k = byKey();
  assert.strictEqual(k.agent, undefined);
  assert.deepStrictEqual(Object.values(k).filter((h) => h.installed).map((h) => h.key), []);
});

test('Cursor Agent CLI is detected by its own binary name', () => {
  fakeBin('cursor-agent');
  assert.strictEqual(byKey()['cursor-agent'].installed, true);
});

test('Cline is detected by its CLI on PATH (bin was null before)', () => {
  assert.strictEqual(byKey().cline.installed, false);
  fakeBin('cline');
  assert.strictEqual(byKey().cline.installed, true);
});

test('Sourcegraph Cody is detected by its VS Code extension storage (an extra dir)', () => {
  assert.strictEqual(byKey().cody.installed, false);
  mk('Library', 'Application Support', 'Code', 'User', 'globalStorage', 'sourcegraph.cody-ai');
  assert.strictEqual(byKey().cody.installed, true);
});

test('Continue is detected by ~/.continue, its observed config dir', () => {
  assert.strictEqual(byKey().continue.installed, false);
  mk('.continue');
  assert.strictEqual(byKey().continue.installed, true);
});

test('cloud-only products are never "detected", even if a same-named folder exists', () => {
  for (const d of ['.bolt', '.v0', path.join('.config', 'replit')]) mk(d);
  fakeBin('replit');
  const k = byKey();
  for (const key of ['bolt', 'v0', 'replit']) {
    assert.strictEqual(k[key].support, 'cloud-only', key);
    assert.strictEqual(k[key].installed, false, key);
    assert.strictEqual(k[key].route.gateway, false, key);
  }
});

test('detect-only rows are labelled detect-only, never experimental', () => {
  const extra = new Set(H.EXTRA_HARNESSES.map((h) => h.key));
  const rows = H.detectHarnesses().filter((h) => extra.has(h.key));
  assert.ok(rows.length >= 10);
  assert.deepStrictEqual(rows.filter((h) => h.status !== 'detect-only').map((h) => h.key), []);
});

test('every harness has a route row, and every row names how', () => {
  const missing = H.HARNESSES.filter((h) => !H.ROUTES[h.key]).map((h) => h.key);
  assert.deepStrictEqual(missing, []);
  for (const [k, r] of Object.entries(H.ROUTES)) assert.ok(r.how && r.how.length > 5, k);
  for (const [k, r] of Object.entries(H.ROUTES)) assert.ok(['docs', 'recall', 'unconfirmed'].includes(r.source), k);
  // An unconfirmed row may never claim a wire.
  for (const [k, r] of Object.entries(H.ROUTES)) if (r.source === 'unconfirmed') assert.strictEqual(r.wire, null, k);
});

// The gateway source is the authority on which wire formats exist. Read the bundled
// copy (cli/assets/gateway mirrors gateway/, enforced by the parity checks).
const APP = fs.readFileSync(path.join(__dirname, '..', 'assets', 'gateway', 'app', 'app.py'), 'utf8');
const posts = [...APP.matchAll(/^@app\.post\("([^"]+)"/gm)].map((m) => m[1]);

// These two pin the REGISTRY against the gateway source. They say nothing about whether a
// given tool's client actually works through the gateway; no test here runs a client.
test('every wire the registry calls routable is a real POST route on the gateway', () => {
  assert.ok(posts.length >= 2, 'parsed the gateway routes: ' + posts.join(','));
  for (const [wire, p] of Object.entries(H.GATEWAY_WIRES)) assert.ok(posts.includes(p), `${wire} -> ${p} not served`);
});

test('wires the gateway does NOT serve are never marked routable', () => {
  // If the gateway grows /v1/responses or a Gemini route, this fails on purpose:
  // update GATEWAY_WIRES and the coverage matrix together.
  assert.ok(!posts.includes('/v1/responses'), 'gateway now serves /v1/responses');
  assert.ok(!posts.some((p) => /generateContent/.test(p)), 'gateway now serves Gemini');
  for (const key of ['codex', 'gemini']) assert.strictEqual(H.routeFor(key).gateway, false, key);
  for (const key of ['claude-code', 'opencode', 'aider', 'continue', 'copilot', 'pi', 'qwen-code']) assert.strictEqual(H.routeFor(key).gateway, true, key);
});
