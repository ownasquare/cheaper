'use strict';
// `cheaper profile`: see and choose the savings profile (Speed, Balanced, Quality).
//
// The REAL dispatcher (bin/cheaper.js) runs as a child process against a stub gateway that lives in this
// process, so the child is started ASYNCHRONOUSLY (a synchronous spawn would block the event loop the stub is
// on). The stub serves the committed payload fixture for five real states (cli/test/fixtures/
// features_payload_profile.json: shipped_default, default, applied_exact, custom, paused), enforces the token
// and the admin header the way the real gateway does, and records every request. HOME is a sandbox and the
// token is a test value, so nothing here can touch a real ~/.cheaper or a real gateway.
//
// What the tests pin: the command prints the SERVER's strings and computes nothing. Every expectation about a
// printed string is read out of the fixture (or out of a sentinel the test plants), never restated, and the
// perturbed payload makes each total differ from its list length so a CLI that counts list items goes red.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const http = require('http');
const path = require('path');
const { execFile } = require('child_process');
const G = require('./fixtures/attribution_gateway');
const P = require('../src/profile');

const BIN = path.join(__dirname, '..', 'bin', 'cheaper.js');
const STATES = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'features_payload_profile.json'), 'utf8'));
const STATE_NAMES = ['shipped_default', 'default', 'applied_exact', 'custom', 'paused'];
const box = G.sandbox();
const other = G.sandbox();                                // a token file holding a DIFFERENT token
fs.writeFileSync(other.tokenFile, 'ffffffffffffffffffffffffffffffff\n', { mode: 0o600 });
test.after(() => { box.rm(); other.rm(); });

test('the CLI copy of the profile payload fixture is byte for byte the gateway one', () => {
  // The gateway's test_profiles_api.py pins its fixture to the real route; this one pins the CLI's copy to that file.
  const gateway = path.join(__dirname, '..', 'assets', 'gateway', 'tests', 'fixtures', 'features_payload_profile.json');
  const mine = path.join(__dirname, 'fixtures', 'features_payload_profile.json');
  assert.ok(Object.keys(STATES).length === STATE_NAMES.length, 'the five states were read');
  assert.ok(fs.readFileSync(mine).equals(fs.readFileSync(gateway)),
    'copy cli/assets/gateway/tests/fixtures/features_payload_profile.json over cli/test/fixtures/features_payload_profile.json');
});

const clone = (o) => JSON.parse(JSON.stringify(o));
const flat = (s) => String(s).replace(/\s+/g, ' ');

// The stub. `get` and `put` are optional overrides (send, req, raw) for a test that needs a particular answer;
// the defaults are the real gateway's behaviour for a request that is allowed.
function startStub(o) {
  const opts = o || {};
  const seen = [];
  const srv = http.createServer((req, res) => {
    let raw = '';
    req.on('data', (d) => { raw += d; });
    req.on('end', () => {
      seen.push({ method: req.method, url: req.url, headers: req.headers, body: raw });
      const send = (code, body) => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(body)); };
      if (req.headers['x-cheaper-token'] !== G.TOKEN) return send(401, { detail: 'token required' });
      const route = req.url.split('?')[0];                    // a query string must not hide behind a 404: the test reads the URL
      if (req.method === 'GET' && route === '/api/v1/features') return opts.get ? opts.get(send, req) : send(200, opts.payload || STATES.default);
      if (req.method === 'PUT' && route === '/api/v1/features/profile') {
        if (req.headers['x-cheaper-admin'] !== '1') return send(403, { error: 'missing_admin_header' });
        return opts.put ? opts.put(send, req, raw) : send(200, { profile: STATES.applied_exact.profile, changed: { on: 0, shadow: 0, released: 0 } });
      }
      return send(404, { error: 'unknown_route' });
    });
  });
  return new Promise((resolve) => srv.listen(0, '127.0.0.1', () => resolve({
    port: srv.address().port, seen,
    close: () => new Promise((r) => { srv.close(r); if (srv.closeAllConnections) srv.closeAllConnections(); }),
  })));
}

