#!/usr/bin/env node
'use strict';
// sync-brand: the generator and drift gate for the brand registry.
//
//   node scripts/sync-brand.js            write every projection
//   node scripts/sync-brand.js --check    exit 1 naming the stale file (this is in `npm test`)
//   node scripts/sync-brand.js --report   coverage: counts, marks, unverified UA tokens
//
// SOURCE (hand-edited):   src/brand/registry.json, src/brand/marks/*.svg + PROVENANCE.json
// PROJECTIONS (generated, never edited):
//   assets/gateway/app/brand_registry.json   the wire registry the gateway serves and pages inline
//   src/peek/marks.data.js                   terminal lookup (key to label, monogram, colour)
//   docs/branding/logo-assets.md             every downloaded asset with its source and licence
//   docs/branding/harness-table.md           the roster table
// The same method as scripts/sync-prices.js: one source, mechanical mirrors, --check fails CI.

const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { validate } = require('../src/brand/validate');
const { parseCanonical, toWire } = require('../src/brand/sanitize');

const CLI = path.join(__dirname, '..');
const ROOT = path.join(CLI, '..');
const SRC = path.join(CLI, 'src', 'brand');
const OUT = {
  wire: path.join(CLI, 'assets', 'gateway', 'app', 'brand_registry.json'),
  terminal: path.join(CLI, 'src', 'peek', 'marks.data.js'),
  assets: path.join(ROOT, 'docs', 'branding', 'logo-assets.md'),
  table: path.join(ROOT, 'docs', 'branding', 'harness-table.md'),
};
const CORE = path.join(CLI, 'assets', 'gateway', 'app', 'brand_core.js');
const sha = (b) => crypto.createHash('sha256').update(b).digest('hex');

// nearest xterm-256 colour (6x6x6 cube plus the grey ramp) to hsl(hue 60% 45%)
function hslToRgb(h, s, l) {
  s /= 100; l /= 100;
  const k = (n) => (n + h / 30) % 12;
  const a = s * Math.min(l, 1 - l);
  const f = (n) => l - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  return [Math.round(255 * f(0)), Math.round(255 * f(8)), Math.round(255 * f(4))];
}
function ansiFor(hue) {
  const [r, g, b] = hslToRgb(hue, 60, 45);
  const cube = [0, 95, 135, 175, 215, 255];
  let best = 16;
  let bestD = Infinity;
  const consider = (idx, cr, cg, cb) => {
    const d = (r - cr) ** 2 + (g - cg) ** 2 + (b - cb) ** 2;
    if (d < bestD) { bestD = d; best = idx; }
  };
  for (let ri = 0; ri < 6; ri++) for (let gi = 0; gi < 6; gi++) for (let bi = 0; bi < 6; bi++) consider(16 + 36 * ri + 6 * gi + bi, cube[ri], cube[gi], cube[bi]);
  for (let i = 0; i < 24; i++) { const v = 8 + 10 * i; consider(232 + i, v, v, v); }
  return best;
}

function loadSource() {
  const reg = JSON.parse(fs.readFileSync(path.join(SRC, 'registry.json'), 'utf8'));
  const prov = JSON.parse(fs.readFileSync(path.join(SRC, 'marks', 'PROVENANCE.json'), 'utf8'));
  return { reg, prov };
}

