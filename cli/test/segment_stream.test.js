'use strict';
// Readiness gap G01: a segment is READ and SEALED in bounded pieces, never as one string.
//
// V8 refuses a string past 536,870,888 characters. `readSegment` used to decode the whole file
// with one `toString` and `sealTo` used to join the whole month into one string, so a segment
// past that size threw from outside every try block in every reader AND in `compact`, the one
// tool that shrinks the file. A real 537 MB file is not something a unit test should build, so
// these tests cap what ONE decode or ONE gzip call may be handed (a stand-in for the ceiling at
// a size the suite can reach). The old code decodes the entire file in one call, so it trips the
// cap on the first read; the streaming code only ever decodes one line.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const zlib = require('zlib');

const events = require('../src/peek/events');
const forget = require('../src/forget');

function ev(i, over) {
  return Object.assign({
    v: 1, id: 'rid:req_' + i, rev: 1, w: 'cli', inst: 'aaaaaaaa',
    ts: Date.UTC(2026, 0, 5, 12, 0, 0) + i, tzo: 0, pday: '2026-01-05',
    prov: 'transcript', usrc: 'body', conf: 'estimated',
    harness: 'claude-code', sessions: ['s1'], sess: 's1', sub: true,
    served: 'claude-haiku-4-5', req: null, base: 'claude-opus-5',
    bsrc: 'tx_session_ceiling', elig: true, ctier: 'haiku', cver: 3, reason: '',
    in: 1000 + i, out: 1000, cr: 0, c5: 0, c1: 0, cu: 0,
    speed: null, svc: 'standard', status: 200,
  }, over || {});
}

function withDir(fn) {
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-segstream-'));
  try { return fn(d); } finally { fs.rmSync(d, { recursive: true, force: true }); }
}

function withEnv(name, value, fn) {
  const prev = process.env[name];
  process.env[name] = String(value);
  try { return fn(); } finally {
    if (prev === undefined) delete process.env[name]; else process.env[name] = prev;
  }
}

// Make any single utf8 decode longer than `limit` bytes throw, as V8 does past its cap.
function withDecodeCap(limit, fn) {
  const real = Buffer.prototype.toString;
  Buffer.prototype.toString = function (enc, s, e) {
    const span = (e === undefined ? this.length : e) - (s || 0);
    if (span > limit) {
      const err = new RangeError('Cannot create a string longer than the cap (test stand-in)');
      err.code = 'ERR_STRING_TOO_LONG';
      throw err;
    }
    return real.call(this, enc, s, e);
  };
  try { return fn(); } finally { Buffer.prototype.toString = real; }
}

function readAllRows(file, opts) {
  const rows = [];
  const stats = events.readSegment(file, (o) => rows.push(o), opts);
  return { rows, stats };
}

test('a plain segment far past the decode cap is read, one line at a time', () => {
  withDir((dir) => {
    const file = path.join(dir, '2026-01.aaaaaaaa.cli.jsonl');
    const n = 3000;
    fs.writeFileSync(file, Array.from({ length: n }, (_, i) => JSON.stringify(ev(i))).join('\n') + '\n');
    assert.ok(fs.statSync(file).size > 1024 * 1024, 'the fixture must exceed the 64 KiB cap by a wide margin');
    let out;
    withDecodeCap(64 * 1024, () => { out = readAllRows(file); });
    assert.strictEqual(out.stats.rows, n);
    assert.strictEqual(out.stats.bad, 0);
    assert.strictEqual(out.stats.partialTail, 0);
    assert.strictEqual(out.stats.bytes, fs.statSync(file).size);
    assert.strictEqual(out.rows[n - 1].id, 'rid:req_' + (n - 1));
  });
});