function cheaper(args, port, tokenFile) {
  const env = Object.assign({}, process.env, { HOME: box.dir, USERPROFILE: box.dir, TZ: 'UTC',
    CLAUDE_CONFIG_DIR: path.join(box.dir, '.claude'), CHEAPER_TOKEN_FILE: tokenFile || box.tokenFile, CHEAPER_PORT: String(port) });
  delete env.NO_COLOR;
  return new Promise((resolve) => {
    execFile(process.execPath, [BIN, ...args], { env, encoding: 'utf8', timeout: 60000 }, (err, stdout, stderr) => resolve({
      code: err ? (typeof err.code === 'number' ? err.code : 1) : 0, stdout, stderr, out: stdout + stderr }));
  });
}

async function viaStub(args, opts, tokenFile) {
  const gw = await startStub(opts);
  try { const r = await cheaper(args, gw.port, tokenFile); r.seen = gw.seen; return r; } finally { await gw.close(); }
}

// ---------------------------------------------------------------------------------------------- show

for (const name of STATE_NAMES) {
  test('show, fixture state ' + name + ': the server\'s own strings, one GET, nothing else', async () => {
    const profile = STATES[name].profile;
    const r = await viaStub(['profile'], { payload: STATES[name] });
    assert.strictEqual(r.code, 0, r.out);
    assert.strictEqual(r.stderr, '', 'a good run says nothing on stderr');
    const lines = r.stdout.split('\n');
    const selected = profile.options.find((o) => o.id === profile.selected.id);
    assert.ok(lines.includes('  Savings profile: ' + selected.label), r.stdout);
    assert.ok(lines.includes('  ' + profile.status.text), 'the server\'s status text, verbatim\n' + r.stdout);
    assert.strictEqual(profile.options.length, 3);
    for (const o of profile.options) {
      const row = lines.find((l) => l.includes(o.label + ' ') && l.includes(o.caption));
      assert.ok(row, 'a row for ' + o.id + '\n' + r.stdout);
      assert.ok(row.includes('(' + o.on_total + ' on, ' + o.waiting_total + ' waiting for evidence)'), row);
      assert.strictEqual(row.startsWith('  * '), o.id === profile.selected.id, 'only the selected row is starred: ' + row);
    }
    assert.ok(flat(r.stdout).includes(flat(profile.note)), 'the server\'s note\n' + r.stdout);
    // the apply line only when the server offered an action, and with the command from the action itself
    const act = profile.status.action;
    if (act) assert.ok(lines.includes('  ' + act.label + ': cheaper profile ' + act.profile), r.stdout);
    else assert.ok(!/cheaper profile (speed|balanced|quality)/.test(r.stdout), 'no action from the server, no apply line\n' + r.stdout);
    // the differ line: N is held + outside, and the server's own status text carries the same N
    const n = profile.held_total + profile.outside_total;
    if (n > 0) {
      assert.strictEqual(Number(/(\d+) of your settings differ/.exec(profile.status.text)[1]), n, 'fixture sanity');
      assert.ok(lines.includes('  ' + n + ' of your settings differ from this profile'), r.stdout);
    } else assert.ok(!r.stdout.includes('differ from this profile'), r.stdout);
    // the transport: one GET of the admin route, the token as a header, never in the URL, no write
    assert.deepStrictEqual(r.seen.map((s) => s.method + ' ' + s.url), ['GET /api/v1/features']);
    assert.strictEqual(r.seen[0].headers['x-cheaper-token'], G.TOKEN);
    assert.ok(!r.out.includes(G.TOKEN), 'the token is never printed');
  });
}

