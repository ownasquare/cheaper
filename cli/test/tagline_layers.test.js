'use strict';
// The token-saving-layer clause of the closing line: what the infrastructure layers (trim, delta,
// hoist, ...) did in THIS chat, printed as its own clause.
//
// Four properties, each of which has a way to go quietly wrong:
//   1. SEPARATE FROM ROUTING. Layer tokens are tokens a call did not send; routing is priced on
//      tokens it did send. The clause never changes `result`, never reaches the lifetime ledger,
//      and is not added to the routing figure.
//   2. SEPARATE FROM EACH OTHER. One layer's figure is the provider's gross count, another's a net
//      estimate. Each carries its own basis label and nothing sums them.
//   3. DOLLARS ONLY WHEN TRUSTWORTHY. The gateway values avoided tokens only, and a model outside
//      the price catalog has no dollar value; an overstated or missing figure prints no dollars.
//   4. NO EGRESS, NO NOISE. The lookup is posted only when the gateway's own metrics answer says it
//      has the route (an older build would proxy the path upstream), only when the transcript has
//      request ids, and any failure prints nothing.
//
// Everything here talks to 127.0.0.1 servers this file starts and stops; every path (~/.cheaper,
// the ledger, the token file, the harness history root) is injected into a temp dir.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const httpMod = require('http');

// Sandbox HOME BEFORE paths.js loads, for the same reason tagline.test.js does it: the tagline
// resolves its port from ~/.cheaper/gateway.pid, and the developer's real one must not leak in.
const SANDBOX = fs.mkdtempSync(path.join(os.tmpdir(), 'tagline-layers-home-'));
process.env.HOME = SANDBOX;
process.env.USERPROFILE = SANDBOX;

const TAG = path.join(__dirname, '..', 'src', 'peek', 'tagline.js');
const MODS = ['fsutil', 'adapters', 'scan', 'ledger', 'tagline'];
function freshTagline() {
  for (const m of MODS) delete require.cache[require.resolve('../src/peek/' + m)];
  return require(TAG);
}
const T = freshTagline();

// ---- pure functions --------------------------------------------------------------------

const GROSS = ['gross_cache_read'];
const ESTIMATE = ['net_cache_estimate'];
function layer(over) {
  return Object.assign({ events: 3, tokens_avoided: 12400, tokens_spent: 0, dollars_avoided: 0.09,
    calls_avoided: 0, events_unpriced: 0, bases: GROSS }, over);
}

test('chatRequestIds: newest first, de-duplicated, and only real strings', () => {
  const ids = T.chatRequestIds([
    { requestId: 'req_old', ts: 100 }, { requestId: 'req_new', ts: 300 }, { requestId: 'req_mid', ts: 200 },
    { requestId: 'req_new', ts: 301 }, { requestId: '', ts: 5 }, { requestId: null, ts: 6 },
    { requestId: 42, ts: 7 }, {}, null,
  ]);
  assert.deepStrictEqual(ids, ['req_new', 'req_mid', 'req_old']);
  assert.deepStrictEqual(T.chatRequestIds(null), []);
});

test('layerSavingsFrom: nothing to claim means null — a shadow row (0 avoided, 0 spent) is silent', () => {
  assert.strictEqual(T.layerSavingsFrom(null), null);
  assert.strictEqual(T.layerSavingsFrom({}), null);
  assert.strictEqual(T.layerSavingsFrom({ layers: {} }), null);
  assert.strictEqual(T.layerSavingsFrom({ layers: { terminate_shadow: layer({ tokens_avoided: 0 }) } }), null);
});

test('layerSavingsFrom: a gross provider figure keeps its label, is not "about", and prices when clean', () => {
  const r = T.layerSavingsFrom({ layers: { trim: layer() }, requests_asked: 9, requests_read: 9 });
  const t = r.layers[0];
  assert.strictEqual(t.name, 'trim');
  assert.strictEqual(t.basis, 'provider-reported, gross');
  assert.strictEqual(t.estimate, false);
  assert.strictEqual(t.net, 12400);
  assert.strictEqual(t.dollars, 0.09);
});