test('a sealed .gz far past the decode cap is read, one line at a time', () => {
  withDir((dir) => {
    const file = path.join(dir, '2026-01.aaaaaaaa.sealed.jsonl.gz');
    const n = 3000;
    const text = Array.from({ length: n }, (_, i) => JSON.stringify(ev(i))).join('\n') + '\n';
    fs.writeFileSync(file, zlib.gzipSync(Buffer.from(text, 'utf8')));
    let out;
    withDecodeCap(64 * 1024, () => { out = readAllRows(file); });
    assert.strictEqual(out.stats.rows, n);
    assert.strictEqual(out.stats.corrupt, 0);
    assert.strictEqual(out.stats.bytes, Buffer.byteLength(text));
  });
});

// A file that exercises every branch of the line handler: multi-byte characters (so a chunk
// boundary can land inside a code point), a blank line, whitespace, two unparseable lines, a
// newer-schema row, a CRLF row and a torn tail.
function awkwardFile() {
  const a = JSON.stringify(ev(1, { id: 'rid:é日本🙂', reason: 'naïve — 日本語 🙂🙂' }));
  const b = JSON.stringify(ev(2, { id: 'rid:crlf' }));
  const lines = [a, '', 'not json', '{broken', JSON.stringify(ev(3, { v: 2 })), b + '\r', '   ',
    JSON.stringify(ev(4, { id: 'rid:last' }))];
  return lines.join('\n') + '\n' + '{"v":1,"id":"torn"';
}

test('the result does not depend on where the chunk boundaries fall', () => {
  withDir((dir) => {
    const file = path.join(dir, '2026-01.aaaaaaaa.cli.jsonl');
    const body = awkwardFile();
    fs.writeFileSync(file, body);
    // Derived by hand from awkwardFile(): three good rows (the 日本 row, the CRLF row, the last),
    // two unparseable lines, one row from a newer schema, one torn tail.
    const expectIds = ['rid:é日本🙂', 'rid:crlf', 'rid:last'];
    for (const size of [1, 2, 3, 5, 7, 64, 4096, 4 * 1024 * 1024]) {
      const out = withEnv('CHEAPER_SEGMENT_CHUNK_BYTES', size, () => readAllRows(file));
      assert.deepStrictEqual(out.rows.map((r) => r.id), expectIds, 'chunk ' + size);
      assert.strictEqual(out.stats.bad, 2, 'chunk ' + size);
      assert.strictEqual(out.stats.futureSchema, 1, 'chunk ' + size);
      assert.strictEqual(out.stats.partialTail, 1, 'chunk ' + size);
      assert.strictEqual(out.stats.rows, 3, 'chunk ' + size);
      assert.strictEqual(out.stats.bytes, Buffer.byteLength(body), 'chunk ' + size);
      assert.strictEqual(out.rows[0].reason, 'naïve — 日本語 🙂🙂', 'a code point was cut at a boundary (chunk ' + size + ')');
    }
  });
});

test('an over-long line is one bad line, and the rows after it are still read', () => {
  withDir((dir) => {
    const file = path.join(dir, '2026-01.aaaaaaaa.cli.jsonl');
    const fd = fs.openSync(file, 'w');
    try {
      fs.writeSync(fd, JSON.stringify(ev(1)) + '\n');
      const junk = Buffer.alloc(1024 * 1024, 0x78);
      for (let i = 0; i < 17; i++) fs.writeSync(fd, junk);          // 17 MiB with no newline
      fs.writeSync(fd, '\n' + JSON.stringify(ev(2)) + '\n');
    } finally { fs.closeSync(fd); }
    const out = withEnv('CHEAPER_SEGMENT_CHUNK_BYTES', 1024 * 1024, () => readAllRows(file));
    assert.deepStrictEqual(out.rows.map((r) => r.id), ['rid:req_1', 'rid:req_2']);
    assert.strictEqual(out.stats.bad, 1);
    assert.strictEqual(out.stats.partialTail, 0);
  });
});

