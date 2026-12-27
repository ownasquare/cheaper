'use strict';
// Spec 009 T066 (FR-088, FR-089, R7, R18): no internal word is readable anywhere, on every display.
//
// The word list is cli/test/fixtures/internal_words.json; the places where those words may stand are FREE_PLACES in
// sweep-helpers.js, named one by one with their reason. The check is run first on text PLANTED in each of the three states
// (as the page opens, inside a panel that was closed, and in the printed report): a reader that finds nothing fails there
// instead of passing for nothing. Every pass also asserts how many texts it read (at least 200 over the five tabs).
//
// WRITTEN AND SYNTAX-CHECKED, NOT YET RUN IN PLAYWRIGHT (the heavy-run line was full when it was written). The same reader was
// run by hand in a real browser over the seeded sandbox: see docs/ui/2026-12-26-dashboard-calm-screens.md.

const { test, expect, expectClean } = require('./fixtures');
const { WORDS, TABS, FREE_PLACES, readTexts, openEverything, read } = require('./sweep-helpers');

const PLANT = 'tombstone';
test.describe.configure({ mode: 'serial' });

test.describe('the reader can fail (a planted word in each state)', () => {
  test('a word planted in the open page, in a closed panel and in the printed report is found; a free place hides it', async ({ dash, page, request, token }) => {
    await dash.open('logs');
    await page.evaluate((w) => {
      const p = document.createElement('p'); p.id = 'planted-open'; p.textContent = `a ${w} on the page`;
      document.querySelector('#tab-logs').appendChild(p);
      const btn = document.createElement('button'); btn.type = 'button'; btn.className = 'info-btn'; btn.id = 'planted-btn';
      btn.setAttribute('aria-controls', 'planted-pop'); btn.textContent = 'i';
      const pop = document.createElement('div'); pop.className = 'info-pop'; pop.id = 'planted-pop'; pop.hidden = true; pop.textContent = `a ${w} in a panel`;
      document.querySelector('#tab-logs').append(btn, pop);
      const c = document.createElement('p'); c.innerHTML = `<code>${w}</code>`; c.id = 'planted-code';
      document.querySelector('#tab-logs').appendChild(c);
    }, PLANT);
    const opts = { root: '#tab-logs', words: WORDS, free: FREE_PLACES.map((f) => f[0]), long: false };
    const asOpened = await page.evaluate(readTexts, opts);
    expect(asOpened.hits.filter((h) => h.includes('on the page')), 'the open state').toHaveLength(1);
    expect(asOpened.hits.filter((h) => h.includes('in a panel')), 'a closed panel is not read as open').toHaveLength(0);
    expect(asOpened.hits.filter((h) => h === `${PLANT}: ${PLANT}`), 'text in <code> is free').toHaveLength(0);
    await openEverything(page, 'logs');
    const open = await page.evaluate(readTexts, opts);
    expect(open.hits.filter((h) => h.includes('in a panel')), 'the opened-panel state').toHaveLength(1);
    // The printed report.
    await page.goto(`/api/v1/report.html?token=${token}`);
    await page.emulateMedia({ media: 'print' });
    await page.evaluate((w) => { const p = document.createElement('p'); p.id = 'planted-print'; p.textContent = `a ${w} on paper`; document.body.appendChild(p); }, PLANT);
    const paper = await page.evaluate(readTexts, { root: 'body', words: WORDS, free: FREE_PLACES.map((f) => f[0]), long: false });
    expect(paper.hits.filter((h) => h.includes('on paper')), 'the printed state').toHaveLength(1);
  });
});