test('show prints the server\'s numbers, not counts of its lists, and skips a key it was not sent', async () => {
  const p = clone(STATES.shipped_default);
  p.zzz_future_key = { anything: true };                         // unknown keys are ignored
  p.profile.zzz_future_key = 'FUTURE_SENTINEL';
  p.profile.status.text = 'SENTINEL status text with a \u00b7 in it.';
  p.profile.note = 'SENTINEL note ' + 'word '.repeat(60) + 'end.';
  p.profile.error = 'store profile ignored: SENTINEL';
  const [a, b, c] = p.profile.options;
  a.on = ['x', 'y', 'z']; a.on_total = 250;                      // capped list, big total: print the total
  a.waiting = []; a.waiting_total = 7;                           // empty list, non-zero total
  a.shadow = []; a.shadow_total = 4;
  delete b.on_total; delete b.waiting_total; delete b.shadow_total;   // keys the server did not send
  c.caption = 'SENTINEL caption';
  p.profile.held = []; p.profile.held_total = 3;
  p.profile.outside = []; p.profile.outside_total = 4;
  const r = await viaStub(['profile', 'show'], { payload: p });
  assert.strictEqual(r.code, 0, r.out);
  const lines = r.stdout.split('\n');
  assert.ok(lines.includes('  SENTINEL status text with a \u00b7 in it.'), r.stdout);
  const rowA = lines.find((l) => l.includes(a.label + ' '));
  assert.ok(rowA.includes('(250 on, 4 in shadow, 7 waiting for evidence)'), rowA);
  const rowB = lines.find((l) => l.includes(b.label + ' '));
  const mark = b.id === p.profile.selected.id ? '*' : ' ';
  assert.strictEqual(rowB, '  ' + mark + ' ' + b.label.padEnd(Math.max(a.label.length, b.label.length, c.label.length)) + '  ' + b.caption, 'nothing is printed for a missing total');
  assert.ok(lines.find((l) => l.includes(c.label + ' ')).includes('SENTINEL caption'), r.stdout);
  assert.ok(lines.includes('  7 of your settings differ from this profile'), r.stdout);
  assert.ok(flat(r.stdout).includes(flat(p.profile.note)), 'the whole note, wrapped but unchanged\n' + r.stdout);
  assert.ok(lines.includes('  Gateway notice: store profile ignored: SENTINEL'), r.stdout);
  assert.ok(!r.out.includes('zzz_future_key') && !r.out.includes('FUTURE_SENTINEL'), 'unknown keys are not printed');
});

test('show --json prints the profile object only, as the server sent it', async () => {
  for (const name of ['shipped_default', 'custom']) {
    const r = await viaStub(['profile', 'show', '--json'], { payload: STATES[name] });
    assert.strictEqual(r.code, 0, r.out);
    assert.deepStrictEqual(JSON.parse(r.stdout), STATES[name].profile);
    assert.ok(r.stdout.trim().startsWith('{') && r.stdout.trim().endsWith('}'), 'JSON and nothing else on stdout');
    assert.ok(!('features' in JSON.parse(r.stdout)), 'only the profile object, not the whole payload');
  }
  const bare = await viaStub(['profile', '--json'], { payload: STATES.paused });
  assert.deepStrictEqual(JSON.parse(bare.stdout), STATES.paused.profile, 'bare --json is show --json');
});

// ---------------------------------------------------------------------------------------------- apply and clear

