# topa_adapt

Written 2026-12-21, checked against the owner's spec 2026-12-24 (see "Conformance"). Kind `plan`, group Sampling, catalog row `topa_adapt`. Spec: section 3 of `2026-12-21-rstrip-set-spec.md`, digest section C of `2026-12-21-owner-layer-specs-digest.md`. Engine: `2026-12-21-sampling-plan-engine.md`.

**Status: measure-only. Nothing can be sent today**, so `on` behaves like `shadow`.

## What it does

For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from `temp_adapt.deterministic_signals`) it records lowering top_a by 0.1 to no lower than 0. Open-ended requests keep the original value.

The planned value is `would_set`. The caller's own value always wins (`skip:client_value`), a value already at the bound is `skip:at_bound`, and `code_fix`/`code_gen` requests are withheld (`critical_class`). `top_a` has no field on the Messages API, so it is **never written**. In the live gateway a qualifying `on` request records `write_disabled`, because nothing opens the write gate; with the gate open (tests only) it records `no_api_field`.

## Guardrails as built

- Defaults, verbatim from the owner: step -0.1, bound 0. `CHEAPER_TOPA_ADAPT_STEP` and `CHEAPER_TOPA_ADAPT_FLOOR` override them, within the guardrail: a negative floor is read as 0, and a step that would not lower the value (zero or positive) is ignored.
- Baseline when the caller sent none: never assumed. The layer records `skip:no_baseline` until the operator gives `CHEAPER_TOPA_ADAPT_BASELINE`.
- Each event holds the planned move as `current` and `would_set`. `from` is what the caller sent, and `to` stays None because nothing is written. The original body is kept on the context (`retry_body`).
- Counts and values only in events; no prompt text. `est_tokens_avoided` is None: a sampling change has no measurable token counterfactual.

## Kill switch

`CHEAPER_LAYER_TOPA_ADAPT` = off (default) | shadow | on; header `x-cheaper-layers-off: topa_adapt`; `CHEAPER_LAYERS_DISABLE=1`.

## Honest numbers

No saving is measured or claimed. `post_usage` can record provider-reported output tokens for a later two-group comparison, but the live stage does not call it for this layer (`more_layers.py:322` keeps the context only for `ADOPTED` layers, and this is not one).

The module's `pre_forward` names every keyword, so the live stage's `call_layer` still passes `provider` and `model` (`test_the_stage_call_keeps_the_provider`).

## Tests

- `cli/assets/gateway/tests/test_sampling_plan_layers.py` (shared): the qualifying request gets the adjusted value and the non-qualifying one does not, floor/cap hold, shadow/on/off through `pre_forward`, the explicit client value wins.
- `cli/assets/gateway/tests/test_topa_adapt_spec.py`: the owner's acceptance for this layer, mapped in the table below.

## What it touches

`cli/assets/gateway/app/topa_adapt.py`, its catalog row in `layer_catalog.py` and its class row in `layer_class.py`. No routing, fingerprint, effort or `app.py` change.

## Conformance with the owner's spec (2026-12-24)

- **Who:** the `topa_adapt` thread owns this layer; the engine and `app.py` have other owners. Users affected: none today, because no request changes. Review: another session, on the PR.
- **Why:** the owner's spec 3.1 says a default top-a lets the model sample from a wider set of tokens on deterministic tasks, giving longer or less direct output.
- **When and where:** once per `POST /v1/messages` request, after routing, when the layer is not off. The only call is `app.py:1296`, with `family="anthropic"`.
- **How:** sanitize the operator's overrides inside `topa_adapt.py`; leave the shared engine alone. Rollback: turn the layer off, or revert that one file.
- **Out of scope:** any provider write, `app.py`, `sampling_plan.py`, the two sibling layers, `tagline.js`. Spec Kit scaffolding is N/A: this is a conformance pass on one layer.

The behaviour wanted is in "What it does". The table holds the requirements, the current state and the acceptance criteria (its test column). Line numbers are from the 2026-12-24 worktree; tests are in `test_topa_adapt_spec.py`.

