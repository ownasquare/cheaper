'use strict';
// PERFORMANCE — budgets, not vibes.
//
// The dashboard is a local, zero-dependency page reading a local store, so the budgets
// are deliberately tight: anything slower than these numbers means something is being
// re-scanned, re-parsed or re-rendered that should not be.

const { test, expect } = require('./fixtures');

const BUDGET = {
  domContentLoaded: 1500,   // ms — no bundler, no framework, one inline script
  load: 3000,
  api: 1200,                // a partitioned read answers period queries in ~10 ms
  tabSwitch: 1200,
  transferKB: 400,          // the whole page, uncompressed
};

test.describe('page load', () => {
  test('the dashboard meets its load budget', async ({ dash, page }, testInfo) => {
    test.skip(testInfo.project.name !== 'desktop-dark', 'measure once, on one profile');
    await dash.open('dashboard');
    const t = await page.evaluate(() => {
      const n = performance.getEntriesByType('navigation')[0];
      return { dcl: n.domContentLoadedEventEnd - n.startTime,
               load: n.loadEventEnd - n.startTime,
               decoded: n.decodedBodySize || 0 };
    });
    expect(t.dcl, 'DOMContentLoaded').toBeLessThan(BUDGET.domContentLoaded);
    expect(t.load, 'load').toBeLessThan(BUDGET.load);
    // This number was being READ and then thrown away — measured, never asserted, which
    // is a budget in name only. `decodedBodySize`, not `transferSize`: transferSize is 0
    // for a memory-cache hit, so a budget built on it silently passes for free on exactly
    // the runs where nothing was downloaded. decodedBodySize is the real payload the
    // browser parsed, always populated same-origin, and it is the same budget the served
    // -bytes test below applies — asserted here against what the BROWSER actually got,
    // which is the number that would move if a subresource or an inlined library appeared.
    expect(t.decoded, 'the browser reported no navigation payload at all').toBeGreaterThan(0);
    expect(t.decoded / 1024, 'decoded navigation payload in KB').toBeLessThan(BUDGET.transferKB);
  });

  test('the served page stays small enough to have no dependencies', async ({ request, token }) => {
    const r = await request.get(`/dashboard?token=${token}`);
    const bytes = (await r.body()).length;
    // `dependencies: {}` is a deliberate property of this product. A page that grew
    // past this budget would mean a library got vendored in.
    expect(bytes / 1024, 'dashboard.html size in KB').toBeLessThan(BUDGET.transferKB);
  });

  test('there are no layout shifts after first paint', async ({ dash, page }, testInfo) => {
    test.skip(testInfo.project.name !== 'desktop-dark', 'measure once, on one profile');
    await dash.open('dashboard');
    const cls = await page.evaluate(() => new Promise((res) => {
      let total = 0;
      const po = new PerformanceObserver((list) => {
        for (const e of list.getEntries()) if (!e.hadRecentInput) total += e.value;
      });
      po.observe({ type: 'layout-shift', buffered: true });
      setTimeout(() => { po.disconnect(); res(total); }, 2500);
    }));
    // The live feed replaces table bodies on every tick; a CLS above 0.1 means the
    // panels are resizing under the reader's cursor.
    expect(cls, 'cumulative layout shift').toBeLessThan(0.1);
  });

  // THE FONT-DEPENDENT HALF OF THE SAME BUDGET. The test above can pass on a Mac while CI's
  // Linux browser fails: the page's font stack falls back to an Arial-class face there, text
  // wraps further, and anything reserved to a fixed height can come up short. A budget that only
  // holds in the author's font is not a budget, so this forces the wider face on any machine.
  // Arial and Liberation Sans (CI's fallback) are metric-compatible.
  //
  // THE FONT IS PUT IN THE HTML BEFORE IT IS PARSED, not added at DOMContentLoaded. The first
  // version of this test appended the stylesheet after first paint, and the font SWAP is itself a
  // layout shift: it added about 0.044 of CLS that no real Linux visitor ever sees (measured
  // 0.0957 that way against 0.0497 with the font present from the first byte, same page).
  // This test therefore measures the page's own shifts, not its own harness's.
  test('there are no layout shifts after first paint in a wider fallback font',
    async ({ dash, page }, testInfo) => {
      test.skip(testInfo.project.name !== 'desktop-dark', 'measure once, on one profile');
      await page.route(/\/dashboard/, async (route) => {
        const r = await route.fetch();
        const body = (await r.text()).replace('</head>',
          '<style>body,body *{font-family:Arial,"Liberation Sans",sans-serif !important}</style></head>');
        await route.fulfill({ response: r, body });
      });
      await dash.open('dashboard');
      const cls = await page.evaluate(() => new Promise((res) => {
        let total = 0;
        const po = new PerformanceObserver((list) => {
          for (const e of list.getEntries()) if (!e.hadRecentInput) total += e.value;
        });
        po.observe({ type: 'layout-shift', buffered: true });
        setTimeout(() => { po.disconnect(); res(total); }, 2500);
      }));
      expect(cls, 'cumulative layout shift in Arial').toBeLessThan(0.1);
    });
});

test.describe('API budgets', () => {
  const ENDPOINTS = ['/metrics', '/api/v1/logs?limit=100', '/api/v1/reports/periods',
                     '/api/v1/reports/breakdown?dim=served', '/api/v1/reports/trend?bucket=day'];
  for (const ep of ENDPOINTS) {
    test(`${ep} answers within budget`, async ({ request, token }, testInfo) => {
      test.skip(testInfo.project.name !== 'desktop-dark', 'measure once, on one profile');
      // Warm once: the first hit pays for module import and the SQLite open.
      await request.get(ep, { headers: { 'x-cheaper-token': token } });
      const t0 = Date.now();
      const r = await request.get(ep, { headers: { 'x-cheaper-token': token } });
      const ms = Date.now() - t0;
      expect(r.status()).toBe(200);
      expect(ms, `${ep} took ${ms}ms`).toBeLessThan(BUDGET.api);
    });
  }

  test('switching tabs stays responsive', async ({ dash, page }, testInfo) => {
    test.skip(testInfo.project.name !== 'desktop-dark', 'measure once, on one profile');
    await dash.open('dashboard');
    for (const tab of ['reports', 'logs', 'monitor']) {
      const t0 = Date.now();
      await page.click(`#tabNav a[data-tab="${tab}"]`);
      await expect(page.locator(`#tab-${tab}`)).toBeVisible();
      expect(Date.now() - t0, `switching to #${tab}`).toBeLessThan(BUDGET.tabSwitch);
    }
  });

  test('a hidden tab does not poll', async ({ dash, page }, testInfo) => {
    test.skip(testInfo.project.name !== 'desktop-dark', 'measure once, on one profile');
    const p = await dash.open('dashboard');
    const seen = [];
    p.on('request', (r) => { if (r.url().includes('/logs')) seen.push(r.url()); });
    await p.waitForTimeout(4000);
    // refreshMonitor() early-returns for a hidden tab; without that the Monitor's
    // 500-row fetch would run every ws tick on every page, forever.
    expect(seen.length, 'the Monitor polled while it was not on screen').toBe(0);
  });
});
