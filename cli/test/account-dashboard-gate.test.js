'use strict';
// The optional-account dashboard gate (design D1, errata A1/D3) and the one sentence the account
// work edits now.
//
// WHAT THIS PINS
//   1. The BILLING GATE. The Plan row, the header Upgrade pill, "Upgrade to Saver", "Manage plan",
//      the tier badge, the pitch line (it carries a price) and the savings-vs-fee panel are shown
//      ONLY while the bridge view says `upgradeAvailable === true`: the boolean, nothing truthy.
//      With it absent a signed-in user sees their email, "Manage account" and Sign out; a signed-out
//      (skipped) user sees "Not signed in" and Sign in. The account service sends no plan, tier or
//      entitlement at all (contract `bridge_view.never_present`), so the page must work without them.
//   2. The COPY edited now (the Account tab sentence), and the claims it replaced pinned ABSENT. The
//      "Nothing is sent anywhere" sentences are NOT edited here: they are true until the base
//      constant is filled, so they are release-time items (errata A6/D4) listed in the overview doc;
//      a test below makes sure that list cannot silently disappear.
//
// The page's own functions are LIFTED out of dashboard.html and EXECUTED (the technique html.test.js
// uses); nothing here restates a rule the page owns. Pure node: no browser, no network. The
// Playwright counterpart is tests/e2e/account.spec.js, which this lane could not run.

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..', '..');
const APP = path.join(__dirname, '..', 'assets', 'gateway', 'app');
const HTML = fs.readFileSync(path.join(APP, 'dashboard.html'), 'utf8');
const CHART = fs.readFileSync(path.join(APP, 'chart_primitives.js'), 'utf8');
const CONTRACT = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'account-contract-v1.json'), 'utf8'));

// Whitespace-normalised view: a sentence wrapped across source lines still matches (grep would not).
const flat = (s) => String(s).replace(/\s+/g, ' ');

