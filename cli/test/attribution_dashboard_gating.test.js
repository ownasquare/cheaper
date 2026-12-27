'use strict';
// Feature evidence on the dashboard: capability gating, the query the page sends, the hash (S1), and what the page
// does when a refresh fails. Evaluated against the page's own functions with a fake api() and a fake DOM.

const test = require('node:test');
const assert = require('node:assert');
const D = require('./helpers/attr_dashboard_driver');

const feats = () => D.clone(D.FIXTURE);
const ROUTES = (over) => Object.assign({ '/healthz': { attribution: true }, '/api/v1/attribution/features': feats }, over || {});
const BASE = { id: 'hoist', editable: true, states: ['off', 'shadow', 'on'], state: 'on' };
const asked = (p) => p.calls.api.map((c) => c.path);

test('a gateway without the flag is never asked for an attribution route, and every seam renders the old markup', async () => {
  for (const health of [{ ok: true }, { attribution: false }, { attribution: 'true' }, { attribution: 1 }, 500, new Error('down')]) {
    const p = D.attrPage({ routes: { '/healthz': health } });
    await p.fn.attrProbe();
    assert.strictEqual(p.get('attrOn'), false, JSON.stringify(health));
    for (const tab of ['features', 'reports', 'monitor']) await p.fn.attrOnTab(tab);
    await p.fn.attrFetchFeatures(); await p.fn.attrFetchChats(); await p.fn.attrFetchTimeline(); await p.fn.attrFetchDetail('hoist', 'harness');
    assert.deepStrictEqual(asked(p), ['/healthz'], 'only the capability read');
    assert.strictEqual(p.calls.lsRender, 0);
    assert.strictEqual(p.fn.attrRowExtra(BASE), '');
    assert.strictEqual(p.fn.attrLayerCell('hoist'), 'hoist');
    assert.strictEqual(p.fn.attrSummaryHtml() + p.fn.attrImpactHtml() + p.fn.attrChatsHtml(), '');
  }
});

test('with the flag the page asks for the features once per tab visit, repaints the layer names as links, and nothing else', async () => {
  const p = D.attrPage({ routes: ROUTES() });
  await p.fn.attrProbe();
  assert.strictEqual(p.get('attrOn'), true);
  assert.strictEqual(p.calls.lsRender, 1, 'S1: the layer panel is repainted so its names become links');
  await p.fn.attrOnTab('features');
  assert.deepStrictEqual(asked(p), ['/healthz', '/api/v1/attribution/features']);
  assert.strictEqual(p.fn.attrLayerCell('trim'), '<a class="ev-link" href="#features?f=trim">trim</a>');
  assert.strictEqual(p.fn.attrLayerCell('<b>x</b>'), '&lt;b&gt;x&lt;/b&gt;', 'a name that is not a plain id is escaped text, never a link');
  await p.get('attrBusy');
  assert.deepStrictEqual(p.get('attrData').rows.map((r) => r.id), D.FIXTURE.features.map((f) => f.id));
});

test('the query carries only what the reader chose, in the closed vocabulary; the detail route never gets rank_by', () => {
  const stored = { window: '7d', rank_by: 'cost', harness: 'codex', served: 'opus', effort: 'low', effort_raw: 'xhigh', show: 'decide', sort: 'verdict' };
  const p = D.attrPage({ storage: { 'cheaper.ev.v1': JSON.stringify(stored) } });
  assert.strictEqual(p.fn.attrQuery(false), '?window=7d&rank_by=cost&harness=codex&served=opus&effort=low&effort_raw=xhigh');
  assert.strictEqual(p.fn.attrQuery(true), '?window=7d&harness=codex&served=opus&effort=low&effort_raw=xhigh');
  assert.strictEqual(D.attrPage().fn.attrQuery(false), '', 'defaults send nothing');
  const bad = D.attrPage({ storage: { 'cheaper.ev.v1': JSON.stringify({ window: 'forever', rank_by: 'profile', harness: '../x', effort: 'max', show: 'x' }) } });
  assert.strictEqual(bad.fn.attrQuery(false), '', 'a value outside the closed list is ignored');
  const today = D.attrPage({ storage: { 'cheaper.ev.v1': JSON.stringify({ window: 'today' }) } });
  assert.match(today.fn.attrQuery(false), /^\?from=\d{4}-\d{2}-\d{2}$/);
});

test('a control change is saved to localStorage and re-asks the gateway; a value outside the list is refused', async () => {
  const p = D.attrPage({ routes: ROUTES() });
  await p.fn.attrProbe();
  const sel = (k, v) => ({ target: { value: v, getAttribute: (a) => (a === 'data-ev-pref' ? k : null) } });
  p.fn.attrOnPrefChange(sel('window', '30d'));
  assert.strictEqual(JSON.parse(p.store['cheaper.ev.v1']).window, '30d');
  await p.get('attrBusy');
  assert.ok(asked(p).includes('/api/v1/attribution/features?window=30d'));
  p.fn.attrOnPrefChange(sel('window', 'forever'));
  p.fn.attrOnPrefChange(sel('nope', 'x'));
  assert.strictEqual(p.get('attrPrefs').window, '30d');
  assert.strictEqual(p.get('attrPrefs').nope, undefined);
});

