'use strict';
// Regression tests for scripts/render-changelog.js and its "## Unreleased" handling.
//
// WHY THESE EXIST. CHANGELOG.md has carried a "## Unreleased" section since db7be20
// (2026-12-15). The renderer required EVERY "## " heading to be "## <semver> — <date>", so
// `node scripts/render-changelog.js --check` exited 2 on every run from then on and could
// no longer tell a stale page from a fresh one. The renderer now skips that one heading by
// its exact name. These tests pin both halves of that change: the section is skipped, AND
// the strictness the renderer was written for (a mis-formed heading must not silently drop
// a release from the public page) is still there for everything else.
//
// The renderer's own testing hooks (--changelog / --page) point it at temp copies, so no
// tracked file and no sibling repository is read or written. The only real input is
// cli/package.json, which the renderer cross-checks against the newest release, so the
// fixtures take their newest version from it.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync } = require('child_process');

const SCRIPT = path.join(__dirname, '..', '..', 'scripts', 'render-changelog.js');
const VERSION = require('../package.json').version;

// Same markers as the renderer. If they ever drift, every test below exits 2 with "the
// generated region markers are missing", which is loud, not a pass.
const BEGIN = '<!-- BEGIN GENERATED RELEASES: cheaper-app/scripts/render-changelog.js -->';
const END = '<!-- END GENERATED RELEASES -->';
const PAGE = `<html>\n<body>\nchrome above\n${BEGIN}\nOLD CONTENT\n${END}\nchrome below\n</body>\n</html>\n`;

const UNRELEASED_NOTE = 'UNRELEASED-ONLY-MARKER must never reach the public page.';

function changelog({ before = '', unreleased = null, between = '' } = {}) {
  return [
    '# Changelog',
    '',
    'Fixture intro paragraph.',
    '',
    before,
    unreleased === null ? '' : `## Unreleased\n\n### Added\n- ${unreleased}\n`,
    `## ${VERSION} — 2026-08-19`,
    '',
    'Newest release summary.',
    '',
    '- First released bullet.',
    '',
    between,
    '## 0.0.1 — 2026-08-01',
    '',
    'Oldest release summary.',
    '',
    '- Oldest bullet.',
    '',
  ].join('\n');
}

function scratch() {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-render-changelog-'));
}

function run(args) {
  const r = spawnSync(process.execPath, [SCRIPT, ...args], { encoding: 'utf8' });
  return { code: r.status, out: r.stdout || '', err: r.stderr || '' };
}

// Write `md` and a fresh page into a temp dir; return their paths and a helper to render.
function fixture(md) {
  const dir = scratch();
  const cl = path.join(dir, 'CHANGELOG.md');
  const page = path.join(dir, 'changelog.html');
  fs.writeFileSync(cl, md);
  fs.writeFileSync(page, PAGE);
  return { dir, cl, page, args: ['--changelog', cl, '--page', page] };
}

test('an "## Unreleased" section is skipped: the page renders and --check passes', () => {
  const f = fixture(changelog({ unreleased: UNRELEASED_NOTE }));
  const write = run(f.args);
  assert.strictEqual(write.code, 0, write.err);
  const html = fs.readFileSync(f.page, 'utf8');
  // Non-empty companions: the page really holds the release entries, so the
  // "marker is absent" assertion below cannot pass over an empty render.
  assert.ok(html.includes(`<h2>${VERSION}`), 'the newest release is on the page');
  assert.ok(html.includes('Oldest bullet.'), 'the oldest release is on the page');
  assert.ok(!html.includes('UNRELEASED-ONLY-MARKER'), 'unreleased notes are not published');
  assert.ok(html.includes('chrome above') && html.includes('chrome below'), 'page chrome is preserved');
  const check = run(['--check', ...f.args]);
  assert.strictEqual(check.code, 0, check.err);
  assert.match(check.out, /up to date/);
});

test('the page is byte-identical with and without the Unreleased section', () => {
  const withSection = fixture(changelog({ unreleased: UNRELEASED_NOTE }));
  const without = fixture(changelog());
  assert.strictEqual(run(withSection.args).code, 0);
  assert.strictEqual(run(without.args).code, 0);
  const a = fs.readFileSync(withSection.page, 'utf8');
  const b = fs.readFileSync(without.page, 'utf8');
  assert.ok(a.length > PAGE.length, 'something was rendered');
  assert.strictEqual(a, b);
});

test('a second "## Unreleased" heading is still exit 2', () => {
  const f = fixture(changelog({ unreleased: UNRELEASED_NOTE, before: '## Unreleased\n\n- an earlier one\n' }));
  const r = run(f.args);
  assert.strictEqual(r.code, 2);
  assert.match(r.err, /second "## Unreleased"/);
});

test('"## Unreleased" placed after a release is still exit 2', () => {
  const f = fixture(changelog({ between: '## Unreleased\n\n- misplaced\n' }));
  const r = run(f.args);
  assert.strictEqual(r.code, 2);
  assert.match(r.err, /must come before the first release/);
});

test('any other non-release heading is still exit 2 (the strictness is not weakened)', () => {
  for (const heading of ['## Notes', '## unreleased', '## Unreleased soon', '## 0.9.0 - 2026-09-01']) {
    const f = fixture(changelog({ before: `${heading}\n\n- something\n` }));
    const r = run(f.args);
    assert.strictEqual(r.code, 2, `${heading}: ${r.err}`);
    assert.match(r.err, /release heading does not match/, heading);
  }
});

test('a stale page is still reported (exit 1) while an Unreleased section is present', () => {
  const f = fixture(changelog({ unreleased: UNRELEASED_NOTE }));
  assert.strictEqual(run(f.args).code, 0);
  fs.writeFileSync(f.cl, fs.readFileSync(f.cl, 'utf8').replace('First released bullet.', 'First released bullet, edited.'));
  const r = run(['--check', ...f.args]);
  assert.strictEqual(r.code, 1, r.err);
  assert.match(r.err, /STALE PAGE/);
});

test('an Unreleased section with no release after it is still "no release entries" (exit 2)', () => {
  const dir = scratch();
  const cl = path.join(dir, 'CHANGELOG.md');
  const page = path.join(dir, 'changelog.html');
  fs.writeFileSync(cl, '# Changelog\n\nFixture intro paragraph.\n\n## Unreleased\n\n- only this\n');
  fs.writeFileSync(page, PAGE);
  const r = run(['--changelog', cl, '--page', page]);
  assert.strictEqual(r.code, 2);
  assert.match(r.err, /no release entries found/);
});
