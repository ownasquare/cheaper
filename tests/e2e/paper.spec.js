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
const TABS = ['dashboard', 'reports', 'logs', 'monitor', 'features'];   // the five tabs that print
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
  // On CI the proof must run: a reader that is missing there is a failure, because a skipped case proves nothing and the
  // two cases below were skipped everywhere until this check existed (spec 009 T063). Elsewhere a missing reader skips.
  if (process.env.CI) expect(text, 'pdftotext (Poppler) is missing on CI, so the PDF proof cannot run').not.toBeNull();
  test.skip(text === null, 'pdftotext (Poppler) is not installed here, so the words of the PDF cannot be read');
  return text;
}

test.describe('the printed dashboard', () => {
  test.skip(({ browserName }) => browserName !== 'chromium', 'page.pdf() is Chromium only');

  test('the PDF holds the basis explanation, the price words and every dollar figure the tabs show with their sections open', async ({ dash, page }, testInfo) => {
    // On screen: every tab with every closed section opened, so the figures counted are all the figures the page can show.
    let onScreen = 0;
    for (const tab of TABS) {
      await dash.open(tab);
      await page.emulateMedia({ media: 'screen' });
      await page.locator(`#tab-${tab} button.acc-t[aria-expanded="false"]`).evaluateAll((bs) => bs.forEach((b) => b.click()));
      onScreen += dollars(await page.locator(`#tab-${tab}`).innerText());
    }
    expect(onScreen, 'the tabs show no dollar figure at all, so the count proves nothing').toBeGreaterThan(5);
    const basis = unspaced(await page.locator('#basisInfo').evaluate((e) => e.textContent));
    const price = unspaced(await page.locator('#provInfo').evaluate((e) => e.textContent));
    expect(basis.length, 'the basis explanation is empty').toBeGreaterThan(20);
    expect(price.length, 'the price explanation is empty').toBeGreaterThan(20);
    // On paper: nothing is pressed. Every pane prints, so one PDF holds all five tabs.
    const pdf = await printOf(page, 'all', testInfo);
    expect(pdf, 'the basis explanation is not on the paper').toContain(basis.slice(0, 60));
    expect(pdf, 'the price explanation is not on the paper').toContain(price.slice(0, 60));
    expect(pdf, 'the price sentence is not on the paper').toMatch(/Prices: public list prices of/);
    expect(dollars(pdf), 'the paper has fewer dollar figures than the tabs show').toBeGreaterThanOrEqual(onScreen);
  });

  test('every period mark prints with its sentence, and a section that was never opened is in the paper', async ({ dash, page, pageErrors }, testInfo) => {
    await dash.open('reports');
    await page.emulateMedia({ media: 'screen' });
    const marks = await page.locator('#ladderBody tr.rownote').evaluateAll((rows) => rows.map((r) => ({
      mark: r.querySelector('.pmark').textContent.trim(),
      said: [...r.querySelectorAll('.info-pop p')].map((p) => p.textContent.trim()).filter(Boolean) })));
    expect(marks.length, 'the seeded store has no period with a mark').toBeGreaterThan(0);
    // Under the print rules the closed sections are shown, so their text can be read as paper will have it: one real line of each.
    await page.emulateMedia({ media: 'print' });
    const closed = await page.locator('.acc-b').evaluateAll((els) => els.map((e) => ({ id: e.id, hiddenOnScreen: e.hasAttribute('hidden'),
      line: e.innerText.split('\n').map((l) => l.replace(/\s+/g, ' ').trim()).find((l) => l.length >= 25 && l.length <= 90) || '' })));
    const neverOpened = closed.filter((c) => c.hiddenOnScreen && c.line);
    expect(neverOpened.length, 'the page has no closed section with a readable line, so there is nothing to find on the paper').toBeGreaterThanOrEqual(3);
    const pdf = await printOf(page, 'reports', testInfo);
    for (const m of marks) {
      expect(pdf, `the mark ${m.mark} is not on the paper`).toContain(m.mark);
      for (const s of m.said) expect(pdf, `the sentence of ${m.mark} is not on the paper: ${s}`).toContain(unspaced(s).slice(0, 70));
    }
    // The sentences are the ones of the table, not a second wording.
    const known = new Set(PLAIN.PLAIN_PERIODS.map((p) => unspaced(p.text)));
    expect(marks.some((m) => m.said.some((s) => known.has(unspaced(s)))), 'no mark used a sentence of the table').toBe(true);
    for (const c of neverOpened) expect(pdf, `a line of the section ${c.id}, which was closed on screen, is not on the paper: ${c.line}`).toContain(c.line);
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

// Spec 009 T070 (FR-093): the dashboard link opens the real report, whose dates read as a person writes them, whose words are plain, and
// whose cells are not cut at 390 or 1440 px. WRITTEN AND SYNTAX-CHECKED, NOT RUN IN PLAYWRIGHT; the same reader was run by hand in a real browser.
test.describe('the printable report link and the real report', () => {
  test('the link targets /api/v1/report.html and keeps its token', async ({ dash, page }) => {
    await dash.open('dashboard');
    const href = await page.locator('#reportLink').getAttribute('href');
    expect(href).toMatch(/^\/api\/v1\/report\.html(\?|$)/);
    expect(href).not.toMatch(/^\/report\b/);
  });
  for (const width of [390, 1440]) {
    test(`the report at ${width} px: no ISO stamp, no internal word and no cut cell outside Technical details`, async ({ page, token }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(`/api/v1/report.html?token=${token}`);
      await page.locator('details:not(.tech)').evaluateAll((ds) => ds.forEach((d) => { d.open = true; }));
      const r = await page.evaluate(() => {
        const bad = /\d{4}-\d\d-\d\dT\d\d:\d\d|\bpday\b|\bSKU\b|\b2xx\b|\w\(s\)|\bwithheld\b/i;
        const hits = []; let texts = 0;
        const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        for (let n = w.nextNode(); n; n = w.nextNode()) {
          const e = n.parentElement; const t = n.nodeValue.trim();
          if (!t || e.closest('script,style,details.tech')) continue;
          texts++; if (bad.test(t)) hits.push(t.slice(0, 80));
        }
        const cut = Array.from(document.querySelectorAll('td,th,caption,.kpi .k,.kpi .s,.bounds'))
          .filter((c) => !c.closest('details.tech') && c.getBoundingClientRect().width > 0 && c.scrollWidth > c.clientWidth + 1).map((c) => c.textContent.trim().slice(0, 30));
        return { texts, hits, cut, sideways: document.documentElement.scrollWidth > document.documentElement.clientWidth };
      });
      expect(r.texts, 'texts read').toBeGreaterThanOrEqual(200);
      expect(r.hits).toEqual([]);
      expect(r.cut).toEqual([]);
      expect(r.sideways).toBe(false);
    });
  }
});
