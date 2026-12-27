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
