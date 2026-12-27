'use strict';
// Spec 009 T020 and T021 (FR-001 to FR-003, FR-010 to FR-012, FR-026; contract C1, C5): the shared info icon, in a browser.
//
// The source half is cli/test/ui_pattern.test.js (every icon has a name, a panel, a keyboard stop). This file drives the
// page: the 24 px box, Enter, Space, Esc and where the focus goes, the panel that stays open and does not move while the
// data refreshes three times, the first paint before any answer, and the spent bar standing on the same base line as the
// saved bar. Everything runs against the real gateway on the seeded sandbox.

const { test, expect, expectClean } = require('./fixtures');
const { WORDS, TABS, FREE_PLACES, CHOICE_GROUPS, readTexts, crowdedRows, openEverything } = require('./sweep-helpers');

const WAITING = 'Basis unknown. Waiting for the gateway.';
const SIX = [
  'Measured. Covers calls routed by Cheaper.',
  'Partly measured. Some figures are estimates.',
  'Not measured. Routed figures are estimates.',
  'Basis unknown. Update and restart Cheaper.',
  'No dollar figure is claimed. No priced calls.',
  WAITING,
];

// Counts the frames the gateway pushes over the websocket, so "three refreshes" is three pushes the page really rendered.
function countPushes(page) {
  const n = { frames: 0 };
  page.on('websocket', (ws) => ws.on('framereceived', () => { n.frames++; }));
  // The page falls back to polling /metrics every five seconds when the socket is not open; each answer is a render too.
  page.on('response', (r) => { if (/\/metrics(\?|$)/.test(r.url())) n.frames++; });
  return n;
}

