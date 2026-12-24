'use strict';
// The referral upsell gate: it prints only for a free-tier user, only on a real lifetime
// saving of at least $1, at most once per 30 days, and never when the tagline is empty.
// It is append-only copy: the savings sentence is byte-identical with or without it.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const net = require('net');

const SANDBOX = fs.mkdtempSync(path.join(os.tmpdir(), 'tagline-ref-home-'));
process.env.HOME = SANDBOX;
process.env.USERPROFILE = SANDBOX;
const TAG = path.join(__dirname, '..', 'src', 'peek', 'tagline.js');
const MODS = ['fsutil', 'adapters', 'scan', 'ledger', 'tagline'];

function freshTagline() {
  for (const m of MODS) delete require.cache[require.resolve('../src/peek/' + m)];
  return require(TAG);
}

function freePort() {
  return new Promise((resolve) => {
    const s = net.createServer();
    s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)); });
  });
}

// Runs the real emitter against an isolated ~/.cheaper, with no gateway and an empty
// transcript, so the only line produced is the lifetime sentence (+ any referral segment).
async function emit({ tier, lifetimeUsd, referral, withLedger = true }) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tagline-ref-'));
  const cheaper = path.join(dir, '.cheaper');
  fs.mkdirSync(cheaper, { recursive: true });
  const empty = path.join(dir, 'empty.jsonl');
  fs.writeFileSync(empty, '');
  if (tier !== undefined) fs.writeFileSync(path.join(cheaper, 'config.json'), JSON.stringify({ tier }));
  if (referral) fs.writeFileSync(path.join(cheaper, 'referral'), JSON.stringify(referral));
  if (withLedger && lifetimeUsd !== undefined) {
    fs.writeFileSync(path.join(dir, 'lifetime.json'), JSON.stringify({ version: 2,
      chats: { seed: { usd: lifetimeUsd, tokens: 1e6, exact: true, at: new Date().toISOString() } } }));
  }
  const keys = ['CHEAPER_PEEK_HOME', 'CHEAPER_LEDGER_FILE', 'CHEAPER_PORT', 'CHEAPER_TOKEN_FILE',
                'CHEAPER_DASHBOARD_URL', 'CHEAPER_QUIET'];
  const prev = {}; for (const k of keys) prev[k] = process.env[k];
  process.env.CHEAPER_PEEK_HOME = dir;
  process.env.CHEAPER_LEDGER_FILE = path.join(dir, 'lifetime.json');
  process.env.CHEAPER_PORT = String(await freePort());
  process.env.CHEAPER_TOKEN_FILE = path.join(dir, 'no-such.token');
  delete process.env.CHEAPER_DASHBOARD_URL;
  delete process.env.CHEAPER_QUIET;
  const out = []; const oLog = console.log;
  console.log = (s) => out.push(String(s));
  try {
    await freshTagline().run({ transcript: empty, json: true });
    const got = JSON.parse(out[out.length - 1]);
    return { full: got.full, cheaperDir: cheaper };
  } finally {
    console.log = oLog;
    for (const k of keys) { if (prev[k] === undefined) delete process.env[k]; else process.env[k] = prev[k]; }
    fs.rmSync(dir, { recursive: true, force: true });
  }
}

const SEG = /· Share Cheaper, unlock a paid-plan feature — cheaper\.app\/r\/([a-z0-9]{6})$/;

test('free tier, lifetime >= $1: the referral line prints with a six-character code', async () => {
  const r = await emit({ tier: 'free', lifetimeUsd: 5 });
  assert.match(r.full, SEG, r.full);
  assert.match(r.full, /^Cheaper\.app \(https:\/\/cheaper\.app\/love\) lifetime savings: /);
});

test('the savings sentence is byte-identical with and without the referral segment', async () => {
  const paid = await emit({ tier: 'paid', lifetimeUsd: 5 });
  const free = await emit({ tier: 'free', lifetimeUsd: 5 });
  const stem = free.full.replace(SEG, '').replace(/\s+$/, '');
  assert.equal(stem, paid.full.replace(/\s+$/, ''), 'the savings claim must not change');
});

