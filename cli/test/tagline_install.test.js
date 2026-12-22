'use strict';
// Tests for the cross-harness tagline installer: the managed block must be
// idempotent, must never disturb the user's surrounding content, and must be
// cleanly removable.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const T = require('../src/tagline_install');

test('managed block is idempotent and preserves surrounding content', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tl-'));
  const f = path.join(dir, 'AGENTS.md');
  fs.writeFileSync(f, '# My Agents\n\nExisting rule the user wrote.\n');
  T.upsertMdBlock(f, 'codex');
  T.upsertMdBlock(f, 'codex'); // second run must not duplicate
  const s = fs.readFileSync(f, 'utf8');
  assert.equal(s.split(T.START).length - 1, 1, 'exactly one start marker');
  assert.equal(s.split(T.END).length - 1, 1, 'exactly one end marker');
  assert.ok(s.includes('Existing rule the user wrote.'), 'preserved user content');
  assert.ok(s.includes('cheaper peek --tagline --current --harness codex'), 'scoped command present');

  T.removeTarget({ file: f, format: 'md' });
  const after = fs.readFileSync(f, 'utf8');
  assert.ok(!after.includes(T.START), 'block removed');
  assert.ok(after.includes('Existing rule the user wrote.'), 'user content survives removal');
  fs.rmSync(dir, { recursive: true, force: true });
});

test('creates a fresh file when none exists', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tl2-'));
  const f = path.join(dir, 'nested', 'AGENTS.md');
  T.upsertMdBlock(f, 'grok');
  const s = fs.readFileSync(f, 'utf8');
  assert.ok(s.startsWith(T.START));
  assert.ok(s.includes('--harness grok'));
  fs.rmSync(dir, { recursive: true, force: true });
});

test('mdc rule file is well-formed for Cursor', () => {
  const mdc = T.mdcFile('cursor');
  assert.match(mdc, /^---\ndescription: /);
  assert.match(mdc, /alwaysApply: true/);
  assert.match(mdc, /--harness cursor/);
});

// B2 (savings backlog): these blocks sit in files every harness loads on EVERY turn, so
// their size is a per-request cost. The block was 1,054 bytes; keep it under 500 so a
// later edit cannot quietly grow it back, and keep the rules it must still carry.
test('the managed block stays small and still carries its rules', () => {
  for (const t of T.TARGETS) {
    const block = t.format === 'mdc' ? T.mdcFile(t.key) : T.mdBlock(t.key);
    assert.ok(Buffer.byteLength(block) < 500, `${t.key}: ${Buffer.byteLength(block)} bytes`);
    assert.ok(block.includes(`cheaper peek --tagline --current --harness ${t.key} --format markdown`), t.key);
    assert.match(block, /silently/);
    assert.match(block, /never show the command or compose the numbers/);
    assert.match(block, /if it\s+prints nothing, add nothing/);
  }
});