test('apply speed, balanced, quality: ONE PUT, both headers, the exact body, the token never in the URL', async () => {
  for (const id of P.NAMES) {
    const answer = { profile: clone(STATES.applied_exact.profile), changed: { on: 3, shadow: 1, released: 2 } };
    answer.profile.status.text = 'SENTINEL applied ' + id;
    const r = await viaStub(['profile', id], { put: (send) => send(200, answer) });
    assert.strictEqual(r.code, 0, r.out);
    assert.deepStrictEqual(r.stdout.split('\n').filter(Boolean), ['  SENTINEL applied ' + id, '  switched on 3, shadow 1, released 2']);
    assert.strictEqual(r.seen.length, 1, 'one request, no GET first');
    const q = r.seen[0];
    assert.strictEqual(q.method, 'PUT');
    assert.strictEqual(q.url, '/api/v1/features/profile', 'no query string at all');
    assert.strictEqual(q.headers['x-cheaper-token'], G.TOKEN);
    assert.strictEqual(q.headers['x-cheaper-admin'], '1');
    assert.match(q.headers['content-type'], /^application\/json/);
    assert.deepStrictEqual(JSON.parse(q.body), { profile: id });
    assert.ok(!q.url.includes(G.TOKEN) && !q.body.includes(G.TOKEN), 'the token is a header, nothing else');
    assert.ok(!r.out.includes(G.TOKEN), 'the token is never printed');
  }
});

test('apply accepts a capitalised name, and sends the lower case id the gateway knows', async () => {
  const r = await viaStub(['profile', 'Speed']);
  assert.strictEqual(r.code, 0, r.out);
  assert.deepStrictEqual(JSON.parse(r.seen[0].body), { profile: 'speed' });
});

test('apply prints only the changed counts the server sent', async () => {
  const r = await viaStub(['profile', 'balanced'], { put: (send) => send(200, { profile: STATES.default.profile, changed: { released: 5 } }) });
  assert.deepStrictEqual(r.stdout.split('\n').filter(Boolean), ['  ' + STATES.default.profile.status.text, '  released 5']);
  const bare = await viaStub(['profile', 'balanced'], { put: (send) => send(200, {}) });
  assert.strictEqual(bare.code, 0, bare.out);
  assert.deepStrictEqual(bare.stdout.split('\n').filter(Boolean), ['  The savings profile is now balanced.']);
});

test('clear sends {"profile": null} and prints the new status text', async () => {
  const r = await viaStub(['profile', 'clear'], { put: (send) => send(200, { profile: STATES.shipped_default.profile, changed: { on: 0, shadow: 0, released: 2 } }) });
  assert.strictEqual(r.code, 0, r.out);
  assert.strictEqual(r.seen.length, 1);
  assert.strictEqual(r.seen[0].body, '{"profile":null}');
  assert.strictEqual(r.seen[0].headers['x-cheaper-admin'], '1');
  assert.deepStrictEqual(r.stdout.split('\n').filter(Boolean), ['  ' + STATES.shipped_default.profile.status.text, '  switched on 0, shadow 0, released 2']);
});

// ---------------------------------------------------------------------------------------------- on, off (T073)

// A profile object as a gateway with the pause switch answers it: the fixture's, with the fields a test names.
function switched(fields) {
  return Object.assign(clone(STATES.applied_exact.profile),
    { enabled: true, last: 'quality', switched_on: 2, why_none: null, not_fitting: [], by_hand: [] }, fields);
}

test('on and off: ONE PUT of {"enabled": ...}, both headers, exit 0, the server\'s status text and counts', async () => {
  for (const [word, enabled] of [['on', true], ['off', false]]) {
    const answer = { profile: switched({ enabled }), changed: { on: 0, shadow: 0, released: 0 } };
    answer.profile.status.text = 'SENTINEL switched ' + word;
    const r = await viaStub(['profile', word], { put: (send) => send(200, answer) });
    assert.strictEqual(r.code, 0, r.out);
    assert.strictEqual(r.stderr, '');
    assert.strictEqual(r.seen.length, 1, 'one request, no GET first');
    assert.strictEqual(r.seen[0].method + ' ' + r.seen[0].url, 'PUT /api/v1/features/profile');
    assert.strictEqual(r.seen[0].headers['x-cheaper-admin'], '1');
    assert.strictEqual(r.seen[0].headers['x-cheaper-token'], G.TOKEN);
    assert.deepStrictEqual(JSON.parse(r.seen[0].body), { enabled });
    assert.ok(r.stdout.split('\n').includes('  SENTINEL switched ' + word), r.stdout);
    assert.ok(!r.out.includes(G.TOKEN));
  }
});

