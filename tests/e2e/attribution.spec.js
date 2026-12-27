'use strict';
// FEATURE EVIDENCE on the dashboard (design 10.1, screens S1 to S6), in a real browser against the real gateway page.
//
// The gateway's attribution routes are not on origin/dev yet, so page.route() stands in for them (as analytics.spec.js does
// for /analytics/v1): /healthz is fetched for real and gets `attribution: true` added; the Features tab's own list and the
// attribution routes are answered from tests/e2e/attribution-stubs.js. They prove: a gateway that does not advertise the
// flag is never asked and nothing changes; an advertised one gets verdict chips, a summary, a drawer and the two extra
// panels; no chip is green over an estimate; evidence arriving after the list does not move a row; a failed refresh keeps
// the last figures and says so; and the new surfaces pass axe in the project's theme. Screenshots are written to the
// test output folder and were opened and inspected, not just captured.

const { test, expect, expectClean } = require('./fixtures');
const AxeBuilder = require('@axe-core/playwright').default;
const S = require('./attribution-stubs');

async function gateway(page, { advertise = true, hold = null, fail = false } = {}) {
  const seen = { attribution: 0, healthz: 0, put: [] };
  const states = {};
  await page.route('**/healthz*', async (route) => {
    seen.healthz++;
    const res = await route.fetch();
    const { attribution, ...rest } = await res.json();
    await route.fulfill({ response: res, json: advertise ? { ...rest, attribution: true } : rest });
  });
  await page.route('**/api/v1/layers*', (route) => route.fulfill({ json: S.layers() }));
  // The page appends ?token=..., so every glob ends in *. The list is GET /api/v1/features; a change is PUT /api/v1/features/<id>.
  await page.route('**/api/v1/features*', async (route) => {
    await route.fulfill({ json: S.baseFeatures(states) });
  });
  await page.route('**/api/v1/features/*', async (route) => {
    const id = new URL(route.request().url()).pathname.split('/').pop();
    seen.put.push([id, JSON.parse(route.request().postData() || '{}').state]);
    states[id] = JSON.parse(route.request().postData() || '{}').state;
    await route.fulfill({ json: {} });
  });
  await page.route('**/api/v1/attribution/**', async (route) => {
    seen.attribution++;
    const u = new URL(route.request().url());
    if (hold) await hold;
    if (fail.value) return route.fulfill({ status: 503, contentType: 'application/json', body: '{}' });
    const p = u.pathname.replace('/api/v1/attribution', '');
    const json = p === '/features' ? S.features() : p.startsWith('/features/') ? S.slices(u.searchParams.get('by')) : p === '/timeline' ? S.timeline()
      : p === '/chats' ? S.chats() : p === '/bases' ? { net_cache_estimate: { label: 'net estimate', kind: 'net' } } : null;
    return route.fulfill(json ? { json } : { status: 404, json: { error: 'unknown_route' } });
  });
  return seen;
}
// Spec 009 FR-016: the Features tab opens with only "On or active" drawn. In the fixture four features are on or in shadow, so four rows
// and four chips are on the page; the fifth (off, nothing happened) stands in the closed group "Code size".
const shot = (page, testInfo, name) => page.screenshot({ path: testInfo.outputPath(`${name}-${testInfo.project.name}.png`), fullPage: false });

