'use strict';
// cli/assets/plugin/hooks/link.js: the address check and the only code that edits Claude's
// address (spec 002, contracts/connect.md). Every test works in its own temporary folder with
// made-up files; the provider is a local server, never the real one.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const http = require('http');
const net = require('net');
const { spawn } = require('child_process');

const LINK = path.join(__dirname, '..', 'assets', 'plugin', 'hooks', 'link.js');
const link = require(LINK);
const PROVIDER = 'https://api.anthropic.com';

// Should link.js ever fall back to a default folder, it lands here, not in a real home.
const NOWHERE = fs.mkdtempSync(path.join(os.tmpdir(), 'link-home-'));
process.env.HOME = process.env.USERPROFILE = NOWHERE;
delete process.env.CLAUDE_CONFIG_DIR;
test.after(() => fs.rmSync(NOWHERE, { recursive: true, force: true }));

// One hook process of its own: the result, and the time from before require to after check.
function hook(sb, event, file = LINK) {
  const code = `const t = process.hrtime.bigint(); require(${JSON.stringify(file)}).check(${JSON.stringify(event)}, `
    + `${JSON.stringify(sb.opts)}).then((r) => process.stdout.write(JSON.stringify({ r, `
    + 'ms: Number(process.hrtime.bigint() - t) / 1e6 })))';
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, ['-e', code], { env: { HOME: sb.root } });
    let out = '';
    child.stdout.on('data', (d) => { out += d; });
    child.on('error', reject);
    child.on('close', () => { try { resolve(JSON.parse(out)); } catch (e) { reject(e); } });
  });
}

// ---- the sandbox ----------------------------------------------------------------

function sandbox(t, o = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'link-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const cheaperDir = path.join(root, '.cheaper');
  const settings = path.join(root, '.claude', 'settings.json');
  const log = path.join(root, 'cli.log');
  fs.mkdirSync(path.join(cheaperDir, 'run'), { recursive: true });
  fs.mkdirSync(path.dirname(settings), { recursive: true });
  const sb = {
    root, cheaperDir, settings, log,
    opts: { cheaperDir, settingsFile: settings, env: { HOME: root }, provider: o.provider },
    connect(port, extra = {}) {
      fs.writeFileSync(path.join(cheaperDir, 'connect.json'), JSON.stringify({ v: 1, claude: {
        enabled: true, wired: true, mode: 'observe', settings_file: settings, last_undo: null,
        node_path: process.execPath, start_tried_at: null, ...extra } }), { mode: 0o600 });
      if (port) fs.writeFileSync(path.join(cheaperDir, 'gateway.pid'), `999999999\nport=${port}\n`);
    },
    write(address, text) {
      fs.writeFileSync(settings, text !== undefined ? text
        : `{\n  "model": "made-up",\n  "env": {\n    "ANTHROPIC_BASE_URL": "${address}",\n    "A": "1"\n  },\n  "list": [1, 2]\n}\n`);
    },
    text: () => fs.readFileSync(settings, 'utf8'),
    address: () => JSON.parse(sb.text()).env.ANTHROPIC_BASE_URL,
    connection: () => JSON.parse(fs.readFileSync(path.join(cheaperDir, 'connect.json'), 'utf8')).claude,
    installCli() {
      const bin = path.join(cheaperDir, 'cli', 'bin');
      fs.mkdirSync(bin, { recursive: true });
      fs.writeFileSync(path.join(bin, 'cheaper.js'),
        `require('fs').appendFileSync(${JSON.stringify(log)}, process.argv.slice(2).join(' ') + '\\n');\n`);
    },
    started: () => { try { return fs.readFileSync(log, 'utf8').trim().split('\n'); } catch { return []; } },
  };
  return sb;
}

async function waitFor(fn, ms = 5000) {
  const end = Date.now() + ms;
  while (!fn() && Date.now() < end) await new Promise((r) => setTimeout(r, 25));
  return fn();
}

const quiet = () => new Promise((r) => setTimeout(r, 600));

