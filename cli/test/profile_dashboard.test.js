'use strict';
// The savings-profile control on the dashboard's Features tab (also what the desktop app shows: its window loads this page).
//
// The block of dashboard.html between "// ---------- Features tab" and "// ---------- Tab routing" is lifted out of the real file and
// run against stub elements, the way html.test.js drives the rest of the Features tab. Debounce and Undo run on injected fake timers.
// The payloads are the REAL gateway answers for five states (cli/assets/gateway/tests/fixtures/features_payload_profile.json), so a
// change to the gateway's payload shape or copy that this page cannot print turns a named test red.
// This is a separate file from html.test.js on purpose: that file is edited by several threads at once.
// Docs: docs/feature-toggles/2026-12-22-savings-profiles.md

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const GATEWAY = path.join(__dirname, '..', 'assets', 'gateway');
const HTML = fs.readFileSync(path.join(GATEWAY, 'app', 'dashboard.html'), 'utf8');
const FX = JSON.parse(fs.readFileSync(path.join(GATEWAY, 'tests', 'fixtures', 'features_payload_profile.json'), 'utf8'));
const JS = [...HTML.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g)].map((m) => m[1]).join('\n');

function fnSource(js, name) {
  const needle = `function ${name}(`;
  const i = js.indexOf(needle);
  assert.ok(i >= 0, `dashboard.html no longer declares function ${name}()`);
  let depth = 0;
  for (let j = js.indexOf('{', i); j < js.length; j++) {
    if (js[j] === '{') depth++;
    else if (js[j] === '}' && --depth === 0) return js.slice(i, j + 1);
  }
  assert.fail(`function ${name}() has unbalanced braces`);
}
const FEAT_BLOCK = () => {
  const a = JS.indexOf('// ---------- Features tab');
  const b = JS.indexOf('// ---------- Tab routing');
  assert.ok(a >= 0 && b > a, 'the Features tab block is missing from dashboard.html');
  return JS.slice(a, b);
};
const PANE = /<section class="tabpane" id="tab-features">[\s\S]*?<\/section>/.exec(HTML)[0];
const FIELDSET = /<fieldset class="sp" id="savingsProfile"[\s\S]*?<\/fieldset>/.exec(HTML)[0];
const PRICE_WORDS = /\$\d|Saver|Pro\b|per month|\/mo\b|upgrade|billing|checkout/i;

function driver(responses) {
  const els = {};
  const timers = [];
  const ids = ['speed', 'balanced', 'quality'];
  const radios = ids.map((v) => ({ name: 'savingsProfile', value: v, checked: false }));
  const caps = ids.map((v) => ({ attrs: { 'data-sp-cap': v }, textContent: '', getAttribute(k) { return this.attrs[k]; } }));
  const mk = (id) => ({ id, hidden: undefined, innerHTML: '', textContent: '', listeners: {}, attrs: {},
    addEventListener(t, f) { this.listeners[t] = f; },
    setAttribute(k, v) { this.attrs[k] = v; }, getAttribute(k) { return this.attrs[k]; },
    querySelectorAll(sel) {
      if (id !== 'savingsProfile') return [];
      return /input/.test(sel) ? radios : (/data-sp-cap/.test(sel) ? caps : []);
    } });
  const document = { getElementById: (id) => (els[id] = els[id] || mk(id)) };
  const calls = [];
  const api = (p, init) => {
    calls.push({ path: p, init, busy: els.savingsProfile && els.savingsProfile.attrs['aria-busy'] });
    const r = responses.shift() || { ok: true, status: 200, json: { features: [] } };
    if (r.reject) return Promise.reject(new Error('down'));
    return Promise.resolve({ ok: r.ok, status: r.status, json: () => Promise.resolve(r.json) });
  };
  const setT = (fn, ms) => { const t = { fn, ms, cleared: false, id: timers.length + 1 }; timers.push(t); return t.id; };
  const clearT = (id) => { const t = timers.find((x) => x.id === id); if (t) t.cleared = true; };
  const m = new Function('document', 'api', 'setTimeout', 'clearTimeout',
    fnSource(JS, 'esc') + '\n' + FEAT_BLOCK()
    + '\nreturn { spSwitch, spRender, spInit, spQueue, spPut, spFlush, refreshFeatures, renderFeatures, initFeaturesUi, featureRowHtml, featureControlHtml, spS };')(document, api, setT, clearT);
  const live = () => timers.filter((t) => !t.cleared);
  const box = () => els.savingsProfile || document.getElementById('savingsProfile');
  const checked = () => radios.filter((r) => r.checked).map((r) => r.value);
  const click = (attrs) => box().listeners.click({ target: { getAttribute: (k) => attrs[k], setAttribute() {} } });
  const choose = (i) => { radios.forEach((r, j) => { r.checked = i === j; }); box().listeners.change({ target: radios[i] }); };
  return { m, els, calls, timers, radios, caps, document, live, box, checked, click, choose };
}
// A click handler returns nothing, so the request it starts is flushed here: every stubbed answer resolves at once,
// so one turn of the event loop runs the whole promise chain.
const settle = () => new Promise((r) => setImmediate(r));
const ok = (json) => ({ ok: true, status: 200, json });
const put = (profile, previous) => ok({ profile, previous, changed: { on: 0, shadow: 0, released: 0 }, kill_switch: false });

