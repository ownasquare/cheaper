'use strict';
// Shared driver for the feature-evidence dashboard tests (cli/test/attribution_dashboard_*.test.js).
//
// Like layer_savings_panel.test.js and html.test.js, the tests execute the page's OWN functions: they are lifted
// out of dashboard.html by name and evaluated against a small fake DOM, so renaming or deleting one fails loudly.
// ATTR_DASHBOARD_HTML points the driver at a mutated copy of the page (the mutation driver in
// scripts/attribution_dashboard_mutation_check.py uses it to prove each named test can go red).

process.env.TZ = 'UTC';                       // date strings in the tests are computed with the same local-date helper
const fs = require('fs');
const path = require('path');
const assert = require('node:assert');

const APP = path.join(__dirname, '..', '..', 'assets', 'gateway', 'app');
const HTML_PATH = process.env.ATTR_DASHBOARD_HTML || path.join(APP, 'dashboard.html');
const HTML = fs.readFileSync(HTML_PATH, 'utf8');
const BEGIN = '/* ATTRIBUTION:BEGIN */';
const END = '/* ATTRIBUTION:END */';

function blocks(re) {
  const out = [];
  let m;
  while ((m = re.exec(HTML)) !== null) if (m[1].trim()) out.push(m[1]);
  return out.join('\n');
}
const JS = blocks(/<script(?![^>]*\btype\s*=\s*["']application\/json["'])[^>]*>([\s\S]*?)<\/script>/gi);
const CSS = blocks(/<style[^>]*>([\s\S]*?)<\/style>/gi);

function fnSource(name, src) {
  src = src || JS;
  const needle = `function ${name}(`;
  const i = src.indexOf(needle);
  assert.ok(i >= 0, `dashboard.html no longer declares function ${name}()`);
  assert.strictEqual(src.lastIndexOf(needle), i, `dashboard.html declares function ${name}() more than once`);
  let depth = 0;
  for (let j = src.indexOf('{', i); j < src.length; j++) {
    if (src[j] === '{') depth++;
    else if (src[j] === '}' && --depth === 0) return src.slice(i, j + 1);
  }
  return assert.fail(`function ${name}() has unbalanced braces`);
}
function varSource(name) {
  const needle = `var ${name} = `;
  const i = JS.indexOf(needle);
  assert.ok(i >= 0, `dashboard.html no longer declares var ${name}`);
  const m = /;[ \t]*(?:\/\/[^\n]*)?\n/.exec(JS.slice(i));
  assert.ok(m, `var ${name} has no statement terminator`);
  return JS.slice(i, i + m.index + 1);
}
function between(src, a, b, what) {
  const i = src.indexOf(a);
  const j = src.indexOf(b, i + 1);
  assert.ok(i >= 0 && j > i, `${what} is missing from dashboard.html`);
  assert.strictEqual(src.lastIndexOf(a), i, `${what} appears more than once`);
  return src.slice(i, j);
}
const jsBlock = () => between(JS, BEGIN, END, 'the ATTRIBUTION javascript block');
const cssBlock = () => between(CSS, BEGIN, END, 'the ATTRIBUTION css block');
const featBlock = () => between(JS, '// ---------- Features tab', '// ---------- Tab routing', 'the Features tab block');

// A fake element good enough for the page's evidence code. innerHTML writes are counted (so "markup replaced only
// when changed" is assertable) and every id="..." in written markup becomes addressable, like in a browser.
function fakeDom() {
  const els = Object.create(null);
  function mk(id, hidden) {
    let html = '';
    const e = { id, hidden: !!hidden, textContent: '', writes: 0, handlers: {}, attrs: {}, scrolled: 0, rows: [] };
    Object.defineProperty(e, 'innerHTML', { get: () => html, set: (v) => { html = String(v); e.writes++; ids(html); } });
    e.addEventListener = (t, f) => { (e.handlers[t] = e.handlers[t] || []).push(f); };
    e.setAttribute = (k, v) => { e.attrs[k] = String(v); };
    e.getAttribute = (k) => (k in e.attrs ? e.attrs[k] : null);
    e.querySelectorAll = () => e.rows;
    e.closest = () => null;
    e.scrollIntoView = () => { e.scrolled++; };
    e.appendChild = (c) => { e.appended = (e.appended || []).concat(c); };
    els[id] = e;
    return e;
  }
  function ids(html) {
    const re = /<[a-z][^>]*?\sid="([^"]+)"[^>]*>/g;
    let m;
    while ((m = re.exec(html)) !== null) if (!els[m[1]]) mk(m[1], /\shidden(?=[\s>])/.test(m[0]));
  }
  const document = { getElementById: (id) => els[id] || null, addEventListener() {} };
  return { document, els, mk, ids };
}

const ok = (b) => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(b) });
const bad = (status) => Promise.resolve({ ok: false, status: status || 500, json: () => Promise.resolve({}) });

