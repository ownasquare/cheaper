'use strict';
// Readiness gap G26: `cheaper doctor`, a read-only report with the fix beside each finding.
//
// Three properties are on trial, each with a test that fails if it is broken: the verdicts are
// right for known inputs (a base URL pointing at nothing is a FAILURE, a loose token is a FAILURE,
// a stale build is a warning with the exact command); a base URL is printed as host:port and
// never with its credentials; and the report is built from sizes and modes, never from file
// contents.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');

const D = require('../src/doctor');
const events = require('../src/peek/events');

function withDir(fn) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-doctor-'));
  try { return fn(d); } finally { fs.rmSync(d, { recursive: true, force: true }); }
}
async function withDirAsync(fn) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-doctor-'));
  try { return await fn(d); } finally { fs.rmSync(d, { recursive: true, force: true }); }
}
function withEnv(name, value, fn) {
  const prev = process.env[name];
  process.env[name] = value;
  const done = () => { if (prev === undefined) delete process.env[name]; else process.env[name] = prev; };
  const r = fn();
  if (r && typeof r.then === 'function') return r.finally(done);
  done();
  return r;
}

const okReport = async () => ({ items: [{ key: 'gateway', label: 'Gateway', state: 'ok', hint: '' }] });
const noGateway = async () => null;
const byId = (rep, id) => rep.checks.find((k) => k.id === id);
const base = (over) => Object.assign({ report: okReport, probeHealth: noGateway, isOurGateway: () => false, logs: [] }, over);

test('a base URL pointing at a loopback port nothing answers on is a FAILURE with the fix, and prints host:port only', async () => {
  await withDirAsync(async (dir) => {
    const env = { ANTHROPIC_BASE_URL: 'http://user:s3cret@127.0.0.1:8787/v1?key=abc#frag' };
    const rep = await D.collect(base({ dir, env }));
    const k = byId(rep, 'env.ANTHROPIC_BASE_URL');
    assert.strictEqual(k.level, 'fail');
    assert.match(k.title, /127\.0\.0\.1:8787/);
    assert.match(k.fix, /cheaper gateway start/);
    const blob = JSON.stringify(rep) + D.render(rep);
    for (const secret of ['user', 's3cret', 'key=abc', 'frag', '/v1']) {
      assert.ok(!blob.includes(secret), `the report leaked ${JSON.stringify(secret)}`);
    }
  });
});

test('the same URL is fine when a Cheaper gateway answers there; remote, unset and invalid URLs are told apart', async () => {
  await withDirAsync(async (dir) => {
    const up = base({ dir, env: { ANTHROPIC_BASE_URL: 'http://localhost:8787' },
      probeHealth: async () => ({ ok: true }), isOurGateway: () => true });
    assert.strictEqual(byId(await D.collect(up), 'env.ANTHROPIC_BASE_URL').level, 'ok');

    const squatter = base({ dir, env: { ANTHROPIC_BASE_URL: 'http://localhost:8787' },
      probeHealth: async () => ({ ok: true }), isOurGateway: () => false });
    assert.strictEqual(byId(await D.collect(squatter), 'env.ANTHROPIC_BASE_URL').level, 'fail',
      'something that answers but is not ours is not a gateway');

    const remote = await D.collect(base({ dir, env: { OPENAI_BASE_URL: 'https://proxy.example.com/v1' } }));
    assert.strictEqual(byId(remote, 'env.OPENAI_BASE_URL').level, 'info');
    assert.match(byId(remote, 'env.OPENAI_BASE_URL').title, /proxy\.example\.com:443/);

    const unset = await D.collect(base({ dir, env: {} }));
    assert.strictEqual(byId(unset, 'env.ANTHROPIC_BASE_URL').level, 'info');

    const bad = await D.collect(base({ dir, env: { ANTHROPIC_BASE_URL: 'not a url' } }));
    assert.strictEqual(byId(bad, 'env.ANTHROPIC_BASE_URL').level, 'warn');
    assert.ok(!JSON.stringify(bad).includes('not a url'), 'an invalid value is not echoed back');
  });
});

