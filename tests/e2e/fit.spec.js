'use strict';
// Spec 009 T022 (FR-013, SC-003): nothing in the Logs table is cut off, at the four widths the spec names.
//
// "Cut off" is measured on the cells themselves, not on a scrolling box around them (the older overflow checks skip
// `.table-wrap`, so a column pushed out of sight passed them): a cell is cut when its content is wider than its box, or
// when its right edge lies beyond the table's own box. The detector is run first on a planted 600 px cell, so a detector
// that finds nothing fails here instead of passing for nothing, and every check also asserts how much it looked at.

const { test, expect, expectClean } = require('./fixtures');

const WIDTHS = [320, 390, 940, 1280, 1440];   // 320 px added by T066 (checked by hand in a real browser: 276 cells, none cut)

// Runs in the page. Returns { looked, cut } for the cells of one table.
function detector(tableSel) {
  const table = document.querySelector(tableSel);
  const box = (table.closest('.table-wrap') || table).getBoundingClientRect();
  const cells = Array.from(table.querySelectorAll('tbody td, thead th'))
    .filter((c) => c.getBoundingClientRect().width > 0 && getComputedStyle(c).position !== 'absolute');
  const cut = [];
  for (const c of cells) {
    const r = c.getBoundingClientRect();
    const label = (c.getAttribute('data-label') || c.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 24);
    if (c.scrollWidth > c.clientWidth + 1) cut.push(`${label}: content ${c.scrollWidth} in a box of ${c.clientWidth}`);
    else if (r.right > box.right + 1 || r.left < box.left - 1) cut.push(`${label}: outside the table box`);
  }
  return { looked: cells.length, cut };
}

for (const width of WIDTHS) {
  test.describe(`Logs at ${width} px`, () => {
    test('no cell is cut, nothing scrolls sideways, and Why, Basis and Grain are visible', async ({ dash, page, pageErrors }) => {
      await page.setViewportSize({ width, height: 900 });
      await dash.open('logs');
      await expect(page.locator('#logsBody tr').first()).toBeVisible();

      const res = await page.evaluate(detector, '#logsTable');
      expect(res.looked, 'the check looked at almost nothing').toBeGreaterThanOrEqual(40);
      expect(res.cut, 'cells that are cut off').toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth),
        'the page scrolls sideways').toBe(true);

      // Why is a whole sentence: its own span is not clipped and has some text. Basis and Grain stand beside the figures.
      const first = page.locator('#logsBody tr').first();
      for (const sel of ['.whycell > span', '.basis-pill', '.grain-pill', '.srccell']) {
        await expect(first.locator(sel), sel).toBeVisible();
      }
      const why = await page.$$eval('#logsBody .whycell > span', (els) => els.map((e) => ({
        t: e.textContent.trim(), clipped: e.scrollWidth > e.clientWidth + 1 || e.scrollHeight > e.clientHeight + 1 })));
      expect(why.length).toBeGreaterThanOrEqual(10);
      for (const w of why) {
        expect(w.t.length, 'a Why cell is empty').toBeGreaterThan(8);
        expect(w.clipped, `Why is cut: ${w.t}`).toBe(false);
        expect(w.t.endsWith('…'), `Why ends in an ellipsis: ${w.t}`).toBe(false);
      }
      // Source is one line: the chip and its name stand on one row.
      const rows = await page.$$eval('#logsBody tr .srccell', (els) => els.map((e) => {
        const kids = Array.from(e.children).map((k) => Math.round(k.getBoundingClientRect().top));
        return Math.max.apply(null, kids) - Math.min.apply(null, kids);
      }));
      for (const d of rows) expect(d, 'Source wraps onto a second line').toBeLessThanOrEqual(8);
      expectClean(pageErrors, `Logs at ${width} px logged problems`);
    });
  });
}

