'use strict';
// The clean-install acceptance run. Kept OUT of playwright.config.js on purpose:
//   * that config seeds a shared sandbox at load time and runs five projects against one
//     gateway; this one installs its own gateway from `npm pack` and sends real traffic,
//     which would add rows to the seeded store and break the visual baselines;
//   * its spec files are named *.accept.js, which the default config does not match.
//
// Run (from the repo root, through heavy-run):
//   npx playwright test -c tests/e2e/acceptance/acceptance.config.js
// Env:
//   CHEAPER_ACCEPT_ROOT   where the throwaway HOME/prefix go (default: os.tmpdir())
//   CHEAPER_ACCEPT_KEEP=1 keep the sandbox afterwards
//   CHEAPER_ACCEPT_SHOTS  where screenshots go (default: <root>/cheaper-accept-shots-<pid>)
//   CHEAPER_ACCEPT_MUTATE=1  shift the expected saving by a cent; the figure checks must fail
//   CHEAPER_ACCEPT_CHANNEL=chrome  drive the installed Google Chrome instead of Playwright's
//                         bundled Chromium (when that revision is not downloaded)
const path = require('path');
const { defineConfig, devices } = require('@playwright/test');

const os = require('os');

const REPO = path.resolve(__dirname, '..', '..', '..');
const channel = process.env.CHEAPER_ACCEPT_CHANNEL || undefined;
// Everything this run writes lives OUTSIDE the repo: the state pointer, screenshots and
// Playwright artifacts. Set once here (the config is evaluated again in each worker, and
// the workers inherit these values from the runner process).
const BASE = process.env.CHEAPER_ACCEPT_ROOT || os.tmpdir();
if (!process.env.CHEAPER_ACCEPT_STATE) {
  process.env.CHEAPER_ACCEPT_STATE = path.join(BASE, `cheaper-accept-state-${process.pid}.json`);
}
if (!process.env.CHEAPER_ACCEPT_SHOTS) {
  process.env.CHEAPER_ACCEPT_SHOTS = path.join(BASE, `cheaper-accept-shots-${process.pid}`);
}

module.exports = defineConfig({
  testDir: __dirname,
  testMatch: /.*\.accept\.js$/,
  globalSetup: require.resolve('./global-setup.js'),
  globalTeardown: require.resolve('./global-teardown.js'),
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60000,
  expect: { timeout: 15000 },
  reporter: [['list']],
  outputDir: path.join(BASE, `cheaper-accept-artifacts-${process.pid}`),
  use: { trace: 'retain-on-failure', screenshot: 'only-on-failure', video: 'off' },
  projects: [
    { name: 'desktop-light', use: { ...devices['Desktop Chrome'], colorScheme: 'light', channel, viewport: { width: 1440, height: 900 } } },
    { name: 'desktop-dark', use: { ...devices['Desktop Chrome'], colorScheme: 'dark', channel, viewport: { width: 1440, height: 900 } } },
    { name: 'mobile-light', use: { ...devices['iPhone 13'], browserName: 'chromium', channel, colorScheme: 'light' } },
    { name: 'mobile-dark', use: { ...devices['iPhone 13'], browserName: 'chromium', channel, colorScheme: 'dark' } },
  ],
});
