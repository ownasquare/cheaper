# Cover note: the `effort_downgrade` seam patch, for the decide-path owner (2026-12-21)

For `local_10d3b300` (board hard rule 1: `router.py`, `decide`, the handlers and every effort write are yours).
Nothing here edits them. The patch is `2026-12-21-intern-set-effort-downgrade.patch`; the analysis is
`2026-12-21-intern-set-effort-downgrade.md`. Run `git apply --check` on the tip before applying.

## What applying it does

Two hunks in `app.py` and one new test file. After `learning_store.observe_request` in `messages()` it calls
`effort_downgrade.observe_request(...)`. With `CHEAPER_LAYER_EFFORT_DOWNGRADE` unset (the default) that call returns
at once: the request, headers, decision and response are byte-for-byte what they are today. In `shadow` or `on` it
records ONE advice-only event per request, counted in `more_layers.COUNTERS` as `effort_downgrade.<reason>`, and
changes nothing; there is no mode in which the module alters a request. `effort_downgrade.COUNTS` also counts
`field:present`, `field:absent` and `signal:*`: read those first, they say how much traffic any policy could reach.

`test_effort_downgrade_seam.py` (inside the patch) drives the real handler with a mocked upstream: off counts
nothing; shadow records one event per request; the module sees the client's own `output_config.effort`; what leaves
for the provider and what the caller gets are identical with the layer off and in shadow; the kill header wins.

## Collision with the `model_switch` patch (same anchor)

`2026-12-21-fragment-set-model-switch.patch` is not applied either, and both patches insert a block right after the
`_learn_done = learning_store.observe_request(...)` call. Observed in a scratch repo at `origin/dev` `af7a969`, in
both orders: the first patch applies cleanly; the second fails a plain `git apply` and, with `--3way`, leaves exactly
one conflict marker pair in `app.py` with both blocks present. Resolve it by keeping both blocks. The import lines
land in different places, so only that one hunk conflicts.

## Facts for your decision (observed, not acted on)

1. **`_extract_effort` is blind to the Anthropic effort field.** It reads `reasoning_effort`, `reasoning.effort` and
   `thinking`; the provider's field is the top-level `output_config.effort` (low, medium, high, xhigh, max). My grep
   for `output_config` over `app/` matched only `temp_adapt.py` (about `.format`). So the `requested_effort` column and
   the `learning_store` `effort` column read `none` for most current Anthropic traffic (the gateway's own database
   has 94 decisions, 4 with an effort). Fixing it is a one-line change in your code and it changes what those columns
   mean (`normalize_effort` also folds `xhigh` and `max` into `high`): your call, I did neither.
2. **An absent field is the model's default, not "none".** `medium` on opus-5-5 and haiku-5-5, `high` on the others.
3. **A top-level effort change can invalidate cached prefixes** (provider doc). Writing one into a request is the
   expensive way. The only cache-safe form is per-message effort: beta header `mid-conversation-output-config-2026-07-01`,
   supported models only, a `system` message with empty content and `output_config` placed after the last user turn.
   It must then stay at the same index in EVERY later request, or the cache and, on models with preserved thinking,
   the thinking blocks after it are invalidated. The client does not know about it, so the gateway would need
   per-conversation state to put it back each time, and a restart loses that state. It returns 400 without the beta
   header and when thinking is `disabled` or `between_tools`. That is a stateful, non-idempotent rewrite of
   `messages`: I judged it yours to decide, and `advise` only says `wire="per_message"` and which level to restore.

## After you apply it

- Flip the `effort_downgrade` `Feature` row to `wired=True`, and add the id to `LIVE` in `test_features.py` and to the
  editable list in `test_features_api.py`, the two tests that list the wired features (the unwired check there is
  already a subset check and needs no edit).
- To make it recommend anything, pass `evidence=` to `observe_request`: a callable `(task class, model, level)` that
  answers True, False or None. It is the same kind of callable `model_switch` takes with a level where that one has a
  target model, and the same owner supplies it (`success_bias`, or the learning loop once a label is validated). No
  such answer exists on the gateway today, so every cell is unknown and the recorded action is `no_evidence`.
- Real Claude Code traffic is mostly a tool loop or code, which stands down (`mid_tool_loop`, `ineligible_class`),
  and a present `output_config.effort` stands down as `explicit_request`. Expect most events to be stand-downs: that
  is the measurement of how much traffic any later policy could reach.

## Risks, plainly

- **Fail-closed on a present field.** A client's baked-in default and a user's explicit choice look alike on the
  wire, so a present field counts as explicit and only a request with NO field is lowered, below the model default.
  `policy="constant"` also lowers a level the client never changed in this conversation; it is off, and not wired
  through the patch. Whether to turn it on is a product decision this note does not make.
- The conversation key is `model_switch.conversation_key`: the session id when one arrives, else a salted hash of
  the first human turn. Two conversations that open with the same text share a key, so a raise in one latches the
  other. In shadow the cost is a wrong note.
- The saving is not measured. `est_tokens_avoided` is always None. The ceiling and its limits are in the main doc.

## Not verified

The patch against the live tip after today; the seam test against a real provider (the upstream is mocked); the
per-message wire form against the live API (read from the provider docs only, never sent); the counters on
`/api/v1/layers`; the Features tab rendering the new row.
