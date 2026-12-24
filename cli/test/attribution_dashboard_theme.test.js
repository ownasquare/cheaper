'use strict';
// Feature evidence on the dashboard: the theme contract and the structural promises (hidden unless advertised, kept
// out of the slices other tests lift, existing pins intact). Light and dark are separate contracts: contrast is
// computed in every one of the page's four token layers, not assumed from one of them.

const test = require('node:test');
const assert = require('node:assert');
const D = require('./helpers/attr_dashboard_driver');

function lum(hex) {
  let h = hex.replace('#', '');
  if (h.length === 3) h = h.split('').map((c) => c + c).join('');
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
function tokens(block) { const o = {}; for (const m of block.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{3,8})/g)) o[m[1]] = m[2]; return o; }
function layers() {
  const css = D.CSS, pick = (re, what) => { const m = re.exec(css); assert.ok(m, `the ${what} token layer is missing`); return tokens(m[1]); };
  return {
    'dark (:root)': pick(/:root\{([^}]*)\}/, 'dark default'),
    'OS light': pick(/@media \(prefers-color-scheme: light\)\{\s*:root:not\(\[data-theme="dark"\]\)\{([^}]*)\}/, 'OS light'),
    'explicit light': pick(/:root\[data-theme="light"\]\{([^}]*)\}/, 'explicit light'),
    'explicit dark': pick(/:root\[data-theme="dark"\]\{([^}]*)\}/, 'explicit dark'),
  };
}

test('the contrast instrument itself: black on white is 21, a known 4.48 pair fails 4.5 (a positive and a negative control)', () => {
  assert.strictEqual(Math.round(contrast('#000000', '#ffffff') * 10) / 10, 21);
  assert.ok(contrast('#777777', '#ffffff') < 4.5 && contrast('#777777', '#ffffff') > 4.4);
});

test('all four theme layers: chip and strip text is readable on both surfaces, and every icon tone is visible on both', () => {
  const L = layers();
  assert.strictEqual(Object.keys(L).length, 4);
  for (const [name, t] of Object.entries(L)) {
    for (const k of ['bg', 'card', 'text', 'muted', 'green', 'blue', 'amber', 'red', 'red-fg', 'line']) assert.ok(t[k], `${name} lacks --${k}`);
    for (const [fg, bg] of [['text', 'bg'], ['text', 'card'], ['muted', 'bg'], ['muted', 'card']]) {
      assert.ok(contrast(t[fg], t[bg]) >= 4.5, `${name}: --${fg} on --${bg} is ${contrast(t[fg], t[bg]).toFixed(2)}:1, under 4.5:1`);
    }
    for (const fg of ['green', 'blue', 'amber', 'red-fg', 'muted']) for (const bg of ['bg', 'card']) {
      assert.ok(contrast(t[fg], t[bg]) >= 3, `${name}: icon --${fg} on --${bg} is ${contrast(t[fg], t[bg]).toFixed(2)}:1, under 3:1`);
    }
  }
});

test('the css block uses the page\'s tokens only: no hex colour, no opacity (a row is never dimmed), no rgba outside one shadow', () => {
  const css = D.cssBlock().replace(/\/\*[\s\S]*?\*\//g, '');
  assert.ok(css.length > 3000);
  assert.ok(!/#[0-9a-fA-F]{3,8}\b/.test(css), 'a hard-coded hex colour');
  assert.ok(!/opacity/.test(css), 'opacity would dim a row');
  const rgba = css.match(/rgba?\([^)]*\)/g) || [];
  assert.ok(rgba.length <= 1 && rgba.every((x) => /^rgba\(0,0,0,/.test(x)), 'only the tooltip shadow may use rgba');
  assert.ok(!/profile/i.test(css) && !/profile/i.test(D.jsBlock()), 'the word "profile" belongs to the savings-profiles lane');
});

test('everything new is hidden until /healthz advertises it, and the block is read only on a strict true', () => {
  for (const id of ['evSummary', 'evImpact', 'evChats']) assert.ok(new RegExp(`id="${id}" hidden></div>`).test(D.HTML), `${id} starts hidden`);
  const js = D.jsBlock();
  assert.ok(js.includes("api('/healthz')") && js.includes('j.attribution === true'));
  for (const seam of ["typeof attrOnTab === 'function'", "typeof attrRowExtra === 'function'", "typeof attrAfterList === 'function'", "typeof attrLayerCell === 'function'"]) {
    assert.strictEqual(D.JS.split(seam).length - 1, 1, `${seam} appears exactly once, at its seam`);
  }
  assert.ok(/initFeaturesUi\(\);\n {2}attrInit\(\);\n\}\)\(\);/.test(D.JS), 'one start-up call, after the features tab');
  assert.strictEqual(D.JS.split('attrInit();').length - 1, 1, 'attrInit() is called from exactly one place');
});

test('the block stays out of the slice other tests lift, and the pins on the existing tab code are intact', () => {
  assert.ok(!D.featBlock().includes('ATTRIBUTION'), 'html.test.js lifts the Features block into a scope that has only esc()');
  assert.ok(D.JS.indexOf('/* ATTRIBUTION:BEGIN */') > D.JS.indexOf('// ---------- Tab routing'));
  assert.ok(D.HTML.includes("var TABS = ['dashboard', 'reports', 'logs', 'monitor', 'features'];"));
  assert.ok(D.HTML.includes("if (name === 'features') refreshFeatures();"));
  assert.strictEqual((D.HTML.match(/class="tabs"/g) || []).length, 1);
  const pane = /<section class="tabpane" id="tab-features">[\s\S]*?<\/section>/.exec(D.HTML)[0];
  assert.ok(!/\$\d|Saver|Pro\b|per month|\/mo\b|upgrade/i.test(pane), 'the features pane quotes no price');
});

test('no evidence sentence in the block pairs the stem "sav" with an estimate', () => {
  const strings = D.jsBlock().match(/'(?:[^'\\\n]|\\.)*'/g) || [];
  const bad = strings.filter((s) => /\bsav/i.test(s));
  assert.deepStrictEqual(bad, [], 'a string literal in the evidence block uses the stem "sav"');
  assert.ok(strings.length > 300, 'the scan inspected the block\'s strings');
});
