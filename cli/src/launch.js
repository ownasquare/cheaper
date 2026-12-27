'use strict';
// `cheaper launch` / `cheaper init` — ensure the gateway is up, refresh the local
// peek report so the dashboard's /peek panel has fresh data, open the dashboard in
// the default browser, and (unless --once) keep the process alive to keep
// refreshing peek every 2 minutes while the user watches the live monitor.

const fs = require('fs');
const path = require('path');
const http = require('http');
const { spawn } = require('child_process');
const P = require('./paths');
const { c } = require('./util');
const gateway = require('./gateway');
const plain = require('./plain_reasons');
const { withToken } = require('./token');
const persist = require('./peek/persist');

// The tabs a CLI verb may deep-link to. The name goes into a URL fragment, so an unknown one
// is dropped (the dashboard opens on its default tab) rather than passed through.
const TABS = ['dashboard', 'reports', 'logs', 'monitor', 'features'];
function tabFor(tab) { return TABS.includes(tab) ? tab : ''; }

const HEALTH_TIMEOUT_MS = 15000;
const HEALTH_POLL_MS = 500;
const PEEK_REFRESH_MS = 120000;

// WHICH PORT — resolved at CALL TIME, never at module load.
//
// This file used to destructure `gateway.PORT`, a constant computed from the environment
// the moment the module was first required. So `cheaper launch` health-checked, opened and
// PRINTED http://localhost:8787 for a gateway that `cheaper gateway start --port 9000` (or
// an autostart entry moved off a busy 8787) had put somewhere else: it declared a perfectly
// healthy gateway unhealthy, told the user to go read the log, and exited 1.
//
// freshness.activeGatewayPort() is the single resolver every reader now shares — pid file,
// then the autostart record, then CHEAPER_PORT, then 8787. Required lazily so this module
// keeps costing nothing to load.
function gatewayPort() { return require('./freshness').activeGatewayPort(); }

function isGatewayRunning() {
  try {
    const pid = parseInt(fs.readFileSync(P.GATEWAY_PID, 'utf8'), 10);
    process.kill(pid, 0);
    return true;
  } catch { return false; }
}

// The parsed /healthz body, or null. healthCheck() below is the boolean view of it.
function healthBody(port) {
  return new Promise((resolve) => {
    const req = http.get(`http://localhost:${port}/healthz`, (res) => {
      let d = '';
      res.on('data', (x) => (d += x));
      res.on('end', () => {
        try { resolve(JSON.parse(d)); }
        catch { resolve(null); }
      });
    });
    req.on('error', () => resolve(null));
    req.setTimeout(2000, () => { req.destroy(); resolve(null); });
  });
}

async function healthCheck(port) {
  const j = await healthBody(port);
  return !!j && j.ok === true;
}

// Which URL to hand the browser. Since 2026-12-15 a LOCAL caller needs no token
// (gateway auth.local_request), and a URL that carries one only spreads the secret into
// browser history and screenshots for nothing. So the bare URL is opened whenever the
// gateway says local access is open. A gateway that predates the field, or one run with
// CHEAPER_REQUIRE_TOKEN=1, reports no `local_no_token: true` and still gets the token.
function dashboardOpenUrl(bare, health) {
  return health && health.local_no_token === true ? bare : withToken(bare);
}

async function waitForHealthy(timeoutMs, port) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (await healthCheck(port)) return true;
    await new Promise((r) => setTimeout(r, HEALTH_POLL_MS));
  }
  return false;
}

// Ensure the gateway is running and healthy. Returns true if we can proceed.
async function ensureGatewayUp() {
  if (!isGatewayRunning()) {
    console.log(c.dim('  Gateway not running — starting it...'));
    await gateway.start([], { open: false }); // launch opens the browser itself, so no [ENTER] prompt here
  }
  // Resolved AFTER the start, never before: a gateway we just spawned writes the port it
  // actually bound into the pid file, so reading it earlier would health-check the port we
  // guessed instead of the one that is now serving.
  const port = gatewayPort();
  const healthy = await waitForHealthy(HEALTH_TIMEOUT_MS, port);
  if (!healthy) {
    // Spec 009, FR-043: what happened, what to do, and only then the log file.
    const l = plain.failureLines(`The gateway did not answer on port ${port} within ${HEALTH_TIMEOUT_MS / 1000}s, so the dashboard cannot open.`,
      'run cheaper gateway start, then try again.', P.GATEWAY_LOG);
    console.log(c.red('  ' + l[0]));
    for (const x of l.slice(1)) console.log(c.dim('    ' + x));
    return false;
  }
  return true;
}

