'use strict';
// The dashboard's "Token-saving layers" panel: what trim, delta and hoist kept out of requests.
//
// The panel's rules are the closing tagline's rules (cli/test/tagline_layers.test.js), restated for
// a page that stays open and refreshes:
//   1. It is its OWN panel, last in the Dashboard tab and hidden until the gateway has layer rows, so
//      it can never displace a painted panel (the page's own layout-shift rule for late blocks).
//   2. Nothing is added: no total row, no figure that is the sum of two layers, and nothing that
//      is added to a routing figure. Each layer carries its own basis label.
//   3. A dollar value only when it is trustworthy; otherwise a dash with the reason on hover.
//   4. A failed refresh keeps the last good figures and says so; before any good one the panel
//      stays out of the page entirely.
//
// As with html.test.js, the page's real functions are lifted out of dashboard.html and evaluated,
// so renaming or deleting one fails here loudly instead of silently skipping the check.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const APP = path.join(__dirname, '..', 'assets', 'gateway', 'app');
const HTML = fs.readFileSync(path.join(APP, 'dashboard.html'), 'utf8');

function scriptText(html) {
  const re = /<script(?![^>]*\btype\s*=\s*["']application\/json["'])[^>]*>([\s\S]*?)<\/script>/gi;
  const out = [];
  let m;
  while ((m = re.exec(html)) !== null) if (m[1].trim()) out.push(m[1]);
  return out.join('\n');
}
const JS = scriptText(HTML);

function fnSource(name) {
  const needle = `function ${name}(`;
  const i = JS.indexOf(needle);
  assert.ok(i >= 0, `dashboard.html no longer declares function ${name}()`);
  assert.strictEqual(JS.lastIndexOf(needle), i, `dashboard.html declares function ${name}() more than once`);
  let depth = 0;
  for (let j = JS.indexOf('{', i); j < JS.length; j++) {
    if (JS[j] === '{') depth++;
    else if (JS[j] === '}' && --depth === 0) return JS.slice(i, j + 1);
  }
  assert.fail(`function ${name}() has unbalanced braces`);
}
function varSource(name) {
  const needle = `var ${name} = `;
  const i = JS.indexOf(needle);
  assert.ok(i >= 0, `dashboard.html no longer declares var ${name}`);
  assert.strictEqual(JS.lastIndexOf(needle), i, `dashboard.html declares var ${name} more than once`);
  const m = /;[ \t]*(?:\/\/[^\n]*)?\n/.exec(JS.slice(i));
  assert.ok(m, `var ${name} has no statement terminator`);
  return JS.slice(i, i + m.index + 1);
}

const PAGE_FNS = ['num', 'esc', 'tokenCount', 'money'];
const PANEL_FNS = ['lsNn', 'lsNormalize', 'lsRowHtml', 'lsHtml', 'lsRender', 'fetchLayerSavingsPanel'];
const PANEL_VARS = ['LS_PATH', 'LS_BASES', 'LS_MIN_USD', 'lsLast', 'lsStale', 'lsInfoOpen', 'lsBound', 'lsPrevHtml'];

// A fake element good enough for the panel: innerHTML, hidden, a click listener, and attributes.
function fakeEl() {
  const el = { innerHTML: '', hidden: true, handlers: [], attrs: {} };
  el.addEventListener = (type, fn) => { if (type === 'click') el.handlers.push(fn); };
  el.setAttribute = (k, v) => { el.attrs[k] = v; };
  return el;
}

function panel(apiImpl) {
  const el = fakeEl();
  const pop = fakeEl(); pop.hidden = true;
  const btn = fakeEl();
  const doc = { getElementById: (id) => (id === 'layerSavings' ? el : id === 'lsInfo' ? pop : id === 'lsInfoBtn' ? btn : null) };
  const src = PANEL_VARS.map(varSource).join('\n') + '\n'
    + PAGE_FNS.concat(PANEL_FNS).map(fnSource).join('\n\n')
    + '\nreturn { lsNormalize: lsNormalize, lsHtml: lsHtml, lsRender: lsRender,'
    + ' fetchLayerSavingsPanel: fetchLayerSavingsPanel,'
    + ' state: function(){ return { last: lsLast, stale: lsStale, infoOpen: lsInfoOpen }; },'
    + ' setLast: function(n){ lsLast = n; } };';
  const api = apiImpl || (() => Promise.resolve({ ok: false, status: 404 }));
  const mod = new Function('document', 'api', src)(doc, api);
  return Object.assign(mod, { el, pop, btn, doc });
}

const row = (over) => Object.assign({ events: 3, tokens_avoided: 12400, tokens_spent: 0, dollars_avoided: 0.09,
  calls_avoided: 0, events_unpriced: 0, bases: ['gross_cache_read'] }, over);
const body = (layers) => ({ events: { layers } });
const okResp = (b) => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(b) });

