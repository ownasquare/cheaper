'use strict';
// What the npm package ships of the brand system, and what the terminal surfaces carry.
//
// The dashboard is served by the gateway out of this package, so the logo marks DO ship, once,
// inside assets/gateway/app/brand_registry.json (with the licence notice beside them). What must
// not ship is a second copy: the raw SVG sources, their provenance ledger and the build-time
// tooling are repository-only. The terminal, the chat line and the plugin never draw a logo, so
// the data they load holds a monogram per entity and nothing else.
const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');
const { spawnSync } = require('child_process');

const CLI = path.join(__dirname, '..');

function packList() {
  const r = spawnSync('npm', ['pack', '--dry-run', '--json', '--ignore-scripts'], { cwd: CLI, encoding: 'utf8', timeout: 120000 });
  assert.equal(r.status, 0, 'npm pack --dry-run must run: ' + String(r.stderr).slice(0, 300));
  const j = JSON.parse(r.stdout);
  return j[0].files.map((f) => f.path);
}

test('the package ships the one wire registry and its licence notice, and no second copy of the marks', () => {
  const files = packList();
  assert.ok(files.length >= 100, `the pack listing was read (${files.length} files)`);
  for (const must of ['assets/gateway/app/brand_registry.json', 'assets/gateway/app/brand_core.js', 'src/brand/marks/THIRD-PARTY-NOTICES.md', 'src/peek/marks.data.js', 'src/brand.js']) {
    assert.ok(files.includes(must), `${must} ships`);
  }
  const leaked = files.filter((f) => /^src\/brand\/marks\/.+\.svg$/.test(f) || f === 'src/brand/marks/PROVENANCE.json' || f === 'src/brand/registry.json' || /^src\/brand\/(sanitize|validate)\.js$/.test(f));
  assert.deepEqual(leaked, [], 'raw mark sources, the provenance ledger and the build tooling stay in the repository');
});

test('a calibrated control: an svg under src/brand/marks would be caught by the same filter', () => {
  const sample = ['src/brand/marks/foo.svg', 'src/brand/marks/THIRD-PARTY-NOTICES.md'];
  assert.deepEqual(sample.filter((f) => /^src\/brand\/marks\/.+\.svg$/.test(f)), ['src/brand/marks/foo.svg']);
});

test('the terminal data is a monogram and a label per entity, never a path', () => {
  const data = require('../src/peek/marks.data');
  const rows = Object.values(data.harness).concat(Object.values(data.provider));
  assert.ok(rows.length >= 65, `inspected ${rows.length} terminal entries`);
  for (const r of rows) {
    assert.deepEqual(Object.keys(r).sort(), ['l', 'm'], 'only a label and a monogram');
    assert.match(r.m, /^[A-Z0-9]{2}$/);
  }
  const text = JSON.stringify(data);
  assert.ok(!/"d"\s*:|<svg|viewBox|M\d+[ ,.]\d/.test(text), 'no svg path data in the terminal projection');
});

test('the logo marks are limited to the HTML surfaces the owner approved', () => {
  const reg = require('../assets/gateway/app/brand_registry.json');
  assert.deepEqual(reg.marksPolicy.surfaces, ['dashboard', 'report', 'web']);
  const ids = Object.keys(reg.marks);
  assert.ok(ids.length >= 30, `inspected ${ids.length} marks`);
  for (const id of ids) {
    for (const s of reg.marks[id].s || reg.marksPolicy.surfaces) assert.ok(reg.marksPolicy.surfaces.includes(s), `${id} is shown on ${s}`);
  }
});
