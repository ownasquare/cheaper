'use strict';
// Starts, checks and restarts the engine for the front door (spec 002, contracts/front-door.md "Looking after the
// engine"). Replacing a running engine (T043) and the idle stop (T046) are not here.
//
// Everything outside is passed in (startEngine, engineHealth, limits, clock, log, onChange), so this file opens no
// socket and starts no process. The shapes it expects are in docs/routing/engine-keeper.md.

const HEALTH_BUSY_MS = 2000;
const HEALTH_IDLE_MS = 10_000;
const BUSY_WINDOW_MS = 60_000;
const HEALTH_LIMIT_MS = 1000;
const FAILURES_TO_UNHEALTHY = 3;
const UNHEALTHY_RESTART_MS = 30_000;
const RESTART_WAITS_MS = [1000, 2000, 5000, 10_000, 30_000];
const RESTART_WINDOW_MS = 10 * 60_000;
const DEFAULT_MAX_RESTARTS = 5;
const HELD_MS = 60 * 60_000;
const STOP_GRACE_MS = 10_000;
const KILL_WAIT_MS = 5000;
const PORT_RETRIES = 3;

const SYSTEM_CLOCK = {
  now: () => Date.now(),
  setTimeout: (fn, ms) => setTimeout(fn, ms),
  clearTimeout: (h) => clearTimeout(h),
};

const isCode = (v) => typeof v === 'string' && /^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(v);

