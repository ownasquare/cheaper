'use strict';
// `cheaper features` and `cheaper chats` against a FAKE gateway on 127.0.0.1 that serves the
// canonical fixture. Each test names one claim; cli/scripts/attribution_cli_mutation_check.js
// breaks the source on purpose and requires the named test to go red.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const G = require('./fixtures/attribution_gateway');

const box = G.sandbox();
// Nothing in this file may touch the developer's real ~/.cheaper: HOME is the sandbox BEFORE any module
// that resolves a path from it is loaded, and the token comes from a test file, never the real one.
process.env.HOME = box.dir;
process.env.USERPROFILE = box.dir;
process.env.CHEAPER_TOKEN_FILE = box.tokenFile;
const A = require('../src/attribution');
const api = require('../src/api');
const launch = require('../src/launch');
test.after(() => box.rm());
const NOW = Date.UTC(2026, 11, 21, 12);
const clone = (o) => JSON.parse(JSON.stringify(o));

async function ask(cmd, argv, gwOpts, extra) {
  return G.withGateway(box, gwOpts, async (gw) => {
    const out = [];
    const code = await A[cmd](argv, Object.assign({ out: (s) => out.push(s), color: false, tz: 'UTC', now: NOW }, extra));
    return { code, text: out.join('\n'), lines: out, gw };
  });
}
const features = (argv, gwOpts, extra) => ask('featuresCommand', argv, gwOpts, extra);

test('filters become the exact query string the gateway receives', async () => {
  const base = '/api/v1/attribution/features';
  const cases = [
    [[], base], [['--sunset'], base], [['--window', '7d'], base + '?window=7d'], [['--window=all'], base + '?window=all'],
    [['--window', '30d', '--harness', 'claude-code', '--model', 'opus', '--effort', 'high', '--effort-raw', 'xhigh', '--verdict', 'decide', '--rank-by', 'cost'],
      base + '?window=30d&harness=claude-code&served=opus&effort=high&effort_raw=xhigh&state=decide&rank_by=cost'],
    [['--verdict', 'silent_inert'], base + '?state=silent_inert'],
    [['--window', 'today'], base + '?from=2026-12-21&to=2026-12-21&tz=UTC'],
    [['explain', 'hoist', '--window', '7d'], base + '?window=7d&limit=1000'],
  ];
  for (const [argv, url] of cases) {
    const r = await features(argv);
    assert.strictEqual(r.code, 0, argv.join(' ') + '\n' + r.text);
    assert.deepStrictEqual(r.gw.urls(), ['/healthz', url], 'for ' + argv.join(' '));
  }
  const nz = await features(['--window', 'today'], undefined, { tz: 'Pacific/Auckland' });
  assert.ok(nz.gw.urls()[1].includes('from=2026-12-22&to=2026-12-22&tz=Pacific%2FAuckland'), 'today is the LOCAL date: ' + nz.gw.urls()[1]);
  const chats = [[[], '/api/v1/attribution/chats'], [['--from', '2026-12-20', '--to', '2026-12-21'], '/api/v1/attribution/chats?from=2026-12-20&to=2026-12-21&tz=UTC']];
  for (const [argv, url] of chats) {
    const r = await ask('chatsCommand', argv);
    assert.deepStrictEqual(r.gw.urls(), ['/healthz', url]);
  }
});

test('the same-machine token travels as a header and is never printed', async () => {
  const r = await features([]);
  assert.deepStrictEqual(r.gw.seen.map((s) => s.token), [G.TOKEN, G.TOKEN]);
  assert.ok(!r.text.includes(G.TOKEN) && !r.gw.urls().join('').includes(G.TOKEN));
});

test('--json is the gateway payload and nothing invented', async () => {
  assert.deepStrictEqual(JSON.parse((await features(['--json'])).text), G.FIXTURE);
  assert.deepStrictEqual(JSON.parse((await features(['explain', 'hoist', '--json'])).text), G.FIXTURE);
  const s = JSON.parse((await features(['--sunset', '--json'])).text);
  assert.deepStrictEqual(s.features.map((f) => f.id), ['comment_strip']);
  assert.deepStrictEqual(Object.keys(s), Object.keys(G.FIXTURE), 'no key added or dropped');
  assert.deepStrictEqual(JSON.parse((await ask('chatsCommand', ['--json'])).text), G.CHATS);
});

