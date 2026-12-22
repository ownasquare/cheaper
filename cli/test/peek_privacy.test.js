'use strict';
// Readiness gap G07: the peek report is written to ~/.cheaper/peek.json and carries one-line
// snippets of the user's own prompts. Two things were wrong with it:
//
//  * the snippet mask only caught 28+ character blobs, so a short secret typed into a prompt
//    (`password=hunter2abc`, an email, a vendor key under 28 characters) reached the file verbatim;
//  * the file was written with the default mode (0644 under the usual umask), readable by every
//    other account on the machine.
//
// HOME is pointed at a scratch directory BEFORE paths.js loads (it captures os.homedir() at require).

const os = require('os');
const fs = require('fs');
const path = require('path');
const test = require('node:test');
const assert = require('node:assert');

const SANDBOX = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-peekpriv-'));
process.env.HOME = SANDBOX;
process.env.USERPROFILE = SANDBOX;
delete process.env.CLAUDE_CONFIG_DIR;

const P = require('../src/paths');
const { snippet } = require('../src/peek/scan');
const launch = require('../src/launch');

test.after(() => { fs.rmSync(SANDBOX, { recursive: true, force: true }); });

test('a short credential-shaped string in a prompt is redacted from the snippet', () => {
  assert.ok(!snippet('please set password=hunter2abc before deploy').includes('hunter2abc'));
  assert.match(snippet('please set password=hunter2abc before deploy'), /\[redacted-credential-assignment\]/);
  assert.ok(!snippet('mail me at jo.doe@example.com').includes('jo.doe'));
  assert.match(snippet('mail me at jo.doe@example.com'), /\[redacted-email\]/);
  assert.ok(!snippet('key sk_live_abcdefgh12345678 here').includes('abcdefgh12345678'));
  assert.match(snippet('key sk_live_abcdefgh12345678 here'), /\[redacted-vendor-key\]/);
});

test('the existing masks are kept: a long blob is still elided, plain prose is untouched, 90 characters still cap it', () => {
  const blob = 'A'.repeat(40);
  assert.strictEqual(snippet(`token ${blob} end`), 'token … end');
  assert.strictEqual(snippet('refactor the   parser\nplease'), 'refactor the parser please');
  const long = snippet('word '.repeat(60));
  assert.strictEqual(long.length, 90);
  assert.ok(long.endsWith('…'));
});

test('refreshPeek writes peek.json at 0600, and tightens an older 0644 copy', { skip: process.platform === 'win32' }, () => {
  fs.mkdirSync(P.CHEAPER_DIR, { recursive: true });
  const file = path.join(P.CHEAPER_DIR, 'peek.json');
  fs.rmSync(file, { force: true });
  launch.refreshPeek();
  assert.ok(fs.existsSync(file), 'refreshPeek wrote nothing (the scan may have failed)');
  assert.strictEqual(fs.statSync(file).mode & 0o777, 0o600, 'a fresh file must be private');
  fs.chmodSync(file, 0o644);
  launch.refreshPeek();
  assert.strictEqual(fs.statSync(file).mode & 0o777, 0o600, 'the mode argument only applies on create: it must be tightened');
});