// Refresh ~/.cheaper/peek.json so the dashboard's /peek panel stays current.
// A peek failure must never crash the monitor.
function refreshPeek() {
  try {
    const { scan } = require('./peek');
    const report = scan({});
    fs.mkdirSync(P.CHEAPER_DIR, { recursive: true });
    // The live report carries one-line snippets of the user's own prompts. The copy left on disk does
    // NOT (readiness gap G07): persist.writeReport drops every prompt-bearing key, writes through a
    // temp file and renames it (a reader never sees half a file), and creates it 0600, which also
    // replaces an older 0644 copy because a rename brings the new file's mode with it.
    persist.writeReport(path.join(P.CHEAPER_DIR, 'peek.json'), report);
  } catch (e) {
    console.log(c.dim('  (peek refresh failed — continuing) ') + c.dim(String(e && e.message || e)));
  }
}

function openDashboard(url) {
  try {
    if (process.platform === 'darwin') {
      spawn('open', [url], { detached: true, stdio: 'ignore' }).unref();
    } else if (process.platform === 'win32') {
      spawn('cmd', ['/c', 'start', '""', url], { detached: true, stdio: 'ignore' }).unref();
    } else {
      spawn('xdg-open', [url], { detached: true, stdio: 'ignore' }).unref();
    }
  } catch { /* best effort — never fatal */ }
}

function parseArgs(argv) {
  const o = { open: true, once: false };
  for (const a of argv) {
    if (a === '--no-open') o.open = false;
    else if (a === '--once') o.once = true;
  }
  return o;
}

async function run(argv = [], opts = {}) {
  const o = parseArgs(argv);

  const ok = await ensureGatewayUp();
  if (!ok) { process.exitCode = 1; return; }

  // Re-resolved here rather than returned by ensureGatewayUp(), whose boolean is a contract
  // `cheaper export` reads (export.js:57). By this point a gateway that was just started has
  // recorded its port, so both callers see the same answer.
  const port = gatewayPort();

  // Deep-link to a specific dashboard tab (dashboard/reports/logs/monitor) so
  // `cheaper logs`, `cheaper reports`, etc. open the RIGHT view, not the generic page.
  //
  // The token is read AFTER ensureGatewayUp(): on a clean machine the gateway mints it
  // during start-up, so reading it earlier would hand the browser a token-less URL and
  // 401 the very first dashboard a new user ever opens.
  const tab = tabFor(opts && opts.tab);
  const dashUrl = dashboardOpenUrl(`http://localhost:${port}/dashboard` + (tab ? '#' + tab : ''),
    await healthBody(port));

  refreshPeek();
  if (o.open) openDashboard(dashUrl);

  console.log('');
  // Print the URL WITHOUT the secret. It is copied into chats, screenshots and issue
  // reports; the browser already has the tokened copy it needs.
  console.log('  ' + c.green(`http://localhost:${port}/dashboard` + (tab ? '#' + tab : '')));
  console.log('  ' + c.bold('live monitor running') + c.dim(' — Ctrl-C to stop (the gateway keeps running)'));
  console.log('');

  if (o.once) return;

  const timer = setInterval(refreshPeek, PEEK_REFRESH_MS);
  process.on('SIGINT', () => {
    clearInterval(timer);
    console.log(c.dim('\n  stopped (gateway keeps running).'));
    process.exit(0);
  });

  // Keep the process alive for the refresh timer.
  await new Promise(() => {});
}

// `ensureGatewayUp` is exported because `cheaper export` streams from the gateway and
// must use the SAME lifecycle every other consumer does — one health-gated process, not
// a second way of starting one.
module.exports = { run, ensureGatewayUp, isGatewayRunning, refreshPeek, TABS, tabFor, dashboardOpenUrl };
