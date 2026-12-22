'use strict';
// Provider-qualified ids in the CLI: attribution (provider vs model) and the reader half
// of the dated provider price sheets. The Python suite (test_providers.py) executes this
// same reader against the same snapshot and compares to the cent; these cases pin the
// fail-closed rules on the Node side on their own.

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');

const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-pp-'));
process.env.CHEAPER_PROVIDER_PRICES_DIR = dir;

const pp = require('../src/peek/provider_prices');
const pricing = require('../src/peek/pricing');
const { resolveModel, todayUTC } = require('../src/peek/models');

const DAY = todayUTC();

function writeSheet(provider, day, models) {
  fs.mkdirSync(path.join(dir, provider), { recursive: true });
  fs.writeFileSync(path.join(dir, provider, `${day}.json`),
    JSON.stringify({ schema_version: 1, provider, as_of: day, source: 'fixture', models }));
  pp.invalidate();
}

writeSheet('openrouter', DAY, {
  'meta-llama/llama-3.3-70b-instruct': { in: 0.13, out: 0.4 },
  'meta-llama/llama-3.3-70b-instruct:free': { in: 0, out: 0 },
  'anthropic/claude-sonnet-9.9:batch': { in: 1, out: 5 },
});
writeSheet('hf', DAY, {
  'deepseek-ai/deepseek-v4.1-flash:baseten': { in: 0.3, out: 1.2, cacheRead: 0.007 },
  'qwen/qwen3-coder': { in: 0.2, out: 0.8 },
  'qwen/qwen3-coder:novita': { in: 0.2, out: 0.8 },
});

test('provider and model are told apart', () => {
  const a = pricing.splitProviderModel('openrouter:anthropic/claude-sonnet-9.9:batch');
  assert.equal(a.provider, 'openrouter');
  assert.equal(a.providerLabel, 'OpenRouter');
  assert.equal(a.vendor, 'anthropic');
  assert.equal(a.model, 'claude-sonnet-9.9');
  assert.equal(a.variant, 'batch');
  const b = pricing.splitProviderModel('hf:Qwen/Qwen3-Coder:novita');
  assert.deepEqual([b.provider, b.vendor, b.model, b.variant], ['hf', 'qwen', 'Qwen3-Coder', 'novita']);
  const c = pricing.splitProviderModel('claude-opus-5');
  assert.deepEqual([c.provider, c.vendor, c.model, c.variant], [null, null, 'claude-opus-5', null]);
  // The vendor is still detected through the marker, for grouping.
  assert.equal(pricing.detectFamily('openrouter:openai/gpt-5.5'), 'openai');
  assert.equal(pricing.detectFamily('hf:meta-llama/Llama-3.3-70B-Instruct'), 'meta');
});

test('OpenRouter vendor ids price from the reviewed catalog first', () => {
  const ent = resolveModel('openrouter:anthropic/claude-sonnet-5');
  assert.ok(ent);
  assert.equal(ent.id, 'claude-sonnet-5');
  assert.equal(pricing.priceSource('openrouter:anthropic/claude-sonnet-5'), 'catalog');
});

test('the provider sheet fills only SKUs the catalog lacks, at their own price', () => {
  assert.equal(pricing.priceSource('openrouter:meta-llama/llama-3.3-70b-instruct:free'), 'openrouter');
  assert.equal(pricing.costOfModel('openrouter:meta-llama/llama-3.3-70b-instruct:free',
    { inFresh: 1e6, outTok: 1e6 }), 0);
  assert.equal(pricing.costOfModel('openrouter:anthropic/claude-sonnet-9.9:batch',
    { inFresh: 1e6, outTok: 1e6 }), 6);
  assert.equal(pricing.priceSource('hf:Qwen/Qwen3-Coder:cheapest'), 'hf');
  assert.equal(resolveModel('hf:deepseek-ai/DeepSeek-V4.1-Flash:baseten').in, 0.3);
});

test('anything without a published price is unpriced, never $0', () => {
  for (const id of [
    'openrouter:nobody/never-heard-of-it',
    'openrouter:anthropic/claude-sonnet-9.9',   // only :batch is in this sheet
    'hf:deepseek-ai/DeepSeek-V4.1-Flash',       // unpinned, providers differ
    'hf:openai/gpt-5.5',                        // HF never borrows the vendor catalog
    'tgi:my-finetune',
  ]) {
    assert.equal(resolveModel(id), null, id);
    assert.equal(pricing.costOfModel(id, { inFresh: 1000, outTok: 1000 }), null, id);
    assert.equal(pricing.isPriceable(id), false, id);
    assert.equal(pricing.priceSource(id), 'unpriced', id);
  }
});

test('a row is priced from the snapshot dated on or before its own day', () => {
  writeSheet('openrouter', '2099-01-01', { 'meta-llama/llama-3.3-70b-instruct': { in: 99, out: 99 } });
  assert.equal(resolveModel('openrouter:meta-llama/llama-3.3-70b-instruct', { at: DAY }).in, 0.13);
  assert.equal(resolveModel('openrouter:meta-llama/llama-3.3-70b-instruct', { at: '2000-01-01' }), null);
  fs.rmSync(path.join(dir, 'openrouter', '2099-01-01.json'));
  pp.invalidate();
});

test('a passthrough on a provider sheet books spend and no saving', () => {
  const est = pricing.costOfModel('hf:Qwen/Qwen3-Coder:novita', { inFresh: 1e6, outTok: 1e5 });
  assert.ok(Math.abs(est - 0.28) < 1e-12);
  assert.equal(pricing.sameModel('hf:Qwen/Qwen3-Coder:novita', 'hf:Qwen/Qwen3-Coder:novita'), true);
});

test('a local model is $0 billed spend, labelled local, and split as a provider', () => {
  assert.equal(pricing.priceSource('local:llama3.2:3b'), 'local');
  assert.equal(pricing.costOfModel('local:llama3.2:3b', { inFresh: 1e6, outTok: 1e6 }), 0);
  const s = pricing.splitProviderModel('local:llama3.2:3b');
  assert.deepEqual([s.provider, s.providerLabel, s.model, s.variant], ['local', 'Local model', 'llama3.2', '3b']);
});

test.after(() => { fs.rmSync(dir, { recursive: true, force: true }); });
