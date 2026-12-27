'use strict';
// Spec 009 T063 (FR-087, SC-015): what the dashboard prints.
//
// Paper has no icons and no presses, so a section that is closed on screen must still be in the printed page, and the three
// panels that carry honest figures (the basis line, the price line, the period marks) must print under their line. A browser
// prints what the cascade lets it show, so this test works that out from the page's own `@media print` rules: for every element
// that is hidden in the markup, would a print rule force it visible? A rule that is deleted or loosened makes a named element
// disappear from the paper, and the test fails with its id. The planted-mutation cases below prove it can fail.
//
// What this does NOT prove: that a browser lays the page out well on paper. tests/e2e/paper.spec.js makes a real PDF of each
// tab with `page.pdf()` and reads its text; that spec was written and syntax-checked, and has not been run (see the document
// docs/ui/2026-12-26-period-marks-and-paper.md).

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const APP = path.join(__dirname, '..', 'assets', 'gateway', 'app');
const DASHBOARD = fs.readFileSync(path.join(APP, 'dashboard.html'), 'utf8');

// The body of every `@media print{...}` block, braces balanced.
function printBlocks(css) {
  const out = [];
  let i = 0;
  while ((i = css.indexOf('@media print', i)) >= 0) {
    const open = css.indexOf('{', i);
    let depth = 0, j = open;
    for (; j < css.length; j++) {
      if (css[j] === '{') depth++;
      else if (css[j] === '}' && --depth === 0) break;
    }
    out.push(css.slice(open + 1, j));
    i = j;
  }
  return out;
}

// Every rule of those blocks that sets `display`, in source order: { sel, display, important }. Only the page's <style> text is read
// (a comment in the markup may say "@media print" too), and comments are taken out first.
function displayRules(html) {
  const css = [...html.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/g)].map((m) => m[1]).join('\n');
  const rules = [];
  for (const raw of printBlocks(css)) {
    const block = raw.replace(/\/\*[\s\S]*?\*\//g, '');
    const re = /([^{}]+)\{([^{}]*)\}/g;
    let m;
    while ((m = re.exec(block)) !== null) {
      const d = /(?:^|;)\s*display\s*:\s*([a-z-]+)\s*(!important)?/.exec(m[2]);
      if (!d) continue;
      for (const sel of m[1].split(',')) rules.push({ sel: sel.trim(), display: d[1], important: !!d[2] });
    }
  }
  return rules;
}

