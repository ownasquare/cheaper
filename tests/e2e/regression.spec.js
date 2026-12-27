'use strict';
// REGRESSION — one test per defect this workstream fixed.
//
// Each of these shipped at least once. Each looked completely normal on screen. The
// point of pinning them here is that the next person to "simplify" one of these paths
// has to argue with a named failure rather than with a comment.

const { test, expect } = require('./fixtures');

test.describe('the timezone frame', () => {
  // The defect: pricing resolved on the UTC date while the calendar bucketed on LOCAL
  // midnight, so one row could be priced in one month and reported in another -- a live
  // +/-50% error on 1M-in/1M-out. It needs a model whose rates are date-scoped (`window`).
  //
  // WHICH model is NOT hardcoded any more. These two cases used to assert claude-sonnet-5's
  // launch promo ($2/$10 through 2026-08-31, standard $3/$15, so "$18.00"). The catalog
  // later recorded that rate as PERMANENT and dropped the window (db7be20), and the START
  // case went red demanding a $18.00 standard price that no longer exists. The seeder now
  // picks the fixtures from model_prices.json (tests/e2e/seed.js windowFixtures) and writes
  // the expected dollars into seed.json, so this spec asserts the SAME numbers the seeder
  // chose and cannot disagree with the catalog about them.
  //
  // Both window edges are asserted, because they fail in OPPOSITE directions.

  async function row(request, token, session) {
    const rows = (await (await request.get('/api/v1/logs?limit=1000',
      { headers: { 'x-cheaper-token': token } })).json()).rows || [];
    return rows.find((x) => x.session === session);
  }

  test('the window START: a local call the evening BEFORE a window opens is priced at the '
     + 'STANDARD rate, not the window rate the UTC date would have given it',
    async ({ request, token, seed }) => {
      const f = seed.tz && seed.tz.start;
      test.skip(!f, 'no catalog model carries a date window with a past start edge, so '
        + 'there is nothing to straddle (the END case below covers the other edge)');
      // A window whose rates equal the standard ones cannot tell the two frames apart.
      expect(f.expectedUsd, 'the fixture cannot distinguish the frames').not.toBe(f.wrongFrameUsd);
      const r = await row(request, token, f.session);
      expect(r, `the window-start fixture (${f.model}) must be present`).toBeTruthy();
      // Local evening is UTC the next morning -- the first day of the window.
      expect(r.pday, 'pday must be the LOCAL day, not the UTC one').toBe(f.pday);
      // 1M in + 1M out at the STANDARD rates. A UTC-framed implementation reads the day the
      // window opens and applies the window rate instead -- an UNDER-statement of spend and
      // a corresponding over-statement of the saving.
      expect(Math.abs(r.actual_usd - f.expectedUsd),
        `${f.model} priced at ${r.actual_usd}, expected the standard ${f.expectedUsd} `
        + `(the UTC frame would give ${f.wrongFrameUsd})`).toBeLessThan(1e-6);
    });

  test('the window END: a local call on the last day of a window keeps the window rate '
     + 'and buckets into that day', async ({ request, token, seed }) => {
      const f = seed.tz && seed.tz.end;
      // An edge in the FUTURE is correctly quarantined by the skew guard, so the seeder
      // only picks a window that has already closed; seeding it early would test the
      // quarantine, not the pricing. The START case covers the same one-time-frame rule
      // from the other side.
      test.skip(!f, 'no catalog model carries a date window whose end edge has already '
        + 'passed, so there is nothing to straddle (the START case covers the other edge)');
      expect(f.expectedUsd, 'the fixture cannot distinguish the frames').not.toBe(f.wrongFrameUsd);
      const r = await row(request, token, f.session);
      expect(r, `the window-end fixture (${f.model}) must be present`).toBeTruthy();
      expect(r.pday).toBe(f.pday);
      // 1M in + 1M out at the WINDOW rate; the UTC date has already left the window.
      expect(Math.abs(r.actual_usd - f.expectedUsd),
        `${f.model} priced at ${r.actual_usd}, expected the window ${f.expectedUsd} `
        + `(the UTC frame would give ${f.wrongFrameUsd})`).toBeLessThan(1e-6);
    });
});

test.describe('never a silent zero', () => {
  test('an unpriceable model never contributes and never renders $0.00',
    async ({ request, token }) => {
      const rows = (await (await request.get('/api/v1/logs?limit=1000',
        { headers: { 'x-cheaper-token': token } })).json()).rows || [];
      const un = rows.find((x) => x.session === 'sess-unpriced');
      expect(un, 'the unpriceable fixture must be present').toBeTruthy();
      expect(un.actual_usd).toBeNull();
      expect(un.delta_usd).toBeNull();
      expect(un.unpriced_reason).toBeTruthy();
    });

  test('a 429 is recorded but never priced', async ({ request, token }) => {
    const rows = (await (await request.get('/api/v1/logs?limit=1000',
      { headers: { 'x-cheaper-token': token } })).json()).rows || [];
    const retry = rows.find((x) => x.session === 'sess-429');
    expect(retry, 'the retry fixture must be present').toBeTruthy();
    expect(retry.delta_usd, 'a six-retry storm must not book six savings').toBeNull();
    expect(retry.unpriced_reason).toBe('non_2xx');
  });
});

test.describe('the sign survives', () => {
  test('a routed call that cost MORE renders as a negative, in red', async ({ dash, request, token }) => {
    const rows = (await (await request.get('/api/v1/logs?limit=1000',
      { headers: { 'x-cheaper-token': token } })).json()).rows || [];
    const neg = rows.find((x) => x.session === 'sess-week-neg');
    expect(neg, 'the anti-saving fixture must be present').toBeTruthy();
    // No max(0, …) anywhere: the same `> 0` guard concealed the honest number in three
    // separate prior incidents.
    expect(neg.delta_usd).toBeLessThan(0);

    const page = await dash.open('logs');
    await expect(page.locator('#logsBody tr').first()).toBeVisible();
    const hasNeg = await page.locator('#logsBody td.money-neg').count();
    expect(hasNeg, 'a negative delta must be visibly negative in the register')
      .toBeGreaterThan(0);
  });
});

