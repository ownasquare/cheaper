'use strict';
// Spec 009 T024 (FR-016 to FR-019, FR-036): the Features tab is one accordion per group, "On or active" first and the only one
// open, a search, a "Show more" after 25 rows, and links that open a closed group. The page's own functions are lifted out of
// dashboard.html and run against a fake page, as html.test.js and the attribution tests do. Made-up feature names throughout.
//
// What this does NOT prove: the heights in pixels (tests/e2e/features-tab.spec.js measures them in a real browser).

const test = require('node:test');
const assert = require('node:assert');
const D = require('./helpers/attr_dashboard_driver');

const PLAIN = D.between(D.JS, '/* PLAIN_BEGIN */', '/* PLAIN_END */', 'the PLAIN words block');

function row(id, group, over) {
  return Object.assign({ id, label: `Feature ${id}`, group, summary: `Does the thing for ${id}.`, states: ['off', 'shadow', 'on'], state: 'off',
    source: 'default', env: `CHEAPER_${id.toUpperCase()}`, live: true, wired: true, editable: true, locked_by: null, proof: 'Estimate only.', docs: 'docs/x.md' }, over || {});
}
// n rows spread over the given groups in the given order (a group may come back later in the list)
function list(spec) {
  const out = [];
  for (const [group, n, over] of spec) for (let i = 0; i < n; i++) out.push(row(`${group.toLowerCase().replace(/\W+/g, '_')}_${i}`, group, over && over(i)));
  return out;
}

function page(opts) {
  opts = opts || {};
  const dom = D.fakeDom();
  const store = Object.assign({}, opts.storage || {});
  const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
  const location = { hash: opts.hash || '' };
  const names = ['esc', 'num', 'money', 'tokenCount', 'seconds', 'currentTab'].map((n) => D.fnSource(n)).join('\n\n');
  const src = `${D.varSource('TABS')}\nfunction lsRender(){}\nfunction showTab(){}\n${names}\n${PLAIN}\n${D.featBlock()}\n${D.jsBlock()}\n`
    + 'return { fn: { renderFeatures, featuresHtml, featRepaint, featReveal, featOnSearch, initFeaturesUi, attrApplyView, attrAfterList, attrOnTab, attrNormalize, attrSummaryHtml, attrOnSummaryClick,\n'
    + ' attrDrawerHtml, attrRowExtra, attrOnPrefChange, attrProbe, attrFetchFeatures },\n get: function(n){ return eval(n); }, set: function(n, v){ eval(n + \' = v\'); } };';
  const api = (p) => {
    const key = Object.keys(opts.routes || {}).sort((a, b) => b.length - a.length).find((k) => p.indexOf(k) === 0);
    if (key === undefined) return D.bad(404);
    let r = opts.routes[key];
    if (typeof r === 'function') r = r(p);
    return D.ok(r);
  };
  const m = new Function('document', 'api', 'location', 'localStorage', 'setInterval', 'window', src)(dom.document, api, location, localStorage, () => 0, {});
  const body = dom.mk('featuresBody'); dom.mk('featFound'); const find = dom.mk('featSearch'); find.value = '';
  find.getAttribute = (k) => (k in find.attrs ? find.attrs[k] : null);
  dom.mk('featuresNote'); dom.mk('evSummary', true);
  m.fn.initFeaturesUi();
  return Object.assign({ dom, body, find, store, location }, m);
}
const rowsIn = (h) => (h.match(/class="feat-row"/g) || []).length;
const sections = (h) => Array.from(h.matchAll(/<button type="button" class="ev-sec-h" data-fg="(\d+)" aria-expanded="(true|false)"[^>]*><span>([^<]*)<span class="feat-n">(\d+)<\/span>/g))
  .map((m) => ({ n: Number(m[1]), open: m[2] === 'true', title: m[3], count: Number(m[4]) }));
const click = (p, sel, attr, val) => p.body.handlers.click[0]({ target: { closest: (s) => (s === sel ? { getAttribute: (k) => (k === attr ? val : null), setAttribute() {} } : null) } });

