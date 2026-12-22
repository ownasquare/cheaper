'use strict';
// Provider-qualified model ids and dated provider price sheets — the reader half.
//
// MIRRORS cli/assets/gateway/app/provider_prices.py (split_marker / load_sheet /
// resolve). The gateway is the only WRITER: it snapshots OpenRouter's and Hugging
// Face's public price lists to ~/.cheaper/provider-prices/<provider>/<day>.json,
// already normalised to $/M. Both runtimes read the same files, so they cannot price
// the same row differently. Every rule fails CLOSED (null = unpriced, never a guess):
//
//   - ids are `openrouter:<id>` / `hf:<id>` / `tgi:<id>` / `local:<id>`; `tgi:` is never
//     priced (endpoints bill per hour); `local:` is $0 BILLED spend, labelled `local`;
//   - lookup is by EXACT lower-cased id: `x:free` and `x:batch` are separate SKUs;
//   - HF `org/model:fastest|cheapest|preferred` falls back to `org/model`, which the
//     writer only emits when every provider charges the same;
//   - a row is priced from the newest snapshot dated ON OR BEFORE its own day.

const fs = require('fs');
const os = require('os');
const path = require('path');

const PROVIDERS = Object.freeze(['openrouter', 'hf', 'tgi', 'local']);
const PRICED_PROVIDERS = Object.freeze(['openrouter', 'hf']);
const MARKER_RE = /^(openrouter|hf|tgi|local):(.+)$/i;
const DAY_FILE_RE = /^(\d{4}-\d{2}-\d{2})\.json$/;
const SHEET_MAX_BYTES = 8 * 1024 * 1024;
const HF_POLICIES = ['fastest', 'cheapest', 'preferred'];

const PROVIDER_LABEL = Object.freeze({
  openrouter: 'OpenRouter', hf: 'Hugging Face', tgi: 'TGI endpoint', local: 'Local model',
});

function splitMarker(modelId) {
  const s = String(modelId == null ? '' : modelId);
  const m = MARKER_RE.exec(s.trim());
  if (!m) return { provider: null, rest: s };
  return { provider: m[1].toLowerCase(), rest: m[2] };
}

function pricesDir(env = process.env) {
  if (env.CHEAPER_PROVIDER_PRICES_DIR) return env.CHEAPER_PROVIDER_PRICES_DIR;
  return path.join(os.homedir(), '.cheaper', 'provider-prices');
}

function snapshotDays(provider, env = process.env) {
  let names;
  try { names = fs.readdirSync(path.join(pricesDir(env), provider)); } catch { return []; }
  const days = [];
  for (const n of names) {
    const m = DAY_FILE_RE.exec(n);
    if (m) days.push(m[1]);
  }
  return days.sort();
}

const SHEETS = new Map();

function loadSheet(provider, at, env = process.env) {
  const days = snapshotDays(provider, env).filter((d) => d <= at);
  if (!days.length) return { day: null, models: {} };
  const day = days[days.length - 1];
  const file = path.join(pricesDir(env), provider, `${day}.json`);
  let st;
  try { st = fs.statSync(file); } catch { return { day: null, models: {} }; }
  const key = `${file}\0${st.mtimeMs}\0${st.size}`;
  if (SHEETS.has(key)) return { day, models: SHEETS.get(key) };
  if (st.size > SHEET_MAX_BYTES) return { day: null, models: {} };
  let models;
  try {
    const doc = JSON.parse(fs.readFileSync(file, 'utf8'));
    models = doc && typeof doc.models === 'object' && !Array.isArray(doc.models) ? doc.models : null;
  } catch { models = null; }
  if (!models) return { day: null, models: {} };
  if (SHEETS.size > 64) SHEETS.clear();
  SHEETS.set(key, models);
  return { day, models };
}

function invalidate() { SHEETS.clear(); }

function resolveProvider(provider, rest, at, env = process.env) {
  const key = String(rest || '').trim().toLowerCase();
  if (!key) return null;
  if (provider === 'local') {
    return { id: `local:${key}`, in: 0, out: 0, priceSource: 'local', sheetDay: null };
  }
  if (!PRICED_PROVIDERS.includes(provider)) return null;
  const { day, models } = loadSheet(provider, at, env);
  let ent = Object.prototype.hasOwnProperty.call(models, key) ? models[key] : undefined;
  if (ent === undefined && provider === 'hf') {
    const i = key.lastIndexOf(':');
    if (i > 0 && HF_POLICIES.includes(key.slice(i + 1))) {
      const base = key.slice(0, i);
      if (Object.prototype.hasOwnProperty.call(models, base)) ent = models[base];
    }
  }
  if (!ent || typeof ent !== 'object' || typeof ent.in !== 'number' || typeof ent.out !== 'number') {
    return null;
  }
  return Object.assign({}, ent, { id: `${provider}:${key}`, priceSource: provider, sheetDay: day });
}

// Provider and model, apart. `provider` is the aggregator the call went through
// (null = the vendor's own API); `vendor` is the namespace the id names, when it names
// one; `model` is the id inside it; `variant` is a SKU suffix (`free`, `batch`, an HF
// serving provider) when present.
function splitProviderModel(modelId) {
  const { provider, rest } = splitMarker(modelId);
  const s = String(rest || '');
  const slash = s.indexOf('/');
  const vendor = slash > 0 ? s.slice(0, slash).toLowerCase() : null;
  const tail = slash > 0 ? s.slice(slash + 1) : s;
  const colon = tail.lastIndexOf(':');
  return {
    provider,
    providerLabel: provider ? PROVIDER_LABEL[provider] : null,
    vendor,
    model: colon > 0 ? tail.slice(0, colon) : tail,
    variant: colon > 0 ? tail.slice(colon + 1) : null,
    id: s,
  };
}

module.exports = {
  PROVIDERS, PRICED_PROVIDERS, PROVIDER_LABEL,
  splitMarker, splitProviderModel, pricesDir, snapshotDays, loadSheet, resolveProvider,
  invalidate,
};