// Marks enter the wire file only when cleared, owner-approved, hash-true, canonical and
// pointed to by an entity. Anything else is a hard error: a mark never degrades silently.
function compileMarks(reg, prov) {
  const wanted = new Set();
  for (const e of reg.harnesses.concat(reg.providers)) if (e.mark) wanted.add(e.mark);
  const policy = reg.marksPolicy.surfaces;
  const marks = {};
  const errors = [];
  for (const id of [...wanted].sort()) {
    const rec = prov.marks[id];
    if (!rec) { errors.push(`mark ${id}: no PROVENANCE record`); continue; }
    if (rec.status !== 'cleared' || rec.approvedByOwner !== true) { errors.push(`mark ${id}: not cleared and owner-approved`); continue; }
    const file = path.join(SRC, 'marks', rec.file);
    let text;
    try { text = fs.readFileSync(file, 'utf8'); } catch (e) { errors.push(`mark ${id}: file missing`); continue; }
    if (sha(Buffer.from(text)) !== rec.sha256) { errors.push(`mark ${id}: file hash differs from PROVENANCE`); continue; }
    try {
      const w = toWire(parseCanonical(text));
      const same = rec.approvedFor.length === policy.length && policy.every((s) => rec.approvedFor.includes(s));
      if (!same) w.s = rec.approvedFor.filter((s) => policy.includes(s));
      marks[id] = w;
    } catch (e) { errors.push(`mark ${id}: ${e.message}`); }
  }
  return { marks, errors };
}

function buildWire(reg, prov) {
  const { marks, errors } = compileMarks(reg, prov);
  if (errors.length) throw new Error('marks: ' + errors.join('; '));
  // The wire form carries only what a page, the gateway, the desktop or the web needs to name
  // and draw an entity. Coverage, kind, defaults and terminal colours stay in the source (the
  // terminal gets its own generated file), which keeps the inline payload small.
  const strip = (e) => {
    const o = JSON.parse(JSON.stringify(e));
    delete o.kind;
    delete o.coverage;
    delete o.defaults;
    if (o.match) o.match.ua = (o.match.ua || []).filter((u) => u.verified === true).map((u) => ({ token: u.token, verified: true }));
    return o;
  };
  const wire = {
    schema: 1,
    etag: '',
    coreSha256: sha(fs.readFileSync(CORE)),
    brand: reg.brand,
    copy: reg.copy,
    efforts: reg.efforts,
    effortFold: reg.effortFold,
    capabilities: reg.capabilities,
    marksPolicy: reg.marksPolicy,
    harnesses: reg.harnesses.map(strip),
    providers: reg.providers.map(strip),
    marks,
  };
  wire.etag = sha(Buffer.from(JSON.stringify(wire))).slice(0, 12);
  return wire;
}

function buildTerminal(wire) {
  const pick = (list) => Object.fromEntries(list.map((e) => [e.key, { l: e.label, m: e.mono, a: ansiFor(e.hue) }]));
  const data = { harness: pick(wire.harnesses), provider: pick(wire.providers), unknown: wire.copy.unknown };
  return '\'use strict\';\n// GENERATED by scripts/sync-brand.js from src/brand/registry.json. Do not edit.\n' +
    'function freeze(o) { for (const k of Object.keys(o)) if (o[k] && typeof o[k] === \'object\') freeze(o[k]); return Object.freeze(o); }\n' +
    'module.exports = freeze(' + JSON.stringify(data, null, 1) + ');\n';
}

function buildAssetsDoc(prov) {
  const L = [];
  L.push('# Brand logo assets', '', 'GENERATED by `cli/scripts/sync-brand.js` from `cli/src/brand/marks/PROVENANCE.json`. Do not edit.', '',
    'Every file below was downloaded on the owner\'s explicit instruction (recorded in each mark\'s `ownerNote`), is stored in this repository (no hotlinking, no runtime fetch), and is shown only to identify a tool or model provider by name. The logos are trademarks of their owners; the pack licences cover the files as distributed and grant no trademark rights. This has not been reviewed by counsel.', '');
  L.push('## Packs', '', '| Pack | Version | Licence | Source | Tarball SHA-256 |', '|---|---|---|---|---|');
  for (const [id, p] of Object.entries(prov.packs)) L.push(`| ${p.name} | ${p.version} | ${p.licence} | ${p.tarballUrl} | \`${p.tarballSha256.slice(0, 16)}...\` |`);
  L.push('', '## Files', '', '| Mark | Brand | Pack file | Original bytes | Committed bytes | Committed SHA-256 |', '|---|---|---|---:|---:|---|');
  let total = 0;
  for (const [id, m] of Object.entries(prov.marks)) { total += m.bytes; L.push(`| \`${id}.svg\` | ${m.brand} | \`${m.packFile}\`${m.sourceUrl ? ` (source: ${m.sourceUrl})` : ''} | ${m.originalBytes} | ${m.bytes} | \`${m.sha256.slice(0, 16)}...\` |`); }
  L.push('', `${Object.keys(prov.marks).length} files, ${total} bytes committed.`, '');
  return L.join('\n');
}

