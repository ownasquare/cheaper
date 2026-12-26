'use strict';
// Stop what global-setup started and remove the sandbox (it holds a token).
// CHEAPER_ACCEPT_KEEP=1 keeps the sandbox for a post-mortem; the gateway and the upstream
// are stopped either way, so nothing is left listening.
const fs = require('fs');
const net = require('net');
const { execFileSync } = require('child_process');
const { STATE_FILE } = require('./global-setup');

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const portClosed = (port) => new Promise((resolve) => {
  const s = net.connect(port, '127.0.0.1');
  s.setTimeout(1000, () => { s.destroy(); resolve(false); });
  s.once('connect', () => { s.destroy(); resolve(false); });
  s.once('error', () => resolve(true));
});
const alive = (pid) => { try { process.kill(pid, 0); return true; } catch (e) { return e.code === 'EPERM'; } };
async function until(fn, ms) {
  const end = Date.now() + ms;
  while (Date.now() < end) { if (await fn()) return true; await sleep(200); }
  return false;
}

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
  // Wait until both are really down: a process still exiting writes into the sandbox (seen on
  // 2026-12-26: ~/.cheaper/run/runtime.json reappeared after the removal, and once the removal
  // failed with ENOTEMPTY).
  if (state.gwPort) await until(() => portClosed(state.gwPort), 15000);
  if (state.upstreamPid) await until(() => !alive(state.upstreamPid), 10000);
  let leftover = null;
  if (!process.env.CHEAPER_ACCEPT_KEEP && state.root) {
    const removeRoot = () => fs.rmSync(state.root, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 });
    removeRoot();
    // A late writer recreates part of the tree: on 2026-12-26 the front door wrote ~/.cheaper/run/runtime.json
    // about a second AFTER `gateway stop` returned and the port had closed. Watch the path for 3 s and remove
    // whatever reappears; anything still there after that is a failure below.
    const watchUntil = Date.now() + 3000;
    while (Date.now() < watchUntil) {
      await sleep(250);
      if (fs.existsSync(state.root)) removeRoot();
    }
    if (fs.existsSync(state.root)) leftover = state.root;
  }
  fs.rmSync(STATE_FILE, { force: true });
  // The sandbox holds a dashboard token: leaving it behind is a failure, not a footnote.
  if (leftover) throw new Error(`acceptance sandbox was not removed: ${leftover}`);
};
