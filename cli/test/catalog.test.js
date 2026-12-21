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
  newer.as_of = '2026-09-10';
  catalog.installDocument(JSON.stringify(newer), env);
  const backup = path.join(path.dirname(first.path), 'last-good.json');
  assert.strictEqual(JSON.parse(fs.readFileSync(backup)).as_of, bundled.as_of);

  assert.throws(() => catalog.installDocument(JSON.stringify(bundled), env), /older than installed/);
  assert.strictEqual(JSON.parse(fs.readFileSync(first.path)).as_of, '2026-09-10');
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
  newer.as_of = '2026-09-10';
  newer.models.unshift({
    id: 'future-test-model', family: 'openai', tier: 'sonnet', in: 1, out: 2,
    routingEligible: true,
  });
  fs.writeFileSync(file, JSON.stringify(newer));

  const { loadRuntimeCatalog } = require('../src/peek/models');
  const active = loadRuntimeCatalog(env);
  assert.strictEqual(active.source, 'operator-file');
  assert.strictEqual(active.as_of, '2026-09-10');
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
