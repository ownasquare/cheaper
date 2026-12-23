'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const { spawn, spawnSync } = require('child_process');

const { tmpdir, cleanup } = require('./helpers/tmp');
const procs = require('../src/processes');

const started = [];
test.after(() => {
  for (const pid of started) { try { process.kill(pid, 'SIGKILL'); } catch { /* already gone */ } }
  cleanup();
});

// Windows has no SIGTERM to ignore and ends a process outright; these real-process cases are not run there.
const POSIX = { skip: process.platform === 'win32' && 'needs POSIX signals' };
const IDLE = 'setInterval(() => {}, 1000)';
const alive = (pid) => { try { process.kill(pid, 0); return true; } catch { return false; } };
const pause = (ms) => new Promise((done) => setTimeout(done, ms));
async function gone(pid) {
  for (let i = 0; i < 100 && alive(pid); i++) await pause(20);
  return !alive(pid);
}
const deadPid = () => spawnSync(process.execPath, ['-e', '']).pid;
function idle(script = IDLE) {
  const child = spawn(process.execPath, ['-e', script], { stdio: ['ignore', 'pipe', 'ignore'] });
  started.push(child.pid);
  return child;
}
// A process whose parent has exited: a middle process starts it, prints its pid and leaves.
function orphan() {
  const middle = spawnSync(process.execPath, ['-e', `
    const c = require('child_process').spawn(process.execPath, ['-e', '${IDLE}'], { detached: true, stdio: 'ignore' });
    c.unref(); console.log(c.pid);`], { encoding: 'utf8' });
  const pid = Number(middle.stdout.trim());
  assert.ok(pid > 1, 'the orphan was started');
  started.push(pid);
  return { pid, parent: middle.pid };
}
const rec = (dir, pid) => path.join(dir, 'run', 'processes', `${pid}.json`);
const spy = () => {
  const sent = [];
  return { sent, kill: (pid, sig) => { sent.push([pid, sig]); process.kill(pid, sig); } };
};

test('a record holds every field, with the start time of the system', async () => {
  const dir = tmpdir('proc-');
  const before = Date.now() / 1000;
  const child = idle();
  const r = procs.record('seal', child, { dir });
  assert.deepStrictEqual(Object.keys(r), ['v', 'pid', 'started', 'role', 'parent', 'max_life_s']);
  assert.ok(Math.abs(r.started - before) <= 2, `${r.started} against ${before}`);
  assert.deepStrictEqual([r.role, r.parent, r.max_life_s], ['seal', process.pid, 3600]);
  assert.deepStrictEqual(JSON.parse(fs.readFileSync(rec(dir, child.pid), 'utf8')), r);
  assert.strictEqual(procs.record('engine', child, { dir }).max_life_s, null);
  assert.strictEqual(procs.record('shadow', child, { dir }).max_life_s, 3600);
  assert.strictEqual(procs.list({ dir })[0].state, 'alive');
  assert.throws(() => procs.record('other', child, { dir }));
  child.kill('SIGKILL');
});

test('an orphan is ended and its record removed; a child with a living parent is left', POSIX, async () => {
  const dir = tmpdir('proc-');
  const lost = orphan();
  const kept = idle();
  procs.record('engine', lost, { dir, parent: lost.parent });
  procs.record('engine', kept, { dir });
  const result = await procs.reap({ dir, graceMs: 300 });
  assert.deepStrictEqual(result, { ended: [lost.pid], dropped: [] });
  assert.ok(await gone(lost.pid));
  assert.ok(alive(kept.pid));
  assert.ok(!fs.existsSync(rec(dir, lost.pid)));
  assert.ok(fs.existsSync(rec(dir, kept.pid)));
  kept.kill('SIGKILL');
});

test('a process past its time is ended, with SIGKILL when SIGTERM is ignored', POSIX, async () => {
  const dir = tmpdir('proc-');
  const child = idle(`process.on('SIGTERM', () => {}); console.log('ready'); ${IDLE}`);
  await new Promise((done) => child.stdout.once('data', done));
  procs.record('shadow', child, { dir });
  const s = spy();
  const result = await procs.reap({ dir, now: Date.now() + 3600_000, graceMs: 200, kill: s.kill });
  assert.deepStrictEqual(result.ended, [child.pid]);
  assert.deepStrictEqual(s.sent, [[child.pid, 'SIGTERM'], [child.pid, 'SIGKILL']]);
  assert.ok(await gone(child.pid));
});

