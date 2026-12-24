'use strict';

// The model list document, schema 2 (spec 006, data-model.md sections 1 to 7): check it, work out a
// model's lifecycle state, who stands in for a target, and the price of one call.
// Mirrored by cli/assets/gateway/app/catalog_doc.py; both run cli/test/fixtures/catalog/cases.
// Pure: no file access, no clock (the caller passes the day). Nothing imports it yet.

const { normalizeId } = require('./peek/models');

const MAX_BYTES = 2 * 1024 * 1024;
const MAX_DEPTH = 20;
const TIERS = ['haiku', 'sonnet', 'opus'];
const ID_RE = /^[a-z0-9][a-z0-9._:@/-]{0,127}$/;
const FAMILY_RE = /^[a-z0-9_-]{1,32}$/;
const PREFIX_RE = /^[a-z0-9-]{3,32}$/;
const DAY_RE = /^\d{4}-\d{2}-\d{2}$/;
const STAMP_RE = /^(\d{4}-\d{2}-\d{2})T([01]\d|2[0-3]):[0-5]\d(:[0-5]\d)?Z$/;
const BAD_TEXT_RE = /[\u0000-\u001f\u007f-\u009f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/;
const LONE_RE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/;
const PARTS = ['in', 'out', 'cacheRead', 'cacheWrite', 'cacheWrite1h'];
const BEST_FOR = ['deep_reasoning', 'agentic_coding', 'general', 'high_volume', 'fast', 'long_context',
  'vision', 'security_research', 'chat'];
const ACCESS = ['general', 'limited', 'existing_customers'];
const SERVICE_TIERS = ['batch', 'flex', 'priority'];
const EVIDENCE_FIELDS = ['price', 'longContext', 'speed', 'serviceTiers', 'offPeak', 'regionFactor',
  'windows', 'lifecycle', 'ids', 'purpose', 'capabilities'];
const KNOWN_PRICE_RULES = []; // price rules this reader can apply; none yet
const AUTO_STATES = ['current', 'preview', 'deprecated'];

const canonical = (id) => normalizeId(id).replace(/\./g, '-');
const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);

class Refusal extends Error {
  constructor(code, rule) { super(rule); this.code = code; this.rule = rule; }
}
const refuse = (rule, code) => { throw new Refusal(code || 'bad_schema', rule); };

// A number written with a fraction or an exponent. A field that needs a whole number refuses it.
class Frac { constructor(n) { this.n = n; } }

// A strict JSON reader: JSON.parse keeps the last of two equal keys, rounds big integers and reads
// `1.0` and `1` alike, and offers no hook for any of it.
function parseStrict(text) {
  let i = 0;
  const ws = () => { while (' \t\n\r'.includes(text[i]) && i < text.length) i++; };
  const string = () => {
    let j = i + 1;
    while (j < text.length && text[j] !== '"') { if (text[j] === '\\') j++; j++; }
    if (j >= text.length) refuse('syntax');
    let value;
    try { value = JSON.parse(text.slice(i, j + 1)); } catch { refuse('syntax'); }
    if (LONE_RE.test(value)) refuse('surrogate');
    i = j + 1;
    return value;
  };
  const value = (depth) => {
    ws();
    const c = text[i];
    if (c === '"') return string();
    if (c === '{' || c === '[') {
      if (depth >= MAX_DEPTH) refuse('depth');
      const isObject = c === '{';
      const out = isObject ? Object.create(null) : [];
      const close = isObject ? '}' : ']';
      i++; ws();
      if (text[i] === close) { i++; return out; }
      for (;;) {
        if (isObject) {
          ws();
          if (text[i] !== '"') refuse('syntax');
          const key = string();
          if (key in out) refuse('duplicate_key');
          ws();
          if (text[i++] !== ':') refuse('syntax');
          out[key] = value(depth + 1);
        } else out.push(value(depth + 1));
        ws();
        const next = text[i++];
        if (next === close) return out;
        if (next !== ',') refuse('syntax');
      }
    }
    for (const [word, v] of [['true', true], ['false', false], ['null', null]]) {
      if (text.startsWith(word, i)) { i += word.length; return v; }
    }
    const m = /^-?(?:0|[1-9]\d*)(\.\d+)?([eE][+-]?\d+)?/.exec(text.slice(i, i + 400));
    if (!m) refuse('syntax');
    i += m[0].length;
    const n = Number(m[0]);
    if (!Number.isFinite(n)) refuse('number');
    if (m[1] || m[2]) return new Frac(n);
    if (!Number.isSafeInteger(n)) refuse('number');
    return n;
  };
  const result = value(0);
  ws();
  if (i !== text.length) refuse('syntax');
  return result;
}