test('S1 hash: currentTab cuts at ? and /, and only a plain id is read from f', () => {
  const hashes = [['#features?f=hoist', 'features', 'hoist'], ['#features/hoist', 'features', ''], ['#features?x=1&f=trim', 'features', 'trim'],
    ['#reports?f=hoist', 'reports', 'hoist'], ['#nope?f=hoist', 'dashboard', 'hoist'], ['#features?f=%3Cb%3E', 'features', ''],
    ['#features?f=A_B', 'features', ''], ['#features?f=%E0%A4', 'features', ''], ['#features', 'features', ''], ['', 'dashboard', ''],
    ['#account?f=hoist', 'dashboard', 'hoist'], ['#logs', 'logs', ''], ['#features?f=' + 'a'.repeat(41), 'features', '']];
  for (const [hash, tab, f] of hashes) {
    const p = D.attrPage({ hash });
    assert.strictEqual(p.fn.currentTab ? p.fn.currentTab() : p.get('currentTab()'), tab, `${hash} -> tab`);
    assert.strictEqual(p.fn.attrHashF(), f, `${hash} -> f`);
  }
});

test('S1 deep link: #features?f=<id> opens that row\'s drawer and scrolls to it as soon as the row exists, and clears a filter that would hide it', async () => {
  const p = D.attrPage({ hash: '#features?f=hoist', routes: ROUTES(), storage: { 'cheaper.ev.v1': JSON.stringify({ show: 'decide' }) } });
  await p.fn.attrProbe();
  p.fn.attrOnTab('features');
  await p.get('attrBusy');
  assert.strictEqual(p.get('attrPrefs').show, 'all', 'the filter would have hidden the row');
  assert.strictEqual(p.get('attrWant'), 'hoist', 'the row does not exist yet: nothing opens');
  p.dom.ids(p.fn.attrRowExtra(BASE));
  p.fn.attrAfterList();
  assert.strictEqual(p.get('attrWant'), '');
  assert.strictEqual(p.get('attrOpen').hoist, true);
  assert.strictEqual(p.dom.els['ev-drawer-hoist'].hidden, false);
  assert.match(p.dom.els['ev-drawer-hoist'].innerHTML, /Did it do anything\?/);
  assert.strictEqual(p.dom.els['ev-strip-hoist'].scrolled, 1);
});