test.describe('the shared info icon (contract C1)', () => {
  test('the basis icon is a 24 px box with a name; Enter and Space open it, Tab reaches the panel, Esc closes it and returns the focus',
    async ({ dash, page, pageErrors }) => {
      await dash.open('dashboard');
      const btn = page.locator('button[data-pop="basisInfo"]');
      const pop = page.locator('#basisInfo');
      await expect(btn).toBeVisible();

      const box = await btn.boundingBox();
      expect(box.width, 'the button\'s own box is 24 px wide').toBeGreaterThanOrEqual(24);
      expect(box.height, 'the button\'s own box is 24 px high').toBeGreaterThanOrEqual(24);
      expect((await btn.getAttribute('aria-label')).length, 'the icon has a name of at least 8 characters').toBeGreaterThanOrEqual(8);
      await expect(btn).toHaveAttribute('aria-expanded', 'false');
      await expect(pop).toBeHidden();

      await btn.focus();
      await page.keyboard.press('Enter');
      await expect(pop).toBeVisible();
      await expect(btn).toHaveAttribute('aria-expanded', 'true');
      const maxPx = await pop.evaluate((el) => parseFloat(getComputedStyle(el).maxHeight));
      const rem = await page.evaluate(() => parseFloat(getComputedStyle(document.documentElement).fontSize));
      expect(maxPx, 'the panel is at most 14rem high').toBeLessThanOrEqual(14 * rem + 0.5);

      // Tab reaches the panel (it is a keyboard stop); Esc from inside it closes it and puts the focus back on the icon.
      await page.keyboard.press('Tab');
      expect(await page.evaluate(() => document.activeElement && document.activeElement.id), 'Tab from the icon lands in the panel').toBe('basisInfo');
      await page.keyboard.press('Escape');
      await expect(pop).toBeHidden();
      await expect(btn).toHaveAttribute('aria-expanded', 'false');
      expect(await page.evaluate(() => document.activeElement && document.activeElement.getAttribute('aria-controls'))).toBe('basisInfo');

      // Space opens it too, and Esc with the focus on the icon closes it.
      await page.keyboard.press('Space');
      await expect(pop).toBeVisible();
      await page.keyboard.press('Escape');
      await expect(pop).toBeHidden();
      expectClean(pageErrors, 'the info icon logged problems');
    });

  test('every visible icon of the Features tab is a 24 px box with a name and a panel, and Esc closes the panel it opened',
    async ({ dash, page, pageErrors }) => {
      await dash.open('features');
      const icons = page.locator('#tab-features button.info-btn');
      await expect(icons.first()).toBeVisible();
      const n = await icons.count();
      expect(n, 'the Features tab shows its own icon and one for each feature row').toBeGreaterThanOrEqual(2);
      for (const i of [0, Math.min(1, n - 1), n - 1]) {
        const b = icons.nth(i);
        if (!(await b.isVisible())) continue;
        const box = await b.boundingBox();
        expect(box.width).toBeGreaterThanOrEqual(24);
        expect(box.height).toBeGreaterThanOrEqual(24);
        expect((await b.getAttribute('aria-label') || '').length).toBeGreaterThanOrEqual(8);
        const target = await b.getAttribute('aria-controls');
        const panel = page.locator(`#${target}`);
        await b.focus();
        await page.keyboard.press('Enter');
        await expect(panel, `the panel of icon ${i} opens`).toBeVisible();
        await expect(panel).toHaveAttribute('tabindex', '0');
        await page.keyboard.press('Escape');
        await expect(panel, `Esc closes the panel of icon ${i}`).toBeHidden();
        expect(await page.evaluate(() => document.activeElement && document.activeElement.getAttribute('aria-controls')), 'the focus is back on the icon').toBe(target);
      }
      expectClean(pageErrors, 'the Features icons logged problems');
    });

  test('an open panel stays open, keeps its scroll position and is not touched while the data refreshes three times',
    async ({ dash, page, pageErrors }, testInfo) => {
      test.setTimeout(75000);
      const pushes = countPushes(page);
      await dash.open('dashboard');
      const btn = page.locator('button[data-pop="basisInfo"]');
      const pop = page.locator('#basisInfo');
      await btn.click();
      await expect(pop).toBeVisible();
      // Give the panel something to scroll, so "the same scroll position" means something: the instrument is a panel that
      // really scrolls. The text added is data, not a claim.
      await pop.evaluate((el) => {
        const filler = document.createElement('p');
        filler.id = 'ui-pattern-filler';
        filler.textContent = Array.from({ length: 40 }, (_, i) => `Line ${i + 1} of test filler.`).join(' ');
        filler.style.cssText = 'height:900px;margin:0';
        el.querySelector('#basisInfoBody').parentNode.appendChild(filler);
        el.scrollTop = 40;
      });
      const before = await pop.evaluate((el) => ({ top: el.scrollTop, scrollable: el.scrollHeight > el.clientHeight }));
      expect(before.scrollable, 'the panel scrolls: it is capped at 14rem').toBe(true);
      expect(before.top).toBeGreaterThan(0);

      // Mark the icon, count every change under the banner from now on, then wait for three more pushes the page rendered.
      await page.evaluate(() => {
        const line = document.getElementById('basisLine');
        document.getElementById('basisInfo').previousElementSibling.querySelector('button').__mark = 'same-node';
        window.__basisMutations = 0;
        new MutationObserver((list) => { window.__basisMutations += list.length; })
          .observe(line, { subtree: true, childList: true, attributes: true, characterData: true });
      });
      const start = pushes.frames;
      await expect.poll(() => pushes.frames, { timeout: 40000, message: 'the gateway pushed three more frames' }).toBeGreaterThanOrEqual(start + 3);
      await page.waitForTimeout(300);

      await expect(pop).toBeVisible();
      await expect(btn).toHaveAttribute('aria-expanded', 'true');
      const after = await pop.evaluate((el) => el.scrollTop);
      expect(after, 'the scroll position of the panel is unchanged').toBe(before.top);
      expect(await btn.evaluate((b) => b.__mark), 'the icon is the same node: the page was not rewritten').toBe('same-node');
      expect(await page.evaluate(() => window.__basisMutations), 'a refresh that changes nothing touches nothing').toBe(0);
      testInfo.annotations.push({ type: 'pushes', description: `${pushes.frames - start} websocket frames rendered while the panel was open` });
      expectClean(pageErrors, 'the refresh logged problems');
    });
});

