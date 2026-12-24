# Structured-output forcing behind the seam: a patch for the decide-path owner

**Status 2026-12-24: the patch is stale.** After this layer landed, the generic stage of `more_layers.apply_more` adopted it (`layer_catalog.ADOPTED_DIRECT`), so the `more_layers.py` stage hunk is no longer needed and the patch no longer applies to `origin/dev` (`git apply --check` fails at `39ea5e5e` (an id from before the 2026-12-24 history rewrite) in five files). What is still missing is the response-probe plumbing: the `probe` keyword on the `_forward` call in `messages()`, `_forward` and `_SseUsageSniffer` (the `app.py` hunks below), a one-line `on_complete.probe` exposure in `_apply_more`, and in the module a `probe` on the ctx that `post_usage` reads. It will be regenerated against the current tip; until then read the tables below as the design, not as an applicable diff.

Date: 2026-12-21. Board rule 1 gives `messages()`, `_forward` and the decide path one owner, `local_10d3b300`;
every other thread submits a patch. This is the cover note for
`docs/infra-savings/2026-12-21-structured-output-seam.patch`. **It is not applied**: the library
(`structured_output.py`, its tests, its doc and the `LAYERS` name) is on `origin/dev`, and with this patch
unapplied the layer has no caller, so a request is never changed.

## What the patch changes (6 files, none in `decide`)

| File | Change |
|---|---|
| `app/app.py` `messages()` | one keyword on the `_forward` call: `probe=getattr(_more_done, "probe", None)` |
| `app/app.py` `_forward` | `probe=None` parameter; the buffered branch calls `probe.feed_body(parsed)` when it is set |
| `app/app.py` `_SseUsageSniffer` | a `probe` slot, `None` by default; `_line` calls `probe.feed_event(obj)` when it is set; `_forward` assigns it |
| `app/more_layers.py` | the `structured_output` stage (after `budget`, before `prefetch`), a counter branch in `_Sink.record`, and the completion callback reads `probe.outcome(form)` and calls `structured_output.post_usage`; the callback carries its probe as `on_complete.probe` |
| `app/features.py` | the existing `Feature` row flips to `wired=True` (it landed `wired=False` with the registration), so the Features tab can switch it |
| `tests/test_features.py`, `tests/test_features_api.py` | `LIVE` and the pinned editable set gain the name (the second was found by the scratch run: 1 failure before the fix) |
| `tests/test_structured_output_seam.py` | new: the route driven against a fake upstream, buffered and streamed |

With the layer off, the added cost on a request is one `is not None` per SSE line and one `getattr`. The probe
only READS the events the sniffer already parses; nothing is written to the stream, and a test asserts the
streamed bytes are identical.

## Why the order and the probe are shaped like this

- **After `budget`.** The cache layers digest the client's original turns first (`more_layers.py` docstring), so a
  breakpoint never lands on appended text. `budget` hints only `summarize`, `explain` and `review`, which this layer
  refuses unless the caller says `force-*`, so the two rarely meet; when they do the last paragraph is this one.
- **Why a probe at all.** `on_complete(usage)` carries counts, never `stop_reason` or text (`app.py:1418-1481`,
  `more_layers.py:60`), so without the probe the 15 % fallback has nothing to learn from. The probe is created
  only when the layer APPLIED, so every other request pays nothing.
- **`body` is never rebound.** The stage reads and replaces `cur` (derived from `up_body`) only; the Meta quota
  fallback still receives the caller's own `body` and never sees the instruction, the marker or `stop_sequences`.
- **The opt-in header is read from `request.headers`**, because `_fwd_headers` strips every `x-cheaper-*`
  (`app.py:503-510`). A route test asserts it is not forwarded upstream.

## What is recorded

Counters in `more_layers.COUNTERS`: `structured_output.<action>` for every decision (`apply`, `shadow`,
`skip:<reason>`) and, per group (`forced` or `control`) and kind, `structured_output.out_n.<group>.<kind>` and
`out_sum.<group>.<kind>`: a count and a sum of provider-reported output tokens, nothing else, so two means are
one division apart on `GET /api/v1/layers`. **No `layer_events` row is written.** There is no per-request
counterfactual to put in `tokens_avoided`, and `record_layer_event` would value avoided output tokens at an input
rate (`metrics.py:787`); dollars are an estimate computed at read time (`structured_output.est_savings`) with the
caller's own output price.

## Evidence

First scratch run (patch applied to a copy of the tree, 18 test files by blast radius): **297 passed, 1 failed**; the failure was the editable-feature set pinned in `test_features_api.py`, now fixed in the patch. The re-run of the fixed patch, plus seven mutants of the seam hunks, was queued behind other runs when this was written; its result is on the board row, not asserted here.

## Conflicts and rollback

`git apply --check` on a pristine `origin/dev` at the time of landing: clean at the time the patch was made; **it no longer applies at `39ea5e5e`** (see the status line at the top). Any other thread editing
`more_layers.apply_more` (the other layers in this wave add stages there too) will conflict at the stage and
counter hunks; keep both, in the order `hoist`, `delta`, `budget`, `structured_output`, then the observers.
Rollback: revert the patch, or leave `CHEAPER_LAYER_STRUCTURED_OUTPUT` unset (the default).

## Decisions for the owner

See the layer doc, section 9: header opt-in only, what `force-*` overrides, the `stop_reason` contract change,
the one-in-ten control group, an output-rate class in `record_layer_event`, and whether to apply this.
