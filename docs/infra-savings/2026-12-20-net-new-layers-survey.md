# Net-new layers: survey, collision rules and premise checks

Written by the dispatching thread on 2026-12-20, before the six sub-threads started. Spec:
`docs/infra-savings/2026-12-20-net-new-layers-spec.md`. Labels: **observed** means read on
`origin/dev` `8caabe6`; **inferred** means not yet checked, so verify it in your step zero.

## 1. Where a layer can plug in (observed)

- `messages()` in `cli/assets/gateway/app/app.py` already calls two request seams, in this order:
  `layers.apply_request(body, headers, *, cfg, family, session, model, record_event)` (trimming), then
  `more_layers.apply_more(body, headers, *, req_headers, session, model, record_event, family, env)`
  (hoist, delta, budget, prefetch). Both return `(body, headers, on_complete)`; `on_complete(usage)` runs
  after the provider answers. `apply_more` returns the caller's own objects unchanged for any family
  other than `anthropic` and for a non-dict body.
- `layer_kit.py` holds the mode switch (`off | shadow | on`, default off), `CHEAPER_LAYERS_DISABLE`, the
  per-request header `x-cheaper-layers-off`, `LayerEvent`, an overhead timer and
  `LATENCY_BUDGET_MS = 200.0`. `layer_mode()` returns `off` for any name not in `layer_kit.LAYERS`, so a
  new layer is invisible until its name is added to that tuple.
- `_fwd_headers` strips every `x-cheaper-*` header, so per-request markers must be read from
  `req_headers`, not from the upstream header set.
