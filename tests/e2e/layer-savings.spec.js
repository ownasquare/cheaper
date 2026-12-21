'use strict';
// TOKEN-SAVING LAYERS panel on the Dashboard tab, in a real browser.
//
// The seeded gateway has no layer rows, so `GET /api/v1/layers` is the only thing stubbed here
// (page.route); the page, its script and the rest of the gateway are real. The panel's rules, which
// cli/test/layer_savings_panel.test.js proves function by function, are checked end to end:
// hidden until there are rows, last in the tab, each layer on its own basis with no total, a dash
// (not "$0.00") where a dollar value is untrustworthy, a closed-by-default explanation, nothing
// logged by the page, and axe clean in the project's theme.

const { test, expect, expectClean } = require('./fixtures');
const AxeBuilder = require('@axe-core/playwright').default;

const LAYERS = {
  events: {
    layers: {
      trim: { events: 4, tokens_avoided: 12400, tokens_spent: 0, dollars_avoided: 0.09, calls_avoided: 0,
        events_unpriced: 0, bases: ['gross_cache_read'] },
      hoist: { events: 9, tokens_avoided: 3100, tokens_spent: 0, dollars_avoided: null, calls_avoided: 0,
        events_unpriced: 9, bases: ['net_cache_estimate'] },
      delta: { events: 2, tokens_avoided: 0, tokens_spent: 1200, dollars_avoided: null, calls_avoided: 0,
        events_unpriced: 0, bases: ['net_cache_estimate'] },
      terminate_shadow: { events: 30, tokens_avoided: 0, tokens_spent: 0, dollars_avoided: null,
        calls_avoided: 0, events_unpriced: 0, bases: [] },
    },
  },
  estimated_layers: ['delta', 'hoist'],
};

async function stubLayers(page, body) {
  const seen = { n: 0 };
  await page.route('**/api/v1/layers*', async (route) => {
    // The panel's own GET only; features and anything else under /api/v1 stay real.
    if (new URL(route.request().url()).pathname !== '/api/v1/layers') return route.continue();
    seen.n++;
    await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
  });
  return seen;
}

test.describe('token-saving layers panel', () => {
  test('with no layer rows the panel stays out of the page and the page logs nothing', async ({ dash, page, pageErrors }) => {
    const seen = await stubLayers(page, { events: { layers: {} }, estimated_layers: [] });
    await dash.open('dashboard');
    // The first layer fetch waits for the analytics block's first answer, so poll rather than sleep.
    await expect.poll(() => seen.n, { message: 'the page asked for the layer ledger' }).toBeGreaterThan(0);
    await expect(page.locator('#layerSavings')).toBeHidden();
    expectClean(pageErrors, 'an empty layer ledger logged problems');
  });

  test('with rows it shows each layer on its own basis, no total, and it is the last block in the tab', async ({ dash, page, pageErrors }) => {
    await stubLayers(page, LAYERS);
    await dash.open('dashboard');
    const panel = page.locator('#layerSavings');
    await expect(panel).toBeVisible();
    // trim, hoist and delta claim something; the shadow layer (0 avoided, 0 spent) claims nothing.
    await expect(panel.locator('tbody tr')).toHaveCount(3);
    await expect(panel.locator('tbody tr', { hasText: 'trim' })).toContainText('12.4k');
    await expect(panel.locator('tbody tr', { hasText: 'trim' })).toContainText('about $0.09');
    await expect(panel.locator('tbody tr', { hasText: 'trim' })).toContainText('provider-reported, gross');
    await expect(panel.locator('tbody tr', { hasText: 'hoist' })).toContainText('about 3.1k');
    await expect(panel.locator('tbody tr', { hasText: 'hoist' })).toContainText('net estimate');
    // Unpriced events: a dash, never a $0.00 and never a value computed from the priced ones.
    await expect(panel.locator('tbody tr', { hasText: 'hoist' }).locator('td').nth(2)).toHaveText('\u2014');
    await expect(panel.locator('tbody tr', { hasText: 'delta' })).toContainText('about -1.2k');
    await expect(panel).not.toContainText(/\btotal\b/i);
    await expect(panel).not.toContainText('15.5k');
    await expect(panel).not.toContainText(/NaN|undefined|\[object Object\]|Infinity/);
    // Last panel in the Dashboard tab: nothing painted can have been pushed down by it.
    const lastPanelId = await page.locator('#tab-dashboard > .panel, #tab-dashboard > div > .panel').last().getAttribute('id');
    expect(lastPanelId).toBe('layerSavings');
    expectClean(pageErrors, 'the layer panel logged problems');
  });

  test('the explanation is behind an info button, closed until it is pressed', async ({ dash, page }) => {
    await stubLayers(page, LAYERS);
    await dash.open('dashboard');
    const btn = page.locator('#lsInfoBtn');
    await expect(btn).toHaveAttribute('aria-expanded', 'false');
    await expect(page.locator('#lsInfo')).toBeHidden();
    await btn.click();
    await expect(btn).toHaveAttribute('aria-expanded', 'true');
    await expect(page.locator('#lsInfo')).toBeVisible();
    await expect(page.locator('#lsInfo')).toContainText('Kept apart on purpose');
    await btn.click();
    await expect(page.locator('#lsInfo')).toBeHidden();
  });

  test('the panel passes axe in this project\'s theme', async ({ dash, page }) => {
    await stubLayers(page, LAYERS);
    await dash.open('dashboard');
    await expect(page.locator('#layerSavings')).toBeVisible();
    const r = await new AxeBuilder({ page }).include('#layerSavings').withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
    expect(r.violations.map((v) => v.id + ': ' + v.help), JSON.stringify(r.violations.map((v) => v.nodes.map((n) => n.html)), null, 1)).toEqual([]);
    expect(r.passes.map((x) => x.id), 'axe never evaluated color-contrast on the layer panel').toContain('color-contrast');
  });
});