test('profile dashboard: the control sits in the Features pane, outside the list that is rewritten, hidden until the gateway sends a profile', () => {
  const iAlert = PANE.indexOf('id="featuresAlert"'), iSet = PANE.indexOf('id="savingsProfile"'), iBody = PANE.indexOf('id="featuresBody"');
  assert.ok(iAlert >= 0 && iAlert < iSet && iSet < iBody, 'between the alert and the list');
  assert.match(FIELDSET, /^<fieldset class="sp" id="savingsProfile" hidden aria-describedby="spStatus">/);
  assert.match(FIELDSET, /<legend>Savings profile<button type="button" class="info-btn" id="spInfoBtn"/);
  assert.deepStrictEqual([...FIELDSET.matchAll(/<input class="sp-in" type="radio" name="savingsProfile" value="(\w+)"/g)].map((x) => x[1]), ['speed', 'balanced', 'quality']);
  assert.match(FIELDSET, /id="spStatus" role="status" aria-live="polite"/);
  assert.ok(!/data-feature|data-info/.test(FIELDSET), 'the list handler claims button[data-feature] and button[data-info]; this control must use neither');
  assert.ok(!/<section/.test(FIELDSET), 'no nested section: the page tests slice the pane up to the first </section>');
  assert.strictEqual((HTML.match(/id="savingsProfile"/g) || []).length, 1);
});

test('profile dashboard: the pane and the block quote no price and name no plan', () => {
  assert.ok(!PRICE_WORDS.test(PANE), 'pane');
  assert.ok(!PRICE_WORDS.test(FEAT_BLOCK()), 'script block');
  assert.ok(PRICE_WORDS.test('Upgrade to Saver for $5 per month'), 'positive control: the pattern fires');
});

test('profile dashboard: an absent or malformed profile hides the control and throws nothing', () => {
  const bad = [undefined, null, 0, 'x', [], {}, { options: 'x' }, { options: [], selected: { id: 'speed' } },
    { options: FX.default.profile.options.slice(0, 2), selected: { id: 'speed' } },
    { options: FX.default.profile.options, selected: { id: 'turbo' } }, { options: FX.default.profile.options, selected: null }];
  for (const p of bad) {
    const d = driver([]);
    d.m.spRender(p);
    assert.strictEqual(d.box().hidden, true, JSON.stringify(p));
  }
  const d = driver([]);                                    // an older gateway: no `profile` key at all
  d.m.renderFeatures({ features: [] });
  assert.strictEqual(d.box().hidden, true);
});

