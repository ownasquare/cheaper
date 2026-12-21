# multi_probe: step zero

Written 2026-12-21 on `origin/dev` `0983df6` (fast-forwarded; the board moved several times while I read), before any
code. Spec: `2026-12-21-ast-diff-set-spec.md` section 3. **observed** = read or run in this session; **inferred** =
not checked. Module `cli/assets/gateway/app/multi_probe.py`, layer name `multi_probe`, phase two: this thread ends at a
feasibility doc and a shadow-only pure library and wires nothing.

## Result: GO for the feasibility doc and a pure library; NO-GO expected for any handler patch

Go for a library (leg selection, cost accounting, auto-disable state, a structural quality check, an eligibility plan)
and the feasibility doc with the cost model. The wiring patch is written only if the numbers say go. The structure
already points the other way, and the cost model (next doc) puts numbers on it: a probe can never cost less than the
cheapest single leg, so it can never avoid a token. It is a latency or availability hedge that has to stay inside a
15 % cost cap, and the only data in this repo that could price a pair of legs is incomplete.

## 1. Insertion point (observed, `0983df6`)

Line numbers below were read at `0983df6`. `git diff --stat` from there to the base this branch was rebased on is
empty for `app.py`, `metrics.py`, `router.py`, `fingerprints_meta.py`, `meta_gateway.py`, `cascade.py`,
`prefetch.py` and `more_layers.py`, so they hold on the final tree. `layer_kit.py` is the exception: registering
this layer made `LAYERS` multi-line, so the `layer_mode` refusal of an unknown name is now at `:106`, not `:98`.

- A probe REPLACES the upstream call, so it is a handler seam, not an `apply_more` stage (`more_layers.py:116` starts
  the stages; they only transform a body).
- The only place the gateway holds a provider key is the Meta route. `messages()` enters it at `app.py:1046`
  (`META_GW.enabled and fingerprints_meta.resolve_meta_model(body.get("model"))`: only a request that NAMES a Meta
  model), calls `decide_meta` (`router.py:1025`) and then `_forward_meta` (`app.py:959`). `_forward_meta` builds ONE
  url, body and header set for `route.provider.provider` (`:968` to `:971`) and calls `_forward` once (`:998`). A
  probe would replace that single call with a fan-out. `chat_completions` is the twin (`app.py:1517`). Both are the
  decide-path owner's ground (board rule 1): a `git apply` patch plus a cover note, and only on a go.
- `_forward` streams raw bytes (`app.py:1430`, `aiter_raw`) and relays them as they arrive, so the winner of a streamed
  probe must be chosen before byte one; the buffered path is `_client.post` (`:1457`).
- `layer_kit.py:43` holds `LAYERS`; `layer_mode()` returns `off` for a name not in it (`:98`), so every kill-switch
  test is vacuous until `multi_probe` is registered. Registration is the tiny last commit; two tests pin the tuple
  (`test_layer_kit.py:30-31` and `:89`, `test_features.py:53,58`, `test_layers_endpoint.py:61` which asserts `len(modes)
  == 6`), so that commit relaxes them and conflicts with any sibling that relaxes the same lines.

## 2. Siblings (observed)

- `git -C <worktree> rev-list --count origin/dev..HEAD` for all 61 worktrees (60 siblings), errors printed: four are
  one commit ahead (`layer-patterns`, `layer-dead-code`, `session-tool-share`, `midstream-cap`), each a single doc
  (`git log --stat`); none touches probing. `layer-race-a0d8bf` is 0 ahead and `git status` is clean: **there is no
  race code to read, fold into or duplicate.** No worktree, branch (`git branch -r | grep -i 'race\|valid\|probe'`
  prints nothing) or PR (`gh pr list --state all`, 24 PRs, none) is named race, validate or probe. The unique-layers
  `validate` thread (`cheap_validate.py`, spec section 3) has no worktree I can find by name: it watches ONE stream and
  cancels it, a different mechanism, so there is nothing to merge with.
- Overlap by documents: `race` (`2026-12-20-net-new-layers-spec.md` section 4) is the same machinery with a different
  candidate set (a cheaper model and the next tier up, 20 % cap, task classes explain, review, light fix). My
  accounting is written over a list of priced legs, so a race can import it. I do not touch `race`. Re-check before the
  PR.
- `cascade.py` already holds the shape I reuse: `ELIGIBLE_CLASSES = (EXPLAIN, SUMMARIZE, REVIEW)`, a per-class cost
  window with a latched disable (`CascadeState`, `COST_LIMIT 1.30`), an opt-in header, `stream` and `has_tools`
  refusals. I mirror it and pin class equality with a test so the two cannot drift.

## 3. Premise checks

