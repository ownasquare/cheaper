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
// First real run: GitHub run 52076379963 (both cases failed on desktop and tablet). On a failure the message now carries a
// diagnostic (pages, dollars per page, dollars per tab on screen, both Poppler readings, a search for the missing line) and
// the raw words are attached; see docs/ui/2026-12-26-period-marks-and-paper.md, "The PDF proof never ran".

const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');
const { test, expect, expectClean } = require('./fixtures');

const PLAIN = require('../../cli/src/plain_reasons');
const TABS = ['dashboard', 'reports', 'logs', 'monitor', 'features'];   // the five tabs that print
const unspaced = (s) => String(s).replace(/\s+/g, ' ').trim();

// The raw words of the PDF, read two ways: Poppler's -layout (columns kept apart) and its plain reading order. Form feeds
// (\f) separate the pages, so the raw strings are kept as they are; `text` is the layout reading with its spaces folded.
function pdfRead(pdfPath) {
  const run = (args) => { const r = spawnSync('pdftotext', [...args, pdfPath, '-'], { encoding: 'utf8' }); return r.error || r.status !== 0 ? null : r.stdout; };
  const layout = run(['-layout']);
  if (layout === null) return null;
  return { layout, plain: run([]) || '', text: unspaced(layout) };
}
const dollars = (s) => (String(s).match(/-?\$[\d,]+\.\d{2}/g) || []).length;

// ONPAPER-BEGIN
// Is a line of the page on the paper? The screen reads one string ("EVENTS: MEASURED | ESTIMATED") where the paper, which is
// paginated at A4 width, narrower than the screen, stacks a table and prints the same header as separate labelled cells
// ("EVENTS (MEASURED) EVENTS (ESTIMATED)"). So the line counts as printed when it is there word for word, or when its words follow each
// other, in order, close together, in the paper's own reading order (Poppler without -layout, which keeps a cell's words together).
// The window is the line's length twice plus 40 characters, so words scattered over a page do not count.
function onPaper(read, line) {
  if (!unspaced(line)) return false;   // an empty line is never "found": every string includes ''
  if (unspaced(read.layout).toLowerCase().includes(String(line).toLowerCase())) return true;
  const words = String(line).toLowerCase().split(/[^a-z0-9$.,%]+/).filter(Boolean);
  if (!words.length) return false;
  const hay = unspaced(read.plain).toLowerCase();
  const span = String(line).length * 2 + 40;
  for (let from = hay.indexOf(words[0]); from >= 0; from = hay.indexOf(words[0], from + 1)) {
    let at = from, ok = true;
    for (const w of words.slice(1)) { const i = hay.indexOf(w, at + 1); if (i < 0 || i - from > span) { ok = false; break; } at = i; }
    if (ok) return true;
  }
  return false;
}
// ONPAPER-END

// A failure message that names which explanation is true, in numbers (kept under 3,000 characters; built only on a failure).
// Pages and per-page dollar counts say whether figures are missing or whole pages are; the second reading says whether
// -layout is the fault; the word search says whether a line is absent or only split from its neighbours.
function paperDiag(pdf, extra) {
  const pages = (raw) => raw.split('\f').filter((p, i, a) => i < a.length - 1 || unspaced(p));
  const lay = pages(pdf.layout), pln = pages(pdf.plain);
  const out = [`DIAG pages(layout)=${lay.length} pages(plain)=${pln.length} $layout=${dollars(pdf.layout)} $plain=${dollars(pdf.plain)}`];
  const perPage = lay.slice(0, 14).map((p, i) => `p${i + 1} $${dollars(p)} "${unspaced(p).slice(0, 120)}"`);
  out.push(perPage.join('\n') + (lay.length > 14 ? `\n(+${lay.length - 14} more pages)` : ''));
  if (extra.perTab) out.push('on screen per tab: ' + extra.perTab.map((t) => `${t.tab}=${t.dollars}`).join(' '));
  if (extra.line) {
    const words = extra.line.toLowerCase().split(/[^a-z0-9$.,%]+/).filter(Boolean);
    const probe = (name, raw) => {
      const hay = unspaced(raw).toLowerCase();
      let at = -1, first = -1, ok = words.length > 0;
      for (const w of words) { const i = hay.indexOf(w, at + 1); if (i < 0 || (at >= 0 && i - at > 400)) { ok = false; break; } if (first < 0) first = i; at = i; }
      const anyWord = words.filter((w) => hay.includes(w)).length;
      return `${name}: in order within 400 chars=${ok}; words found ${anyWord}/${words.length}` + (first >= 0 ? `; around the first hit: "${hay.slice(Math.max(0, first - 40), first + 120)}"` : '');
    };
    out.push(`line "${extra.line}"`, probe('layout', pdf.layout), probe('plain', pdf.plain));
  }
  return out.join('\n').slice(0, 2900);
}

// Runs the checks; when one fails, the diagnostic and the raw words go into the message (GitHub's log) and onto the report.
async function withDiag(testInfo, pdf, extra, body) {
  try { await body(); } catch (e) {
    const d = paperDiag(pdf, typeof extra === 'function' ? extra() : extra);
    await testInfo.attach('pdf-layout.txt', { body: pdf.layout, contentType: 'text/plain' });
    await testInfo.attach('pdf-plain.txt', { body: pdf.plain, contentType: 'text/plain' });
    e.message += '\n' + d;
    throw e;
  }
}