test('each verdict family renders through the gateway', async () => {
  const p = clone(G.FIXTURE);
  const u = clone(p.features[0]);
  Object.assign(u, { id: 'loop_unroll' });
  Object.assign(u.verdict, { code: 'unmeasurable', family: 'unmeasured', label: 'Applies on 9.0% of calls but records no figure.' });
  p.features.push(u);
  const r = await features(['--all'], { features: p });          // the short view leaves out the group that is off (T074)
  for (const g of ['Contributing', 'Needs a decision', 'Fix first', 'Cannot be measured', 'Waiting for data', 'Off or not wired']) {
    assert.ok(r.text.includes(g), g + '\n' + r.text);
  }
  const titles = { contributing: 'Contributing', decide: 'Needs a decision', fix_first: 'Fix first', unmeasured: 'Cannot be measured', waiting: 'Waiting for data', inactive: 'Off or not wired' };
  for (const f of p.features) {
    const line = r.text.split('\n').find((l) => l.includes('    ' + f.id + ' '));
    assert.ok(line && line.includes(titles[f.verdict.family]) && !line.includes(f.verdict.code), f.id + ': ' + line);
  }
});

test('the evidence routes are requested only when /healthz says attribution is true', async () => {
  for (const health of [{ ok: true }, { ok: true, attribution: false }, { ok: true, attribution: 'true' }, { ok: true, attribution: 1 }]) {
    for (const cmd of ['featuresCommand', 'chatsCommand']) {
      const r = await ask(cmd, [], { health });
      assert.strictEqual(r.code, 0);
      assert.deepStrictEqual(r.gw.urls(), ['/healthz'], 'an older gateway must never be probed: ' + JSON.stringify(health));
      assert.ok(r.text.includes('does not record feature evidence yet'), r.text);
    }
  }
  const old = await features([], { healthStatus: 404, health: { error: 'x' } });
  assert.deepStrictEqual(old.gw.urls(), ['/healthz']);
  assert.strictEqual(old.code, 0);
});

test('gateway down, token refused and route missing are one plain line and exit 0; real errors exit 1', async () => {
  const down = await G.closedPort();
  process.env.CHEAPER_PORT = String(down);
  const out = [];
  assert.strictEqual(await A.featuresCommand([], { out: (s) => out.push(s), color: false }), 0);
  assert.strictEqual(out.length, 1, 'one line: ' + out.join('|'));
  assert.ok(out[0].includes('gateway is not running') && out[0].includes('cheaper gateway start'), out[0]);
  const j = [];
  assert.strictEqual(await A.featuresCommand(['--json'], { out: (s) => j.push(s), color: false }), 0);
  assert.deepStrictEqual(JSON.parse(j[0]).reason, 'gateway_not_running');
  delete process.env.CHEAPER_PORT;
  const gone = async (opts) => features([], opts);
  const t1 = await gone({ featuresStatus: 401 });
  assert.ok(t1.code === 0 && t1.lines.length === 1 && t1.text.includes('refused this request') && t1.text.includes('cheaper gateway restart'), t1.text);
  const t2 = await gone({ healthStatus: 401, health: {} });
  assert.ok(t2.code === 0 && t2.text.includes('refused this request') && t2.gw.urls().length === 1, t2.text);
  const nf = await gone({ featuresStatus: 404 });
  assert.ok(nf.code === 0 && nf.lines.length === 1 && nf.text.includes('(HTTP 404)'), nf.text);
  const bad = await gone({ featuresStatus: 400, featuresBody: { error: 'bad_param', param: 'served', expected: 'a model id or class' } });
  assert.ok(bad.code === 1 && bad.text.includes('--model') && bad.text.includes('a model id or class'), bad.text);
  const boom = await gone({ featuresStatus: 500 });
  assert.ok(boom.code === 1 && boom.text.includes('HTTP 500'), boom.text);
});

