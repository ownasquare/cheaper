'use strict';

// Spec 006 T015 on schema 1: every price in the bundled list was either read on a vendor's own page
// (facts, with the page and the day) or is named as having no official source. Written by hand from
// the pages; never from the list.

const assert = require('node:assert');
const test = require('node:test');

const { BUNDLED_CATALOG, resolveModel } = require('../src/peek/models');
const table = require('./fixtures/catalog/facts-2026-12-24.json');

const HOSTS = ['platform.claude.com', 'developers.openai.com', 'ai.google.dev', 'docs.x.ai', 'docs.grok.com',
  'api-docs.deepseek.com', 'docs.mistral.ai', 'raw.githubusercontent.com'];

test('every bundled price has an official page and day, or is named as having none', () => {
  const ids = BUNDLED_CATALOG.map((row) => row.id).sort();
  assert.ok(ids.length >= 80);
  assert.deepStrictEqual([...Object.keys(table.facts), ...Object.keys(table.unsourced)].sort(), ids);
  assert.match(table.read_at, /^\d{4}-\d{2}-\d{2}$/);
  for (const [id, fact] of Object.entries(table.facts)) {
    const url = new URL(table.pages[fact.page]);
    assert.ok(url.protocol === 'https:' && HOSTS.includes(url.hostname), id);
  }
});

test('the price of the day equals what the page says', () => {
  const facts = Object.entries(table.facts);
  assert.ok(facts.length >= 60);
  for (const [id, fact] of facts) {
    const row = resolveModel(id, { at: table.read_at });
    assert.ok(row, id);
    const near = (got, want, what) => assert.ok(Math.abs(got - want) < 1e-9, id + ' ' + what + ': ' + got + ' != ' + want);
    near(row.in, fact.in, 'in');
    near(row.out, fact.out, 'out');
    // A page that names no cached price has none in the list either.
    if (fact.cacheRead === undefined) assert.strictEqual(row.cacheRead, undefined, id + ' cacheRead');
    else near(row.cacheRead, fact.cacheRead, 'cacheRead');
    if (fact.long) {
      near(row.longContext.in, fact.long[0], 'long in');
      near(row.longContext.out, fact.long[1], 'long out');
      if (fact.long[2] !== undefined) near(row.longContext.cacheRead, fact.long[2], 'long cacheRead');
    }
    if (fact.fast) {
      near(row.speed.fast.in, fact.fast[0], 'fast in');
      near(row.speed.fast.out, fact.fast[1], 'fast out');
    }
  }
});

test('a price change does not reprice the days before it was read', () => {
  const at = (id, day) => {
    const r = resolveModel(id, { at: day });
    return [r.in, r.out, r.cacheRead];
  };
  assert.deepStrictEqual(at('deepseek-v4-flash', '2026-12-23'), [0.14, 0.28, 0.0028]);
  assert.deepStrictEqual(at('deepseek-v4-pro', '2026-12-23'), [0.435, 0.87, 0.003625]);
  assert.deepStrictEqual(at('gemini-4-neon', '2026-12-23'), [3, 15, 3]);
  assert.deepStrictEqual(at('gemini-4-carbon', '2026-11-30'), [2, 10, 2]);
});
