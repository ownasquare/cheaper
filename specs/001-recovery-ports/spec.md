# Recovery ports: remaining old branches (2026-12-22)

Inputs: `docs/alignment/2026-12-22-recovery-ledger.md` and the old branches. Written by hand: `.specify/`
is not set up in this repository (running its `init` downloads external code and adds scaffolding, left to the
owner). Clarify, checklist, analyze and converge were not run as separate Spec Kit steps.

## Outcomes
1. `report` and `estimate` commands. Done (`e0ac0ab6`).
2. OpenRouter, Hugging Face and TGI mounts; unknown prices are never shown as $0.
3. Harness detection and one compaction threshold, only where dev lacks them.
4. Local dashboard and API use without a login token; Host and Origin checks stay.
5. `cheaper desktop` launches the app in `../cheaper-desktop`. No duplicate app.
6. Rubric/router agreement test, only if the rubric is still stale.

Out of scope: `router.decide`, production deploys, npm publish.