| Premise | Result |
|---|---|
| The gateway holds no managed provider key | **observed**: `_FWD_EXACT` (`app.py:498`) forwards the caller's own credential; `prefetch.py:11` says the same. One exception: `meta_gateway.py` takes operator config `ROUTER_META_UPSTREAMS`, each provider with a `key_env`, and never forwards the caller's headers to it (`headers()`, "CREDENTIAL ISOLATION"). So "the cheapest providers configured" means the providers listed there for one named Meta model. A cross-vendor probe has no keys and no wire translation (same docstring: "NO translation"). |
| Providers can be priced in dollars | **observed**, run on `fingerprints_meta`: 7 models, **0 with two or more fully priced providers**. Scout: 3 providers, 1 with an output price; maverick: 2, 1. The rest have 1 or 0. `rank_providers` already sorts a quote with no output price after every full one. `pricing.resolve_model` returns `None` for all four Meta ids tried; the catalog's families are anthropic, deepseek, google, microsoft, mistral, moonshot, openai, xai. So a dialable pair cannot be costed in dollars from repo data, and `dollars_avoided` for a Meta row is NULL. The provider figures are "owner-supplied spec paste, not verified" (`fingerprints_meta.py:40`). |
| Probe-eligible task classes | `task_class.CRITICAL = {code_fix, code_gen}`; `default` is "nothing matched". Eligible: summarize, explain, review, at single-class confidence (0.9), the same set as `cascade`. Anything else, tools, thinking or a stream is refused. |
| A quality check without a model | A structural check on a COMPLETE answer: success status, non-empty, a natural stop reason (not `max_tokens` or `length`), no error envelope, no degenerate repetition. `cascade`'s check needs the model to emit a confidence tag, which costs tokens, so it is not reused. Streaming allows only a liveness check on the first event. It judges completion, not correctness. |
| The 15 % cap against a baseline I can observe | The baseline leg's price applied to the WINNER's observed usage (priced, not billed). A cancelled leg's usage is unobservable: `_SseUsageSniffer` (`app.py:1248`) reads cumulative output from the last `message_delta` and an aborted stream never sends it, so the row keeps `usage_source` "estimate". Loser output therefore enters as a bound, worst case when unknown, never 0. No per-request holdout exists to measure a true single-provider cost. |
| Provider bills a cancelled call | **inferred, unverified**, provider-specific. Modelled both ways: billed as generated, billed in full. |
| Eligible traffic exists | **observed**, count only, read-only open of `~/.cheaper/metrics.db`: 94 `decisions` rows, 0 whose `source` contains `(meta)`; models `claude` 62, `gpt-4o` 32. Harness traffic (step-one doc): mean prompt 339,466 tokens, mean output 876, output 9.8 % of spend, and Claude Code streams (`_SseUsageSniffer` docstring). The share that is a non-critical class is unmeasured: the log carries no class. |
| Privacy | The same prompt goes to every probed provider, so exposure is k-fold. v1 requires an explicit per-request opt-in header plus operator config; whether to allow it at all is the owner's call. |
| Prefix stability | N/A: a probe changes where a request goes (and the model id per provider, `prepare_body`), not the history. |
| Latency (200 ms) | The library's planning cost is measured with `layer_kit.timed`. A buffered probe waits for the first leg that passes the check, so it needs its own deadline; that wait is the part the 200 ms rule cannot bound. |
| `record_layer_event` | **observed** (`metrics.py:784`): dollars are valued only when `tokens_avoided > 0` and the model is in the catalog. A probe row is a net loss (`tokens_spent`), so the ledger never holds a dollar figure for it; the 15 % window must live in the library. |

## 4. What gets built

`multi_probe.py`, pure: it imports no `fingerprints_*`, router, store or HTTP client (a test pins that); candidates,
health and `usable` are injected. Leg selection (cheapest priced first, refuse any unpriced leg), leg and probe cost,
the closed-form predicted overhead and the break-even failure rate, a worst-case-on-unknown loser bound, a per-class
rolling window with a latched auto-disable, the structural quality check, `plan_probe`, and a shadow estimate that
yields one `record_layer_event` kwargs dict (`tokens_avoided=0`, `tokens_spent` the extra billed tokens, counts only).
Tests that fail without it, a mutation check, the three kill switches once the name is registered, a `Feature` row with
`wired=False`, and the feasibility doc. No `app.py` edit.

## 5. Go / no-go

GO: feasibility doc, library, tests, mutation check, Feature row. NO-GO for the `app.py` handler patch unless the cost
model shows an operating region where the predicted overhead stays under 15 % AND a baseline failure rate that can be
shown to exist. Neither can be shown today: no Meta row exists in the ledger and no failure counter is kept.
