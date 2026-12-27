'use strict';
// First check of the shared token file docs/design/ui-tokens.json (spec 009, FR-005, contract C3, task T002).
//
// WHY THIS EXISTS. The dashboard, the printed report, the website and the desktop app each held their own
// colour values, and they drifted (the website's dark "muted" text was 4.2:1 on its card until the dashboard
// was fixed; the report's paper values still differ). One file now says what each role is in each theme, which
// pairs of roles must reach 4.5:1 (text) or 3:1 (rings, marks), and which name each surface uses. This test
// pins three things: the file is complete and its pairs reach their ratios, the dashboard's four theme blocks
// give the file's values, and a wrong value anywhere is caught (the planted-value tests at the bottom).
//
// DIFFERENCES. Where the dashboard really differs from the file, the difference stands in
// DASHBOARD_DIFFERENCES below with the value the dashboard has. Lane A's task T020 (2026-12-26) put the file's value
// into dashboard.html and EMPTIED that list; the test also fails when a listed entry is no longer
// true, so the list can neither hide a new difference nor go stale. REPORT_DIFFERENCES does the same for
// report.html (paper values), which T063 settles. Pure file reads: no server, no browser.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..', '..');
const TOKENS_PATH = path.join(ROOT, 'docs', 'design', 'ui-tokens.json');
const DASH_PATH = path.join(ROOT, 'cli', 'assets', 'gateway', 'app', 'dashboard.html');
const REPORT_PATH = path.join(ROOT, 'cli', 'assets', 'gateway', 'app', 'report.html');

// The dashboard now gives every value of the file (T020), so nothing differs. A new difference must be listed here with
// the value the dashboard has (kind 'value': the dashboard has `dashboard`, the file has another; kind 'missing': the
// dashboard has no such variable); the entry is then checked against the page and fails when it goes stale.
const DASHBOARD_DIFFERENCES = [];
// Sizes of the info icon (contract C1): a 24 px box, a 14rem panel and, for the edge, a colour that reaches 3:1 on the
// card. `--line` is a quiet divider (1.27:1 on the light card, so it is not a pair in the file); the edge is `--muted`.
const DASHBOARD_SIZES = [
  { what: 'info-btn box', want: /\.info-btn\{[^}]*width:24px;height:24px/ },
  { what: 'info-pop max-height', want: /\.info-pop\{[^}]*max-height:14rem/ },
  { what: 'info-btn edge', want: /\.info-btn\{[^}]*border:1px solid var\(--muted\)/ },
];
// The printed report's own values (its paper look); T063 decides which side moves.
const REPORT_DIFFERENCES = [
  { role: 'bg', theme: 'light', report: '#ffffff' },
  { role: 'bg', theme: 'dark', report: '#0b0b0d' },
  { role: 'card', theme: 'light', report: '#fafafb' },
  { role: 'card', theme: 'dark', report: '#121216' },
  { role: 'line', theme: 'light', report: '#e2e2e8' },
  { role: 'line', theme: 'dark', report: '#232329' },
  { role: 'text', theme: 'light', report: '#16161a' },
  { role: 'muted', theme: 'light', report: '#5f5f6b' },
  { role: 'bad', theme: 'dark', report: '#f87171' },
  { role: 'warn', theme: 'light', report: '#8a5a00' },
];

const HEX = /^#[0-9a-f]{6}$/;