function listen(t, server) {
  const sockets = new Set();
  server.on('connection', (s) => { sockets.add(s); s.on('close', () => sockets.delete(s)); s.on('error', () => {}); });
  t.after(() => { for (const s of sockets) s.destroy(); server.close(); });
  return new Promise((r) => server.listen(0, '127.0.0.1', () => r(server.address().port)));
}

const health = (providerOk) => JSON.stringify({ ok: true, mode: 'auto', auth_required: true, token_private: true,
  code_sha: 'abc', front_door: { pid: 1, provider_ok: providerOk } });

const frontDoor = (t, { providerOk = true, after = 0, body } = {}) => listen(t, http.createServer((q, r) => {
  setTimeout(() => r.end(body !== undefined ? body : health(providerOk)), after);
}));

const stuck = (t) => listen(t, net.createServer(() => {})); // accepts, never answers

async function closedPort() {
  const s = net.createServer();
  const port = await new Promise((r) => s.listen(0, '127.0.0.1', () => r(s.address().port)));
  await new Promise((r) => s.close(r));
  return port;
}

async function provider(t, seen = []) {
  const port = await listen(t, http.createServer((q, r) => { seen.push(q); r.statusCode = 401; r.end(); }));
  return `http://127.0.0.1:${port}`;
}

const local = (port) => `http://127.0.0.1:${port}`;

async function timed(fn) {
  const t0 = process.hrtime.bigint();
  const result = await fn();
  return { result, ms: Number(process.hrtime.bigint() - t0) / 1e6 };
}

// ---- set and undo -----------------------------------------------------------------

const ODD = '{\n\t"z": [1,2, 3],\n\t"env": {"ANTHROPIC_BASE_URL":"http://127.0.0.1:9", "B": "x\\"y"},\n\t"a": {}\n}';

test('undo changes the one value and leaves every other byte and the mode', (t) => {
  for (const text of [ODD, `${ODD}\n`, `${ODD.replace(/\n/g, '\r\n')}\r\n`]) {
    const sb = sandbox(t);
    sb.connect(9);
    sb.write(null, text);
    fs.chmodSync(sb.settings, 0o640);
    const r = link.undo('user', sb.opts);
    assert.deepStrictEqual([r.ok, r.changed], [true, true]);
    assert.strictEqual(sb.text(), text.replace('"http://127.0.0.1:9"', `"${PROVIDER}"`));
    assert.strictEqual(fs.statSync(sb.settings).mode & 0o777, 0o640);
    assert.strictEqual(sb.connection().enabled, false);
    assert.strictEqual(sb.connection().wired, false);
    assert.strictEqual(sb.connection().last_undo.why, 'user');
    assert.deepStrictEqual(fs.readdirSync(path.dirname(sb.settings)), ['settings.json']);
  }
});

test('only disconnect and uninstall turn routing off; every other reason keeps it wanted', (t) => {
  for (const why of ['user', 'uninstall', 'stop', 'front_door_cannot_serve', 'plugin_missing']) {
    const sb = sandbox(t);
    sb.connect(9);
    sb.write(local(9));
    link.undo(why, sb.opts);
    assert.strictEqual(sb.address(), PROVIDER, why);
    assert.strictEqual(sb.connection().enabled, !['user', 'uninstall'].includes(why), why);
  }
});

test('a value that is no longer Cheaper\'s is left alone', (t) => {
  for (const address of [PROVIDER, 'https://gateway.example', 'http://localhost:4000', 'http://127.0.0.1:4000']) {
    const sb = sandbox(t);
    sb.connect(9);
    sb.write(address);
    const before = sb.text();
    assert.strictEqual(link.undo('stop', sb.opts).changed, false, address);
    assert.strictEqual(sb.text(), before, address);
  }
});

test('never connected, a missing file and a broken file: nothing is written', (t) => {
  const sb = sandbox(t);
  sb.write(local(9));
  const before = sb.text();
  assert.strictEqual(link.undo('stop', sb.opts).reason, 'not_connected');
  assert.strictEqual(sb.text(), before);
  sb.connect(9);
  fs.unlinkSync(sb.settings);
  assert.strictEqual(link.undo('stop', sb.opts).ok, true);
  assert.ok(!fs.existsSync(sb.settings));
  sb.write(null, '{ not json');
  assert.strictEqual(link.undo('user', sb.opts).reason, 'settings_invalid');
  assert.strictEqual(sb.text(), '{ not json');
  assert.strictEqual(sb.connection().enabled, false, 'off is what the user asked for');
});

