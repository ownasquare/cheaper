'use strict';
// Spec 009 T020 (FR-001 to FR-003, FR-026; contract C1): the shared info icon, read from the SOURCE of dashboard.html.
//
// WHY THIS EXISTS. The dashboard grew eight info icons one at a time, each with its own markup: a 20 px button whose edge
// was a divider colour (1.27:1 on the light card, so it could not be found by its edge), a panel 8.5em high that cut a
// sentence off, no way to reach the panel with the keyboard, no name on the panel, and no Esc. Contract C1 gives them one
// shape: a real button beside the label with a name (aria-label of at least 8 characters), `aria-expanded` and
// `aria-controls`, and a panel (`class="info-pop"`) that is a keyboard stop (`tabindex="0"`), a `role="group"` with a name,
// at most 14rem high and scrolling. This test checks that for every icon in the file, including the ones whose markup is
// built in a script string, and it fails when a new icon is added without a name or a panel. The browser half (Enter, Space,
// Esc, focus, three refreshes, the 24 px box) is tests/e2e/ui-pattern.spec.js.
//
// Pure file reads: no server, no browser.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const DASH_PATH = path.join(__dirname, '..', 'assets', 'gateway', 'app', 'dashboard.html');
const html = fs.readFileSync(DASH_PATH, 'utf8');

// Every `<button ... class="info-btn" ...>i</button>` in the file. A start tag may be split over several string pieces in a
// script (`'...' + id + '...'`), so the tag is read up to its `>i</button>` end, whatever sits between.
function iconButtons(src) {
  const out = [];
  const re = /<button\s[^>]*class="info-btn"[\s\S]*?>i<\/button>/g;
  let m;
  while ((m = re.exec(src)) !== null) out.push(m[0]);
  return out;
}
function panels(src) {
  const out = [];
  const re = /<div class="info-pop[^"]*"[\s\S]*?(?=>)/g;
  let m;
  while ((m = re.exec(src)) !== null) out.push(m[0]);
  return out;
}
// The part of aria-controls that is fixed text: `feat-info-' + id` has the prefix `feat-info-`.
function controlsPrefix(btn) {
  const m = /aria-controls="([^"]*)"/.exec(btn);
  return m ? m[1].replace(/'[\s\S]*$/, '') : null;
}
// Returns a list of problems; empty means the contract holds. Used on the real file and on planted copies.
function problems(src) {
  const p = [];
  const btns = iconButtons(src);
  const pans = panels(src);
  btns.forEach((b, i) => {
    const tag = `icon ${i + 1} (${(/id="([^"]+)"/.exec(b) || /data-[\w-]+="?/.exec(b) || ['?'])[0]})`;
    const label = /aria-label="([^"]*)"/.exec(b);
    if (!label) p.push(`${tag}: no aria-label`);
    // A label that is built from a name in a script ("About ' + esc(f.label) + '") has a fixed prefix and a variable part.
    else if (!/'\s*\+/.test(label[1]) && label[1].length < 8) p.push(`${tag}: its name "${label[1]}" is shorter than 8 characters`);
    if (!/aria-expanded=/.test(b)) p.push(`${tag}: no aria-expanded`);
    const pre = controlsPrefix(b);
    if (!pre) { p.push(`${tag}: no aria-controls`); return; }
    if (!pans.some((x) => x.includes(`id="${pre}`))) p.push(`${tag}: no panel with id "${pre}"`);
    if (!/class="info-btn"/.test(b)) p.push(`${tag}: not an info-btn`);
  });
  pans.forEach((x) => {
    const id = (/id="([^"]+)"/.exec(x) || ['', '?'])[1];
    if (!/tabindex="0"/.test(x)) p.push(`panel ${id}: not a keyboard stop (tabindex="0")`);
    if (!/role="group"/.test(x)) p.push(`panel ${id}: no role="group"`);
    if (!/aria-label="[^"]{8,}|aria-label="[^"]*'\s*\+/.test(x)) p.push(`panel ${id}: no name`);
  });
  return p;
}

test('every info icon in dashboard.html has a name, aria-expanded, aria-controls and a panel with a keyboard stop, a role and a name', () => {
  assert.deepStrictEqual(problems(html), []);
});

