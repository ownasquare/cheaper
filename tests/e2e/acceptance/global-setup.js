'use strict';
// THE CLEAN-MACHINE INSTALL, once per run, before any browser opens.
//
//   npm pack the CLI  ->  npm install -g the tarball into a throwaway prefix
//   -> `cheaper install gateway cli --harness claude-code` into a throwaway HOME
//   -> `cheaper gateway start` pointed at the recording upstream (never the real API)
//   -> send a known mix of calls through it, all in one session
//   -> `cheaper dashboard --once` with `open` shimmed, to capture the URL the PRODUCT opens
//
// Everything a test later asserts against comes from that run. Traffic is sent here and
// not in a test so the four browser projects (light/dark x desktop/mobile) all read the
// same store instead of each adding rows to it.
//
// SAFETY
//   * The child environment is built from an ALLOWLIST, never `...process.env`: this
//     process may be running inside a session that carries ANTHROPIC_* or CHEAPER_*
//     values, and one leaked ANTHROPIC_BASE_URL or CHEAPER_TOKEN_FILE would point the
//     test at the developer's real gateway or real token.
//   * Before the first POST, /healthz must report the recording upstream as `upstream`.
//     If it does not, setup throws: no request is sent that could reach a paid API.
//   * The dashboard URL contains the sandbox token. It is written to a 0600 file inside
//     the sandbox and never printed.

const fs = require('fs');
const os = require('os');
const net = require('net');
const path = require('path');
const http = require('http');
const { spawn, execFileSync } = require('child_process');

const REPO = path.resolve(__dirname, '..', '..', '..');
// Set by acceptance.config.js (outside the repo, so a worktree reap or a re-run from the
// main checkout never leaves it behind) and inherited by the workers.
const STATE_FILE = process.env.CHEAPER_ACCEPT_STATE
  || path.join(os.tmpdir(), `cheaper-accept-state-${process.ppid}.json`);

// The mix of calls. Token counts are chosen so every cost is a whole number of cents at
// every catalog rate in play (multiples of 10,000 input / 2,000 output), so the rendered
// two-decimal figures cannot land on a rounding boundary. `want` describes the prompt the
// router sees; it is a hint about the mix, NOT an expectation -- what was actually served
// is read back from the upstream's log.
// Every call's input stays at or under 100,000 tokens: `claude-haiku-5-5`, the model the
// router now serves for a trivial prompt, switches to a long-context rate sheet above that
// (`longContext.over` in model_prices.json), and the spec refuses to hand-price a call it
// cannot stand behind. The first call used to be 120,000.
const CALLS = [
  { requested: 'claude-opus-5', in: 90000, out: 20000, prompt: 'Say hi.' },
  { requested: 'claude-opus-5', in: 60000, out: 10000, prompt: 'What is 2 + 2?' },
  { requested: 'claude-opus-5', in: 50000, out: 8000, hard: true,
    prompt: 'Prove this lock-free queue is linearizable and free of the ABA problem under '
      + 'concurrent dequeue, then audit the attached authentication flow for a security '
      + 'vulnerability that could leak credentials. Give a formal argument.' },
  { requested: 'claude-sonnet-5', in: 80000, out: 16000, prompt: 'Rename this variable.' },
  { requested: 'claude-sonnet-5', in: 40000, out: 6000, hard: true,
    prompt: 'Diagnose this intermittent deadlock between the two worker threads and give a '
      + 'provably correct fix for the race.' },
  { requested: 'claude-haiku-4-5', in: 30000, out: 4000, prompt: 'Format this list.' },
];
const SESSION = 'e2e-acceptance-session';

function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.once('error', reject);
    s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)); });
  });
}

function sandboxRoot() {
  const base = process.env.CHEAPER_ACCEPT_ROOT || os.tmpdir();
  const root = path.join(base, `cheaper-accept-${process.pid}-${Date.now()}`);
  // Never inside the repo: a test sandbox holding a token must not be one `git add` away.
  if (path.resolve(root).startsWith(REPO + path.sep)) {
    throw new Error(`acceptance sandbox must live outside the repo, got ${root}`);
  }
  return root;
}

