# Thread wrap-up, 2026-12-24

The owner asked on a voice call for finished threads to be archived, stale branches removed, and waiting questions decided
in favour of the simplest option with no lasting downside. Decisions made by the watchdog session:

| Question | Decision |
|---|---|
| Layer 5 identical-request collapsing | Do not extend it. Its code is on `dev`; leave it off. |
| `if_else_simplify` leaving large blocks unchanged | Accept what landed (`1451e5a3`). |
| Price used for code-layer savings | Use the cache price (lower, so savings are not overstated). Not yet implemented. |
| Gen-set dollar figures | Treated as covered by `6a04f269`. Not verified per layer. |
| Prompt text on disk | No. Counts only. |
| Watchdogs | Stay on. |

Left for the owner because they cannot be undone: rewriting history again for `634dc4da` and `acc7c68e`, the GitHub
Support cache purge, and deleting the pre-rewrite rollback bundle.

Not done: structured-output (`local_2988105e`) and concat-set test proof (`local_91d253c8`).

Branches kept: `wt/gateway-optimizer`, `wt/gw-safeguards` (earlier owner decision: reuse as source), `wt/dashboard-proof`
(acceptance tests not on `dev`), `wt/analytics-basis-header-proposal`, `wt/t003-machine` (recent), `wt/harness-thrift`
(uncommitted work).

## Deleted local branches (tip, for recovery while git keeps the object)

- `claude/layer-ast-diff-4c8903` 95a5c329
- `claude/layer-stop-extend-92e33f` bfc60bd6
- `claude/nostalgic-allen-d94ba9` ae43376c
- `sc-rebased` 0eb8eec3
- `tmp/all-layers-ledger2` 643d2f4c
- `wt/layer-savings-ui` 8d09aaf4
- `wt/layers-c-depth-limit` 02c14980
- `wt/fix-store-test` bc8dde5d
- `wt/fix-sync-prices-utf8` fc280aec
- `wt/report-insights` 694168ec
- `wt/terminal-report` 25da3032
- `wt/savings-audit` 00b0c2a0
- `wt/plugin-followups` 192eeed3
- `wt/harness-coverage` 336db0a2
- `wt/provider-coverage` 15af12d4
- `wt/desktop-app` a68c9763
- `wt/router-v2-qwen` 58bde807
- `wt/analytics-v1` 19abfa9d
- `fix/e2e-debt-k2-k4` 756ea6ba
- `ci/sigterm-diagnostic` 5bac8bab

Earlier the same day, also deleted: eleven pre-rewrite branches and eight branches already merged into `dev`.
