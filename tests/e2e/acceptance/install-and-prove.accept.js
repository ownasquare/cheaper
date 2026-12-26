'use strict';
// "How do I know Cheaper actually works?" -- answered end to end, from a packed tarball.
//
// global-setup.js installed the CLI from `npm pack` into a throwaway HOME, started the
// gateway against a RECORDING upstream (never the real API), sent a known mix of calls
// through it, and ran `cheaper dashboard --once` with `open` shimmed. This file checks:
//
//   1. the tarball ships what a user needs (bin, gateway, dashboard, catalog);
//   2. routing really happened -- the upstream received a cheaper model for some calls
//      and the requested one for others;
//   3. the gateway's spend / counterfactual / savings equal values computed HERE from
//      model_prices.json and the upstream's own record of what it served and billed;
//   4. `cheaper peek --tagline --session <id>` prints that same saving, exactly;
//   5. the URL the product opened renders those same figures, in light and dark, at
//      desktop and mobile widths, with no 401 anywhere on the page;
//   6. the bare localhost link opens with no token (owner decision 2026-12-15), while
//      another origin or a rebinding Host is still refused.
//
// Expected values never come from the product. The only inputs are the catalog file, the
// upstream log (what Cheaper actually sent and what it was billed), and the token counts
// this test chose.

const fs = require('fs');
const path = require('path');
const http = require('http');
const { execFileSync } = require('child_process');
const { test, expect } = require('@playwright/test');
const { STATE_FILE, REPO } = require('./global-setup');

const state = JSON.parse(fs.readFileSync(STATE_FILE, 'utf8'));
const CATALOG = JSON.parse(fs.readFileSync(
  path.join(REPO, 'cli', 'assets', 'gateway', 'app', 'model_prices.json'), 'utf8'));
const SHOTS = process.env.CHEAPER_ACCEPT_SHOTS
  || path.join(path.dirname(state.root), 'cheaper-accept-shots');

// CHEAPER_ACCEPT_MUTATE=1 shifts the EXPECTED saving by one cent. Used once, by hand, to
// prove the comparisons below can fail: with it set, the figure assertions must go red.
const MUTATE = process.env.CHEAPER_ACCEPT_MUTATE === '1' ? 0.01 : 0;

