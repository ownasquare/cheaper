'use strict';
// run/runtime.json: what the front door is doing now (spec 002, data-model.md "RuntimeState"). The front door writes
// it; the command line tool and hooks read it.
//
// Only the fields of the data model are written, so nothing else can reach the disk. Addresses lose their query,
// fragment and login, and last_error is a code, never a message.
const fs = require('fs');
const path = require('path');
const P = require('./paths');

const STALE_MS = 30_000;
const ENGINE_STATES = ['stopped', 'starting', 'up', 'unhealthy', 'held'];
const COUNTS = ['requests', 'straight', 'taken_back', 'unprotected', 'provider_unreachable'];

const isObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v);
const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const match = (re) => (v) => (typeof v === 'string' && re.test(v) ? v : null);
const label = match(/^[A-Za-z0-9._+-]{1,80}$/);
const code = match(/^[A-Za-z][A-Za-z0-9_]{0,63}$/);

function address(v) {
  if (typeof v !== 'string') return null;
  let u;
  try { u = new URL(v); } catch { return null; }
  if (u.protocol !== 'http:' && u.protocol !== 'https:') return null;
  return u.origin + (u.pathname === '/' ? '' : u.pathname);
}

const pick = (src, spec) => {
  const from = isObject(src) ? src : {};
  const out = {};
  for (const [key, fn] of Object.entries(spec)) out[key] = fn(from[key]);
  return out;
};

function normalise(raw) {
  const s = isObject(raw) ? raw : {};
  const engine = pick(s.engine, { state: (v) => (ENGINE_STATES.includes(v) ? v : 'stopped'), pid: num, port: num,
    code_sha: label, restarts_10m: num,
    last_exit: (v) => (isObject(v) ? pick(v, { code: num, signal: code, at: num }) : null) });
  const up = isObject(s.upstreams) ? s.upstreams : {};
  const providers = {};
  for (const [name, url] of Object.entries(isObject(up.providers) ? up.providers : {})) {
    const clean = address(url);
    if (label(name) && clean) providers[name] = clean;
  }
  return {
    front_door: pick(s.front_door, { pid: num, port: num, started_at: num, build: label }),
    engine,
    engine_old: isObject(s.engine_old) ? pick(s.engine_old, { pid: num, port: num, since: num }) : null,
    // An engine that is not up sends everything straight through, which is level 3.
    level: engine.state !== 'up' ? 3 : [0, 1, 2, 3].includes(s.level) ? s.level : 0,
    counts: pick(s.counts, Object.fromEntries(COUNTS.map((k) => [k, (v) => num(v) || 0]))),
    places: isObject(s.places) ? pick(s.places, { total: num, free: num, waiting: num }) : null,
    upstreams: { anthropic: address(up.anthropic), openai: address(up.openai), providers },
    provider_ok: s.provider_ok !== false,
    last_error: s.last_error === null || s.last_error === undefined ? null : code(s.last_error) || 'error',
  };
}

function file(dir) { return path.join(dir || P.CHEAPER_DIR, 'run', 'runtime.json'); }

// Temp file and rename, so a reader sees the old file or the new one. Returns false instead of throwing: the front
// door must go on serving when the disk will not take the file.
function write(state, { dir, now = Date.now() } = {}) {
  const target = file(dir);
  const tmp = `${target}.${process.pid}.tmp`;
  try {
    fs.mkdirSync(path.dirname(target), { recursive: true, mode: 0o700 });
    fs.writeFileSync(tmp, JSON.stringify({ v: 1, updated_at: now, ...normalise(state) }) + '\n', { mode: 0o600 });
    fs.renameSync(tmp, target);
    return true;
  } catch {
    try { fs.unlinkSync(tmp); } catch { /* it was never made */ }
    return false;
  }
}

// { status: 'missing' | 'broken' | 'stale' | 'ok', state, age_ms }. 'stale' means the front door is not running;
// its last state is still given. A file from more than 30 s in the future (the clock was set back) is stale too.
function read({ dir, now = Date.now() } = {}) {
  const none = (status) => ({ status, state: null, age_ms: null });
  let text;
  try { text = fs.readFileSync(file(dir), 'utf8'); } catch (e) { return none(e.code === 'ENOENT' ? 'missing' : 'broken'); }
  let doc;
  try { doc = JSON.parse(text); } catch { return none('broken'); }
  if (!isObject(doc) || doc.v !== 1 || num(doc.updated_at) === null
      || !isObject(doc.front_door) || !isObject(doc.engine)) return none('broken');
  const age = now - doc.updated_at;
  return { status: Math.abs(age) > STALE_MS ? 'stale' : 'ok',
    state: { v: 1, updated_at: doc.updated_at, ...normalise(doc) }, age_ms: Math.max(0, age) };
}

module.exports = { write, read, file, STALE_MS };