test('profile dashboard: every real state is printed from the server strings, with the right radio selected and an Apply link only when offered', () => {
  const want = { shipped_default: 'balanced', default: 'balanced', applied_exact: 'quality', custom: 'quality', paused: 'quality' };
  for (const [name, selected] of Object.entries(want)) {
    const p = FX[name].profile, d = driver([]);
    d.m.spRender(p);
    assert.strictEqual(d.box().hidden, false, name);
    assert.deepStrictEqual(d.checked(), p.selected.source === 'chosen' ? [selected] : [], name);
    assert.deepStrictEqual(d.caps.map((c) => c.textContent), p.options.map((o) => o.caption), name);
    assert.ok(d.els.spStatus.innerHTML.startsWith(p.status.text), name);
    const apply = /data-sp-act="apply" data-sp-id="(\w+)"/.exec(d.els.spStatus.innerHTML);
    assert.strictEqual(!!apply, !!p.status.action, `${name}: an Apply link only when the gateway offers one`);
    if (apply) assert.strictEqual(apply[1], p.status.action.profile);
    for (const o of p.options) assert.ok(d.els.spInfo.innerHTML.includes(o.detail.slice(0, 40)), `${name}: ${o.id} detail in the popover`);
    assert.ok(d.els.spInfo.innerHTML.includes(p.note.slice(0, 40)), `${name}: the note`);
  }
});

test('profile dashboard: the custom state lists what is held and what is outside, with reasons, and other states do not', () => {
  const d = driver([]);
  d.m.spRender(FX.custom.profile);
  assert.match(d.els.spInfo.innerHTML, /<b>Held\.<\/b> [^<]*Prompt-prefix caching[^<]*\(held by your setting\)/);
  assert.match(d.els.spInfo.innerHTML, /<b>Outside this profile\.<\/b> [^<]*\(your setting turns on a feature this profile avoids\)/);
  const e = driver([]);
  e.m.spRender(FX.applied_exact.profile);
  assert.ok(!/Held\.|Outside this profile/.test(e.els.spInfo.innerHTML));
});

test('profile dashboard: the server note prints in full up to 1400 characters, and an unclassified or paused feature is named with its reason', () => {
  const long = JSON.parse(JSON.stringify(FX.custom.profile));
  long.note = 'N'.repeat(1000) + 'END';
  const d = driver([]);
  d.m.spRender(long);
  assert.ok(d.els.spInfo.innerHTML.includes('N'.repeat(1000) + 'END'), 'a 1003 character note was clipped');
  long.note = 'M'.repeat(2000);
  d.m.spRender(long);
  assert.ok(d.els.spInfo.innerHTML.includes('M'.repeat(1400)) && !d.els.spInfo.innerHTML.includes('M'.repeat(1401)), 'clipped at 1400');
  const real = FX.shipped_default.profile.note;
  assert.ok(real.length <= 1400, 'the real server note fits the clip');
  const e = driver([]);
  const p = JSON.parse(JSON.stringify(FX.custom.profile));
  p.status = { kind: 'custom', text: 'Quality \u00b7 2 of your settings differ', action: null };
  p.outside = [{ id: 'zz', label: 'Zed', by: 'override', state: 'on', unclassified: true }];
  p.held = [];
  p.skipped = [{ id: 'hoist', label: 'Prompt-prefix caching', off_for_s: 130 }, { id: 'x', label: 'X', off_for_s: 5 }];
  e.m.spRender(p);
  assert.match(e.els.spInfo.innerHTML, /<b>Outside this profile\.<\/b> Zed \(not classified yet, so this profile cannot vouch for it\)/);
  assert.match(e.els.spInfo.innerHTML, /<b>Paused\.<\/b> Prompt-prefix caching \(too slow, off for about 2 min\), X \(too slow, off for about 1 min\)/);
  const f = driver([]);
  f.m.spRender(FX.applied_exact.profile);
  assert.ok(!/Paused\./.test(f.els.spInfo.innerHTML), 'nothing paused, nothing printed');
});

test('profile dashboard: renderFeatures paints the control, and the list refresh does not recreate the radios', () => {
  const d = driver([]);
  d.m.renderFeatures({ features: [], profile: FX.applied_exact.profile });
  assert.deepStrictEqual(d.checked(), ['quality']);
  d.m.renderFeatures({ features: [], profile: FX.shipped_default.profile });
  assert.deepStrictEqual(d.checked(), [], 'no stored choice: nothing looks selected');
  assert.strictEqual(d.box().innerHTML, '', 'the fieldset itself is never rewritten: only its radios, captions, status and popover are updated in place');
});