test('the file holds at least the eight icons of today and the basis line\'s new one, each with its own panel', () => {
  const btns = iconButtons(html);
  const kinds = new Set(btns.map((b) => (/id="(\w+)"/.exec(b) || /(data-[\w-]+)=/.exec(b))[1]));
  for (const k of ['featuresInfoBtn', 'spInfoBtn', 'lsInfoBtn', 'data-info', 'data-ev-info', 'data-ev-sinfo', 'data-ev-iinfo', 'data-ev-cinfo', 'data-pop']) {
    assert.ok(kinds.has(k), `the icon "${k}" is not found: the scan read ${[...kinds].join(', ')}`);
  }
  assert.ok(btns.length >= 9, `${btns.length} icons read`);
  assert.ok(panels(html).length >= 9, `${panels(html).length} panels read`);
});

test('the shared pieces exist: one click handler for data-pop, and Esc closes the open panel and returns the focus', () => {
  assert.match(html, /closest\('button\[data-pop\]'\)/, 'no shared handler for data-pop icons');
  const esc = /ev\.key !== 'Escape'[\s\S]{0,900}?\.focus\(\)/.exec(html);
  assert.ok(esc, 'no Esc handler that puts the focus back on the icon');
  assert.match(esc[0], /\.click\(\)/, 'Esc must press the icon, so each older handler keeps its own remembered state');
});

test('the style is the file\'s: 24 px box, an edge that reaches 3:1 (muted, not the divider), a 14rem panel', () => {
  const css = html.replace(/\/\*[\s\S]*?\*\//g, '');
  assert.match(css, /\.info-btn\{[^}]*width:24px;height:24px/);
  assert.match(css, /\.info-btn\{[^}]*border:1px solid var\(--muted\)/);
  assert.match(css, /\.info-pop\{[^}]*max-height:14rem;overflow:auto/);
  assert.match(css, /\.info-pop:focus-visible\{/, 'the panel is a keyboard stop and needs a visible focus ring');
});

test('a panel opened by the user is not closed by a refresh: the feature rows remember it and the list is written only when it changed', () => {
  assert.match(html, /var featInfoOpen = \{\};/);
  assert.match(html, /featInfoOpen\[info\.getAttribute\('data-info'\)\] = !pop\.hidden;/);
  assert.match(html, /if \(fh !== featPrevHtml \|\|/, 'renderFeatures rebuilds identical markup on every refresh');
});

test('the spent bar no longer carries the class of the savings-profile box', () => {
  assert.ok(!/class="an-eb sp"/.test(html), 'the bar is still class "sp"');
  assert.match(html, /<i class="an-eb spd"><\/i>/);
  assert.match(html, /\.an-eb\.spd\{/);
  // `.sp` is the profile box (padding and a bottom margin of 12px); a bar that wore it hung 12px above its base line.
  assert.match(html, /\.sp\{border:1px solid var\(--line\);border-radius:10px;padding:8px 12px 12px;margin:10px 0 12px;/);
});

test('planted faults are caught: an icon without a name, a panel that is not a keyboard stop, an icon with no panel', () => {
  // The instrument runs on the real file first: it finds buttons, so a clean result above is not an empty scan.
  assert.ok(iconButtons(html).length >= 9);

  const noName = html.replace('aria-label="What this basis line means and how it was counted">i</button>', '>i</button>');
  assert.notStrictEqual(noName, html, 'the plant landed');
  assert.ok(problems(noName).some((x) => /no aria-label/.test(x)), 'an unnamed icon is reported');

  const shortName = html.replace('aria-label="What the savings profiles do">i</button>', 'aria-label="Info">i</button>');
  assert.notStrictEqual(shortName, html);
  assert.ok(problems(shortName).some((x) => /shorter than 8 characters/.test(x)), 'a name of 4 characters is reported');

  const noStop = html.replace('id="basisInfo" tabindex="0"', 'id="basisInfo"');
  assert.notStrictEqual(noStop, html);
  assert.ok(problems(noStop).some((x) => /panel basisInfo: not a keyboard stop/.test(x)), 'a panel without tabindex is reported');

  const noPanel = html.replace('id="basisInfo" tabindex="0" role="group"', 'id="elsewhere" tabindex="0" role="group"');
  assert.notStrictEqual(noPanel, html);
  assert.ok(problems(noPanel).some((x) => /no panel with id "basisInfo"/.test(x)), 'an icon whose panel is gone is reported');

  const extra = html + '<button type="button" class="info-btn" aria-expanded="false" aria-controls="x1">i</button>';
  assert.notStrictEqual(extra, html);
  assert.ok(problems(extra).some((x) => /no aria-label/.test(x)), 'a new icon with no name is reported');
});