function childEnv(sb, extra) {
  // The user-site and the interpreter are resolved TOGETHER, and that interpreter's
  // directory leads the child PATH: a different python3 found first on the stripped PATH
  // would lack fastapi and send the gateway into a pip install.
  const [userSite, pyExe] = execFileSync('python3',
    ['-c', 'import site,sys;print(site.getusersitepackages());print(sys.executable)'],
    { encoding: 'utf8' }).trim().split('\n');
  const nodeDir = path.dirname(process.execPath);
  return {
    HOME: sb.home,
    PATH: [sb.shim, path.join(sb.prefix, 'bin'), path.dirname(pyExe), nodeDir, '/usr/local/bin', '/opt/homebrew/bin',
      '/usr/bin', '/bin', '/usr/sbin', '/sbin'].join(path.delimiter),
    // HOME is redirected, so CPython's USER site (fastapi/uvicorn) has to be named
    // explicitly -- the same trick playwright.config.js uses.
    PYTHONPATH: userSite,
    PYTHONDONTWRITEBYTECODE: '1',
    TMPDIR: sb.tmp,
    LANG: 'en_US.UTF-8',
    // Never prompt, never colour-code the captured output.
    NO_COLOR: '1',
    CHEAPER_QUIET: '1',
    npm_config_cache: process.env.npm_config_cache || path.join(sb.root, 'npm-cache'),
    ...extra,
  };
}

function run(cmd, args, env, opts = {}) {
  return execFileSync(cmd, args, { env, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'],
    timeout: opts.timeout || 180000, cwd: opts.cwd });
}

function startUpstream(env, log) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [path.join(__dirname, 'recording-upstream.js')], {
      env: { ...env, E2E_UPSTREAM_PORT: '0', E2E_UPSTREAM_LOG: log },
      stdio: ['ignore', 'pipe', 'inherit'], detached: false,
    });
    let buf = '';
    const t = setTimeout(() => reject(new Error('recording upstream did not start')), 10000);
    child.stdout.on('data', (d) => {
      buf += d;
      const m = /LISTENING (\d+)/.exec(buf);
      if (m) { clearTimeout(t); resolve({ child, port: Number(m[1]) }); }
    });
    child.on('exit', (code) => { clearTimeout(t); reject(new Error('upstream exited ' + code)); });
  });
}

function request(port, method, p, body, headers) {
  return new Promise((resolve, reject) => {
    const data = body ? Buffer.from(JSON.stringify(body)) : null;
    const req = http.request({ host: '127.0.0.1', port, method, path: p, headers: {
      ...(data ? { 'content-type': 'application/json', 'content-length': data.length } : {}),
      ...headers,
    } }, (res) => {
      let d = '';
      res.on('data', (x) => { d += x; });
      res.on('end', () => resolve({ status: res.statusCode, body: d }));
    });
    req.on('error', reject);
    req.setTimeout(30000, () => req.destroy(new Error('timeout ' + p)));
    if (data) req.write(data);
    req.end();
  });
}

module.exports = async function globalSetup() {
  try {
    await setup();
  } catch (e) {
    // Playwright does not promise to run globalTeardown when globalSetup throws, so
    // stop what was started here rather than leave a gateway and upstream listening.
    try { await require('./global-teardown')(); } catch { /* report the original error */ }
    throw e;
  }
};

