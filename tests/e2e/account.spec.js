'use strict';
// ACCOUNT TAB — the paid-tier UI the Cheaper desktop app shows inside this dashboard.
//
// The desktop's preload attaches window.cheaper to whatever page its window loads. These
// tests stand in for it with a STUB BRIDGE injected before any page script runs
// (addInitScript), against the REAL gateway and the REAL dashboard.html. They prove: a plain
// browser sees nothing new; with the bridge the Account tab, tier badge, Upgrade button,
// pitch line and savings-vs-fee card mount and work; the print stylesheet drops them; and the
// new surface passes axe in whichever theme the project runs in.
//
// Nothing here mutates the gateway's store, so it runs in every project with the others.

const { test, expect, expectClean } = require('./fixtures');
const AxeBuilder = require('@axe-core/playwright').default;

// The bridge view in THIS build (contract `bridge_view`): no tier, no plan, no `upgradeAvailable`. The
// dashboard shows billing UI (Plan row, badge, Upgrade, Manage plan, price, fee card) ONLY when
// `upgradeAvailable === true` (dashboard.html billingOpen()), so FREE below is the email-only account tab.
// FREE / PAID below are the same users once the bridge says billing exists (`upgradeAvailable: true`); the
// tests that exercise the gated pieces use them, and SIGNED_IN / SKIPPED are the billing-off views.
const SIGNED_IN = { enabled: true, signedIn: true, email: 'free.user@example.com', persisted: true };
const SKIPPED = { enabled: true, signedIn: false, persisted: true };
const FREE = { ...SIGNED_IN, accountId: 'acct_e2e', tier: 'free', celebrateUntil: 0, upgradeAvailable: true };
const PAID = { enabled: true, signedIn: true, accountId: 'acct_e2e', email: 'paid.user@example.com', tier: 'saver', celebrateUntil: 0, upgradeAvailable: true,
               subscription: { tier: 'saver', status: 'active', renewsAt: '2027-02-01T00:00:00Z', priceMonthly: 19 } };
const CMP_FREE = { tier: 'free', paid: false, state: 'free', monthly: 40, fee: 0, net: null,
                   pitch: { monthly: 40, saverFee: 19 } };
const CMP_FREE_ZERO = { tier: 'free', paid: false, state: 'free', monthly: 0, fee: 0, net: null, pitch: null };
const CMP_PAID = { tier: 'saver', paid: true, state: 'net-positive', monthly: 100, fee: 19, net: 81, pitch: null };

async function stubBridge(page, cfg) {
  await page.addInitScript((c) => {
    window.__bridgeCalls = [];
    window.cheaper = {
      account: async (a) => { window.__bridgeCalls.push('account:' + a); return c.account; },
      subscription: async () => { window.__bridgeCalls.push('subscription'); return { account: c.account, subscription: c.account.subscription || null, comparison: c.comparison }; },
      upgrade: async () => { window.__bridgeCalls.push('upgrade'); return { ok: true }; },
      onChanged: () => {},
    };
  }, cfg);
}
const calls = (page) => page.evaluate(() => window.__bridgeCalls);

