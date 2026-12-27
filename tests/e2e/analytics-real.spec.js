'use strict';
// SAVINGS ANALYTICS against the REAL gateway route (no page.route stubs).
//
// analytics.spec.js stands in for a gateway with fixtures. This one uses the seeded gateway the rest of
// the suite already runs: /healthz must advertise `analytics: true`, /analytics/v1 must answer with the
// agreed shape, and the panels must print what that real response says.

const { test, expect, expectClean } = require('./fixtures');

const fmt = (n) => '$' + Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

test.describe('savings analytics, real gateway', () => {
  test('the gateway advertises the capability and serves the agreed shape', async ({ request, token }) => {
    const h = await (await request.get('/healthz')).json();
    expect(h.analytics).toBe(true);
    for (const k of ['ok', 'mode', 'auth_required', 'token_private', 'code_sha']) expect(h, 'healthz identity field ' + k).toHaveProperty(k);
    const noTok = await request.get('/analytics/v1');
    expect(noTok.status(), 'the route is token-gated').toBe(401);
    const res = await request.get('/analytics/v1', { headers: { 'x-cheaper-token': token } });
    expect(res.status()).toBe(200);
    const body = await res.json();
    expect(Array.isArray(body.waterfall)).toBe(true);
    expect(Array.isArray(body.effortBreakdown)).toBe(true);
    expect('tierReadiness' in body, 'readiness is omitted, not invented').toBe(false);
    for (const r of body.waterfall) {
      expect(Number.isFinite(r.actualCost) && r.actualCost >= 0).toBe(true);
      expect(Math.abs(r.savings - (r.counterfactualCost - r.actualCost))).toBeLessThan(0.005);
    }
  });

  test('the dashboard prints what the real route returned', async ({ dash, page, request, token, pageErrors }) => {
    const body = await (await request.get('/analytics/v1', { headers: { 'x-cheaper-token': token } })).json();
    await dash.open('dashboard');
    await expect(page.locator('#analyticsWrap')).toBeVisible();
    const families = new Set(body.waterfall.map((r) => r.vendorFamily));
    if (!body.waterfall.length) {
      await expect(page.locator('#anWaterfall')).toContainText('No priced calls yet');
    } else {
      await expect(page.locator('#anWaterfall .an-row')).toHaveCount(Math.min(families.size, 8));
      if (families.size <= 8) {
        const saved = body.waterfall.reduce((s, r) => s + (r.counterfactualCost - r.actualCost), 0);
        await expect(page.locator('#anWaterfall .an-vt')).toContainText((saved < 0 ? 'cost ' : 'saved ') + fmt(saved));
      }
    }
    // No bridge in a plain browser: the plan is unknown and the route omits the scores anyway, so the card is not in the page (spec 009 FR-023).
    await expect(page.locator('#anReadiness')).toBeHidden();
    const text = await page.locator('#analyticsWrap').innerText();
    expect(text).not.toMatch(/NaN|undefined|\[object Object\]|Infinity/);
    expectClean(pageErrors, 'the real analytics route logged problems');
  });
});
