'use strict';
// Spec 009 T024 (FR-016 to FR-019): the Features tab in a real browser, against the real gateway page and its real feature list.
// What it proves: the first screen is short (heights in pixels at 1280 and 390 px wide), only "On or active" is open, the counts of
// all accordions add up to the number of features, the search and the group headers work by keyboard, a link to a feature opens
// its group (also past the 25th row, also after a search that would hide it), and the switches still send the same PUT.
// The unit side is cli/test/features_groups.test.js. Nothing here changes the gateway's store: every PUT is answered by the test.

const { test, expect, expectClean } = require('./fixtures');

const SIZES = [[1280, 900, 3000], [390, 844, 5000]];

async function list(request, token) {
  const r = await request.get(`/api/v1/features?token=${token}`);
  expect(r.ok()).toBe(true);
  const body = await r.json();
  expect(body.features.length, 'the gateway listed features').toBeGreaterThan(20);
  return body.features;
}

test.describe('Features tab, grouped', () => {
  for (const [w, h, max] of SIZES) {
    test(`first screen at ${w} px wide is at most ${max} px tall, and nothing scrolls sideways`, async ({ dash, page, request, token, pageErrors }) => {
      await page.setViewportSize({ width: w, height: h });
      const features = await list(request, token);
      await dash.open('features');
      const heads = page.locator('#featuresBody .ev-sec-h');
      await expect(heads.first()).toContainText('On or active');
      const on = Number(await heads.first().locator('.feat-n').innerText());
      expect(on, 'the precondition of FR-019: at most ten features on').toBeLessThanOrEqual(10);
      const height = await page.locator('#tab-features').evaluate((el) => Math.round(el.getBoundingClientRect().height));
      expect(height, `Features tab height at ${w} px`).toBeLessThanOrEqual(max);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), 'no sideways scroll').toBe(true);
      const total = (await heads.locator('.feat-n').allInnerTexts()).reduce((n, t) => n + Number(t), 0);
      expect(total, 'the counts of all accordions add up to the number of features').toBe(features.length);
      await expect(page.locator('#featuresBody .ev-sec-h[aria-expanded="true"]'), 'only one accordion is open').toHaveCount(1);
      await expect(page.locator('#featuresBody .feat-row')).toHaveCount(on);
      expectClean(pageErrors, 'the Features tab logged problems');
    });
  }

  test('a group opens by keyboard, draws 25 rows, and "Show more" draws the rest', async ({ dash, page, request, token }) => {
    const features = await list(request, token);
    const rest = features.filter((f) => !['on', 'shadow'].includes(f.state));     // what stands in a group and not in "On or active"
    const counts = {};
    rest.forEach((f) => { counts[f.group] = (counts[f.group] || 0) + 1; });
    const big = Object.keys(counts).filter((g) => counts[g] > 25)[0];
    test.skip(!big, 'no group of this gateway has more than 25 features outside "On or active"');
    await dash.open('features');
    const head = page.locator('#featuresBody .ev-sec-h', { hasText: big }).first();
    await head.focus();
    await page.keyboard.press('Enter');
    await expect(head).toHaveAttribute('aria-expanded', 'true');
    const body = page.locator(`#${await head.getAttribute('aria-controls')}`);
    await expect(body.locator('.feat-row')).toHaveCount(25);
    await body.locator('button[data-fg-more]').click();
    await expect(body.locator('.feat-row')).toHaveCount(counts[big]);
    await head.focus();
    await page.keyboard.press('Space');
    await expect(head).toHaveAttribute('aria-expanded', 'false');
    await expect(body.locator('.feat-row')).toHaveCount(0);
  });

  test('search by keyboard: typing finds a feature, opens its group, says how many; clearing brings the groups back', async ({ dash, page, request, token }) => {
    const features = await list(request, token);
    const one = features[Math.floor(features.length / 2)];
    await dash.open('features');
    await page.locator('#featSearch').focus();
    await page.keyboard.type(one.label);
    await expect(page.locator('#featFound')).toHaveText(/\d+ features? found/);
    await expect(page.locator(`#featuresBody .feat-row[data-id="${one.id}"]`)).toBeVisible();
    await page.keyboard.type(' zzzz-no-such-feature');
    await expect(page.locator('#featFound')).toHaveText('Nothing found');
    await page.locator('#featSearch').fill('');
    await expect(page.locator('#featFound')).toHaveText('');
    await expect(page.locator('#featuresBody .ev-sec-h').first()).toContainText('On or active');
  });

  test('#features?f=<id> opens a closed group, also for a row past the 25th and after a search that hides it', async ({ dash, page, request, token }) => {
    const features = await list(request, token);
    const by = {};
    features.filter((f) => !['on', 'shadow'].includes(f.state)).forEach((f) => { (by[f.group] = by[f.group] || []).push(f); });
    const group = Object.keys(by).sort((a, b) => by[b].length - by[a].length)[0];
    const target = by[group][Math.min(by[group].length - 1, 29)];
    await dash.open('features');
    await page.locator('#featSearch').fill('zzzz-no-such-feature');
    await expect(page.locator('#featFound')).toHaveText('Nothing found');
    await page.evaluate((id) => { location.hash = '#features?f=' + id; }, target.id);
    const row = page.locator(`#featuresBody .feat-row[data-id="${target.id}"]`);
    await expect(row).toBeVisible();
    await expect(page.locator('#featFound')).toContainText('hid that feature was cleared');
    await expect(page.locator('#featSearch')).toHaveValue('');
  });

  test('the switches work as before: a press is the same PUT with the admin header', async ({ dash, page }) => {
    const puts = [];
    await page.route('**/api/v1/features/*', async (route) => {
      if (route.request().method() !== 'PUT') return route.continue();
      puts.push([new URL(route.request().url()).pathname.split('/').pop(), route.request().postDataJSON(), route.request().headers()['x-cheaper-admin']]);
      return route.fulfill({ json: {} });
    });
    await dash.open('features');
    const btn = page.locator('#featuresBody .feat-row .seg-btn[aria-pressed="false"]').first();
    test.skip(!(await btn.count()), 'no feature is on or in shadow in this sandbox, so no switch is drawn');
    const state = await btn.getAttribute('data-state'), id = await btn.getAttribute('data-feature');
    await btn.click();
    await expect.poll(() => puts.length).toBeGreaterThan(0);
    expect(puts[0]).toEqual([id, { state }, '1']);
  });
});
