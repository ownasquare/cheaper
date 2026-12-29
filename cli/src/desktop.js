'use strict';
// `cheaper desktop` / `cheaper menubar` — install (from a LOCAL build) and launch the
// Cheaper menu bar / tray app, which lives in its own repo: ownasquare/cheaper-desktop.
//
// Nothing is downloaded. The source is a build artifact on this machine — `--from <path>`
// (an .app, .dmg, .zip or Windows installer .exe), CHEAPER_DESKTOP_ARTIFACT, or a sibling
// cheaper-desktop checkout's dist/ when the CLI runs from a cheaper-app checkout. With
// none of those and no installed copy, this says so and stops.
//
// What it writes: the installed app (/Applications/Cheaper.app on macOS; the NSIS
// per-user install on Windows) and ~/.cheaper/desktop.json — the gateway port and how to
// reach this CLI, because an app started at login has no shell PATH to find either.
//
// --autostart is the explicit opt-in the autostart module requires: it registers the
// gateway's login entry through cli/src/autostart.js (so the app has data at login) and
// asks the app to register ITSELF as a login item (Electron setLoginItemSettings).
// --no-autostart removes only the app's login item; the gateway's entry is left to
// `cheaper autostart disable`, which owns it.

const fs = require('fs');
const os = require('os');
const path = require('path');
const { spawnSync, spawn } = require('child_process');

const APP_NAME = 'Cheaper';                 // cheaper-desktop's productName
const WIN_DIR = 'cheaper-desktop';          // electron-builder's per-user NSIS folder (its package name)

function parseArgs(argv = []) {
  const o = { from: null, autostart: null, launch: true, gateway: true, print: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--from') o.from = argv[++i] || null;
    else if (a.startsWith('--from=')) o.from = a.slice(7);
    else if (a === '--autostart') o.autostart = true;
    else if (a === '--no-autostart') o.autostart = false;
    else if (a === '--no-launch') o.launch = false;
    else if (a === '--no-gateway') o.gateway = false;
    else if (a === '--print' || a === '--dry-run') o.print = true;
    else if (a === '--help' || a === '-h') o.help = true;
    else o.unknown = (o.unknown || []).concat(a);
  }
  return o;
}

// Where an installed copy lives (or would live) on this platform.
function installedPath({ platform = process.platform, home = os.homedir(), env = process.env } = {}) {
  if (platform === 'darwin') {
    const sys = path.join('/Applications', APP_NAME + '.app');
    const user = path.join(home, 'Applications', APP_NAME + '.app');
    return { target: sys, candidates: [sys, user] };
  }
  if (platform === 'win32') {
    const base = env.LOCALAPPDATA || path.join(home, 'AppData', 'Local');
    const exe = path.join(base, 'Programs', WIN_DIR, APP_NAME + '.exe');
    return { target: exe, candidates: [exe] };
  }
  return { target: null, candidates: [] };
}

function findInstalled(opts = {}) {
  const fsx = opts.fs || fs;
  return installedPath(opts).candidates.find((p) => fsx.existsSync(p)) || null;
}

// A build artifact to install from: --from, then the env var, then this checkout's
// desktop/dist (newest matching file). Returns an absolute path or null.
function findArtifact({ from, env = process.env, platform = process.platform,
                        repoDist = path.join(__dirname, '..', '..', '..', 'cheaper-desktop', 'dist'),
                        fs: fsx = fs } = {}) {
  const explicit = from || env.CHEAPER_DESKTOP_ARTIFACT;
  if (explicit) return fsx.existsSync(explicit) ? path.resolve(explicit) : null;
  let names = [];
  try { names = fsx.readdirSync(repoDist); } catch { return null; }
  const want = platform === 'darwin' ? /\.(dmg|zip)$/i : platform === 'win32' ? /Setup.*\.exe$/i : null;
  if (!want) return null;
  // electron-builder also leaves the unpacked .app under mac-arm64/; prefer it (no mount).
  const unpacked = ['mac-arm64', 'mac'].map((d) => path.join(repoDist, d, APP_NAME + '.app'))
    .find((p) => platform === 'darwin' && fsx.existsSync(p));
  if (unpacked) return unpacked;
  const hits = names.filter((n) => want.test(n)).map((n) => path.join(repoDist, n));
  if (!hits.length) return null;
  hits.sort((a, b) => fsx.statSync(b).mtimeMs - fsx.statSync(a).mtimeMs);
  return hits[0];
}

// The ordered list of steps `run` would take. Pure — `--print` shows it verbatim, and
// the unit tests assert on it.
function plan(o, ctx) {
  const steps = [];
  const installed = ctx.installed;
  const artifact = ctx.artifact;
  if (artifact) steps.push({ step: 'install', from: artifact, to: ctx.target });
  else if (!installed) {
    steps.push({ step: 'missing',
                 detail: 'No installed Cheaper and no build to install it from. '
                       + 'Build it in the cheaper-desktop repo (npm run dist:mac / dist:win) or pass --from <path>.' });
    return steps;
  }
  steps.push({ step: 'record', file: ctx.recordFile, port: ctx.port });
  if (o.gateway) steps.push({ step: 'gateway' });
  if (o.autostart === true) steps.push({ step: 'autostart-gateway' });
  if (o.launch) {
    const args = [];
    if (o.autostart === true) args.push('--login-item=on');
    if (o.autostart === false) args.push('--login-item=off');
    steps.push({ step: 'launch', app: artifact ? ctx.target : installed, args });
  }
  return steps;
}

function sh(cmd, args) {
  const r = spawnSync(cmd, args, { stdio: 'pipe', encoding: 'utf8' });
  if (r.status !== 0) {
    throw new Error(`${cmd} ${args.join(' ')} failed: ${(r.stderr || r.stdout || '').trim()}`);
  }
  return r.stdout;
}