test.describe('the basis line (FR-010 to FR-012)', () => {
  test('before the first answer the line says "Waiting for the gateway" and nothing about updating', async ({ page, token }) => {
    // Neither the websocket nor /metrics answers: this is the page before the gateway has said anything.
    await page.routeWebSocket(/\/ws/, () => { /* never connected */ });
    await page.route('**/metrics*', () => { /* never answered */ });
    await page.goto(`/dashboard?token=${token}#dashboard`, { waitUntil: 'domcontentloaded' });
    const line = page.locator('#basisText');
    await expect(line).toBeVisible();
    await expect(line).toHaveText(WAITING);
    await page.locator('button[data-pop="basisInfo"]').click();
    const body = await page.locator('#basisInfo').innerText();
    expect(body, 'no word of updating or restarting before the gateway has answered').not.toMatch(/updat|restart/i);
  });

  test('with the real gateway the visible line is exactly one of the six texts, and the explanation is visible after one press',
    async ({ dash, page, pageErrors }) => {
      await dash.open('dashboard');
      const line = page.locator('#basisText');
      await expect(line).not.toHaveText(WAITING);
      const txt = (await line.innerText()).trim();
      expect(SIX, `the basis line "${txt}" is not one of the six`).toContain(txt);
      const body = page.locator('#basisInfo');
      await expect(body).toBeHidden();
      await page.locator('button[data-pop="basisInfo"]').click();
      await expect(body).toBeVisible();
      expect((await body.innerText()).trim().length, 'the explanation is not empty').toBeGreaterThan(40);
      expectClean(pageErrors, 'the basis line logged problems');
    });
});

test.describe('savings by requested effort (FR-026, N4)', () => {
  const PAYLOAD = {
    waterfall: [
      { modelId: 'claude-sonnet-4-5', vendorFamily: 'claude', actualCost: 5, counterfactualCost: 50, savings: 45, topEffortLevel: 'high', topSaving: 30 },
    ],
    effortBreakdown: [
      { vendorFamily: 'claude', effortLevel: 'low', spend: 1, savings: 4, callCount: 5 },
      { vendorFamily: 'claude', effortLevel: 'high', spend: 4, savings: 41, callCount: 9 },
    ],
    tierReadiness: [],
  };

  test('the spent bar and the saved bar of every column end on the same base line', async ({ dash, page, pageErrors }) => {
    await page.route('**/healthz*', async (route) => {
      const res = await route.fetch();
      const j = await res.json();
      await route.fulfill({ response: res, json: { ...j, analytics: true } });
    });
    await page.route('**/analytics/v1*', (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(PAYLOAD) }));
    await dash.open('dashboard');
    const cols = page.locator('#anEffort .an-col');
    await expect(cols).toHaveCount(2);
    const rows = await cols.evaluateAll((els) => els.map((c) => {
      const bar = (sel) => { const e = c.querySelector(sel); return e ? Math.round(e.getBoundingClientRect().bottom * 10) / 10 : null; };
      // `:not(.sv)` finds the spent bar by what it is not, so the same instrument reads the page before and after its class was renamed.
      return { spent: bar('.an-eb:not(.sv)'), saved: bar('.an-eb.sv') };
    }));
    expect(rows.length, 'the instrument read the columns').toBeGreaterThanOrEqual(2);
    for (const r of rows) {
      expect(r.spent, 'the spent bar exists').not.toBeNull();
      expect(r.saved, 'the saved bar exists').not.toBeNull();
      expect(r.spent, 'the spent bar stands on the base line of the saved bar').toBe(r.saved);
    }
    expectClean(pageErrors, 'the chart logged problems');
  });
});

