'use strict';
// The engine keeper with a made-up engine and a made-up clock: no process, no socket, no real waiting.
const test = require('node:test');
const assert = require('node:assert');

const { createEngineKeeper } = require('../src/engine_keeper');
const limitsFile = require('../src/limits');

const S = 1000;
const MIN = 60 * S;

function fakeClock() {
  let now = 1_000_000;
  let next = 0;
  const timers = new Map();
  const flush = async () => { for (let i = 0; i < 5; i++) await new Promise((done) => setImmediate(done)); };
  return {
    now: () => now,
    setTimeout: (fn, ms) => { next += 1; timers.set(next, { at: now + ms, fn }); return next; },
    clearTimeout: (id) => { timers.delete(id); },
    pending: () => timers.size,
    flush,
    async advance(ms) {
      const until = now + ms;
      await flush();
      for (;;) {
        let id = null;
        for (const [k, t] of timers) if (t.at <= until && (id === null || t.at < timers.get(id).at)) id = k;
        if (id === null) break;
        const timer = timers.get(id);
        timers.delete(id);
        now = timer.at;
        timer.fn();
        await flush();
      }
      now = until;
    },
  };
}

// The made-up engine. `world.answer` says what the health check gets: 'ok', 'bad', 'fail', 'silent' or a function.
function rig(options = {}) {
  const clock = fakeClock();
  const world = { answer: 'ok', engines: [], starts: [], checks: [], changes: [], logs: [], startErrors: [],
    obeys: 'SIGTERM', health: { ok: true, code_sha: 'abc123', upstream: 'https://api.example.test' } };
  const makeEngine = () => {
    const n = world.engines.length + 1;
    let exit;
    const engine = { pid: 1000 + n, port: 40000 + n, signals: [], exited: new Promise((done) => { exit = done; }) };
    engine.die = (code = 1, signal = null) => exit({ code, signal });
    engine.kill = (name) => {
      engine.signals.push([name, clock.now()]);
      if (name === world.obeys || name === 'SIGKILL') engine.die(null, name);
    };
    world.engines.push(engine);
    return engine;
  };
  const keeper = createEngineKeeper({
    clock,
    limits: options.limits,
    log: (m) => world.logs.push(m),
    onChange: (s) => world.changes.push(s),
    startEngine: options.startEngine ? () => options.startEngine(makeEngine) : async () => {
      world.starts.push(clock.now());
      const error = world.startErrors.shift();
      if (error) throw Object.assign(new Error('made up'), { code: error });
      return makeEngine();
    },
    engineHealth: (port) => {
      world.checks.push({ port, at: clock.now() });
      if (typeof world.answer === 'function') return world.answer(port);
      if (world.answer === 'ok') return Promise.resolve(world.health);
      if (world.answer === 'bad') return Promise.resolve({ ok: false });
      if (world.answer === 'fail') return Promise.reject(new Error('ECONNREFUSED'));
      return new Promise(() => {});
    },
  });
  const engine = () => world.engines[world.engines.length - 1];
  return { clock, world, keeper, engine, state: () => keeper.state().engine.state };
}

async function up(options) {
  const r = rig(options);
  r.keeper.start();
  await r.clock.advance(0);
  assert.strictEqual(r.state(), 'up');
  return r;
}

test('before start and after stop the engine is stopped and everything goes straight', () => {
  const r = rig();
  assert.strictEqual(r.state(), 'stopped');
  assert.strictEqual(r.keeper.target(), null);
  assert.strictEqual(r.world.starts.length, 0);
});

test('a slow start is starting, then up, and is not restarted', async () => {
  const r = rig();
  r.world.answer = 'fail';
  r.keeper.start();
  await r.clock.advance(0);
  assert.strictEqual(r.state(), 'starting');
  assert.strictEqual(r.keeper.target(), null);
  await r.clock.advance(15 * S);
  assert.strictEqual(r.state(), 'starting', 'two failed checks are not yet unhealthy');
  r.world.answer = 'ok';
  await r.clock.advance(5 * S);
  assert.strictEqual(r.state(), 'up');
  assert.strictEqual(r.keeper.target(), 40001);
  assert.strictEqual(r.keeper.state().engine.code_sha, 'abc123');
  assert.strictEqual(r.keeper.state().health, r.world.health);
  assert.strictEqual(r.world.engines.length, 1);
});

test('an engine that never answers becomes unhealthy and is restarted, not left starting', async () => {
  const r = rig();
  r.world.answer = 'silent';
  r.keeper.start();
  await r.clock.advance(25 * S);
  assert.strictEqual(r.state(), 'unhealthy');
  await r.clock.advance(31 * S);
  assert.strictEqual(r.world.engines.length, 2);
  assert.deepStrictEqual(r.world.engines[0].signals.map((s) => s[0]), ['SIGTERM']);
});