test.describe('measured vs estimated', () => {
  test('the two bases are both present and are never combined into one cell',
    async ({ dash }) => {
      const page = await dash.open('logs');
      await expect(page.locator('#logsBody tr').first()).toBeVisible();
      const pills = await page.$$eval('#logsBody .basis-pill', (ps) => ps.map((p) => p.textContent.trim()));
      expect(new Set(pills).size, 'the fixture must exercise BOTH bases').toBeGreaterThan(1);
      expect(pills.every((p) => p === 'measured' || p === 'estimated' || p === 'unknown')).toBe(true);
    });

  test('legacy chat-grain rows are a THIRD state, excluded from every period',
    async ({ dash }) => {
      const page = await dash.open('reports');
      await expect(page.locator('#ladderBody tr').first()).toBeVisible();
      const legacy = page.locator('#ladderBody tr.legacy');
      await expect(legacy).toBeVisible();
      // Spec 009 FR-014: one sentence is visible; the rest of what was said stands behind the icon, so it is pressed first and
      // then asked for visibility (a text read of a hidden panel passes whether or not anybody can see it).
      await expect(legacy.locator('td[colspan]')).toContainText('kept apart from every period and total');
      await expect(legacy.locator('.info-pop')).toBeHidden();
      await legacy.locator('.info-btn').click();
      await expect(legacy.locator('.info-pop')).toBeVisible();
      const txt = await legacy.innerText();
      // Their timestamps are known-wrong, so putting them in a day would make the fix
      // look done while history stayed wrong.
      expect(txt).toMatch(/frozen/i);
      expect(txt).toMatch(/excluded from every period/i);
      expect(txt).toMatch(/never added to either basis/i);
    });
});

test.describe('freshness', () => {
  test('/healthz.code_sha equals the hash the CLI computes over the same files',
    async ({ request, seed }) => {
      const fs = require('fs');
      const { spawnSync } = require('child_process');
      const path = require('path');
      const j = await (await request.get('/healthz')).json();
      const cliPath = path.resolve(__dirname, '..', '..', 'cli', 'src', 'freshness.js');
      const gwPath = path.resolve(__dirname, '..', '..', 'cli', 'assets', 'gateway');
      const r = spawnSync(process.execPath, ['-e',
        `process.stdout.write(String(require(${JSON.stringify(cliPath)}).gatewayCodeHash(${JSON.stringify(gwPath)})))`],
        { encoding: 'utf8' });
      expect(r.status).toBe(0);

      // TWO different things make this fail, and they need different responses, so name
      // the one that actually happened instead of printing two opaque digests.
      //
      //   (a) the hashers drifted — _code_sha() in app.py and gatewayCodeHash() in
      //       freshness.js stopped covering the same file set, extensions or order.
      //       A real, permanent defect: `cheaper status` and the self-heal on `gateway
      //       start` then ALWAYS report drift, which is worse than no check at all
      //       because people learn to ignore it.
      //   (b) a gateway/app file was edited AFTER this run's uvicorn imported it.
      //       CODE_SHA is a module-level constant frozen at import (app.py), which is
      //       the whole point — it fingerprints what the process is RUNNING, not what
      //       is on disk. So the gateway is genuinely stale and the check is correct;
      //       the suite just needs restarting. This is routine when something else is
      //       editing the repo while the suite runs, and it cost real time to diagnose
      //       from a bare digest mismatch: it failed in all five projects at once,
      //       which reads exactly like (a).
      //
      // seed.now is stamped when playwright.config.js seeded the sandbox, immediately
      // before uvicorn was launched — so an app file newer than it was edited mid-run.
      const touched = fs.readdirSync(path.join(gwPath, 'app'))
        .filter((f) => /\.(py|json|html)$/.test(f))
        .filter((f) => {
          try { return fs.statSync(path.join(gwPath, 'app', f)).mtimeMs > seed.now; }
          catch { return false; }
        });
      const why = touched.length
        ? `these gateway/app files were edited AFTER this run's uvicorn imported them, ` +
          `so the process is legitimately stale — restart the suite: ${touched.join(', ')}`
        : `no gateway/app file changed during this run, so app.py::_code_sha() and ` +
          `freshness.js::gatewayCodeHash() have drifted apart (file set / extensions / ` +
          `order) — a permanent false alarm in \`cheaper status\` until they match again`;
      expect(j.code_sha, why).toBe(r.stdout.trim());
    });
});

test.describe('empty and error states', () => {
  test('a filter that matches nothing explains itself instead of rendering blank',
    async ({ dash, page }) => {
      await dash.open('logs');
      await expect(page.locator('#logsBody tr').first()).toBeVisible();
      await page.fill('#fFrom', '2019-01-01');
      await page.fill('#fTo', '2019-01-02');
      await page.click('#fApply');
      // `networkidle` can resolve before the filtered fetch even starts, so poll on the
      // OUTCOME rather than on a network heuristic.
      await expect.poll(async () => page.locator('#logsBody tr').count(),
        { timeout: 10000 }).toBe(1);
      const body = await page.locator('#logsBody').innerText();
      // A blank register reads as "you saved nothing". It must say what would put rows
      // there instead.
      expect(body).toMatch(/No events in this range/i);
      expect(body).toMatch(/ANTHROPIC_BASE_URL/);
      expect(body).toMatch(/cheaper import/);
    });
});