// Spec 009 T025 (FR-021 to FR-024): the Dashboard tab, the header and the access page, in a real browser.
test.describe('Dashboard tab, header and access page (spec 009 T025)', () => {
  test('the header holds three icons with a name and a tooltip, reachable by keyboard', async ({ dash, page, pageErrors }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await dash.open('dashboard');
    const icons = page.locator('.topnav .navpill.ic');
    await expect(icons).toHaveCount(3);
    for (let i = 0; i < 3; i++) {
      const b = icons.nth(i);
      expect((await b.getAttribute('aria-label')).length).toBeGreaterThanOrEqual(8);
      const box = await b.boundingBox();
      expect(box.width).toBeGreaterThanOrEqual(24); expect(box.height).toBeGreaterThanOrEqual(24);
      expect(await b.innerText(), 'an icon has no word').toMatch(/^\S$/u);
      await b.focus();
      // The tooltip fades in (a transition on opacity), so it is read until it has finished, not at its first frame.
      await expect.poll(() => b.evaluate((el) => getComputedStyle(el, '::after').opacity), { message: 'the tooltip shows on focus', timeout: 5000 }).toBe('1');
      const tip = await b.evaluate((el) => el.getBoundingClientRect());
      expect(tip.right, 'the icon is inside the window').toBeLessThanOrEqual(1280);
    }
    expectClean(pageErrors, 'the header logged problems');
  });

  for (const [w, h] of [[390, 844], [320, 700]]) {
    test(`on a phone (${w} px) the tabs are one row that scrolls, the cards are two to a row, and the Saved card is on the first screen`, async ({ dash, page, pageErrors }) => {
      await page.setViewportSize({ width: w, height: h });
      await dash.open('dashboard');
      const nav = await page.locator('#tabNav').evaluate((el) => {
        const links = Array.from(el.querySelectorAll('a')).filter((a) => a.offsetParent !== null);
        return { tops: new Set(links.map((a) => Math.round(a.getBoundingClientRect().top))).size, scrolls: el.scrollWidth >= el.clientWidth, overflowX: getComputedStyle(el).overflowX };
      });
      expect(nav.tops, 'the tabs stand on one row').toBe(1);
      expect(nav.overflowX).toBe('auto');
      const cards = await page.locator('#statCards .card').evaluateAll((els) => els.map((e) => { const r = e.getBoundingClientRect(); return { label: e.querySelector('.label').textContent, top: Math.round(r.top + scrollY), bottom: Math.round(r.bottom + scrollY), left: Math.round(r.left) }; }));
      expect(cards.map((c) => c.label)).toEqual(['Total routed', 'Downgrade rate', 'Saved', 'Spent', 'Savings %']);
      expect(cards[0].top, 'the first two cards share a row').toBe(cards[1].top);
      expect(cards[0].left).toBeLessThan(cards[1].left);
      const saved = cards.find((c) => c.label === 'Saved');
      expect(saved.bottom, 'the Saved card is on the first screen').toBeLessThanOrEqual(h);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), 'nothing scrolls sideways').toBe(true);
      expectClean(pageErrors, 'the phone header logged problems');
    });
  }

  test('the Dashboard tab has no top row of counts; "Savings breakdown" is the only section open; the readiness card is not in the page', async ({ dash, page }) => {
    await dash.open('dashboard');
    await expect(page.locator('#countsRow')).toHaveCount(0);
    const text = await page.locator('#tab-dashboard').innerText();
    expect(text).not.toMatch(/Requests intercepted|Reasoning-reduction opportunities|paid plans|Tier migration readiness/);
    const heads = page.locator('#tab-dashboard > .panel button.acc-t');
    await expect(heads).toHaveCount(4);
    // The heading and its count are read apart: the count is its own element (`h2note`) and the chevron is a third.
    expect(await heads.evaluateAll((els) => els.map((e) => {
      const note = e.querySelector('.h2note');
      return [e.querySelector('span').firstChild.textContent.trim(), note ? note.textContent.trim() : '', e.getAttribute('aria-expanded')];
    }))).toEqual([
      ['Savings breakdown', '', 'true'], ['What the figures above cover', '', 'false'], ['Where routing moved a model', expect.stringMatching(/^\d+ calls? moved to a cheaper model$/), 'false'], ['Savings over time', '', 'false']]);
    await expect(page.locator('#dimGrid')).toBeVisible();
    await expect(page.locator('#byModelWrap')).toBeHidden();
    await heads.nth(2).click();
    await expect(page.locator('#byModelWrap')).toBeVisible();
    await page.locator('button[data-pop="byModelInfo"]').click();
    await expect(page.locator('#byModelInfo')).toContainText('asked for medium or high reasoning');
  });
});

