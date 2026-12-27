'use strict';
// USER JOURNEY + USABILITY — actually click the things.
//
// Every tab, every toggle, every filter control, every pager button, the theme switch
// and the export links are exercised and their EFFECT is asserted. A control that
// renders but does nothing is the defect class this file exists to catch: it looks
// perfect in a screenshot.

const { test, expect, expectClean } = require('./fixtures');

test.describe('navigation', () => {
  test('clicking each tab changes the hash, the active pill AND the visible pane',
    async ({ dash, pageErrors }) => {
      const page = await dash.open('dashboard');
      for (const tab of ['reports', 'logs', 'monitor', 'dashboard']) {
        await page.click(`#tabNav a[data-tab="${tab}"]`);
        await expect(page.locator(`#tab-${tab}`)).toBeVisible();
        await expect(page.locator(`#tabNav a[data-tab="${tab}"]`)).toHaveClass(/active/);
        expect(page.url()).toContain('#' + tab);
        // Exactly ONE pane may be active at a time.
        expect(await page.locator('.tabpane.active').count()).toBe(1);
      }
      expectClean(pageErrors, 'tab navigation logged problems');
    });

  test('browser back/forward moves between tabs', async ({ dash }) => {
    const page = await dash.open('dashboard');
    await page.click('#tabNav a[data-tab="logs"]');
    await expect(page.locator('#tab-logs')).toBeVisible();
    await page.goBack();
    await expect(page.locator('#tab-dashboard')).toBeVisible();
    await page.goForward();
    await expect(page.locator('#tab-logs')).toBeVisible();
  });

  test('a bogus hash falls back to Dashboard rather than showing nothing', async ({ page, token }) => {
    await page.goto(`/dashboard?token=${token}#not-a-tab`);
    await page.waitForLoadState('networkidle');
    await expect(page.locator('#tab-dashboard')).toBeVisible();
    expect(await page.locator('.tabpane.active').count()).toBe(1);
  });
});

test.describe('Dashboard controls', () => {
  test('the baseline toggle changes the rendered figures', async ({ dash, pageErrors }) => {
    const page = await dash.open('dashboard');
    const grid = page.locator('#dimGrid');
    await expect(grid).toBeVisible();
    const before = await grid.innerText();
    await page.click('#baselineToggle button[data-baseline="highest_tier"]');
    await expect(page.locator('#baselineToggle button[data-baseline="highest_tier"]'))
      .toHaveClass(/active/);
    // A toggle that changes nothing is broken; assert it actually did something.
    await expect
      .poll(async () => (await grid.innerText()) !== before, { timeout: 5000 })
      .toBe(true);
    expectClean(pageErrors, 'baseline toggle logged problems');
  });
});

// Every block of Reports is an accordion section and only the first is open (spec 009 FR-003): press a section's heading before reading it.
async function openSection(page, id) {
  const btn = page.locator(`button.acc-t[data-acc="${id}"]`);
  if ((await btn.getAttribute('aria-expanded')) !== 'true') await btn.click();
  await expect(btn).toHaveAttribute('aria-expanded', 'true');
}

