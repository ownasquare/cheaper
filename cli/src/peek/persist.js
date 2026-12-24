'use strict';
// What a peek report may carry onto disk (readiness gap G07, second half).
//
// `scan()` returns example rows with `text`, a 90-character snippet of the user's own prompt. The
// terminal view (`cheaper peek`) and the desktop window print it from that live, in-memory report and
// that is fine. But ~/.cheaper/peek.json is a copy of the same report left on disk for the gateway's
// /peek route, and nothing reads the snippets from it: the dashboard shows an example's route, saving,
// source and reason only. Product copy says Cheaper "classifies prompt text only", so the file was the
// one place that kept prompt text after the classification had been done.
//
// This module is the single gate between a report and the file:
//
//   forDisk(report)      a copy of the report with every prompt-bearing key removed, at any depth.
//   writeReport(f, rep)  forDisk + an atomic 0600 write (a reader never sees half a file).
//   scrubFile(f)         the clean-up for a file an older build wrote: strip it in place, or delete
//                        it when it cannot be parsed (it is a regenerable cache, and unparseable
//                        means "cannot prove it holds no prompt text").
//   countFile(f)         how many prompt-bearing values a file holds, for `cheaper doctor`.
//
// The key list is deliberately the same one emit.js refuses to send to analytics (`text`, `prompt`,
// `snippet`): a name that is forbidden on the wire is forbidden on disk. Removal is by key name at any
// depth so a field added to the report later cannot reintroduce the snippet under a nested object.
// The canary test (cli/test/peek_no_prompt_on_disk.test.js) is the backstop for a differently named one.

const fs = require('fs');
const path = require('path');

const PROMPT_KEYS = ['text', 'prompt', 'snippet'];
const BUSY_MS = 60 * 1000;           // a corrupt file this fresh may be a writer mid-way: leave it
const MAX_BYTES = 64 * 1024 * 1024;  // a peek report is a few KB; refuse to parse anything absurd

function isObj(v) { return v !== null && typeof v === 'object'; }

// Returns { value, removed }: a structural copy without PROMPT_KEYS, and how many values were dropped.
// Never mutates its input (the live report is still printed by the terminal view after this runs).
function strip(value) {
  let removed = 0;
  const walk = (v) => {
    if (Array.isArray(v)) return v.map(walk);
    if (!isObj(v)) return v;
    const out = {};
    for (const k of Object.keys(v)) {
      if (PROMPT_KEYS.includes(k)) { removed++; continue; }
      out[k] = walk(v[k]);
    }
    return out;
  };
  return { value: walk(value), removed };
}

function forDisk(report) { return strip(report).value; }

function writeAtomic(file, text) {
  const tmp = `${file}.${process.pid}.tmp`;
  try {
    fs.writeFileSync(tmp, text, { mode: 0o600 });
    try { fs.chmodSync(tmp, 0o600); } catch { /* best effort */ }
    fs.renameSync(tmp, file);
  } catch (e) {
    try { fs.unlinkSync(tmp); } catch { /* nothing to clean */ }
    throw e;
  }
}

function writeReport(file, report) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  writeAtomic(file, JSON.stringify(forDisk(report)));
}

function readJson(file) {
  const st = fs.statSync(file);
  if (!st.isFile()) return { state: 'unreadable', st };
  if (st.size > MAX_BYTES) return { state: 'unreadable', st };
  try { return { state: 'ok', st, json: JSON.parse(fs.readFileSync(file, 'utf8')) }; }
  catch (e) { return { state: e instanceof SyntaxError ? 'corrupt' : 'unreadable', st }; }
}

// How many prompt-bearing values the file holds. null when it is absent or cannot be parsed.
function countFile(file) {
  let r;
  try { r = readJson(file); } catch { return null; }
  if (r.state !== 'ok') return null;
  return strip(r.json).removed;
}

// Remove prompt text from a file an older build wrote. Reports counts and states only: it never
// returns, logs or throws a value from the file.
function scrubFile(file, now = Date.now()) {
  let r;
  try { r = readJson(file); } catch (e) { return { state: e && e.code === 'ENOENT' ? 'absent' : 'failed', removed: 0 }; }
  try {
    if (r.state === 'corrupt') {
      if (now - r.st.mtimeMs < BUSY_MS) return { state: 'busy', removed: 0 };
      fs.unlinkSync(file);
      return { state: 'deleted', removed: 0 };
    }
    if (r.state !== 'ok') return { state: 'failed', removed: 0 };
    const s = strip(r.json);
    if (!s.removed) return { state: 'clean', removed: 0 };
    writeAtomic(file, JSON.stringify(s.value));
    return { state: 'scrubbed', removed: s.removed };
  } catch {
    return { state: 'failed', removed: 0 };
  }
}

module.exports = { forDisk, writeReport, scrubFile, countFile, PROMPT_KEYS };