// Spec 009 T026 (FR-004, FR-006, FR-025, FR-027): the sweep. WRITTEN AND SYNTAX-CHECKED, NOT YET RUN IN PLAYWRIGHT: the heavy-run line
// was full. The same readers were run by hand in a real browser (docs/ui/2026-12-26-dashboard-calm-screens.md).
test.describe('the sweep (spec 009 T026)', () => {
  const LONG_SENTENCE = 'This sentence is planted by the test and it goes on and on and on, so that it is clearly longer than one hundred and sixty characters in a row, which no block of the page may be.';

  test('the reader of long texts finds a planted sentence in a block, in a table cell and in a note row; the same text in a panel is allowed', async ({ dash, page }) => {
    await dash.open('reports');
    await page.evaluate((t) => {
      const root = document.querySelector('#tab-reports');
      const d = document.createElement('div'); d.className = 'panel'; d.id = 'plant-block'; d.textContent = t; root.appendChild(d);
      const tb = document.createElement('table'); tb.innerHTML = `<tbody><tr><td id="plant-cell">${t}</td></tr><tr class="rownote"><td id="plant-note" colspan="7">${t}</td></tr></tbody>`;
      root.appendChild(tb);
      const pop = document.createElement('div'); pop.className = 'info-pop'; pop.id = 'plant-pop'; pop.textContent = t; root.appendChild(pop);
    }, LONG_SENTENCE);
    const r = await page.evaluate(readTexts, { root: '#tab-reports', words: WORDS, free: [], long: true });
    expect(r.looked, 'the reader looked at almost nothing').toBeGreaterThanOrEqual(20);
    expect(r.long.filter((x) => x.startsWith(`${LONG_SENTENCE.length}:`)), 'the planted text: block, cell and note row, and not the panel').toHaveLength(3);
  });

  for (const [w, h] of [[1440, 900], [940, 900], [390, 844], [320, 640]]) {
    test(`at ${w} px no visible text is over 160 characters outside an opened panel, with every section open (at least 200 texts read)`, async ({ dash, page, pageErrors }) => {
      await page.setViewportSize({ width: w, height: h });
      let read = 0;
      for (const tab of TABS) {
        await dash.open(tab);
        await openEverything(page, tab);
        const r = await page.evaluate(readTexts, { root: `#tab-${tab}`, words: WORDS, free: FREE_PLACES.map((f) => f[0]), long: true });
        read += r.texts;
        expect(r.long, `#${tab}: visible texts over 160 characters`).toEqual([]);
      }
      expect(read, 'texts read').toBeGreaterThanOrEqual(200);
      expectClean(pageErrors, 'the sweep logged problems');
    });
  }

  test('no row has more than two text buttons outside the named choice groups; the reader finds a planted third button', async ({ dash, page }) => {
    let looked = 0;
    for (const tab of TABS) {
      await dash.open(tab);
      await openEverything(page, tab);
      const r = await page.evaluate(crowdedRows, { root: `#tab-${tab}`, choices: CHOICE_GROUPS });
      looked += r.looked;
      expect(r.rows, `#${tab}: rows with more than two text buttons`).toEqual([]);
    }
    expect(looked, 'buttons looked at').toBeGreaterThanOrEqual(10);
    await dash.open('logs');
    await page.evaluate(() => { const d = document.createElement('div'); d.id = 'plant-row'; d.innerHTML = '<button>One</button><button>Two</button><button>Three</button>'; document.querySelector('#tab-logs').appendChild(d); });
    const planted = await page.evaluate(crowdedRows, { root: '#tab-logs', choices: CHOICE_GROUPS });
    expect(planted.rows.some((x) => x.startsWith('plant-row')), 'the planted row').toBe(true);
  });

  test('the Logs search says "model or chat" and still finds a word of the raw reason on the server', async ({ dash, page, request, token }) => {
    await dash.open('logs');
    await expect(page.locator('#fQ')).toHaveAttribute('placeholder', 'model or chat');
    const j = await (await request.get(`/api/v1/logs?limit=200&token=${token}`)).json();
    const row = (j.rows || []).find((x) => typeof x.reason === 'string' && /[A-Za-z]{6,}/.test(x.reason));
    expect(row, 'the seeded store has a row with a raw reason').toBeTruthy();
    const word = /[A-Za-z]{6,}/.exec(row.reason)[0];
    const hit = page.waitForResponse((r) => /\/api\/v1\/logs\?/.test(r.url()) && r.url().includes('q=' + encodeURIComponent(word)));
    await page.locator('#fQ').fill(word);
    await page.locator('#fQ').press('Enter');
    const body = await (await hit).json();
    expect((body.rows || []).length, `the search for "${word}" finds the row by its raw reason`).toBeGreaterThan(0);
  });
});