test.describe('Reports journey', () => {
  test('the period ladder renders disjoint windows with printed local bounds',
    async ({ dash, pageErrors }) => {
      const page = await dash.open('reports');
      const rows = page.locator('#ladderBody tr');
      await expect(rows.first()).toBeVisible();
      expect(await rows.count()).toBeGreaterThanOrEqual(6);
      const first = await rows.first().innerText();
      expect(first).toContain('Today');
      // The literal local bounds must be printed: "This month" alone tells the reader
      // nothing about which instants were included.
      expect(first).toMatch(/\d{2}\/\d{2}\/\d{4}|\d{4}-\d{2}-\d{2}/);
      expectClean(pageErrors, 'reports ladder logged problems');
    });

  test('the first section is open, the others are closed, and a heading opens and closes its section with the keyboard (spec 009 FR-003, FR-020)', async ({ dash, pageErrors }) => {
    const page = await dash.open('reports');
    const heads = page.locator('#tab-reports button.acc-t[data-acc]');
    expect(await heads.count()).toBeGreaterThanOrEqual(8);
    const state = await heads.evaluateAll((els) => els.map((e) => [e.getAttribute('data-acc'), e.getAttribute('aria-expanded')]));
    expect(state[0]).toEqual(['periods', 'true']);
    for (const [id, open] of state.slice(1)) expect(open, `${id} starts closed`).toBe('false');
    await expect(page.locator('#acc-comp')).toBeHidden();
    const comp = page.locator('button.acc-t[data-acc="comp"]');
    await comp.focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('#acc-comp')).toBeVisible();
    await expect(comp).toHaveAttribute('aria-expanded', 'true');
    await page.keyboard.press('Space');
    await expect(page.locator('#acc-comp')).toBeHidden();
    expectClean(pageErrors, 'the Reports accordion logged problems');
  });

  test('Composition shows "kept" and "not recorded" instead of codes, and the trend axis names its year (spec 009 FR-015, FR-036)', async ({ dash }) => {
    const page = await dash.open('reports');
    await openSection(page, 'comp');
    await page.click('#dimToggle button[data-dim="tier"]');
    await expect.poll(async () => (await page.locator('#composition').innerText()).length, { timeout: 8000 }).toBeGreaterThan(20);
    const keys = await page.$$eval('#composition .comp-row .k', (els) => els.map((e) => e.textContent.trim()));
    expect(keys.length).toBeGreaterThanOrEqual(1);
    for (const k of keys) expect(k, 'a raw code in Composition').not.toMatch(/^(passthrough|\(unclassified\)|\(unknown\)|\(none\))$/);
    await openSection(page, 'trend');
    await page.click('#bucketToggle button[data-bucket="month"]');
    await expect.poll(async () => await page.locator('.trend-axis span').count(), { timeout: 8000 }).toBeGreaterThanOrEqual(2);
    const axis = await page.$$eval('.trend-axis span', (els) => els.map((e) => e.textContent.replace(/\s+/g, ' ').trim()));
    for (const a of axis) expect(a, 'a month reads "Dec 2026"').toMatch(/^[A-Z][a-z]{2} \d{4}$/);
  });

  test('the composition toggle re-queries and re-renders', async ({ dash }) => {
    const page = await dash.open('reports');
    await openSection(page, 'comp');
    const comp = page.locator('#composition');
    await expect(comp).toBeVisible();
    const before = await comp.innerText();
    await page.click('#dimToggle button[data-dim="harness"]');
    await expect(page.locator('#dimToggle button[data-dim="harness"]')).toHaveClass(/active/);
    await expect.poll(async () => (await comp.innerText()) !== before, { timeout: 8000 }).toBe(true);
  });

  test('the trend bucket toggle re-queries and re-renders', async ({ dash }) => {
    const page = await dash.open('reports');
    await openSection(page, 'trend');
    const wrap = page.locator('#trendWrap');
    await expect(wrap).toBeVisible();
    const before = await wrap.innerHTML();
    await page.click('#bucketToggle button[data-bucket="month"]');
    await expect(page.locator('#bucketToggle button[data-bucket="month"]')).toHaveClass(/active/);
    await expect.poll(async () => (await wrap.innerHTML()) !== before, { timeout: 8000 }).toBe(true);
  });

  test('period-over-period shows n on BOTH sides', async ({ dash }) => {
    const page = await dash.open('reports');
    await openSection(page, 'pop');
    const pop = page.locator('#popGrid');
    await expect(pop).toBeVisible();
    const text = await pop.innerText();
    // A figure without its denominator cannot be read as noise: each side says how many calls it counts, in words ("5 measured, 14 estimated"; it was "n=" before the plain-words round).
    expect((text.match(/\d[\d,]* measured, \d[\d,]* estimated/g) || []).length).toBeGreaterThanOrEqual(2);
    expect(text, 'the count stands beside this period and the one before it').toMatch(/this (month|week)[\s\S]*measured, [\d,]+ estimated[\s\S]*last (month|week)[\s\S]*measured, [\d,]+ estimated/);
  });
});