test('layerSavingsFrom: an estimate is marked as one', () => {
  const t = T.layerSavingsFrom({ layers: { hoist: layer({ bases: ESTIMATE, tokens_avoided: 3100 }) } }).layers[0];
  assert.strictEqual(t.estimate, true);
  assert.strictEqual(t.basis, 'net estimate');
});

test('layerSavingsFrom: dollars are withheld when tokens were also SPENT (the gateway prices avoided only)', () => {
  const t = T.layerSavingsFrom({ layers: { hoist: layer({ bases: ESTIMATE, tokens_avoided: 5000,
    tokens_spent: 800, dollars_avoided: 0.04 }) } }).layers[0];
  assert.strictEqual(t.net, 4200, 'the figure is NET of what the layer cost');
  assert.strictEqual(t.dollars, null);
});

test('layerSavingsFrom: dollars are withheld when any event was unpriced, or below a cent, or unknown', () => {
  const dollars = (over) => T.layerSavingsFrom({ layers: { trim: layer(over) } }).layers[0].dollars;
  assert.strictEqual(dollars({ events_unpriced: 1 }), null);
  assert.strictEqual(dollars({ dollars_avoided: 0.004 }), null);
  assert.strictEqual(dollars({ dollars_avoided: null }), null);
  assert.strictEqual(dollars({}), 0.09, 'control: the same row with none of those prints its dollars');
});

test('layerSavingsFrom: a basis this build does not know is an estimate with no label and no dollars', () => {
  // 'constructor' and '__proto__' are keys every object has: a lookup that is not an own-property
  // lookup would read them as a known basis.
  // ['', 'net_cache_estimate'] is a layer with some UNLABELLED events: mixed, not one known basis.
  for (const bases of [['some_future_basis'], [], GROSS.concat(ESTIMATE), ['constructor'], ['__proto__'],
    [''], ['', 'gross_cache_read']]) {
    const t = T.layerSavingsFrom({ layers: { trim: layer({ bases }) } }).layers[0];
    assert.strictEqual(t.basis, null, JSON.stringify(bases));
    assert.strictEqual(t.estimate, true);
    assert.strictEqual(t.dollars, null);
  }
});

test('layerSavingsFrom: a layer name that is not a plain identifier is never printed into a chat', () => {
  const r = T.layerSavingsFrom({ layers: { 'bad name$': layer(), ['x'.repeat(41)]: layer(), trim: layer() } });
  assert.deepStrictEqual(r.layers.map((l) => l.name), ['trim']);
});

test('layerSavingsFrom: biggest NET effect first, ties by name', () => {
  const r = T.layerSavingsFrom({ layers: {
    b: layer({ tokens_avoided: 100, bases: ESTIMATE }), a: layer({ tokens_avoided: 100, bases: ESTIMATE }),
    big: layer({ tokens_avoided: 9000 }), loss: layer({ tokens_avoided: 0, tokens_spent: 2000, bases: ESTIMATE }),
  } });
  assert.deepStrictEqual(r.layers.map((l) => l.name), ['big', 'loss', 'a', 'b']);
});

test('layerSentence: empty input is the empty string, and a gross layer reads as the provider\'s figure', () => {
  assert.strictEqual(T.layerSentence(null, 'plain'), '');
  assert.strictEqual(T.layerSentence({ layers: [] }, 'plain'), '');
  const s = T.layerSentence(T.layerSavingsFrom({ layers: { trim: layer() } }), 'plain');
  assert.match(s, /^ Token-saving layers, each on its own basis and apart from routing \(gateway calls only\): /);
  assert.match(s, /trim 12\.4K tokens \(provider-reported, gross, about \$0\.09\)\.$/);
});