test('profile dashboard: three quick changes send exactly one PUT, after 350 ms, with the admin header and the last value', async () => {
  const d = driver([put(FX.applied_exact.profile, { id: null, source: 'default' }), ok({ features: [], profile: FX.applied_exact.profile })]);
  d.m.spRender(FX.shipped_default.profile);
  d.m.initFeaturesUi();
  d.choose(0); d.choose(2); d.choose(1); d.choose(2);
  assert.strictEqual(d.calls.length, 0, 'nothing is sent while the choice is still moving');
  assert.strictEqual(d.live().length, 1, 'only the last timer is live');
  assert.strictEqual(d.live()[0].ms, 350);
  await d.live()[0].fn();
  const puts = d.calls.filter((c) => c.init && c.init.method === 'PUT');
  assert.strictEqual(puts.length, 1);
  assert.strictEqual(puts[0].path, '/api/v1/features/profile');
  assert.strictEqual(puts[0].init.headers['x-cheaper-admin'], '1');
  assert.strictEqual(puts[0].init.headers['content-type'], 'application/json');
  assert.deepStrictEqual(JSON.parse(puts[0].init.body), { profile: 'quality' });
  assert.strictEqual(d.calls[1].path, '/api/v1/features', 'the list is re-read afterwards');
});

test('profile dashboard: choosing what is already in effect sends nothing', async () => {
  const d = driver([]);
  const p = FX.shipped_default.profile;
  d.m.spRender({ ...p, selected: { ...p.selected, source: 'chosen' }, options: p.options.map((o) => ({ ...o, pending: 0, pending_total: 0 })) });
  d.m.initFeaturesUi();
  d.choose(1);
  await d.live()[0].fn();
  assert.strictEqual(d.calls.length, 0);
  assert.deepStrictEqual(d.checked(), ['balanced']);
});

test('profile dashboard: with the switch off, picking the preselected profile turns it on', async () => {
  const d = driver([]);
  d.m.spRender(FX.shipped_default.profile);
  d.m.initFeaturesUi();
  d.choose(1);
  await d.live()[0].fn();
  assert.deepStrictEqual(JSON.parse(d.calls[0].init.body), { profile: 'balanced' });
});

test('profile dashboard: the radios are frozen while a choice is on its way, and follow the server again afterwards', async () => {
  const d = driver([put(FX.applied_exact.profile, { id: null, source: 'default' }), ok({ features: [], profile: FX.applied_exact.profile })]);
  d.m.spRender(FX.shipped_default.profile);
  d.m.initFeaturesUi();
  d.choose(0);                                            // the user moves to Speed: pending, not yet sent
  d.m.spRender(FX.shipped_default.profile);               // a refresh arrives carrying the server's old choice
  assert.deepStrictEqual(d.checked(), ['speed'], 'not moved under the user\'s hand');
  await d.live()[0].fn();
  assert.deepStrictEqual(d.checked(), ['quality'], 'after the answer the radios follow the server');
});

test('profile dashboard: the fieldset is aria-busy during the request and not before or after', async () => {
  const d = driver([put(FX.applied_exact.profile, { id: null, source: 'default' }), ok({ features: [], profile: FX.applied_exact.profile })]);
  d.m.spRender(FX.shipped_default.profile);
  d.m.initFeaturesUi();
  d.choose(2);
  assert.notStrictEqual(d.box().attrs['aria-busy'], 'true');
  await d.live()[0].fn();
  assert.strictEqual(d.calls[0].busy, 'true', 'busy while the PUT is in flight');
  assert.strictEqual(d.box().attrs['aria-busy'], 'false');
});

test('profile dashboard: Undo is offered for 10 s after a change, restores what was there, and is not offered again', async () => {
  const d = driver([put(FX.applied_exact.profile, { id: null, source: 'default' }), ok({ features: [], profile: FX.applied_exact.profile }),
    put(FX.shipped_default.profile, { id: 'quality', source: 'chosen' }), ok({ features: [], profile: FX.shipped_default.profile })]);
  d.m.spRender(FX.shipped_default.profile);
  d.m.initFeaturesUi();
  d.choose(2);
  await d.live()[0].fn();
  assert.match(d.els.spStatus.innerHTML, /data-sp-act="undo">Undo</);
  assert.ok(d.timers.some((t) => t.ms === 10000 && !t.cleared), 'the Undo lasts 10 s');
  d.click({ 'data-sp-act': 'undo' });
  await settle();
  const undo = d.calls.filter((c) => c.init && c.init.method === 'PUT')[1];
  assert.deepStrictEqual(JSON.parse(undo.init.body), { profile: null }, 'undo to "never chose" clears the stored choice');
  assert.ok(!/data-sp-act="undo"/.test(d.els.spStatus.innerHTML), 'no Undo of an Undo');
});