test('three failed checks make it unhealthy, one success makes it up, and two failures do not', async () => {
  const r = await up();
  r.keeper.touch();
  r.world.answer = 'fail';
  await r.clock.advance(4 * S);
  assert.strictEqual(r.state(), 'up');
  r.world.answer = 'ok';
  await r.clock.advance(2 * S);
  r.world.answer = 'bad';
  await r.clock.advance(4 * S);
  assert.strictEqual(r.state(), 'up', 'the count starts again after a success');
  await r.clock.advance(2 * S);
  assert.strictEqual(r.state(), 'unhealthy');
  assert.strictEqual(r.keeper.target(), null);
  assert.strictEqual(r.keeper.state().last_error, 'engine_unhealthy');
  r.world.answer = 'ok';
  await r.clock.advance(2 * S);
  assert.strictEqual(r.state(), 'up');
  assert.strictEqual(r.keeper.state().last_error, null);
  await r.clock.advance(40 * S);
  assert.strictEqual(r.world.engines.length, 1, 'the restart that was due is dropped');
});

test('a check that takes longer than 1 second has failed, and its late answer is ignored', async () => {
  const r = await up();
  const late = [];
  r.world.answer = () => new Promise((done) => late.push(done));
  await r.clock.advance(31 * S);
  assert.strictEqual(r.state(), 'unhealthy');
  late.forEach((done) => done(r.world.health));
  await r.clock.flush();
  assert.strictEqual(r.state(), 'unhealthy');
});

test('an answer that lands as the engine exits does not make it up again', async () => {
  const r = await up();
  // The exit is handled after the answer has arrived and before it is read.
  r.world.answer = () => { Promise.resolve().then(() => r.engine().die()); return r.world.health; };
  await r.clock.advance(10 * S);
  assert.strictEqual(r.state(), 'stopped');
  assert.strictEqual(r.keeper.target(), null);
});

test('unhealthy for 30 seconds restarts it, once, and SIGKILL follows 10 seconds after an ignored SIGTERM', async () => {
  const r = await up();
  r.keeper.touch();
  r.world.obeys = 'nothing';
  r.world.answer = 'fail';
  await r.clock.advance(6 * S);
  assert.strictEqual(r.state(), 'unhealthy');
  const since = r.clock.now();
  const first = r.engine();
  await r.clock.advance(29 * S);
  assert.deepStrictEqual(first.signals, []);
  await r.clock.advance(1 * S);
  assert.deepStrictEqual(first.signals.map((s) => s[0]), ['SIGTERM']);
  assert.ok(first.signals[0][1] - since <= 30 * S);
  await r.clock.advance(10 * S);
  assert.deepStrictEqual(first.signals.map((s) => s[0]), ['SIGTERM', 'SIGKILL']);
  assert.strictEqual(first.signals[1][1] - first.signals[0][1], 10 * S);
  r.world.answer = 'ok';
  await r.clock.advance(2 * S);
  assert.strictEqual(r.world.engines.length, 2);
  assert.strictEqual(r.state(), 'up');
  assert.strictEqual(r.keeper.state().engine.restarts_10m, 1);
});

test('checks come every 2 seconds while requests came in the last minute, else every 10', async () => {
  const r = await up();
  const gaps = () => r.world.checks.slice(1).map((c, i) => c.at - r.world.checks[i].at);
  await r.clock.advance(30 * S);
  assert.deepStrictEqual(gaps(), [10 * S, 10 * S, 10 * S]);
  await r.clock.advance(5 * S);
  r.world.checks.length = 0;
  r.keeper.touch();
  await r.clock.advance(0);
  assert.strictEqual(r.world.checks.length, 1, 'a request brings the next check forward');
  await r.clock.advance(6 * S);
  assert.deepStrictEqual(gaps(), [2 * S, 2 * S, 2 * S]);
  await r.clock.advance(60 * S);
  r.world.checks.length = 0;
  await r.clock.advance(30 * S);
  assert.deepStrictEqual(gaps(), [10 * S, 10 * S]);
});