test('layerSentence: an estimate says "about", and a net loss says it cost tokens', () => {
  const win = T.layerSentence(T.layerSavingsFrom({ layers: { hoist: layer({ bases: ESTIMATE, tokens_avoided: 3100,
    dollars_avoided: null }) } }), 'plain');
  assert.match(win, /hoist about 3\.1K tokens \(net estimate\)\./);
  const loss = T.layerSentence(T.layerSavingsFrom({ layers: { hoist: layer({ bases: ESTIMATE, tokens_avoided: 0,
    tokens_spent: 1200, dollars_avoided: null }) } }), 'plain');
  assert.match(loss, /hoist cost about 1\.2K more tokens than it saved \(net estimate\)\./);
});

test('layerSentence: layers are never summed, and at most three are named', () => {
  const ls = T.layerSavingsFrom({ layers: {
    trim: layer({ tokens_avoided: 12400 }), hoist: layer({ bases: ESTIMATE, tokens_avoided: 3100, dollars_avoided: null }),
    delta: layer({ bases: ESTIMATE, tokens_avoided: 2000, dollars_avoided: null }),
    extra_a: layer({ bases: ESTIMATE, tokens_avoided: 900, dollars_avoided: null }),
    extra_b: layer({ bases: ESTIMATE, tokens_avoided: 800, dollars_avoided: null }),
  } });
  const s = T.layerSentence(ls, 'plain');
  assert.match(s, /trim 12\.4K.*hoist about 3\.1K.*delta about 2\.0K.* and 2 other layers\./);
  assert.ok(!/extra_a|extra_b/.test(s), 'the fourth and fifth layer are counted, not named');
  const total = 12400 + 3100 + 2000 + 900 + 800;
  assert.ok(!new RegExp('\\b' + (total / 1000).toFixed(1) + 'K').test(s), 'no sum across layers: ' + s);
});

test('layerSentence: a standalone clause carries the brand; a cut list says how much it covers', () => {
  const ls = T.layerSavingsFrom({ layers: { trim: layer() }, requests_asked: 5001, requests_read: 5000, truncated: true });
  const s = T.layerSentence(ls, 'plain', 'Cheaper.app');
  assert.match(s, /^ Cheaper\.app token-saving layers, each on its own basis/);
  assert.match(s, /This covers the newest 5000 of 5001 calls\.$/);
});

test('layerSentence: every $ begins a complete amount, so the Stop hook accepts the line', () => {
  const s = 'Cheaper.app saved $2.00 and 500.0K tokens.' + T.layerSentence(
    T.layerSavingsFrom({ layers: { trim: layer({ tokens_avoided: 90_000_000, dollars_avoided: 1234.5 }) } }), 'plain');
  const AMOUNT = /\$\d{1,3}(?:,\d{3})*(?:\.\d{2})?(?![\d.,])/g;
  assert.strictEqual((s.match(/\$/g) || []).length, (s.match(AMOUNT) || []).length, s);
});

// ---- end to end: the real run() against a controlled gateway -----------------------------

function freePort() {
  return new Promise((resolve) => {
    const srv = httpMod.createServer(() => {});
    srv.listen(0, '127.0.0.1', () => { const p = srv.address().port; srv.close(() => resolve(p)); });
  });
}

function liveSummary(capable) {
  const s = {
    catalog: { priced: true, as_of: '2026-08-06', age_days: 1 },
    total: 2, baseline_model: 'claude-opus-5', top_model: 'claude-opus-5',
    by_tier: { opus: { count: 1, in_tokens: 1e6, out_tokens: 5e5 }, haiku: { count: 1, in_tokens: 4e5, out_tokens: 1e5 } },
    dollars: { saved: 2, spent: 5, gross: 2, extra: 0, billed_top: 7, savings_pct: 28.6 },
    counts: { models_changed: 1, models_upcharged: 0, examined: 2, priced: 2, unpriced_total: 0, truncated: false },
    tokens: { downgraded: 500000 }, downgraded_by_model: { 'claude-haiku-4-5': 1 }, upcharged_by_model: {},
  };
  if (capable) s.capabilities = { layer_lookup: true };
  return s;
}