function scriptBlocks(html) {
  html = String(html).replace('__CHART_LIB__', () => CHART);
  const re = /<script(?![^>]*\btype\s*=\s*["']application\/json["'])[^>]*>([\s\S]*?)<\/script>/gi;
  const out = [];
  let m;
  while ((m = re.exec(html)) !== null) if (m[1].trim()) out.push(m[1]);
  return out;
}
const JS = scriptBlocks(HTML).join('\n');

function fnSource(js, name) {
  const needle = `function ${name}(`;
  const i = js.indexOf(needle);
  assert.ok(i >= 0, `dashboard.html no longer declares function ${name}()`);
  assert.strictEqual(js.lastIndexOf(needle), i, `dashboard.html declares function ${name}() more than once`);
  let depth = 0;
  for (let j = js.indexOf('{', i); j < js.length; j++) {
    if (js[j] === '{') depth++;
    else if (js[j] === '}' && --depth === 0) return js.slice(i, j + 1);
  }
  assert.fail(`function ${name}() has unbalanced braces`);
}

const PURE = ['num', 'measuredValue', 'money', 'esc', 'capTier', 'billingOpen', 'acctTier', 'upgradeOpen', 'paidPlan',
  'accountBodyHtml', 'accountActionsHtml', 'accountPitchText', 'feeCardHtml'];

function pure() {
  return new Function(PURE.map((n) => fnSource(JS, n)).join('\n\n')
    + '\nreturn { billingOpen, acctTier, upgradeOpen, paidPlan, accountBodyHtml, accountActionsHtml, accountPitchText, feeCardHtml };')();
}

// The real renderAccountUi / refreshAccount against a fake DOM and a stub bridge.
function mount(bridge) {
  const els = {};
  const el = (id) => (els[id] = els[id] || { id, hidden: undefined, innerHTML: '', textContent: '', className: '',
    listeners: {}, addEventListener(t, f) { this.listeners[t] = f; } });
  const doc = { getElementById: el };
  const fns = [...PURE, 'acctBridge', 'renderAccountUi', 'refreshAccount'];
  const api = new Function('document', 'window', 'location',
    'var lastPeek = null; var acctLast = null; var acctCelebrate = null;\n'
    + "var TABS = ['dashboard', 'reports', 'logs', 'monitor'];\n"
    + 'function showTab(){}\nfunction currentTab(){ return "dashboard"; }\n'
    + fns.map((n) => fnSource(JS, n)).join('\n\n')
    + '\nreturn { refreshAccount, TABS };')(doc, { cheaper: bridge }, { hash: '' });
  return { api, els };
}
const bridgeFor = (account, comparison) => ({
  account: async () => null, upgrade: async () => ({}), onChanged() {},
  subscription: async () => ({ account, comparison }),
});
const CMP = { tier: 'free', paid: false, state: 'free', monthly: 40, fee: 0, net: null, pitch: { monthly: 40, saverFee: 19 } };
// The view the desktop gives this page in THIS build: the contract's bridge_view keys, no tier.
const VIEW = { enabled: true, signedIn: true, email: 'me@example.com', persisted: true };
const BILLING = { ...VIEW, tier: 'free', upgradeAvailable: true, celebrateUntil: 0 };

// ---------------------------------------------------------------------------------------------
// 1. The gate: pure helpers
// ---------------------------------------------------------------------------------------------

test('billingOpen: true only for the boolean true', () => {
  const P = pure();
  assert.strictEqual(P.billingOpen({ upgradeAvailable: true }), true);
  for (const [why, a] of [['absent', {}], ['false', { upgradeAvailable: false }], ['the string "true"', { upgradeAvailable: 'true' }],
    ['the number 1', { upgradeAvailable: 1 }], ['an object', { upgradeAvailable: {} }], ['null', { upgradeAvailable: null }],
    ['no account', null], ['an undefined account', undefined]]) {
    assert.strictEqual(P.billingOpen(a), false, `billingOpen must refuse: ${why}`);
  }
});

test('acctTier: ABSENT MEANS FREE; only a non-empty string is a plan', () => {
  const P = pure();
  assert.strictEqual(P.acctTier({ tier: 'saver' }), 'saver');
  for (const a of [null, undefined, {}, { tier: '' }, { tier: null }, { tier: 7 }, { tier: {} }]) {
    assert.strictEqual(P.acctTier(a), 'free', JSON.stringify(a));
  }
});

test('upgradeOpen / paidPlan: both need signed in AND the boolean gate; they split on the plan', () => {
  const P = pure();
  assert.strictEqual(P.upgradeOpen({ signedIn: true, upgradeAvailable: true, tier: 'free' }), true);
  assert.strictEqual(P.upgradeOpen({ signedIn: true, upgradeAvailable: true }), true, 'no tier at all is free');
  assert.strictEqual(P.paidPlan({ signedIn: true, upgradeAvailable: true, tier: 'saver' }), true);
  const off = [{}, { upgradeAvailable: false }, { upgradeAvailable: 'true' }, { upgradeAvailable: 1 }];
  for (const f of off) {
    for (const tier of ['free', 'saver', undefined]) {
      const a = { signedIn: true, tier, ...f };
      assert.strictEqual(P.upgradeOpen(a), false, `upgradeOpen ${JSON.stringify(a)}`);
      assert.strictEqual(P.paidPlan(a), false, `paidPlan ${JSON.stringify(a)}`);
    }
  }
  assert.strictEqual(P.upgradeOpen({ signedIn: false, upgradeAvailable: true, tier: 'free' }), false);
  assert.strictEqual(P.paidPlan({ signedIn: false, upgradeAvailable: true, tier: 'saver' }), false);
  assert.strictEqual(P.upgradeOpen({ signedIn: true, upgradeAvailable: true, tier: 'saver' }), false, 'a paid user is never offered Upgrade');
  assert.strictEqual(P.paidPlan({ signedIn: true, upgradeAvailable: true, tier: 'free' }), false);
  assert.strictEqual(P.upgradeOpen(null), false); assert.strictEqual(P.paidPlan(undefined), false);
});

// ---------------------------------------------------------------------------------------------
// 2. Body and buttons
// ---------------------------------------------------------------------------------------------

test('billing OFF, signed in: email, Manage account and Sign out only', () => {
  const P = pure();
  // A stale bridge that still sends a plan, a renewal and a timed-out poll must not leak any of it.
  for (const extra of [{}, { upgradeAvailable: false }, { upgradeAvailable: 'true' },
    { tier: 'saver', upgradeAvailable: 1, upgradePollTimedOut: true, subscription: { renewsAt: '2027-01-05T12:00:00Z' } }]) {
    const a = { ...VIEW, ...extra };
    const acts = P.accountActionsHtml(a);
    assert.match(acts, /data-act="manage">Manage account<\/button>/);
    assert.match(acts, /data-act="signout"/);
    assert.ok(!/Upgrade|Manage plan|data-act="upgrade"|data-act="refresh"/.test(acts), `billing control leaked for ${JSON.stringify(extra)}\n${acts}`);
    const body = P.accountBodyHtml(a);
    assert.match(body, /<span>Email<\/span><span>me@example\.com<\/span>/);
    assert.ok(!/Plan|Renews|Free|Saver/.test(body), `plan copy leaked for ${JSON.stringify(extra)}\n${body}`);
  }
});

test('billing ON: the Plan row, Upgrade to Saver / Manage plan and Refresh come back (old behaviour)', () => {
  const P = pure();
  const free = P.accountActionsHtml(BILLING);
  assert.match(free, /data-act="upgrade">Upgrade to Saver<\/button>/); assert.match(free, /data-act="signout"/);
  assert.ok(!/data-act="manage"/.test(free));
  assert.match(P.accountBodyHtml(BILLING), /<span>Plan<\/span><span>Free<\/span>/);
  const paid = { ...BILLING, tier: 'saver', upgradePollTimedOut: true, subscription: { renewsAt: '2027-01-05T12:00:00Z' } };
  const pa = P.accountActionsHtml(paid);
  assert.match(pa, /data-act="manage">Manage plan<\/button>/); assert.match(pa, /data-act="refresh"/);
  assert.ok(!/data-act="upgrade"/.test(pa));
  assert.match(P.accountBodyHtml(paid), /class="green">Saver/); assert.match(P.accountBodyHtml(paid), /Renews/);
  // Billing on with no tier at all: absent means free, so Upgrade, never a blank plan.
  const bare = { ...VIEW, upgradeAvailable: true };
  assert.match(P.accountActionsHtml(bare), /data-act="upgrade"/);
  assert.match(P.accountBodyHtml(bare), /<span>Plan<\/span><span>Free<\/span>/);
});

test('signed out (skipped): Not signed in and Sign in only, whatever the flags say', () => {
  const P = pure();
  for (const f of [{}, { upgradeAvailable: true }, { upgradeAvailable: true, tier: 'saver' }]) {
    const a = { enabled: true, signedIn: false, ...f };
    assert.match(P.accountBodyHtml(a), /Not signed in\. Free-tier analytics work without an account\./);
    const acts = P.accountActionsHtml(a);
    assert.match(acts, /data-act="signin"/); assert.ok(!/Upgrade|Manage|signout/.test(acts), acts);
  }
});

test('a hostile email is escaped by esc() with the gate closed AND open', () => {
  const P = pure();
  for (const extra of [{}, { upgradeAvailable: true, tier: 'free' }]) {
    const body = P.accountBodyHtml({ ...VIEW, ...extra, email: '<img src=x onerror=alert(1)>"\'&' });
    assert.ok(!/<img/.test(body), 'raw <img survived\n' + body);
    assert.match(body, /&lt;img src=x onerror=alert\(1\)&gt;&quot;&#39;&amp;|&lt;img/, body);
  }
  const body = P.accountBodyHtml({ ...VIEW, email: '<script>alert(1)</script>' });
  assert.ok(!/<script/.test(body)); assert.match(body, /&lt;script&gt;/);
});

test('the keychain notice still shows when the bridge says persisted is false, gate closed or open', () => {
  const P = pure();
  assert.match(P.accountBodyHtml({ ...VIEW, persisted: false }), /keychain is unavailable/);
  assert.match(P.accountBodyHtml({ ...BILLING, persisted: false }), /keychain is unavailable/);
  assert.ok(!/keychain/.test(P.accountBodyHtml(VIEW)), 'no notice when persisted is true');
});

// ---------------------------------------------------------------------------------------------
// 3. Mounted against the page's own renderAccountUi
// ---------------------------------------------------------------------------------------------

test('mounted, signed-in with NO upgradeAvailable: tab shows email; badge, pill, pitch, plan and fee panel stay hidden', async () => {
  const m = mount(bridgeFor(VIEW, CMP));
  await m.api.refreshAccount();
  assert.strictEqual(m.els.accountTab.hidden, false);
  assert.ok(m.api.TABS.includes('account'));
  assert.match(m.els.accountBody.innerHTML, /me@example\.com/);
  assert.match(m.els.accountActions.innerHTML, /Manage account/);
  assert.match(m.els.accountActions.innerHTML, /data-act="signout"/);
  assert.strictEqual(m.els.tierBadge.hidden, true, 'the tier badge names a plan');
  assert.strictEqual(m.els.upgradeBtn.hidden, true, 'the header Upgrade pill');
  assert.strictEqual(m.els.pitchLine.hidden, true, 'the pitch line quotes a price');
  assert.strictEqual(m.els.pitchLine.textContent, '');
  assert.strictEqual(m.els.feePanel.hidden, true, 'the savings-vs-fee panel');
  assert.strictEqual(m.els.feeCard.innerHTML, '', 'the fee card is not even rendered into the hidden panel');
  const visible = m.els.accountBody.innerHTML + m.els.accountActions.innerHTML + m.els.tierBadge.textContent + m.els.pitchLine.textContent;
  assert.ok(!/Upgrade|Saver|\$19|Plan fee|Free\b|Manage plan/.test(visible), 'no plan, price or upgrade word in the visible account markup\n' + visible);
});

test('mounted, a stale bridge sending a paid tier and a celebration without the gate shows nothing billing-shaped', async () => {
  const m = mount(bridgeFor({ ...VIEW, tier: 'saver', celebrateUntil: Date.now() + 60000 }, { paid: true, monthly: 100, fee: 19, net: 81 }));
  await m.api.refreshAccount();
  assert.strictEqual(m.els.tierBadge.hidden, true);
  assert.strictEqual(m.els.feePanel.hidden, true);
  assert.strictEqual(m.els.upgradeBtn.hidden, true);
  assert.ok(!/Saver|is active/.test(m.els.tierBadge.textContent));
});

test('mounted, billing ON, free: badge, pill, pitch and fee panel appear (the gate opens)', async () => {
  const m = mount(bridgeFor(BILLING, CMP));
  await m.api.refreshAccount();
  assert.strictEqual(m.els.tierBadge.hidden, false); assert.strictEqual(m.els.tierBadge.textContent, 'Free');
  assert.strictEqual(m.els.upgradeBtn.hidden, false);
  assert.strictEqual(m.els.pitchLine.hidden, false);
  assert.match(m.els.pitchLine.textContent, /Saver is \$19 a month\./);
  assert.strictEqual(m.els.feePanel.hidden, false);
  assert.match(m.els.feeCard.innerHTML, /\$40\.00/);
  assert.match(m.els.accountActions.innerHTML, /data-act="upgrade"/);
});

test('mounted, upgradeAvailable false or a lookalike: identical to absent', async () => {
  for (const v of [false, 'true', 1, null]) {
    const m = mount(bridgeFor({ ...BILLING, upgradeAvailable: v }, CMP));
    await m.api.refreshAccount();
    for (const id of ['tierBadge', 'upgradeBtn', 'pitchLine', 'feePanel']) assert.strictEqual(m.els[id].hidden, true, `${id} for ${String(v)}`);
    assert.match(m.els.accountActions.innerHTML, /Manage account/, String(v));
  }
});

test('mounted, signed OUT (skipped) with upgradeAvailable true: Sign in only, no badge, pill, pitch or fee panel', async () => {
  const m = mount(bridgeFor({ enabled: true, signedIn: false, upgradeAvailable: true },
    { paid: false, monthly: 40, pitch: { monthly: 40, saverFee: 19 } }));
  await m.api.refreshAccount();
  assert.match(m.els.accountBody.innerHTML, /Not signed in\. Free-tier analytics work without an account\./);
  assert.match(m.els.accountActions.innerHTML, /data-act="signin"/);
  for (const id of ['tierBadge', 'upgradeBtn', 'pitchLine', 'feePanel']) assert.strictEqual(m.els[id].hidden, true, id);
});

test('mounted, billing ON, PAID: amber badge, fee panel and Manage plan; no Upgrade', async () => {
  const paid = { ...BILLING, email: 'p@example.com', tier: 'saver' };
  const m = mount(bridgeFor(paid, { paid: true, monthly: 100, fee: 19, net: 81, pitch: null }));
  await m.api.refreshAccount();
  assert.strictEqual(m.els.tierBadge.hidden, false); assert.strictEqual(m.els.tierBadge.className, 'tierbadge paid');
  assert.strictEqual(m.els.feePanel.hidden, false);
  assert.match(m.els.feeCard.innerHTML, /\$81\.00/);
  assert.strictEqual(m.els.upgradeBtn.hidden, true);
  assert.match(m.els.accountActions.innerHTML, /Manage plan/);
});

test('mounted, bridge disabled: the fee panel and badge are hidden again, not left over from a previous state', async () => {
  const m = mount(bridgeFor({ enabled: false, signedIn: false }, null));
  m.els.feePanel = { hidden: false }; // as if an earlier enabled render had opened it
  await m.api.refreshAccount();
  assert.strictEqual(m.els.feePanel.hidden, true);
  assert.strictEqual(m.els.upgradeBtn.hidden, true);
  assert.strictEqual(m.els.tierBadge.hidden, true);
});

test('markup: the fee panel is hidden in the page with CSS that beats .panel; ONE line un-hides the pill and ONE the badge', () => {
  assert.match(HTML, /<div class="panel" id="feePanel" hidden>/);
  assert.match(HTML, /#feePanel\[hidden\]\{display:none !important;\}/);
  assert.match(HTML, /id="upgradeBtn" hidden/); assert.match(HTML, /id="tierBadge" hidden/);
  const opens = (re) => JS.split('\n').filter((l) => re.test(l) && !/=\s*true\s*;/.test(l));
  const pill = opens(/\bup\.hidden\s*=/);
  assert.strictEqual(pill.length, 1, 'exactly one place can un-hide the Upgrade pill:\n' + pill.join('\n'));
  assert.match(pill[0], /up\.hidden = !upOk;/);
  const badge = opens(/\bbadge\.hidden\s*=/);
  assert.strictEqual(badge.length, 1, 'exactly one place can un-hide the tier badge:\n' + badge.join('\n'));
  assert.match(badge[0], /badge\.hidden = !badgeOn;/);
});

test('the page reads every key the contract bridge_view lists, and never REQUIRES one it says is never present', () => {
  const bv = CONTRACT.bridge_view;
  assert.ok(bv && bv.keys.length >= 6, 'the vendored contract has a bridge_view block');
  for (const k of bv.keys) assert.ok(new RegExp('\\ba\\.' + k + '\\b').test(JS), `dashboard.html never reads a.${k}`);
  // `tier`, `plan`, `entitlements` and `price` are not in this build's view; the page may read `tier`
  // only behind the billing gate (acctTier), and never `plan`, `entitlements` or `price` at all.
  for (const k of ['plan', 'entitlements', 'price']) {
    assert.ok(bv.never_present.includes(k));
    assert.ok(!new RegExp('\\ba\\.' + k + '\\b').test(JS), `the dashboard reads a.${k}, which the bridge never sends`);
  }
  assert.ok(bv.never_present.includes('tier') && bv.never_present.includes('token') && bv.never_present.includes('access_token'));
  assert.ok(!/\ba\.(token|access_token)\b/.test(JS), 'the page must never read a token from the bridge');
});

// ---------------------------------------------------------------------------------------------
// 4. The copy
// ---------------------------------------------------------------------------------------------

const TAB_COPY = 'Your savings figures are computed on this computer from your local chat logs. '
  + 'Signing in tells Cheaper who you are; your figures stay on this computer unless you turn on sync.';

test('copy: the Account tab sentence (design 13.4 row 1) lives in the Account panel, before the gated fee panel', () => {
  const pane = /<section class="tabpane" id="tab-account">[\s\S]*?<\/section>/.exec(HTML);
  assert.ok(pane, 'the Account pane exists');
  const f = flat(pane[0]);
  assert.ok(f.includes(`<div class="empty-note" id="accountPrivacy">${TAB_COPY}</div>`), 'the new sentence, in its own note');
  assert.ok(f.indexOf('id="accountActions"') < f.indexOf('id="accountPrivacy"'));
  assert.ok(f.indexOf('id="accountPrivacy"') < f.indexOf('id="feePanel"'), 'visible even while the fee panel is hidden');
});

test('copy: the Account tab no longer claims "never uploaded" or a fetch from Own a Square', () => {
  const f = flat(HTML);
  for (const old of ['are never uploaded', 'The only request this makes is a read-only fetch',
    'subscription status from Own a Square', 'Payment happens on the Own a Square']) {
    assert.ok(!f.includes(old), `the superseded claim is back: "${old}"`);
  }
});

test('copy: the fee panel keeps one honest payment sentence and names no provider', () => {
  const pane = /<div class="panel" id="feePanel" hidden>[\s\S]*?<\/div>\s*<\/div>/.exec(HTML);
  assert.ok(pane, 'the fee panel exists');
  assert.ok(flat(pane[0]).includes('Payment happens in your browser &mdash; this app never sees card details.'));
  assert.ok(!/Own a Square|Stripe/i.test(pane[0]), 'billing provider names belong to cheaper-web, not this page');
});

test('copy: the Manage account label and the signed-out sentence', () => {
  assert.ok(flat(HTML).includes('data-act="manage">Manage account</button>'));
  assert.ok(flat(HTML).includes('Not signed in. Free-tier analytics work without an account.'), 'a skipped user sees what they saw before');
});

test('copy: the "Nothing is sent anywhere" sentences are NOT edited yet and the release checklist still lists them', () => {
  // True until the base constant is filled (no account can sync before then), so they change in the
  // release that fills it (errata A6/D4). The dashboard wall and the gateway's 401 page say it today;
  // the overview doc is the durable list, so a deleted checklist row fails here.
  assert.ok(flat(HTML).includes('Nothing is sent anywhere — the token never leaves this machine.'));
  const doc = flat(fs.readFileSync(path.join(ROOT, 'docs', 'account', '2026-12-21-account-overview.md'), 'utf8'));
  for (const needle of ['## Release-time checklist', 'Nothing is sent anywhere', 'cli/assets/gateway/app/dashboard.html',
    'cli/assets/gateway/app/app.py', 'README.md', '100% local', 'tagline']) {
    assert.ok(doc.includes(needle), `the overview doc's release checklist no longer mentions: ${needle}`);
  }
});

test('the page never names an account host, a password field or a token store', () => {
  // The dashboard talks to the desktop bridge only. Secrets, hosts and the keychain stay in the
  // desktop main process (design S7/S8); a fetch to an account origin from this page would put a
  // credential-shaped request in a page the gateway serves. (G6 in the gateway tests scans the same
  // literals; this is the page-local copy that also bans a password input.)
  assert.ok(!/account\.cheaper\.app|api\/v1\/(token|me|revoke)\b/.test(HTML), 'an account host or native route is named in the page');
  assert.ok(!/type\s*=\s*["']password["']/i.test(HTML), 'a password input exists in the dashboard');
  assert.ok(!/\bchd_[A-Za-z0-9_-]{8,}/.test(HTML), 'a device-token-shaped literal is in the page');
});