test('an engine that exits is restarted after 1, 2, 5, 10, then 30 seconds; the sixth exit holds it for an hour', async () => {
  const r = await up();
  const waits = [];
  for (let crash = 1; crash <= 5; crash++) {
    r.engine().die(7);
    await r.clock.flush();
    assert.strictEqual(r.state(), 'stopped');
    assert.strictEqual(r.keeper.target(), null);
    assert.strictEqual(r.keeper.state().last_error, 'engine_exited');
    const died = r.clock.now();
    await r.clock.advance(30 * S);
    waits.push(r.world.starts[r.world.starts.length - 1] - died);
    assert.strictEqual(r.state(), 'up', `after crash ${crash}`);
  }
  assert.deepStrictEqual(waits, [1 * S, 2 * S, 5 * S, 10 * S, 30 * S]);
  assert.strictEqual(r.keeper.state().engine.restarts_10m, 5);
  r.engine().die(7);
  await r.clock.flush();
  assert.strictEqual(r.state(), 'held');
  assert.strictEqual(r.keeper.target(), null);
  assert.strictEqual(r.keeper.state().last_error, 'engine_restarts');
  assert.deepStrictEqual(r.keeper.state().engine.last_exit, { code: 7, signal: null, at: r.clock.now() });
  await r.clock.advance(60 * MIN - 1);
  assert.strictEqual(r.state(), 'held');
  assert.strictEqual(r.world.engines.length, 6);
  await r.clock.advance(1);
  assert.strictEqual(r.state(), 'up');
  assert.strictEqual(r.keeper.state().engine.restarts_10m, 0);
});

test('restarts older than 10 minutes are forgotten', async () => {
  const r = await up();
  for (let crash = 0; crash < 4; crash++) { r.engine().die(); await r.clock.advance(30 * S); }
  await r.clock.advance(10 * MIN);
  assert.strictEqual(r.keeper.state().engine.restarts_10m, 0);
  r.engine().die();
  const died = r.clock.now();
  await r.clock.advance(1 * S);
  assert.strictEqual(r.world.starts[r.world.starts.length - 1] - died, 1 * S);
});

test('the number of restarts comes from the limits file, and a proposed figure does not act', async () => {
  const shipped = limitsFile.load().limits;
  assert.strictEqual(shipped.engine_restarts_10m.hard, 5);
  const crashes = async (limits) => {
    const r = await up({ limits });
    let n = 0;
    while (r.state() !== 'held' && n < 20) { r.engine().die(); n += 1; await r.clock.advance(30 * S); }
    return n;
  };
  assert.strictEqual(await crashes(shipped), 6);
  assert.strictEqual(await crashes({ engine_restarts_10m: { hard: 2, status: 'design' } }), 3);
  assert.strictEqual(await crashes({ engine_restarts_10m: { hard: 2, status: 'proposed' } }), 6);
});

for (const code of ['python_missing', 'package_missing']) {
  test(`an engine that cannot be started (${code}) is held at once, with the reason`, async () => {
    const r = rig();
    r.world.startErrors = [code];
    await r.keeper.start();
    assert.strictEqual(r.state(), 'held');
    assert.strictEqual(r.keeper.state().last_error, code);
    assert.strictEqual(r.keeper.target(), null);
    assert.strictEqual(r.world.starts.length, 1);
    r.keeper.start();
    await r.clock.advance(59 * MIN);
    assert.strictEqual(r.world.starts.length, 1, 'start() does not override the hold');
    await r.clock.advance(1 * MIN);
    assert.strictEqual(r.state(), 'up');
    assert.strictEqual(r.keeper.state().last_error, null);
  });
}

test('a start error without a usable code is start_failed, and no message is kept or logged', async () => {
  const r = rig({ startEngine: () => { throw new Error('http://user:secret@host/?key=1'); } });
  await r.keeper.start();
  assert.strictEqual(r.keeper.state().last_error, 'start_failed');
  assert.ok(r.world.logs.length > 0);
  assert.ok(!r.world.logs.join(' ').includes('secret'));
});

test('a taken port is tried again up to 3 times', async () => {
  const taken = (n) => Array(n).fill('EADDRINUSE');
  const r = rig();
  r.world.startErrors = taken(3);
  await r.keeper.start();
  await r.clock.advance(0);
  assert.strictEqual(r.state(), 'up');
  assert.strictEqual(r.world.starts.length, 4);
  const full = rig();
  full.world.startErrors = taken(9);
  await full.keeper.start();
  assert.strictEqual(full.state(), 'held');
  assert.strictEqual(full.keeper.state().last_error, 'EADDRINUSE');
  assert.strictEqual(full.world.starts.length, 4);
});

