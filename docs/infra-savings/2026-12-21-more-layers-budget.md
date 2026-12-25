# Layer: output budgeting (`output_budget.py`, `output_budgets.json`)

Date: 2026-12-21. Part of `2026-12-21-six-more-layers-feasibility.md`. Status: **library only, default off,
no caller.** Nothing in `app.py` imports it.

## What it does

On an Anthropic Messages request that is safe to shorten, it appends one sentence to the **last user turn**:
`Keep your answer concise: aim for no more than about N tokens.` N comes from `output_budgets.json` by task
class (summarize 400, explain 800, review 600; code_fix 1200, code_gen 2000 and default 1000 are recorded for
tuning but never hinted). `pre_forward(body, ...)` returns the (possibly new) body and a ctx;
`post_usage(ctx, usage, ...)` records the provider-reported output tokens.

## Why it is a hint and not the spec's cap

The spec set `max_tokens` from the map and injected a "wrap up" message at 80 % of it. The provider docs
(read 2026-12-21) say a lower `max_tokens` "does not make the model economize" and that discarded capped turns
"are still billed", and they measure "ask for shorter answers" at about 13 % less cost from 39 % fewer output
tokens. An 80 % message cannot be injected into a generation already running. So the layer asks for brevity
before the call and never writes `max_tokens`, `system`, `tools` or any earlier message.

## Thinking stand-down (2026-12-24)

The conformance run (spec 005) showed `short_questions/thinking/on` refused on its second request, `[200, 400]`,
part `messages`, message 0. The two sent bodies differed in one place: turn 0 carried the hint on request 1 and
not on request 2, because the client resends its own turn, not the hinted one. The thinking block in the reply
was signed over the hinted turn. The layer now stands down (`skip:thinking`, `skip:thinking_checked_model`) in
`plan_budget`, so shadow skips the same calls as on and the header override cannot lift it. The 5.5 family
thinks without being asked (`2026-12-21-layers-c-short-answer.md`, from the provider's Thinking configuration
page, not re-read), so on it the layer acts only with `thinking` disabled, which Opus 5.5 and Sonnet 5.5 refuse.
In practice it therefore acts on older models and on Haiku 5.5 with thinking off.

**Still open, without thinking.** The resent turn still differs from the one sent (seen in the same run: turn 0
with the hint on request 1, without it on requests 2 and 3). Nothing is refused. A cache breakpoint on the
client's own block, before the appended hint block, is unaffected (`test_our_own_hint_never_breaks_the_next_calls_stable_prefix`
shows the gateway's own prefix stays a pure append). One on or after the hint (string content, where the hint is
joined into the text, or a breakpoint placed on the last block) would not be read back (inferred, not measured).
Replaying the hint would need per-conversation state. `quota_scheduler` and `cascade` append to the same slot; since 2026-12-24 both stand down through
`output_budget.thinking_skip` (`2026-12-20-quota-scheduler.md`, "Thinking stand-down").

## Rules it implements

- Kill switch: `CHEAPER_LAYER_BUDGET=off|shadow|on` (default off), `CHEAPER_LAYERS_DISABLE=1`,
  `x-cheaper-layers-off: budget|all`. `shadow` decides and records but never changes the body.
- Per-request override (the spec's "CLI flag"; the CLI makes no requests, so it is a header):
  `x-cheaper-output-budget: off` or an integer 50..8000. An invalid value is ignored.
- Stands down, with the reason on the event: non-Anthropic provider, bad shape, any `tools`, a `tool_result`
  turn, `thinking` requested or a thinking block in history, a model that runs the thinking prefix check without
  `thinking` explicitly disabled, no user turn, critical class, class not in `hint_classes`, already hinted, client `max_tokens` at or
  below the target. A critical class in `hint_classes` is stripped at load.
- Measurement: no per-request saving is claimed. `compare_groups` reports mean output tokens per class for
  hinted (`on`) against unhinted (`shadow`) calls and returns no difference until each group has 30 calls.

## What else it touches

- New files only: `app/output_budget.py`, `app/output_budgets.json`, `tests/test_output_budget.py`.
  The JSON sits flat in `app/` because `cli/package.json` `files` ships `assets/gateway/app/*.json` one level
  deep (the spec's `config/` subfolder would not ship); a test pins the glob.
- Depends on `layer_kit.py`, `task_class.py` and `nonllm_compress.py` (its two thinking predicates). Imports nothing from `router.py`, `fingerprints_*`, `store.py`
  or `metrics.py`. No column on `decisions`.

## Proof

- `test_output_budget.py`: 42 tests; with `test_layer_kit.py` and `test_task_class.py`, 124 passed via
  heavy-run `--local`, Python 3.11, explicit paths.
- Includes: `max_tokens`/`system`/earlier messages unchanged, idempotence, every skip reason, override cases,
  map loader fallbacks, shadow/on grouping, a 1.9 MB conversation at p95 overhead under 50 ms (budget 200).
- Mutation check recorded in the final section of the feasibility handoff.

## Not verified

- That the hint helps on this gateway's traffic: the provider's 39 % figure is theirs. The shadow group is the
  control; no run exists yet because nothing calls the layer.
- Whether the hint lowers answer quality on any task class. No quality measure exists here.
- OpenAI-shape bodies are skipped, not handled (`max_completion_tokens` includes reasoning tokens there).
