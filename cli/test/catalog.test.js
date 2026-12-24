'use strict';

const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const test = require('node:test');

process.env.CHEAPER_CATALOG_DISABLE_RUNTIME = 'true';
const catalog = require('../src/catalog');
const bundled = JSON.parse(fs.readFileSync(
  path.join(__dirname, '..', 'assets', 'gateway', 'app', 'model_prices.json'), 'utf8'));
const clone = (value) => JSON.parse(JSON.stringify(value));

function isolatedEnv(root) {
  return Object.assign({}, process.env, {
    HOME: root,
    USERPROFILE: root,
    CHEAPER_CATALOG_FILE: path.join(root, 'catalog', 'current.json'),
    CHEAPER_CATALOG_DISABLE_RUNTIME: 'false',
  });
}

test('runtime catalog validator accepts the generated catalog and rejects unsafe shapes', () => {
  assert.doesNotThrow(() => catalog.parseCatalog(JSON.stringify(bundled)));
  assert.ok(!bundled.route_candidates.openai.opus.includes('gpt-6-astra'));

  const promoted = clone(bundled);
  promoted.models.find((entry) => entry.id === 'gpt-6-astra').routingEligible = true;
  promoted.route_targets.openai.opus = 'gpt-6-astra';
  promoted.representative.openai.top = 'gpt-6-astra';
  assert.doesNotThrow(() => catalog.parseCatalog(JSON.stringify(promoted)));

  const missingPrice = clone(bundled);
  delete missingPrice.models[0].out;
  assert.throws(() => catalog.parseCatalog(JSON.stringify(missingPrice)), /out is required|out is outside/);

  const implicitApproval = clone(bundled);
  delete implicitApproval.models[0].routingEligible;
  assert.throws(() => catalog.parseCatalog(JSON.stringify(implicitApproval)), /routingEligible must be boolean/);

  const divergentRepresentative = clone(bundled);
  divergentRepresentative.representative.openai.top = 'claude-opus-5';
  assert.throws(() => catalog.parseCatalog(JSON.stringify(divergentRepresentative)), /exactly project/);

  const canonicalDuplicate = clone(bundled);
  canonicalDuplicate.models[1].aliases = ['openai/gpt-6-astra'];
  assert.throws(() => catalog.parseCatalog(JSON.stringify(canonicalDuplicate)), /duplicate canonical/);

  const crossVendor = clone(bundled);
  crossVendor.route_targets.anthropic.haiku = crossVendor.route_targets.openai.haiku;
  assert.throws(() => catalog.parseCatalog(JSON.stringify(crossVendor)), /crosses families/);

  const crossTier = clone(bundled);
  crossTier.route_targets.anthropic.haiku = crossTier.route_targets.anthropic.opus;
  assert.throws(() => catalog.parseCatalog(JSON.stringify(crossTier)), /unsafe tier substitution/);

  const quarantined = clone(bundled);
  const target = quarantined.models.find((entry) =>
    entry.id === quarantined.route_targets.anthropic.haiku);
  target.routingEligible = false;
  assert.throws(() => catalog.parseCatalog(JSON.stringify(quarantined)), /not approved for routing/);

  const quarantinedFallback = clone(bundled);
  quarantinedFallback.models.find((entry) => entry.id === 'deepseek-v4-flash').routingEligible = false;
  assert.throws(() => catalog.parseCatalog(JSON.stringify(quarantinedFallback)), /not approved for routing/);

  const reversedWindow = clone(bundled);
  reversedWindow.models[0].window = { from: '2026-12-31', until: '2026-09-01', in: 1, out: 2 };
  assert.throws(() => catalog.parseCatalog(JSON.stringify(reversedWindow)), /must not be after/);

  const executable = clone(bundled);
  executable.models[0].id = '$(not-data)';
  assert.throws(() => catalog.parseCatalog(JSON.stringify(executable)), /id is invalid/);
});

test('install is atomic, keeps last-good, and refuses a rollback', () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-catalog-test-'));
  const env = isolatedEnv(home);
  const first = catalog.installDocument(JSON.stringify(bundled), env);
  assert.strictEqual(first.changed, true);
  assert.strictEqual(JSON.parse(fs.readFileSync(first.path)).as_of, bundled.as_of);

  const newer = clone(bundled);
  newer.as_of = '2026-12-25';
  catalog.installDocument(JSON.stringify(newer), env);
  const backup = path.join(path.dirname(first.path), 'last-good.json');
  assert.strictEqual(JSON.parse(fs.readFileSync(backup)).as_of, bundled.as_of);

  assert.throws(() => catalog.installDocument(JSON.stringify(bundled), env), /older than installed/);
  assert.strictEqual(JSON.parse(fs.readFileSync(first.path)).as_of, '2026-12-25');
  fs.rmSync(home, { recursive: true, force: true });
});