test.describe('five tabs, as opened and with everything open', () => {
  test('no internal word, no underscore name, and at least 200 texts read', async ({ dash, page, pageErrors }) => {
    let read200 = 0;
    for (const phase of ['as opened', 'all open']) {
      for (const tab of TABS) {
        await dash.open(tab);
        if (phase === 'all open') await openEverything(page, tab);
        const r = await read(page, tab, { long: false });
        read200 += r.texts;
        expect(r.texts, `${phase}: #${tab} read nothing`).toBeGreaterThan(5);
        expect(r.hits, `${phase}: internal words on #${tab}`).toEqual([]);
        expect(r.under, `${phase}: a name with an underscore on #${tab}`).toEqual([]);
      }
    }
    expect(read200, 'texts read over the five tabs in both states').toBeGreaterThanOrEqual(200);
    expectClean(pageErrors, 'the word sweep logged problems');
  });

  test('the printed report says none of them outside its method and provenance text', async ({ page, token }) => {
    await page.goto(`/api/v1/report.html?token=${token}`);
    await page.emulateMedia({ media: 'print' });
    await page.locator('details').evaluateAll((ds) => ds.forEach((d) => { d.open = true; }));
    const r = await page.evaluate(readTexts, { root: 'body', words: WORDS, free: FREE_PLACES.map((f) => f[0]), long: false });
    expect(r.texts, 'texts read in the report').toBeGreaterThanOrEqual(200);
    expect(r.hits, 'internal words in the printed report').toEqual([]);
  });
});

// Every display (R18): a phone, a tab at 200% zoom, forced colours and reduced motion.
const DISPLAYS = [
  ['320 px', { viewport: { width: 320, height: 640 } }],
  ['200% zoom (a 1440 px window at twice the size)', { viewport: { width: 720, height: 450 } }],
  ['forced colours', { viewport: { width: 940, height: 900 }, media: { forcedColors: 'active' } }],
  ['reduced motion', { viewport: { width: 390, height: 844 }, media: { reducedMotion: 'reduce' } }],
];
for (const [name, d] of DISPLAYS) {
  test(`on ${name} the words are the same, nothing scrolls sideways and the icons are still there`, async ({ dash, page, pageErrors }) => {
    await page.setViewportSize(d.viewport);
    if (d.media) await page.emulateMedia(d.media);
    let looked = 0;
    for (const tab of TABS) {
      await dash.open(tab);
      await openEverything(page, tab);
      const r = await read(page, tab, { long: true });
      looked += r.texts;
      expect(r.hits, `#${tab}`).toEqual([]);
      expect(r.long, `#${tab}: a visible text over 160 characters`).toEqual([]);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `#${tab} scrolls sideways`).toBe(true);
    }
    expect(looked).toBeGreaterThanOrEqual(200);
    expect(await page.locator('button.info-btn').count(), 'the icons are in the page').toBeGreaterThan(3);
    expectClean(pageErrors, `${name} logged problems`);
  });
}

// Data the page cannot control: a 60-character model name, a Hebrew and a Chinese tool name (R18). They arrive through the
// real Logs answer, changed in flight, so the cells that print them are the real ones.
test('a 60-character model name and Hebrew and Chinese tool names fit: no cell is cut and nothing scrolls sideways', async ({ dash, page, pageErrors }) => {
  const LONG = 'claude-sonnet-5-5-' + 'a'.repeat(42);
  expect(LONG.length).toBe(60);
  const TOOLS = ['כלי-בדיקה', '测试工具'];
  await page.route(/\/api\/v1\/logs\?/, async (route) => {
    const res = await route.fetch();
    const j = await res.json();
    let hebrew = false;
    for (const row of j.rows || []) {
      for (const k of Object.keys(row)) {
        if (typeof row[k] !== 'string') continue;
        if (/model/i.test(k) && !/tier|basis/i.test(k)) row[k] = LONG;
        else if (/tool/i.test(k) && !/source|basis/i.test(k)) { row[k] = TOOLS[hebrew ? 1 : 0]; hebrew = !hebrew; }
      }
    }
    await route.fulfill({ response: res, json: j });
  });
  for (const width of [320, 390, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await dash.open('logs');
    await expect(page.locator('#logsBody tr').first()).toBeVisible();
    const cut = await page.evaluate(() => Array.from(document.querySelectorAll('#logsTable tbody td'))
      .filter((c) => c.getBoundingClientRect().width > 0 && c.scrollWidth > c.clientWidth + 1).map((c) => (c.textContent || '').trim().slice(0, 30)));
    expect(cut, `cells cut at ${width} px`).toEqual([]);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `sideways scroll at ${width} px`).toBe(true);
  }
  expect(await page.locator('#logsBody').innerText(), 'the long name is on the page').toContain(LONG.slice(0, 20));
  expectClean(pageErrors, 'the long names logged problems');
});