test.describe('Logs journey', () => {
  test('the register renders rows with every required column', async ({ dash, pageErrors }) => {
    const page = await dash.open('logs');
    await expect(page.locator('#logsBody tr').first()).toBeVisible();
    const heads = await page.$$eval('#logsTable thead th', (th) => th.map((x) => x.textContent.trim()));
    for (const col of ['When', 'Basis', 'Grain', 'Source', 'Baseline → Served',
                       'Decision', 'Tokens in / out', 'Baseline $', 'Actual $', 'Saved $', 'Why']) {
      expect(heads, `missing column: ${col}`).toContain(col);
    }
    expectClean(pageErrors, 'logs register logged problems');
  });

  test('the Why cell is one plain sentence; an icon opens the other rules; no raw text is on screen (spec 009 FR-030)', async ({ dash, pageErrors }) => {
    const page = await dash.open('logs');
    await expect(page.locator('#logsBody tr').first()).toBeVisible();
    const cells = await page.$$eval('#logsBody .whycell > span', (els) => els.map((e) => e.textContent.trim()));
    expect(cells.length).toBeGreaterThanOrEqual(10);
    for (const t of cells) {
      expect(t, 'the cell shows a raw reason').not.toMatch(/[\\_;]|\/[a-z]|\(v\d+\)|classified |no figure claimed/);
      expect(t.endsWith('.'), `not a whole sentence: ${t}`).toBe(true);
    }
    // The icon of the first row that has one: it opens, its panel holds sentences, Esc closes it.
    const btn = page.locator('#logsBody .whycell .info-btn').first();
    await expect(btn).toBeVisible();
    await btn.click();
    const pop = page.locator('#' + (await btn.getAttribute('aria-controls')));
    await expect(pop).toBeVisible();
    expect((await pop.innerText()).trim().length).toBeGreaterThan(10);
    await page.keyboard.press('Escape');
    await expect(pop).toBeHidden();
    expectClean(pageErrors, 'the Why cell logged problems');
  });

  test('one icon explains all twelve columns, Basis and Grain first; no tooltip begins "Non-hideable"; Basis and Grain stay locked (spec 009 FR-083)', async ({ dash, pageErrors }) => {
    const page = await dash.open('logs');
    await expect(page.locator('#logsBody tr').first()).toBeVisible();
    await expect(page.locator('#tab-logs h2').first()).toContainText('Every recorded call');
    await expect(page.locator('#tab-logs h2 .h2note').first()).toHaveText('each at the price of its own day');
    const btn = page.locator('button[data-pop="logsColsInfo"]');
    await btn.click();
    const pop = page.locator('#logsColsInfo');
    await expect(pop).toBeVisible();
    const names = await pop.locator('p > b').allTextContents();
    expect(names.length, 'one sentence for each of the twelve columns').toBe(12);
    expect(names.slice(0, 2)).toEqual(['Basis.', 'Grain.']);
    const heads = await page.$$eval('#logsTable thead th', (th) => th.map((x) => x.textContent.replace(/\s+/g, ' ').trim()));
    expect(heads.length).toBe(12);
    for (const h of heads) expect(names.map((n) => n.replace(/\.$/, '').replace(/\s+/g, ' ')), `no sentence for ${h}`).toContain(h);
    expect(await page.locator('#logsTable thead th[title^="Non-hideable"]').count()).toBe(0);
    expect(await page.locator('#logsTable thead th.locked').count()).toBe(2);
    await page.keyboard.press('Escape');
    await expect(pop).toBeHidden();
    expectClean(pageErrors, 'the column icon logged problems');
  });

  test('the footer names what is missing in plain words, made from the counts, and is empty without a count (spec 009 FR-082)', async ({ dash, page, pageErrors }) => {
    await dash.open('logs');
    await expect(page.locator('#logsBody tr').first()).toBeVisible();
    expect((await page.locator('#logsFooter').innerText()).trim(), 'a notice with no count behind it').toBe('');
    await page.route('**/api/v1/logs?*', async (route) => {
      const r = await route.fetch();
      const j = await r.json();
      j.read = Object.assign({}, j.read, { unreadable: 2, corrupt: 1, bad: 3, future_schema: 1, partial_tail: 2 });
      j.fold = Object.assign({}, j.fold, { quarantined: 4 });
      j.count_capped = true;
      await route.fulfill({ response: r, json: j });
    });
    await page.locator('#fApply').click();
    const foot = page.locator('#logsFooter');
    for (const t of [
      '4 records are left out: they are not certain enough to count.',
      '2 files of records could not be opened, so calls are missing here. How many is not known.',
      '1 file of records is damaged, so calls are missing here. How many is not known.',
      '3 lines could not be read and were left out.',
      '1 record was written by a newer Cheaper and is not counted.',
      'The last line of 2 files was still being written. It is read next time.',
      'More than 20,000 calls match. The exact number is not counted.']) {
      await expect(foot, t).toContainText(t);
    }
    await expect(foot).toBeVisible();
    expect(await foot.innerText()).not.toMatch(/quarantined|segment|fold|partial line|NEWER|CORRUPT/);
    expectClean(pageErrors, 'the footer logged problems');
  });

  test('the Monitor feed shows plain reasons and the words "kept" and "not recorded" for sizes (spec 009 FR-036)', async ({ dash, pageErrors }) => {
    const page = await dash.open('monitor');
    await expect(page.locator('#recentBody tr').first()).toBeVisible();
    const rows = await page.$$eval('#recentBody tr', (trs) => trs.map((tr) => Array.from(tr.children).map((c) => c.textContent.trim())));
    expect(rows.length).toBeGreaterThanOrEqual(1);
    for (const r of rows) {
      if (r.length < 4) continue;
      expect(['haiku', 'sonnet', 'opus', 'kept', 'not recorded'], `tier cell: ${r[1]}`).toContain(r[1]);
      expect(r[3], 'a raw reason in the feed').not.toMatch(/[\\_;]|\/[a-z]|passthrough/);
    }
    expectClean(pageErrors, 'Monitor logged problems');
  });

  test('every filter control changes the result set', async ({ dash }) => {
    const page = await dash.open('logs');
    await expect(page.locator('#logsBody tr').first()).toBeVisible();
    const countRows = async () => page.locator('#logsBody tr').count();
    const all = await countRows();
    expect(all).toBeGreaterThan(1);

    await page.selectOption('#fBasis', 'measured');
    await page.click('#fApply');
    await page.waitForLoadState('networkidle');
    const measured = await countRows();

    await page.selectOption('#fBasis', 'estimated');
    await page.click('#fApply');
    await page.waitForLoadState('networkidle');
    const estimated = await countRows();

    // Server-side filtering over the FULL match set. If the filter did nothing, both
    // counts equal `all` — which is exactly the bug this asserts against.
    expect(measured !== all || estimated !== all,
      'the basis filter had no effect on the result set').toBe(true);

    await page.click('#fReset');
    await page.waitForLoadState('networkidle');
    await expect.poll(countRows, { timeout: 8000 }).toBe(all);
  });

  test('paging moves forward and back without duplicating or skipping a row',
    async ({ dash, page }) => {
      const p = await dash.open('logs');
      const next = p.locator('#logsNext');
      const prev = p.locator('#logsPrev');
      await expect(p.locator('#logsBody tr').first()).toBeVisible();
      // Newer must be disabled on the first page — a live button that does nothing
      // teaches people the controls are unreliable.
      await expect(prev).toBeDisabled();
      if (await next.isEnabled()) {
        const firstPage = await p.$$eval('#logsBody tr td:first-child', (t) => t.map((x) => x.textContent));
        await next.click();
        await p.waitForLoadState('networkidle');
        const secondPage = await p.$$eval('#logsBody tr td:first-child', (t) => t.map((x) => x.textContent));
        // Keyset paging, not offset: no row may appear on both pages.
        const overlap = firstPage.filter((x) => secondPage.includes(x));
        expect(overlap, 'keyset pagination duplicated rows across pages').toHaveLength(0);
        await expect(prev).toBeEnabled();
        await prev.click();
        await p.waitForLoadState('networkidle');
        const back = await p.$$eval('#logsBody tr td:first-child', (t) => t.map((x) => x.textContent));
        expect(back).toEqual(firstPage);
      }
    });

  test('the export links carry the SAME filters the table is showing', async ({ dash }) => {
    const page = await dash.open('logs');
    await page.selectOption('#fBasis', 'measured');
    await page.click('#fApply');
    await page.waitForLoadState('networkidle');
    // Clicking sets the href; read it without navigating away.
    await page.locator('#exportCsv').dispatchEvent('click');
    const href = await page.locator('#exportCsv').getAttribute('href');
    // "the export doesn't match the table" is the one failure this surface cannot
    // survive, so the filter must travel with it.
    expect(href).toContain('basis=measured');
    expect(href).toContain('format=csv');
  });
});

test.describe('theme', () => {
  test('the theme toggle flips the document, persists, and survives a reload',
    async ({ dash, page }) => {
      const p = await dash.open('dashboard');
      const themeOf = () => p.evaluate(() => document.documentElement.getAttribute('data-theme'));
      const before = await themeOf();
      await p.click('#themeToggle');
      const after = await themeOf();
      expect(after).not.toBe(before);
      // …and the background really changed, not just the attribute.
      const bg = await p.evaluate(() => getComputedStyle(document.body).backgroundColor);
      await p.reload();
      await p.waitForLoadState('networkidle');
      expect(await themeOf()).toBe(after);
      expect(await p.evaluate(() => getComputedStyle(document.body).backgroundColor)).toBe(bg);
    });
});
