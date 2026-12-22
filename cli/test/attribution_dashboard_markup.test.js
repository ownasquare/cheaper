'use strict';
// Feature evidence on the dashboard: the flag-off guarantee (the old markup is byte-identical), escaping, numbers-only
// style attributes, "markup replaced only when changed", the filter and sort, and the recommended-action button.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const D = require('./helpers/attr_dashboard_driver');

const SNAP = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'attribution-flag-off.snapshot.json'), 'utf8'));
const ROUTES = () => ({ '/healthz': { attribution: true }, '/api/v1/attribution/features': () => D.clone(D.FIXTURE) });
const BASE = (o) => Object.assign({ id: 'hoist', editable: true, states: ['off', 'shadow', 'on'], state: 'on' }, o);
const stripTags = (h) => String(h).replace(/<[^>]*>/g, '');

// The old (flag-off) outputs, captured from the unmodified page before the ATTRIBUTION blocks existed, against the same
// functions evaluated now, with and without the block in scope.
function outputs(withBlock, attrOn) {
  const names = ['num', 'esc', 'tokenCount', 'money', 'seconds'].map((n) => D.fnSource(n)).join('\n\n');
  const src = ['LS_PATH', 'LS_BASES', 'LS_MIN_USD'].map(D.varSource).join('\n') + '\n' + D.varSource('TABS') + '\n' + names + '\n'
    + (withBlock ? D.jsBlock() : '') + '\n' + ['lsNn', 'lsNormalize', 'lsRowHtml', 'lsHtml'].map((n) => D.fnSource(n)).join('\n\n') + '\n'
    + D.featBlock() + '\n' + D.fnSource('currentTab') + '\n'
    + `${withBlock ? `attrOn = ${!!attrOn};` : ''}
    const ls = lsHtml(lsNormalize(input.lsBody), false, false), lsOpen = lsHtml(lsNormalize(input.lsBody), true, true);
    const features = featuresHtml(input.feats);
    const tabs = input.hashes.map(function(h){ location.hash = h; return currentTab(); });
    return { ls: ls, lsOpen: lsOpen, features: features, tabs: tabs };`;
  const store = {};
  const ls = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = v; } };
  return new Function('document', 'api', 'location', 'localStorage', 'lsRender', 'refreshFeatures', 'input', src)(
    { getElementById: () => null }, () => Promise.resolve({ ok: false }), { hash: '' }, ls, () => {}, () => {}, SNAP.inputs.lsBody && { lsBody: SNAP.inputs.lsBody, feats: SNAP.inputs.feats, hashes: SNAP.hashes });
}

for (const withBlock of [false, true]) {
  test(`flag off (${withBlock ? 'with' : 'without'} the evidence block in scope): the layer panel, the feature list and the tab routing are byte-identical to the old page`, () => {
    const o = outputs(withBlock, false);
    assert.strictEqual(o.ls, SNAP.ls);
    assert.strictEqual(o.lsOpen, SNAP.lsOpen);
    assert.strictEqual(o.features, SNAP.features);
    assert.deepStrictEqual(o.tabs, SNAP.tabs);
    assert.ok(SNAP.ls.length > 1000 && SNAP.features.length > 2000, 'the snapshot is not empty');
  });
}

test('flag on: the layer names become links to #features?f=<id> and each feature row gains its strip and drawer; nothing else moves', () => {
  const o = outputs(true, true);
  assert.ok(/<td><a class="ev-link" href="#features\?f=trim">trim<\/a><\/td>/.test(o.ls));
  assert.strictEqual(stripTags(o.ls).replace(/\s+/g, ' '), stripTags(SNAP.ls).replace(/\s+/g, ' '), 'the visible text of the panel is unchanged');
  assert.strictEqual((o.features.match(/class="ev-strip"/g) || []).length, 3);
  assert.strictEqual((o.features.match(/class="ev-drawer"/g) || []).length, 3);
  assert.strictEqual(o.features.replace(/<div class="ev-strip"[\s\S]*?<\/div><div class="ev-drawer"[^>]*><\/div>/g, ''), SNAP.features, 'removing the two containers leaves the old rows');
});