test('the detector catches a planted 600 px cell', async ({ dash, page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await dash.open('logs');
  await expect(page.locator('#logsBody tr').first()).toBeVisible();
  expect((await page.evaluate(detector, '#logsTable')).cut).toEqual([]);
  await page.evaluate(() => {
    const td = document.querySelector('#logsBody tr .whycell');
    const s = document.createElement('span');
    s.style.cssText = 'display:inline-block;width:600px;white-space:nowrap;overflow:hidden';
    s.textContent = 'x'.repeat(200);
    td.style.overflow = 'hidden';
    td.appendChild(s);
  });
  const planted = await page.evaluate(detector, '#logsTable');
  expect(planted.cut.length, 'the planted wide cell was not caught').toBeGreaterThanOrEqual(1);
});

// ---- Reports (spec 009 T023: FR-014, FR-019, FR-020) ------------------------------------------------------------------
// Cells of any block, by selector. A cell is cut when its content is wider than its box.
function cutCells(sel) {
  const cells = Array.from(document.querySelectorAll(sel)).filter((c) => c.getBoundingClientRect().width > 0);
  const cut = [];
  for (const c of cells) {
    const label = (c.getAttribute('data-label') || c.className || c.textContent).replace(/\s+/g, ' ').trim().slice(0, 24);
    const wrap = c.closest('.table-wrap');
    if (c.scrollWidth > c.clientWidth + 1) cut.push(`${label}: ${c.scrollWidth} in ${c.clientWidth}`);
    else if (wrap && c.getBoundingClientRect().right > wrap.getBoundingClientRect().right + 1) cut.push(`${label}: outside the table box`);
  }
  return { looked: cells.length, cut };
}
const REPORT_CELLS = 'table.ladder tbody td, #composition .comp-row > span, #popGrid .pop-card, #byTool .tool-row > div, #bySource .tool-row > div';

async function openEverySection(page) {
  await page.$$eval('#tab-reports button.acc-t[aria-expanded="false"]', (bs) => bs.forEach((b) => b.click()));
  await expect(page.locator('#tab-reports button.acc-t[aria-expanded="false"]')).toHaveCount(0);
  await expect(page.locator('#ladderBody tr').first()).toBeVisible();
}

for (const width of WIDTHS) {
  test.describe(`Reports at ${width} px`, () => {
    test('nothing is cut, the bounds of each period are visible, and the page does not scroll sideways', async ({ dash, page, pageErrors }) => {
      await page.setViewportSize({ width, height: 900 });
      await dash.open('reports');
      await openEverySection(page);
      await page.waitForTimeout(400);
      const res = await page.evaluate(cutCells, REPORT_CELLS);
      expect(res.looked, 'the check looked at almost nothing').toBeGreaterThanOrEqual(30);
      expect(res.cut, 'cells that are cut off').toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), 'the page scrolls sideways').toBe(true);
      // "Savings by period" is one table at 940 px and up and cards below 761 px; its own scroll box never has anything to scroll.
      expect(await page.evaluate(() => { const w = document.querySelector('table.ladder').closest('.table-wrap'); return w.scrollWidth <= w.clientWidth + 1; })).toBe(true);
      const bounds = await page.$$eval('table.ladder tbody tr:not(.rownote):not(.legacy):not(.total) .pw', (els) => els.map((e) => ({
        t: e.textContent.trim(), w: e.getBoundingClientRect().width, clipped: e.scrollWidth > e.clientWidth + 1 })));
      expect(bounds.length).toBeGreaterThanOrEqual(5);
      for (const b of bounds) {
        expect(b.w, 'the bounds are not visible').toBeGreaterThan(40);
        expect(b.clipped, `the bounds are cut: ${b.t}`).toBe(false);
        expect(b.t).toMatch(/→|—/);
      }
      if (width === 1280) {
        const h = await page.evaluate(() => document.getElementById('tab-reports').getBoundingClientRect().height);
        expect(h, 'Reports with every section open is at most 4,000 px high at 1280 px').toBeLessThanOrEqual(4000);
      }
      expectClean(pageErrors, `Reports at ${width} px logged problems`);
    });
  });
}