test('set adds the key, creates a missing file, and a second run changes nothing', (t) => {
  const sb = sandbox(t);
  sb.write(null, '{\n    "model": "m"\n}\n');
  const first = link.set(local(9), sb.opts);
  assert.deepStrictEqual(first.previous, { present: false, value: null });
  assert.strictEqual(sb.text(), `{\n    "model": "m",\n    "env": {\n        "ANTHROPIC_BASE_URL": "${local(9)}"\n    }\n}\n`);
  assert.strictEqual(link.set(local(9), sb.opts).changed, false);
  fs.unlinkSync(sb.settings);
  assert.strictEqual(link.set(local(9), sb.opts).changed, true);
  assert.strictEqual(sb.address(), local(9));
});

test('set refuses a read-only or linked file when pointing at Cheaper, never when pointing back', (t) => {
  const sb = sandbox(t);
  sb.connect(9);
  sb.write(local(9));
  fs.chmodSync(sb.settings, 0o400);
  assert.strictEqual(link.set(local(10), sb.opts).reason, 'settings_not_writable');
  assert.strictEqual(link.undo('stop', sb.opts).changed, true);
  assert.strictEqual(sb.address(), PROVIDER);
  const real = path.join(sb.root, 'elsewhere.json');
  fs.chmodSync(sb.settings, 0o600);
  sb.write(local(9));
  fs.renameSync(sb.settings, real);
  fs.symlinkSync(real, sb.settings);
  assert.strictEqual(link.set(local(10), sb.opts).reason, 'settings_not_writable');
  assert.strictEqual(link.undo('stop', sb.opts).changed, true);
  assert.ok(fs.lstatSync(sb.settings).isSymbolicLink(), 'the link stays a link');
  assert.strictEqual(sb.address(), PROVIDER);
});

test('a file changed during the write is read again, at most three times', (t) => {
  const sb = sandbox(t);
  sb.connect(9);
  sb.write(local(9));
  let r = link.set(PROVIDER, { ...sb.opts, beforeRename: (n) => {
    if (n === 0) fs.writeFileSync(sb.settings, sb.text().replace('made-up', 'edited'));
  } });
  assert.strictEqual(r.changed, true);
  assert.strictEqual(sb.address(), PROVIDER);
  assert.match(sb.text(), /edited/, 'the other writer\'s change survives');
  sb.write(local(9));
  r = link.set(PROVIDER, { ...sb.opts, beforeRename: (n) => fs.appendFileSync(sb.settings, ' ') });
  assert.strictEqual(r.reason, 'changed_during_write');
  assert.strictEqual(sb.address(), local(9));
});

test('the lock is exclusive, and a lock older than 10 seconds is taken over', (t) => {
  const sb = sandbox(t);
  const release = link.lock(sb.opts);
  assert.strictEqual(link.lock(sb.opts), null);
  const file = path.join(sb.cheaperDir, 'run', 'connect.lock');
  const old = new Date(Date.now() - 11_000);
  fs.utimesSync(file, old, old);
  const second = link.lock(sb.opts);
  assert.strictEqual(typeof second, 'function');
  second();
  release();
});

// ---- the check ----------------------------------------------------------------------

test('not connected, or turned off: nothing is asked and nothing changes', async (t) => {
  const seen = [];
  const sb = sandbox(t, { provider: await provider(t, seen) });
  sb.write(local(await closedPort()));
  const before = sb.text();
  assert.strictEqual((await link.check('SessionStart', sb.opts)).state, 'off');
  sb.installCli();
  sb.connect(null, { enabled: false });
  for (const event of ['SessionStart', 'UserPromptSubmit', 'StopFailure']) {
    assert.strictEqual((await link.check(event, sb.opts)).state, 'off');
  }
  assert.strictEqual(sb.text(), before);
  assert.strictEqual(seen.length, 0);
  assert.deepStrictEqual(sb.started(), []);
});

