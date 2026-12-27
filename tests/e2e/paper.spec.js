'use strict';
// PAPER — spec 009 T063 (FR-084, FR-087, SC-015).
//
// Printing the dashboard must drop no figure, no warning and no basis. Paper has no icons and no presses, so:
//   * the basis explanation, the price line's panel and every period mark's sentence print under their line;
//   * every section prints open, a section that was never opened on screen included;
//   * the page prints as many dollar figures as the screen shows.
//
// The proof reads a REAL PDF, made with page.pdf(), and reads its words with Poppler's `pdftotext` (the repository does not
// carry a PDF reader of its own). A machine without `pdftotext` skips these cases and says so: a skipped case is not a pass.
// cli/test/print_paper.test.js proves the same rules from the page's own print CSS and runs everywhere.
//
// WRITTEN AND SYNTAX-CHECKED, NOT YET RUN (the heavy-run line was full when it was written): the first run is the proof.

const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');
const { test, expect, expectClean } = require('./fixtures');

const PLAIN = require('../../cli/src/plain_reasons');
const TABS = ['dashboard', 'reports', 'logs', 'monitor', 'features'];
const unspaced = (s) => String(s).replace(/\s+/g, ' ').trim();

function pdfText(pdfPath) {
  const r = spawnSync('pdftotext', ['-layout', pdfPath, '-'], { encoding: 'utf8' });
  if (r.error || r.status !== 0) return null;
  return unspaced(r.stdout);
}
const dollars = (s) => (String(s).match(/-?\$[\d,]+\.\d{2}/g) || []).length;

async function printOf(page, tab, testInfo) {
  // Opens the tab, asks for the print rules, and makes the PDF. Nothing is pressed: that is the point.
  await page.emulateMedia({ media: 'print' });
  const file = testInfo.outputPath(`paper-${tab}-${testInfo.project.name}.pdf`);
  const buf = await page.pdf({ path: file, format: 'A4', printBackground: true });
  expect(buf.length, `the PDF of #${tab} is empty`).toBeGreaterThan(2000);
  const text = pdfText(file);
  test.skip(text === null, 'pdftotext (Poppler) is not installed here, so the words of the PDF cannot be read');
  return text;
}

test.describe('the printed dashboard', () => {
  test.skip(({ browserName }) => browserName !== 'chromium', 'page.pdf() is Chromium only');

  test('the PDF holds the basis explanation, every price word and the dollar figures of the page, on every tab', async ({ dash, page }, testInfo) => {
    for (const tab of TABS) {
      await dash.open(tab);
      // The dollar figures of the page as the screen shows them, counted before the print rules apply.
      await page.emulateMedia({ media: 'screen' });
      const onScreen = dollars(await page.locator('body').innerText());
      const basis = unspaced(await page.locator('#basisInfo').evaluate((e) => e.textContent));
      const price = unspaced(await page.locator('#provInfo').evaluate((e) => e.textContent));
      expect(basis.length, 'the basis explanation is empty').toBeGreaterThan(20);
      expect(price.length, 'the price explanation is empty').toBeGreaterThan(20);
      const pdf = await printOf(page, tab, testInfo);
      expect(pdf, `#${tab}: the basis explanation is not on the paper`).toContain(basis.slice(0, 60));
      expect(pdf, `#${tab}: the price explanation is not on the paper`).toContain(price.slice(0, 60));
      expect(pdf, `#${tab}: the price sentence is not on the paper`).toMatch(/Prices: public list prices of/);
      // Every tab prints, whichever is on screen (the print rules show every pane), so the figures are never fewer.
      expect(dollars(pdf), `#${tab}: the paper has fewer dollar figures than the page`).toBeGreaterThanOrEqual(onScreen);
    }
  });

  test('every period mark prints with its sentence, and a section that was never opened is in the paper', async ({ dash, page, pageErrors }, testInfo) => {
    await dash.open('reports');
    await page.emulateMedia({ media: 'screen' });
    // A section the reader has never opened: Composition, Trend and Peek start closed.
    const closed = await page.locator('.acc-b[hidden]').evaluateAll((els) => els.map((e) => ({ id: e.id, text: e.textContent.replace(/\s+/g, ' ').trim() })));
    expect(closed.length, 'the page has no closed section, so there is nothing to print open').toBeGreaterThanOrEqual(3);
    const marks = await page.locator('#ladderBody tr.rownote').evaluateAll((rows) => rows.map((r) => ({
      mark: r.querySelector('.pmark').textContent.trim(),
      said: [...r.querySelectorAll('.info-pop p')].map((p) => p.textContent.trim()).filter(Boolean) })));
    expect(marks.length, 'the seeded store has no period with a mark').toBeGreaterThan(0);
    const pdf = await printOf(page, 'reports', testInfo);
    for (const m of marks) {
      expect(pdf, `the mark ${m.mark} is not on the paper`).toContain(m.mark);
      for (const s of m.said) expect(pdf, `the sentence of ${m.mark} is not on the paper: ${s}`).toContain(unspaced(s).slice(0, 70));
    }
    // The sentences are the ones of the table, not a second wording.
    const known = new Set(PLAIN.PLAIN_PERIODS.map((p) => unspaced(p.text)));
    expect(marks.some((m) => m.said.some((s) => known.has(unspaced(s)))), 'no mark used a sentence of the table').toBe(true);
    for (const c of closed.filter((x) => x.text.length > 40)) {
      expect(pdf, `the closed section ${c.id} is not on the paper`).toContain(c.text.slice(0, 40));
    }
    // The icons are not.
    expect(pdf).not.toMatch(/\bi\s+i\s+i\b/);
    expectClean(pageErrors, 'printing the Reports tab');
  });

  test('on screen, the same panels stay closed and nothing is pressed by printing', async ({ dash, page }) => {
    await dash.open('reports');
    await page.emulateMedia({ media: 'print' });
    await page.emulateMedia({ media: 'screen' });
    for (const id of ['basisInfo', 'provInfo']) await expect(page.locator('#' + id)).toBeHidden();
    await expect(page.locator('#acc-comp')).toBeHidden();
  });
});