// opts: { capable, lookup (body), lookupStatus, hang }
function fakeGateway(opts) {
  const state = { reqs: [], srv: null };
  return new Promise((resolve) => {
    const srv = httpMod.createServer((req, res) => {
      let body = '';
      req.on('data', (d) => { body += d; });
      req.on('end', () => {
        const url = req.url.split('?')[0];
        state.reqs.push({ method: req.method, url, body });
        const send = (code, obj) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(obj)); };
        if (url === '/metrics') return send(200, opts.summary || liveSummary(opts.capable));
        if (req.method === 'POST' && url === '/api/v1/layers/lookup') {
          if (opts.hang) return;                                  // never answers: the client's timeout
          if (opts.malformed) { res.writeHead(200, { 'content-type': 'application/json' }); return res.end('{not json'); }
          if (opts.huge) {                                        // an answer over the client's 1 MB cap
            res.writeHead(200, { 'content-type': 'application/json' });
            res.write('x'.repeat(1.2e6));
            return res.end();
          }
          return send(opts.lookupStatus || 200, opts.lookup || { layers: {} });
        }
        res.writeHead(404); res.end('no');
      });
    });
    srv.listen(0, '127.0.0.1', () => { state.srv = srv; resolve(state); });
  });
}

// A chat whose two assistant calls carry provider request ids (what the gateway stores as request_id).
function chatLines(n, model) {
  const out = [{ type: 'user', message: { role: 'user', content: 'rename foo' }, timestamp: '2026-01-01T00:00:00Z' }];
  const count = n || 2;
  for (let i = 0; i < count; i++) {
    out.push({ type: 'assistant', isSidechain: i % 2 === 1, requestId: n === 0 ? undefined : 'req_' + i,
      message: { id: 'm' + i, role: 'assistant', model: model || (i % 2 ? 'claude-haiku-4-5' : 'claude-opus-4'),
        content: [{ type: 'text', text: 'ok' }], usage: { input_tokens: 1e6, output_tokens: 1e6 } },
      timestamp: new Date(Date.UTC(2026, 0, 1, 0, 0, 1 + i)).toISOString() });
  }
  return out;
}

async function runChat(opts) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tagline-layers-'));
  const proj = path.join(dir, '.claude', 'projects', 'demo');
  fs.mkdirSync(proj, { recursive: true });
  const file = path.join(proj, 'sesL.jsonl');
  fs.writeFileSync(file, chatLines(opts.calls, opts.model).map((l) => JSON.stringify(l)).join('\n') + '\n');
  const gw = opts.gateway === false ? null : await fakeGateway(opts.gateway || {});
  const dead = gw ? null : await freePort();
  const keys = ['CHEAPER_PEEK_HOME', 'CHEAPER_LEDGER_FILE', 'CHEAPER_PORT', 'CHEAPER_TOKEN_FILE',
                'CHEAPER_DASHBOARD_URL', 'CHEAPER_QUIET'];
  const prev = {}; for (const k of keys) prev[k] = process.env[k];
  process.env.CHEAPER_PEEK_HOME = dir;
  process.env.CHEAPER_LEDGER_FILE = path.join(dir, 'lifetime.json');
  process.env.CHEAPER_PORT = String(gw ? gw.srv.address().port : dead);
  process.env.CHEAPER_TOKEN_FILE = path.join(dir, 'no-such.token');
  delete process.env.CHEAPER_DASHBOARD_URL;
  delete process.env.CHEAPER_QUIET;
  const out = []; const err = [];
  const oLog = console.log; const oErr = console.error;
  console.log = (s) => out.push(String(s));
  console.error = (s) => err.push(String(s));
  try {
    await freshTagline().run(Object.assign({ transcript: file, json: true }, opts.run || {}));
    return { json: JSON.parse(out[out.length - 1]), stderr: err.join('\n'), reqs: gw ? gw.reqs : [] };
  } finally {
    console.log = oLog; console.error = oErr;
    if (gw) await new Promise((r) => gw.srv.close(r));
    for (const k of keys) { if (prev[k] === undefined) delete process.env[k]; else process.env[k] = prev[k]; }
    fs.rmSync(dir, { recursive: true, force: true });
    for (const m of MODS) delete require.cache[require.resolve('../src/peek/' + m)];
  }
}

