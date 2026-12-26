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
  // The page's own CODE: comments and indentation removed (codeOf below). This is the "no vendored library" guard, and
  // it is tight on purpose: 295 KB on 2026-12-23, so 45 KB of room, where react-dom, Chart.js or d3 each add 130 KB up.
  // It replaced a single 400 KB limit on the raw page. That one had 300 KB of room when it was written (a 100 KB page),
  // counted ~145 KB of comments as weight, and was crossed on 2026-12-21 by first-party code alone (feature evidence
  // +68 KB, the brand runtime and logo data +59 KB). docs/e2e/2026-12-23-playwright-red-after-attribution.md has the sums.
  codeKB: 340,
  // The whole page as the browser decodes it, comments included. It is served over loopback only, so speed is guarded by
  // domContentLoaded and load above; this catches a payload that balloons for any other reason. 441 KB on 2026-12-23.
  pageKB: 480,
};

// A vendored library arrives minified, so removing full-line comments and indentation removes nothing from it.
function codeOf(html) {
  return html.replace(/<!--[\s\S]*?-->/g, '')
    .replace(/^[ \t]*\/\*[\s\S]*?\*\//gm, '')
    .replace(/^[ \t]*\/\/.*$/gm, '')
    .replace(/\n\s*/g, '\n');
}

test.describe('page load', () => {
  test('the dashboard meets its load budget', async ({ dash, page }, testInfo) => {
    test.skip(testInfo.project.name !== 'desktop-dark', 'measure once, on one profile');
    await dash.open('dashboard');
    const t = await page.evaluate(() => {
      const n = performance.getEntriesByType('navigation')[0];
      return { dcl: n.domContentLoadedEventEnd - n.startTime,
               load: n.loadEventEnd - n.startTime,
               subresources: performance.getEntriesByType('resource')
                 .filter((e) => ['script', 'link', 'css'].includes(e.initiatorType)).map((e) => e.name),
               decoded: n.decodedBodySize || 0 };
    });
    expect(t.dcl, 'DOMContentLoaded').toBeLessThan(BUDGET.domContentLoaded);
    expect(t.load, 'load').toBeLessThan(BUDGET.load);
    // This number was being READ and then thrown away — measured, never asserted, which
    // is a budget in name only. `decodedBodySize`, not `transferSize`: transferSize is 0
    // for a memory-cache hit, so a budget built on it silently passes for free on exactly
    // the runs where nothing was downloaded. decodedBodySize is the real payload the
    // browser parsed, always populated same-origin — asserted here against what the
    // BROWSER actually got. An inlined library is caught by the served-code test below; a
    // library loaded beside the page is caught by the subresource list, which must be empty.
    expect(t.decoded, 'the browser reported no navigation payload at all').toBeGreaterThan(0);
    expect(t.decoded / 1024, 'decoded navigation payload in KB').toBeLessThan(BUDGET.pageKB);
    expect(t.subresources, 'the page loads no script or stylesheet of its own').toEqual([]);
  });

  test('the served page stays small enough to have no dependencies', async ({ request, token }) => {
    const r = await request.get(`/dashboard?token=${token}`);
    const html = (await r.body()).toString('utf8');
    // `dependencies: {}` is a deliberate property of this product. A page whose CODE grew
    // past this budget would mean a library got vendored in.
    const code = Buffer.byteLength(codeOf(html)) / 1024;
    expect(code, 'codeOf() removed the code as well as the comments').toBeGreaterThan(150);
    expect(code, 'dashboard code size in KB (comments and indentation removed)').toBeLessThan(BUDGET.codeKB);
    expect(html, 'an external script or stylesheet').not.toMatch(/<script[^>]*\ssrc=|<link[^>]*\shref=|@import\s/i);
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

  // Spec 009 FR-010/FR-012: the basis line is ONE line from 390 px up, in the page's own font and in Arial. Each of the six
  // texts is written into the real element in turn and its height read, so the check does not depend on which one the
  // seeded gateway happens to show. Replaces the measured reservation of the tallest text (`reserveBasisLine`, gone).
  const SIX = [
    '<b>Measured.</b> Covers calls routed by Cheaper.',
    '<b>Partly measured.</b> Some figures are estimates.',
    '<b>Not measured.</b> Routed figures are estimates.',
    '<b>Basis unknown.</b> Update and restart Cheaper.',
    '<b>No dollar figure is claimed.</b> No priced calls.',
    '<b>Basis unknown.</b> Waiting for the gateway.',
  ];
  for (const [font, css] of [["the page's own font", ''], ['Arial', 'body,body *{font-family:Arial,"Liberation Sans",sans-serif !important}']]) {
    test(`the basis line is one line at 390 px in ${font}, and does not move the page`, async ({ dash, page }, testInfo) => {
      test.skip(testInfo.project.name !== 'desktop-dark', 'measure once, on one profile');
      await page.setViewportSize({ width: 390, height: 844 });
      if (css) {
        await page.route(/\/dashboard/, async (route) => {
          const r = await route.fetch();
          const body = (await r.text()).replace('</head>', `<style>${css}</style></head>`);
          await route.fulfill({ response: r, body });
        });
      }
      await dash.open('dashboard');
      const lineHeight = await page.evaluate(() => parseFloat(getComputedStyle(document.getElementById('basisText')).lineHeight));
      expect(lineHeight, 'the instrument read a line height').toBeGreaterThan(10);
      const out = await page.evaluate((texts) => {
        const el = document.getElementById('basisText');
        const row = el.parentNode;
        const res = [];
        for (const t of texts) {
          el.innerHTML = t;
          res.push({ text: el.textContent, h: el.getBoundingClientRect().height, rowH: row.getBoundingClientRect().height });
        }
        return res;
      }, SIX);
      expect(out.length, 'all six texts were measured').toBe(6);
      const rowHeights = new Set(out.map((o) => Math.round(o.rowH)));
      for (const o of out) expect(o.h, `"${o.text}" wraps to more than one line (${o.h}px, a line is ${lineHeight}px)`).toBeLessThan(lineHeight * 1.5);
      expect(rowHeights.size, 'the six texts give the banner one and the same height, so none of them moves the page').toBe(1);
    });
  }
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