test('off says the choice is kept and names what stays on by hand, with the one action that stops everything', async () => {
  const p = switched({ enabled: false, last: 'speed', switched_on: 0, why_none: 'SENTINEL why.', by_hand: ['Alpha cache', 'Beta trim'] });
  const r = await viaStub(['profile', 'off'], { put: (send) => send(200, { profile: p, changed: { released: 1 } }) });
  const speed = p.options.find((o) => o.id === 'speed').label;
  assert.ok(r.stdout.includes('Off (your last choice: ' + speed + '). Turn it on: cheaper profile on'), r.stdout);
  assert.ok(flat(r.stdout).includes('SENTINEL why. Changes apply to new conversations.'), r.stdout);
  assert.ok(flat(r.stdout).includes('Still on, because you switched them on yourself: Alpha cache, Beta trim.'), r.stdout);
  assert.ok(flat(r.stdout).includes('cheaper resources --level 3'), r.stdout);
  assert.ok(flat(r.stdout).includes('one request refused and repeated'), 'what stopping everything costs\n' + r.stdout);
});

test('show: how many are on, what did not fit, and while off the last choice is the one marked', async () => {
  const on = clone(STATES.applied_exact);
  on.profile = switched({ switched_on: 12, not_fitting: ['Thirteenth feature'] });
  const a = await viaStub(['profile'], { payload: on });
  assert.ok(flat(a.stdout).includes('Switches on 12 features. Changes apply to new conversations.'), a.stdout);
  assert.ok(flat(a.stdout).includes('Kept, but over the limit of 12: Thirteenth feature.'), a.stdout);
  assert.ok(!a.stdout.includes('Turn it on') && !a.stdout.includes('switched them on yourself'), a.stdout);
  const one = clone(on); one.profile.switched_on = 1;
  assert.ok((await viaStub(['profile'], { payload: one })).stdout.includes('Switches on 1 feature. '));

  const off = clone(STATES.default);
  off.profile = switched({ enabled: false, last: 'speed', switched_on: 0, why_none: 'SENTINEL why.' });
  off.profile.selected = { id: 'balanced', source: 'default', applied_at: null };
  const b = await viaStub(['profile'], { payload: off });
  const speed = off.profile.options.find((o) => o.id === 'speed');
  assert.ok(b.stdout.split('\n').includes('  Savings profile: ' + speed.label), b.stdout);
  const starred = b.stdout.split('\n').filter((l) => l.startsWith('  * '));
  assert.strictEqual(starred.length, 1);
  assert.ok(starred[0].includes(speed.caption), starred[0]);
});

test('show does not say the pause sentence twice, and a gateway without the new keys gets no switch lines', async () => {
  const paused = clone(STATES.paused);
  paused.profile = switched({ switched_on: 0, why_none: 'SENTINEL paused.' });
  paused.profile.status.text = 'SENTINEL paused.';
  const a = await viaStub(['profile'], { payload: paused });
  assert.strictEqual(flat(a.stdout).split('SENTINEL paused.').length - 1, 1, a.stdout);
  const old = clone(STATES.applied_exact);
  for (const k of ['enabled', 'last', 'switched_on', 'why_none', 'not_fitting', 'by_hand']) delete old.profile[k];
  const b = await viaStub(['profile'], { payload: old });
  assert.strictEqual(b.code, 0, b.out);
  assert.ok(!/Switches on|Still on|over the limit|Turn it on/.test(b.stdout), b.stdout);
});

test('a gateway that cannot pause yet (400 bad_json on {"enabled"}) says so and exits 1', async () => {
  for (const word of ['on', 'off']) {
    const r = await viaStub(['profile', word], { put: (send) => send(400, { error: 'bad_json' }) });
    assert.strictEqual(r.code, 1, r.out);
    assert.strictEqual(r.stdout, '');
    assert.ok(r.stderr.includes('cannot turn the savings profile on or off') && r.stderr.includes('update Cheaper'), r.stderr);
    assert.strictEqual(r.seen.length, 1);
  }
});