test('a read that fails part-way is labelled unreadable, not returned as a short month', () => {
  withDir((dir) => {
    const file = path.join(dir, '2026-01.aaaaaaaa.cli.jsonl');
    fs.writeFileSync(file, Array.from({ length: 50 }, (_, i) => JSON.stringify(ev(i))).join('\n') + '\n');
    const realRead = fs.readSync;
    let calls = 0;
    fs.readSync = function (...a) {
      calls += 1;
      if (calls === 2) { const e = new Error('EIO: i/o error'); e.code = 'EIO'; throw e; }
      return realRead.apply(fs, a);
    };
    let out;
    try { out = withEnv('CHEAPER_SEGMENT_CHUNK_BYTES', 500, () => readAllRows(file)); }
    finally { fs.readSync = realRead; }
    assert.strictEqual(out.stats.unreadable, 1, 'a half-read month must never look like a complete one');
    assert.ok(out.stats.rows < 50, 'the fixture must actually stop part-way');
  });
});

test('gzipChunks: one member per chunk, an empty month still yields one, all inflate to the same text', () => {
  const rows = Array.from({ length: 40 }, (_, i) => ev(i));
  const text = rows.map((r) => JSON.stringify(r)).join('\n') + '\n';
  const members = forget.gzipChunks(rows, 2000);
  assert.ok(members.length >= 5, 'expected several members, got ' + members.length);
  assert.strictEqual(zlib.gunzipSync(Buffer.concat(members)).toString('utf8'), text);
  const empty = forget.gzipChunks([], 2000);
  assert.strictEqual(empty.length, 1);
  assert.strictEqual(zlib.gunzipSync(empty[0]).toString('utf8'), '\n');
});

test('compact seals a month in bounded gzip calls, and every reader sees the same events', () => {
  withDir((dir) => {
    const now = new Date();
    const ym = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 2, 1)).toISOString().slice(0, 7);
    const inst = events.installId();
    const rows = Array.from({ length: 120 }, (_, i) => ev(i, { id: 'rid:m' + i }));
    const src = path.join(dir, `${ym}.${inst}.cli.jsonl`);
    fs.writeFileSync(src, rows.map((r) => JSON.stringify(r)).join('\n') + '\n');

    const realGzip = zlib.gzipSync;
    const sizes = [];
    zlib.gzipSync = (buf, o) => {
      sizes.push(buf.length);
      if (buf.length > 8000) throw new RangeError('input past the cap (test stand-in)');
      return realGzip(buf, o);
    };
    const prevDir = process.env.CHEAPER_EVENTS_DIR;
    const prevHook = process.env.CHEAPER_FROM_HOOK;
    process.env.CHEAPER_EVENTS_DIR = dir;
    delete process.env.CHEAPER_FROM_HOOK;
    const lines = [];
    const realLog = console.log;
    console.log = (...a) => lines.push(a.join(' '));
    try { withEnv('CHEAPER_SEAL_CHUNK_BYTES', 4000, () => forget.compact(['--json'])); }
    finally {
      console.log = realLog; zlib.gzipSync = realGzip;
      if (prevDir === undefined) delete process.env.CHEAPER_EVENTS_DIR; else process.env.CHEAPER_EVENTS_DIR = prevDir;
      if (prevHook !== undefined) process.env.CHEAPER_FROM_HOOK = prevHook;
    }
    const json = JSON.parse(lines.join('\n'));
    assert.strictEqual(json.errors.length, 0, JSON.stringify(json));
    assert.strictEqual(json.sealed.length, 1, JSON.stringify(json));
    assert.strictEqual(json.sealed[0].events, 120);
    assert.ok(sizes.length >= 3, 'the month was sealed in one gzip call: ' + JSON.stringify(sizes));
    assert.ok(!fs.existsSync(src), 'the verified source must be gone');
    const sealed = path.join(dir, `${ym}.${inst}.sealed.jsonl.gz`);
    const back = readAllRows(sealed);
    assert.strictEqual(back.stats.rows, 120);
    assert.deepStrictEqual(back.rows.map((r) => r.id), rows.map((r) => r.id));
  });
});
