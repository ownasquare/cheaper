# Reliability, storage and regression-gate fixes (2026-12-21)

Thread: reliability-gc (branch `claude/reliability-gc-2dc7cb`). Scope and gap ids come from the
readiness audit `gaps.md` (30 gaps, G01 to G30). Each section below says what changed, why,
what else it affects, the tests that prove it and what is still unverified. Evidence tags: **observed**
means I ran or read it at the commit named; **inferred** means not run.

Out of scope here and listed in the final report instead: owner decisions (signing and
notarisation, crash reporting, telemetry consent, hosted resources), the local learning model,
real model calls, spend, hosted deploys and `router.decide`.

## G23 - the gateway suite no longer reaches the real `~/.cheaper`

**What changed.** `cli/assets/gateway/tests/conftest.py` now redirects four more stores to the
scratch directory: `CHEAPER_CLUSTER_DB`, `CHEAPER_MEMORY_DB`, `CHEAPER_FEATURES_FILE` and
`CHEAPER_REWRITE_MEMO`. A new `tests/test_test_isolation.py` fails when a module builds a path under
the real home without being listed with its redirect.

**Why.** Observed at `bde2922`: `conftest.py` redirected five variables while ten modules build a
default path under `~/.cheaper`. A test that reaches the default `rewrite_memo`, `clusters.db` or
`memory.db` path can write the developer's real files (inferred from the code; I did not trace a
specific test). Another lane observed that a real `features.json` with a layer forced on makes
`test_layers_endpoint.py::test_the_body_shape_and_defaults` fail at `origin/dev`, and worked around it
by exporting `CHEAPER_FEATURES_FILE=/nonexistent` by hand.

**Affects.** Every gateway test run (the redirect is `setdefault`, so a caller that pins a variable
keeps its choice). No product code changed.

**Tests.** `tests/test_test_isolation.py`: three guards (every home-path module accounted for; every
listed variable points at scratch; every listed variable is read by its module).