const TRIM_BODY = { layers: { trim: layer() }, requests_asked: 2, requests_read: 2, truncated: false,
  estimated_layers: ['delta', 'hoist'] };
const lookups = (r) => r.reqs.filter((q) => q.url === '/api/v1/layers/lookup');

test('e2e: the clause follows the routing line and the routing figure is untouched', async () => {
  const base = await runChat({ gateway: { capable: true, lookup: { layers: {} } } });
  const r = await runChat({ gateway: { capable: true, lookup: TRIM_BODY } });
  assert.strictEqual(lookups(r).length, 1);
  assert.deepStrictEqual(JSON.parse(lookups(r)[0].body), { request_ids: ['req_1', 'req_0'] }, 'newest first');
  assert.match(r.json.full, /^Cheaper\.app \(https:\/\/cheaper\.app\/love\) saved .*\$2\.00 and 500\.0K tokens by running 1 call on claude-haiku-4-5 instead of claude-opus-5/);
  assert.match(r.json.full, / Token-saving layers, each on its own basis and apart from routing \(gateway calls only\): trim 12\.4K tokens \(provider-reported, gross, about \$0\.09\)\./);
  // The same chat without any layer rows prints the same routing line, byte for byte, and the
  // routing result and the lifetime ledger are identical: nothing leaked across.
  assert.strictEqual(r.json.line, base.json.line);
  assert.deepStrictEqual(r.json.result, base.json.result);
  assert.deepStrictEqual(r.json.lifetime, base.json.lifetime);
  assert.strictEqual(base.json.layerSavings, null);
  assert.strictEqual(r.json.layerSavings.layers[0].name, 'trim');
  assert.ok(r.json.full.indexOf('Token-saving layers') > r.json.full.indexOf('claude-opus-5'));
});

test('e2e: the layer-only line (no routing figure) links the brand in markdown', async () => {
  const r = await runChat({ model: 'unpriceable-model-x', run: { format: 'markdown' },
    // A metrics answer with no dollar block, plus a model nothing can price: no routing line.
    gateway: { capable: true, lookup: TRIM_BODY, summary: { catalog: liveSummary(true).catalog,
      capabilities: { layer_lookup: true } } } });
  assert.strictEqual(r.json.line, '', 'fixture must have no routing line: ' + r.json.line);
  assert.ok(r.json.full.startsWith('[Cheaper.app](https://cheaper.app/love) token-saving layers'), r.json.full);
});

test('e2e: an OLDER gateway (no capability in its metrics answer) is never sent the ids', async () => {
  const r = await runChat({ gateway: { capable: false, lookup: TRIM_BODY } });
  assert.strictEqual(lookups(r).length, 0, 'the catch-all of an older build would proxy this upstream');
  assert.strictEqual(r.json.layerSavings, null);
  assert.ok(!/Token-saving layers/.test(r.json.full));
});

test('e2e: a chat whose transcript has no request ids makes no lookup', async () => {
  const r = await runChat({ calls: 0, gateway: { capable: true, lookup: TRIM_BODY } });
  assert.strictEqual(lookups(r).length, 0);
  assert.strictEqual(r.json.layerSavings, null);
});

test('e2e: a dead gateway prints no clause', async () => {
  const r = await runChat({ gateway: false });
  assert.strictEqual(r.json.layerSavings, null);
  assert.ok(!/Token-saving layers/.test(r.json.full));
});