async function printOf(page, tab, testInfo) {
  // Opens the tab, asks for the print rules, and makes the PDF. Nothing is pressed: that is the point.
  await page.emulateMedia({ media: 'print' });
  const file = testInfo.outputPath(`paper-${tab}-${testInfo.project.name}.pdf`);
  const buf = await page.pdf({ path: file, format: 'A4', printBackground: true });
  expect(buf.length, `the PDF of #${tab} is empty`).toBeGreaterThan(2000);
  const pdf = pdfRead(file);
  // On CI the proof must run: a reader that is missing there is a failure, because a skipped case proves nothing and the
  // two cases below were skipped everywhere until this check existed (spec 009 T063). Elsewhere a missing reader skips.
  if (process.env.CI) expect(pdf, 'pdftotext (Poppler) is missing on CI, so the PDF proof cannot run').not.toBeNull();
  test.skip(pdf === null, 'pdftotext (Poppler) is not installed here, so the words of the PDF cannot be read');
  return pdf;
}

// The tabs fill themselves when they are opened (showTab: logs, reports, monitor and features load on the hashchange), and
// dash.open() is a fresh page load, so the PDF of a page that was loaded on the last tab holds only that tab's figures.
// To print what the tabs show, the page is loaded once and the tabs are switched by the hash, as a person does.
async function readTab(page, tab) {
  await page.emulateMedia({ media: 'screen' });
  await page.evaluate((t) => { location.hash = t; }, tab);
  await expect(page.locator(`#tab-${tab}`)).toHaveClass(/active/);
  await page.waitForLoadState('networkidle');
  await page.locator(`#tab-${tab} button.acc-t[aria-expanded="false"]`).evaluateAll((bs) => bs.forEach((b) => b.click()));
  // A tab is read when two reads 300 ms apart agree (its data arrives after the tab is opened).
  let n = -1;
  for (let i = 0; i < 12; i++) {
    const now = dollars(await page.locator(`#tab-${tab}`).innerText());
    if (now === n) break;
    n = now; await page.waitForTimeout(300);
  }
  return n;
}

test.describe('the printed dashboard', () => {
  test.skip(({ browserName }) => browserName !== 'chromium', 'page.pdf() is Chromium only');

  test('the PDF holds the basis explanation, the price words and every dollar figure the tabs show with their sections open', async ({ dash, page }, testInfo) => {
    // On screen: every tab with every closed section opened, so the figures counted are all the figures the page can show.
    let onScreen = 0;
    const perTab = [];
    await dash.open('dashboard');
    for (const tab of TABS) {
      const n = await readTab(page, tab);
      perTab.push({ tab, dollars: n });
      onScreen += n;
    }
    expect(onScreen, 'the tabs show no dollar figure at all, so the count proves nothing').toBeGreaterThan(5);
    const basis = unspaced(await page.locator('#basisInfo').evaluate((e) => e.textContent));
    const price = unspaced(await page.locator('#provInfo').evaluate((e) => e.textContent));
    expect(basis.length, 'the basis explanation is empty').toBeGreaterThan(20);
    expect(price.length, 'the price explanation is empty').toBeGreaterThan(20);
    // On paper: nothing is pressed. Every pane prints, so one PDF holds all five tabs.
    const read = await printOf(page, 'all', testInfo);
    const pdf = read.text;
    await withDiag(testInfo, read, { perTab }, () => {
      expect(pdf, 'the basis explanation is not on the paper').toContain(basis.slice(0, 60));
      expect(pdf, 'the price explanation is not on the paper').toContain(price.slice(0, 60));
      expect(pdf, 'the price sentence is not on the paper').toMatch(/Prices: public list prices of/);
      expect(dollars(pdf), 'the paper has fewer dollar figures than the tabs show').toBeGreaterThanOrEqual(onScreen);
    });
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
    const read = await printOf(page, 'reports', testInfo);
    const pdf = read.text;
    let missing = '';   // the line the failing check looked for, so the diagnostic can search both readings for it
    await withDiag(testInfo, read, () => ({ line: missing }), () => {
      for (const m of marks) {
        missing = m.mark;
        expect(pdf, `the mark ${m.mark} is not on the paper`).toContain(m.mark);
        for (const s of m.said) { missing = unspaced(s).slice(0, 70); expect(pdf, `the sentence of ${m.mark} is not on the paper: ${s}`).toContain(missing); }
      }
      // The sentences are the ones of the table, not a second wording.
      const known = new Set(PLAIN.PLAIN_PERIODS.map((p) => unspaced(p.text)));
      expect(marks.some((m) => m.said.some((s) => known.has(unspaced(s)))), 'no mark used a sentence of the table').toBe(true);
      for (const c of neverOpened) { missing = c.line; expect(onPaper(read, c.line), `a line of the section ${c.id}, which was closed on screen, is not on the paper: ${c.line}`).toBe(true); }
    });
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