test.describe('feature evidence', () => {
  test('a gateway that does not advertise it is never asked, and the Features tab is exactly as before', async ({ dash, page, pageErrors }) => {
    const seen = await gateway(page, { advertise: false });
    await dash.open('features');
    await expect(page.locator('.feat-row')).toHaveCount(4);
    await page.waitForTimeout(400);
    expect(seen.attribution).toBe(0);
    for (const id of ['evSummary', 'evImpact', 'evChats']) await expect(page.locator('#' + id)).toBeHidden();
    await expect(page.locator('.ev-strip:visible, .ev-chip')).toHaveCount(0);
    expectClean(pageErrors, 'a non-advertising gateway logged problems');
  });

  test('chips, summary and strips: icon plus words, no green over an estimate, one verdict per row', async ({ dash, page, pageErrors }, testInfo) => {
    await gateway(page);
    await dash.open('features');
    await expect(page.locator('#evSummary')).toContainText('Of 5 wired features: 1 contributing, 1 needs a decision, 1 needs fixing first, 0 cannot be measured, 1 waiting for data, 1 off.');
    // FR-016 to FR-019: only "On or active" is drawn, so four of the five features have a row, and each drawn row has its one chip.
    await expect(page.locator('.feat-row')).toHaveCount(4);
    const chips = page.locator('.feat-row .ev-chip');
    await expect(chips).toHaveCount(4);
    await expect(chips.nth(0)).toContainText('Contributing');
    await expect(chips.nth(0).locator('.ev-ic')).toHaveText('\u2713');
    await expect(page.locator('.ev-t-green')).toHaveCount(0);
    await expect(page.locator('.feat-row[data-id="tool_subset"] .ev-chip')).toContainText('Waiting for data');
    await expect(page.locator('.feat-row[data-id="tool_subset"] .ev-meter')).toHaveCount(2);
    await expect(page.locator('.feat-row[data-id="hoist"] .ev-l2')).toContainText('estimated 0.4% to 4.9% of API-equivalent spend');
    const text = await page.locator('#tab-features').innerText();
    expect(text).not.toMatch(/NaN|undefined|\[object Object\]|Infinity|\bsav|\btotal/i);
    await shot(page, testInfo, 'features');
    expectClean(pageErrors, 'the Features tab logged problems');
  });

  test('evidence that arrives after the list moves nothing (fixed chip slot, no layout shift)', async ({ page, token }) => {
    let release; const hold = new Promise((r) => { release = r; });
    await gateway(page, { hold });
    // Not dash.open(): it waits for network idle, and the held evidence request is deliberately still in flight.
    await page.goto(`/dashboard?token=${token}#features`);
    await expect(page.locator('.feat-row')).toHaveCount(4);
    await expect(page.locator('.ev-skel').first()).toBeVisible();
    const tops = () => page.locator('.feat-row').evaluateAll((rows) => rows.map((r) => Math.round(r.getBoundingClientRect().top + window.scrollY)));
    const before = await tops();
    release();
    await expect(page.locator('.feat-row .ev-chip')).toHaveCount(4);
    const after = await tops();
    // Every row, not only the first to fail: row 0 moving means the summary above the list grew, row N moving while
    // row N-1 stood still means row N-1 itself did.
    expect(after).toHaveLength(before.length);
    expect(after.map((t, i) => t - before[i]).map((d) => (Math.abs(d) <= 1 ? 0 : d)), 'pixels each row moved').toEqual(before.map(() => 0));
  });

  test('S1: a layer name on the Dashboard links to its evidence; the drawer opens at that row with only section 1 open', async ({ dash, page, pageErrors }, testInfo) => {
    await gateway(page);
    await dash.open('dashboard');
    const link = page.locator('#layerSavings a.ev-link[href="#features?f=hoist"]');
    await expect(link).toBeVisible();
    await link.click();
    await expect(page.locator('#tab-features')).toHaveClass(/active/);
    const drawer = page.locator('#ev-drawer-hoist');
    await expect(drawer).toBeVisible();
    await expect(drawer.locator('.ev-sec-h[aria-expanded="true"]')).toHaveCount(1);
    // Spec 009 FR-086: eight parts; the last, "Technical details", is closed like the others.
    await expect(drawer.locator('.ev-sec-h')).toHaveCount(8);
    await expect(drawer.locator('.ev-sec-h').last()).toContainText('Technical details');
    await expect(drawer.locator('.ev-sec-h').last()).toHaveAttribute('aria-expanded', 'false');
    await expect(drawer).toContainText('Applied 612');
    await expect(page.locator('#ev-sec-hoist-2')).toContainText('Value: estimated $1.12 to $12.40 (a price range; estimator error is not included).');
    await shot(page, testInfo, 'drawer');
    expectClean(pageErrors, 'the deep link logged problems');
  });

  test('the drawer by keyboard: a chevron opens its section, "Where it worked" shows the unattributed row', async ({ dash, page }) => {
    await gateway(page);
    await dash.open('features');
    await page.locator('.feat-row[data-id="hoist"] button[data-ev-open]').click();
    const h4 = page.locator('#ev-drawer-hoist button[data-ev-sec="hoist:4"]');
    await h4.focus();
    await page.keyboard.press('Enter');
    await expect(h4).toHaveAttribute('aria-expanded', 'true');
    await expect(page.locator('#ev-sec-hoist-4')).toContainText('Unattributed');
    await expect(page.locator('#ev-sec-hoist-4')).toContainText('claude-code');
    await expect(h4).toBeFocused();
  });

  test('the filter hides non-matching rows and is remembered; the action icon sends the existing PUT', async ({ dash, page }) => {
    const seen = await gateway(page);
    await dash.open('features');
    await page.locator('#evSummary select[data-ev-pref="show"]').selectOption('decide');
    await expect(page.locator('.feat-row:visible')).toHaveCount(1);
    await expect(page.locator('.feat-row[data-id="comment_strip"]')).toBeVisible();
    await page.reload(); await page.waitForLoadState('networkidle');
    await expect(page.locator('#evSummary select[data-ev-pref="show"]')).toHaveValue('decide');
    // The ACTION icon in the evidence strip, not the row's own Off/Shadow/On segment (both send the same PUT, and both
    // carry data-feature and data-state, so an unscoped locator matches two buttons).
    await page.locator('.feat-row[data-id="comment_strip"] .ev-acts button[data-feature][data-state="off"]').click();
    await expect.poll(() => seen.put.join('|')).toBe('comment_strip,off');
    await page.locator('#evSummary select[data-ev-pref="show"]').selectOption('all');
  });

  test('the action icon is there when the list is built after the evidence has arrived', async ({ dash, page }) => {
    await gateway(page);
    let arrived; const evidence = new Promise((r) => { arrived = r; });
    page.on('response', (res) => { if (new URL(res.url()).pathname === '/api/v1/attribution/features') arrived(); });
    await page.route('**/api/v1/features*', async (route) => {
      await evidence;                       // the order a slow list request gives on a busy machine
      await new Promise((r) => setTimeout(r, 200));
      await route.fulfill({ json: S.baseFeatures({}) });
    });
    await dash.open('features');
    await expect(page.locator('.feat-row .ev-chip')).toHaveCount(4);
    await expect(page.locator('.feat-row[data-id="comment_strip"] .ev-acts button[data-feature][data-state="off"]')).toBeVisible();
  });

  test('a failed refresh keeps the last figures and says they are stale', async ({ dash, page }) => {
    const fail = { value: false };
    await gateway(page, { fail });
    await dash.open('features');
    await expect(page.locator('.feat-row .ev-chip')).toHaveCount(4);
    fail.value = true;
    // The window filter stands behind "More filters" (spec 009 T024): open it, as a reader does.
    await page.locator('#evSummary button[data-ev-more]').click();
    await page.locator('#evSummary select[data-ev-pref="window"]').selectOption('7d');
    await expect(page.locator('#evSummary .ev-stale')).toBeVisible();
    await expect(page.locator('.feat-row .ev-chip')).toHaveCount(4);
    await expect(page.locator('.feat-row[data-id="hoist"] .ev-stale')).toBeVisible();
  });

  test('Reports shows Feature impact with no total; Monitor shows Chats with inferred boundaries marked', async ({ dash, page, pageErrors }, testInfo) => {
    await gateway(page);
    await dash.open('reports');
    const card = page.locator('#evImpact');
    await expect(card).toBeVisible();
    // Feature impact is an accordion section like every block of Reports: closed at first (spec 009 FR-003, FR-020).
    const head = card.locator('button[data-ev-impsec]');
    await expect(head).toHaveAttribute('aria-expanded', 'false');
    await expect(card.locator('#evImpBody')).toBeHidden();
    await head.click();
    await expect(card.locator('#evImpBody')).toBeVisible();
    await expect(card).toContainText('Layer figures are estimates and are never added to each other or to routing figures.');
    // Only features with a call seen are listed (spec 009 FR-020); "Show all" brings the one with none.
    const impRows = card.locator('tbody tr:not(.ev-imp-d)');
    await expect(impRows).toHaveCount(4);
    await card.locator('button[data-ev-impall]').click();
    await expect(impRows).toHaveCount(5);
    expect(await card.innerText()).not.toMatch(/\btotal|\bsav/i);
    await card.locator('button[data-ev-imp="hoist"]').click();
    await expect(page.locator('#ev-impc-hoist')).toContainText('Unattributed');
    await shot(page, testInfo, 'impact');
    await dash.open('monitor');
    const chats = page.locator('#evChats');
    await expect(chats).toBeVisible();
    await expect(chats.locator('tbody tr')).toHaveCount(2);
    await expect(chats.locator('.ev-tilde')).toHaveCount(1);
    await expect(chats.locator('.ev-inf')).toHaveCount(1);
    await shot(page, testInfo, 'chats');
    expectClean(pageErrors, 'Reports or Monitor logged problems');
  });

  test('a theme flip repaints once and moves nothing; at 375 px the strip wraps without a horizontal scroll', async ({ dash, page }, testInfo) => {
    await gateway(page);
    await dash.open('features');
    await expect(page.locator('.feat-row .ev-chip')).toHaveCount(4);
    const box = () => page.locator('.ev-strip').evaluateAll((els) => els.map((e) => { const b = e.getBoundingClientRect(); return [Math.round(b.top + scrollY), Math.round(b.height)]; }));
    const before = await box();
    await page.locator('#themeToggle').click();
    expect(await box()).toEqual(before);
    await page.setViewportSize({ width: 375, height: 812 });
    await page.waitForTimeout(250);
    expect(await page.locator('.ev-strip').evaluateAll((els) => els.every((e) => e.getBoundingClientRect().right <= window.innerWidth + 1)), 'every strip fits the 375 px viewport').toBe(true);
    await shot(page, testInfo, 'features-375');
  });

  test('the evidence surfaces have no WCAG 2.1 A/AA violations in this theme', async ({ dash, page }, testInfo) => {
    await gateway(page);
    await dash.open('features');
    await expect(page.locator('.feat-row .ev-chip')).toHaveCount(4);
    await page.locator('.feat-row[data-id="hoist"] button[data-ev-open]').click();
    const r = await new AxeBuilder({ page }).include('#evSummary').include('.feat-row[data-id="hoist"]').include('.feat-row[data-id="tool_subset"]').withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze();
    const msg = r.violations.map((x) => `${x.id} (${x.impact}): ${x.nodes.slice(0, 3).map((n) => n.target.join(' ')).join(' | ')}`).join('\n  ');
    expect(r.violations, `${testInfo.project.name}:\n  ${msg}`).toEqual([]);
    expect(r.passes.map((x) => x.id), 'axe never evaluated color-contrast on the evidence surfaces').toContain('color-contrast');
  });
});