test('hostile server strings never become markup, an attribute or a style', async () => {
  const evil = '<img src=x onerror=alert(1)>"\'';
  const fx = D.clone(D.FIXTURE), f = fx.features[0];
  Object.assign(f, { label: evil, risk: 'lossless"onmouseover="x' });
  Object.assign(f.verdict, { label: evil, reasons: [{ code: 'x', text: evil }], caveats: [evil] });
  f.action.skip_top = [{ reason: evil, class: evil, n: 1 }, { reason: 'ok_reason', class: evil, n: 2 }];
  f.action.applied = '50%;background:url(javascript:1)';
  f.exposure.first_seen = evil; f.effect.value_usd.basis = [evil, 'ok_basis'];
  fx.features.push({ id: '<b>x</b>', verdict: { code: 'minor', family: 'contributing' } });
  const p = D.attrPage({ routes: Object.assign(ROUTES(), { '/api/v1/attribution/features': () => fx }) });
  await p.fn.attrProbe(); await p.fn.attrFetchFeatures();
  assert.ok(!p.get('attrData').rows.some((r) => r.id.includes('<')), 'an id that is not a plain identifier is dropped');
  p.dom.ids(p.fn.attrRowExtra(BASE()));
  const all = [p.fn.attrStripInner('hoist'), p.fn.attrDrawerHtml('hoist'), p.fn.attrSummaryHtml(), p.fn.attrImpactHtml()].join('\n');
  assert.ok(all.length > 3000);
  for (const tag of all.match(/<[a-z][^>]*>/gi)) {
    const bare = tag.replace(/"[^"]*"/g, '""');
    assert.ok(!/\son\w+\s*=/i.test(bare), `an event handler attribute in ${tag}`);
    assert.ok(!/^<(img|script|iframe|object|embed)\b/i.test(tag), `an injected element ${tag}`);
  }
  assert.ok(!/<img/i.test(all), 'the hostile tag is escaped text');
  assert.ok(all.includes('&lt;img src=x onerror=alert(1)&gt;&quot;&#39;'), 'it is shown as text');
  assert.ok(!/lossless"onmouseover/.test(all) && !/risk: lossless/.test(all), 'a risk class that is not a plain word is not shown');
  for (const m of all.matchAll(/ style="([^"]*)"/g)) assert.match(m[1], /^(width|height):\d{1,3}%$/, 'only numbers reach a style attribute');
});

test('markup is replaced only when it changed (a refresh must not drop focus or reset a scroll position)', async () => {
  const p = D.attrPage({ routes: ROUTES() });
  await p.fn.attrProbe(); await p.fn.attrFetchFeatures();
  const sum = p.dom.mk('evSummary');
  p.fn.attrRenderSummary(); p.fn.attrRenderSummary(); p.fn.attrRenderSummary();
  assert.strictEqual(sum.writes, 1); assert.strictEqual(sum.hidden, false);
  p.dom.ids(p.fn.attrRowExtra(BASE()));
  const strip = p.dom.els['ev-strip-hoist'], w = strip.writes;
  p.fn.attrPaintStrips(); p.fn.attrPaintStrips();
  assert.strictEqual(strip.writes, w, 'unchanged strip is not touched');
  p.set('attrStale', true); p.fn.attrPaintStrips(); p.fn.attrPaintStrips();
  assert.strictEqual(strip.writes, w + 1, 'a change writes once');
});

test('S2 filter and sort: non-matching rows and empty group headers are hidden; a sort reorders; without evidence the list is left alone', async () => {
  const p = D.attrPage({ routes: ROUTES() });
  const row = (id) => ({ hidden: false, attrs: { 'data-id': id }, getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; } });
  const head = () => ({ hidden: false, getAttribute() { return null; } });
  const [g1, g2, a, b, c] = [head(), head(), row('hoist'), row('comment_strip'), row('prefix_fork')];
  p.dom.mk('featuresBody').rows = [g1, a, b, g2, c];
  p.get('attrPrefs').show = 'fix_first';
  p.fn.attrApplyView();
  assert.deepStrictEqual([a.hidden, b.hidden, c.hidden, g1.hidden, g2.hidden], [false, false, false, false, false], 'no evidence yet: the list is as the page built it');
  await p.fn.attrProbe(); await p.fn.attrFetchFeatures();
  assert.deepStrictEqual([a.hidden, b.hidden, c.hidden, g1.hidden, g2.hidden], [true, true, false, true, false]);
  p.get('attrPrefs').show = 'ever_on'; p.fn.attrApplyView();
  assert.deepStrictEqual([a.hidden, b.hidden, c.hidden, g1.hidden, g2.hidden], [false, false, false, false, false]);
  Object.assign(p.get('attrPrefs'), { show: 'all', sort: 'calls' }); p.fn.attrApplyView();
  assert.deepStrictEqual(p.dom.els.featuresBody.appended.map((e) => e.attrs['data-id']), ['hoist', 'prefix_fork', 'comment_strip'], 'seen 4120, 1400, 980');
  assert.ok(g1.hidden && g2.hidden, 'group headers make no sense in a sorted list');
});

test('the recommended action is the existing switch: offered only when editable, allowed, and different from the current state', async () => {
  const p = D.attrPage({ routes: ROUTES() });
  await p.fn.attrProbe(); await p.fn.attrFetchFeatures();
  const strip = (id, base) => { p.fn.attrRowExtra(Object.assign({ id }, base)); return p.fn.attrStripInner(id); };
  const on = { editable: true, states: ['off', 'shadow', 'on'], state: 'on' };
  assert.match(strip('comment_strip', on), /<button type="button" class="ev-ib ev-tip" data-feature="comment_strip" data-state="off" data-tip="Turn off: /);
  assert.ok(!/data-feature=/.test(strip('comment_strip', { ...on, state: 'off' })), 'already off');
  assert.ok(!/data-feature=/.test(strip('comment_strip', { ...on, editable: false })), 'the server says it cannot be switched');
  assert.ok(!/data-feature=/.test(strip('comment_strip', { ...on, states: ['shadow', 'on'] })), 'off is not an allowed state for this feature');
  assert.match(strip('docstring_compress', { ...on, state: 'off' }), /data-feature="docstring_compress" data-state="shadow" data-tip="Try in shadow: /);
  assert.ok(!/data-feature=/.test(strip('hoist', on)), 'a keep verdict recommends nothing');
});
