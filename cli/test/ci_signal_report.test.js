'use strict';
// scripts/ci-signal-report.js and scripts/ci-trace-signals.sh: the CI diagnostic that names
// who sends SIGTERM to a test FILE (the flake in docs/ci/2026-12-21-sigterm-test-file-flake.md).
//
// The strace lines below are written out by hand in the format the script documents. They are
// NOT output captured from a real CI run: that happens the first time the workflow executes,
// and the PR that adds this checks it there. What these tests pin is the script's reading of
// that format and, more importantly, the wrapper's promise not to change a command's result.

const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const fs = require('fs');
const os = require('os');
const { spawnSync } = require('child_process');

const SCRIPTS = path.join(__dirname, '..', '..', 'scripts');
const { report, parse } = require(path.join(SCRIPTS, 'ci-signal-report.js'));

const T = (s) => (1703123456 + s).toFixed(6);
const execve = (pid, s, argv) =>
  `${pid} ${T(s)} execve("/usr/bin/node", [${argv.map((a) => JSON.stringify(a)).join(', ')}], 0x7ffd1c0 /* 31 vars */) = 0`;

// A test file started by the runner (pid 200), an unrelated sibling (300) that signals it, and
// a fake gateway the suite kills on purpose (400).
const KILLED_FILE = [
  execve(100, 0.0, ['node', '--test', 'test/']),
  execve(200, 1.0, ['/usr/bin/node', '--test-isolation', '/home/runner/work/cheaper/cheaper/cli/test/install.test.js']),
  execve(300, 1.1, ['/usr/bin/node', '/home/runner/work/cheaper/cheaper/cli/test/gateway.test.js']),
  `300 ${T(1.4)} tgkill(200, 200, SIGTERM) = 0`,
  `200 ${T(1.4)} --- SIGTERM {si_signo=SIGTERM, si_code=SI_TKILL, si_pid=300, si_uid=1001} ---`,
  `200 ${T(1.4)} +++ killed by SIGTERM +++`,
  execve(400, 2.0, ['python3', '-m', 'uvicorn', 'app:app']),
  `300 ${T(2.5)} kill(400, SIGKILL) = 0`,
  `400 ${T(2.5)} +++ killed by SIGKILL +++`,
].join('\n');

test('a test file killed by a signal is named, with its sender and the call that was aimed at it', () => {
  const r = report(KILLED_FILE);
  assert.strictEqual(r.files.length, 1, r.text);
  const f = r.files[0];
  assert.strictEqual(f.pid, 200);
  assert.strictEqual(f.sig, 'SIGTERM');
  assert.match(f.command, /install\.test\.js$/);
  assert.deepStrictEqual(f.senders.map((s) => s.pid), [300]);
  assert.match(f.senders[0].command, /gateway\.test\.js/, 'the sender is identified by what it was running');
  assert.deepStrictEqual(f.calls.map((c) => [c.call, c.sender]), [['tgkill', 300]]);
  assert.match(r.text, /TEST FILE KILLED BY SIGTERM/);
});

test('a fake gateway killed on purpose is counted, never flagged as a killed test file', () => {
  const r = report(KILLED_FILE);
  assert.match(r.text, /1 x SIGKILL/, 'the on-purpose kill is summarised');
  assert.strictEqual(r.files.some((f) => /uvicorn/.test(f.command || '')), false);
});

test('a run with no signal-killed test file says so in words', () => {
  const quiet = [
    execve(100, 0, ['node', '--test', 'test/']),
    execve(200, 1, ['/usr/bin/node', '/x/cli/test/html.test.js']),
    `200 ${T(2)} +++ exited with 0 +++`,
  ].join('\n');
  const r = report(quiet);
  assert.deepStrictEqual(r.files, []);
  assert.match(r.text, /NO test file was killed by a signal/);
});

test('a signal from a process outside the traced tree is still attributed, and says so', () => {
  const t = [
    execve(200, 1.0, ['/usr/bin/node', '/x/cli/test/html.test.js']),
    `200 ${T(1.3)} --- SIGTERM {si_signo=SIGTERM, si_code=SI_USER, si_pid=9999, si_uid=0} ---`,
    `200 ${T(1.3)} +++ killed by SIGTERM +++`,
  ].join('\n');
  const r = report(t);
  assert.strictEqual(r.files[0].senders[0].pid, 9999);
  assert.strictEqual(r.files[0].senders[0].command, null);
  assert.match(r.text, /not seen exec-ing/);
});

test('a failed execve does not rename a process, and a later successful one does', () => {
  const t = [
    execve(200, 1.0, ['node', '/x/cli/test/a.test.js']),
    `200 ${T(1.1)} execve("/nope", ["nope"], 0x7ffd /* 31 vars */) = -1 ENOENT (No such file or directory)`,
    `200 ${T(1.2)} +++ killed by SIGTERM +++`,
  ].join('\n');
  assert.match(parse(t).cmd.get(200), /a\.test\.js/);
  const t2 = t + '\n' + execve(200, 1.15, ['node', '/x/cli/test/b.test.js']);
  assert.match(parse(t2).cmd.get(200), /b\.test\.js/);
});