test('a failed refresh keeps the last good figures and marks them stale; the next good answer clears it', async () => {
  let fail = false;
  const p = D.attrPage({ routes: ROUTES({ '/api/v1/attribution/features': () => (fail ? 503 : feats()) }) });
  await p.fn.attrProbe(); await p.fn.attrFetchFeatures();
  assert.ok(!/ev-stale/.test(p.fn.attrStripInner('hoist')));
  fail = true; await p.fn.attrFetchFeatures();
  assert.strictEqual(p.get('attrStale'), true);
  const h = p.fn.attrStripInner('hoist');
  assert.ok(/ev-stale">stale</.test(h) && /Contributing/.test(h) && /calls seen <b>4,120<\/b>/.test(h), 'the last good figures stay');
  assert.match(p.fn.attrSummaryHtml(), /Showing the last figures received/);
  fail = false; await p.fn.attrFetchFeatures();
  assert.strictEqual(p.get('attrStale'), false);
  assert.ok(!/ev-stale/.test(p.fn.attrStripInner('hoist')));
});

test('a first fetch that fails, or answers the wrong shape, leaves the Features tab exactly as it was', async () => {
  for (const answer of [500, { features: 'x' }, [1, 2], null]) {
    const p = D.attrPage({ routes: ROUTES({ '/api/v1/attribution/features': () => answer }) });
    await p.fn.attrProbe(); await p.fn.attrFetchFeatures();
    assert.strictEqual(p.get('attrData'), null);
    assert.strictEqual(p.get('attrLoading'), false, 'the skeleton does not stay');
    assert.strictEqual(p.fn.attrStripInner('hoist'), '');
    assert.strictEqual(p.fn.attrSummaryHtml(), '');
    assert.match(p.fn.attrRowExtra(BASE), /id="ev-strip-hoist" hidden><\/div>/);
  }
});

test('while the first answer is awaited the strip is a fixed skeleton, never a verdict', () => {
  const p = D.attrPage();
  p.set('attrOn', true); p.set('attrLoading', true);
  assert.strictEqual(p.fn.attrStripInner('hoist'), '<div class="ev-l1"><span class="ev-skel" aria-hidden="true"></span></div>');
  assert.match(D.cssBlock(), /\.ev-skel\{[^}]*width:150px;height:24px/, 'the chip slot has a fixed size');
  assert.match(D.cssBlock(), /\.ev-strip\{[^}]*min-height:92px/, 'the floor equals the data strip: a chip line and two fixed lines');
  const floors = Array.from(D.cssBlock().matchAll(/@media \(max-width:(\d+)px\)\{\.ev-strip\{min-height:(\d+)px;\}\}/g)).map((m) => [Number(m[1]), Number(m[2])]);
  const at = (w) => floors.filter((f) => w <= f[0]).reduce((_, f) => f[1], 92);     // the last matching rule wins, as in CSS
  for (const [w, need] of [[660, 92], [620, 107], [540, 131], [520, 141], [500, 156], [430, 177], [390, 177], [375, 203], [360, 219]]) {
    assert.ok(at(w) >= need, `at ${w}px the tallest strip in the fixture is ${need}px and ${at(w)}px is kept for it`);
  }
});

test('the skeleton shows as soon as the first fetch starts, not when the answer lands', () => {
  const p = D.attrPage({ routes: ROUTES() });
  p.set('attrOn', true);
  p.dom.ids(p.fn.attrRowExtra(BASE));
  const strip = p.dom.els['ev-strip-hoist'];
  assert.strictEqual(strip.hidden, true);
  p.fn.attrFetchFeatures();
  assert.strictEqual(strip.hidden, false);
  assert.match(strip.innerHTML, /ev-skel/);
});

test('while the first answer is awaited the summary above the list holds its height, invisible and with no figure in it', async () => {
  const p = D.attrPage({ routes: ROUTES() });
  const box = p.dom.mk('evSummary', true);
  p.set('attrOn', true);
  p.fn.attrRowExtra(BASE);
  const pending = p.fn.attrFetchFeatures();
  assert.strictEqual(box.hidden, false, 'the space is taken when the fetch starts, not when the answer lands');
  assert.match(box.innerHTML, /^<div class="ev-wait" aria-hidden="true">/);
  assert.match(D.cssBlock(), /\.ev-wait\{[^}]*visibility:hidden/, 'not focusable, not read aloud');
  assert.match(box.innerHTML, /Of 1 wired features: 0 contributing, .* 0 waiting for data, 0 off\./, 'no count that could pass for an answer');
  const selects = (h) => Array.from(h.matchAll(/data-ev-pref="(\w+)"/g)).map((m) => m[1]);
  const held = selects(box.innerHTML);
  assert.strictEqual(held.length, 8);
  await pending;
  assert.ok(!/ev-wait/.test(box.innerHTML), 'the placeholder does not stay');
  assert.deepStrictEqual(selects(box.innerHTML), held, 'the same controls, so the same wrapping and the same height');
  // A first fetch that fails gives the space back, as the strips do.
  const q = D.attrPage({ routes: ROUTES({ '/api/v1/attribution/features': () => 500 }) });
  const qbox = q.dom.mk('evSummary', true);
  q.set('attrOn', true);
  await q.fn.attrFetchFeatures();
  assert.strictEqual(qbox.hidden, true);
});

test('the strip is two fixed lines under the chip line: facts on one, the grades that say something and the actions on the other', async () => {
  const p = D.attrPage({ routes: ROUTES() });
  await p.fn.attrProbe(); await p.fn.attrFetchFeatures();
  p.fn.attrRowExtra(BASE);
  const m = /<div class="ev-l2">([\s\S]*?)<\/div><div class="ev-l3">([\s\S]*?)<\/div><div class="info-pop/.exec(p.fn.attrStripInner('hoist'));
  assert.ok(m, 'chip line, facts line, grades-and-actions line');
  assert.ok(m[1].includes('calls seen') && m[1].includes('API-equivalent spend') && !m[1].includes('ev-g'));
  assert.strictEqual((m[2].match(/class="ev-g ev-tip"/g) || []).length, 3, 'a grade of "none" is not in the row (spec 009 FR-017): hoist has three real ones');
  assert.strictEqual((p.fn.attrDrawerHtml('hoist').match(/class="ev-g ev-tip"/g) || []).length, 4, 'the drawer lists all four');
  assert.ok(m[2].includes('data-ev-open="hoist"'));
});

test('a list built before /healthz answered is rebuilt once with its strip containers; one that already has them is left alone', async () => {
  const row = (id) => ({ hidden: false, getAttribute: (k) => (k === 'data-id' ? id : null) });
  const early = D.attrPage({ routes: ROUTES() });
  early.dom.mk('featuresBody').rows = [row('hoist')];
  early.fn.attrInit();
  await new Promise((r) => setTimeout(r, 20));
  assert.strictEqual(early.calls.refreshFeatures, 1, 'the page rebuilds its own list once the flag is known');
  const ready = D.attrPage({ routes: ROUTES() });
  ready.dom.mk('featuresBody').rows = [row('hoist')];
  ready.dom.mk('ev-strip-hoist');
  ready.fn.attrInit();
  await new Promise((r) => setTimeout(r, 20));
  assert.strictEqual(ready.calls.refreshFeatures, 0);
  const off = D.attrPage({ routes: { '/healthz': { ok: true } } });
  off.dom.mk('featuresBody').rows = [row('hoist')];
  off.fn.attrInit();
  await new Promise((r) => setTimeout(r, 20));
  assert.strictEqual(off.calls.refreshFeatures, 0, 'a gateway without the flag keeps its list as it was');
});