test('a live front door is left alone, costs under 100 ms and starts nothing', async (t) => {
  const seen = [];
  const sb = sandbox(t, { provider: await provider(t, seen) });
  const port = await frontDoor(t);
  sb.installCli();
  sb.connect(port);
  sb.write(local(port));
  const before = sb.text();
  const times = [];
  for (let i = 0; i < 21; i++) {
    const { result, ms } = await timed(() => link.check('UserPromptSubmit', sb.opts));
    assert.strictEqual(result.state, 'wired');
    times.push(ms);
  }
  times.sort((a, b) => a - b);
  t.diagnostic(`live check ms: median ${times[10].toFixed(1)}, p95 ${times[19].toFixed(1)}`);
  assert.ok(times[10] < 100, `median ${times[10]}`);
  assert.strictEqual(sb.text(), before);
  assert.strictEqual(seen.length, 0, 'the provider is not asked when all is well');
});

test('a live front door costs under 100 ms in a new hook process too, loading included', async (t) => {
  const sb = sandbox(t, { provider: await provider(t) });
  const port = await frontDoor(t);
  sb.connect(port);
  sb.write(local(port));
  const times = [];
  for (let i = 0; i < 11; i++) {
    const { r, ms } = await hook(sb, 'UserPromptSubmit');
    assert.strictEqual(r.state, 'wired');
    times.push(ms);
  }
  times.sort((a, b) => a - b);
  t.diagnostic(`new process, require plus check ms: median ${times[5].toFixed(1)}, max ${times[10].toFixed(1)}`);
  assert.ok(times[5] < 100, `median ${times[5]}`);
});

test('the real front door\'s health answer is read as alive, with an engine and before one', async (t) => {
  const { createFrontDoor } = require('../src/front_door');
  const upstream = await provider(t);
  for (const health of [{ ok: true, mode: 'observe', code_sha: 'abc' }, null]) {
    const sb = sandbox(t, { provider: upstream });
    const door = createFrontDoor({ port: 0, undo: () => {}, pluginPresent: () => true, log: () => {},
      upstreams: { anthropic: upstream }, codeSha: 'abc', build: '0.0.0-test', stateDir: sb.cheaperDir,
      keeper: { target: () => null, touch: () => {}, stop: async () => {},
        state: () => ({ engine: { state: health ? 'up' : 'stopped' }, engine_old: null, last_error: null, health }) } });
    const { port } = await door.listen();
    t.after(() => door.close());
    sb.connect(port);
    sb.write(local(port));
    assert.strictEqual((await link.check('UserPromptSubmit', sb.opts)).state, 'wired', String(health && 'up'));
    assert.strictEqual(sb.address(), local(port));
  }
});

test('a front door that answers within 1,000 ms is left alone, however slow', async (t) => {
  const sb = sandbox(t, { provider: await provider(t) });
  const port = await frontDoor(t, { after: 700 });
  sb.installCli();
  sb.connect(port);
  sb.write(local(port));
  assert.strictEqual((await link.check('UserPromptSubmit', sb.opts)).state, 'wired');
  assert.strictEqual(sb.address(), local(port));
});