test('build freshness states from the existing report become warnings and failures with the report\'s own fix', async () => {
  await withDirAsync(async (dir) => {
    const rep = await D.collect(base({ dir, env: {}, report: async () => ({ items: [
      { key: 'gateway', label: 'Gateway', state: 'restart', hint: 'cheaper gateway restart' },
      { key: 'hook', label: 'Hook', state: 'broken', hint: 'cheaper install hook' },
      { key: 'skill', label: 'Skill', state: 'ok', hint: '' },
    ] }) }));
    assert.strictEqual(byId(rep, 'build.gateway').level, 'warn');
    assert.strictEqual(byId(rep, 'build.gateway').fix, 'cheaper gateway restart');
    assert.strictEqual(byId(rep, 'build.hook').level, 'fail');
    assert.strictEqual(byId(rep, 'build'), undefined, 'no "all current" line while something needs action');
    const ok = await D.collect(base({ dir, env: {} }));
    assert.strictEqual(byId(ok, 'build').level, 'ok');
  });
});

test('plain finished-month segments are reported with their size and the command that seals them', async () => {
  await withDirAsync(async (dir) => {
    const ev = path.join(dir, 'events');
    fs.mkdirSync(ev, { recursive: true });
    const n = new Date();
    const ym = new Date(Date.UTC(n.getUTCFullYear(), n.getUTCMonth() - 2, 1)).toISOString().slice(0, 7);
    fs.writeFileSync(path.join(ev, `${ym}.${events.installId()}.cli.jsonl`), 'x'.repeat(5000));
    await withEnv('CHEAPER_EVENTS_DIR', ev, async () => {
      const warn = await D.collect(base({ dir, env: {}, thresholds: { sealableWarnBytes: 1000 } }));
      assert.strictEqual(byId(warn, 'store.plain').level, 'warn');
      assert.match(byId(warn, 'store.plain').title, /1 finished-month segment/);
      assert.strictEqual(byId(warn, 'store.plain').fix, 'cheaper maintenance --run');
      const info = await D.collect(base({ dir, env: {}, thresholds: { sealableWarnBytes: 10 * 1024 * 1024 } }));
      assert.strictEqual(byId(info, 'store.plain').level, 'info');
      const size = byId(info, 'store.size');
      assert.match(size.title, /holds/);
      assert.match(size.detail, /events /);
    });
    fs.rmSync(ev, { recursive: true, force: true });
    await withEnv('CHEAPER_EVENTS_DIR', ev, async () => {
      assert.strictEqual(byId(await D.collect(base({ dir, env: {} })), 'store.plain').level, 'ok');
    });
  });
});

test('an oversized log is a warning that names the in-place trim; a small one is ok', async () => {
  await withDirAsync(async (dir) => {
    const big = path.join(dir, 'gateway.log');
    const small = path.join(dir, 'autostart.log');
    fs.writeFileSync(big, '');
    fs.truncateSync(big, 6 * 1024 * 1024);          // sparse: no real 6 MB written
    fs.writeFileSync(small, 'x');
    const rep = await D.collect(base({ dir, env: {}, logs: [big, small] }));
    assert.strictEqual(byId(rep, 'log.gateway.log').level, 'warn');
    assert.match(byId(rep, 'log.gateway.log').fix, /maintenance --run/);
    assert.strictEqual(byId(rep, 'log.autostart.log').level, 'ok');
  });
});