test('explain of an unknown id says so and exits 1; a known id exits 0', async () => {
  const r = await features(['explain', 'nope']);
  assert.strictEqual(r.code, 1);
  assert.ok(r.text.includes('No feature has the id "nope"') && r.text.includes('cheaper features'), r.text);
  const j = JSON.parse((await features(['explain', 'nope', '--json'])).text);
  assert.deepStrictEqual([j.ok, j.error], [false, 'unknown_feature']);
  const hostile = await features(['explain', 'bad\u001b[31mid']);
  assert.ok(!hostile.text.includes('\u001b'), 'a typed id is cleaned before it is echoed');
  assert.strictEqual((await features(['explain', 'hoist'])).code, 0);
});

test('a gateway still reading its ledger gets one honest note, not invented rows', async () => {
  const p = clone(G.FIXTURE);
  p.coverage.cache.warm = false;
  p.features.forEach((f) => { f.verdict = null; });
  const r = await features([], { features: p });
  assert.strictEqual(r.code, 0);
  assert.ok(r.text.includes('still reading its ledger for the first time') && r.text.includes('Still warming up'), r.text);
  assert.ok(!r.text.includes(G.FIXTURE.features[0].verdict.code), 'no verdict is made up while warming');
});

test('the dashboard features block has no total key and sums nothing', async () => {
  const keys = (o, acc = []) => { if (o && typeof o === 'object') for (const k of Object.keys(o)) { acc.push(k); keys(o[k], acc); } return acc; };
  const TOTALISH = /(^|_)(total|totals|sum|overall|grand|aggregate|combined)(_|$)/i;
  assert.ok(keys({ a: { grand_total: 1 } }).some((k) => TOTALISH.test(k)), 'the scan can fail: positive control');
  const b = await G.withGateway(box, undefined, () => A.dashboardBlock());
  assert.strictEqual(b.available, true);
  assert.deepStrictEqual(b.verdict_families, { contributing: 1, lab_only: 0, decide: 1, fix_first: 1, unmeasured: 0, waiting: 1, inactive: 1, warming: 0, unrecognised: 0 });
  assert.strictEqual(b.top_contributors.value_label, 'price range (estimator error not included)');
  assert.deepStrictEqual(b.top_contributors.items.map((i) => [i.id, i.estimated_share_of_spend.lo, i.estimated_share_of_spend.hi]), [['hoist', 0.004, 0.049]]);
  assert.deepStrictEqual([b.needs_a_decision.count, b.needs_a_decision.items[0].id], [1, 'comment_strip']);
  const bad = keys(b).filter((k) => TOTALISH.test(k));
  assert.deepStrictEqual(bad, [], 'a total-like key: ' + bad.join(','));
  assert.deepStrictEqual(Object.keys(await G.withGateway(box, { health: { ok: true } }, () => A.dashboardBlock())).sort(), ['available', 'note', 'reason']);
});

test('the tests run inside a sandbox HOME, never the real ~/.cheaper', () => {
  const P = require('../src/paths');
  assert.ok(P.CHEAPER_DIR.startsWith(box.dir), 'paths resolved from the real home: ' + P.CHEAPER_DIR);
  assert.strictEqual(require('../src/token').tokenPath(), box.tokenFile);
});

test('small contracts: api keeps an error body only on request, `features open` uses the Features tab, the package ships the files', async () => {
  const body = { error: 'bad_param', param: 'effort' };
  await G.withGateway(box, { featuresStatus: 400, featuresBody: body }, async () => {
    const p = '/api/v1/attribution/features';
    assert.strictEqual((await api.getJson(p)).body, undefined, 'default shape is unchanged');
    assert.deepStrictEqual((await api.getJson(p, { keepErrorBody: true })).body, body);
  });
  const calls = [];
  await A.featuresCommand(['open', '--no-open'], { launch: async (...a) => calls.push(a) });
  assert.deepStrictEqual(calls, [[['--no-open'], { tab: 'features' }]]);
  assert.deepStrictEqual([launch.tabFor('features'), launch.tabFor('nope"><x')], ['features', '']);
  const pkg = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'package.json'), 'utf8'));
  for (const f of fs.readdirSync(path.join(__dirname, '..', 'src')).filter((n) => /^attribution.*\.js$/.test(n))) {
    assert.ok(pkg.files.some((e) => ('src/' + f).startsWith(e + '/') || e === 'src/' + f), f + ' is not in package.json files');
  }
});
