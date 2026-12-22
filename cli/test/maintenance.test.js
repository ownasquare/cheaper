'use strict';
// Readiness gaps G01 and G24: the housekeeping that needs no human.
//
// Before this module nothing sealed an event month or trimmed a log unless the user happened to
// type `cheaper compact` / an autostart command: the audited machine held 448 MB of plain event
// segments and no sealed one. Every test below fails against a tree without src/maintenance.js
// (the require at the top throws) and each one names the behaviour it protects.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { EventEmitter } = require('events');

const M = require('../src/maintenance');
const events = require('../src/peek/events');

function withDir(fn) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-maint-'));
  try { return fn(d); } finally { fs.rmSync(d, { recursive: true, force: true }); }
}

async function withDirAsync(fn) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-maint-'));
  try { return await fn(d); } finally { fs.rmSync(d, { recursive: true, force: true }); }
}

function withEnv(pairs, fn) {
  const prev = {};
  for (const k of Object.keys(pairs)) { prev[k] = process.env[k]; process.env[k] = pairs[k]; }
  const restore = () => {
    for (const k of Object.keys(pairs)) { if (prev[k] === undefined) delete process.env[k]; else process.env[k] = prev[k]; }
  };
  let r;
  try { r = fn(); } catch (e) { restore(); throw e; }
  if (r && typeof r.then === 'function') return r.finally(restore);
  restore();
  return r;
}

function ev(i) {
  return {
    v: 1, id: 'rid:m' + i, rev: 1, w: 'cli', inst: 'aaaaaaaa',
    ts: Date.UTC(2026, 0, 5, 12, 0, 0) + i, tzo: 0, pday: '2026-01-05',
    prov: 'transcript', usrc: 'body', conf: 'estimated',
    harness: 'claude-code', sessions: ['s1'], sess: 's1', sub: true,
    served: 'claude-haiku-4-5', req: null, base: 'claude-opus-5',
    bsrc: 'tx_session_ceiling', elig: true, ctier: 'haiku', cver: 3, reason: '',
    in: 1000, out: 1000, cr: 0, c5: 0, c1: 0, cu: 0, speed: null, svc: 'standard', status: 200,
  };
}

function finishedYm(back = 2) {
  const n = new Date();
  return new Date(Date.UTC(n.getUTCFullYear(), n.getUTCMonth() - back, 1)).toISOString().slice(0, 7);
}

function writeFinishedMonth(eventsDir, ym, n = 3) {
  fs.mkdirSync(eventsDir, { recursive: true });
  const file = path.join(eventsDir, `${ym}.${events.installId()}.cli.jsonl`);
  fs.writeFileSync(file, Array.from({ length: n }, (_, i) => JSON.stringify(ev(i))).join('\n') + '\n');
  return file;
}

// A child that answers the way `cheaper compact --json` does, on the next turn.
function fakeSpawn(record, { code = 0, stdout = '{"sealed":[{"ym":"x","events":3}],"skipped":[],"errors":[]}' } = {}) {
  return (cmd, args, opts) => {
    record.push({ cmd, args, opts });
    const ch = new EventEmitter();
    ch.pid = undefined;            // never 0: setPriority(0, n) would renice the test process itself
    ch.stdout = new EventEmitter();
    setImmediate(() => { if (stdout) ch.stdout.emit('data', Buffer.from(stdout)); ch.emit('close', code); });
    return ch;
  };
}

const HOUR = 3600 * 1000;

test('sealDecision: due only when a finished month holds plain segments, once a day, sooner after a failure', () => {
  const t = 1_800_000_000_000;
  const seg = [{ name: 'x' }];
  const on = {};
  const d = (over) => M.sealDecision(Object.assign({ now: t, env: on, state: {}, segments: seg, force: false }, over));
  assert.strictEqual(d({}).due, true, 'a never-run machine with a finished plain month is due');
  assert.strictEqual(d({ segments: [] }).due, false, 'nothing to seal, nothing to spawn');
  assert.strictEqual(d({ env: { CHEAPER_AUTO_COMPACT: '0' } }).due, false, 'the off switch');
  assert.strictEqual(d({ env: { CHEAPER_AUTO_COMPACT: 'off' } }).due, false);
  assert.strictEqual(d({ env: { CHEAPER_AUTO_COMPACT: '1' } }).due, true);
  assert.strictEqual(d({ state: { autoSeal: { at: t - 23 * HOUR, ok: true } } }).due, false, '23 h after a clean run');
  assert.strictEqual(d({ state: { autoSeal: { at: t - 25 * HOUR, ok: true } } }).due, true, '25 h after a clean run');
  assert.strictEqual(d({ state: { autoSeal: { at: t - 5 * HOUR, ok: false } } }).due, false, '5 h after a failure');
  assert.strictEqual(d({ state: { autoSeal: { at: t - 7 * HOUR, ok: false } } }).due, true, '7 h after a failure');
  assert.strictEqual(d({ state: { autoSeal: { at: t - 1 * HOUR, ok: true } }, force: true }).due, true, 'force ignores the gap');
  assert.strictEqual(d({ env: { CHEAPER_AUTO_COMPACT: '0' }, force: true }).due, true, 'an explicit run ignores the off switch');
  assert.strictEqual(d({ segments: [], force: true }).due, false, 'force never spawns a compaction with nothing to do');
});

