# `sync-prices.js`: read the Python child's stdin as UTF-8 (the K1 defect, second site)

**Date:** 2026-12-21 · **Branch:** `fix/sync-prices-utf8-stdin` · **Files:** `cli/scripts/sync-prices.js`, `cli/test/sync_prices_stdin.test.js`

Labels: **observed** = a command's output; **inferred** = reasoning without a control.

## What and why

* **Source of the item.** The alignment board lists "`sync-prices.js:276` reads stdin with the locale code page" as
  open and not started (decide-path owner's row, "Open, nobody started").
* **Observed.** `pyAnswers()` sent its probe ids to a Python child as UTF-8 and the child read them with
  `sys.stdin.read()`, which decodes with the process's locale code page. K1 (`6ab35bd`) fixed the identical line in
  `check-policy-parity.js`; a repository search for `sys.stdin.read` found this as the only other occurrence.
* **Why it was latent.** Every probe id was ASCII, so the code page made no difference. **Verified:** with
  the fix absent and `PYTHONIOENCODING=cp1252`, the unmodified gate passed. It stops being latent the first time a
  non-ASCII id is added to the catalog or the probe list, and then only on a Windows runner.

## What changed

* `pyAnswers()` now reads `sys.stdin.buffer.read().decode("utf-8")`.
* `parityProbes()` gains two non-ASCII ids that must resolve to nothing: `claude-opus-5` plus a no-break space, and
  `cl` + `a` with an acute accent + `ude-opus-5` (written as `\u` escapes so the source stays ASCII). Without them the
  fix has nothing to decode and the regression cannot be shown. They also extend the cross-runtime check to Unicode
  ids, the class of input K1 found the two runtimes can disagree on. **Observed:** in the default environment both
  runtimes agree on them (115 ids agree).

## Tests

* `cli/test/sync_prices_stdin.test.js` runs the real `sync-prices.js --check` with `PYTHONIOENCODING=cp1252
  PYTHONUTF8=0`, which reproduces the Windows code page on any OS, plus a default-environment run that also asserts
  the two probes are present (so the cp1252 test cannot pass over ASCII-only input).
* The red/green evidence is in the commit and PR text, not here: it was produced by mutating this change after the
  commit.

## Not verified

* **The Windows runner.** This was reproduced with a forced code page on macOS, not on `windows-latest`; the PR's
  `CI (Windows)` run is the real check, and whether that job runs `sync-prices.js` at all was not read.
* No non-ASCII id exists in the real catalog, so nothing user-visible changes today.