test('a token readable by other accounts is a FAILURE; 0600 files and a 0700 folder are ok', { skip: process.platform === 'win32' }, async () => {
  await withDirAsync(async (dir) => {
    fs.chmodSync(dir, 0o755);
    fs.writeFileSync(path.join(dir, 'dash.token'), 'SENTINEL-TOKEN', { mode: 0o644 });
    fs.chmodSync(path.join(dir, 'dash.token'), 0o644);
    fs.writeFileSync(path.join(dir, 'metrics.db'), 'SENTINEL-DB', { mode: 0o600 });
    const bad = await D.collect(base({ dir, env: {} }));
    assert.strictEqual(byId(bad, 'perms.dash.token').level, 'fail');
    assert.match(byId(bad, 'perms.dash.token').fix, /chmod 600/);
    assert.strictEqual(byId(bad, 'perms.dir').level, 'warn');
    assert.strictEqual(byId(bad, 'perms.metrics.db').level, 'ok');
    fs.chmodSync(path.join(dir, 'dash.token'), 0o600);
    fs.chmodSync(dir, 0o700);
    const good = await D.collect(base({ dir, env: {} }));
    assert.strictEqual(byId(good, 'perms.dash.token').level, 'ok');
    assert.strictEqual(byId(good, 'perms.dir').level, 'ok');
  });
});

// peek.json is the ONE file the doctor parses: it must say whether an older build left prompt snippets in
// it (readiness gap G07), and the only way to know is to count the forbidden keys. It reports the count,
// never a value, which the SENTINEL check below still enforces. The token, the database and the event
// segments are never opened.
test('the report is built from sizes and modes: no token, database or segment is ever opened', async () => {
  await withDirAsync(async (dir) => {
    fs.writeFileSync(path.join(dir, 'dash.token'), 'SENTINEL-TOKEN', { mode: 0o600 });
    fs.writeFileSync(path.join(dir, 'metrics.db'), 'SENTINEL-DB', { mode: 0o600 });
    fs.writeFileSync(path.join(dir, 'peek.json'), 'SENTINEL-PEEK', { mode: 0o600 });
    fs.mkdirSync(path.join(dir, 'events'));
    fs.writeFileSync(path.join(dir, 'events', '2020-01.aaaaaaaa.cli.jsonl'), 'SENTINEL-EVENTS');
    const opened = [];
    const realRead = fs.readFileSync;
    const realOpen = fs.openSync;
    fs.readFileSync = function (p, ...a) { opened.push(String(p)); return realRead.call(fs, p, ...a); };
    fs.openSync = function (p, ...a) { opened.push(String(p)); return realOpen.call(fs, p, ...a); };
    let rep;
    try {
      await withEnv('CHEAPER_EVENTS_DIR', path.join(dir, 'events'), async () => {
        rep = await D.collect(base({ dir, env: {} }));
      });
    } finally { fs.readFileSync = realRead; fs.openSync = realOpen; }
    const touched = opened.filter((p) => p.startsWith(dir));
    for (const name of ['dash.token', 'metrics.db', '.jsonl']) {
      assert.ok(!touched.some((p) => p.includes(name)), `${name} was opened: ${touched.join(', ')}`);
    }
    const blob = JSON.stringify(rep) + D.render(rep);
    assert.ok(!/SENTINEL/.test(blob));
    assert.ok(rep.checks.length >= 5, 'a report that found nothing would pass the lines above vacuously');
  });
});

test('run sets a failing exit code on a failure, and --strict on a warning', async () => {
  await withDirAsync(async (dir) => {
    const lines = [];
    const realLog = console.log;
    const prev = process.exitCode;
    console.log = (...a) => lines.push(a.join(' '));
    try {
      process.exitCode = 0;
      await D.run(['--json'], base({ dir, env: {} }));
      assert.strictEqual(process.exitCode, 0, 'a clean report must not fail the command');
      await D.run(['--json'], base({ dir, env: { ANTHROPIC_BASE_URL: 'http://127.0.0.1:1' } }));
      assert.strictEqual(process.exitCode, 1);
      process.exitCode = 0;
      await D.run(['--json'], base({ dir, env: {}, report: async () => ({ items: [{ key: 'gateway', label: 'Gateway', state: 'stale', hint: 'x' }] }) }));
      assert.strictEqual(process.exitCode, 0, 'a warning alone passes');
      await D.run(['--json', '--strict'], base({ dir, env: {}, report: async () => ({ items: [{ key: 'gateway', label: 'Gateway', state: 'stale', hint: 'x' }] }) }));
      assert.strictEqual(process.exitCode, 1, '--strict turns a warning into a failure');
    } finally { console.log = realLog; process.exitCode = prev; }
    assert.ok(lines.length >= 4);
  });
});