function lum(hex) {
  const h = hex.replace('#', '');
  const lin = [0, 2, 4].map((i) => {
    const v = parseInt(h.slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2];
}
function ratio(a, b) {
  const x = lum(a), y = lum(b);
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

function stripComments(s) { return s.replace(/\/\*[\s\S]*?\*\//g, ''); }
function vars(body) {
  const out = {};
  const re = /(--[\w-]+)\s*:\s*(#[0-9a-fA-F]{3,6})/g;
  let m;
  while ((m = re.exec(body))) out[m[1]] = m[2].toLowerCase();
  return out;
}
function firstBlock(css, selectorRegex) {
  const m = new RegExp(selectorRegex + '\\s*\\{([^}]*)\\}').exec(css);
  return m ? vars(m[1]) : null;
}
// The dashboard's four layers: dark default, OS light, explicit light, explicit dark.
function dashboardLayers(html) {
  const css = stripComments(html);
  return {
    'dark default': { theme: 'dark', vars: firstBlock(css, ':root') },
    'OS light': { theme: 'light', vars: firstBlock(css, ':root:not\\(\\[data-theme="dark"\\]\\)') },
    'explicit light': { theme: 'light', vars: firstBlock(css, ':root\\[data-theme="light"\\]') },
    'explicit dark': { theme: 'dark', vars: firstBlock(css, ':root\\[data-theme="dark"\\]') },
  };
}
function reportLayers(html) {
  const css = stripComments(html);
  return {
    'explicit light': { theme: 'light', vars: firstBlock(css, ':root\\[data-theme="light"\\]') },
    'explicit dark': { theme: 'dark', vars: firstBlock(css, ':root\\[data-theme="dark"\\]') },
  };
}

// Returns a list of problems; empty means the file is sound. Used on the real file and on planted copies.
function fileProblems(tok) {
  const p = [];
  const names = Object.keys(tok.roles || {});
  if (names.length < 16) p.push(`only ${names.length} roles`);
  for (const r of names) {
    for (const th of ['light', 'dark']) {
      if (!HEX.test(String((tok.roles[r] || {})[th]))) p.push(`role ${r} has no valid ${th} value`);
    }
  }
  if (!Array.isArray(tok.pairs) || tok.pairs.length < 10) p.push('too few pairs');
  for (const pr of tok.pairs || []) {
    if (!tok.roles[pr.fg] || !tok.roles[pr.bg]) { p.push(`pair ${pr.fg}/${pr.bg} names an unknown role`); continue; }
    if (![3, 4.5].includes(pr.min)) p.push(`pair ${pr.fg}/${pr.bg} has min ${pr.min}`);
    for (const th of ['light', 'dark']) {
      const r = ratio(tok.roles[pr.fg][th], tok.roles[pr.bg][th]);
      if (r < pr.min) p.push(`${th}: ${pr.fg} ${tok.roles[pr.fg][th]} on ${pr.bg} ${tok.roles[pr.bg][th]} is ${r.toFixed(2)}:1, needs ${pr.min}`);
      if (Math.abs(r - pr[th]) > 0.011) p.push(`${th}: stored ratio ${pr[th]} for ${pr.fg}/${pr.bg} is not the computed ${r.toFixed(2)}`);
    }
  }
  for (const [state, def] of Object.entries(tok.states || {})) {
    for (const [k, v] of Object.entries(def)) {
      if (['text', 'surface', 'edge', 'ring'].includes(k) && !tok.roles[v]) p.push(`state ${state}.${k} names unknown role ${v}`);
    }
  }
  for (const surf of ['dashboard', 'report', 'web', 'desktop']) {
    for (const r of Object.keys((tok.names || {})[surf] || {})) if (!tok.roles[r]) p.push(`names.${surf} maps unknown role ${r}`);
  }
  for (const r of names) if (!(tok.names.dashboard || {})[r]) p.push(`role ${r} has no dashboard name`);
  return p;
}

// Compares one surface's layers with the file. Returns problems; `differences` lists what is allowed to differ.
function surfaceProblems(tok, surface, layers, differences, key) {
  const p = [];
  const map = tok.names[surface];
  for (const [layer, def] of Object.entries(layers)) {
    if (!def.vars) { p.push(`${layer}: block not found`); continue; }
    for (const [role, name] of Object.entries(map)) {
      const want = tok.roles[role][def.theme];
      const actual = def.vars[name];
      const diff = differences.find((d) => d.role === role && d.theme === def.theme);
      if (diff) {
        const stated = diff.kind === 'missing' ? undefined : diff[key];
        if (actual !== stated) p.push(`${layer}: ${name} is ${actual} but the list of differences says ${stated}`);
        if (stated === want) p.push(`${layer}: the difference for ${role} equals the file (${want}): remove it from the list`);
      } else if (actual !== want) {
        p.push(`${layer}: ${name} (${role}) is ${actual}, the file says ${want}`);
      }
    }
  }
  return p;
}

const tokens = JSON.parse(fs.readFileSync(TOKENS_PATH, 'utf8'));
const dashHtml = fs.readFileSync(DASH_PATH, 'utf8');
const reportHtml = fs.readFileSync(REPORT_PATH, 'utf8');

test('every role has two valid values, every pair reaches its ratio, and the stored ratios are the computed ones', () => {
  assert.deepStrictEqual(fileProblems(tokens), []);
  assert.ok(Object.keys(tokens.roles).length >= 16, 'the file holds the roles of contract C3');
  assert.ok(tokens.pairs.length >= 20, 'the pairs were read');
});

test('the sizes of contract C3 are in the file', () => {
  const s = tokens.sizes;
  assert.deepStrictEqual(s.space_px, [4, 8, 12, 16, 24, 32]);
  assert.deepStrictEqual(s.radius_px, [8, 12]);
  assert.strictEqual(s.target_px, 24);
  assert.strictEqual(s.panel_max_height, '14rem');
  assert.deepStrictEqual(s.text_rem, [0.72, 0.82, 0.95, 1.6]);
  for (const st of ['default', 'hover', 'focus', 'pressed', 'selected', 'disabled', 'loading', 'error']) {
    assert.ok(tokens.states[st], `state ${st} is described`);
  }
});

test('the dashboard defines every colour variable the name map knows, in all four theme layers', () => {
  const layers = dashboardLayers(dashHtml);
  assert.strictEqual(Object.keys(layers).length, 4);
  const mapped = new Set(Object.values(tokens.names.dashboard));
  for (const [layer, def] of Object.entries(layers)) {
    assert.ok(def.vars, `${layer} block found`);
    // A colour the dashboard defines and the file does not name would escape every check.
    for (const name of Object.keys(def.vars)) assert.ok(mapped.has(name), `${layer}: ${name} is not in names.dashboard`);
    assert.ok(Object.keys(def.vars).length >= 13, `${layer}: ${Object.keys(def.vars).length} variables read`);
  }
});

test('the dashboard theme blocks give the values of the file (differences are only those listed)', () => {
  const problems = surfaceProblems(tokens, 'dashboard', dashboardLayers(dashHtml), DASHBOARD_DIFFERENCES, 'dashboard');
  assert.deepStrictEqual(problems, []);
});

test('the sizes of the info icon in the dashboard are the file\'s (24 px box, 14rem panel, an edge that reaches 3:1)', () => {
  const css = stripComments(dashHtml);
  assert.strictEqual(tokens.sizes.target_px, 24);
  assert.strictEqual(tokens.sizes.panel_max_height, '14rem');
  for (const d of DASHBOARD_SIZES) assert.ok(d.want.test(css), `${d.what} is not the file's value`);
  // The edge colour is a role of the file and reaches 3:1 on the card in both themes (muted on card is a 4.5 pair).
  for (const th of ['light', 'dark']) {
    assert.ok(ratio(tokens.roles.muted[th], tokens.roles.card[th]) >= 3, `${th}: the info icon edge reaches 3:1`);
    assert.ok(ratio(tokens.roles.line[th], tokens.roles.card[th]) < 3, `${th}: the line colour stays a decorative divider, not an edge`);
  }
});

test('the dashboard has no difference left: the list T002 started with is empty', () => {
  assert.deepStrictEqual(DASHBOARD_DIFFERENCES, []);
});

test('the printed report gives the values of the file except the listed paper values', () => {
  const problems = surfaceProblems(tokens, 'report', reportLayers(reportHtml), REPORT_DIFFERENCES, 'report');
  assert.deepStrictEqual(problems, []);
});

test('a planted wrong value is caught: a role value, a pair, a state, a dashboard colour', () => {
  const clone = () => JSON.parse(JSON.stringify(tokens));

  const a = clone();
  a.roles.muted.dark = '#4a4a50'; // too dark on the dark card: pair fails and the dashboard differs
  assert.ok(fileProblems(a).some((x) => /muted/.test(x)), 'low contrast is reported');
  assert.ok(surfaceProblems(a, 'dashboard', dashboardLayers(dashHtml), DASHBOARD_DIFFERENCES, 'dashboard').some((x) => /--muted/.test(x)), 'the dashboard no longer matches');

  const b = clone();
  b.roles.text.light = 'red';
  assert.ok(fileProblems(b).some((x) => /role text has no valid light value/.test(x)), 'a non-hex value is reported');

  const c = clone();
  c.pairs[0].min = 7;
  assert.ok(fileProblems(c).some((x) => /min 7/.test(x)), 'a pair with an invented limit is reported');

  const d = clone();
  d.states.hover.surface = 'nonexistent';
  assert.ok(fileProblems(d).some((x) => /unknown role nonexistent/.test(x)), 'a state naming no role is reported');

  const planted = dashHtml.replace('--green:#047857;', '--green:#047858;');
  assert.notStrictEqual(planted, dashHtml, 'the plant landed');
  assert.ok(surfaceProblems(tokens, 'dashboard', dashboardLayers(planted), DASHBOARD_DIFFERENCES, 'dashboard').some((x) => /--green/.test(x)), 'a changed dashboard colour is reported');

  const stale = DASHBOARD_DIFFERENCES.concat([{ role: 'text', theme: 'dark', kind: 'value', dashboard: '#f2f2f5' }]);
  assert.ok(surfaceProblems(tokens, 'dashboard', dashboardLayers(dashHtml), stale, 'dashboard').some((x) => /remove it from the list/.test(x)), 'a stale difference is reported');
});

test('the checker itself runs on the real file: a green result is not a vacuous one', () => {
  assert.strictEqual(ratio('#000000', '#ffffff').toFixed(1), '21.0');
  assert.ok(ratio('#777777', '#ffffff') < 4.5, 'a known low pair fails the limit');
  assert.ok(Object.keys(dashboardLayers(dashHtml)['dark default'].vars).length > 0);
});
