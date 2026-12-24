# Layer build playbook: how a token-saving layer is added to the gateway now

Written 2026-12-21 by the all-layers orchestrator thread. Reference implementation: commits `686cbbf`/`d24790a` (engine) and
`4681aae` (six chain layers and the catalog). Ledger of all 186 layers: `2026-12-21-all-layers-ledger.md`.

## The three kinds of layer, and the one table that registers them

`cli/assets/gateway/app/layer_catalog.py` holds ONE row per layer: `id` (= module name), `label`, `group`, `summary`, `spec`, `kind`, `doc`.
`layer_kit.LAYERS` and `features.FEATURES` are built from it, `more_layers.apply_more` runs every non-off catalog layer in one stage
(after resize, before the cache layers) by calling its module's `pre_forward(body, provider=, headers=, session=, sink=, env=, model=)`
and the Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from the same row. So adding a layer
is: a module, a catalog row, a doc, a test file. Never edit `LAYERS`, `FEATURES` or `apply_more` for an ordinary layer.

- `kind: "code"`: a pure rewrite of the Python in fenced blocks. Use `code_layer.CodeLayer(name, transform, needles=..., min_block_chars=...)`;
  the transform is `src -> (new_src, edits, skipped)`. Examples: `chain_fold.py` with `lstrip_collapse.py` (thin module). Edits are exact-span
  text edits located with `ast` positions and each is re-parsed and compared with the expected tree; never re-render with `ast.unparse`.
- `kind: "plan"`: a sampling-parameter planner. Shadow-first and write-gated exactly like `temp_adapt.py` and `presence_adapt.py` (read both):
  it records the value it WOULD set and writes nothing unless the caller passes the write gate, because the API rejects sampling fields on
  current models. `pre_forward` returns the caller's body.
- `kind: "advise"`: an advisory scorer over context blocks, tools or arguments. It records what it would drop, reorder or summarize
  (counts and sizes only) and never edits the request; the existing pruning layers stay the deciders.

## Rules every layer follows (spec sections 0 and 8, board hard rules)

Kill switch (`CHEAPER_LAYER_<NAME>` off|shadow|on, default off; `x-cheaper-layers-off`; `CHEAPER_LAYERS_DISABLE`), no routing, fingerprint,
effort or `decide` edits, no change to `app.py`, `router.py`, `fingerprints_*.py`, `cli/src/peek/tagline.js`, p95 overhead under 200 ms
(use `needles` so non-matching blocks cost one substring test), local only, fail closed, pure and memoized where the layer rewrites text,
savings are estimates with a named basis and are a separate category from routing savings. Never read `tool_result` blocks or assistant turns.

## Tests and docs per layer

One test file per layer or per family under `cli/assets/gateway/tests/`: the spec's own two tests (the construct is handled; the guarded
case is left intact), plus shadow/on/off through `pre_forward`, and for a rewrite an ORACLE (execute the original and the rewrite and compare
the value) instead of a hand-written expectation. Use `monkeypatch` to add the name to `layer_kit.LAYERS` only if it is absent. Do not run
pytest now: the owner ordered every layer implemented first. A doc per layer in `docs/infra-savings/2026-12-21-<slug>.md` (what, guardrails as
built, kill switch, honest numbers, tests, what it touches). Pinned tests that count `LAYERS` or `FEATURES` are repaired in the later test pass.

## Landing it (the owner's rule: commit and push the moment source, tests and docs exist, then move on)

Work in a sparse worktree: `git worktree add --no-checkout -B wt/<name> /Volumes/General-Cache/worktrees/ownasquare/cheaper-app/<name> origin/dev`,
then `git -C <wt> sparse-checkout set --cone cli docs scripts` and `git -C <wt> checkout`. Stage explicit paths only (never `git add -A`).
Commit, then in its own call: `git fetch -q origin dev`, `git merge --no-edit origin/dev` (never rebase), `git push -q origin wt/<name>:dev`; on a
non-fast-forward repeat the three. Read back `git log origin/dev -1`. Remove your worktree after the push (`git worktree remove <path>`; no
`--force`). Do not open a PR. The board gate (`docs/alignment/2026-12-20-thread-alignment-board.md`) needs a Read with a fresh offset/limit
inside lines 1 to 36 before any tool call but Read; never read lines after 36 (huge rows). A refused call ran nothing: retry it.
