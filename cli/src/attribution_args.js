'use strict';
// Argument parsing and the exact query strings for `cheaper features` and `cheaper chats`.
// PURE: no I/O, so the mapping from a flag to the gateway's query parameter can be pinned by
// a test that asserts the string a fake gateway actually received.

const F = require('./attribution_fmt');

const WINDOWS = ['all', '30d', '7d', 'today'];
// How the list is ranked: a sort plus a filter, never a change to any feature's state. (The word
// "profile" belongs to the savings-profiles setting, which DOES change state.)
const RANK_BY = ['value', 'speed', 'cost', 'low_risk'];
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const EPOCH = /^\d{9,11}(\.\d+)?$/;

// flag -> [key in the parsed object, takes a value]
const FEATURE_FLAGS = {
  '--json': ['json', false], '--all': ['all', false], '--sunset': ['sunset', false], '--window': ['window', true],
  '--harness': ['harness', true], '--model': ['model', true], '--effort': ['effort', true],
  '--effort-raw': ['effortRaw', true], '--verdict': ['verdict', true], '--rank-by': ['rankBy', true],
};
const CHAT_FLAGS = { '--json': ['json', false], '--from': ['from', true], '--to': ['to', true] };

function scan(argv, table) {
  const o = {};
  const rest = [];
  for (let i = 0; i < argv.length; i++) {
    let a = argv[i];
    let inline = null;
    const eq = a.startsWith('--') ? a.indexOf('=') : -1;
    if (eq > 0) { inline = a.slice(eq + 1); a = a.slice(0, eq); }
    const spec = table[a];
    if (!spec) {
      if (a === '--profile' && table === FEATURE_FLAGS) {
        return { error: '--profile is now --rank-by value|speed|cost|low_risk: it only re-sorts the list and never changes a feature.' };
      }
      if (a.startsWith('-')) return { error: 'Unknown option ' + F.clean(a) + '.' };
      rest.push(a);
      continue;
    }
    const [key, takesValue] = spec;
    if (!takesValue) { o[key] = true; continue; }
    const v = inline !== null ? inline : argv[++i];
    if (v === undefined || v === '' || (inline === null && String(v).startsWith('--'))) {
      return { error: a + ' needs a value.' };
    }
    o[key] = String(v);
  }
  return { o, rest };
}

function parseFeaturesArgs(argv) {
  const r = scan(argv || [], FEATURE_FLAGS);
  if (r.error) return { error: r.error };
  const o = r.o;
  const sub = r.rest[0] || 'report';
  if (!['report', 'explain'].includes(sub)) return { error: 'Unknown subcommand ' + F.clean(sub) + '.' };
  if (sub === 'explain' && !r.rest[1]) return { error: 'explain needs a feature id: cheaper features explain <id>' };
  if (r.rest.length > (sub === 'explain' ? 2 : 1)) return { error: 'Unexpected argument ' + F.clean(r.rest[sub === 'explain' ? 2 : 1]) + '.' };
  if (o.window !== undefined && !WINDOWS.includes(o.window)) return { error: '--window takes one of ' + WINDOWS.join(', ') + '.' };
  if (o.rankBy !== undefined && !RANK_BY.includes(o.rankBy)) return { error: '--rank-by takes one of ' + RANK_BY.join(', ') + '.' };
  return { sub, id: sub === 'explain' ? r.rest[1] : null, json: !!o.json, all: !!o.all, sunset: !!o.sunset, window: o.window,
    harness: o.harness, model: o.model, effort: o.effort, effortRaw: o.effortRaw, verdict: o.verdict, rankBy: o.rankBy };
}

function parseChatsArgs(argv) {
  const r = scan(argv || [], CHAT_FLAGS);
  if (r.error) return { error: r.error };
  if (r.rest.length) return { error: 'Unexpected argument ' + F.clean(r.rest[0]) + '.' };
  for (const k of ['from', 'to']) {
    if (r.o[k] !== undefined && !DATE.test(r.o[k]) && !EPOCH.test(r.o[k])) {
      return { error: '--' + k + ' takes a date as YYYY-MM-DD (or epoch seconds).' };
    }
  }
  return { json: !!r.o.json, from: r.o.from, to: r.o.to };
}

// The feature routes take `window` OR a from/to pair, never both. `today` has no keyword
// on the gateway, so it becomes today's LOCAL date as both bounds (the gateway reads `to`
// as the end of that day).
function featuresParams(o, ctx) {
  const c = ctx || {};
  const p = {};
  if (o.window === 'today') {
    const tz = c.tz || F.localZone();
    const day = F.localDate(c.now === undefined ? Date.now() : c.now, tz);
    p.from = day; p.to = day; p.tz = tz;
  } else if (o.window) p.window = o.window;
  p.harness = o.harness;
  p.served = o.model;
  p.effort = o.effort;                 // the folded level: none, low, medium, high
  p.effort_raw = o.effortRaw;          // the unfolded level the client asked for
  p.state = o.verdict;
  p.rank_by = o.rankBy;
  if (o.sub === 'explain') p.limit = 1000;       // the detail row is read from the list: ask for all of it
  return p;
}

function chatsParams(o, ctx) {
  const c = ctx || {};
  const p = { from: o.from, to: o.to };
  if (o.from || o.to) p.tz = c.tz || F.localZone();
  return p;
}

module.exports = { parseFeaturesArgs, parseChatsArgs, featuresParams, chatsParams, WINDOWS, RANK_BY };