test('refresh accepts an injected downloader and records success without using the network', async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-catalog-refresh-'));
  const env = isolatedEnv(home);
  const result = await catalog.refresh({
    env,
    url: 'https://catalog.example.test/models.json',
    download: async () => JSON.stringify(bundled),
  });
  assert.strictEqual(result.document.as_of, bundled.as_of);
  const state = catalog.readState(env);
  assert.strictEqual(state.as_of, bundled.as_of);
  assert.strictEqual(state.error, null);
  assert.ok(Date.parse(state.next_attempt_at) > Date.now());
  fs.rmSync(home, { recursive: true, force: true });
});

test('runtime loader activates a validated newer file and reports malformed files', () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-catalog-loader-'));
  const env = isolatedEnv(home);
  const file = env.CHEAPER_CATALOG_FILE;
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const newer = clone(bundled);
  newer.as_of = '2026-12-25';
  newer.models.unshift({
    id: 'future-test-model', family: 'openai', tier: 'sonnet', in: 1, out: 2,
    routingEligible: true,
  });
  fs.writeFileSync(file, JSON.stringify(newer));

  const { loadRuntimeCatalog } = require('../src/peek/models');
  const active = loadRuntimeCatalog(env);
  assert.strictEqual(active.source, 'operator-file');
  assert.strictEqual(active.as_of, '2026-12-25');
  assert.strictEqual(active.models[0].id, 'future-test-model');

  fs.writeFileSync(file, '{bad json');
  const fallback = loadRuntimeCatalog(env);
  assert.strictEqual(fallback.source, 'bundled');
  assert.match(fallback.error, /Unexpected token|JSON/);
  fs.rmSync(home, { recursive: true, force: true });
});

test('catalog status makes the routing quarantine visible', () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-catalog-status-'));
  const current = catalog.status(isolatedEnv(home));
  assert.strictEqual(current.model_count, bundled.models.length);
  assert.ok(current.routing_eligible_count > 0);
  assert.ok(current.quarantined_count > 0);
  assert.strictEqual(current.routing_eligible_count + current.quarantined_count, current.model_count);
  assert.ok(current.quarantined_models.includes('gpt-6-astra'));
  fs.rmSync(home, { recursive: true, force: true });
});

// ---- 2026-12-15 refresh -----------------------------------------------------
// NEWEST_BY_FAMILY is pinned by hand from the providers' official pages
// (docs/model-catalog/2026-12-15-catalog-refresh.md), deliberately NOT derived from the
// catalog: every catalogued id resolves by construction, so a list read back from the
// catalog could never fail on the gap this guards (a current id the catalog lacks).
// When a provider ships a newer model, add it here first and watch this test go red.
const NEWEST_BY_FAMILY = {
  anthropic: { 'claude-opus-5-6': 'opus', 'claude-sonnet-5-6': 'sonnet',
    'claude-opus-5-5': 'opus', 'claude-sonnet-5-5': 'sonnet',
    'claude-haiku-5-5': 'haiku', 'claude-fable-5-2': 'opus', 'claude-mythos-5-2': 'opus' },
  openai: { 'gpt-6.3-astra': 'opus', 'gpt-6.2-sol': 'opus', 'gpt-6.1-terra': 'sonnet',
    'gpt-6-luna': 'haiku' },
  // Tiers are the Antigravity block's (owner's 2026-12-20 spec). The 2026-12-15 refresh read neon as
  // sonnet and hydrogen as haiku off Google's page; that disagreement is open (see the refresh doc).
  google: { 'gemini-4-carbon': 'opus', 'gemini-4-neon': 'opus', 'gemini-4-hydrogen': 'sonnet' },
  xai: { 'grok-4.7': 'opus' },
  mistral: { 'mistral-large-4': 'opus', 'mistral-5-flash': 'sonnet', 'mistral-5-nano': 'haiku' },
  // GitHub Copilot model picker (github/docs models-and-pricing table, 2026-12-15).
  microsoft: { 'mai-code-2': 'opus', 'mai-code-2-flash': 'haiku' },
};