async function setup() {
  const root = sandboxRoot();
  const sb = {
    root, home: path.join(root, 'home'), prefix: path.join(root, 'prefix'),
    shim: path.join(root, 'shim'), pack: path.join(root, 'pack'), tmp: path.join(root, 'tmp'),
    upstreamLog: path.join(root, 'upstream.jsonl'), opened: path.join(root, 'opened.txt'),
  };
  for (const d of [sb.home, sb.prefix, sb.shim, sb.pack, sb.tmp]) fs.mkdirSync(d, { recursive: true });
  fs.chmodSync(root, 0o700);

  // A fake `open` / `xdg-open`: records the URL the product tried to open, opens nothing.
  const shim = `#!/bin/sh\nprintf '%s\\n' "$@" >> '${sb.opened}'\nchmod 600 '${sb.opened}'\n`;
  for (const name of ['open', 'xdg-open']) {
    fs.writeFileSync(path.join(sb.shim, name), shim, { mode: 0o755 });
  }

  const gwPort = await freePort();
  const baseEnv = childEnv(sb, {});
  const up = await startUpstream(baseEnv, sb.upstreamLog);
  const upstreamUrl = `http://127.0.0.1:${up.port}`;
  const env = childEnv(sb, { ANTHROPIC_UPSTREAM_URL: upstreamUrl, CHEAPER_PORT: String(gwPort) });

  const state = { root, sandbox: sb, gwPort, upstreamPort: up.port, upstreamPid: up.child.pid,
    upstreamUrl, session: SESSION, calls: CALLS, steps: {}, env,
    cheaperBin: path.join(sb.prefix, 'bin', 'cheaper') };
  // Written early so teardown can clean up even if a later step throws.
  fs.writeFileSync(STATE_FILE, JSON.stringify(state, null, 2), { mode: 0o600 });

  // 1. pack -> install the tarball, exactly as `npm i -g cheaper` would.
  const packOut = run('npm', ['pack', '--json', '--pack-destination', sb.pack],
    env, { cwd: path.join(REPO, 'cli') });
  const packed = JSON.parse(packOut)[0];
  state.tarball = path.join(sb.pack, packed.filename);
  state.packFiles = packed.files.map((f) => f.path);
  run('npm', ['install', '-g', '--no-audit', '--no-fund', '--prefix', sb.prefix, state.tarball], env);
  state.cheaperBin = path.join(sb.prefix, 'bin', 'cheaper');

  // 2. The two components the proof needs. --harness claude-code scopes the run to the
  //    Claude component set and skips wiring taglines into every other harness found on
  //    this machine (they would land in the sandbox HOME anyway, but they are not under test).
  state.steps.install = run(state.cheaperBin, ['install', 'gateway', 'cli', '--harness', 'claude-code'], env);

  // 3. Start the gateway the way a user does.
  state.steps.gatewayStart = run(state.cheaperBin, ['gateway', 'start', '--port', String(gwPort)], env);
  const health = JSON.parse((await request(gwPort, 'GET', '/healthz')).body);
  state.health = health;
  if (health.upstream !== upstreamUrl) {
    throw new Error(`refusing to send traffic: gateway upstream is ${health.upstream}, `
      + `expected the recording upstream ${upstreamUrl}`);
  }

  // 4. The traffic. A fake key: the recording upstream never checks it, and a real one
  //    has no business in a test.
  state.responses = [];
  for (const c of CALLS) {
    const r = await request(gwPort, 'POST', '/v1/messages', {
      model: c.requested,
      max_tokens: 64,
      messages: [{ role: 'user', content: `${c.prompt}\n\nE2E-USAGE in=${c.in} out=${c.out}` }],
    }, { 'x-api-key': 'sk-ant-e2e-fake-not-a-key', 'anthropic-version': '2023-06-01',
      'x-session-id': SESSION });
    state.responses.push(r.status);
  }

  // 5. The browser path, as a user takes it.
  state.steps.dashboard = run(state.cheaperBin, ['dashboard', '--once'], env);
  state.env = env;
  fs.writeFileSync(STATE_FILE, JSON.stringify(state, null, 2), { mode: 0o600 });
  up.child.unref();
}

module.exports.STATE_FILE = STATE_FILE;
module.exports.REPO = REPO;
