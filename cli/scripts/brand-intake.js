#!/usr/bin/env node
'use strict';
// Owner intake for brand marks: validate an upstream SVG with the strict sanitiser, write
// the canonical file to src/brand/marks/<id>.svg and record its provenance.
//
//   node scripts/brand-intake.js --manifest <manifest.json>
//
// The manifest (kept in the caller's scratch space; its facts are copied into
// src/brand/marks/PROVENANCE.json, which is the durable record) is
//   { "packs":  { "<packId>": { name, version, tarballUrl, tarballSha256, tarballIntegrity,
//                               licence, licenceUrl, copyright, homepage, termsNote, downloadedAt } },
//     "ownerNote": "<the owner's words that authorise the download>",
//     "approvedAt": "YYYY-MM-DD",
//     "approvedFor": ["dashboard", "report", "web"],
//     "marks": [ { id, brand, pack, packFile, file (absolute path to the upstream svg), usage? } ] }
//
// An agent cannot approve a mark: the script refuses to run without an ownerNote, and it
// writes that note verbatim into every mark's record. Nothing is downloaded here: the caller
// supplies files that already exist on disk, and the pack record says where they came from.

const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { parseMark, toCanonical } = require('../src/brand/sanitize');

const MARKS_DIR = path.join(__dirname, '..', 'src', 'brand', 'marks');
const sha = (buf) => crypto.createHash('sha256').update(buf).digest('hex');

function main(argv) {
  const i = argv.indexOf('--manifest');
  if (i < 0 || !argv[i + 1]) { process.stderr.write('usage: brand-intake.js --manifest <manifest.json>\n'); return 2; }
  const man = JSON.parse(fs.readFileSync(argv[i + 1], 'utf8'));
  if (!man.ownerNote || typeof man.ownerNote !== 'string') { process.stderr.write('refused: the manifest has no ownerNote; only the owner can approve a mark\n'); return 2; }
  if (!Array.isArray(man.approvedFor) || !man.approvedFor.length) { process.stderr.write('refused: approvedFor is empty\n'); return 2; }
  const provPath = path.join(MARKS_DIR, 'PROVENANCE.json');
  const prov = fs.existsSync(provPath) ? JSON.parse(fs.readFileSync(provPath, 'utf8')) : { schema: 1, packs: {}, marks: {} };
  Object.assign(prov.packs, man.packs || {});
  fs.mkdirSync(MARKS_DIR, { recursive: true });
  let written = 0;
  for (const m of man.marks) {
    if (!/^[a-z0-9][a-z0-9-]{0,31}$/.test(m.id)) throw new Error(`bad mark id: ${m.id}`);
    if (!prov.packs[m.pack]) throw new Error(`mark ${m.id}: unknown pack ${m.pack}`);
    const raw = fs.readFileSync(m.file);
    let parsed;
    try { parsed = parseMark(raw.toString('utf8')); } catch (e) { throw new Error(`mark ${m.id}: ${e.message}`); }
    const canon = toCanonical(parsed);
    fs.writeFileSync(path.join(MARKS_DIR, `${m.id}.svg`), canon);
    prov.marks[m.id] = {
      brand: m.brand,
      pack: m.pack,
      packFile: m.packFile,
      sourceUrl: m.sourceUrl || `${prov.packs[m.pack].tarballUrl}#${m.packFile}`,
      checkedOn: man.approvedAt,
      terms: `${prov.packs[m.pack].licence} (${prov.packs[m.pack].licenceUrl}); ${prov.packs[m.pack].copyright}; no trademark rights granted`,
      originalBytes: raw.length,
      originalSha256: sha(raw),
      file: `${m.id}.svg`,
      bytes: Buffer.byteLength(canon),
      sha256: sha(Buffer.from(canon)),
      usage: m.usage || 'nominative-identification',
      rights: 'The pack licence covers the file as distributed. The logo itself is a trademark of its owner and is shown only to identify that tool by name. Not affiliated with or endorsed by the owner.',
      approvedByOwner: true,
      approvedAt: man.approvedAt,
      ownerNote: man.ownerNote,
      approvedFor: man.approvedFor,
      status: 'cleared',
    };
    written += 1;
  }
  const sorted = { schema: 1, packs: prov.packs, marks: Object.fromEntries(Object.keys(prov.marks).sort().map((k) => [k, prov.marks[k]])) };
  fs.writeFileSync(provPath, JSON.stringify(sorted, null, 2) + '\n');
  process.stdout.write(`intake: ${written} mark(s) written, ${Object.keys(sorted.marks).length} in PROVENANCE.json\n`);
  return 0;
}

if (require.main === module) process.exit(main(process.argv.slice(2)));
module.exports = { main };