- Events go to the `layer_events` table through `record_event`; `GET /api/v1/layers` is token-gated and
  read-only and exposes counters and events. `features.py` (PR #24, merged as `8caabe6`) is the admin
  switchboard behind `GET/PUT /api/v1/features`: a `FEATURES` tuple of frozen `Feature(id, label, group,
  summary, states, env, live, wired, proof, docs)` rows. A `live=True` row works because
  `layer_kit.layer_mode` reads `effective_env()` on every request.
- The gateway is a proxy. It has no local model runtime, no embedding store and no semantic cache
  (the six-layer feasibility doc, `docs/infra-savings/2026-12-21-six-layer-feasibility.md`, lists the
  same gaps). Anything that needs one is phase two by the owner's own rule.

## 2. Shared lines, and how to avoid colliding

Six threads run at once. These are the only places two of them can touch the same bytes.

| Shared place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add exactly your own name, one name per line. Do not reformat the rest. On a conflict, rebase onto what landed first and keep both. |
| `more_layers.apply_more` | Layers 1, 2 and 3 are body transforms and each adds one stage. Fixed order: rewrite, tool subset, prune, then the existing hoist, delta, budget. Land your library and tests first, the wiring as its own small PR, rebased on `origin/dev` right before it. |
| `features.py` `FEATURES` tuple | Append one `Feature(...)` row for your layer, in the same PR as the layer. Use `wired=False` until something calls it (a switch for an uncalled layer does nothing and is refused), and `proof=` must say what is not measured. Owner's 2026-12-20 rule: every net-new token-saving feature gets an admin on/off control. |
| `app.py` handlers, `_forward` | Board hard rule 1: the decide-path owner is `local_10d3b300`. Do not edit them. Deliver a `git apply` patch plus a cover note under `docs/infra-savings/`, the way the earlier seams did. |
| `cli/src/peek/tagline.js`, `dashboard.html` | Do not edit in v1. Log distinct `layer` names in `layer_events`; one follow-up wires the categories into the tagline and dashboard once two or more layers log cleanly. |
| `docs/alignment/...board.md` | Add and update only your own row. Commit that file alone. |
| `router.py`, `fingerprints_*.py`, effort code | Never edit. Choose models only by calling the router's existing public functions or reading the catalog. |

## 3. Rules every layer follows

1. **Prefix stability.** Provider prompt caching is prefix-based (inferred: tools, then system, then
   messages; confirm against `cache_prefix.py` and the provider docs). The client re-sends its original
   history every turn, so a layer that changes the request must produce the same output for the same
   input on every later turn of the session (memoize by content hash), or it moves the cached prefix
   and costs more than it saves. Observed on the board: cache reads are 98.2% of input tokens and
   76.3% of input spend.
2. **Net accounting.** `tokens_avoided` is net of any cache write or miss the change causes, like
   `net_cache_estimate` in `more_layers.py`. A net loss goes in `tokens_spent`. An estimate names its
   basis; a figure the gateway did not measure is stored as unknown.
3. **Shadow first.** `shadow` records what the layer would have done and never changes the request. It is
   also the control group. Nothing defaults to `on`.
4. **Never raise, fail closed.** A fault leaves the caller's own body unchanged and is counted.
5. **Latency.** p95 under 200 ms on the critical path, measured with the `layer_kit` timer, reported.
6. **No prompt text stored.** Ledgers, counters and logs hold counts, hashes and sizes, never content,
   except the before and after token counts the spec asks for.
7. **Per-request markers** (proposed names; reuse an existing header if one exists): `x-cheaper-literal`,
   `x-cheaper-urgent`, `x-cheaper-latency-sensitive`, `x-cheaper-always-tools`.
8. **Honest results.** Report what you measured against the real ledger or the traffic analyzer
   (`scripts/traffic_analysis.py`), not what the spec expects. A layer whose ceiling is near zero is
   written up as such and stays off.

## 4. Premise checks for step zero (all inferred until you check them)

- **Rewrite.** No local model runtime exists, so v1 is the rule-based compressor. Rewrite only the
  user's own text blocks, never `tool_result` blocks, code fences, paths or quoted errors. The rewrite
  must be memoized (rule 1 above) or the history the client re-sends no longer matches the cached prefix.
- **Tool subset.** `tools` sits at the front of the cached prefix, so a subset that changes between turns
  invalidates everything after it. It likely has to be sticky for the session, or change only when the
  cache is already cold. Claude Code may already defer tools, which lowers the ceiling. The spec's
  "model requests a missing tool" cannot be seen by the gateway as a tool call, since the model can call
  only tools it was sent; define a sound miss signal or say there is none.
- **Prune.** Dropping a middle turn moves the prefix, and provider-native `context_management` already
  does the clearing for the trim layer. Prune only when the cache is cold (inter-call gap past the TTL)
  or with memoized, append-only decisions.
- **Race.** The input is billed for both models whether or not one is cancelled, and each model has its
  own cache, so a race starts at more than the baseline. A quality check on "completeness" needs the
  full answer, so the loser has already generated most of its output. Produce a cost model with real
  prices first; "no-go" is an acceptable result.
- **Pattern cache.** "The model and effort that worked" is routing input, which is out of scope: record
  it as advisory data only, never apply it. Reuse the privacy design of `learning_store.py` (hashes and
  sketches, a 0600 database, no text). Needs the owner's privacy sign-off before anything is stored.
- **Scheduler.** Rate-limit headroom is visible only in upstream response headers. "Switch to a cheaper
  model" is a routing decision; use the router's public API. A mid-stream abort plus retry pays twice.
  v1 is observe-only plus a pure decision library; acting on a request is a handler seam (rule 1).

## 5. Definition of done for each thread

- Step zero doc, then code, tests that fail without the change, and a mutation check.
- A doc in `docs/infra-savings/` that records what it does, why, what it affects and what is unverified.
- **Landing (corrected 2026-12-21; the first version of this line said PR-only and was wrong).** The
  owner's standing "Immediate Dev Checkpoint Rule" governs: as soon as source, tests and docs are
  written, commit them with explicit paths and land them on `origin/dev` (merge `origin/dev` into your
  branch, then `git push origin <branch>:dev` as its own call). Run no test, mutation check or other
  proof until all of the work is on `origin/dev`; then run it at that exact commit and land any fix the
  same way. Open a PR only if something is left for it to carry. A guard that refuses a push to `dev` is
  a stop and a report, never a workaround. A layer whose measured ceiling is near zero lands its
  library, tests and docs but not its wiring; the owner decides on the wiring.
- Gateway pytest runs through heavy-run with `--local --reason` (the remote hosts lack pytest).
- Your own board row, a Process-deviation row for any lock-step phase you skip, and your worktree removed
  after your branch is contained in `origin/dev`.
