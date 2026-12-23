'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const { tmpdir, cleanup } = require('./helpers/tmp');
const rs = require('../src/runtime_state');

test.after(cleanup);

const NOW = 1_800_000_000_000;
const full = () => ({
  front_door: { pid: 10, port: 8788, started_at: NOW - 5000, build: '0.4.2+abc' },
  engine: { state: 'up', pid: 11, port: 50111, code_sha: 'deadbeef', restarts_10m: 1,
    last_exit: { code: 1, signal: null, at: NOW - 9000 } },
  engine_old: { pid: 9, port: 50100, since: NOW - 100 },
  level: 2,
  counts: { requests: 5, straight: 1, taken_back: 0, unprotected: 0, provider_unreachable: 0 },
  places: { total: 100, free: 90, waiting: 0 },
  upstreams: { anthropic: 'https://api.anthropic.com', openai: 'https://api.openai.com', providers: { x: 'https://x.example/v1' } },
  provider_ok: true,
  last_error: null,
});

test('every field of RuntimeState is written and read back', () => {
  const dir = tmpdir('rs-');
  assert.strictEqual(rs.write(full(), { dir, now: NOW }), true);
  const got = rs.read({ dir, now: NOW + 1000 });
  assert.strictEqual(got.status, 'ok');
  assert.strictEqual(got.age_ms, 1000);
  assert.deepStrictEqual(got.state, { v: 1, updated_at: NOW, ...full() });
  const file = path.join(dir, 'run', 'runtime.json');
  if (process.platform !== 'win32') assert.strictEqual(fs.statSync(file).mode & 0o777, 0o600);
  assert.deepStrictEqual(fs.readdirSync(path.join(dir, 'run')), ['runtime.json']);
});

test('the level is 3 whenever the engine is not up', () => {
  for (const state of ['stopped', 'starting', 'unhealthy', 'held', 'nonsense']) {
    const dir = tmpdir('rs-');
    const s = full();
    s.engine.state = state;
    s.level = 0;
    rs.write(s, { dir, now: NOW });
    assert.strictEqual(rs.read({ dir, now: NOW }).state.level, 3, state);
  }
});

test('an address query, a login, and anything outside the fields are never stored', () => {
  const dir = tmpdir('rs-');
  const s = full();
  s.upstreams.anthropic = 'https://user:hunter2@api.anthropic.com/base?api_key=SECRET1#SECRET2';
  s.upstreams.openai = 'not an address?k=SECRET3';
  s.upstreams.providers = { q: 'https://q.example/v1?token=SECRET4', 'bad name?SECRET5': 'https://ok.example' };
  s.last_error = 'request to https://api.anthropic.com/v1?key=SECRET6 failed';
  s.authorization = 'SECRET7';
  s.engine.prompt = 'SECRET8';
  s.front_door.build = 'x?SECRET9';
  rs.write(s, { dir, now: NOW });
  const text = fs.readFileSync(path.join(dir, 'run', 'runtime.json'), 'utf8');
  assert.ok(!/SECRET|hunter2|\?/.test(text), text);
  const got = rs.read({ dir, now: NOW }).state;
  assert.strictEqual(got.upstreams.anthropic, 'https://api.anthropic.com/base');
  assert.strictEqual(got.upstreams.openai, null);
  assert.deepStrictEqual(got.upstreams.providers, { q: 'https://q.example/v1' });
  assert.strictEqual(got.last_error, 'error');
  s.last_error = 'ECONNREFUSED';
  rs.write(s, { dir, now: NOW });
  assert.strictEqual(rs.read({ dir, now: NOW }).state.last_error, 'ECONNREFUSED');
});

test('a half-written file is never seen', (t) => {
  const dir = tmpdir('rs-');
  rs.write(full(), { dir, now: NOW });
  const file = path.join(dir, 'run', 'runtime.json');
  const realWrite = fs.writeFileSync;
  // The writer dies half way through: only part of the text reaches the disk.
  const spy = t.mock.method(fs, 'writeFileSync', (target, data, opts) => {
    assert.notStrictEqual(target, file, 'the file that is read must not be written in place');
    realWrite(target, String(data).slice(0, 20), opts);
    throw Object.assign(new Error('disk full'), { code: 'ENOSPC' });
  });
  assert.strictEqual(rs.write(full(), { dir, now: NOW + 1000 }), false);
  spy.mock.restore();
  const got = rs.read({ dir, now: NOW + 1000 });
  assert.strictEqual(got.status, 'ok');
  assert.strictEqual(got.state.updated_at, NOW);
  assert.deepStrictEqual(fs.readdirSync(path.join(dir, 'run')), ['runtime.json']);
});

test('the reader says missing, broken, stale or ok', () => {
  const dir = tmpdir('rs-');
  assert.deepStrictEqual(rs.read({ dir, now: NOW }), { status: 'missing', state: null, age_ms: null });
  fs.mkdirSync(path.join(dir, 'run'));
  const file = path.join(dir, 'run', 'runtime.json');
  for (const text of ['', '{"v":1,"updated_at":', '[]', 'null', '{"v":2,"updated_at":1}', '{"v":1}',
    JSON.stringify({ v: 1, updated_at: NOW })]) {
    fs.writeFileSync(file, text);
    assert.deepStrictEqual(rs.read({ dir, now: NOW }), { status: 'broken', state: null, age_ms: null }, text);
  }
  rs.write(full(), { dir, now: NOW });
  assert.strictEqual(rs.read({ dir, now: NOW + 30_000 }).status, 'ok');
  const stale = rs.read({ dir, now: NOW + 30_001 });
  assert.strictEqual(stale.status, 'stale');
  assert.strictEqual(stale.state.front_door.pid, 10);
  // A clock set back must not make a dead front door look alive, and no age is negative.
  const back = rs.read({ dir, now: NOW - 3_600_000 });
  assert.deepStrictEqual([back.status, back.age_ms], ['stale', 0]);
});