// An element, as far as the rules above need it: its classes, its attributes and whether the markup hides it.
function elements(html) {
  const out = [];
  const re = /<([a-z0-9]+)\b([^>]*)>/gi;
  let m;
  while ((m = re.exec(html)) !== null) {
    const attrs = {};
    for (const a of m[2].matchAll(/([a-zA-Z-]+)(?:="([^"]*)")?/g)) attrs[a[1]] = a[2] === undefined ? '' : a[2];
    out.push({ tag: m[1], classes: (attrs.class || '').split(/\s+/).filter(Boolean), attrs, hidden: 'hidden' in attrs });
  }
  return out;
}

// A selector of the forms the print rules use: `.cls`, `.cls[attr]`, `[attr]`. Returns its specificity or -1.
function match(sel, el) {
  const m = /^(\.[\w-]+)?(?:\[([\w-]+)\])?$/.exec(sel);
  if (!m || (!m[1] && !m[2])) return -1;
  if (m[1] && !el.classes.includes(m[1].slice(1))) return -1;
  if (m[2] && !(m[2] in el.attrs)) return -1;
  return (m[1] ? 1 : 0) + (m[2] ? 1 : 0);
}

// Is the element on the paper? Rules that say `display` with !important decide, the most specific first, the later one on a tie;
// with none, the markup's own `hidden` decides.
function printed(el, rules) {
  let best = null;
  rules.forEach((r, k) => {
    const s = match(r.sel, el);
    if (s < 0 || !r.important) return;
    if (!best || s >= best.s) best = { s, display: r.display, k };
  });
  return best ? best.display !== 'none' : !el.hidden;
}

const hiddenBodies = (html) => elements(html).filter((e) => e.classes.includes('acc-b') && e.hidden);
const panels = (html) => elements(html).filter((e) => e.classes.includes('info-pop'));

test('paper: every section that is closed on screen is on the paper', () => {
  const rules = displayRules(DASHBOARD);
  const closed = hiddenBodies(DASHBOARD);
  assert.ok(closed.length >= 6, `the page has ${closed.length} closed sections; the check looked at too few`);
  const lost = closed.filter((e) => !printed(e, rules)).map((e) => e.attrs.id);
  assert.deepStrictEqual(lost, [], 'a closed section would be missing from the paper: ' + lost);
  // And the open ones are never lost either.
  const open = elements(DASHBOARD).filter((e) => e.classes.includes('acc-b') && !e.hidden);
  assert.ok(open.length >= 2);
  assert.deepStrictEqual(open.filter((e) => !printed(e, rules)).map((e) => e.attrs.id), []);
});

test('paper: the basis line, the price line and the period marks print under their line; no other panel does, and no icon does', () => {
  const rules = displayRules(DASHBOARD);
  const all = panels(DASHBOARD);
  assert.ok(all.length >= 8, `looked at ${all.length} panels`);
  const mustPrint = all.filter((e) => 'data-print' in e.attrs);
  assert.ok(mustPrint.some((e) => e.attrs.id === 'basisInfo'), 'the basis explanation is marked for paper');
  assert.deepStrictEqual(mustPrint.filter((e) => !printed(e, rules)).map((e) => e.attrs.id), [], 'a marked panel is missing from the paper');
  assert.deepStrictEqual(all.filter((e) => !('data-print' in e.attrs) && printed(e, rules)).map((e) => e.attrs.id), [], 'a panel that is not marked prints');
  const icon = { classes: ['info-btn'], attrs: { type: 'button' }, hidden: false };
  assert.strictEqual(printed(icon, rules), false, 'an icon cannot be pressed on paper');
  // The panels built by the page's own code carry the mark too, so they print when they are on the page.
  assert.match(DASHBOARD, /class="info-pop" id="pmOld"[^>]*data-print hidden>/, 'the old chats');
  assert.match(DASHBOARD, /class="info-pop" id="provInfo"[^>]*data-print hidden>/, 'the price line');
  assert.match(DASHBOARD, /class="info-pop" id="pm' \+ i \+ '"[^>]*data-print hidden>/, 'a period mark');
});

test('paper: a deleted print rule is caught, by the id of what it would drop', () => {
  const noSections = DASHBOARD.replace(/\.acc-b\[hidden\]\{display:block !important;\}/, '');
  assert.notStrictEqual(noSections, DASHBOARD, 'the mutation did not change the page, so it proves nothing');
  const lost = hiddenBodies(noSections).filter((e) => !printed(e, displayRules(noSections))).map((e) => e.attrs.id);
  assert.ok(lost.includes('acc-spark') && lost.includes('acc-unpriced'), 'the mutation was not seen: ' + lost);
  const noMarks = DASHBOARD.replace(/\.info-pop\[data-print\]\{[^}]*\}/, '');
  assert.notStrictEqual(noMarks, DASHBOARD);
  const dropped = panels(noMarks).filter((e) => 'data-print' in e.attrs && !printed(e, displayRules(noMarks))).map((e) => e.attrs.id);
  assert.ok(dropped.includes('basisInfo'), 'the basis explanation would vanish from paper unseen: ' + dropped);
});

test('paper: the one section that is drawn when it is first opened is drawn before printing, and closed again after', () => {
  const click = /closest\('button\.acc-t\[data-acc\]'\)[\s\S]*?\n  \}\);/.exec(DASHBOARD)[0];
  const deferred = [...click.matchAll(/data-acc'\) === '(\w+)'/g)].map((m) => m[1]);
  assert.deepStrictEqual(deferred, ['spark'], 'a section is drawn only on its first opening: ' + deferred);
  const before = /addEventListener\('beforeprint', function\(\)\{[\s\S]*?\n  \}\);/.exec(DASHBOARD);
  assert.ok(before, 'no beforeprint handler');
  assert.match(before[0], /getElementById\('acc-spark'\)/);
  assert.match(before[0], /b\.hidden = false/, 'the section is opened so the chart has a width');
  assert.match(before[0], /renderSpark\(lastData\)/, 'and drawn');
  assert.match(DASHBOARD, /addEventListener\('afterprint', function\(\)\{ if \(printedSpark\)\{ printedSpark\.hidden = true;/, 'and closed again afterwards');
});