test('groups that alternate in the data give one accordion each, in order of first appearance', () => {
  const rows = [row('a1', 'Alpha'), row('b1', 'Beta'), row('a2', 'Alpha'), row('b2', 'Beta'), row('c1', 'Gamma'), row('a3', 'Alpha')];
  const s = sections(page().fn.featuresHtml({ features: rows }));
  assert.deepStrictEqual(s.map((x) => [x.title, x.count]), [['On or active', 0], ['Alpha', 3], ['Beta', 2], ['Gamma', 1]]);
  assert.ok(s.length >= 3, 'the check ran over several accordions');
});

test('"On or active" comes first and is the only one open; "Not wired yet" is last; a closed group puts no rows in the page', () => {
  const rows = [row('p1', 'Zeta'), row('on1', 'Alpha', { state: 'on' }), row('w1', 'Not wired yet', { wired: false, editable: false }), row('sh1', 'Beta', { state: 'shadow' }), row('p2', 'Beta')];
  const h = page().fn.featuresHtml({ features: rows });
  const s = sections(h);
  assert.deepStrictEqual(s.map((x) => x.title), ['On or active', 'Zeta', 'Beta', 'Not wired yet']);
  assert.deepStrictEqual(s.map((x) => x.open), [true, false, false, false]);
  assert.strictEqual(rowsIn(h), 2, 'only the two active rows are in the page');
  assert.match(h, /data-id="on1"[\s\S]*?<span class="feat-grp">Alpha<\/span>/, 'an active row names its group beside it');
  assert.ok(!/data-id="p1"/.test(h) && !/data-id="w1"/.test(h), 'rows of closed groups are not drawn');
});

test('the counts of all accordions add up to the number of features, and no feature is there twice', () => {
  const rows = list([['Alpha', 40], ['Beta', 90], ['Alpha', 0], ['Gamma', 47, (i) => (i < 4 ? { state: 'on' } : {})]]);
  rows.push(...list([['Beta', 10]]).map((r) => Object.assign(r, { id: r.id + 'x' })));
  const p = page();
  const h = p.fn.featuresHtml({ features: rows });
  const s = sections(h);
  assert.strictEqual(s.reduce((n, x) => n + x.count, 0), rows.length);
  assert.strictEqual(s.find((x) => x.title === 'On or active').count, 4);
  assert.strictEqual(s.find((x) => x.title === 'Gamma').count, 43, 'a feature that is on is not listed again in its group');
  assert.ok(rows.length >= 180);
  p.fn.renderFeatures({ features: rows });
  p.find.value = 'feature'; p.find.handlers.input[0]();
  const ids = Array.from(p.body.innerHTML.matchAll(/class="feat-row" data-id="([^"]+)"/g)).map((m) => m[1]);
  assert.strictEqual(new Set(ids).size, ids.length, 'no row twice');
});

test('177 rows in one group: 25 are drawn, then "Show more" draws the rest', () => {
  const rows = list([['Code text', 177]]);
  const p = page();
  p.fn.renderFeatures({ features: rows });
  assert.strictEqual(rowsIn(p.body.innerHTML), 0, 'closed: nothing drawn');
  click(p, 'button[data-fg]', 'data-fg', '1');
  assert.strictEqual(rowsIn(p.dom.els['fg-1'].innerHTML), 25);
  assert.match(p.dom.els['fg-1'].innerHTML, /data-fg-more="n:Code text">Show 152 more</);
  click(p, 'button[data-fg-more]', 'data-fg-more', 'n:Code text');
  assert.strictEqual(rowsIn(p.dom.els['fg-1'].innerHTML), 177);
  assert.ok(!/data-fg-more/.test(p.dom.els['fg-1'].innerHTML));
  assert.strictEqual(p.dom.els['fg-1'].hidden, false);
  click(p, 'button[data-fg]', 'data-fg', '1');
  assert.strictEqual(p.dom.els['fg-1'].innerHTML, '', 'closed again: its rows leave the page');
});