// ---------------------------------------------------------------------------------------------- arguments

test('a bad name, an unknown option or a stray argument is refused with usage, exit 2, and NO request', async () => {
  const cases = [['fast'], ['speed', 'now'], ['show', 'extra'], ['--bogus'], ['speed', '--json'], ['clear', '--json'], ['-x'], ['Qualityy']];
  for (const args of cases) {
    const r = await viaStub(['profile', ...args]);
    assert.strictEqual(r.code, 2, args.join(' ') + '\n' + r.out);
    assert.strictEqual(r.stdout, '', 'errors go to stderr');
    assert.ok(r.stderr.includes('usage: cheaper profile'), r.stderr);
    assert.deepStrictEqual(r.seen, [], 'nothing was sent for: ' + args.join(' '));
  }
  const bad = await viaStub(['profile', 'fast']);
  assert.ok(bad.stderr.includes('The names are: speed, balanced, quality.'), bad.stderr);
  assert.ok(bad.stderr.includes('No savings profile is called "fast"'), bad.stderr);
});

test('parseArgs: the whole argument table', () => {
  assert.deepStrictEqual(P.parseArgs([]), { cmd: 'show', json: false });
  assert.deepStrictEqual(P.parseArgs(['show']), { cmd: 'show', json: false });
  assert.deepStrictEqual(P.parseArgs(['--json']), { cmd: 'show', json: true });
  assert.deepStrictEqual(P.parseArgs(['show', '--json']), { cmd: 'show', json: true });
  assert.deepStrictEqual(P.parseArgs(['clear']), { cmd: 'clear' });
  for (const id of ['speed', 'balanced', 'quality']) assert.deepStrictEqual(P.parseArgs([id]), { cmd: 'apply', id });
  for (const bad of [['fast'], ['speed', 'balanced'], ['--x'], ['clear', '--json'], ['on', '--json'], ['off', 'now']]) assert.ok(P.parseArgs(bad).error, JSON.stringify(bad));
  assert.deepStrictEqual(P.parseArgs(['on']), { cmd: 'switch', enabled: true });
  assert.deepStrictEqual(P.parseArgs(['OFF']), { cmd: 'switch', enabled: false });
});

// ---------------------------------------------------------------------------------------------- failures

test('a gateway older than savings profiles: no `profile` key on GET, and a 400 bad_json on PUT, say so and exit 1', async () => {
  const old = clone(STATES.default); delete old.profile;
  const g = await viaStub(['profile'], { payload: old });
  assert.strictEqual(g.code, 1, g.out);
  assert.strictEqual(g.stdout, '');
  assert.ok(g.stderr.includes('too old for savings profiles') && g.stderr.includes('update Cheaper'), g.stderr);
  const j = await viaStub(['profile', '--json'], { payload: old });
  assert.strictEqual(j.code, 1); assert.strictEqual(j.stdout, '', 'no half-JSON on stdout');
  const nul = clone(STATES.default); nul.profile = null;
  assert.strictEqual((await viaStub(['profile'], { payload: nul })).code, 1, 'a null profile is no profile');
  const p = await viaStub(['profile', 'speed'], { put: (send) => send(400, { error: 'bad_json', message: 'send {"state": ...}' }) });
  assert.strictEqual(p.code, 1, p.out);
  assert.ok(p.stderr.includes('too old for savings profiles'), p.stderr);
  assert.strictEqual(p.seen.length, 1, 'the request was made once; the older gateway wrote nothing');
  const notFound = await viaStub(['profile', 'speed'], { put: (send) => send(404, { error: 'unknown_route' }) });
  assert.ok(notFound.code === 1 && notFound.stderr.includes('too old for savings profiles'), notFound.out);
});