// ---- hand pricing, from the catalog file only --------------------------------------
function rateFor(id) {
  const hits = CATALOG.models.filter((m) => m.id === id);
  if (hits.length !== 1) throw new Error(`catalog has ${hits.length} entries for ${id}; this test prices exactly one`);
  const e = hits[0];
  // A dated promo window makes the price depend on the call's day. This test does not
  // model that; it refuses rather than computing a figure it cannot stand behind.
  if (e.window) throw new Error(`${id} carries a dated price window; extend the test before trusting it`);
  if (e.longContext) {
    for (const c of state.calls) {
      if (c.in > e.longContext.over) throw new Error(`${id}: call input exceeds longContext.over`);
    }
  }
  return e;
}
function cost(id, inTok, outTok) {
  const r = rateFor(id);
  return (inTok * r.in + outTok * r.out) / 1e6;
}
function money(v) {
  const neg = v < 0;
  return (neg ? '-' : '') + '$' + Math.abs(v).toLocaleString('en-US',
    { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

const upstream = fs.readFileSync(state.sandbox.upstreamLog, 'utf8')
  .split('\n').filter(Boolean).map((l) => JSON.parse(l));
const served = upstream.filter((r) => r.marker);

// Calls were sent one at a time, so the upstream saw them in send order.
const rows = state.calls.map((c, i) => {
  const u = served[i] || {};
  const spent = cost(u.received_model, u.usage.input_tokens, u.usage.output_tokens);
  const base = cost(c.requested, u.usage.input_tokens, u.usage.output_tokens);
  return { ...c, served: u.received_model, usage: u.usage, session: u.session, spent, base, saved: base - spent };
});
const EXPECT = {
  spent: rows.reduce((a, r) => a + r.spent, 0),
  counterfactual: rows.reduce((a, r) => a + r.base, 0),
};
EXPECT.saved = EXPECT.counterfactual - EXPECT.spent + MUTATE;

function token() {
  return fs.readFileSync(path.join(state.sandbox.home, '.cheaper', 'dash.token'), 'utf8').trim();
}
function getJson(p) {
  return new Promise((resolve, reject) => {
    http.get({ host: '127.0.0.1', port: state.gwPort, path: p, headers: { 'x-cheaper-token': token() } },
      (res) => {
        let d = '';
        res.on('data', (x) => { d += x; });
        res.on('end', () => { try { resolve({ status: res.statusCode, body: JSON.parse(d) }); } catch (e) { reject(e); } });
      }).on('error', reject);
  });
}
function cheaper(args) {
  return execFileSync(state.cheaperBin, args, { env: state.env, encoding: 'utf8', timeout: 60000 });
}
const stripAnsi = (s) => s.replace(/\x1b\[[0-9;]*m/g, '');
const openedUrl = () => {
  const lines = fs.readFileSync(state.sandbox.opened, 'utf8').split('\n').filter(Boolean);
  return lines[lines.length - 1];
};

// The data checks do not depend on viewport or theme; run them in one project only, so a
// failure is reported once instead of four times.
const DATA_PROJECT = 'desktop-light';

test.describe('install and data', () => {
  test.beforeEach(({}, info) => { test.skip(info.project.name !== DATA_PROJECT, 'data checks run once'); });

  test('the packed tarball ships the CLI, the gateway and the dashboard', () => {
    for (const f of ['bin/cheaper.js', 'assets/gateway/app/app.py', 'assets/gateway/app/auth.py',
      'assets/gateway/app/dashboard.html', 'assets/gateway/app/model_prices.json',
      'assets/gateway/requirements.txt']) {
      expect(state.packFiles, `tarball is missing ${f}`).toContain(f);
    }
    // Nothing test-only or secret rides along.
    expect(state.packFiles.filter((f) => /(^|\/)(test|tests)\/|\.env$|\.db$|dash\.token/.test(f))).toEqual([]);
    const installed = fs.readFileSync(path.join(state.sandbox.home, '.cheaper', 'gateway', 'app', 'model_prices.json'), 'utf8');
    const repo = fs.readFileSync(path.join(REPO, 'cli', 'assets', 'gateway', 'app', 'model_prices.json'), 'utf8');
    expect(installed === repo, 'installed catalog differs from the repo catalog').toBe(true);
    expect(stripAnsi(cheaper(['--help']))).toContain('dashboard');
  });

  test('every call went to the recording upstream, and routing changed some of them', () => {
    expect(state.health.upstream).toBe(state.upstreamUrl);
    expect(state.responses).toEqual(state.calls.map(() => 200));
    expect(upstream.filter((r) => r.unexpected)).toEqual([]);
    // The only other thing the upstream may see is the front door's own `GET /api/hello` handshake.
    const handshakes = upstream.filter((r) => r.handshake);
    // Observed on 2026-12-26: exactly two (the direct probe and the one that goes through the gateway),
    // the same count cli/test/front_door.test.js pins. More than that means something started probing.
    expect(handshakes.length, 'front-door handshakes seen by the upstream').toBeLessThanOrEqual(2);
    test.info().annotations.push({ type: 'handshake', description: `${handshakes.length} GET /api/hello from the front door` });
    expect(served.length).toBe(state.calls.length);
    for (const r of rows) {
      expect(r.served, 'upstream recorded no model').toBeTruthy();
      // `x-session-id` is Cheaper's own header: the gateway reads it and does NOT forward it to the
      // provider (app.py `_FWD_EXACT`, "Deliberately absent"). That the gateway did attribute these calls
      // to the session is proved by the `/metrics?session=` and `peek --session` checks below.
      expect(r.session, 'x-session-id must not reach the provider').toBeNull();
    }
    // Name every call in the message: a failure here is only readable if it says what was served.
    const pairs = rows.map((r) => `${r.requested} -> ${r.served} (${r.prompt.slice(0, 28)})`).join(' | ');
    const tierOf = (id) => {
      const hits = CATALOG.models.filter((m) => m.id === id);
      if (hits.length !== 1) throw new Error(`catalog has ${hits.length} entries for ${id}; cannot tell its tier`);
      return hits[0].tier;
    };
    const changed = rows.filter((r) => r.served !== r.requested);
    // "Kept" is judged by TIER, not by model id: since the catalog gained the 5.5 versions the router may
    // serve the current in-tier model (claude-opus-5 -> claude-opus-5-5, observed 2026-12-26), which is a
    // different id on the same tier and never dearer.
    const sameTier = rows.filter((r) => tierOf(r.served) === tierOf(r.requested));
    expect(changed.length, `no call was routed to a different model: ${pairs}`).toBeGreaterThan(0);
    expect(sameTier.length, `every call moved to a cheaper tier; hard work should stay: ${pairs}`).toBeGreaterThan(0);
    // The home page's two promises, checked per call: hard work is never dropped a tier, and no call is
    // served by a model that costs more than the one asked for.
    const hardRows = rows.filter((r) => r.hard);
    expect(hardRows.length, 'the mix has no hard calls to check').toBeGreaterThan(0);
    for (const r of hardRows) {
      expect(tierOf(r.served), `hard call lost its tier: ${pairs}`).toBe(tierOf(r.requested));
    }
    for (const r of rows) {
      expect(r.saved, `served ${r.served} costs more than the requested ${r.requested}`).toBeGreaterThanOrEqual(-1e-9);
    }
    test.info().annotations.push({ type: 'routing', description: rows.map((r) => `${r.requested} -> ${r.served}`).join('; ') });
  });

  test('gateway spend, counterfactual and savings equal the hand-computed catalog values', async () => {
    for (const p of ['/metrics', `/metrics?session=${encodeURIComponent(state.session)}`]) {
      const { status, body } = await getJson(p);
      expect(status).toBe(200);
      const d = body.dollars || {};
      expect(body.counts.priced, `${p}: priced rows`).toBe(state.calls.length);
      expect(body.counts.unpriced_total, `${p}: unpriced rows`).toBe(0);
      expect(d.spent, `${p}: dollars.spent`).toBeCloseTo(EXPECT.spent, 9);
      expect(d.saved, `${p}: dollars.saved`).toBeCloseTo(EXPECT.saved, 9);
      expect(d.spent + d.saved, `${p}: counterfactual`).toBeCloseTo(EXPECT.counterfactual, 9);
    }
    test.info().annotations.push({ type: 'expected', description:
      `spent ${EXPECT.spent} counterfactual ${EXPECT.counterfactual} saved ${EXPECT.saved}` });
  });

  test('`cheaper peek --tagline` prints the same saving, unhedged', () => {
    const out = JSON.parse(cheaper(['peek', '--tagline', '--session', state.session, '--json']));
    const line = stripAnsi(out.line || '');
    expect(line, 'tagline line').toContain(money(EXPECT.saved));
    expect(line, 'gateway-measured figures carry no "about" qualifier').not.toMatch(/about \$/);
    const text = stripAnsi(cheaper(['peek', '--tagline', '--session', state.session]));
    expect(text).toContain(money(EXPECT.saved));
  });
});

test.describe('the dashboard the product opens', () => {
  test('`cheaper dashboard` opens the dashboard and the page shows the same figures', async ({ page }, info) => {
    const url = openedUrl();
    expect(url, 'cheaper dashboard opened nothing').toBeTruthy();
    // Local use needs no token, so the product opens the bare URL: no secret in history.
    expect(url).toBe(`http://localhost:${state.gwPort}/dashboard#dashboard`);

    const unauthorized = [];
    const pageErrors = [];
    page.on('response', (r) => { if (r.status() === 401) unauthorized.push(new URL(r.url()).pathname); });
    page.on('pageerror', (e) => pageErrors.push(String(e)));

    const resp = await page.goto(url);
    expect(resp.status()).toBe(200);
    // The page lifts the token out of its own address bar.
    await expect.poll(() => page.url()).not.toContain('token=');

    const cards = page.locator('#statCards');
    const card = (label) => cards.locator('.card', { has: page.locator('.label', { hasText: new RegExp(`^${label}$`) }) }).locator('.value');
    await expect(card('Saved')).toHaveText(money(EXPECT.saved));
    await expect(card('Spent')).toHaveText(money(EXPECT.spent));
    await expect(card('Total routed')).toHaveText(String(state.calls.length));
    await expect(page.locator('#authWall')).toBeHidden();

    fs.mkdirSync(SHOTS, { recursive: true });
    await page.screenshot({ path: path.join(SHOTS, `${info.project.name}-dashboard.png`), fullPage: true });

    await page.locator('#tabNav a[data-tab="logs"]').click();
    await expect(page.locator('#logsBody tr')).toHaveCount(state.calls.length);
    await page.screenshot({ path: path.join(SHOTS, `${info.project.name}-logs.png`), fullPage: true });

    await page.locator('#tabNav a[data-tab="reports"]').click();
    await expect(page.locator('#tab-reports')).toBeVisible();
    await expect(page.locator('#ladderBody tr').first()).toBeVisible();
    await page.screenshot({ path: path.join(SHOTS, `${info.project.name}-reports.png`), fullPage: true });

    await page.locator('#tabNav a[data-tab="monitor"]').click();
    await expect(page.locator('#recentBody tr')).toHaveCount(state.calls.length);
    await page.screenshot({ path: path.join(SHOTS, `${info.project.name}-monitor.png`), fullPage: true });

    expect(unauthorized, 'requests the page made that were refused').toEqual([]);
    expect(pageErrors).toEqual([]);
  });

  test('the bare localhost link works with no token, and foreign origins and hosts are refused', async ({ page }, info) => {
    test.skip(info.project.name !== DATA_PROJECT, 'auth checks run once');
    const bare = `http://localhost:${state.gwPort}/dashboard`;
    // The "See logs" link the tagline prints, opened in a browser that never saw a token.
    const unauthorized = [];
    page.on('response', (r) => { if (r.status() === 401) unauthorized.push(new URL(r.url()).pathname); });
    const r = await page.goto(bare);
    expect(r.status()).toBe(200);
    const card = (label) => page.locator('#statCards .card', { has: page.locator('.label', { hasText: new RegExp(`^${label}$`) }) }).locator('.value');
    await expect(card('Saved')).toHaveText(money(EXPECT.saved));
    await expect(page.locator('#authWall')).toBeHidden();
    await page.reload();
    await expect(card('Saved')).toHaveText(money(EXPECT.saved));
    // A local load must not plant the token in a cookie (cookies ignore the port).
    const cookies = await page.context().cookies();
    expect(cookies.filter((c) => c.name === 'cheaper_token')).toEqual([]);
    expect(unauthorized).toEqual([]);
    await page.screenshot({ path: path.join(SHOTS, `${info.project.name}-bare-link.png`), fullPage: true });

    // Another site in the same browser: a page on another localhost port, or a
    // DNS-rebinding name, must not be able to read the API.
    const api = (p, headers) => page.request.get(`http://localhost:${state.gwPort}${p}`, { headers });
    for (const origin of ['http://localhost:3000', 'http://evil.example', 'null']) {
      expect((await api('/metrics', { origin })).status(), `origin ${origin}`).toBe(401);
    }
    const rebind = await api('/metrics', { host: `evil.example:${state.gwPort}` });
    expect([400, 401], 'a rebinding Host header').toContain(rebind.status());
    expect((await api('/metrics', { origin: `http://localhost:${state.gwPort}` })).status()).toBe(200);
    // A request relayed by a proxy on this machine is not local: uvicorn rewrites the peer
    // from X-Forwarded-For when the hop is loopback, so the real client's address decides.
    expect((await api('/metrics', { 'x-forwarded-for': '203.0.113.9' })).status(),
      'a proxied (non-loopback) client').toBe(401);
  });
});
