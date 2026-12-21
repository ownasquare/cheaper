# CI: whole `node --test` files killed by SIGTERM (diagnostic, not a fix)

**Date:** 2026-12-21 · **Branch:** `ci/sigterm-diagnostic` · **Files:** `scripts/ci-trace-signals.sh`, `scripts/ci-signal-report.js`, `cli/test/ci_signal_report.test.js`, `.github/workflows/ci.yml`

Labels: **observed** = a command's output; **inferred** = reasoning without a control.

## The symptom

* **Observed.** On the `CI` workflow's `CLI test suite` step, a whole test FILE's process was killed by
  `SIGTERM` in five runs between 01:10 and 01:57 UTC on 2026-12-21: `html.test.js` (`5b871d1`),
  `inject_tagline.test.js` (`9f61ed7`, `428cf17`) and `install.test.js` (`853e7bb`, and the push run of `e18e4f9`).
  The TAP shows `failureType: 'testCodeFailure'`, `exitCode: ~`, `signal: 'SIGTERM'`, `duration_ms` 350 to
  500, about 8 to 10 s after the step started. Nothing in the log says who sent the signal.
* **Observed.** The same commit `e18e4f9` passed in its `pull_request` run (710 of 710 Node tests, Playwright
  577 passed) and failed in its `push` run, so the failure is not a property of the code.
* **Observed.** It is one failure family among several on those runs: of 12 failed Linux runs in that hour,
  8 failed in the Node step (5 with this signature, 3 other tests) and 4 in Playwright.

## What was tried, and what it ruled out

* **Not reproduced.** 15 runs of `gateway`, `html`, `inject_tagline` and `install` together and 4 full
  `node --test test/` passes at `--test-concurrency=1` (the default on a 2-vCPU runner) produced zero
  signal kills on macOS. Two other failures did appear locally and are different: `inject_tagline.test.js:78`
  timing out near 8 s under load (about 4 in 15), and `store.test.js:1092` ("CONCURRENT MUTATORS", `37 !== 40`,
  4 of 4), which the alignment board already lists as failing before any change.
* **Correction (2026-12-21), superseding two inferences I first wrote here.** I inferred that `stop()` could not
  signal a test process because it signals only a pid whose process-table entry matches `uvicorn|app:app`. **That was
  wrong:** the sibling investigation in PR #18 found that `gateway.test.js` (`restart() keeps polling while the
  port frees SLOWLY`) recorded the made-up pid `4242` and **stubbed that process-table check to say "gateway"**, so
  the real `stop()` sent `SIGTERM` to whatever owned pid 4242 on a CI VM (11 of 21 failed CLI steps, by their
  classification). I also guessed the sender was probably "a leftover from an earlier file, the runner, or the VM";
  the first and third were not it. I did not read that test's stubbing, so I missed it. Their enumeration of every
  signal site and a live-process control are the evidence, not my reading.
* **What this diagnostic is for now.** PR #18 fixes that cause and records a falsifier: any SIGTERM-signature
  failure after it merges means the single-sender claim is false, and the strace trace is the tool to name the
  real sender. Until then this PR is insurance, not the investigation. Merge it or close it as the owner prefers.

## What this PR adds

`scripts/ci-trace-signals.sh` runs the existing `npm test` under `strace -f` recording only `execve`, `kill`,
`tkill` and `tgkill` (`--seccomp-bpf`, so only those syscalls are stopped on). strace prints each signal it
delivers with the sender (`si_pid`), so one traced occurrence names the sender and what it was running.
`scripts/ci-signal-report.js` turns the trace into one answer and a `::warning` annotation per killed test
file; the raw trace is uploaded as `cli-signal-trace` when the CLI step fails.

**It changes no result.** The step keeps its name and `npm test`, and the wrapper `exec`s it, so the exit status
is the command's own. If strace cannot be installed (`sudo apt-get`) or rejects the flags, the same command runs
untraced. The report step always exits 0. There is no `continue-on-error` and no `|| true`, as `ci.yml`'s header
requires. Cost: the apt install on every run (not measured) and a negligible tracing overhead (not measured).

## Validation

* `cli/test/ci_signal_report.test.js`: 13 tests, all pass. They read hand-written strace lines in the documented
  format, **not** output captured from a real run, and check the wrapper's exit status, argument passthrough and
  usage error. Five mutants (ignore `si_pid`, drop `tgkill`, flag every death as a test file, swallow the exit
  status, drop arguments) each turn named tests red.
* **Observed in this PR's first real CI runs (`pull_request` 50716340190, `push` 50716335084; both green):**
  strace installed on `ubuntu-latest` and accepted the flags ("tracing signals and exec to ..."), and the parser
  read real trace output: 5,042 and 5,095 lines, 75 and 105 kill-family calls, 93 and 98 processes killed by a
  signal (the suite's own fakes). Neither run hit the flake, so **no test file was killed and no sender has been
  named yet**.
* **Gap found by that run, then closed:** "no test file was killed" could not be told apart from "the parser never
  recognised a test-file process". The report now prints `test-file processes recognised in the trace: N` and
  warns when it is 0 despite a non-empty trace (2 tests).
* **That control then fired on real CI (runs 50717852607 and 50717849842, both green): N was 0 in about 5,050
  trace lines.** So the first version of this diagnostic could never have named a test file. **Inferred cause,
  not yet confirmed:** strace cuts every string at 32 characters by default, which truncates
  `.../cli/test/install.test.js`. The wrapper now passes `-s 512`, and the report prints up to four raw `execve`
  lines mentioning "test" whenever it recognises none, so the next run shows the real format either way.
  **Confirmed on the next real run (`push` 50719499200, green, commit `f42e1c9`): N went from 0 to 29** across
  5,116 trace lines (80 kill-family calls, 99 signal deaths, all of them the suite's own fakes; no test file was
  killed in that run). That is observed; the string-truncation explanation is now supported by the effect of the
  fix, not by a look at the trace.
* **Still unverified:** that strace's `--- SIGTERM {... si_pid=N ...} ---` delivery lines parse as written. No
  real trace containing one for a test file has been seen; the parser's reading is only tested on hand-written lines.

## Removal

Delete the wrapper call, the two steps and the three files once the sender is named and the cause is fixed. This
is a diagnostic, not a feature.