// ---- markup and placement ---------------------------------------------------------------

test('the panel exists, starts hidden, and is the LAST block in the Dashboard tab', () => {
  const at = HTML.indexOf('id="layerSavings"');
  assert.ok(at > 0, 'the panel container is missing');
  assert.match(HTML.slice(at - 40, at + 60), /class="panel" id="layerSavings" hidden>/);
  assert.ok(at > HTML.indexOf('id="analyticsWrap"'), 'it must come after the analytics block');
  assert.ok(at < HTML.indexOf('id="tab-reports"'), 'it must stay inside the Dashboard tab');
  const after = HTML.slice(at + 'id="layerSavings"'.length, HTML.indexOf('id="tab-reports"'));
  assert.ok(!/<div class="panel"/.test(after), 'no other panel may follow it in the tab');
});

test('the panel has no total row: nothing in it is a sum across layers', () => {
  const p = panel();
  const html = p.lsHtml(p.lsNormalize(body({ trim: row(), hoist: row({ bases: ['net_cache_estimate'] }) })), false, false);
  assert.ok(html.length > 0);
  assert.ok(!/\btotal\b/i.test(html), 'a total would blend the layers');
});

// ---- lsNormalize ------------------------------------------------------------------------

test('lsNormalize: bad shapes are not ok, and a shadow row (nothing avoided or spent) claims nothing', () => {
  const p = panel();
  for (const bad of [null, undefined, 5, 'x', {}, { events: null }, { events: {} }, { events: { layers: [] } }, { events: { layers: 'x' } }]) {
    assert.strictEqual(p.lsNormalize(bad).ok, false, JSON.stringify(bad));
  }
  const r = p.lsNormalize(body({ terminate_shadow: row({ tokens_avoided: 0 }) }));
  assert.deepStrictEqual([r.ok, r.rows.length], [true, 0]);
});

test('lsNormalize: a gross figure and an estimate keep their own labels', () => {
  const r = panel().lsNormalize(body({ trim: row(), hoist: row({ bases: ['net_cache_estimate'], tokens_avoided: 3100, dollars_avoided: 0.02 }) }));
  const by = Object.fromEntries(r.rows.map((x) => [x.name, x]));
  assert.strictEqual(by.trim.basis, 'provider-reported, gross');
  assert.strictEqual(by.trim.estimate, false);
  assert.strictEqual(by.hoist.basis, 'net estimate');
  assert.strictEqual(by.hoist.estimate, true);
});

test('lsNormalize: dollars only when trustworthy, otherwise null with a reason', () => {
  const p = panel();
  const one = (over) => p.lsNormalize(body({ trim: row(over) })).rows[0];
  assert.strictEqual(one({}).dollars, 0.09);
  assert.strictEqual(one({}).why, '');
  assert.strictEqual(one({ tokens_spent: 50 }).dollars, null);
  assert.match(one({ tokens_spent: 50 }).why, /spent tokens/);
  assert.strictEqual(one({ events_unpriced: 2 }).dollars, null);
  assert.match(one({ events_unpriced: 2 }).why, /outside the price catalog/);
  assert.strictEqual(one({ dollars_avoided: null }).dollars, null);
  assert.strictEqual(one({ dollars_avoided: 0.004 }).dollars, null);
  assert.match(one({ dollars_avoided: 0.004 }).why, /under one cent/);
  // ['', 'x'] is a layer with some UNLABELLED events: mixed, so not one known basis.
  for (const bases of [[], [''], ['', 'gross_cache_read'], ['whatever'], ['constructor'], ['__proto__'],
    ['gross_cache_read', 'net_cache_estimate']]) {
    const r = one({ bases });
    assert.strictEqual(r.basis, null, JSON.stringify(bases));
    assert.strictEqual(r.estimate, true);
    assert.strictEqual(r.dollars, null);
  }
});