// The page's pure helpers plus the ATTRIBUTION block, evaluated against a fake page. `routes` maps a path prefix to
// a body, a status number, or a function(path) returning either; anything unmatched is a 404.
function attrPage(opts) {
  opts = opts || {};
  const dom = opts.dom || fakeDom();
  const calls = { api: [], lsRender: 0, showTab: [], refreshFeatures: 0 };
  const store = Object.assign({}, opts.storage || {});
  const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
  const routes = opts.routes || {};
  const api = (p, init) => {
    calls.api.push({ path: p, init });
    const key = Object.keys(routes).sort((a, b) => b.length - a.length).find((k) => p.indexOf(k) === 0);
    if (key === undefined) return bad(404);
    let r = routes[key];
    if (typeof r === 'function') r = r(p, init);
    if (r instanceof Error) return Promise.reject(r);
    return typeof r === 'number' ? bad(r) : ok(r);
  };
  const location = { hash: opts.hash || '' };
  const names = ['esc', 'num', 'money', 'tokenCount', 'seconds', 'currentTab'].map((n) => fnSource(n)).join('\n\n');
  // The plain words the page copies from cli/src/plain_reasons.js (spec 009 FR-038): the drawer reads them for the stand-down rows.
  const plain = between(JS, '/* PLAIN_BEGIN */', '/* PLAIN_END */', 'the PLAIN words block');
  // The helpers that move internal names under "Technical details" (spec 009 FR-091), written at the head of the Features block.
  const tech = between(JS, 'var TECH_RE', 'function featureControlHtml', 'the Technical details helpers');
  const block = jsBlock();
  const fnNames = Array.from(block.matchAll(/^ {2}function (\w+)\(/gm)).map((m) => m[1]);
  const src = `${varSource('TABS')}\nfunction lsRender(){ calls.lsRender++; }\nfunction showTab(n){ calls.showTab.push(n); }\n`
    + `function refreshFeatures(){ calls.refreshFeatures++; return Promise.resolve(); }\n`
    + `${names}\n${plain}\n${tech}\n${opts.extra || ''}\n${block}\nreturn { fn: { ${fnNames.join(', ')} },`
    + ` get: function(n){ return eval(n); }, set: function(n, v){ eval(n + ' = v'); } };`;
  const run = new Function('document', 'api', 'location', 'localStorage', 'calls', 'setInterval', 'window', src);
  const m = run(dom.document, api, location, localStorage, calls, () => 0, opts.window || {});
  return Object.assign({ dom, calls, store, location, localStorage }, m);
}

// The canonical fixture is renamed by the design critic (working -> contributing, saving -> meaningful, modest -> minor,
// ranking.profile -> ranking.rank_by). Loading maps the old names to the new ones, so a copy made before or after the
// rename gives the same rows.
const CODE_RENAME = { saving: 'meaningful', modest: 'minor' };
function renamed(fx) {
  fx.features.forEach((f) => {
    if (f.verdict && f.verdict.family === 'working') f.verdict.family = 'contributing';
    if (f.verdict && CODE_RENAME[f.verdict.code]) f.verdict.code = CODE_RENAME[f.verdict.code];
  });
  if (fx.ranking && fx.ranking.profile) { fx.ranking.rank_by = fx.ranking.profile === 'balanced' ? 'value' : fx.ranking.profile; delete fx.ranking.profile; }
  return fx;
}
// The critic also retired the stem "sav" from any sentence that holds an estimate. An older copy of the fixture still
// carries the old server caveat, so the scrub below makes it the new wording (idempotent on a new copy).
function worded(fx) {
  fx.features.forEach((f) => {
    if (!f.verdict) return;
    if (Array.isArray(f.verdict.caveats)) f.verdict.caveats = f.verdict.caveats.map((c) => String(c).replace(/^Savings are estimates/, 'Figures are estimates'));
    if (/^Estimated between/.test(f.verdict.label || '')) f.verdict.label = 'Estimated reduction of 0.4% to 4.9% of API-equivalent spend (a price range; estimator error is not included).';
  });
  return fx;
}
const FIXTURE = worded(renamed(JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'fixtures', 'attribution-features-dashboard.json'), 'utf8'))));
const clone = (o) => JSON.parse(JSON.stringify(o));

module.exports = { HTML, JS, CSS, APP, HTML_PATH, BEGIN, END, fnSource, varSource, between, jsBlock, cssBlock, featBlock,
  fakeDom, attrPage, ok, bad, FIXTURE, clone };
