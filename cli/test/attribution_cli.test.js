'use strict';
// `cheaper features`, `cheaper chats` and `cheaper dashboard --json` through the REAL dispatcher
// (bin/cheaper.js) as a child process, against the fake gateway in cli/test/fixtures. The child is
// started ASYNCHRONOUSLY: a synchronous spawn would block this process's event loop, and the fake
// gateway lives on it. HOME is a sandbox, so nothing here can touch a real ~/.cheaper.

const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const { execFile } = require('child_process');
const G = require('./fixtures/attribution_gateway');

const BIN = path.join(__dirname, '..', 'bin', 'cheaper.js');
const box = G.sandbox();
test.after(() => box.rm());
const ESC = String.fromCharCode(27);
const strip = (s) => s.replace(/\x1b\[[0-9;]*m/g, '');

function cheaper(args, port) {
  const env = Object.assign({}, process.env, { HOME: box.dir, USERPROFILE: box.dir, TZ: 'UTC',
    CLAUDE_CONFIG_DIR: path.join(box.dir, '.claude'), CHEAPER_TOKEN_FILE: box.tokenFile, CHEAPER_PORT: String(port) });
  delete env.NO_COLOR;
  return new Promise((resolve) => {
    execFile(process.execPath, [BIN, ...args], { env, encoding: 'utf8', timeout: 60000 },
      (err, stdout, stderr) => resolve({ code: err ? (typeof err.code === 'number' ? err.code : 1) : 0, out: stdout + stderr, stdout }));
  });
}
async function viaGateway(args, opts) {
  const gw = await G.startGateway(opts);
  try { const r = await cheaper(args, gw.port); r.gw = gw; return r; } finally { await gw.close(); }
}

test('the dispatcher prints the table, explain and chats, and prints no colour into a pipe', async () => {
  const t = await viaGateway([ 'features' ]);
  assert.strictEqual(t.code, 0, t.out);
  assert.ok(t.out.includes('estimated 0.4% to 4.9% of spend') && t.out.includes('Needs a decision') && !t.out.includes('silent_inert'), t.out);
  assert.ok(!t.out.includes(ESC), 'a pipe is not a terminal: no ANSI colour');
  const e = await viaGateway(['features', 'explain', 'hoist', '--window', '7d']);
  assert.ok(e.code === 0 && e.out.includes('acted on 15.4% of the calls it could work on'), e.out);
  assert.ok(e.gw.urls().includes('/api/v1/attribution/features?window=7d&limit=1000'), e.gw.urls().join(' '));
  const c = await viaGateway(['chats', '--from', '2026-12-20']);
  assert.ok(c.code === 0 && c.out.includes('claude-code (inferred)') && !c.out.includes(ESC), c.out);
  assert.ok(c.gw.urls().includes('/api/v1/attribution/chats?from=2026-12-20&tz=UTC'), c.gw.urls().join(' '));
});

test('exit codes: usage and unknown ids exit 1, a gateway that is down or too old exits 0', async () => {
  assert.strictEqual((await viaGateway(['features', 'explain', 'nope'])).code, 1);
  const bad = await viaGateway(['features', '--window', 'yesterday']);
  assert.ok(bad.code === 1 && bad.out.includes('--window takes one of') && bad.gw.urls().length === 0, bad.out);
  assert.strictEqual((await viaGateway(['chats', '--from', 'soon'])).code, 1);
  const down = await cheaper(['features'], await G.closedPort());
  assert.ok(down.code === 0 && strip(down.out).trim().split('\n').length === 1 && down.out.includes('gateway is not running'), down.out);
  const old = await viaGateway(['features'], { health: { ok: true } });
  assert.ok(old.code === 0 && old.gw.urls().join() === '/healthz' && old.out.includes('does not record feature evidence yet'), old.out);
});

test('cheaper dashboard --json gains a fourth labelled block, features, with no total', async () => {
  const r = await viaGateway(['dashboard', '--json', '--no-peek']);
  assert.strictEqual(r.code, 0, r.out);
  const d = JSON.parse(r.stdout);
  for (const k of ['gateway', 'savings', 'peek', 'features']) assert.ok(k in d, 'block ' + k);
  assert.strictEqual(d.features.available, true);
  assert.deepStrictEqual(Object.keys(d.features).sort(), ['available', 'instr_v', 'needs_a_decision', 'note', 'policy_v', 'schema',
    'scope', 'top_contributors', 'verdict_families']);
  assert.ok(/fourth labelled block/.test(d.note), 'the note names the new block');
  const down = JSON.parse((await cheaper(['dashboard', '--json', '--no-peek'], await G.closedPort())).stdout);
  assert.strictEqual(down.features.available, false);
  assert.strictEqual(down.features.reason, 'gateway_not_running');
});

test('help: features and chats are documented, attribution preview, export and reset are not', async () => {
  const gw = await G.startGateway();
  try {
    const f = await cheaper(['features', '--help'], gw.port);
    assert.ok(f.out.includes('features [explain <id>]') && f.out.includes('--sunset') && f.out.includes('--rank-by value|speed|cost|low_risk') && f.out.includes('--effort-raw E'), f.out);
    assert.ok(!f.out.includes('chats [--from'), 'no neighbouring entry leaks in');
    assert.ok((await cheaper(['chats', '--help'], gw.port)).out.includes('Never any chat text'));
    const all = (await cheaper(['--help'], gw.port)).out;
    assert.ok(!/attribution (preview|export|reset)/.test(all), 'deferred verbs are not advertised');
    const un = await cheaper(['attribution', 'preview'], gw.port);
    assert.strictEqual(un.code, 1, 'and they do not exist');
    assert.deepStrictEqual(gw.urls(), [], 'help and unknown verbs never touch the gateway');
  } finally { await gw.close(); }
});

test('features: the short view by default, the complete list with --all, and --json the same bytes either way', async () => {
  const short = await viaGateway(['features']);
  const full = await viaGateway(['features', '--all']);
  assert.ok(short.code === 0 && full.code === 0, short.out + full.out);
  assert.ok(!short.out.includes('docstring_compress') && short.out.includes('Run: cheaper features --all'), short.out);
  assert.ok(full.out.includes('docstring_compress') && full.out.includes('Off or not wired'), full.out);
  assert.ok(short.gw.urls().join() === full.gw.urls().join(), 'the same requests are made: ' + short.gw.urls() + ' / ' + full.gw.urls());
  const a = await viaGateway(['features', '--json']);
  const b = await viaGateway(['features', '--json', '--all']);
  assert.strictEqual(a.stdout, b.stdout, '--json is byte for byte the same with --all');
  // Asking for one verdict is asking for those rows: they are not summarised away.
  const v = await viaGateway(['features', '--verdict', 'never_on']);
  assert.ok(v.out.includes('docstring_compress'), v.out);
  const help = await viaGateway(['features', '--help']);
  assert.ok(help.out.includes('--all') && help.out.includes('the complete list'), help.out);
});