const stopFrom = {
  starting: async () => { const r = rig(); r.world.answer = 'silent'; r.keeper.start(); await r.clock.advance(0); return r; },
  up: () => up(),
  unhealthy: async () => {
    const r = await up();
    r.world.answer = 'fail';
    await r.clock.advance(31 * S);
    return r;
  },
  stopped: async () => { const r = await up(); r.engine().die(); await r.clock.flush(); return r; },
  held: async () => { const r = rig(); r.world.startErrors = ['python_missing']; await r.keeper.start(); return r; },
};
for (const [from, make] of Object.entries(stopFrom)) {
  test(`stop from ${from} leaves it stopped, with no timer and no later start`, async () => {
    const r = await make();
    assert.strictEqual(r.state(), from);
    const engines = r.world.engines.length;
    await r.keeper.stop();
    assert.strictEqual(r.state(), 'stopped');
    assert.strictEqual(r.keeper.target(), null);
    assert.strictEqual(r.keeper.state().engine.pid, null);
    assert.strictEqual(r.clock.pending(), 0);
    await r.clock.advance(2 * 60 * MIN);
    assert.strictEqual(r.state(), 'stopped');
    assert.strictEqual(r.world.engines.length, engines);
  });
}

test('stop sends SIGTERM, waits 10 seconds, then SIGKILL', async () => {
  const r = await up();
  r.world.obeys = 'nothing';
  let done = false;
  r.keeper.stop().then(() => { done = true; });
  await r.clock.advance(10 * S - 1);
  assert.deepStrictEqual(r.engine().signals.map((s) => s[0]), ['SIGTERM']);
  assert.strictEqual(done, false);
  await r.clock.advance(1);
  assert.deepStrictEqual(r.engine().signals.map((s) => s[0]), ['SIGTERM', 'SIGKILL']);
  assert.strictEqual(done, true);
  assert.strictEqual(r.clock.pending(), 0);
});

test('an engine that arrives after stop is ended, and stop waits for that', async () => {
  let arrive;
  const r = rig({ startEngine: (make) => new Promise((done) => { arrive = () => done(make()); }) });
  r.keeper.start();
  await r.clock.flush();
  let done = false;
  r.keeper.stop().then(() => { done = true; });
  await r.clock.flush();
  assert.strictEqual(done, false);
  arrive();
  await r.clock.flush();
  assert.deepStrictEqual(r.engine().signals.map((s) => s[0]), ['SIGTERM']);
  assert.strictEqual(done, true);
  assert.strictEqual(r.state(), 'stopped');
  assert.strictEqual(r.clock.pending(), 0);
});

test('start after stop begins again with a clean count', async () => {
  const r = await up();
  r.engine().die();
  await r.clock.advance(1 * S);
  await r.keeper.stop();
  r.keeper.start();
  await r.clock.advance(0);
  assert.strictEqual(r.state(), 'up');
  assert.strictEqual(r.keeper.state().engine.restarts_10m, 0);
});

test('the listener hears each change once, in order, and a throwing one breaks nothing', async () => {
  const r = await up();
  await r.clock.advance(5 * MIN);
  assert.deepStrictEqual(r.world.changes.map((c) => c.engine.state), ['starting', 'starting', 'up']);
  assert.deepStrictEqual(r.world.changes.map((c) => c.engine.pid), [null, 1001, 1001]);
  r.world.health = { ...r.world.health, machine: { level: 2 } };
  await r.clock.advance(10 * S);
  assert.strictEqual(r.world.changes.length, 4, 'a new level is a change');

  const clock = fakeClock();
  const keeper = createEngineKeeper({ clock, startEngine: () => Promise.reject(new Error('x')),
    engineHealth: () => null, onChange: () => { throw new Error('listener'); }, log: () => { throw new Error('log'); } });
  await keeper.start();
  assert.strictEqual(keeper.state().engine.state, 'held');
});

test('replacement is not built and says so', async () => {
  const r = await up();
  await assert.rejects(r.keeper.replace('restart'), /T043/);
  assert.strictEqual(r.state(), 'up');
});

test('every state the runtime file knows was reached above', async () => {
  const dir = require('./helpers/tmp').tmpdir('keeper-');
  const file = require('../src/runtime_state');
  const seen = new Set();
  const keep = (r) => {
    assert.ok(file.write({ front_door: {}, ...r.keeper.state() }, { dir, now: 5 }));
    const back = file.read({ dir, now: 5 }).state;
    assert.strictEqual(back.engine.state, r.state(), 'the state file keeps it');
    assert.strictEqual(back.last_error, r.keeper.state().last_error);
    seen.add(back.engine.state);
  };
  for (const make of Object.values(stopFrom)) keep(await make());
  assert.deepStrictEqual([...seen].sort(), ['held', 'starting', 'stopped', 'unhealthy', 'up']);
  require('./helpers/tmp').cleanup();
});