test('every family\'s newest official model id resolves with its reviewed tier', () => {
  const { resolveModel } = require('../src/peek/models');
  for (const [family, ids] of Object.entries(NEWEST_BY_FAMILY)) {
    for (const [id, tier] of Object.entries(ids)) {
      const entry = resolveModel(id, { at: '2026-12-15' });
      assert.ok(entry, id + ' must resolve (newest ' + family + ' model is unpriceable)');
      assert.strictEqual(entry.family, family, id + ' family');
      assert.strictEqual(entry.tier, tier, id + ' tier');
    }
  }
  // The projected JSON (what the Python gateway loads) carries the same rows.
  const projected = new Map(bundled.models.map((entry) => [entry.id, entry]));
  for (const ids of Object.values(NEWEST_BY_FAMILY)) {
    for (const [id, tier] of Object.entries(ids)) {
      assert.ok(projected.has(id), id + ' missing from model_prices.json');
      assert.strictEqual(projected.get(id).tier, tier);
    }
  }
});

test('Claude 5.5 rows carry Anthropic\'s published 2026-12-15 rates', () => {
  const { resolveModel, ratesFor } = require('../src/peek/models');
  // Cache rates are products of float multipliers (0.1 * 1.25), so compare within 1e-12.
  const near = (actual, expected, label) => expected.forEach((want, i) =>
    assert.ok(Math.abs(actual[i] - want) < 1e-12, label + '[' + i + ']=' + actual[i] + ' want ' + want));
  const opus = resolveModel('claude-opus-5-5');
  near([opus.in, opus.out, opus.cacheRead, opus.cacheWrite, opus.cacheWrite1h],
    [4, 20, 0.2, 5, 8], 'opus-5-5');
  assert.deepStrictEqual(opus.speed.fast, { in: 8, out: 40 });
  const sonnet = resolveModel('claude-sonnet-5-5');
  near([sonnet.in, sonnet.out, sonnet.cacheRead, sonnet.cacheWrite, sonnet.cacheWrite1h],
    [2, 10, 0.1, 2.5, 4], 'sonnet-5-5');
  const haiku = resolveModel('claude-haiku-5-5');
  near([haiku.in, haiku.out, haiku.cacheRead, haiku.cacheWrite, haiku.cacheWrite1h],
    [0.1, 0.5, 0.01, 0.125, 0.2], 'haiku-5-5');
  // Over 100k prompt tokens Haiku 5.5 bills every category at 5x.
  const long = ratesFor(haiku, { inputTokens: 100001 });
  near([long.in, long.out, long.cacheRead, long.cacheWrite, long.cacheWrite1h],
    [0.5, 2.5, 0.05, 0.625, 1], 'haiku-5-5 long');
  assert.strictEqual(ratesFor(haiku, { inputTokens: 100000 }).in, 0.1);
  const fable = resolveModel('claude-fable-5-2');
  near([fable.in, fable.out, fable.cacheRead, fable.cacheWrite, fable.cacheWrite1h],
    [8, 40, 0.2, 10, 16], 'fable-5-2');
  assert.strictEqual(fable.routingEligible, false);
  assert.strictEqual(resolveModel('global.anthropic.claude-fable-5-2').id, 'claude-fable-5-2');
  assert.strictEqual(resolveModel('anthropic.claude-opus-5-5').id, 'claude-opus-5-5');
  const sol = resolveModel('gpt-5.6-sol');
  near([sol.in, sol.out, sol.cacheRead, sol.cacheWrite], [5, 30, 0.5, 6.25], 'gpt-5.6-sol');
});