function buildTable(wire) {
  const L = ['# Harness and provider roster', '', 'GENERATED by `cli/scripts/sync-brand.js` from `cli/src/brand/registry.json`. Do not edit.', '',
    '| Key | Label | Monogram | Coverage | Mark |', '|---|---|---|---|---|'];
  for (const h of wire.harnesses) L.push(`| ${h.key} | ${h.label} | ${h.mono} | ${h.coverage} | ${h.mark || '-'} |`);
  L.push('', '| Provider | Label | Monogram | Mark |', '|---|---|---|---|');
  for (const p of wire.providers) L.push(`| ${p.key} | ${p.label} | ${p.mono} | ${p.mark || '-'} |`);
  L.push('');
  return L.join('\n');
}

function projections() {
  const { reg, prov } = loadSource();
  const v = validate(reg, { markIds: new Set(Object.keys(prov.marks).filter((k) => prov.marks[k].status === 'cleared')) });
  if (v.length) throw new Error('registry invalid:\n  ' + v.join('\n  '));
  const wire = buildWire(reg, prov);
  return {
    wire,
    files: {
      [OUT.wire]: JSON.stringify(wire) + '\n',
      [OUT.terminal]: buildTerminal(wire),
      [OUT.assets]: buildAssetsDoc(prov),
      [OUT.table]: buildTable(wire),
    },
  };
}

function main(argv) {
  const unknown = argv.filter((a) => !['--check', '--report'].includes(a));
  if (unknown.length) { process.stderr.write(`unknown argument: ${unknown[0]}\n`); return 2; }
  let p;
  try { p = projections(); } catch (e) { process.stderr.write(`sync-brand: ${e.message}\n`); return 1; }
  if (argv.includes('--report')) {
    const { wire } = p;
    const srcReg = JSON.parse(fs.readFileSync(path.join(SRC, 'registry.json'), 'utf8'));
    const inert = srcReg.harnesses.reduce((n, h) => n + ((h.match && h.match.ua) || []).filter((u) => !u.verified).length, 0);
    const markBytes = Buffer.byteLength(JSON.stringify(wire.marks));
    process.stdout.write(`harnesses ${wire.harnesses.length}, providers ${wire.providers.length}, marks ${Object.keys(wire.marks).length} (${markBytes} bytes), inert UA tokens ${inert}, wire bytes ${Buffer.byteLength(p.files[OUT.wire])}, etag ${wire.etag}\n`);
    return 0;
  }
  const stale = [];
  for (const [file, text] of Object.entries(p.files)) {
    let cur = null;
    try { cur = fs.readFileSync(file, 'utf8'); } catch (e) { /* missing counts as stale */ }
    if (cur !== text) stale.push(path.relative(ROOT, file));
  }
  if (argv.includes('--check')) {
    if (stale.length) { process.stderr.write(`sync-brand --check: stale: ${stale.join(', ')} (run: node scripts/sync-brand.js)\n`); return 1; }
    process.stdout.write(`sync-brand --check: ${Object.keys(p.files).length} projections current\n`);
    return 0;
  }
  for (const [file, text] of Object.entries(p.files)) { fs.mkdirSync(path.dirname(file), { recursive: true }); fs.writeFileSync(file, text); }
  process.stdout.write(`sync-brand: wrote ${Object.keys(p.files).length} files (${stale.length} changed)\n`);
  return 0;
}

if (require.main === module) process.exit(main(process.argv.slice(2)));
module.exports = { projections, ansiFor, main };