test('search by keyboard: typing opens the groups with hits, says how many, and a miss says so', () => {
  const rows = list([['Alpha', 6], ['Beta', 6]]);
  rows[8].label = 'Needle in a haystack';
  const p = page();
  p.fn.renderFeatures({ features: rows });
  assert.strictEqual(p.dom.els.featFound.textContent, '');
  p.find.handlers.input[0]();                       // the input event of the field: its value is read from the field
  p.find.value = 'needle'; p.find.handlers.input[0]();
  assert.deepStrictEqual(sections(p.body.innerHTML).map((x) => [x.title, x.open, x.count]), [['Beta', true, 1]]);
  assert.strictEqual(rowsIn(p.body.innerHTML), 1);
  assert.strictEqual(p.dom.els.featFound.textContent, '1 feature found');
  p.find.value = 'does the thing for beta_1'; p.find.handlers.input[0]();
  assert.strictEqual(p.dom.els.featFound.textContent, '1 feature found');
  p.find.value = 'no such name'; p.find.handlers.input[0]();
  assert.match(p.body.innerHTML, /No feature matches/); assert.strictEqual(p.dom.els.featFound.textContent, 'Nothing found');
  p.find.value = ''; p.find.handlers.input[0]();
  assert.strictEqual(sections(p.body.innerHTML).length, 3); assert.strictEqual(p.dom.els.featFound.textContent, '');
  assert.ok(p.find.handlers.input.length === 1, 'the field is wired once');
});

const FEATS = (n) => ({ features: list([['Alpha', 4, (i) => (i === 0 ? { state: 'on' } : {})], ['Code text', n]]) });

test('#features?f=<id> opens a closed group, also for the 30th row', () => {
  const p = page({ hash: '#features?f=code_text_29' });
  p.set('attrOn', true);                                  // as if /healthz advertised the evidence
  p.fn.renderFeatures(FEATS(60));
  p.set('attrWant', 'code_text_29');
  assert.ok(!/data-id="code_text_29"/.test(p.body.innerHTML), 'closed: the row is not in the page');
  assert.strictEqual(p.fn.featReveal('code_text_29'), true);
  const s = sections(p.body.innerHTML);
  assert.strictEqual(s.find((x) => x.title === 'Code text').open, true);
  assert.match(p.body.innerHTML, /data-id="code_text_29"/, 'the 30th row is drawn');
  assert.match(p.body.innerHTML, /data-fg-more=/, 'and more rows remain behind "Show more"');
  assert.strictEqual(p.fn.featReveal('nothing_like_it'), false);
});

test('a link to a feature lifts a search and a remembered Show filter that would hide it, and says so', () => {
  const p = page({ storage: { 'cheaper.ev.v1': JSON.stringify({ show: 'decide' }) } });
  p.set('attrOn', true); p.set('attrData', p.fn.attrNormalize({ features: [{ id: 'code_text_2', verdict: { code: 'x', family: 'fix_first' } }] }));
  p.fn.renderFeatures(FEATS(40));
  p.find.value = 'zzz'; p.find.handlers.input[0]();
  assert.match(p.body.innerHTML, /No feature matches/);
  assert.strictEqual(p.fn.featReveal('code_text_2'), true);
  assert.strictEqual(p.get('attrPrefs').show, 'all');
  assert.strictEqual(p.find.value, '');
  assert.match(p.body.innerHTML, /data-id="code_text_2"/);
  assert.match(p.dom.els.featFound.textContent, /search or filter that hid that feature was cleared/);
});

