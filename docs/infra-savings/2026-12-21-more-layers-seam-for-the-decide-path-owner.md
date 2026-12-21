# The "more" layers behind the seam: a patch for the decide-path owner

Date: 2026-12-21. Branch: `wt/more-layers-seam` (pushed to `origin`, **not a PR against `dev`**). Board rule 1
gives the router decide path, and its callers, one owner, `local_10d3b300`; every other thread submits a patch.
This document is that patch's cover note. It follows the shape of
`2026-12-21-seam-for-the-decide-path-owner.md` (the trim seam, PR #10).

## The patch

Three hunks in `cli/assets/gateway/app/app.py`, 11 added lines, all in or beside `messages()`:

1. `import more_layers`, after `import meta_gateway`.
2. Right after the trim seam, before `new_raw = json.dumps(up_body).encode()`:
   `up_body, headers, _more_done = more_layers.apply_more(up_body, headers, req_headers=request.headers,
   family="anthropic", session=session, model=decision.model, record_event=METRICS.record_layer_event)`.
3. Second line of the `_record` closure, after `_layers_done(u)`: `_more_done(u)`.

One new module, `app/more_layers.py` (150 lines), and four test files. `decide`, the fingerprints, effort
selection, the `x-router-*` headers, the routing row, the bypass path and the non-JSON path are not touched.
`body` is never rebound (the review finding of PR #10): the edit lives in `up_body`, so the Meta quota fallback
keeps the caller's own body. `chat_completions()` is not edited.

## What the seam covers, and what it does not

| Layer | In this seam? | Why |
|---|---|---|
| hoist, delta | yes | each adds one `cache_control` breakpoint; run through `cache_prefix.run_cache_layers` |
| budget | yes | appends one brevity sentence to the last user turn of a tool-free request |
| prefetch | yes, observe-only | classifies and scores its own prediction; never changes the body, never fires |
| cascade, decompose | **no** | they replace the upstream call and return a response of their own; a body transform before `_forward` cannot host them |

Everything is off unless `CHEAPER_LAYER_<HOIST|DELTA|BUDGET|PREFETCH>` is `on` or `shadow`. With all four off the
call returns the caller's own `body` and `headers` objects and a no-op callback after four environment reads: no
analysis, no counters, no allocation beyond the tuple.

## Three things the seam has to get right, and how it does

- **Original headers.** `_fwd_headers` strips every `x-cheaper-*`, so the call takes `request.headers`. Without
  that, `x-cheaper-layers-off` and `x-cheaper-output-budget` would silently never arrive. A route test sends
  the header and asserts the layer stood down, and that the header is not forwarded upstream.
- **Order: hoist, delta, then budget.** The cache layers digest the client's original turns, and a breakpoint
  lands on the client's block with the hint after it, in the uncached tail. The other order would hash our own
  hint into next call's comparison and put the marker on the hint. A test runs three calls and checks the third
  is still a pure append.
- **Trim.** A `context_management` edit invalidates the cached prefix, so when one is on the body (ours or the
  harness's) the cache layers stand down and count `more.cache_skipped_trim_active`. Budget is unaffected.
  Stacking the two is **unverified** and not done until someone measures it.

## What is recorded

Every decision is counted in `more_layers.COUNTERS` (its own `layers.Counters`, so `test_layer_seam.py`'s exact
count assertions on `layers.COUNTERS` are untouched). A `layer_events` row is written only for delta and hoist,
only when the provider reported usage (`usage_source == "body"`, status 200), and only from a call the layer
marked: `tokens_avoided` is the NET estimate (0.9 x cache read, minus 0.25 x 5-minute write, minus 1.0 x 1-hour
write), `token_class="in_tok"`, `basis="net_cache_estimate"`. A net loss is written as `tokens_spent`. When both
cache layers marked the same request the later one (delta) carries the row, because one response's cache read can
be credited once; hoist still counts `observe_shared` and updates its own self-disable. budget and prefetch claim
no saving, so they write no row. These are estimates in a table whose trim rows are provider-reported gross
figures; the `basis` column is what tells them apart, and a consumer that sums `tokens_avoided` across layers
without reading it is adding two different things.

## Evidence

EVIDENCE-PLACEHOLDER

## Conflicts

`git merge origin/dev` into the branch was clean (`d18b7ec`). PR #11 (layer 3 shadow sentinel) edits
`_SseUsageSniffer` and `_forward`, not `messages()`, so there is no textual overlap with these hunks. Any other
thread editing `messages()` will conflict at hunk 2 or 3, as the trim seam's note already says.

## Rollback

Revert the three hunks, or leave the four flags unset. With every layer off the call hands back the caller's own
objects, so there is nothing to clean up. `layer_events` rows already written stay (they are honest about their
basis).

## Decisions for the owner

1. **Land it, or hold.** Expected benefit on harness traffic is small (feasibility doc section 4): Claude Code
   already caches, and it always sends `tools`, which budget skips. The patch is worth landing for what `shadow`
   would measure, not for a saving it can claim today.
2. **Shadow first.** Set `CHEAPER_LAYER_*=shadow` for a week: the shadow group is the control for hoist, delta and
   budget, and prefetch's miss rate says whether its predictions are worth anything.
3. **cascade and decompose** stay libraries. They need a call site that owns the upstream call; none exists, and
   no known harness sends the tool-free, non-streaming, opt-in requests they accept.

## Lock-step record (sprint-reporter)

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter | done | the request and the feasibility doc, section 6 item 1 |
| backlog-groomer | done | the board row and this document's decisions |
| sprint-planner | done | scope fixed to the four body-transform layers before writing code |
| dev-implementer | done | `more_layers.py`, the three hunks, four test files |
| reviewer | **not run** | author only; the decide-path owner's review is the open gate |
| qa-runner | done, scoped | tests and mutants above, with what they did not cover |
| reviewer-qa | **not run** | no independent review of the test selection or the mutants |
| uat-releaser | N/A | not merged, not deployed, every layer off by default |
| auditor | partial | documentation lane only: sources and gaps named in each doc; no separate audit pass |
| sprint-reporter | this table | the only record that the lock-step ran, including what did not |

Team manifestos read for this ask: `operations` (runbooks, rollback, status) and `quality` (shift-left tests, no
manual gates). They are Beladed-wide documents; this repository's own governing document is the alignment board.