for (const [name, open, why, argv] of [
  ['dead', closedPort, 'front_door_dead', 'gateway start'],
  ['stuck with an open port', stuck, 'front_door_stuck', 'gateway restart --stuck'],
  ['answering something else', (t) => frontDoor(t, { body: '{"ok":true}' }), 'front_door_stuck', 'gateway restart --stuck'],
]) {
  test(`a front door ${name}: address back in under 2 s, one start, one line without the address`, async (t) => {
    const seen = [];
    const sb = sandbox(t, { provider: await provider(t, seen) });
    const port = await open(t);
    sb.installCli();
    sb.connect(port);
    sb.write(local(port));
    const { result, ms } = await timed(() => link.check('UserPromptSubmit', sb.opts));
    t.diagnostic(`${name}: undone in ${ms.toFixed(0)} ms`);
    assert.ok(ms < 2000, `${ms} ms`);
    assert.deepStrictEqual([result.state, result.why], ['undone', why]);
    assert.strictEqual(sb.address(), PROVIDER);
    assert.strictEqual(sb.connection().enabled, true);
    assert.strictEqual(sb.connection().last_undo.why, why);
    assert.match(result.message, /^Cheaper set Claude's address back/);
    assert.ok(!result.message.includes('http') && !result.message.includes('\n'));
    assert.strictEqual(seen[0].headers.authorization, undefined);
    assert.strictEqual(seen[0].headers['x-api-key'], undefined);
    await waitFor(() => sb.started().length);
    assert.deepStrictEqual(sb.started(), [argv]);
  });
}

for (const [name, open] of [['alive', (t) => frontDoor(t, { providerOk: false })], ['dead', closedPort], ['stuck', stuck]]) {
  for (const [how, away] of [
    ['refused', async () => local(await closedPort())],
    ['silent', async (t) => local(await stuck(t))],
    ['unresolvable', async () => 'http://provider.invalid'],
  ]) {
    test(`offline (${how}) with the front door ${name}: the address stays`, async (t) => {
      const sb = sandbox(t, { provider: await away(t) });
      const port = await open(t);
      sb.connect(port);
      sb.write(local(port));
      const before = sb.text();
      const { result, ms } = await timed(() => link.check('StopFailure', sb.opts));
      assert.ok(ms < 2000, `${ms} ms`);
      assert.strictEqual(result.state, 'offline');
      assert.ok(!result.message);
      assert.strictEqual(sb.text(), before);
      assert.strictEqual(sb.connection().last_undo, null, 'being offline is never a reason');
    });
  }
}

test('a dead provider path while the provider can be reached: address back, no start', async (t) => {
  const sb = sandbox(t, { provider: await provider(t) });
  const port = await frontDoor(t, { providerOk: false });
  sb.installCli();
  sb.connect(port);
  sb.write(local(port));
  for (let i = 0; i < 3; i++) await link.check('StopFailure', sb.opts);
  assert.strictEqual(sb.address(), PROVIDER);
  assert.strictEqual(sb.connection().last_undo.why, 'provider_unreachable');
  await quiet();
  assert.deepStrictEqual(sb.started(), []);
});

test('a live Cheaper on a port not yet recorded is still ours to undo', async (t) => {
  const sb = sandbox(t, { provider: await provider(t) });
  const port = await frontDoor(t, { providerOk: false });
  sb.connect(await closedPort()); // the pid file names an older port
  sb.write(local(port));
  assert.strictEqual((await link.check('StopFailure', sb.opts)).state, 'undone');
  assert.strictEqual(sb.address(), PROVIDER);
});

test('the Node program of the start-up entry is gone: node_moved, and the line names cheaper connect', async (t) => {
  const sb = sandbox(t, { provider: await provider(t) });
  const port = await closedPort();
  sb.connect(port, { node_path: path.join(sb.root, 'gone', 'node') });
  sb.write(local(port));
  const r = await link.check('SessionStart', sb.opts);
  assert.strictEqual(r.why, 'node_moved');
  assert.match(r.message, /cheaper connect/);
  assert.strictEqual(sb.address(), PROVIDER);
});

test('a deleted installation: address back in under 2 s from a hook process of its own', async (t) => {
  const sb = sandbox(t, { provider: await provider(t) });
  const port = await closedPort();
  sb.connect(null); // no cli/, no gateway.pid, no runtime.json: only what uninstall keeps
  sb.write(local(port));
  const copy = path.join(sb.root, 'link.js'); // alone: no sibling file to lean on
  fs.copyFileSync(LINK, copy);
  const { result, ms } = await timed(async () => (await hook(sb, 'UserPromptSubmit', copy)).r);
  t.diagnostic(`hook process, dead front door, deleted installation: ${ms.toFixed(0)} ms`);
  assert.ok(ms < 2000, `${ms} ms`);
  assert.strictEqual(result.state, 'undone');
  assert.strictEqual(sb.address(), PROVIDER);
});

test('ten sessions in a row, then at once, start the gateway once; again after 10 minutes', async (t) => {
  const sb = sandbox(t, { provider: await provider(t) });
  const port = await closedPort();
  sb.installCli();
  sb.connect(port);
  sb.write(local(port));
  for (let i = 0; i < 10; i++) await link.check('SessionStart', sb.opts);
  await Promise.all(Array.from({ length: 10 }, () => link.check('SessionStart', sb.opts)));
  await waitFor(() => sb.started().length);
  await quiet();
  assert.deepStrictEqual(sb.started(), ['gateway start']);
  await link.check('SessionStart', { ...sb.opts, now: () => Date.now() + 11 * 60_000 });
  await waitFor(() => sb.started().length > 1);
  assert.strictEqual(sb.started().length, 2);
});

test('two runs at once change the address once and say so once', async (t) => {
  const sb = sandbox(t, { provider: await provider(t) });
  const port = await closedPort();
  sb.connect(port);
  sb.write(local(port));
  const two = await Promise.all([link.check('SessionStart', sb.opts), link.check('UserPromptSubmit', sb.opts)]);
  assert.strictEqual(two.filter((r) => r.message).length, 1);
  assert.strictEqual(sb.address(), PROVIDER);
});

test('six hook processes at once: one start, one line', async (t) => {
  const sb = sandbox(t, { provider: await provider(t) });
  const port = await closedPort();
  sb.installCli();
  sb.connect(port);
  sb.write(local(port));
  const all = await Promise.all(Array.from({ length: 6 }, () => hook(sb, 'SessionStart')));
  assert.strictEqual(all.filter(({ r }) => r.message).length, 1);
  assert.strictEqual(sb.address(), PROVIDER);
  await waitFor(() => sb.started().length);
  await quiet();
  assert.deepStrictEqual(sb.started(), ['gateway start']);
});

test('a gateway the user stopped is never started, and the reason stays stop', async (t) => {
  const sb = sandbox(t, { provider: await provider(t) });
  const port = await closedPort();
  sb.installCli();
  sb.connect(port, { wired: false, last_undo: { at: 1, why: 'stop' } });
  sb.write(PROVIDER);
  for (const event of ['SessionStart', 'UserPromptSubmit', 'StopFailure']) await link.check(event, sb.opts);
  await quiet();
  assert.deepStrictEqual(sb.started(), []);
  assert.strictEqual(sb.connection().last_undo.why, 'stop');
});

test('alive but not wired: repair at SessionStart only', async (t) => {
  const sb = sandbox(t, { provider: await provider(t) });
  const port = await frontDoor(t);
  sb.installCli();
  sb.connect(port, { wired: false });
  sb.write(PROVIDER);
  assert.strictEqual((await link.check('UserPromptSubmit', sb.opts)).state, 'unwired');
  await quiet();
  assert.deepStrictEqual(sb.started(), []);
  assert.strictEqual((await link.check('SessionStart', sb.opts)).state, 'unwired');
  await waitFor(() => sb.started().length);
  assert.deepStrictEqual(sb.started(), ['connect --repair --json']);
});

test('another program on a port Cheaper never used is not undone', async (t) => {
  const sb = sandbox(t, { provider: await provider(t) });
  const theirs = await stuck(t);
  sb.connect(await closedPort());
  sb.write(local(theirs));
  assert.strictEqual((await link.check('UserPromptSubmit', sb.opts)).state, 'not_ours');
  assert.strictEqual(sb.address(), local(theirs));
});

test('the session\'s route comes from its own environment and never holds the address', async (t) => {
  const sb = sandbox(t, { provider: await provider(t) });
  const port = await frontDoor(t);
  sb.connect(port);
  sb.write(local(port));
  for (const [value, expected] of [[local(port), 'cheaper'], [undefined, 'provider'], [`${PROVIDER}/`, 'provider'],
    ['https://gateway.example', 'other']]) {
    const r = await link.check('SessionStart', { ...sb.opts, env: { ANTHROPIC_BASE_URL: value } });
    assert.deepStrictEqual(r.route, { through: expected });
    assert.ok(!JSON.stringify(r).includes('://'));
  }
});