test('the Reports detector catches a planted wide cell', async ({ dash, page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await dash.open('reports');
  await expect(page.locator('#ladderBody tr').first()).toBeVisible();
  expect((await page.evaluate(cutCells, 'table.ladder tbody td')).cut).toEqual([]);
  await page.evaluate(() => {
    const td = document.querySelector('table.ladder tbody td.num');
    td.style.cssText = 'width:60px;max-width:60px;overflow:visible;white-space:nowrap';
    td.textContent = 'x'.repeat(120);
  });
  expect((await page.evaluate(cutCells, 'table.ladder tbody td')).cut.length, 'the planted cell was not caught').toBeGreaterThanOrEqual(1);
});

// Spec 009 T073 (FR-096) and T078 (P1, P2): on a phone Feature impact is stacked rows with no cut cell, chart labels are 11 px or more,
// the hidden header cells of the stacked tables do not reach past the window, and a late answer moves nothing. WRITTEN AND SYNTAX-CHECKED;
// the same readers were run by hand in a real browser at 390 and 320 px on a sandbox gateway (docs/ui/2026-12-26-dashboard-calm-screens.md).
test.describe('a phone, Feature impact and the Reports tab (spec 009 T073)', () => {
  const S = require('./attribution-stubs');
  async function gateway(page) {
    await page.route('**/healthz*', async (route) => {
      const res = await route.fetch();
      const { attribution, ...rest } = await res.json();
      await route.fulfill({ response: res, json: { ...rest, attribution: true } });
    });
    await page.route('**/api/v1/layers*', (route) => route.fulfill({ json: S.layers() }));
    await page.route('**/api/v1/features*', (route) => route.fulfill({ json: S.baseFeatures({}) }));
    await page.route('**/api/v1/attribution/**', (route) => {
      const u = new URL(route.request().url());
      const p = u.pathname.replace('/api/v1/attribution', '');
      const json = p === '/features' ? S.features() : p.startsWith('/features/') ? S.slices(u.searchParams.get('by')) : p === '/timeline' ? S.timeline()
        : p === '/chats' ? S.chats() : p === '/bases' ? { net_cache_estimate: { label: 'net estimate', kind: 'net' } } : null;
      return route.fulfill(json ? { json } : { status: 404, json: { error: 'unknown_route' } });
    });
  }
  for (const width of [320, 390]) {
    test(`at ${width} px Feature impact has no cut cell, chart labels are 11 px or more, and no header cell reaches past the window`, async ({ dash, page, pageErrors }) => {
      await page.setViewportSize({ width, height: 900 });
      await gateway(page);
      await dash.open('reports');
      await page.locator('button[data-ev-impsec]').click();
      await page.locator('button[data-ev-impall]').click();
      await expect(page.locator('table.ev-imp tbody tr:not(.ev-imp-d)')).toHaveCount(5);
      // The Trend is one of the Reports sections that start closed (spec 009 C2); a closed section has no box, so its labels cannot be read.
      const trend = page.locator('button[data-acc="trend"]');
      if ((await trend.getAttribute('aria-expanded')) !== 'true') await trend.click();
      await expect(page.locator('#trendWrap .trend-axis span').first()).toBeVisible();
      const res = await page.evaluate(detector, 'table.ev-imp');
      expect(res.looked, 'the check looked at almost nothing').toBeGreaterThanOrEqual(30);
      expect(res.cut, 'Feature impact cells that are cut off').toEqual([]);
      const labels = await page.evaluate(() => Array.from(document.querySelectorAll('#tab-reports .trend-axis span, #tab-reports .trend .tb b'))
        .filter((e) => e.getBoundingClientRect().width > 0).map((e) => parseFloat(getComputedStyle(e).fontSize)));
      expect(labels.length, 'chart labels read').toBeGreaterThanOrEqual(5);
      expect(Math.min(...labels), 'the smallest chart label, in px').toBeGreaterThanOrEqual(11);
      const spill = await page.evaluate(() => Array.from(document.querySelectorAll('#tab-reports thead th, #tab-reports thead tr'))
        .filter((e) => e.getBoundingClientRect().width > 0).map((e) => Math.round(e.getBoundingClientRect().right - document.documentElement.clientWidth)).filter((o) => o > 1));
      expect(spill, 'header cells (hidden on a phone) reaching past the window').toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), 'the page scrolls sideways').toBe(true);
      expectClean(pageErrors, 'Feature impact on a phone logged problems');
    });
  }

  test('the Chats table scrolls inside its box on a phone, to its last column', async ({ dash, page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await gateway(page);
    await dash.open('monitor');
    await expect(page.locator('#evChats tbody tr').first()).toBeVisible();
    const read = () => page.evaluate(() => {
      const wrap = document.querySelector('#evChats .table-wrap');
      wrap.scrollLeft = wrap.scrollWidth;
      const last = wrap.querySelector('thead th:last-child').getBoundingClientRect(), box = wrap.getBoundingClientRect();
      return { wider: wrap.scrollWidth - wrap.clientWidth, past: Math.round(last.right - box.right) };
    });
    const m = await read();
    expect(m.wider, 'the table is wider than a phone, so there is something to reach').toBeGreaterThan(50);
    expect(m.past, 'the last column, after scrolling to the end').toBeLessThanOrEqual(1);
    // The same reader, on the old rule, must see the column it cannot reach.
    await page.addStyleTag({ content: '#evChats .table-wrap{overflow-x:visible !important}' });
    expect((await read()).past, 'the old rule was not caught').toBeGreaterThan(50);
  });

  test('a "not covered" period card on a phone keeps its label readable', async ({ dash, page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await dash.open('reports');
    await expect(page.locator('table.ladder tbody td[data-label]').first()).toBeVisible();
    // Planted, so the check does not depend on which periods the seeded store covers.
    const box = await page.evaluate(() => {
      const td = document.querySelector('table.ladder tbody td[data-label]');
      td.classList.add('notcovered');
      td.textContent = 'not covered';
      const s = getComputedStyle(td, '::before');
      return { w: parseFloat(s.width), h: parseFloat(s.height) };
    });
    expect(box.w, 'label width, px').toBeGreaterThan(20);
    expect(box.h, 'label height, px').toBeGreaterThan(9);
  });

  test('the Monitor feed is stacked rows that use the full width of the panel', async ({ dash, page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await dash.open('monitor');
    await expect(page.locator('#recentBody tr').first()).toBeVisible();
    const m = await page.evaluate(() => {
      const tr = document.querySelector('#recentBody tr'), panel = tr.closest('.panel');
      const cells = Array.from(tr.children).map((c) => [c.getAttribute('data-label'), Math.round(c.getBoundingClientRect().width)]);
      return { tr: tr.getBoundingClientRect().width, panel: panel.getBoundingClientRect().width, cells };
    });
    expect(m.tr, 'the row is nearly as wide as its panel').toBeGreaterThan(m.panel - 40);
    expect(m.cells.map((c) => c[0])).toEqual(['Time', 'Tier', 'Model asked for', 'Reason', 'Source']);
    expect(m.cells.find((c) => c[0] === 'Reason')[1], 'the reason has the whole row').toBeGreaterThan(m.tr - 30);
  });
});
