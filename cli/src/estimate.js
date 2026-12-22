'use strict';
// `cheaper estimate` — what a job would cost BEFORE it runs, at each tier (backlog B11, #119).
//
//   cheaper estimate --tokens 400k --out 20k --model claude-opus-5
//   cheaper estimate --tokens 1.2M                      # every family's three tiers
//
// Every price comes from pricing.costOfModel over the active catalog, and the tier
// targets are pricing.ROUTE_TARGET_BY_TIER, the models Cheaper would actually route to.
// Nothing is priced here. A model the catalog does not know prints "no published rate",
// never $0.00. Token counts are what you supply; this does not tokenize anything.

const { ROUTE_TARGET_BY_TIER, detectFamily, costOfModel, isPriceable } = require('./peek/pricing');
const { resolveModel, CATALOG_AS_OF } = require('./peek/models');
const fmt = require('./peek/render');

const TIERS = ['haiku', 'sonnet', 'opus'];
const TIER_LABEL = { haiku: 'cheap', sonnet: 'mid', opus: 'top' };

// "400k", "1.2M", "12,000" -> integer tokens; NaN when unreadable.
function parseCount(s) {
  if (s === undefined || s === null) return NaN;
  const m = String(s).trim().replace(/,/g, '').match(/^(\d+(?:\.\d+)?)\s*([kmb])?$/i);
  if (!m) return NaN;
  const mult = { k: 1e3, m: 1e6, b: 1e9 }[(m[2] || '').toLowerCase()] || 1;
  return Math.round(Number(m[1]) * mult);
}

function parseArgs(argv) {
  const o = { tokens: NaN, out: 0, model: null, json: false, errors: [] };
  for (let i = 0; i < (argv || []).length; i++) {
    const a = argv[i];
    const eq = a.includes('=');
    const v = () => { const x = eq ? a.slice(a.indexOf('=') + 1) : argv[i + 1]; if (!eq) i++; return x; };
    if (a === '--json') o.json = true;
    else if (a === '--tokens' || a === '--in' || a.startsWith('--tokens=') || a.startsWith('--in=')) o.tokens = parseCount(v());
    else if (a === '--out' || a.startsWith('--out=')) o.out = parseCount(v());
    else if (a === '--model' || a === '-m' || a.startsWith('--model=')) o.model = v();
    else o.errors.push(`unknown option: ${a}`);
  }
  if (!Number.isFinite(o.tokens) || o.tokens < 0) o.errors.push('--tokens N is required (e.g. 400k, 1.2M)');
  if (!Number.isFinite(o.out) || o.out < 0) o.errors.push('--out must be a token count');
  return o;
}

function priceAt(model, inTok, outTok) {
  const toks = { inFresh: inTok, outTok, cacheRead: 0, cacheCreate5m: 0, cacheCreate1h: 0, cacheCreate: 0 };
  if (!isPriceable(model)) return null;
  const c = costOfModel(model, toks);
  return c === null || c === undefined ? null : c;
}

function estimate(o) {
  const families = [];
  let asked = null;
  if (o.model) {
    const entry = resolveModel(o.model);
    const fam = (entry && entry.family) || detectFamily(o.model);
    asked = { model: entry ? entry.id : o.model, family: fam || null,
              cost: priceAt(o.model, o.tokens, o.out) };
    if (fam && ROUTE_TARGET_BY_TIER[fam]) families.push(fam);
  } else {
    families.push(...Object.keys(ROUTE_TARGET_BY_TIER));
  }
  const rows = families.map((fam) => ({
    family: fam,
    tiers: TIERS.map((t) => {
      const model = ROUTE_TARGET_BY_TIER[fam][t];
      return { tier: TIER_LABEL[t], model, cost: model ? priceAt(model, o.tokens, o.out) : null };
    }),
  }));
  return { schema: 'cheaper.estimate/1', catalog: { as_of: CATALOG_AS_OF },
           tokens: { input: o.tokens, output: o.out }, asked, families: rows,
           note: 'Fresh input and output only; no cache discount assumed. Counts are as supplied.' };
}

function render(e) {
  const L = [''];
  L.push(`  cheaper estimate - ${fmt.tokens(e.tokens.input)} in, ${fmt.tokens(e.tokens.output)} out`
    + `  (prices as of ${e.catalog.as_of})`);
  const cell = (c) => (c === null ? 'no published rate' : fmt.money(c));
  if (e.asked) {
    L.push('');
    L.push(`  ${e.asked.model}: ${cell(e.asked.cost)}`);
    if (!e.families.length) L.push('  No routing tiers are published for this model\'s family.');
  }
  for (const f of e.families) {
    L.push('');
    L.push(`  ${f.family}`);
    for (const t of f.tiers) {
      const vs = e.asked && e.asked.cost && t.cost !== null && e.asked.cost > 0
        ? `   (${Math.round((1 - t.cost / e.asked.cost) * 100)}% ${t.cost <= e.asked.cost ? 'less' : 'MORE'})` : '';
      L.push(`    ${t.tier.padEnd(6)} ${String(t.model || '-').padEnd(26)} ${String(cell(t.cost)).padStart(12)}${vs}`);
    }
  }
  L.push('');
  L.push('  ' + e.note);
  L.push('');
  return L.join('\n').replace(/[^\x00-\x7e]/g, '?');
}

function run(argv = [], io = {}) {
  const out = io.stdout || process.stdout;
  const o = parseArgs(argv);
  if (o.errors.length) {
    (io.stderr || process.stderr).write(o.errors.map((x) => 'cheaper estimate: ' + x).join('\n')
      + '\nUsage: cheaper estimate --tokens N [--out N] [--model ID] [--json]\n');
    process.exitCode = 2;
    return null;
  }
  const e = estimate(o);
  out.write((o.json ? JSON.stringify(e, null, 2) : render(e)) + '\n');
  return e;
}

module.exports = { run, estimate, render, parseArgs, parseCount };