test.describe('account tab', () => {
  test('in a plain browser (no bridge) nothing new is visible and #account falls back to Dashboard',
    async ({ dash, pageErrors }) => {
      const page = await dash.open('account');
      await expect(page.locator('#accountTab')).toBeHidden();
      await expect(page.locator('#tierBadge')).toBeHidden();
      await expect(page.locator('#upgradeBtn')).toBeHidden();
      await expect(page.locator('#pitchLine')).toBeHidden();
      await expect(page.locator('#tab-account')).toBeHidden();
      await expect(page.locator('#tab-dashboard')).toHaveClass(/active/);
      expectClean(pageErrors, 'a bridge-less dashboard logged problems');
    });

  test('bridge reports the paid tier disabled: same as a plain browser', async ({ dash, page, pageErrors }) => {
    await stubBridge(page, { account: { enabled: false, signedIn: false, tier: 'free' }, comparison: null });
    await dash.open('account');
    await expect(page.locator('#accountTab')).toBeHidden();
    await expect(page.locator('#tab-dashboard')).toHaveClass(/active/);
    expectClean(pageErrors, 'a disabled bridge logged problems');
  });

  test('free user: tab, Free badge, Upgrade, pitch and fee card mount; #account deep link lands on it',
    async ({ dash, page, pageErrors }) => {
      await stubBridge(page, { account: FREE, comparison: CMP_FREE });
      await dash.open('account'); // a cold start straight onto #account, before the bridge answered
      await expect(page.locator('#accountTab')).toBeVisible();
      // The cold-start link is re-routed once the tab exists, not dropped to Dashboard.
      await expect(page.locator('#tab-account')).toHaveClass(/active/);
      await expect(page.locator('#tab-account')).toBeVisible();
      await expect(page.locator('#tierBadge')).toHaveText('Free');
      await expect(page.locator('#upgradeBtn')).toBeVisible();
      await expect(page.locator('#pitchLine')).toContainText('could have saved you $40.00 a month');
      await expect(page.locator('#pitchLine')).toContainText('That is what routing already saves on the free plan, not what Saver adds.');
      await expect(page.locator('#pitchLine')).toContainText('Saver is $19 a month.');
      await expect(page.locator('#pitchLine')).not.toContainText('for itself');
      await expect(page.locator('#accountBody')).toContainText('free.user@example.com');
      await expect(page.locator('#feeCard')).toContainText('$40.00');
      const text = await page.locator('#tab-account').innerText();
      expect(text).not.toMatch(/NaN|undefined|\[object Object\]|Infinity/);
      expectClean(pageErrors, 'the Account tab logged problems');
    });

  test('Upgrade (header pill and Account tab button) calls the bridge and nothing else', async ({ dash, page }) => {
    await stubBridge(page, { account: FREE, comparison: CMP_FREE });
    await dash.open('account');
    await page.locator('#upgradeBtn').click();
    await page.locator('#accountActions button[data-act="upgrade"]').click();
    const c = await calls(page);
    expect(c.filter((x) => x === 'upgrade')).toHaveLength(2);
    expect(c.filter((x) => x.startsWith('account:'))).toEqual([]);
  });

  test('zero savings is shown as a measured $0.00 with NO pitch; absent savings is an explanation', async ({ dash, page }) => {
    await stubBridge(page, { account: FREE, comparison: CMP_FREE_ZERO });
    await dash.open('account');
    await expect(page.locator('#feeCard')).toContainText('$0.00');
    await expect(page.locator('#pitchLine')).toBeHidden();
  });

  test('billing OFF (no upgradeAvailable): a signed-in user sees email, Manage account and Sign out; no badge, pill, pitch, plan or fee card',
    async ({ dash, page, pageErrors }) => {
      await stubBridge(page, { account: SIGNED_IN, comparison: CMP_FREE });
      await dash.open('account');
      await expect(page.locator('#accountTab')).toBeVisible();
      await expect(page.locator('#tab-account')).toHaveClass(/active/);
      await expect(page.locator('#accountBody')).toContainText('free.user@example.com');
      await expect(page.locator('#accountActions button[data-act="manage"]')).toHaveText('Manage account');
      await expect(page.locator('#accountActions button[data-act="signout"]')).toBeVisible();
      await expect(page.locator('#tierBadge')).toBeHidden();
      await expect(page.locator('#upgradeBtn')).toBeHidden();
      await expect(page.locator('#pitchLine')).toBeHidden();
      await expect(page.locator('#feePanel')).toBeHidden();
      await expect(page.locator('#accountPrivacy')).toContainText('Your savings figures are computed on this computer from your local chat logs.');
      const text = await page.locator('#tab-account').innerText();
      expect(text).not.toMatch(/Upgrade|Saver|Plan fee|\$19|NaN|undefined|\[object Object\]/);
      expectClean(pageErrors, 'the email-only Account tab logged problems');
    });

  test('billing OFF: Manage account calls the bridge manage action and nothing else', async ({ dash, page }) => {
    await stubBridge(page, { account: SIGNED_IN, comparison: null });
    await dash.open('account');
    await page.locator('#accountActions button[data-act="manage"]').click();
    expect((await calls(page)).filter((x) => x.startsWith('account:') || x === 'upgrade')).toEqual(['account:manage']);
  });

  test('skipped (signed out) user: Not signed in and Sign in only, the privacy sentence, nothing billing-shaped', async ({ dash, page }) => {
    await stubBridge(page, { account: SKIPPED, comparison: null });
    await dash.open('account');
    await expect(page.locator('#accountBody')).toContainText('Not signed in. Free-tier analytics work without an account.');
    await expect(page.locator('#accountActions button[data-act="signin"]')).toBeVisible();
    await expect(page.locator('#accountActions button')).toHaveCount(1);
    await expect(page.locator('#accountPrivacy')).toBeVisible();
    for (const id of ['#tierBadge', '#upgradeBtn', '#pitchLine', '#feePanel']) await expect(page.locator(id)).toBeHidden();
  });

  test('upgradeAvailable false or "true" behaves like absent (only the boolean true opens the gate)', async ({ dash, page }) => {
    for (const v of [false, 'true']) {
      await stubBridge(page, { account: { ...SIGNED_IN, tier: 'free', upgradeAvailable: v }, comparison: CMP_FREE });
      await dash.open('account');
      await expect(page.locator('#upgradeBtn')).toBeHidden();
      await expect(page.locator('#feePanel')).toBeHidden();
      await expect(page.locator('#accountActions button[data-act="manage"]')).toHaveText('Manage account');
    }
  });

  test('paid user: amber badge, no Upgrade, no pitch, net figure, Manage plan calls the bridge', async ({ dash, page }) => {
    await stubBridge(page, { account: PAID, comparison: CMP_PAID });
    await dash.open('account');
    await expect(page.locator('#tierBadge')).toHaveText('Saver');
    await expect(page.locator('#tierBadge')).toHaveClass(/paid/);
    await expect(page.locator('#upgradeBtn')).toBeHidden();
    await expect(page.locator('#pitchLine')).toBeHidden();
    await expect(page.locator('#feeCard')).toContainText('$81.00');
    await expect(page.locator('#feeCard')).toContainText('net positive by $81.00');
    await expect(page.locator('#accountBody')).toContainText('Renews');
    await page.locator('#accountActions button[data-act="manage"]').click();
    expect(await calls(page)).toContain('account:manage');
  });

  test('printing drops the Account pane, the badge and the pitch (an email is not report content)',
    async ({ dash, page }) => {
      await stubBridge(page, { account: FREE, comparison: CMP_FREE });
      await dash.open('account');
      await expect(page.locator('#tab-account')).toBeVisible();
      await page.emulateMedia({ media: 'print' });
      await expect(page.locator('#tab-account')).toBeHidden();
      await expect(page.locator('#tierBadge')).toBeHidden();
      await expect(page.locator('#pitchLine')).toBeHidden();
    });

  for (const [label, cfg] of [['free', { account: FREE, comparison: CMP_FREE }], ['paid', { account: PAID, comparison: CMP_PAID }],
    ['billing-off', { account: SIGNED_IN, comparison: CMP_FREE }]]) {
    test(`the ${label} Account tab has no WCAG 2.1 A/AA violations`, async ({ dash, page }, testInfo) => {
      await stubBridge(page, cfg);
      await dash.open('account');
      await expect(page.locator(label === 'billing-off' ? '#accountActions button[data-act="manage"]' : '#feeCard .card').first()).toBeVisible();
      // Scoped to the Account surface. The whole-page scan is a11y.spec.js's job, and in the
      // LIGHT theme it currently fails on every tab at the unmodified base commit 53727da
      // (control run, identical): `#provenance > b` -- the red "catalog is over 45 days old"
      // text -- fails color-contrast once model_prices.json is >45 days stale. That defect
      // is the catalog's, not this tab's, and must not mask or be blamed on it.
      const r = await new AxeBuilder({ page })
        .include('#tab-account').include('#accountTab').include('#tierBadge').include('#upgradeBtn').include('#pitchLine')
        .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
      const msg = r.violations.map((x) => `${x.id} (${x.impact}): ${x.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`).join('\n  ');
      expect(r.violations, `${testInfo.project.name} ${label}:\n  ${msg}`).toEqual([]);
      // Non-empty companion: a scan that matched no element passes vacuously. color-contrast is
      // THE rule that fails page-wide in light mode, so it must be shown to have been evaluated
      // (and passed) on these elements, not merely not reported.
      expect(r.passes.map((x) => x.id), 'axe never evaluated color-contrast on the Account surface').toContain('color-contrast');
    });
  }
});