function createEngineKeeper({ startEngine, engineHealth, limits, clock = SYSTEM_CLOCK, log, onChange } = {}) {
  // `limits` is the map from limits.load().limits. A limit that may not act leaves the contract's figure of five.
  const limit = limits && limits.engine_restarts_10m;
  const maxRestarts = limit && limit.status !== 'proposed' && Number.isFinite(limit.hard) ? limit.hard
    : DEFAULT_MAX_RESTARTS;

  let running = false;
  let generation = 0; // goes up with every start of an engine and every stop, so late events can tell they are late
  let current = null; // the engine that runs now
  let launching = null; // a start that has not settled
  let stopping = null;
  let waitTimer = null; // the restart wait or the hold
  let engineState = 'stopped';
  let lastExit = null;
  let lastError = null;
  let health = null; // the last good health answer
  let lastTouch = -Infinity;
  let restarts = [];
  let reported = '';

  const say = (message) => { try { if (log) log(message); } catch { /* a broken log must not stop the keeper */ } };

  const recentRestarts = () => {
    const since = clock.now() - RESTART_WINDOW_MS;
    restarts = restarts.filter((at) => at > since);
    return restarts.length;
  };

  function state() {
    return {
      engine: {
        state: engineState,
        pid: current ? current.handle.pid : null,
        port: current ? current.handle.port : null,
        code_sha: current ? current.codeSha : null,
        restarts_10m: recentRestarts(),
        last_exit: lastExit ? { ...lastExit } : null,
      },
      engine_old: null,
      last_error: lastError,
      health,
    };
  }

  // Tell the front door once for each change. The counts in a health answer move all the time and are not a change.
  function changed() {
    const now = state();
    const h = now.health || {};
    const key = JSON.stringify([now.engine, now.last_error, h.machine && h.machine.level, h.upstream, h.openai_upstream,
      h.providers]);
    if (key === reported) return;
    reported = key;
    try { if (onChange) onChange(now); } catch { say('engine keeper: the change listener failed'); }
  }

  // The result of `promise`, or { late: true } after `ms`. `cancel` drops the timer and leaves it unanswered.
  function within(promise, ms) {
    let timer = null;
    let done = false;
    let cancel;
    const result = new Promise((resolve) => {
      const finish = (v) => {
        if (done) return;
        done = true;
        clock.clearTimeout(timer);
        resolve(v);
      };
      cancel = () => { done = true; clock.clearTimeout(timer); };
      timer = clock.setTimeout(() => finish({ late: true }), ms);
      promise.then((value) => finish({ value }), () => finish({ value: null }));
    });
    return { result, cancel };
  }

  // SIGTERM, 10 seconds, SIGKILL.
  async function end(handle) {
    const signal = (name) => { try { handle.kill(name); } catch { /* already gone */ } };
    signal('SIGTERM');
    if (!(await within(handle.exited, STOP_GRACE_MS).result).late) return;
    say('engine keeper: the engine ignored SIGTERM, sending SIGKILL');
    signal('SIGKILL');
    if ((await within(handle.exited, KILL_WAIT_MS).result).late) say('engine keeper: the engine did not exit');
  }

  function clearInstanceTimers(inst) {
    clock.clearTimeout(inst.checkTimer);
    clock.clearTimeout(inst.unhealthyTimer);
    inst.checkTimer = null;
    inst.unhealthyTimer = null;
    if (inst.cancelCheck) inst.cancelCheck();
  }

  const live = (inst) => inst === current && !inst.ending;

  function armCheck(inst, at) {
    clock.clearTimeout(inst.checkTimer);
    inst.dueAt = at;
    inst.checkTimer = clock.setTimeout(() => check(inst), Math.max(0, at - clock.now()));
  }

  async function check(inst) {
    if (!live(inst)) return;
    inst.checkedAt = clock.now();
    armCheck(inst, inst.checkedAt + (clock.now() - lastTouch < BUSY_WINDOW_MS ? HEALTH_BUSY_MS : HEALTH_IDLE_MS));
    const asked = within(Promise.resolve().then(() => engineHealth(inst.handle.port)), HEALTH_LIMIT_MS);
    inst.cancelCheck = asked.cancel;
    const answer = await asked.result;
    if (!live(inst)) return;
    if (answer.value && answer.value.ok === true) passed(inst, answer.value);
    else failed(inst);
  }

  function passed(inst, answer) {
    inst.failures = 0;
    clock.clearTimeout(inst.unhealthyTimer);
    inst.unhealthyTimer = null;
    health = answer;
    inst.codeSha = typeof answer.code_sha === 'string' ? answer.code_sha : null;
    engineState = 'up';
    lastError = null;
    changed();
  }

  function failed(inst) {
    inst.failures += 1;
    if (inst.failures < FAILURES_TO_UNHEALTHY || engineState === 'unhealthy') return;
    engineState = 'unhealthy';
    lastError = 'engine_unhealthy';
    inst.unhealthyTimer = clock.setTimeout(() => restartUnhealthy(inst), UNHEALTHY_RESTART_MS);
    say('engine keeper: the engine does not answer its health check');
    changed();
  }

  async function restartUnhealthy(inst) {
    if (!live(inst)) return;
    inst.ending = true;
    clearInstanceTimers(inst);
    await end(inst.handle);
    exited(inst, null); // does nothing when the exit was already reported
  }

  function exited(inst, info) {
    if (inst.gone || inst !== current) return;
    inst.gone = true;
    clearInstanceTimers(inst);
    current = null;
    lastExit = { code: info && Number.isFinite(info.code) ? info.code : null,
      signal: info && isCode(info.signal) ? info.signal : null, at: clock.now() };
    say(`engine keeper: the engine exited (code ${lastExit.code}, signal ${lastExit.signal})`);
    if (recentRestarts() >= maxRestarts) return hold('engine_restarts');
    const wait = RESTART_WAITS_MS[Math.min(restarts.length, RESTART_WAITS_MS.length - 1)];
    engineState = 'stopped';
    if (lastError !== 'engine_unhealthy') lastError = 'engine_exited';
    waitTimer = clock.setTimeout(() => {
      restarts.push(clock.now());
      launch();
    }, wait);
    changed();
  }

  function hold(code) {
    engineState = 'held';
    lastError = code;
    say(`engine keeper: held for 60 minutes (${code}); requests go straight through`);
    waitTimer = clock.setTimeout(() => {
      restarts = [];
      launch();
    }, HELD_MS);
    changed();
  }

  async function spawnEngine(mine) {
    let handle = null;
    for (let attempt = 0; !handle; attempt++) {
      try {
        handle = await startEngine();
        if (!handle) throw new Error('startEngine gave no engine');
      } catch (e) {
        if (mine !== generation) return;
        const code = e && isCode(e.code) ? e.code : 'start_failed';
        if (code !== 'EADDRINUSE' || attempt >= PORT_RETRIES) return hold(code);
      }
      if (mine !== generation && !handle) return;
    }
    // Stopped while it was starting.
    if (mine !== generation) return end(handle);
    const inst = { handle, failures: 0, codeSha: null, ending: false, gone: false, checkTimer: null,
      unhealthyTimer: null, cancelCheck: null, checkedAt: 0, dueAt: 0 };
    current = inst;
    handle.exited.then((info) => exited(inst, info), () => exited(inst, null));
    changed();
    check(inst);
  }

  function launch() {
    const mine = ++generation;
    clock.clearTimeout(waitTimer);
    waitTimer = null;
    engineState = 'starting';
    changed();
    const started = spawnEngine(mine).catch(() => { if (mine === generation) hold('start_failed'); });
    launching = started;
    started.then(() => { if (launching === started) launching = null; });
    return started;
  }

  // Resolves once the engine is started or held, not once it is up.
  function start() {
    if (running) return launching || Promise.resolve();
    running = true;
    stopping = null;
    restarts = [];
    lastError = null;
    return launch();
  }

  function stop() {
    if (stopping) return stopping;
    running = false;
    generation += 1;
    clock.clearTimeout(waitTimer);
    waitTimer = null;
    const inst = current;
    const pending = launching;
    if (inst) {
      inst.ending = true;
      inst.gone = true;
      clearInstanceTimers(inst);
    }
    current = null;
    engineState = 'stopped';
    changed();
    stopping = (async () => {
      if (inst) await end(inst.handle);
      if (pending) await within(pending, STOP_GRACE_MS + KILL_WAIT_MS).result;
    })();
    return stopping;
  }

  // The private port for a new request, or null when it must go straight to the provider.
  function target() {
    return engineState === 'up' && current ? current.handle.port : null;
  }

  // Called for each request and open socket: checks then come every 2 seconds.
  function touch() {
    lastTouch = clock.now();
    if (!current || !live(current) || current.checkTimer === null) return;
    const due = Math.max(lastTouch, current.checkedAt + HEALTH_BUSY_MS);
    if (due < current.dueAt) armCheck(current, due);
  }

  function replace() {
    return Promise.reject(new Error('engine replacement is not built yet (spec 002, T043)'));
  }

  return { start, stop, replace, target, touch, state };
}

module.exports = { createEngineKeeper };
