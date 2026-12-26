'use strict';
// Stop what global-setup started and remove the sandbox (it holds a token).
// CHEAPER_ACCEPT_KEEP=1 keeps the sandbox for a post-mortem; the gateway and the upstream
// are stopped either way, so nothing is left listening.
const fs = require('fs');
const { execFileSync } = require('child_process');
const { STATE_FILE } = require('./global-setup');

module.exports = async function globalTeardown() {
  let state;
  try { state = JSON.parse(fs.readFileSync(STATE_FILE, 'utf8')); } catch { return; }
  if (state.cheaperBin && state.env) {
    try {
      execFileSync(state.cheaperBin, ['gateway', 'stop'],
        { env: state.env, stdio: 'ignore', timeout: 30000 });
    } catch { /* reported by the leftover check below */ }
  }
  if (state.upstreamPid) {
    try { process.kill(state.upstreamPid, 'SIGTERM'); } catch { /* already gone */ }
  }
  if (!process.env.CHEAPER_ACCEPT_KEEP && state.root) {
    // Retry: the gateway and the upstream were only just told to stop, and a file written while
    // the directory is being removed makes rmdir fail with ENOTEMPTY (seen on 2026-12-26).
    fs.rmSync(state.root, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 });
  }
  fs.rmSync(STATE_FILE, { force: true });
};