function installMac(from, to) {
  fs.mkdirSync(path.dirname(to), { recursive: true });
  const stage = to + '.installing';
  fs.rmSync(stage, { recursive: true, force: true });
  if (from.endsWith('.app')) {
    sh('ditto', [from, stage]);
  } else if (/\.zip$/i.test(from)) {
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-bar-zip-'));
    try {
      sh('ditto', ['-x', '-k', from, tmp]);
      sh('ditto', [path.join(tmp, APP_NAME + '.app'), stage]);
    } finally { fs.rmSync(tmp, { recursive: true, force: true }); }
  } else if (/\.dmg$/i.test(from)) {
    const mnt = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-bar-dmg-'));
    sh('hdiutil', ['attach', '-nobrowse', '-readonly', '-mountpoint', mnt, from]);
    try { sh('ditto', [path.join(mnt, APP_NAME + '.app'), stage]); }
    finally { spawnSync('hdiutil', ['detach', mnt, '-quiet']); fs.rmSync(mnt, { recursive: true, force: true }); }
  } else {
    throw new Error('not an .app, .zip or .dmg: ' + from);
  }
  // Replace in place: quit a running copy first so the bundle is not swapped under it.
  spawnSync('osascript', ['-e', `tell application "${APP_NAME}" to quit`], { stdio: 'ignore' });
  fs.rmSync(to, { recursive: true, force: true });
  fs.renameSync(stage, to);
}

function installWin(from) {
  if (!/\.exe$/i.test(from)) throw new Error('not a Windows installer .exe: ' + from);
  sh(from, ['/S']);                         // NSIS silent, per-user (no admin prompt)
}

function writeRecord(file, rec) {
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
  fs.writeFileSync(file, JSON.stringify(rec, null, 2) + '\n', { mode: 0o600 });
}

function launchApp(app, args, platform = process.platform) {
  if (platform === 'darwin') {
    spawn('open', ['-a', app, ...(args.length ? ['--args', ...args] : [])],
          { detached: true, stdio: 'ignore' }).unref();
  } else {
    spawn(app, args, { detached: true, stdio: 'ignore', windowsHide: false }).unref();
  }
}

// The stable CLI copy autostart uses when present (~/.cheaper/cli), else this one.
function cliEntryFor(home = os.homedir()) {
  const stable = path.join(home, '.cheaper', 'cli', 'bin', 'cheaper.js');
  return fs.existsSync(stable) ? stable : path.join(__dirname, '..', 'bin', 'cheaper.js');
}

const HELP = `
  cheaper desktop  (alias: cheaper menubar)

  Install and launch the Cheaper menu bar app (repo: ownasquare/cheaper-desktop):
  the amount saved on recorded routed calls next to the clock, read from your local
  gateway. Nothing is downloaded — it installs from a local build.

    --from <path>     install from this .app / .dmg / .zip (macOS) or Setup .exe (Windows)
    --autostart       open Cheaper at login, and register the gateway's login entry
                      (cheaper autostart enable) so it has data to show
    --no-autostart    stop opening Cheaper at login (the gateway entry is untouched;
                      use "cheaper autostart disable" for that)
    --no-gateway      do not start the gateway
    --no-launch       install / record only
    --print           show the steps and change nothing
`;

async function run(argv = [], deps = {}) {
  const o = parseArgs(argv);
  const log = deps.log || console.log;
  if (o.help) { log(HELP); return 0; }
  if (o.unknown) { log(`  Unknown option(s): ${o.unknown.join(' ')}`); log(HELP); return 2; }
  const platform = deps.platform || process.platform;
  if (platform !== 'darwin' && platform !== 'win32') {
    log('  Cheaper is built for macOS and Windows. On Linux, use "cheaper dashboard".');
    return 1;
  }
  const home = deps.home || os.homedir();
  const port = Number(require('./freshness').activeGatewayPort()) || 8787;
  const ip = installedPath({ platform, home });
  const ctx = {
    installed: findInstalled({ platform, home }),
    artifact: findArtifact({ from: o.from, platform }),
    target: ip.target,
    recordFile: path.join(home, '.cheaper', 'desktop.json'),
    port,
  };
  if (o.from && !ctx.artifact) { log(`  ✗ --from ${o.from}: no such file.`); return 1; }
  const steps = plan(o, ctx);
  if (o.print) { log(JSON.stringify({ steps }, null, 2)); return 0; }

  for (const s of steps) {
    if (s.step === 'missing') { log('  ✗ ' + s.detail); return 1; }
    if (s.step === 'install') {
      log(`  Installing ${APP_NAME} from ${s.from}`);
      if (platform === 'darwin') installMac(s.from, s.to); else installWin(s.from);
      log(`  ✓ installed: ${s.to}`);
    }
    if (s.step === 'record') {
      writeRecord(s.file, { port: s.port, node: process.execPath, cli: cliEntryFor(home),
                            written_by: 'cheaper desktop', at: new Date().toISOString() });
    }
    if (s.step === 'gateway') {
      const ok = await require('./launch').ensureGatewayUp();
      if (!ok) log('  ! the gateway is not up; Cheaper will show that until it is.');
    }
    if (s.step === 'autostart-gateway') {
      const r = require('./autostart').enable([]);
      if (!r || !r.ok) log('  ! gateway autostart was not registered (see above); the app login item is still set.');
    }
    if (s.step === 'launch') {
      launchApp(s.app, s.args, platform);
      log(`  ✓ ${APP_NAME} is running — look for the $ figure next to the clock`
          + (platform === 'win32' ? ' (tray, bottom right).' : '.'));
    }
  }
  return 0;
}

module.exports = { run, parseArgs, plan, installedPath, findInstalled, findArtifact, APP_NAME, HELP };