test('e2e: a failing lookup (500, malformed, over 1 MB, hang) prints nothing extra, nothing on stderr, and the line still prints', async () => {
  const base = await runChat({ gateway: { capable: true, lookup: { layers: {} } } });
  for (const [name, gw] of [
    ['500', { lookupStatus: 500 }], ['malformed', { malformed: true }], ['over 1 MB', { huge: true }], ['hang', { hang: true }],
  ]) {
    const r = await runChat({ gateway: Object.assign({ capable: true, lookup: TRIM_BODY }, gw) });
    assert.strictEqual(lookups(r).length, 1, name + ': the lookup was attempted');
    assert.strictEqual(r.json.layerSavings, null, name);
    assert.ok(!/Token-saving layers/.test(r.json.full), name);
    // Each run has its own gateway, so the "See logs" link names a different port; nothing else may differ.
    const samePort = (s) => s.replace(/:\d{3,5}\b/g, ':PORT');
    assert.strictEqual(samePort(r.json.full), samePort(base.json.full),
      name + ': the routing line is printed exactly as without the lookup');
    assert.ok(!/layer|lookup/i.test(r.stderr), name + ': no notice for a lookup that failed: ' + r.stderr);
  }
  assert.strictEqual(base.json.layerSavings, null, 'no layer rows is silence, not "0 tokens saved"');
});

// Called directly rather than through run(): scanning a 5,010-line transcript is seconds of CPU, and
// under load the run's own 600 ms metrics probe can time out, which would test the probe and not the cap.
test('layerSavingsFor: more than 5000 ids sends the newest 5000 and says the figure covers part of the chat', async () => {
  const gw = await fakeGateway({ capable: true, lookup: Object.assign({}, TRIM_BODY,
    { requests_asked: 5000, requests_read: 5000 }) });
  const prev = process.env.CHEAPER_PORT;
  process.env.CHEAPER_PORT = String(gw.srv.address().port);
  try {
    const records = [];
    for (let i = 0; i < 5010; i++) records.push({ requestId: 'req_' + i, ts: 1000 + i });
    const ls = await T.layerSavingsFor(records, { layerLookup: true, outcome: T.PROBE.ANSWERED });
    const sent = JSON.parse(lookups(gw)[0].body).request_ids;
    assert.strictEqual(sent.length, 5000);
    assert.strictEqual(sent[0], 'req_5009', 'newest first');
    assert.ok(!sent.includes('req_0'), 'the oldest calls are the ones dropped');
    assert.strictEqual(ls.truncated, true);
    assert.strictEqual(ls.requestsAsked, 5010);
    assert.strictEqual(ls.requestsRead, 5000);
    assert.match(T.layerSentence(ls, 'plain'), /This covers the newest 5000 of 5010 calls\.$/);
    // The same records without the capability, or against a gateway that is not listening, ask nothing.
    const before = gw.reqs.length;
    assert.strictEqual(await T.layerSavingsFor(records, { layerLookup: false, outcome: T.PROBE.ANSWERED }), null);
    assert.strictEqual(await T.layerSavingsFor(records, { layerLookup: true, outcome: T.PROBE.UNREACHABLE }), null);
    assert.strictEqual(await T.layerSavingsFor(records, null), null);
    assert.strictEqual(gw.reqs.length, before, 'no request was made on any of the three refusals');
    // The POST goes to the port the capability was READ from, not to wherever the gateway is found
    // now: a restart onto another port could put an older build there, whose catch-all proxies it.
    const dead = await freePort();
    process.env.CHEAPER_PORT = String(dead);
    const viaProbe = await T.layerSavingsFor(records.slice(0, 3), { layerLookup: true, outcome: T.PROBE.ANSWERED,
      port: gw.srv.address().port });
    assert.ok(viaProbe, 'the lookup used the probed port, not the (dead) port the environment now names');
    assert.strictEqual(gw.reqs.length, before + 1);
  } finally {
    if (prev === undefined) delete process.env.CHEAPER_PORT; else process.env.CHEAPER_PORT = prev;
    await new Promise((r) => gw.srv.close(r));
  }
});

test.after(() => { fs.rmSync(SANDBOX, { recursive: true, force: true }); });