test('lsNormalize: a name that is not a plain identifier is never rendered; order is biggest net first', () => {
  const r = panel().lsNormalize(body({
    '<img onerror=x>': row(), ['x'.repeat(41)]: row(), small: row({ tokens_avoided: 100 }),
    big: row({ tokens_avoided: 9000 }), loss: row({ tokens_avoided: 0, tokens_spent: 4000, bases: ['net_cache_estimate'] }),
  }));
  assert.deepStrictEqual(r.rows.map((x) => x.name), ['big', 'loss', 'small']);
});

// ---- lsHtml -----------------------------------------------------------------------------

test('lsHtml: no rows is the empty string, so the panel stays out of the page', () => {
  const p = panel();
  assert.strictEqual(p.lsHtml(null, false, false), '');
  assert.strictEqual(p.lsHtml({ ok: false }, false, false), '');
  assert.strictEqual(p.lsHtml({ ok: true, rows: [] }, false, false), '');
});

test('lsHtml: each layer shows its own basis, an estimate says "about", and no figure is a sum', () => {
  const p = panel();
  const html = p.lsHtml(p.lsNormalize(body({ trim: row({ tokens_avoided: 12400 }),
    hoist: row({ bases: ['net_cache_estimate'], tokens_avoided: 3100, dollars_avoided: null }) })), false, false);
  assert.match(html, /<td>trim<\/td><td class="num" title="[^"]*">12\.4k<\/td><td class="num">about \$0\.09<\/td><td>provider-reported, gross<\/td>/);
  assert.match(html, /<td>hoist<\/td><td class="num" title="[^"]*">about 3\.1k<\/td><td class="num muted" title="[^"]+">&mdash;<\/td><td>net estimate<\/td>/);
  assert.ok(!/15\.5k/.test(html), 'the sum of the two layers must not appear');
});

test('lsHtml: a net loss is red and says it cost tokens', () => {
  const p = panel();
  const html = p.lsHtml(p.lsNormalize(body({ hoist: row({ bases: ['net_cache_estimate'], tokens_avoided: 0,
    tokens_spent: 1200, dollars_avoided: null }) })), false, false);
  assert.match(html, /class="num money-neg" title="Cost 1\.2k more tokens than it saved">about -1\.2k</);
});

test('lsHtml: the explanation is behind an info button, closed by default, and the stale note appears only when stale', () => {
  const p = panel();
  const n = p.lsNormalize(body({ trim: row() }));
  const closed = p.lsHtml(n, false, false);
  assert.match(closed, /id="lsInfoBtn" aria-expanded="false"/);
  assert.match(closed, /<div class="info-pop" id="lsInfo" tabindex="0" role="group" aria-label="How to read the layer figures" hidden>/);
  assert.ok(!/did not answer the last refresh/.test(closed));
  const open = p.lsHtml(n, true, true);
  assert.match(open, /aria-expanded="true"/);
  assert.match(open, /<div class="info-pop" id="lsInfo" tabindex="0" role="group" aria-label="How to read the layer figures">/);
  assert.match(open, /did not answer the last refresh/);
});

// ---- lsRender and the refresh -----------------------------------------------------------

