# Tasks (none run in parallel: shared files)

- [x] T1 report/estimate. `cli/src/{report,insights,estimate}.js`. Test `cli/test/{report,insights}.test.js`.
- [x] T0 five dev CI failures. `tests/ci_budget.py`, `test_skeleton_measure.py`.
- [ ] T2 providers. `app.py`, `provider_prices.py`, `pricing.py`, `metrics.py`, `peek/*`. Test `test_providers.py`,
  `provider_prices.test.js`, every test importing `app` or `pricing`. Done: green and on origin/dev.
- [ ] T3 harness coverage. `harnesses.js`, `compaction.js`. Test `harness_coverage`, `compaction` tests.
- [ ] T4 local no-token. `auth.py`, `app.py`. Test `test_auth_local.py`; every token route goes through `auth.check`.
- [ ] T5 `cheaper desktop`. `cli/src/desktop.js`. Test `desktop.test.js`; paths checked against `../cheaper-desktop`.
- [ ] T6 rubric test. Test `rubric_router_agreement.test.js`, or record dropped in the ledger.
