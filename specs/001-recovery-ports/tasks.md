# Tasks (none run in parallel: shared files)

- [x] T1 report/estimate. `cli/src/{report,insights,estimate}.js`. Test `cli/test/{report,insights}.test.js`.
- [x] T0 five dev CI failures. `tests/ci_budget.py`, `test_skeleton_measure.py`.
- [ ] T2 providers. `app.py`, `provider_prices.py`, `pricing.py`, `metrics.py`, `peek/*`. Test `test_providers.py`,
  `provider_prices.test.js`, every test importing `app` or `pricing`. Done: green and on origin/dev.
- [x] T3 harness coverage. `harnesses.js`, `compaction.js`. Test `harness_coverage`, `compaction` tests. (2026-12-26: passed, see below)
- [ ] T4 local no-token. `auth.py`, `app.py`. Test `test_auth_local.py`; every token route goes through `auth.check`.
- [ ] T5 `cheaper desktop`. `cli/src/desktop.js`. Test `desktop.test.js`; paths checked against `../cheaper-desktop`.
- [x] T6 rubric test. Test `rubric_router_agreement.test.js`, or record dropped in the ledger. (2026-12-26: passed, see below)

## Status 2026-12-26 (read, not assumed)

The ports of T2 to T6 are on `origin/dev` (files compared by content against the old lane heads, the recovery ledger's
"Outcome of the ports" table agrees). Tests run through heavy-run on this Mac at `origin/dev` `fffee928` (explicit
paths): 14 `cli/test` files (`report`, `insights`, `provider_prices`, `harness_coverage`, `compaction`, `compact`,
`desktop`, `rubric_router_agreement`, `launch_open_url`, `stop_trippin`, `thrift_hooks`, `thrift_budget`,
`peek_adapters`, `reports`): **154 passed, 0 failed**; 5 gateway files (`test_providers`, `test_auth_local`,
`test_auth`, `test_metrics`, `test_router`): **286 passed, 1 warning**.

Left unticked because part of the task's own "done" test was not run:
- T2: "every test importing `app` or `pricing`" was not run (five files only).
- T4: that every token route goes through `auth.check` was not checked.
- T5: the paths in `desktop.js` were not checked against `../cheaper-desktop`. The desktop agent's screenshots
  (2026-12-26) were taken from a separate desktop checkout and do not test that.

Also not ported, by decision: `wt/gateway-optimizer` and `wt/gw-safeguards` (board decision log, 2026-12-21).
The clean-install acceptance run, listed as not ported in the ledger, is ported: `docs/release/2026-12-26-acceptance-run-port.md`.
