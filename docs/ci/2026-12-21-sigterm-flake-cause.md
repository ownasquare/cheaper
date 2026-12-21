# CI: why one CLI test process was killed by SIGTERM, and the fix

**Date:** 2026-12-21 · **Branch:** `wt/sigterm-flake` · **Files:** `cli/src/gateway.js`, `cli/test/gateway.test.js`, `CHANGELOG.md`

Labels: **observed** = a command's output, quoted. **inferred** = reasoning with no control behind it.
**unverified** = not checked.

This replaces the board's "unattributed, needs an owner" entry for the intermittent Linux `CI` failure.
`docs/ci/2026-12-21-sigterm-test-file-flake.md` (PR #14, `ci/sigterm-diagnostic`) is the strace diagnostic for
the same failure. It is not needed to read this page and it has not caught an occurrence yet.

## The symptom is two failures, not one

In the `CLI test suite` step of workflow `CI` (job "Test suite (parity gates, cli, gateway, e2e)"), a node
test process ends with `signal: 'SIGTERM'`. Classified from the full job logs of every failed CLI step:

| Family | What happens | Runs | Cause |
|---|---|---|---|
| **B** | A whole test file, or a CLI child a test spawned, is killed by SIGTERM about 0.3 to 0.8 s after it started | 12 | A test sends a real SIGTERM to a **made-up pid**. Whatever process owns that number on the CI VM at that moment receives it. |
| **A** | `autostart.test.js` `gateway serve exits 0 on a deliberate SIGTERM` fails with `(got signal SIGTERM)` at 57 ms | 2 | `serve()` registered its signal handlers after starting uvicorn. A SIGTERM in that gap kills the launcher. |

Family B victims, by run: `inject_tagline.test.js` 4, `install.test.js` 3, `html.test.js` 1, `gateway.test.js` 1,
and three spawned children (`cheaper forget` in `e2e_store.test.js`: `Unexpected end of JSON input`;
`install --all` in `install.test.js` twice: `null !== 0`, status null meaning the child died of a signal).

## Family B: the sender is one line of one test

* **Observed (enumeration).** The whole CLI suite (770 tests) was run with a preload that wraps `process.kill`
  and `ChildProcess.prototype.kill`, treats every pid that is not the sender, its child or its parent as
  *alive*, and logs and swallows any real signal sent to one. Result: **one** record, in both the listed-pids
  run and the every-pid run: `SIGTERM -> 4242` from `stop (gateway.js:986) <- restart (gateway.js:1083) <-
  cli/test/gateway.test.js:1226`. No other path in the suite reached a signal to a pid its test had not spawned.
  Scope: `process.kill` and `ChildProcess.kill` calls in node processes, on macOS, in the code paths the suite
  takes there.
* **Observed (the test).** `restart() keeps polling while the port frees SLOWLY` wrote pid `4242` into
  `gateway.pid` with the comment "a pid that is gone", stubbed `ps` to answer "that is our uvicorn", and
  called the real `restart()`, which calls the real `stop()`, which calls `process.kill(4242)` whenever
  `process.kill(4242, 0)` says the pid is alive. On a Mac pid 4242 is dead, so `stop()` takes its "stale pid
  file" branch and the test is green. On a CI VM it is alive for a moment.
* **Observed (control, macOS, same test, same file).** Only the pid and the test name differ:

  | Arm | pid the test is told to record | Test run | Sacrificial `sleep` process |
  |---|---|---|---|
  | A | the pid of a live `sleep 600` | `restart() keeps polling` | **died, exit status 143 (SIGTERM)**, while the test reported pass |
  | B | the pid of a live `sleep 600` | `restart() waits out the dying gateway` (a sibling that never uses that line) | survived |
  | C | `2147483646` (cannot be a live pid) | `restart() keeps polling` | survived |

* **Observed (the line is on every failing commit).** `gateway.writePidFile(4242, '18787');` is present in
  `cli/test/gateway.test.js` at all 12 failing commits of Family B (`e062029`, `b1aced6`, `e18e4f9`, `01d1c4f`,
  `428cf17`, `853e7bb`, `9f61ed7`, `5b871d1`, `36724ba`, `fd5668a`, `c1f2361`, `2f372de`). It has been there since
  `181bab1` (2026-08-10), so the line is old and the flake's onset is not explained by it (see below).
* **Why it looks random on CI (inferred, not traced).** Pids on a fresh VM are handed out one after another.
  Files run in parallel (below), and each test spawns processes, so for a fraction of a second a live process
  (a sibling test file, or a CLI child of one) owns each number near a few thousand. The kill hits only if the
  test runs inside that fraction of a second. That fits the victims being different files and children each
  time, and `gateway.test.js` not failing on a laptop.
* **Observed (files run in parallel on CI).** In a passing run's log (50717499951) 766 test results arrive in 12
  bursts, with 195 and 141 results in single bursts at 5.2 s and 6.6 s: `node --test` reports a file's results
  when it ends and in file order, so several files finishing together means they ran together. A sequential
  run would show one burst per file. (PR #14's doc assumes a 2-vCPU runner and concurrency 1; this repo is
  public, which GitHub gives 4 vCPUs. I did not read a core count from a run.) The victims `html`,
  `inject_tagline` and `install` start after `gateway` alphabetically, so Family B needs this overlap; at
  concurrency 1 it would not explain them.
* **Observed (self-kill run, a falsifier that did not fire).** In the one run where `gateway.test.js` itself
  was the victim (50694499077), tests 0 to 50 of its 62 were reported passed in file order, and test 51
  (`restart() waits out the dying gateway`) was the first not reported, right before `restart() keeps
  polling` (test 52). A death at some other point would have refuted the single-sender claim. Reporting lags by
  about a test, so this fits a death in test 52, from the process being pid 4242 and signalling itself.
  That is one data point.
* **Unverified.** That the victim in each failed run was the process holding pid 4242. No CI trace names it,
  and PR #14's traced run log (50719502787) prints no pid and no core count, so no check on the pid range
  the runner was in at that moment exists. That is the open falsifier: if CLI-step pids on that image are
  nowhere near 4242, the hazard is real (the control above) and this attribution is wrong. PR #14's strace
  trace would settle it (`si_pid` = the `gateway.test.js` process, target 4242) if it catches one.

## Family A: a signal lands between `spawn()` and `process.on()`

* **Observed (code).** `serve()` ran `spawn()`, `writePidFile()`, then `process.on(sig)`. "No `await` between
  them" is true and is not the same as "no window": the child is a separate process that runs from the moment
  `spawn()` returns. The autostart test waits for the stub's `started` marker and then sends SIGTERM.
* **Observed (control).** `NODE_OPTIONS=--require delay-pidfile.js`, which stalls only the `gateway.pid` write by
  300 ms, running only the `deliberate SIGTERM` test of `autostart.test.js`:

  | Gateway code | pid-file write stalled | Result |
  |---|---|---|
  | `origin/dev` | 0 ms | pass |
  | `origin/dev` | 300 ms | **fail: `serve must forward the signal ... (got signal SIGTERM)`**, the CI message |
  | this change | 300 ms | pass |
* **Inferred.** That the two CI occurrences were this race. Same message, 57 ms (one 50 ms poll of the test),
  no trace.

## The fix

1. `cli/src/gateway.js` `serve()`: the SIGTERM/SIGINT/SIGHUP forwarders are registered **before** `spawn()`.
   A signal that arrives while there is no child is remembered and passed to the child as soon as it exists.
   If `spawn()` throws, the forwarders are removed.
2. `cli/test/gateway.test.js`:
   * the `4242` pid becomes `DEAD_PID` (`2147483646`, above every `pid_max`);
   * a file-wide **tripwire**: for a pid this file did not spawn and an OS could allocate, `process.kill(pid, 0)`
     answers "alive" and a real signal is recorded and not sent. The file's `afterEach` fails the test that
     aimed it and names the pid and the `stop() <- restart()` frames. This makes the CI outcome
     deterministic on every machine, so the next test that records a small pid cannot pass on a laptop and
     fail one run in fifteen on CI;
   * `serve() registers its signal forwarders BEFORE it spawns uvicorn...` (Family A, delivers the signal from
     inside `spawn()`);
   * `the stranger-signal tripwire records ...` (the tripwire fails when it should).

## Tests, and whether they can fail

Run through `heavy-run --local`, `node --test test/gateway.test.js`:

| State | Result |
|---|---|
| This change | 64 tests, 64 pass |
| `4242` put back, nothing else changed | 63 pass, **1 fail: `restart() keeps polling ...`**, message `SIGTERM -> pid 4242, from at stop (gateway.js) <- at Object.restart (gateway.js)` |
| `origin/dev`'s `gateway.js`, this change's tests | 63 pass, **1 fail: `serve() registers its signal forwarders BEFORE ...`** |

Blast radius (importers of `gateway.js`, computed with grep: `gateway`, `autostart`, `freshness`, `install`,
`cli_help`, `stop_trippin`, `parity_gate_launcher`, `period_parity_gate` tests): base `origin/dev` archive
230 of 230 pass, this change 232 of 232 pass (the two new tests). Six full-suite runs of the earlier tree at
`--test-concurrency=3` on macOS produced no SIGTERM signature; they do not test the fix, because the hazard
needs a live process on the pid and a Mac never has one at 4242.

## Failure share, before and after

Sample: the last 200 `CI` runs (2026-08-10 to 2026-12-21 03:06 UTC). 105 failed. The August job logs have
expired, so their CLI step is unknown. In the dense window (12-20 22:44 to 12-21 02:54) the CLI step ran 165
times and failed 21 times.

| The 21 failed CLI steps | Runs | Per CLI-step run |
|---|---|---|
| B, process killed by SIGTERM | 12 | 7.3% |
| A, `serve` race | 2 | 1.2% |
| Deterministic code failures (rubric parity gate 5, `GATE 2 ... mutation target moved` 2; a third `GATE 2` run also had a B kill and is counted under B) | 7 | not flaky |

The last 40 failed `CI` runs (12-21 00:21 to 02:39 UTC): Playwright E2E 27 (K2 to K4), **B 10**, **A 1**,
Gateway pytest 1, other 1. So B was a quarter of the recent failed runs.

**After: not measurable yet. N = 0 runs on a tree with this change on `dev`.** At 7.3% a run, 40 clean CLI-step
runs in a row would happen by chance 4.9% of the time, so 40 is the count to wait for. Any SIGTERM-signature
failure after this merges falsifies "`gateway.test.js:1226` was the only sender" and should be traced with
PR #14's diagnostic.

## What was not established

* Whether the flake predates 12-20. The only earlier CLI-step history with logs is 4 green runs on 12-15 and
  12-16 (a different image, `20261129.15.1`); the August runs' logs have expired. At 7.3% a run, 4 green runs
  happen 74% of the time by chance, so nothing follows from them. All 165 runs in the dense window used one
  image (`ubuntu-26.04` `20261214.36.1`, runner `2.338.2`), so the image does not separate failed from passed.
* Signals sent by anything the preload cannot see: a shell `kill`, a Python process, the runner or the VM. The
  enumeration also ran only on macOS, so a Linux-only or Windows-only branch was not exercised.
* Windows: `process.kill` there maps SIGTERM to a hard terminate; the tripwire passes through for pids at or
  above `pid_max` and was not run on Windows.

## Residual risk in `serve()`

A signal that arrives before `serve()` runs at all (node start-up, module load, the two guard probes) still
meets the default action. No child exists then, so nothing is orphaned; the supervisor sees a signal exit.
