'use strict';
// G10: terminal brand cells. ASCII only, exact width, off in a pipe (output byte-identical to
// before), NO_COLOR strips only the new cells' colour, an unknown key is never given a brand.
const test = require('node:test');
const assert = require('node:assert/strict');

const marks = require('../src/peek/marks');
const brand = require('../src/brand');

const tty = { isTTY: true };
const pipe = { isTTY: false };

test('termCaps: the capability matrix', () => {
  assert.deepEqual(marks.termCaps(tty, {}), { marks: true, color: true });
  assert.deepEqual(marks.termCaps(tty, { NO_COLOR: '1' }), { marks: true, color: false });
  assert.deepEqual(marks.termCaps(pipe, {}), { marks: false, color: false });
  assert.deepEqual(marks.termCaps(undefined, {}), { marks: false, color: false });
  assert.deepEqual(marks.termCaps(tty, { TERM: 'dumb' }), { marks: true, color: false });
  assert.deepEqual(marks.termCaps(tty, { CHEAPER_MARKS: 'never' }), { marks: false, color: true });
  assert.deepEqual(marks.termCaps(pipe, { CHEAPER_MARKS: 'always' }), { marks: true, color: false });
  assert.deepEqual(marks.termCaps(pipe, { FORCE_COLOR: '1' }), { marks: false, color: true });
  assert.deepEqual(marks.termCaps(pipe, { FORCE_COLOR: '0' }), { marks: false, color: false });
  assert.deepEqual(marks.termCaps(tty, { CHEAPER_COLOR: 'never' }), { marks: true, color: false });
});

test('every harness and provider cell is printable ASCII of exactly CELL_W characters', () => {
  const keys = Object.keys(marks.DATA.harness);
  const pkeys = Object.keys(marks.DATA.provider);
  assert.ok(keys.length >= 55 && pkeys.length >= 10, `inspected ${keys.length} harnesses and ${pkeys.length} providers`);
  for (const k of keys) { const t = marks.tag('harness', k); assert.match(t, /^\[[A-Z0-9]{2}\]$/, k); assert.equal(t.length, marks.CELL_W); }
  for (const k of pkeys) { const t = marks.tag('provider', k); assert.match(t, /^\([A-Z0-9]{2}\)$/, k); assert.equal(t.length, marks.CELL_W); }
});

test('colour wraps the whole cell, keeps the visible width, and is skipped without caps.color', () => {
  const plain = marks.cell('harness', 'codex', { color: false });
  const col = marks.cell('harness', 'codex', { color: true });
  assert.equal(plain, '[CX]');
  assert.equal(col, '\x1b[1m[CX]\x1b[0m', 'bold in the terminal\'s own foreground, never a hue');
  assert.ok(!/38;5;|48;5;|\x1b\[3[0-7]m/.test(col), 'no colour code at all');
  assert.equal(col.replace(/\x1b\[[0-9;]*m/g, '').length, marks.CELL_W);
});

test('an unknown key never yields a registered monogram or a colour', () => {
  for (const k of ['curl/8.4.0', '', 'constructor', '__proto__', 'toString']) {
    assert.equal(marks.cell('harness', k, { color: true }), '[--]', JSON.stringify(k));
    assert.equal(marks.cell('provider', k, { color: true }), '[--]', JSON.stringify(k));
  }
  assert.equal(marks.label('harness', 'nope'), null);
});

test('the CLI entry resolves the same label the cell and the registry hold', () => {
  assert.equal(brand.ready(), true, brand.loadError() || '');
  for (const k of ['claude-code', 'codex', 'gemini', 'grok', 'opencode', 'copilot', 'pi', 'cursor']) {
    assert.equal(brand.harnessLabel(k), marks.label('harness', k), k);
  }
  assert.equal(brand.harnessLabel('not-in-the-registry'), 'not-in-the-registry', 'an absent key prints as itself');
});

test('the generated terminal data is frozen', () => {
  assert.ok(Object.isFrozen(marks.DATA));
  assert.ok(Object.isFrozen(marks.DATA.harness.codex));
});
