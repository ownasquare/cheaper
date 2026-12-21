# K1: the Windows routing-policy parity gate disagreed because the gate mis-decoded its own input

Board row K1 (`docs/alignment/2026-12-20-thread-alignment-board.md`): `node scripts/check-policy-parity.js --check`
failed on `CI (Windows)` (job "Python launcher + portable parity gates (windows-latest)") on every sampled `dev`
run, 418 decisions in six shapes (246x `js=opus vs haiku`, 64x `js=sonnet vs haiku`, 63x, 19x, 19x, 7x).

## Cause (observed, then reproduced with a control)
- The gate sends its prompt corpus to Python as UTF-8 on stdin. `PY_ANSWERS` read it with `sys.stdin.read()`, which
  decodes with the process locale code page. A stock Windows runner is cp1252, so every non-ASCII byte arrived as
  mojibake. The corpus deliberately contains non-ASCII prompts (`élock the door`, `naïve deadlock in the café`,
  `ロック security review`, `contract 🔒 audit`, and `thread<NBSP>audit`).
- Mojibake is not neutral: UTF-8 NBSP (`C2 A0`) decodes to U+00C2 + NBSP, and U+00C2 is a LETTER. So
  `thread<NBSP>audit` reached `router.py` as `thread<U+00C2><NBSP>audit`, the word boundary after `thread` was gone,
  and Python answered haiku where JavaScript, reading the true text, answered opus. That is the top shape and the
  example the CI log prints (`prompt="thread audit"`; the NBSP is invisible). `élock` fails the other way
  (U+00C3 U+00A9 creates a boundary): the two `js=haiku vs opus|sonnet` shapes.
- **Reproduced without Windows:** on the unfixed tree, `PYTHONIOENCODING=cp1252 node cli/scripts/check-policy-parity.js
  --check` reports `418 of 170400 decisions disagree` in the same six shapes with the same per-shape counts as the CI
  log (246/64/63/19/19/7). The same tree with the default environment agrees on every decision (the control). The
  corpus is larger now than in the CI run (170,400 vs 162,000 decisions) and the count is still 418, because the
  added prompts are ASCII.

## Fix
`cli/scripts/check-policy-parity.js`, `PY_ANSWERS` (the `payload = json.loads(...)` line, ~line 317): read stdin as
bytes and decode UTF-8 (`sys.stdin.buffer.read().decode('utf-8')`). The comparison, the corpus and the exclusions are
untouched ("exclusions: none"). stdout needs no change (`json.dumps` escapes non-ASCII). The comment block above the
line is ASCII-only and backtick-free on purpose: the whole script is a JS template literal passed to the interpreter
with `-c`.

## Test and proof
- `cli/test/policy_parity.test.js`, `the gate agrees under a Windows-style cp1252 Python stdin (K1)`: runs the gate with
  `PYTHONIOENCODING=cp1252 PYTHONUTF8=0` on any OS and asserts exit 0. Mutation: reverting the fix line turns it red
  (observed: exit 1, 418 mentioned); restored and green.
- observed (local, heavy-run): gate exit 0 with the default environment and under cp1252 (170,400 decisions agree);
  `policy_parity.test.js` + `peek.test.js` 119 pass / 0 fail.
- **unverified until the PR's `CI (Windows)` run:** that the real windows-latest job now passes. cp1252 is the
  mechanism reproduced, not a Windows run.

## Not in scope / follow-up
`cli/scripts/sync-prices.js:276` has the same `json.loads(sys.stdin.read())` shape for a list of model ids. Those are
ASCII catalog ids, so it is not failing, but it would break the same way if a non-ASCII id were ever sampled. Left
alone: K1 is the routing-policy gate only.