test('profile dashboard: the Undo link goes away when its 10 s are up', async () => {
  const d = driver([put(FX.applied_exact.profile, { id: 'speed', source: 'chosen' }), ok({ features: [], profile: FX.applied_exact.profile })]);
  d.m.spRender(FX.shipped_default.profile);
  d.m.initFeaturesUi();
  d.choose(2);
  await d.live()[0].fn();
  assert.match(d.els.spStatus.innerHTML, /data-sp-act="undo"/);
  d.timers.filter((t) => t.ms === 10000 && !t.cleared)[0].fn();
  assert.ok(!/data-sp-act="undo"/.test(d.els.spStatus.innerHTML));
});

test('profile dashboard: the Apply link sends the profile the gateway named', async () => {
  const d = driver([put(FX.applied_exact.profile, { id: null, source: 'default' }), ok({ features: [], profile: FX.applied_exact.profile })]);
  d.m.spRender(FX.default.profile);                       // two features ready: the gateway offers Apply for balanced
  d.m.initFeaturesUi();
  d.click({ 'data-sp-act': 'apply', 'data-sp-id': 'balanced' });
  await settle();
  assert.deepStrictEqual(JSON.parse(d.calls[0].init.body), { profile: 'balanced' });
  const bad = driver([]);
  bad.m.spRender(FX.default.profile);
  bad.m.initFeaturesUi();
  bad.click({ 'data-sp-act': 'apply', 'data-sp-id': '"><img>' });
  await settle();
  assert.strictEqual(bad.calls.length, 0, 'an id the page does not know is never sent');
});

test('profile dashboard: a refused change says why in words, re-reads the list, and puts the radios back on the server\'s choice', async () => {
  const d = driver([{ ok: false, status: 400, json: { error: 'bad_profile' } }, ok({ features: [], profile: FX.shipped_default.profile })]);
  d.m.spRender(FX.shipped_default.profile);
  d.m.initFeaturesUi();
  d.choose(0);
  await d.live()[0].fn();
  assert.strictEqual(d.els.featuresAlert.textContent, 'That profile is not available.');
  assert.strictEqual(d.els.featuresAlert.hidden, false);
  assert.strictEqual(d.calls[1].path, '/api/v1/features');
  assert.deepStrictEqual(d.checked(), [], 'back to the server: no stored choice');
  const old = driver([{ ok: false, status: 400, json: { error: 'bad_json' } }, ok({ features: [], profile: undefined })]);
  old.m.spRender(FX.shipped_default.profile);
  old.m.initFeaturesUi();
  old.choose(0);
  await old.live()[0].fn();
  assert.match(old.els.featuresAlert.textContent, /too old for savings profiles/);
});

test('profile dashboard: an unreachable gateway is said in words and leaves the radios where the server last had them', async () => {
  const d = driver([{ reject: true }]);
  d.m.spRender(FX.shipped_default.profile);
  d.m.initFeaturesUi();
  d.choose(2);
  await d.live()[0].fn();
  assert.match(d.els.featuresAlert.textContent, /could not be reached/);
  assert.deepStrictEqual(d.checked(), [], 'back to the server: no stored choice');
  assert.strictEqual(d.box().attrs['aria-busy'], 'false');
});

test('profile dashboard: the info button opens and closes the popover and keeps aria-expanded true to it', () => {
  const d = driver([]);
  d.m.spRender(FX.shipped_default.profile);
  d.m.initFeaturesUi();
  d.els.spInfo = d.document.getElementById('spInfo');
  d.els.spInfo.hidden = true;
  const btn = { attrs: { 'data-sp-act': 'info' }, getAttribute(k) { return this.attrs[k]; }, setAttribute(k, v) { this.attrs[k] = v; } };
  d.box().listeners.click({ target: btn });
  assert.strictEqual(d.els.spInfo.hidden, false); assert.strictEqual(btn.attrs['aria-expanded'], 'true');
  d.box().listeners.click({ target: btn });
  assert.strictEqual(d.els.spInfo.hidden, true); assert.strictEqual(btn.attrs['aria-expanded'], 'false');
});

