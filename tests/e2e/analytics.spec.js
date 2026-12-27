'use strict';
// SAVINGS ANALYTICS — the waterfall / effort / readiness panels on the Dashboard tab.
//
// The gateway has no /analytics/v1 route yet and does not advertise one, so these tests stand
// in for a future gateway with page.route(): /healthz is fetched for real and gets
// `analytics: true` added, and /analytics/v1 is answered from a fixture. They prove: a gateway
// that does not advertise the route is never asked for it (no request, no console noise, no new
// pixels); an advertised one fills the three panels; the paid card is locked without a paid plan
// and shown with one; an escalation is red and says "extra"; failures name themselves; and the
// new surface passes axe in the project's theme.

const { test, expect, expectClean } = require('./fixtures');
const AxeBuilder = require('@axe-core/playwright').default;

const PAYLOAD = {
  waterfall: [
    { modelId: 'claude-sonnet-4-5', vendorFamily: 'claude', actualCost: 5, counterfactualCost: 50, savings: 45, topEffortLevel: 'high', topSaving: 30 },
    { modelId: 'grok-4', vendorFamily: 'grok', actualCost: 12, counterfactualCost: 10, savings: -2, topEffortLevel: null, topSaving: null },
  ],
  effortBreakdown: [
    { vendorFamily: 'claude', effortLevel: 'low', spend: 1, savings: 4, callCount: 5 },
    { vendorFamily: 'claude', effortLevel: 'high', spend: 4, savings: 41, callCount: 9 },
    { vendorFamily: 'meta', effortLevel: null, spend: 2, savings: 1, callCount: 3 },
  ],
  tierReadiness: [{ vendorFamily: 'claude', fromTier: 'sonnet', toTier: 'haiku', readyPercent: 62 }],
};

async function gateway(page, { advertise = true, status = 200, body = PAYLOAD } = {}) {
  const seen = { analytics: 0, healthz: 0 };
  await page.route('**/healthz*', async (route) => {
    seen.healthz++;
    const res = await route.fetch();
    const j = await res.json();
    // The real gateway now advertises the capability itself, so "not advertised" has to REMOVE the flag.
    const { analytics, ...rest } = j;
    await route.fulfill({ response: res, json: advertise ? { ...rest, analytics: true } : rest });
  });
  await page.route('**/analytics/v1*', async (route) => {
    seen.analytics++;
    await route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });
  });
  return seen;
}
async function bridge(page, account) {
  await page.addInitScript((a) => {
    window.cheaper = {
      account: async () => a, upgrade: async () => ({ ok: true }), onChanged: () => {},
      subscription: async () => ({ account: a, subscription: null, comparison: null }),
    };
  }, account);
}

test.describe('savings analytics', () => {
  test('a gateway that does not advertise analytics is never asked for it, and nothing changes',
    async ({ dash, page, pageErrors }) => {
      const seen = await gateway(page, { advertise: false });
      await dash.open('dashboard');
      await page.waitForTimeout(500);
      expect(seen.analytics).toBe(0);
      await expect(page.locator('#analyticsWrap')).toBeHidden();
      expectClean(pageErrors, 'a non-advertising gateway logged problems (a blind probe would show up here as an HTTP 404)');
    });

  test('advertised: the waterfall and effort panels render on the Dashboard tab, and the readiness card is not in the page without a paid plan',
    async ({ dash, page, pageErrors }) => {
      await gateway(page);
      await dash.open('dashboard');
      await expect(page.locator('#analyticsWrap')).toBeVisible();
      const wf = page.locator('#anWaterfall');
      await expect(wf).toContainText('Where the savings came from');
      await expect(wf).toContainText('Claude');
      await expect(wf).toContainText('$45.00 saved');
      await expect(wf).toContainText('claude-sonnet-4-5 \u00b7 high \u00b7 $30.00 saved');
      // The escalation: red, "extra", never "saved".
      await expect(wf).toContainText('$2.00 extra');
      await expect(wf.locator('.an-s.neg')).toHaveCount(1);
      const ef = page.locator('#anEffort');
      await expect(ef).toContainText('Savings by requested effort');
      await expect(ef.locator('.an-col')).toHaveCount(3);
      await expect(ef).toContainText('no-effort-knob');
      // No bridge, so the plan is unknown: the card is hidden (spec 009 FR-023), with no score and no sentence about plans anywhere.
      await expect(page.locator('#anReadiness')).toBeHidden();
      const text = await page.locator('#analyticsWrap').innerText();
      expect(text).not.toMatch(/paid plans|62%/);
      expect(text).not.toMatch(/NaN|undefined|\[object Object\]|Infinity/);
      expectClean(pageErrors, 'the analytics panels logged problems');
    });

  test('bars are drawn from the data: the shared scale keeps a $5 family visibly smaller than a $50 one', async ({ dash, page }) => {
    await gateway(page);
    await dash.open('dashboard');
    const widths = await page.locator('#anWaterfall .an-bar .trk').evaluateAll((els) => els.map((e) => e.getBoundingClientRect().width));
    expect(widths).toHaveLength(2);
    expect(widths[0]).toBeGreaterThan(widths[1] * 3);
  });

  test('a paid plan (via the desktop bridge) unlocks the readiness card', async ({ dash, page }) => {
    await gateway(page);
    await bridge(page, { enabled: true, signedIn: true, email: 'p@example.com', tier: 'pro', celebrateUntil: 0 });
    await dash.open('dashboard');
    await expect(page.locator('#anReadiness')).toContainText('Claude Sonnet \u2192 Haiku: 62% ready');
  });

  test('a free plan has no readiness card even though the gateway sent the score', async ({ dash, page }) => {
    await gateway(page);
    await bridge(page, { enabled: true, signedIn: true, email: 'f@example.com', tier: 'free', celebrateUntil: 0 });
    await dash.open('dashboard');
    await expect(page.locator('#anReadiness')).toBeHidden();
    expect(await page.locator('main').innerText()).not.toMatch(/paid plans|62%/);
  });

  test('an advertised route that errors names the problem and draws no chart', async ({ dash, page, pageErrors }) => {
    await gateway(page, { status: 503, body: {} });
    await dash.open('dashboard');
    await expect(page.locator('#anWaterfall')).toContainText('not reachable');
    await expect(page.locator('#anWaterfall .an-row')).toHaveCount(0);
    pageErrors.length = 0; // the 503 is this test's own stimulus
  });

  test('a payload the page cannot read says so instead of drawing', async ({ dash, page }) => {
    await gateway(page, { body: [1, 2, 3] });
    await dash.open('dashboard');
    await expect(page.locator('#anWaterfall')).toContainText('cannot read');
  });

  test('the analytics panels have no WCAG 2.1 A/AA violations in this theme', async ({ dash, page }, testInfo) => {
    await gateway(page);
    await bridge(page, { enabled: true, signedIn: true, email: 'p@example.com', tier: 'pro', celebrateUntil: 0 });
    await dash.open('dashboard');
    await expect(page.locator('#anReadiness .an-pill').first()).toBeVisible();
    // Scoped to the new panels. The page-wide scan is a11y.spec.js's job; in the LIGHT theme it
    // currently fails on `#provenance > b` at the unmodified base commit (see account.spec.js).
    const r = await new AxeBuilder({ page }).include('#analyticsWrap').withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
    const msg = r.violations.map((x) => `${x.id} (${x.impact}): ${x.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`).join('\n  ');
    expect(r.violations, `${testInfo.project.name}:\n  ${msg}`).toEqual([]);
    expect(r.passes.map((x) => x.id), 'axe never evaluated color-contrast on the analytics panels').toContain('color-contrast');
  });
});