test('rotateInPlace copies to .1 and truncates, so a process holding the log open keeps writing to it', () => {
  withDir((dir) => {
    const log = path.join(dir, 'gateway.log');
    fs.writeFileSync(log, 'a'.repeat(200));
    const held = fs.openSync(log, 'a');                    // what uvicorn / launchd hold: O_APPEND
    try {
      assert.strictEqual(M.rotateInPlace(log, 1000).state, 'kept', 'under the cap');
      const r = M.rotateInPlace(log, 100);
      assert.strictEqual(r.state, 'rotated');
      assert.strictEqual(fs.readFileSync(`${log}.1`, 'utf8'), 'a'.repeat(200), 'the old generation is kept whole');
      assert.strictEqual(fs.statSync(log).size, 0);
      fs.writeSync(held, 'z');
      assert.strictEqual(fs.readFileSync(log, 'utf8'), 'z',
        'a rename would have left the open handle writing into the renamed file for ever');
      assert.strictEqual(fs.readFileSync(`${log}.1`, 'utf8'), 'a'.repeat(200));
      if (process.platform !== 'win32') assert.strictEqual(fs.statSync(`${log}.1`).mode & 0o777, 0o600);
    } finally { fs.closeSync(held); }
    assert.strictEqual(M.rotateInPlace(path.join(dir, 'missing.log'), 1).state, 'absent');
  });
});

test('runDue spawns a low-priority compact child, never inherits the hook flag, and records the outcome', async () => {
  await withDirAsync(async (dir) => {
    const evDir = path.join(dir, 'events');
    writeFinishedMonth(evDir, finishedYm());
    const calls = [];
    const env = Object.assign({}, process.env, { CHEAPER_EVENTS_DIR: evDir, CHEAPER_FROM_HOOK: '1' });
    delete env.CHEAPER_AUTO_COMPACT;
    const now = Date.now();
    await withEnv({ CHEAPER_EVENTS_DIR: evDir }, async () => {
      const r = M.runDue({ dir, env, now, logs: [], spawn: fakeSpawn(calls), cliBin: '/x/cheaper.js', execPath: '/x/node' });
      assert.strictEqual(r.seal.started, true, r.seal.why);
      const rec = await r.done;
      assert.deepStrictEqual(rec, { ok: true, sealed: 1, errors: 0, code: 0 });
      assert.strictEqual(calls.length, 1);
      assert.strictEqual(calls[0].cmd, '/x/node');
      assert.deepStrictEqual(calls[0].args, ['--max-old-space-size=4096', '/x/cheaper.js', 'compact', '--json']);
      assert.strictEqual(calls[0].opts.env.CHEAPER_FROM_HOOK, undefined,
        'compact refuses to run under the Stop-hook flag; a supervised pass is not a hook');
      assert.strictEqual(calls[0].opts.env.CHEAPER_EVENTS_DIR, evDir);
      const st = M.readState(dir);
      assert.strictEqual(st.autoSeal.ok, true);
      assert.strictEqual(st.autoSeal.sealed, 1);
      assert.strictEqual(fs.statSync(M.statePath(dir)).mode & (process.platform === 'win32' ? 0 : 0o777),
        process.platform === 'win32' ? 0 : 0o600);

      const again = M.runDue({ dir, env, now: now + HOUR, logs: [], spawn: fakeSpawn(calls) });
      assert.strictEqual(again.seal.started, false);
      assert.match(again.seal.why, /ran recently/);
      assert.strictEqual(calls.length, 1, 'a second pass inside the day must not spawn');
    });
  });
});

test('a failed or crashed compaction is recorded as failed and retried after six hours, not a day', async () => {
  await withDirAsync(async (dir) => {
    const evDir = path.join(dir, 'events');
    writeFinishedMonth(evDir, finishedYm());
    const env = Object.assign({}, process.env, { CHEAPER_EVENTS_DIR: evDir });
    delete env.CHEAPER_AUTO_COMPACT;
    const now = Date.now();
    await withEnv({ CHEAPER_EVENTS_DIR: evDir }, async () => {
      const bad = M.runDue({ dir, env, now, logs: [], spawn: fakeSpawn([], { code: 1, stdout: '' }) });
      assert.deepStrictEqual(await bad.done, { ok: false, sealed: 0, errors: 0, code: 1 });
      assert.strictEqual(M.readState(dir).autoSeal.ok, false);
      const errs = M.runDue({ dir, env, now: now + 7 * HOUR, logs: [],
        spawn: fakeSpawn([], { code: 0, stdout: '{"sealed":[],"skipped":[],"errors":[{"ym":"x"}]}' }) });
      const rec = await errs.done;
      assert.strictEqual(rec.ok, false, 'exit 0 with a reported error is still not a clean seal');
      assert.strictEqual(rec.errors, 1);
      assert.strictEqual(M.runDue({ dir, env, now: now + 8 * HOUR, logs: [], spawn: fakeSpawn([]) }).seal.started, false,
        'one hour after the second failure is too soon');
      const third = M.runDue({ dir, env, now: now + 14 * HOUR, logs: [], spawn: fakeSpawn([]) });
      assert.strictEqual(third.seal.started, true);
      await third.done;                 // its outcome is written into `dir`; do not outlive the scratch dir
    });
  });
});