test('lsRender: shows the panel with rows, hides it without any, binds its click once, and the info button toggles', () => {
  const p = panel();
  p.lsRender();
  assert.strictEqual(p.el.hidden, true, 'nothing received: the panel stays out of the page');
  p.setLast(p.lsNormalize(body({ trim: row() })));
  p.lsRender(); p.lsRender();
  assert.strictEqual(p.el.hidden, false);
  assert.match(p.el.innerHTML, /<td>trim<\/td>/);
  assert.strictEqual(p.el.handlers.length, 1, 'the delegated click handler is bound once, not per render');
  const ev = { target: { closest: (sel) => (sel === '#lsInfoBtn' ? p.btn : null) } };
  p.el.handlers[0](ev);
  assert.strictEqual(p.pop.hidden, false);
  assert.strictEqual(p.btn.attrs['aria-expanded'], 'true');
  assert.strictEqual(p.state().infoOpen, true);
  p.el.handlers[0](ev);
  assert.strictEqual(p.pop.hidden, true);
  assert.strictEqual(p.state().infoOpen, false);
  p.el.handlers[0]({ target: { closest: () => null } });      // a click elsewhere changes nothing
  assert.strictEqual(p.pop.hidden, true);
});

test('lsRender: a refresh that changed nothing does not rebuild the markup (focus and scroll survive)', () => {
  const p = panel();
  let writes = 0; let val = '';
  Object.defineProperty(p.el, 'innerHTML', { get: () => val, set: (v) => { writes++; val = v; } });
  p.setLast(p.lsNormalize(body({ trim: row() })));
  p.lsRender();
  p.lsRender();
  p.lsRender();
  assert.strictEqual(writes, 1, 'identical markup is written once, not on every 60 s refresh');
  p.setLast(p.lsNormalize(body({ trim: row({ tokens_avoided: 99000 }) })));
  p.lsRender();
  assert.strictEqual(writes, 2, 'changed figures are written');
  assert.match(val, /99k/);
  p.setLast(null);
  p.lsRender();
  assert.strictEqual(p.el.hidden, true);
  p.setLast(p.lsNormalize(body({ trim: row({ tokens_avoided: 99000 }) })));
  p.lsRender();
  assert.strictEqual(writes, 4, 'after the panel was emptied, the same figures are written again');
});

test('the scroll region is named like every other table region on the page', () => {
  const p = panel();
  assert.match(p.lsHtml(p.lsNormalize(body({ trim: row() })), false, false),
    /role="region" aria-label="Token-saving layers \(scrollable\)"/);
});

test('the first layer fetch is wired AFTER the analytics block\'s first answer, so it cannot be pushed down', () => {
  assert.match(JS, /var anFirstFetch = fetchAnalytics\(\);/);
  assert.match(JS, /Promise\.resolve\(anFirstFetch\)\.then\(fetchLayerSavingsPanel, fetchLayerSavingsPanel\);/);
  assert.ok(!/^\s*fetchLayerSavingsPanel\(\);/m.test(JS), 'a bare first call would show the panel before the analytics block settles');
  assert.ok(JS.indexOf('var anFirstFetch') < JS.indexOf('Promise.resolve(anFirstFetch)'));
});

test('fetchLayerSavingsPanel: an older gateway (404) keeps the panel out of the page and announces nothing', async () => {
  const p = panel(() => Promise.resolve({ ok: false, status: 404 }));
  await p.fetchLayerSavingsPanel();
  assert.strictEqual(p.el.hidden, true);
  assert.deepStrictEqual(p.state(), { last: null, stale: false, infoOpen: false });
});

test('fetchLayerSavingsPanel: a good answer renders; a later failure keeps the figures and says they are stale', async () => {
  let mode = 'good';
  const p = panel(() => (mode === 'good' ? okResp(body({ trim: row() }))
    : mode === 'down' ? Promise.resolve({ ok: false, status: 503 })
    : mode === 'throw' ? Promise.reject(new Error('network')) : okResp({ not: 'the shape' })));
  await p.fetchLayerSavingsPanel();
  assert.strictEqual(p.el.hidden, false);
  assert.ok(!/did not answer/.test(p.el.innerHTML));
  for (const m of ['down', 'throw', 'bad']) {
    mode = m;
    await p.fetchLayerSavingsPanel();
    assert.strictEqual(p.el.hidden, false, m + ': the last good figures stay');
    assert.match(p.el.innerHTML, /<td>trim<\/td>/);
    assert.match(p.el.innerHTML, /did not answer the last refresh/, m);
  }
  mode = 'good';
  await p.fetchLayerSavingsPanel();
  assert.ok(!/did not answer/.test(p.el.innerHTML), 'a good refresh clears the stale note');
});