test('a wrong or stale token (401) names the token file and the remedy, for show and for apply', async () => {
  for (const args of [['profile'], ['profile', 'quality'], ['profile', 'clear']]) {
    const r = await viaStub(args, {}, other.tokenFile);
    assert.strictEqual(r.code, 1, args.join(' ') + '\n' + r.out);
    assert.strictEqual(r.stdout, '');
    assert.ok(r.stderr.includes('~/.cheaper/dash.token') && r.stderr.includes('cheaper gateway restart'), r.stderr);
    assert.ok(!r.out.includes(G.TOKEN) && !r.out.includes('ffffffffffffffffffffffffffffffff'), 'neither token is printed');
  }
});

test('a 403, a bad_profile 400 and a store_unwritable 500 each get their own plain sentence and exit 1', async () => {
  const f = await viaStub(['profile', 'speed'], { put: (send) => send(403, { error: 'missing_admin_header' }) });
  assert.ok(f.code === 1 && f.stderr.includes('refused this request (HTTP 403, missing_admin_header)'), f.out);
  const b = await viaStub(['profile', 'speed'], { put: (send) => send(400, { error: 'bad_profile', feature: 'profile' }) });
  assert.ok(b.code === 1 && b.stderr.includes('did not accept that profile name') && b.stderr.includes('speed, balanced, quality'), b.out);
  const s = await viaStub(['profile', 'speed'], { put: (send) => send(500, { error: 'store_unwritable', feature: 'profile' }) });
  assert.ok(s.code === 1 && s.stderr.includes('could not save the choice') && s.stderr.includes('nothing was changed'), s.out);
  const e = await viaStub(['profile'], { get: (send) => send(500, { error: 'boom' }) });
  assert.ok(e.code === 1 && e.stderr.includes('The gateway answered HTTP 500.'), e.out);
  for (const r of [f, b, s, e]) assert.strictEqual(r.stdout, '', 'failures print to stderr only');
});

test('a gateway that is not running: the project\'s own sentence, exit 1', async () => {
  const port = await G.closedPort();
  for (const args of [['profile'], ['profile', 'balanced'], ['profile', 'clear']]) {
    const r = await cheaper(args, port);
    assert.strictEqual(r.code, 1, args.join(' ') + '\n' + r.out);
    assert.ok(r.stderr.includes("The gateway isn't answering on port " + port + '. Start it with: cheaper gateway start'), r.stderr);
    assert.strictEqual(r.stdout, '');
  }
});

// ---------------------------------------------------------------------------------------------- the neighbours

test('`cheaper features --profile` still answers with the --rank-by message, and still asks the gateway for nothing', async () => {
  const r = await viaStub(['features', '--profile', 'speed']);
  assert.strictEqual(r.code, 1, r.out);
  assert.ok(r.out.includes('--profile is now --rank-by value|speed|cost|low_risk: it only re-sorts the list and never changes a feature.'), r.out);
  assert.deepStrictEqual(r.seen, []);
  const eq = await viaStub(['features', '--profile=quality']);
  assert.ok(eq.code === 1 && eq.out.includes('--profile is now --rank-by'), eq.out);
});

test('`cheaper profile --help` prints its own entry, touches no gateway, and is listed in the full help', async () => {
  const h = await viaStub(['profile', '--help']);
  assert.strictEqual(h.code, 0, h.out);
  assert.ok(h.out.includes('profile [command]') && h.out.includes('speed | balanced | quality') && h.out.includes('clear'), h.out);
  assert.ok(h.out.includes('on | off') && !h.out.includes('not yet'), h.out);
  assert.ok(!h.out.includes('Chat start, end, duration') && !h.out.includes('Realized savings by period'), 'no neighbouring entry leaks in\n' + h.out);
  assert.deepStrictEqual(h.seen, []);
  const all = await viaStub(['--help']);
  assert.ok(all.out.includes('    profile [command]   The savings profile'), all.out);
});
