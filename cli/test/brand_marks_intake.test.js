'use strict';
// G7: the brand-mark intake. A mark is data, so the sanitiser must reject everything that is
// not a plain filled path, and every committed mark must be canonical, within budget and
// backed by a complete, owner-approved provenance record.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const { parseMark, parseCanonical, toCanonical, toWire, MarkError, MAX_BYTES } = require('../src/brand/sanitize');

const MARKS = path.join(__dirname, '..', 'src', 'brand', 'marks');
const GOOD = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="currentColor" fill-rule="evenodd"><title>Synthetic</title><path d="M3 3h18v18H3z"/></svg>';
const wrap = (inner, rootExtra = '') => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"${rootExtra}>${inner}</svg>`;

test('a plain path mark parses, canonicalises and compiles to numbers and strings only', () => {
  const m = parseMark(GOOD);
  assert.equal(m.viewBox, '0 0 24 24');
  assert.equal(m.evenodd, true);
  assert.equal(m.title, 'Synthetic');
  assert.deepEqual(m.paths, ['M3 3h18v18H3z']);
  assert.deepEqual(toWire(m), { vb: '0 0 24 24', d: ['M3 3h18v18H3z'], eo: 1 });
  assert.equal(parseCanonical(toCanonical(m)).paths[0], 'M3 3h18v18H3z');
});

test('intake drops presentational noise but strict mode refuses it', () => {
  const noisy = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="1em" height="1em" style="flex:none" fill="currentColor"><path d="M1 1h2v2z"/></svg>';
  assert.deepEqual(parseMark(noisy).paths, ['M1 1h2v2z']);
  assert.throws(() => parseCanonical(noisy), MarkError);
});

const HOSTILE = {
  script: wrap('<script>alert(1)</script><path d="M1 1h2v2z"/>'),
  style: wrap('<style>*{fill:red}</style><path d="M1 1h2v2z"/>'),
  foreignObject: wrap('<foreignObject><div/></foreignObject><path d="M1 1h2v2z"/>'),
  image: wrap('<image href="https://example.test/x.png"/><path d="M1 1h2v2z"/>'),
  use: wrap('<use href="#a"/><path d="M1 1h2v2z"/>'),
  mask: wrap('<mask id="m"><path d="M1 1h2v2z"/></mask>'),
  clipPath: wrap('<clipPath id="c"><path d="M1 1h2v2z"/></clipPath>'),
  gradient: wrap('<linearGradient id="g"><stop offset="0"/></linearGradient><path d="M1 1h2v2z"/>'),
  group: wrap('<g><path d="M1 1h2v2z"/></g>'),
  idAttr: wrap('<path id="x" d="M1 1h2v2z"/>'),
  onload: wrap('<path d="M1 1h2v2z" onload="x()"/>'),
  externalHref: wrap('<path d="M1 1h2v2z" href="https://example.test/"/>'),
  xlink: wrap('<path d="M1 1h2v2z" xlink:href="#a"/>'),
  dataUri: wrap('<path d="M1 1h2v2z" fill="data:text/plain,x"/>'),
  urlFill: wrap('<path d="M1 1h2v2z" fill="url(#g)"/>'),
  importText: wrap('<title>@import</title><path d="M1 1h2v2z"/>'),
  doctype: '<!DOCTYPE svg [<!ENTITY a "b">]>' + wrap('<path d="M1 1h2v2z"/>'),
  entity: wrap('<path d="M1 1h2v2z"/>&amp;'),
  comment: wrap('<!-- x --><path d="M1 1h2v2z"/>'),
  noViewBox: '<svg xmlns="http://www.w3.org/2000/svg"><path d="M1 1h2v2z"/></svg>',
  badNs: '<svg xmlns="http://example.test/svg" viewBox="0 0 24 24"><path d="M1 1h2v2z"/></svg>',
  badFill: wrap('<path d="M1 1h2v2z" fill="#ff0000"/>'),
  scriptInPath: wrap('<path d="M1 1h2v2zjavascript:x"/>'),
  pathGrammar: wrap('<path d="M1 1 <b>"/>'),
  noPath: wrap('<title>Empty</title>'),
  oversize: wrap(`<path d="${'M1 1h2v2z '.repeat(900)}"/>`),
};

for (const [name, svg] of Object.entries(HOSTILE)) {
  test(`hostile mark is rejected: ${name}`, () => {
    assert.throws(() => parseMark(svg), MarkError, name);
    assert.throws(() => parseCanonical(svg), MarkError, name);
  });
}

test('the hostile fixture count is a floor, so an emptied list cannot pass', () => {
  assert.ok(Object.keys(HOSTILE).length >= 20);
});

const prov = JSON.parse(fs.readFileSync(path.join(MARKS, 'PROVENANCE.json'), 'utf8'));
const files = fs.readdirSync(MARKS).filter((f) => f.endsWith('.svg')).sort();

test('every committed mark is canonical, within budget, hashed and approved', () => {
  assert.ok(files.length >= 30, `inspected ${files.length} mark files`);
  assert.deepEqual(files.map((f) => f.replace(/\.svg$/, '')), Object.keys(prov.marks).sort(), 'files and PROVENANCE.json list the same marks');
  for (const f of files) {
    const id = f.replace(/\.svg$/, '');
    const text = fs.readFileSync(path.join(MARKS, f), 'utf8');
    assert.ok(Buffer.byteLength(text) <= MAX_BYTES, `${id} within ${MAX_BYTES} bytes`);
    const m = parseCanonical(text);
    assert.equal(toCanonical(m), text, `${id} is byte-canonical`);
    const rec = prov.marks[id];
    assert.equal(rec.sha256, crypto.createHash('sha256').update(text).digest('hex'), `${id} hash matches the record`);
    assert.equal(rec.bytes, Buffer.byteLength(text));
    assert.equal(rec.approvedByOwner, true, `${id} approved by the owner`);
    assert.equal(rec.status, 'cleared');
    assert.ok(typeof rec.ownerNote === 'string' && rec.ownerNote.length > 40, `${id} carries the owner's words`);
    assert.ok(Array.isArray(rec.approvedFor) && rec.approvedFor.length > 0);
    assert.ok(/^[0-9a-f]{64}$/.test(rec.originalSha256), `${id} records the original hash`);
    assert.ok(rec.packFile && prov.packs[rec.pack], `${id} names its pack and file`);
    const pack = prov.packs[rec.pack];
    for (const k of ['name', 'version', 'tarballUrl', 'tarballSha256', 'licence', 'licenceUrl', 'termsNote']) assert.ok(pack[k], `${rec.pack}.${k}`);
    assert.ok(/^https:\/\//.test(pack.tarballUrl), 'source URLs are https links recorded as text, never fetched');
  }
});

test('a synthetic mark proves a mark is data: same parser, same wire shape, no vendor artwork', () => {
  const synth = fs.readFileSync(path.join(__dirname, 'fixtures', 'brand', 'synthetic-mark.svg'), 'utf8');
  const w = toWire(parseCanonical(synth));
  assert.equal(w.vb, '0 0 24 24');
  assert.ok(w.d.length === 2);
});