test('paid tier: no referral line', async () => {
  const r = await emit({ tier: 'paid', lifetimeUsd: 5 });
  assert.ok(!/Share Cheaper/.test(r.full), r.full);
});

test('no recorded tier fails closed: no referral line', async () => {
  const r = await emit({ tier: undefined, lifetimeUsd: 5 });
  assert.ok(!/Share Cheaper/.test(r.full), r.full);
});

test('below $1 lifetime: no referral line', async () => {
  const r = await emit({ tier: 'free', lifetimeUsd: 0.5 });
  assert.ok(!/Share Cheaper/.test(r.full), r.full);
});

test('no savings at all (honest nothing): nothing prints, so no referral line', async () => {
  const r = await emit({ tier: 'free', withLedger: false });
  assert.equal(r.full, '');
});

test('shown within 30 days: suppressed', async () => {
  const recent = new Date(Date.now() - 2 * 24 * 60 * 60 * 1000).toISOString();
  const r = await emit({ tier: 'free', lifetimeUsd: 5, referral: { code: 'abc123', shown_at: recent } });
  assert.ok(!/Share Cheaper/.test(r.full), r.full);
});

test('shown more than 30 days ago: prints again with the SAME persisted code', async () => {
  const old = new Date(Date.now() - 40 * 24 * 60 * 60 * 1000).toISOString();
  const r = await emit({ tier: 'free', lifetimeUsd: 5, referral: { code: 'abc123', shown_at: old } });
  assert.match(r.full, /cheaper\.app\/r\/abc123$/, r.full);
});

test('the code is created once, persisted with owner-only mode, and reused', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'tagline-ref-persist-'));
  fs.mkdirSync(path.join(dir, '.cheaper'), { recursive: true });
  fs.writeFileSync(path.join(dir, '.cheaper', 'config.json'), JSON.stringify({ tier: 'free' }));
  fs.writeFileSync(path.join(dir, 'lifetime.json'), JSON.stringify({ version: 2,
    chats: { s: { usd: 5, tokens: 1e6, exact: true, at: new Date().toISOString() } } }));
  const keys = ['CHEAPER_PEEK_HOME', 'CHEAPER_LEDGER_FILE', 'CHEAPER_PORT', 'CHEAPER_TOKEN_FILE'];
  const prev = {}; for (const k of keys) prev[k] = process.env[k];
  process.env.CHEAPER_PEEK_HOME = dir;
  process.env.CHEAPER_LEDGER_FILE = path.join(dir, 'lifetime.json');
  process.env.CHEAPER_PORT = String(await freePort());
  process.env.CHEAPER_TOKEN_FILE = path.join(dir, 'no-such.token');
  const empty = path.join(dir, 'empty.jsonl'); fs.writeFileSync(empty, '');
  const out = []; const oLog = console.log; console.log = (s) => out.push(String(s));
  try {
    const first = JSON.parse((await (freshTagline().run({ transcript: empty, json: true })), out.pop())).full;
    // Clear the cooldown so the second run prints again and can be compared.
    const st = JSON.parse(fs.readFileSync(path.join(dir, '.cheaper', 'referral'), 'utf8'));
    fs.writeFileSync(path.join(dir, '.cheaper', 'referral'), JSON.stringify({ code: st.code, shown_at: null }));
    const second = JSON.parse((await (freshTagline().run({ transcript: empty, json: true })), out.pop())).full;
    const code1 = first.match(SEG)[1]; const code2 = second.match(SEG)[1];
    assert.equal(code1, code2, 'the code must not change between runs');
    assert.equal(fs.statSync(path.join(dir, '.cheaper', 'referral')).mode & 0o777, 0o600);
  } finally {
    console.log = oLog;
    for (const k of keys) { if (prev[k] === undefined) delete process.env[k]; else process.env[k] = prev[k]; }
    fs.rmSync(dir, { recursive: true, force: true });
  }
});