// Follow-ups of part 5.
test.describe('tab row and panels (spec 009 T026 follow-ups)', () => {
  for (const [w, h] of [[390, 844], [320, 640]]) {
    test(`at ${w} px the open tab is inside the tab row on load and after every switch, and the page does not move`, async ({ dash, page }) => {
      await page.setViewportSize({ width: w, height: h });
      for (const tab of ['features', 'logs', 'monitor', 'reports', 'dashboard', 'features']) {
        await dash.open(tab);
        const m = await page.evaluate(() => {
          const n = document.getElementById('tabNav'), a = n.querySelector('a.active'), r = a.getBoundingClientRect(), q = n.getBoundingClientRect();
          return { inside: r.left >= q.left - 1 && r.right <= q.right + 1, scrolls: n.scrollWidth > n.clientWidth, y: window.scrollY };
        });
        // The row either fits (it does at 390 px since round 3) or scrolls; what matters is that the open tab is in it.
        expect(m.scrolls || w >= 360, 'a 320 px row that does not scroll has cut its tabs').toBe(true);
        expect(m.inside, `the ${tab} tab is cut off`).toBe(true);
        expect(m.y, 'the page did not move').toBe(0);
      }
    });
  }

  test('"What the figures above cover" has no icon while its panel has nothing to say', async ({ page, request, token }) => {
    // The page draws what the gateway pushes over /ws; it asks /metrics itself only after four failed connects. A stand-in socket that
    // pushes nothing left the page "waiting for the gateway" for good, so this one pushes the real figures without `counts.unpriced`.
    const metrics = await (await request.get(`/metrics?token=${token}`)).json();
    expect(metrics.counts, 'the real /metrics answer has counts').toBeTruthy();
    delete metrics.counts.unpriced;
    await page.routeWebSocket(/\/ws/, (ws) => { ws.send(JSON.stringify(metrics)); });
    await page.goto(`/dashboard?token=${token}#dashboard`);
    await expect(page.locator('#basisText')).not.toHaveText('Basis unknown. Waiting for the gateway.');
    await expect(page.locator('button[data-pop="unpricedInfo"]'), 'no icon over an empty panel').toBeHidden();
    await expect(page.locator('#unpricedInfo')).toBeHidden();
  });
});
