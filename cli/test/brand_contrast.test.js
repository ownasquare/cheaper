'use strict';
// G9: WCAG contrast of the brand tile text, computed (never asserted by hand) for every integer
// hue in both themes from the SAME constants brand_core.css() emits, plus the brand token pairs
// from the registry. A tile whose text fails the floor fails here.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const core = require('../assets/gateway/app/brand_core.js');
const wire = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'assets', 'gateway', 'app', 'brand_registry.json'), 'utf8'));
core.init(wire);

function hslToRgb(h, s, l) {
  s /= 100; l /= 100;
  const k = (n) => (n + h / 30) % 12;
  const a = s * Math.min(l, 1 - l);
  const f = (n) => l - a * Math.max(-1, Math.min(k(n) - 3, Math.min(9 - k(n), 1)));
  return [f(0), f(8), f(4)].map((v) => Math.round(v * 255));
}
function lum(rgb) {
  const c = rgb.map((v) => { const x = v / 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); });
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}
const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x); return (hi + 0.05) / (lo + 0.05); };
const hex = (s) => [1, 3, 5].map((i) => parseInt(s.slice(i, i + 2), 16));

function sweep(theme) {
  let min = Infinity, at = -1, n = 0;
  for (let h = 0; h < 360; h++) {
    const c = core.tileColors(h, theme).hsl;
    const r = ratio(hslToRgb(...c.fg), hslToRgb(...c.bg));
    n++;
    if (r < min) { min = r; at = h; }
  }
  return { min, at, n };
}

test('tile text is at least 4.5:1 for every hue, light and dark', () => {
  for (const theme of ['light', 'dark']) {
    const s = sweep(theme);
    assert.equal(s.n, 360, 'inspected every integer hue');
    assert.ok(s.min >= 4.5, `${theme}: minimum ${s.min.toFixed(2)}:1 at hue ${s.at}`);
    // the design's measured floors, so a palette edit that loses margin is noticed
    assert.ok(s.min >= (theme === 'light' ? 4.7 : 7.2), `${theme} margin ${s.min.toFixed(2)}`);
  }
});

test('the contrast instrument can fail: a deliberately dark tile text is caught', () => {
  const bad = ratio(hslToRgb(200, 38, 20), hslToRgb(200, 38, 20));
  assert.ok(bad < 4.5, 'same colour on itself is 1:1');
  const worse = ratio(hslToRgb(60, 60, 70), hslToRgb(60, 60, 92));
  assert.ok(worse < 4.5, 'a low-contrast pair is below the floor');
});

test('brand token pairs from the registry meet the contrast they are used at', () => {
  const c = wire.brand.colors;
  assert.ok(ratio(hex(c.light.accentText), hex('#ffffff')) >= 4.5, 'light accentText on white');
  assert.ok(ratio(hex('#ffffff'), hex(c.light.accentText)) >= 4.5, 'white label on light accentText');
  assert.ok(ratio(hex(c.dark.accent), hex('#0a0a0c')) >= 7, 'dark accent on the dark page');
  assert.ok(ratio(hex(c.dark.onAccent), hex(c.dark.accent)) >= 7, 'dark onAccent on accent');
  assert.ok(ratio(hex(c.light.accent), hex('#ffffff')) >= 3, 'light accent is a fill and large-text colour only (3:1)');
});

test('the unknown tile inherits the page text colour, so it is never lower contrast than the label beside it', () => {
  assert.match(core.css('dashboard'), /\.bm\.unk\{[^}]*color:inherit/);
});