function decode(bytes) {
  try { return new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes); } catch { return refuse('utf8'); }
}

// ---- shape -------------------------------------------------------------------------------------

const isObj = (v) => v !== null && typeof v === 'object' && !Array.isArray(v) && !(v instanceof Frac);
const obj = (v, rule) => (isObj(v) ? v : refuse(rule));
const list = (v, rule, min, max) => (Array.isArray(v) && v.length >= min && v.length <= max ? v : refuse(rule));
const int = (v, rule) => (Number.isInteger(v) ? v : refuse(rule));
const num = (v, rule, max) => {
  const n = v instanceof Frac ? v.n : v;
  return typeof n === 'number' && n >= 0 && n <= max ? n : refuse(rule);
};
const bool = (v, rule) => (typeof v === 'boolean' ? v : refuse(rule));
const str = (v, rule, max) => {
  if (typeof v !== 'string') return refuse(rule);
  return [...v].length <= (max || 2000) ? v : refuse(rule);
};
const match = (v, re, rule) => (typeof v === 'string' && re.test(v) ? v : refuse(rule));
const oneOf = (v, words, rule) => (words.includes(v) ? v : refuse(rule));
function day(v, rule) {
  if (typeof v !== 'string' || !DAY_RE.test(v)) return refuse(rule);
  const [y, m, d] = v.split('-').map(Number);
  const t = new Date(Date.UTC(y, m - 1, d));
  return t.getUTCFullYear() === y && t.getUTCMonth() === m - 1 && t.getUTCDate() === d && y >= 1000 ? v : refuse(rule);
}
function https(v, rule, bare) {
  const s = str(v, rule, 500);
  const m = /^[!-~]+$/.test(s) && /^https:\/\/([^/?#]+)/.exec(s);
  if (!m || (bare && (m[1].includes('@') || s.includes('?') || s.includes('#')))) return refuse(rule);
  return s;
}

// No null anywhere, and every text printable: it is shown in terminals.
function printable(v) {
  if (v === null) refuse('null');
  if (typeof v === 'string') { if (BAD_TEXT_RE.test(v)) refuse('text'); return; }
  if (!v || typeof v !== 'object' || v instanceof Frac) return;
  for (const k of Object.keys(v)) { if (BAD_TEXT_RE.test(k)) refuse('text'); printable(v[k]); }
}

// One price sheet. `extra` copies the blocks a row or a window may also hold.
function sheet(v, rule, required) {
  const s = obj(v, rule);
  const out = {};
  for (const k of PARTS) if (has(s, k)) out[k] = num(s[k], 'price_number', 1000);
  if (has(out, 'in') !== has(out, 'out')) refuse('in_and_out');
  if (required && !has(out, 'in')) refuse('in_and_out');
  if (has(s, 'unknown')) out.unknown = list(s.unknown, 'unknown_parts', 0, 5).map((p) => oneOf(p, PARTS, 'unknown_parts'));
  if (has(s, 'longContext')) {
    const l = obj(s.longContext, 'long_context');
    out.longContext = sheet(l, 'long_context', true);
    out.longContext.over = int(l.over, 'long_context');
    if (out.longContext.over < 1) refuse('long_context');
  }
  return out;
}

function blocks(src, out) {
  if (has(src, 'speed')) {
    const speed = obj(src.speed, 'speed');
    out.speed = {};
    if (has(speed, 'fast')) out.speed.fast = sheet(speed.fast, 'speed', true);
  }
  if (has(src, 'serviceTiers')) {
    const tiers = obj(src.serviceTiers, 'service_tiers');
    out.serviceTiers = {};
    for (const k of SERVICE_TIERS) if (has(tiers, k)) out.serviceTiers[k] = sheet(tiers[k], 'service_tiers', true);
  }
  if (has(src, 'offPeak')) {
    const o = obj(src.offPeak, 'off_peak');
    const peak = obj(o.peak, 'off_peak');
    out.offPeak = sheet(o, 'off_peak', true);
    out.offPeak.peak = {
      days: list(peak.days, 'off_peak', 1, 7).map((d) => (Number.isInteger(d) && d >= 1 && d <= 7 ? d : refuse('off_peak'))),
      hours: list(peak.hours, 'off_peak', 1, 24).map((h) => {
        const [a, b] = list(h, 'off_peak', 2, 2).map((x) => int(x, 'off_peak'));
        return a >= 0 && a < b && b <= 24 ? [a, b] : refuse('off_peak');
      }),
    };
    if (has(o, 'exceptDays')) out.offPeak.exceptDays = list(o.exceptDays, 'off_peak', 0, 400).map((d) => day(d, 'date'));
    if (has(o, 'knownUntil')) out.offPeak.knownUntil = day(o.knownUntil, 'date');
  }
  if (has(src, 'regionFactor')) {
    const r = obj(src.regionFactor, 'region_factor');
    out.regionFactor = {};
    if (has(r, 'us')) out.regionFactor.us = num(r.us, 'region_factor', 10);
  }
  return out;
}

function lifecycle(v) {
  const l = obj(v, 'lifecycle');
  const out = {};
  for (const k of ['announced_on', 'available_from', 'deprecated_on', 'retires_on', 'not_before']) {
    if (has(l, k)) out[k] = day(l[k], 'date');
  }
  if (has(out, 'retires_on')) out.retires_on_kind = oneOf(l.retires_on_kind, ['exact', 'earliest'], 'retires_on_kind');
  if (out.deprecated_on && out.retires_on && out.deprecated_on > out.retires_on) refuse('dates_order');
  if (has(l, 'successor')) out.successor = match(l.successor, ID_RE, 'successor');
  for (const k of ['preview', 'withdrawn']) if (has(l, k)) out[k] = bool(l[k], 'lifecycle');
  return out;
}

function capabilities(v) {
  const c = obj(v, 'capabilities');
  const out = {};
  for (const k of ['contextTokens', 'maxOutputTokens', 'cacheMinTokens']) if (has(c, k)) out[k] = int(c[k], 'capabilities');
  for (const k of ['tools', 'vision']) if (has(c, k)) out[k] = bool(c[k], 'capabilities');
  if (has(c, 'efforts')) out.efforts = list(c.efforts, 'capabilities', 0, 20).map((e) => str(e, 'capabilities', 32));
  if (has(c, 'defaultEffort')) out.defaultEffort = str(c.defaultEffort, 'capabilities', 32);
  if (has(c, 'betas')) out.betas = list(c.betas, 'capabilities', 0, 30).map((e) => str(e, 'capabilities', 100));
  if (has(c, 'tokenFactor')) out.tokenFactor = num(c.tokenFactor, 'capabilities', 10);
  return out;
}

function model(v) {
  const m = obj(v, 'model');
  const out = sheet(m, 'model', false);
  out.id = match(m.id, ID_RE, 'id');
  out.family = match(m.family, FAMILY_RE, 'family');
  for (const k of ['aliases', 'apiIds']) {
    if (has(m, k)) out[k] = list(m[k], k, 0, 20).map((a) => match(a, ID_RE, 'id'));
  }
  if (has(m, 'tier')) {
    out.tier = oneOf(m.tier, TIERS, 'tier');
    out.tierBasis = oneOf(m.tierBasis, ['reviewed', 'name_rule'], 'tier_basis');
  }
  out.routingEligible = bool(m.routingEligible, 'routing_eligible');
  blocks(m, out);
  if (has(m, 'windows')) {
    out.windows = list(m.windows, 'windows', 0, 12).map((w) => {
      const s = blocks(obj(w, 'windows'), sheet(w, 'windows', false));
      for (const k of ['from', 'until']) if (has(w, k)) s[k] = day(w[k], 'date');
      if (s.from && s.until && s.from > s.until) refuse('windows_overlap');
      return s;
    });
    const spans = out.windows.map((w) => [w.from || '0000-00-00', w.until || '9999-99-99']).sort();
    for (let i = 1; i < spans.length; i++) if (spans[i][0] <= spans[i - 1][1]) refuse('windows_overlap');
  }
  if (has(m, 'servedAs')) {
    const s = obj(m.servedAs, 'served_as');
    out.servedAs = { id: match(s.id, ID_RE, 'served_as'), from: day(s.from, 'date'), billed: bool(s.billed, 'served_as') };
  }
  if (has(m, 'priceNeeds')) out.priceNeeds = list(m.priceNeeds, 'price_needs', 0, 5).map((p) => str(p, 'price_needs', 64));
  if (has(m, 'purpose')) {
    const p = obj(m.purpose, 'purpose');
    const summary = str(p.summary, 'purpose', 140);
    if (/[<>]/.test(summary)) refuse('text');
    const bestFor = list(p.bestFor, 'purpose', 1, 4).filter((w) => BEST_FOR.includes(w));
    out.purpose = { summary, bestFor };
  }
  if (has(m, 'lifecycle')) out.lifecycle = lifecycle(m.lifecycle);
  if (has(m, 'capabilities')) out.capabilities = capabilities(m.capabilities);
  if (has(m, 'access') && ACCESS.includes(m.access)) out.access = m.access;
  if (has(m, 'evidence')) {
    out.evidence = list(m.evidence, 'evidence', 1, 16).map((e) => {
      const x = obj(e, 'evidence');
      return { field: str(x.field, 'evidence', 32), url: https(x.url, 'evidence'), read_at: day(x.read_at, 'date') };
    }).filter((e) => EVIDENCE_FIELDS.includes(e.field));
  }
  if (has(m, 'unverified')) out.unverified = list(m.unverified, 'unverified', 0, 30).map((u) => str(u, 'unverified', 64));
  if (out.routingEligible && !(out.tier && out.tierBasis === 'reviewed' && has(out, 'in'))) refuse('approved_needs_price_and_tier');
  return out;
}

function vendor(v) {
  const x = obj(v, 'vendor');
  const label = str(x.label, 'vendor', 64);
  if (/[<>]/.test(label)) refuse('text');
  return {
    label,
    tracked: bool(x.tracked, 'vendor'),
    checked_at: day(x.checked_at, 'date'),
    sources: list(x.sources, 'vendor', 0, 20).map((u) => https(u, 'vendor')),
    id_prefixes: list(x.id_prefixes, 'id_prefixes', 0, 20).map((p) => match(p, PREFIX_RE, 'id_prefixes')),
  };
}

const namesOf = (m) => [m.id, ...(m.aliases || []), ...(m.apiIds || [])];

function indexOf(doc) {
  const names = new Map();
  for (const m of doc.models) {
    for (const name of namesOf(m)) {
      const key = canonical(name);
      if (names.has(key) && names.get(key) !== m) refuse('duplicate_id');
      names.set(key, m);
    }
  }
  return names;
}

const findRow = (doc, id) => {
  const key = canonical(id);
  return key ? doc.models.find((m) => namesOf(m).some((n) => canonical(n) === key)) || null : null;
};

function read(bytes) {
  if (bytes.length > MAX_BYTES) refuse('size', 'too_large');
  const raw = parseStrict(decode(bytes));
  const top = obj(raw, 'document');
  printable(top);
  if (top.schema_version !== 2) refuse('schema_version');
  const doc = { schema_version: 2 };
  doc.revision = int(top.revision, 'revision');
  const text = String(doc.revision);
  if (text.length !== 10) refuse('revision');
  doc.revision_day = day(text.slice(0, 4) + '-' + text.slice(4, 6) + '-' + text.slice(6, 8), 'revision');
  doc.as_of = day(top.as_of, 'date');
  const stamp = typeof top.published_at === 'string' && STAMP_RE.exec(top.published_at);
  if (!stamp) refuse('published_at');
  day(stamp[1], 'published_at');
  doc.published_at = top.published_at;
  if (has(top, 'withdraws')) doc.withdraws = list(top.withdraws, 'withdraws', 0, 1000).map((r) => int(r, 'withdraws'));
  if (has(top, 'corrects')) {
    doc.corrects = list(top.corrects, 'corrects', 0, 2000).map((c) => {
      const x = obj(c, 'corrects');
      return { id: match(x.id, ID_RE, 'corrects'), field: str(x.field, 'corrects', 32), why: str(x.why, 'corrects', 500) };
    });
  }
  if (has(top, 'revokes')) doc.revokes = list(top.revokes, 'revokes', 0, 16).map((k) => str(k, 'revokes', 64));
  if (has(top, 'addresses')) doc.addresses = list(top.addresses, 'addresses', 0, 3).map((a) => https(a, 'addresses', true));

  doc.vendors = {};
  for (const [family, v] of Object.entries(obj(top.vendors, 'vendor'))) {
    if (!FAMILY_RE.test(family)) refuse('family');
    doc.vendors[family] = vendor(v);
  }
  doc.models = list(top.models, 'models', 1, 2000).map(model);
  const names = indexOf(doc);
  for (const m of doc.models) {
    if (!has(doc.vendors, m.family)) refuse('family');
    if (m.servedAs) {
      const other = names.get(canonical(m.servedAs.id));
      if (!other || other === m) refuse('served_as');
      if (other.servedAs) refuse('served_as_chain');
    }
    if (m.lifecycle && m.lifecycle.successor && !names.has(canonical(m.lifecycle.successor))) refuse('successor');
  }
  // A prefix may claim unknown ids for its vendor, so it must not reach into another vendor's.
  for (const [family, v] of Object.entries(doc.vendors)) {
    for (const prefix of v.id_prefixes) {
      for (const [other, o] of Object.entries(doc.vendors)) {
        if (other !== family && o.id_prefixes.some((p) => p.startsWith(prefix))) refuse('id_prefixes');
      }
      if (doc.models.some((m) => m.family !== family && namesOf(m).some((n) => n.startsWith(prefix)))) refuse('id_prefixes');
    }
  }

  const warnings = [];
  doc.route_targets = {};
  for (const [family, targets] of Object.entries(obj(top.route_targets, 'route_targets'))) {
    if (!FAMILY_RE.test(family)) refuse('family');
    const slots = obj(targets, 'route_targets');
    doc.route_targets[family] = {};
    for (const tier of TIERS) {
      if (!has(slots, tier)) continue;
      const m = names.get(canonical(match(slots[tier], ID_RE, 'target_missing'))) || refuse('target_missing');
      if (!has(m, 'in')) refuse('target_unpriced');
      if (!m.routingEligible) refuse('target_unapproved');
      if (m.family !== family) refuse('target_family');
      if (m.tier !== tier) {
        const published = doc.models.some((o) => o.family === family && o.tier === tier);
        if (published || TIERS.indexOf(m.tier) > TIERS.indexOf(tier)) refuse('target_tier');
      }
      const state = lifecycleState(m, doc.as_of);
      if (state === 'withdrawn' || state === 'upcoming') refuse('target_' + state);
      if (state === 'retired' || state === 'redirected') warnings.push('target_unusable:' + family + '.' + tier);
      doc.route_targets[family][tier] = slots[tier];
    }
  }
  return { doc, warnings };
}

const addDays = (d, n) => new Date(Date.parse(d + 'T00:00:00Z') + n * 86400000).toISOString().slice(0, 10);

// `bytes` is the document; `previous` the bytes of the one in use, or null; `now` today (YYYY-MM-DD).
// Returns {ok:true, doc, warnings} or {ok:false, code, rule}.
function validate(bytes, previous, now) {
  try {
    const { doc, warnings } = read(bytes);
    if (doc.revision_day > addDays(now, 2)) refuse('future', 'future');
    if (previous) {
      const before = read(previous).doc;
      if (doc.revision < before.revision) refuse('older', 'older');
      if (doc.revision === before.revision && !Buffer.from(bytes).equals(Buffer.from(previous))) {
        refuse('same_revision', 'same_revision_differs');
      }
      const names = indexOf(doc);
      for (const m of before.models) {
        if (namesOf(m).some((n) => !names.has(canonical(n)))) refuse('ids_removed', 'ids_removed');
      }
    }
    return { ok: true, doc, warnings };
  } catch (error) {
    // Any error of the reader is a refusal.
    return error instanceof Refusal ? { ok: false, code: error.code, rule: error.rule }
      : { ok: false, code: 'bad_schema', rule: 'error' };
  }
}

// ---- using a checked document -------------------------------------------------------------------

function lifecycleState(entry, on) {
  const l = entry.lifecycle || {};
  if (l.withdrawn) return 'withdrawn';
  if (entry.servedAs && entry.servedAs.from <= on) return 'redirected';
  if (l.retires_on && l.retires_on <= on && l.retires_on_kind === 'exact') return 'retired';
  if (l.available_from ? l.available_from > on : Boolean(l.announced_on)) return 'upcoming';
  if ((l.deprecated_on && l.deprecated_on <= on) || l.retires_on) return 'deprecated';
  if (l.preview) return 'preview';
  return 'current';
}

function mayBeChosen(m, on) {
  const retires = m.lifecycle && m.lifecycle.retires_on;
  return m.routingEligible === true && has(m, 'in') && AUTO_STATES.includes(lifecycleState(m, on))
    && !(retires && retires <= on);
}

const windowOn = (m, on) => (m.windows || []).find((w) => (!w.from || w.from <= on) && (!w.until || on <= w.until));

// The router's ranking basket: a million tokens in and a million out, at the row's own price of the day.
function basket(m, on) {
  const w = windowOn(m, on);
  let s = w || m;
  if (s.longContext && 1000000 > s.longContext.over) s = s.longContext;
  return has(s, 'in') ? s.in + s.out : Infinity;
}

// Tier -> id for one vendor. `available` is the account's model list, or null when it is unknown.
// A tier nobody can serve is left out.
function usableTargets(doc, family, on, available) {
  const listed = available == null ? null : new Set(available.map(canonical));
  const reachable = (m) => !listed || namesOf(m).some((n) => listed.has(canonical(n)));
  const out = {};
  for (const tier of TIERS) {
    const id = (doc.route_targets[family] || {})[tier];
    if (!id) continue;
    const target = findRow(doc, id);
    if (mayBeChosen(target, on) && reachable(target)) { out[tier] = id; continue; }
    const rank = (m) => [AUTO_STATES.indexOf(lifecycleState(m, on)), basket(m, on)];
    const stand = doc.models
      .filter((m) => m.family === family && m.tier === target.tier && m !== target && mayBeChosen(m, on) && reachable(m))
      .sort((a, b) => rank(a)[0] - rank(b)[0] || rank(a)[1] - rank(b)[1] || (a.id < b.id ? -1 : 1));
    if (stand.length) out[tier] = stand[0].id;
  }
  return out;
}

// An id in a partner cloud's form. Those sellers set their own prices and dates.
function partnerForm(id) {
  const m = String(id || '').toLowerCase();
  return /^(?:(?:[a-z]{2}|apac|us-gov|global)\.)?anthropic\./.test(m) || /@(?:\d{8}|latest|default)$/.test(m)
    || /-v\d+:\d+$/.test(m);
}

// The reason a call has no price, or its figure. `call`: {id, day | time (ISO, UTC), inputTokens,
// outputTokens, cacheReadTokens, cacheWriteTokens, cacheWrite1hTokens, speed, serviceTier, region,
// seller (the reseller's own dated sheet, if one was read)}.
function priceFor(doc, call) {
  const no = (reason) => ({ ok: false, reason });
  const on = call.day || String(call.time || '').slice(0, 10);
  const id = String(call.id || '');
  if (/^(openrouter|hf|tgi):/.test(id)) {
    return call.seller ? figure(call.seller, call, 1, null) : no('seller_not_priced');
  }
  if (partnerForm(id)) return no('seller_not_priced');
  let row = findRow(doc, id);
  if (!row || lifecycleState(row, on) === 'withdrawn') return no('no_official_price');
  if (row.servedAs && row.servedAs.from <= on) {
    if (!row.servedAs.billed) return no('no_official_price');
    row = findRow(doc, row.servedAs.id);
  }
  if ((row.priceNeeds || []).some((r) => !KNOWN_PRICE_RULES.includes(r))) return no('needs_newer_reader');
  const win = windowOn(row, on);
  const base = win || row;
  if (!has(base, 'in')) return no('no_official_price');

  const fast = call.speed != null && call.speed !== '' && call.speed !== 'standard';
  const kind = [undefined, null, '', 'standard', 'default', 'auto'].includes(call.serviceTier) ? null : call.serviceTier;
  let chosen = base;
  let field = win ? 'windows' : 'price';
  if (fast && kind) return no('kind_not_priced');
  if (fast) {
    chosen = call.speed === 'fast' && base.speed && base.speed.fast;
    field = 'speed';
    if (!chosen) return no('kind_not_priced');
  } else if (kind) {
    chosen = SERVICE_TIERS.includes(kind) && base.serviceTiers && base.serviceTiers[kind];
    field = 'serviceTiers';
    if (!chosen) return no('kind_not_priced');
  } else if (base.offPeak) {
    const rule = base.offPeak;
    if (!call.time) return no('time_unknown');
    const at = new Date(call.time);
    const weekday = at.getUTCDay() || 7;
    const inPeak = rule.peak.days.includes(weekday)
      && rule.peak.hours.some(([a, b]) => at.getUTCHours() >= a && at.getUTCHours() < b);
    if (inPeak && rule.knownUntil && on > rule.knownUntil && !(rule.exceptDays || []).includes(on)) return no('time_unknown');
    if (!inPeak || (rule.exceptDays || []).includes(on)) { chosen = rule; field = 'offPeak'; }
  }
  let factor = 1;
  if (call.region && call.region !== 'global') {
    factor = base.regionFactor && base.regionFactor[call.region];
    if (!factor) return no('kind_not_priced');
  }
  const total = (call.inputTokens || 0) + (call.cacheReadTokens || 0) + (call.cacheWriteTokens || 0)
    + (call.cacheWrite1hTokens || 0);
  let longer = false;
  if (chosen.longContext && total > chosen.longContext.over) { chosen = chosen.longContext; longer = true; }
  const proof = (name) => (row.evidence || []).find((e) => e.field === name);
  const source = (longer && field === 'price' && proof('longContext')) || proof(field) || null;
  return figure(chosen, call, factor, source, row.id);
}

function figure(s, call, factor, source, model) {
  const inRate = s.in;
  const rates = {
    in: inRate, out: s.out,
    cacheRead: has(s, 'cacheRead') ? s.cacheRead : inRate,
    cacheWrite: has(s, 'cacheWrite') ? s.cacheWrite : inRate,
    cacheWrite1h: s.cacheWrite1h,
  };
  const used = {
    in: call.inputTokens || 0, out: call.outputTokens || 0, cacheRead: call.cacheReadTokens || 0,
    cacheWrite: call.cacheWriteTokens || 0, cacheWrite1h: call.cacheWrite1hTokens || 0,
  };
  let usd = 0;
  for (const part of PARTS) {
    if (!used[part]) continue;
    if ((s.unknown || []).includes(part)) return { ok: false, reason: 'no_official_price' };
    if (rates[part] === undefined) return { ok: false, reason: 'kind_not_priced' };
    usd += used[part] * rates[part];
  }
  return {
    ok: true, usd: usd * factor / 1e6, model: model || call.id,
    url: source ? source.url : (call.seller && s.url) || null,
    read_at: source ? source.read_at : (call.seller && s.read_at) || null,
  };
}

function capability(doc, id, name) {
  const row = findRow(doc, id);
  return row && row.capabilities && has(row.capabilities, name) ? row.capabilities[name] : null;
}

module.exports = {
  MAX_BYTES, validate, lifecycleState, usableTargets, priceFor, partnerForm, capability,
};