test('runDue spawns nothing when the month is still being written, or the off switch is set, and never throws', async () => {
  await withDirAsync(async (dir) => {
    const evDir = path.join(dir, 'events');
    writeFinishedMonth(evDir, new Date().toISOString().slice(0, 7));      // the live month
    const calls = [];
    const env = Object.assign({}, process.env, { CHEAPER_EVENTS_DIR: evDir });
    delete env.CHEAPER_AUTO_COMPACT;
    await withEnv({ CHEAPER_EVENTS_DIR: evDir }, async () => {
      const live = M.runDue({ dir, env, logs: [], spawn: fakeSpawn(calls) });
      assert.strictEqual(live.seal.started, false);
      assert.match(live.seal.why, /no finished month/);
      writeFinishedMonth(evDir, finishedYm());
      const off = M.runDue({ dir, env: Object.assign({}, env, { CHEAPER_AUTO_COMPACT: '0' }), logs: [], spawn: fakeSpawn(calls) });
      assert.strictEqual(off.seal.started, false);
      assert.match(off.seal.why, /switched off/);
      assert.strictEqual(calls.length, 0);
      const boom = M.runDue({ dir, env, logs: [], spawn: () => { throw new Error('spawn exploded'); } });
      assert.strictEqual(boom.seal.started, false, 'a spawn failure must not escape into the supervisor');
      assert.match(boom.seal.why, /could not run/);
    });
  });
});

test('a real pass seals a finished month with the real compactor child, and the plain segment is gone', async () => {
  await withDirAsync(async (dir) => {
    const evDir = path.join(dir, 'events');
    const ym = finishedYm();
    const src = writeFinishedMonth(evDir, ym, 5);
    const env = Object.assign({}, process.env, { CHEAPER_EVENTS_DIR: evDir, CHEAPER_FROM_HOOK: '1' });
    delete env.CHEAPER_AUTO_COMPACT;
    await withEnv({ CHEAPER_EVENTS_DIR: evDir }, async () => {
      const r = M.runDue({ dir, env, logs: [] });
      assert.strictEqual(r.seal.started, true, r.seal.why);
      const rec = await r.done;
      assert.strictEqual(rec.ok, true, JSON.stringify(rec));
      assert.strictEqual(rec.sealed, 1);
      assert.ok(!fs.existsSync(src), 'the verified plain segment must be removed');
      const sealed = fs.readdirSync(evDir).filter((n) => /\.sealed\.jsonl\.gz$/.test(n));
      assert.strictEqual(sealed.length, 1, fs.readdirSync(evDir).join(','));
      const back = events.readAll({ dir: evDir });
      assert.strictEqual(back.rows.length, 5, 'every event is still readable after sealing');
    });
  });
});

test('start(): one pass at a time, and nothing after stop()', async () => {
  await withDirAsync(async (dir) => {
    const evDir = path.join(dir, 'events');
    writeFinishedMonth(evDir, finishedYm());
    const env = Object.assign({}, process.env, { CHEAPER_EVENTS_DIR: evDir });
    delete env.CHEAPER_AUTO_COMPACT;
    await withEnv({ CHEAPER_EVENTS_DIR: evDir }, async () => {
      const calls = [];
      const h = M.start({ dir, env, logs: [], firstDelayMs: 1e9, spawn: fakeSpawn(calls) });
      const first = h.tick();
      assert.ok(first && first.seal.started, 'the first tick runs a pass');
      assert.strictEqual(h.tick(), null, 'a second tick while a pass is running must not start another');
      await first.done;
      await new Promise((r) => setImmediate(r));
      h.stop();
      assert.strictEqual(h.tick(), null, 'nothing runs after stop()');
      assert.strictEqual(calls.length, 1);
    });
  });
});

test('status reports what is sealable and what ran last, from the same decision the pass uses', async () => {
  await withDirAsync(async (dir) => {
    const evDir = path.join(dir, 'events');
    writeFinishedMonth(evDir, finishedYm(), 4);
    const env = Object.assign({}, process.env, { CHEAPER_EVENTS_DIR: evDir });
    delete env.CHEAPER_AUTO_COMPACT;
    await withEnv({ CHEAPER_EVENTS_DIR: evDir }, async () => {
      const before = M.status({ dir, env, logs: [] });
      assert.strictEqual(before.sealableSegments, 1);
      assert.ok(before.sealableBytes > 0);
      assert.strictEqual(before.due, true);
      assert.strictEqual(before.last, null);
      await M.runDue({ dir, env, logs: [], spawn: fakeSpawn([]) }).done;
      const after = M.status({ dir, env, logs: [] });
      assert.strictEqual(after.due, false);
      assert.strictEqual(after.last.ok, true);
    });
  });
});