test('profile dashboard: a feature row set by a profile says so, and its reset link names the profile when the row has one', () => {
  const d = driver([]);
  const row = { id: 'hoist', label: 'Hoist', group: 'G', summary: 's', proof: 'p', docs: 'd', env: 'E', states: ['off', 'shadow', 'on'],
    state: 'on', editable: true, live: true, wired: true, locked_by: null, source: 'profile', profile_state: 'on' };
  assert.match(d.m.featureRowHtml(row), /On &middot; set by profile/);
  assert.ok(!/feat-reset/.test(d.m.featureControlHtml(row)), 'no reset link when the profile is what decides');
  assert.match(d.m.featureControlHtml(Object.assign({}, row, { source: 'override', state: 'off' })), /data-state="__clear">Use profile setting</);
  assert.match(d.m.featureControlHtml(Object.assign({}, row, { source: 'override', state: 'off', profile_state: null })), /data-state="__clear">Use environment setting</);
});

test('profile dashboard: every server string is escaped on its way to the page', () => {
  const evil = JSON.parse(JSON.stringify(FX.custom.profile));
  evil.status.text = '<img src=x onerror=alert(1)>';
  evil.note = '<script>x</script>';
  evil.options[0].detail = '"><b>detail</b>'; evil.options[0].caption = '<i>cap</i>'; evil.options[0].label = '<u>L</u>';
  evil.held = [{ id: 'a', label: '<svg onload=x>', by: 'override', state: 'off' }];
  evil.status.action = { kind: 'apply', profile: 'speed', label: '<b>Apply</b>' };
  const d = driver([]);
  d.m.spRender(evil);
  const all = d.els.spStatus.innerHTML + d.els.spInfo.innerHTML;
  assert.ok(!/<img|<script|<svg|<u>|"><b>/.test(all), all);
  assert.match(all, /&lt;img/);
  assert.strictEqual(d.caps[0].textContent, '<i>cap</i>', 'captions are assigned as text, never parsed as markup');
});

test('profile dashboard: no state\'s copy names a plan or a price', () => {
  for (const [name, state] of Object.entries(FX)) {
    const d = driver([]);
    d.m.spRender(state.profile);
    assert.ok(!PRICE_WORDS.test(d.els.spStatus.innerHTML + d.els.spInfo.innerHTML + d.caps.map((c) => c.textContent).join(' ')), name);
  }
});

test('profile dashboard: initFeaturesUi wires the control, and a page without it does nothing', () => {
  const d = driver([]);
  d.m.initFeaturesUi();
  assert.deepStrictEqual(Object.keys(d.box().listeners).sort(), ['change', 'click']);
  const bare = new Function('document', 'api', 'setTimeout', 'clearTimeout', fnSource(JS, 'esc') + '\n' + FEAT_BLOCK() + '\nreturn { spInit, spRender };')(
    { getElementById: () => null }, () => Promise.resolve({ ok: true }), setTimeout, clearTimeout);
  bare.spInit(); bare.spRender(FX.default.profile);          // neither throws when the element is missing
});

test('profile dashboard: the switch is off until a profile is chosen, and sends the choice or clears it', async () => {
  assert.match(FIELDSET, /<input type="checkbox" id="spOn" name="savingsProfileOn" role="switch">/);
  const base = FX.default.profile;
  const d = driver([]);
  d.m.spInit();
  d.m.spRender(base);
  const sw = d.document.getElementById('spOn');
  assert.strictEqual(base.selected.source, 'default');
  assert.strictEqual(sw.checked, false, 'the preselected default is not in effect');

  d.m.spRender({ ...base, selected: { ...base.selected, source: 'chosen' } });
  assert.strictEqual(sw.checked, true);

  const sent = () => d.calls.filter((c) => c.path === '/api/v1/features/profile').map((c) => JSON.parse(c.init.body).profile);
  sw.checked = false;
  d.box().listeners.change({ target: { name: 'savingsProfileOn', checked: false } });
  await new Promise((r) => setImmediate(r));
  d.m.spRender(base);
  d.box().listeners.change({ target: { name: 'savingsProfileOn', checked: true } });
  await new Promise((r) => setImmediate(r));
  assert.deepStrictEqual(sent(), [null, base.selected.id]);
});