test('empty, binary-ish and half-written input never throws and reports nothing found', () => {
  for (const junk of ['', '\n\n', 'strace: something\n', '\u0000\u0001garbage\n12abc', '200 1.0 execve(', '200 1.0 kill(']) {
    const r = report(junk);
    assert.deepStrictEqual(r.files, [], JSON.stringify(junk));
  }
});

test('the CLI form exits 0 on a missing trace and on a bad one, and prints why', () => {
  const run = (arg) => spawnSync(process.execPath, [path.join(SCRIPTS, 'ci-signal-report.js'), ...arg],
    { encoding: 'utf8' });
  const missing = run([path.join(os.tmpdir(), 'cheaper-no-such-trace-' + process.pid)]);
  assert.strictEqual(missing.status, 0);
  assert.match(missing.stdout, /no trace at .* untraced/);
  const none = run([]);
  assert.strictEqual(none.status, 0);
  assert.match(none.stdout, /no trace file given/);
});

test('the CLI form emits one annotation per killed test file and writes the step summary', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cheaper-sigreport-'));
  const trace = path.join(dir, 't.strace');
  const summary = path.join(dir, 'summary.md');
  fs.writeFileSync(trace, KILLED_FILE);
  const r = spawnSync(process.execPath, [path.join(SCRIPTS, 'ci-signal-report.js'), trace],
    { encoding: 'utf8', env: Object.assign({}, process.env, { GITHUB_STEP_SUMMARY: summary }) });
  assert.strictEqual(r.status, 0);
  assert.strictEqual((r.stdout.match(/::warning title=test file killed by SIGTERM::/g) || []).length, 1, r.stdout);
  assert.match(fs.readFileSync(summary, 'utf8'), /TEST FILE KILLED BY SIGTERM/);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('the report counts the test-file processes it recognised, so "none killed" can be believed', () => {
  assert.match(report(KILLED_FILE).text, /test-file processes recognised in the trace: 2\b/);
  const quiet = [
    execve(100, 0, ['node', '--test', 'test/']),
    execve(200, 1, ['/usr/bin/node', '/x/cli/test/html.test.js']),
    `200 ${T(2)} +++ exited with 0 +++`,
  ].join('\n');
  const r = report(quiet);
  assert.match(r.text, /recognised in the trace: 1\b/);
  assert.ok(!/WARNING/.test(r.text), r.text);
});

test('a trace with lines but no recognisable test file warns that a clean verdict proves nothing', () => {
  // The shape a parser mismatch would produce: real lines, none of them readable as a test file.
  const odd = [
    execve(100, 0, ['node', '--test', 'test/']),
    `300 ${T(1)} kill(400, SIGTERM) = 0`,
    `400 ${T(1)} +++ killed by SIGTERM +++`,
  ].join('\n');
  const r = report(odd);
  assert.match(r.text, /recognised in the trace: 0\b/);
  assert.match(r.text, /WARNING: no test-file process was recognised/);
  assert.match(r.text, /sample execve lines mentioning "test"/, 'it shows the raw lines so the cause is visible');
  assert.match(r.text, /--test/, 'the sample includes the line that could not be read as a test file');
  // A string truncated at strace's default 32 characters is what real CI produced.
  const cut = [`200 ${T(1)} execve("/usr/bin/node", ["node", "/home/runner/work/cheaper/ch"...], 0x7ffd /* 31 vars */) = 0`].join('\n');
  assert.match(report(cut).text, /recognised in the trace: 0\b/);
  // ...and an empty trace is not a parser mismatch, so it does not cry wolf.
  assert.ok(!/WARNING/.test(report('').text));
});

// ---- the wrapper: it must never change what the command does or how it fails ----------------

const WRAP = path.join(SCRIPTS, 'ci-trace-signals.sh');
const skipWrap = process.platform === 'win32' ? 'bash wrapper is for the Linux CI runner' : false;

test('the wrapper returns the command\'s own exit status, whatever it is', { skip: skipWrap }, () => {
  const trace = path.join(os.tmpdir(), 'cheaper-wrap-' + process.pid + '.strace');
  for (const code of [0, 1, 7, 42]) {
    // CI is unset so the wrapper never tries to apt-get install strace on a developer machine.
    const env = Object.assign({}, process.env); delete env.CI;
    const r = spawnSync('bash', [WRAP, trace, 'sh', '-c', `exit ${code}`], { encoding: 'utf8', env });
    assert.strictEqual(r.status, code, `exit ${code} became ${r.status}: ${r.stderr}`);
  }
  fs.rmSync(trace, { force: true });
});

test('the wrapper passes arguments through untouched, quoting included', { skip: skipWrap }, () => {
  const env = Object.assign({}, process.env); delete env.CI;
  const trace = path.join(os.tmpdir(), 'cheaper-wrap2-' + process.pid + '.strace');
  const r = spawnSync('bash', [WRAP, trace, 'printf', '%s|', 'a b', '$HOME', "it's"], { encoding: 'utf8', env });
  assert.strictEqual(r.status, 0, r.stderr);
  assert.strictEqual(r.stdout, "a b|$HOME|it's|");
  fs.rmSync(trace, { force: true });
});

test('the wrapper with too few arguments is a usage error, not a silent success', { skip: skipWrap }, () => {
  const r = spawnSync('bash', [WRAP, '/tmp/only-a-file'], { encoding: 'utf8' });
  assert.strictEqual(r.status, 64);
  assert.match(r.stderr, /usage/);
});