test('Copilot MAI and GPT-6 Luna carry GitHub\'s published rates, promo window included', () => {
  const { resolveModel } = require('../src/peek/models');
  const { detectFamily } = require('../src/peek/pricing');
  const near = (a, b) => Math.abs(a - b) < 1e-12;
  const rates = (e) => [e.in, e.out, e.cacheRead];
  const check = (id, at, want, promo) => {
    const e = resolveModel(id, { at });
    assert.ok(e, id + ' resolves at ' + at);
    assert.ok(rates(e).every((v, i) => near(v, want[i])), id + ' @' + at + ': ' + rates(e));
    assert.strictEqual(Boolean(e.promotional), promo, id + ' promotional @' + at);
    assert.strictEqual(e.routingEligible, false, id + ' is quarantined');
  };
  // "until May 17, 2027" -> promo through 2027-05-16; "Starting May 17, 2027" -> standard.
  check('mai-code-2', '2026-12-15', [0.5, 2.5, 0.025], true);
  check('mai-code-2', '2027-05-16', [0.5, 2.5, 0.025], true);
  check('mai-code-2', '2027-05-17', [1, 5, 0.05], false);
  check('mai-code-2-flash', '2026-12-15', [0.05, 0.25, 0.005], true);
  check('mai-code-2-flash', '2027-05-17', [0.1, 0.5, 0.01], false);
  assert.strictEqual(detectFamily('mai-code-2'), 'microsoft');
  assert.strictEqual(detectFamily('mai-code-2-flash'), 'microsoft');
  assert.strictEqual(detectFamily('gemini-4-carbon'), 'google', 'the mai- pattern does not swallow other ids');
  const luna = resolveModel('gpt-6-luna', { at: '2026-12-15' });
  assert.deepStrictEqual([luna.in, luna.out, luna.cacheRead, luna.cacheWrite], [0.1, 0.5, 0.01, 0.125]);
  assert.deepStrictEqual([luna.longContext.over, luna.longContext.in, luna.longContext.out, luna.longContext.cacheRead],
    [272000, 0.2, 0.75, 0.02]);
});

test('Anthropic route targets are the 5.5 generation and OpenAI cheap leaves gpt-5-mini', () => {
  assert.deepStrictEqual(bundled.route_targets.anthropic,
    { haiku: 'claude-haiku-5-5', sonnet: 'claude-sonnet-5-5', opus: 'claude-opus-5-5' });
  assert.strictEqual(bundled.route_targets.openai.haiku, 'gpt-5.6-luna');
  // `mistral-large-4` is NOT on this list any more: the owner approved it for routing on
  // 2026-12-20 (it was quarantined pending exactly that review) and it is now Mistral's opus
  // target -- pinned by the Mistral test below, which fails if it is ever quarantined again.
  for (const id of ['claude-fable-5-2', 'claude-mythos-5-2', 'gpt-6.3-astra', 'gemini-4-carbon',
    'grok-4.7']) {
    const entry = bundled.models.find((model) => model.id === id);
    assert.strictEqual(entry.routingEligible, false, id + ' must stay quarantined');
  }
});

test('Mistral route targets are Nano / Flash / Large 4, priced, approved and tier-matched', () => {
  // Owner decision 2026-12-20: re-point off the ids Mistral lists as deprecated
  // (mistral-medium-3.5, mistral-large-3). Rates read the same day from docs.mistral.ai.
  assert.deepStrictEqual(bundled.route_targets.mistral,
    { haiku: 'mistral-5-nano', sonnet: 'mistral-5-flash', opus: 'mistral-large-4' });
  const want = {
    'mistral-5-nano': { tier: 'haiku', in: 0.105, out: 0.3, cacheRead: 0.0125 },
    'mistral-5-flash': { tier: 'sonnet', in: 0.21, out: 0.6, cacheRead: 0.025 },
    'mistral-large-4': { tier: 'opus', in: 0.7, out: 2.1, cacheRead: 0.07 },
  };
  assert.strictEqual(Object.keys(want).length, 3, 'the expectation table must not be empty');
  for (const [id, exp] of Object.entries(want)) {
    const entry = bundled.models.find((model) => model.id === id);
    assert.ok(entry, id + ' must be in the bundled catalog');
    assert.strictEqual(entry.routingEligible, true, id + ' is a route target, so it is approved');
    for (const [k, v] of Object.entries(exp)) assert.strictEqual(entry[k], v, id + '.' + k);
  }
  // The deprecated models stay PRICED -- history must not become unpriceable -- but are not targets.
  for (const id of ['mistral-medium-3.5', 'mistral-large-3', 'ministral-3-8b']) {
    assert.ok(bundled.models.find((model) => model.id === id), id + ' must stay priced');
    assert.ok(!Object.values(bundled.route_targets.mistral).includes(id), id + ' is no longer a target');
  }
});