| Requirement | Current behaviour | Gap | Test that fails without it |
|---|---|---|---|
| Deterministic: lowered by 0.1 (3.2) | `sampling_plan.py:373-376` finds the cues, `:253-272` does the arithmetic; baseline 0.3 plans 0.2 | Only with an operator baseline: a client value gives `client_value` (`:255`), no value gives `no_baseline` (`:258`). Decision 2 | `test_deterministic_is_lowered_by_0_1_and_open_ended_is_not` |
| Open-ended keeps its value (3.2) | `skip:not_deterministic` (`sampling_plan.py:374`) | None | same test |
| Never below 0.0 (3.3) | The engine takes any `FLOOR` (`sampling_plan.py:262`; `ceiling` at `:263` limits caps only): floor -1 with baseline 0.05 planned -0.05 | Fixed here by `topa_adapt._safe_env`; open in the siblings | `test_never_below_zero_whatever_the_operator_sets` |
| Only ever lowered (3.2) | The engine takes a positive `STEP`. It raises the value only when the floor is above the baseline: step 0.1, floor 0.5, baseline 0.3 planned 0.4 | Fixed here, same function | `test_a_step_that_would_not_lower_is_ignored` |
| Every adjustment logged (3.3) | One event per decision, skips included (`sampling_plan.py:514`). The live stage keeps a count per action (`more_layers.py:180`, shown by `GET /api/v1/layers`) and, with attribution on, the action per call | The values are not stored in live use, and no `layer_events` row is written. Decision 4 | `test_every_decision_is_logged_including_the_skips`; `test_the_live_stage_logs_it_and_leaves_the_request_alone` (must check the counter, not a row) |
| Kill switch (8) | Two environment switches and a header (`sampling_plan.py:451`, `more_layers.py:233`); off by default | None | `test_kill_switches`, `test_off_by_default` |
| p95 adds at most 200 ms (8) | Measured in `test_topa_adapt_spec.py` on a large body: p95 <P95> ms. In live use a layer that passes 200 ms three times in a minute is skipped for five (`layer_timing.py`) | p95 through `call_layer` on real traffic is unverified | `test_p95_added_latency_is_under_200_ms` |
| No field a provider would reject | `top_a` is not in `WRITABLE` (`sampling_plan.py:32`, checked at `:417`); the stage returns early for other families (`more_layers.py:274`), and a direct call with another provider skips (`sampling_plan.py:492`) | None | `test_top_a_is_never_sent` |
| Routing, fingerprints and effort untouched (8) | The layer runs after `decide` and changes no body | None | none; read from the diff |
| Tokens and dollars avoided, shown separately (7) | None recorded | N/A: there is no counterfactual to count, and `tagline.js` has another owner | N/A |

One deliberate difference: spec 3.2 lowers every deterministic request, but `code_fix` and `code_gen` are withheld (`critical_class`, `sampling_plan.py:270`), as the survey asks.

### What can be sent, per provider

Nothing, anywhere. The web facts were gathered by the dispatching session on 2026-12-24 and not read again for this doc.

- **Anthropic Messages:** no. The docs search returned nothing for `top_a`; the control search, `top_k`, returned two results.
- **OpenRouter:** its parameters page (`https://openrouter.ai/docs/api/reference/parameters.md`) lists `top_a`, 0.0 to 1.0, default 0.0. The `/openrouter/v1` mount runs no layer stage. If it did, lowering the default would change nothing, because it is already at the floor.
- **OpenAI, xAI, Together:** a web search found no `top_a` in their docs. That is a search result, not proof that it is absent. `/v1/chat/completions` does not run this stage.
- **Hugging Face router, TGI, local servers:** no layer stage on those mounts; docs not read, support unverified.
- **DeepSeek, Gemini, Moonshot, Qwen, Meta, Mistral:** docs not read, support unverified.

### Owner decisions

Work does not wait on these; the current behaviour stands until one is changed.

1. **Is measure-only the end state?** Recommended: yes, until a provider that takes `top_a` runs this stage.
2. **May the layer lower a value the client sent?** Today it may not, and the shared `test_explicit_client_value_wins` pins that. Recommended: keep it. The cost is that "lowered by 0.1" happens only with an operator baseline.
3. **Is lower the right direction?** OpenRouter's wording says a lower value narrows the choice. A formula reported from the RWKV-LM README (a model's summary, not a quote) drops tokens below c x p_max^2, so a lower value would keep **more** tokens, the opposite of spec 3.1. Settle this before any write.
4. **Is a count per action enough logging?** Recommended: yes while nothing is sent; store the values before any write.

### Proposed engine patch (not applied)

`length_topa` and `remaining_out_topa` share the floor hole: with `FLOOR=-1` they planned -0.05 (baseline 0.05) and -0.03 (baseline 0.02). For the owner of `sampling_plan.py`: add `hard_floor: Optional[float] = None` at the end of `Spec`, mirroring `ceiling`, and in `_numeric`:

```python
# after `step` is read
if step * spec.step < 0:                 # an override may not turn a cut into a raise, or the reverse
    step = spec.step
# after the `ceiling` clamp
if spec.hard_floor is not None and bound is not None:
    bound = max(bound, spec.hard_floor)
```

Then set `hard_floor=0.0` on the three `top_a` layers and remove `_safe_env` here. The step check is in shared code, so it applies to every numeric sampling layer. Done when a `FLOOR=-1` case for each of the three is in `tests/test_sampling_plan_layers.py` and that file passes.

### Definition of done

- Every test named in the table and the shared sampling tests pass, with the run linked on the PR.
- `<P95>` above is replaced with the printed number.
- `test_the_live_stage_logs_it_and_leaves_the_request_alone` checks the `topa_adapt.shadow` counter (a direct run of the stage wrote no `layer_events` row).
- The module, the tests and this doc are read back on `origin/dev`.

### Not verified

- An operator baseline outside 0.0 to 1.0 is not checked: 1.5 plans 1.4. Harmless while nothing is sent; add a range check before any write.
- Any provider accepting or rejecting `top_a` on a real call, and which way it moves the output.
- Any effect on output length or quality.
- p95 on real traffic.
- The engine patch against the test suites. It was only tried on a scratch copy of the engine, with the three layers' steps under the `det` rule, where all held at 0.