test('late evidence moves nothing: a feature that has acted joins "On or active" only when the list is next built', () => {
  const p = page();
  p.set('attrOn', true);
  const data = FEATS(5);
  p.fn.renderFeatures(data);
  const before = p.body.innerHTML, writes = p.body.writes;
  p.set('attrData', p.fn.attrNormalize({ features: [{ id: 'code_text_1', action: { applied: 9 }, verdict: { code: 'x', family: 'contributing' } }] }));
  p.fn.attrApplyView(); p.fn.attrAfterList();
  assert.strictEqual(p.body.innerHTML, before);
  assert.strictEqual(p.body.writes, writes, 'nothing was written');
  p.fn.renderFeatures(data);
  assert.strictEqual(sections(p.body.innerHTML).find((x) => x.title === 'On or active').count, 2, 'on the next list it is there');
  assert.match(p.body.innerHTML, /data-id="code_text_1"/);
});

test('the Show filter lists only the accordions with a hit and opens them; the others sit in "More filters"', async () => {
  const fx = { features: [{ id: 'alpha_0', verdict: { code: 'idle', family: 'inactive' } }, { id: 'code_text_0', verdict: { code: 'broken', family: 'fix_first' } }] };
  const p = page({ routes: { '/healthz': { attribution: true }, '/api/v1/attribution/features': fx } });
  await p.fn.attrProbe(); await p.fn.attrFetchFeatures();
  p.fn.renderFeatures(FEATS(3));
  p.get('attrPrefs').show = 'fix_first';
  p.fn.attrOnPrefChange({ target: { value: 'fix_first', getAttribute: () => 'show' } });
  assert.deepStrictEqual(sections(p.body.innerHTML).map((x) => [x.title, x.open, x.count]), [['Code text', true, 1]]);
  const h = p.fn.attrSummaryHtml();
  const visible = h.replace(/<div class="ev-bar" id="evMore"[\s\S]*$/, '');
  assert.match(visible, /data-ev-pref="show"/); assert.ok(!/data-ev-pref="window"/.test(visible), 'Window is not on the visible bar');
  assert.match(h, /id="evMore" hidden>[\s\S]*data-ev-pref="window"[\s\S]*data-ev-pref="sort"/);
  assert.match(h, /data-ev-more="1" aria-expanded="false" aria-controls="evMore">More filters</);
  assert.match(D.CSS, /\.ev-bar\[hidden\]\{display:none;\}/, 'a flex bar would otherwise show although it is hidden (seen in a browser)');
});

test('sort orders the rows inside each accordion', async () => {
  const fx = { features: [{ id: 'code_text_0', exposure: { seen_on: 5 } }, { id: 'code_text_1', exposure: { seen_on: 90 } }, { id: 'code_text_2', exposure: { seen_on: 40 } }] };
  const p = page({ routes: { '/healthz': { attribution: true }, '/api/v1/attribution/features': fx } });
  await p.fn.attrProbe(); await p.fn.attrFetchFeatures();
  const data = { features: list([['Code text', 3, () => ({ state: 'on' })]]) };
  p.fn.renderFeatures(data);
  p.get('attrPrefs').sort = 'calls'; p.fn.attrApplyView();
  assert.deepStrictEqual(Array.from(p.body.innerHTML.matchAll(/class="feat-row" data-id="([^"]+)"/g)).map((m) => m[1]), ['code_text_1', 'code_text_2', 'code_text_0']);
});

test('the four stand-down texts: plumbing, workload, error, anything else', async () => {
  const fx = { features: [{ id: 'code_text_0', action: { applied: 1, skipped: { plumbing: 3, workload: 4, unclassified: 5 }, errors: 6, silent: 7 }, exposure: { seen_on: 30 } }] };
  const p = page({ routes: { '/healthz': { attribution: true }, '/api/v1/attribution/features': fx } });
  await p.fn.attrProbe(); await p.fn.attrFetchFeatures();
  const t = p.fn.attrDrawerHtml('code_text_0').replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ');
  for (const s of ['Cheaper could not use it on this kind of request 3', 'Nothing in the request for it to work on 4', 'It failed and was skipped 6', 'Other reason 5', 'Said nothing 7']) assert.ok(t.includes(s), s);
  for (const w of ['plumbing', 'workload', 'unclassified', 'Stood down']) assert.ok(!t.includes(w), `"${w}" is not shown`);
});