test('a pid that now belongs to something else is not signalled and its record is removed', POSIX, async () => {
  const dir = tmpdir('proc-');
  const other = idle();
  const r = procs.record('engine', other, { dir, parent: deadPid() });
  fs.writeFileSync(rec(dir, other.pid), JSON.stringify({ ...r, started: r.started - 100 }));
  const s = spy();
  const result = await procs.reap({ dir, graceMs: 50, kill: s.kill });
  assert.deepStrictEqual(s.sent, []);
  assert.deepStrictEqual(result, { ended: [], dropped: [other.pid] });
  assert.ok(alive(other.pid));
  assert.ok(!fs.existsSync(rec(dir, other.pid)));
  other.kill('SIGKILL');
});

test('a pid that changes hands during the wait is not killed', async () => {
  const dir = tmpdir('proc-');
  const sent = [];
  let start = 1000;
  procs.record('engine', { pid: 4242 }, { dir, parent: 4141, startTime: () => 1000 });
  await procs.reap({ dir, alive: (pid) => pid === 4242, startTime: () => start,
    kill: (pid, sig) => sent.push([pid, sig]), sleep: async () => { start = 5000; } });
  assert.deepStrictEqual(sent, [[4242, 'SIGTERM']]);
});

test('a process without a record, without a readable start, or a front door is left alone', POSIX, async () => {
  const dir = tmpdir('proc-');
  const unknown = orphan();
  const unread = orphan();
  const front = orphan();
  procs.record('engine', unread, { dir, parent: unread.parent, startTime: () => null });
  procs.record('front-door', front, { dir, parent: front.parent });
  fs.writeFileSync(rec(dir, unknown.pid + 1_000_000), 'not json');
  const s = spy();
  const result = await procs.reap({ dir, graceMs: 50, kill: s.kill });
  assert.deepStrictEqual(s.sent, []);
  assert.deepStrictEqual(result, { ended: [], dropped: [unknown.pid + 1_000_000] });
  for (const p of [unknown, unread, front]) assert.ok(alive(p.pid));
});

test('no pid below 2 and not this process is ever signalled', async () => {
  const dir = tmpdir('proc-');
  const fake = { alive: (pid) => pid !== 9, startTime: () => 1000, sleep: async () => {} };
  const sent = [];
  for (const pid of [1, process.pid]) procs.record('engine', { pid }, { dir, parent: 9, startTime: () => 1000 });
  await procs.reap({ dir, ...fake, kill: (pid) => sent.push(pid) });
  assert.deepStrictEqual(sent, []);
});

test('room() is false with more processes alive than proc_count.warn', () => {
  const dir = tmpdir('proc-');
  const fake = { dir, alive: (pid) => pid < 200, startTime: () => 1000 };
  assert.strictEqual(procs.room(fake), true);
  for (let pid = 101; pid <= 104; pid++) procs.record('engine', { pid }, fake);
  procs.record('engine', { pid: 201 }, fake); // dead, so it does not count
  assert.strictEqual(procs.room(fake), true);
  procs.record('engine', { pid: 105 }, fake);
  assert.strictEqual(procs.room(fake), false);
  // A limit that does not act refuses nothing.
  assert.strictEqual(procs.room({ ...fake, limitsFile: path.join(dir, 'no-limits.json') }), true);
});

test('each system is asked for a start time and nothing else', () => {
  const calls = [];
  const exec = (out) => (file, args, opts) => { calls.push([file, args, opts.env]); return out; };
  assert.strictEqual(procs.startTime(7, { platform: 'darwin', exec: exec('Wed Dec  2 03:04:05 2026\n') }),
    Date.UTC(2026, 11, 2, 3, 4, 5) / 1000);
  assert.deepStrictEqual(calls.pop(), ['/bin/ps', ['-o', 'lstart=', '-p', '7'], { TZ: 'UTC', LC_ALL: 'C' }]);
  assert.strictEqual(procs.startTime(7, { platform: 'darwin', exec: exec('') }), null);
  calls.pop();

  assert.strictEqual(procs.startTime(7, { platform: 'win32', exec: exec('2026-12-02T03:04:05.1234567Z\r\n') }),
    Date.UTC(2026, 11, 2, 3, 4, 5) / 1000);
  assert.strictEqual(calls.pop()[1][3], "(Get-Process -Id 7).StartTime.ToUniversalTime().ToString('o')");

  const read = [];
  const readFile = (file) => {
    read.push(file);
    if (file === '/proc/stat') return 'cpu 1 2 3\nbtime 1700000000\n';
    return `7 (a) b) S ${Array(18).fill(0).join(' ')} 12345 0 0\n`;
  };
  assert.strictEqual(procs.startTime(7, { platform: 'linux', readFile }), 1700000123);
  assert.deepStrictEqual(read, ['/proc/7/stat', '/proc/stat']);
  assert.strictEqual(procs.startTime(7, { platform: 'linux', readFile: () => { throw new Error('gone'); } }), null);
  assert.strictEqual(procs.startTime(-7, { platform: 'darwin', exec: exec('x') }), null);
  assert.strictEqual(calls.length, 0);
});