// ---- the staged CLI copy a login item runs (G10) and the desktop gateway log (G38) ---------------

function stage(root, name, appFiles) {
  const app = path.join(root, name, 'assets', 'gateway', 'app');
  fs.mkdirSync(app, { recursive: true });
  for (const [f, body] of Object.entries(appFiles)) fs.writeFileSync(path.join(app, f), body);
  return path.join(root, name);
}

test('a staged CLI copy whose gateway code differs from this CLI is a warning with the refresh command', async () => {
  await withDirAsync(async (dir) => {
    const stagedHome = stage(dir, 'staged', { 'app.py': 'print("old")\n' });
    const hereAssets = path.join(stage(dir, 'here', { 'app.py': 'print("new")\n', 'extra.py': 'x=1\n' }), 'assets');
    const rep = await D.collect(base({ dir, env: {}, cliHome: stagedHome, assets: hereAssets }));
    const k = byId(rep, 'staged.cli');
    assert.strictEqual(k.level, 'warn');
    assert.match(k.fix, /cheaper install cli/);
    assert.match(k.fix, /cheaper gateway restart/);
  });
});

test('an identical staged copy is ok; no staged copy, or running the staged copy itself, says nothing', async () => {
  await withDirAsync(async (dir) => {
    const same = { 'app.py': 'print("same")\n' };
    const stagedHome = stage(dir, 'staged', same);
    const hereAssets = path.join(stage(dir, 'here', same), 'assets');
    assert.strictEqual(byId(await D.collect(base({ dir, env: {}, cliHome: stagedHome, assets: hereAssets })), 'staged.cli').level, 'ok');
    assert.strictEqual(byId(await D.collect(base({ dir, env: {}, cliHome: path.join(dir, 'nope'), assets: hereAssets })), 'staged.cli'), undefined);
    assert.strictEqual(byId(await D.collect(base({ dir, env: {}, cliHome: stagedHome, assets: path.join(stagedHome, 'assets') })), 'staged.cli'), undefined,
      'comparing a copy with itself is not a finding');
  });
});

test('the logs doctor and maintenance watch include the desktop gateway log', () => {
  const M = require('../src/maintenance');
  const names = M.logFiles('/x/.cheaper').map((f) => path.basename(f));
  assert.deepStrictEqual(names.sort(), ['autostart.log', 'desktop-gateway.log', 'gateway.log']);
});

// T028: the port is now held by the front door, which must read as a Cheaper gateway while its engine is not up.
test('a base URL that points at a real front door whose engine has not started yet is fine', async () => {
  const { createFrontDoor } = require('../src/front_door');
  const keeper = { target: () => null, touch: () => {}, stop: async () => {},
    state: () => ({ engine: { state: 'starting' }, engine_old: null, last_error: null, health: null }) };
  const stateDir = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-doctor-door-'));
  const door = createFrontDoor({ port: 0, keeper, undo: async () => {}, pluginPresent: async () => true,
    upstreams: { anthropic: 'http://127.0.0.1:1' }, codeSha: 'deadbeefdeadbeef', stateDir });
  const { port, status } = await door.listen();
  try {
    assert.strictEqual(status, 'listening');
    const r = await require('../src/doctor').collect({ dir: stateDir, logs: [], report: async () => ({ items: [] }),
      env: { ANTHROPIC_BASE_URL: `http://127.0.0.1:${port}` } });
    const check = r.checks.find((x) => x.id === 'env.ANTHROPIC_BASE_URL');
    assert.strictEqual(check.level, 'ok', JSON.stringify(check));
  } finally {
    await door.close();
    fs.rmSync(stateDir, { recursive: true, force: true });
  }
});