// ---- 2026-12-23: the 5.6 rows (specs/002-feature-evaluation T090) ----------
// Rates read 2026-12-23 from platform.claude.com/docs/en/about-claude/pricing; ids from
// platform.claude.com/docs/en/about-claude/models/overview. docs/peek/2026-12-23-claude-5-6-prices.md
test('Claude 5.6 rows carry the published 2026-12-23 rates and are not route targets', () => {
  const { resolveModel } = require('../src/peek/models');
  const want = {
    'claude-opus-5-6': { tier: 'opus', in: 4, out: 20, cacheRead: 0.2, cacheWrite: 5, cacheWrite1h: 8 },
    'claude-sonnet-5-6': { tier: 'sonnet', in: 2, out: 10, cacheRead: 0.1, cacheWrite: 2.5, cacheWrite1h: 4 },
  };
  assert.strictEqual(Object.keys(want).length, 2, 'the expectation table must not be empty');
  const candidates = Object.values(bundled.route_candidates.anthropic).flat();
  assert.ok(candidates.length >= 3, 'the candidate lists were read');
  for (const [id, exp] of Object.entries(want)) {
    const entry = bundled.models.find((model) => model.id === id);
    assert.ok(entry, id + ' must be in the generated gateway table');
    for (const row of [entry, resolveModel(id, { at: '2026-12-23' })]) {
      for (const [k, v] of Object.entries(exp)) assert.strictEqual(row[k], v, id + '.' + k);
      assert.strictEqual(row.routingEligible, false, id + ' stays quarantined');
    }
    assert.ok(!candidates.includes(id), id + ' is not a route candidate');
  }
  assert.deepStrictEqual(resolveModel('claude-opus-5-6').speed, { fast: { in: 8, out: 40 } });
});

test('a model in no table gives tokens and no dollar figure, not zero', () => {
  const { costOfModel, normalizeTokens } = require('../src/peek/pricing');
  const usage = { inFresh: 1e6, outTok: 1e6 };
  const id = 'claude-sonnet-9-9';
  assert.ok(!bundled.models.some((model) => model.id === id), 'the probe id must stay uncatalogued');
  assert.strictEqual(normalizeTokens(usage).outTok, 1e6, 'the tokens are still counted');
  assert.strictEqual(costOfModel(id, usage), null, 'unknown price is null, never 0');
  assert.ok(costOfModel('claude-sonnet-5-6', usage) > 0, 'control: a catalogued id is priced');
});

// ---- 2026-12-24 refresh (spec 006 T001) --------------------------------------
// Hand-written from the vendors' lifecycle pages, never derived from the price list.
const retiredFacts = require('./fixtures/catalog/retired-2026-12-24.json');

test('no retired model is approved for automatic routing, and every retired one stays priced', () => {
  const byId = new Map(bundled.models.map((m) => [m.id, m]));
  const rows = Object.values(retiredFacts.retired).flatMap((v) => Object.entries(v));
  assert.strictEqual(rows.length, 27);
  const candidates = Object.values(bundled.route_candidates)
    .flatMap((t) => Object.values(t).flat());
  assert.ok(candidates.length > 0);
  const bad = rows.filter(([id, day]) => {
    const row = byId.get(id);
    assert.ok(row && row.in > 0 && row.out > 0, id + ' keeps its price for history');
    assert.ok(day <= bundled.as_of, id);
    return row.routingEligible !== false || candidates.includes(id);
  }).map(([id]) => id);
  assert.deepStrictEqual(bad, []);
});

test('the vendors\' API ids resolve to the price of their row', () => {
  const { resolveModel } = require('../src/peek/models');
  const entries = Object.entries(retiredFacts.apiIds);
  assert.ok(entries.length >= 10);
  for (const [apiId, rowId] of entries) {
    const found = resolveModel(apiId, { at: '2026-12-24' });
    assert.ok(found, apiId + ' is unpriced');
    assert.strictEqual(found.id, rowId, apiId);
  }
});

test('the 2026-12-24 price changes: gpt-5.5-pro long prompt and the dated Gemini 3.6 Flash price', () => {
  const { resolveModel, ratesFor } = require('../src/peek/models');
  const pro = ratesFor(resolveModel('gpt-5.5-pro', { at: '2026-12-24' }), { inputTokens: 300000 });
  assert.deepStrictEqual([pro.in, pro.out], [60, 270]);
  const at = (day) => { const e = resolveModel('gemini-3.6-flash', { at: day }); return [e.in, e.out, e.cacheRead]; };
  assert.deepStrictEqual(at('2026-12-14'), [1.5, 7.5, 0.15]);
  assert.deepStrictEqual(at('2026-12-15'), [0.75, 3.75, 0.075]);
  assert.deepStrictEqual(at('2026-12-31'), [0.75, 3.75, 0.075]);
  assert.deepStrictEqual(at('2027-01-01'), [1.5, 7.5, 0.15]);
});
