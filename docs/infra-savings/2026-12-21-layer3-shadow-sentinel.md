# Layer 3, early termination: the shadow sentinel

Date: 2026-12-21. Branch: `wt/infra-layers-shadow`, from `origin/dev` `4d5271d`. Plan: [feasibility doc](2026-12-21-six-layer-feasibility.md),
section 4.3 ("Layer 3 shadow-mode first"), approved by the owner on 2026-12-21; the owner said "Start the layer 3
shadow sentinel" the same day. **This layer observes only. It cannot cancel a stream and nothing in this change does.**

## What it is for

Output is about 8 to 10 % of spend (feasibility doc, section 3), so cutting a streamed answer short has a small ceiling,
and cutting one wrongly truncates a valid answer. Before anyone writes a cancel path, this change measures one thing:
**of the text a model writes, how much comes after the moment a closing code fence and a restating tail would both have been
seen?** If that number is small, layer 3 is not worth building.

## What changed

| File | Change |
|---|---|
| `cli/assets/gateway/app/layers.py` | `ShadowConfig`, `shadow_config_from_env`, `SHADOW_CFG`, `ShadowSentinel`, `new_sentinel`, `_novelty`; `apply_request` now also returns a shadow hook. The trimming behaviour is unchanged. |
| `cli/assets/gateway/app/app.py` | `_SseUsageSniffer` feeds the sentinel the `text_delta` text, notes any non-text block, and marks `message_stop`; `_forward` puts the result in `usage["shadow_terminate"]`. **`messages()`, `chat_completions()` and `decide` are not edited.** |
| `cli/assets/gateway/app/metrics.py` | `Metrics.layer_shadow_summary`: reads the shadow rows back. |
| `tests/test_layer_shadow.py`, `test_layer_shadow_route.py`, `test_layer_shadow_summary.py` | The proof, below. |

## The two signals (spec sections 3.2 and 3.3)

1. **A closing code fence:** the number of ```` ``` ```` fences is even and at least two.
2. **A stable tail:** the next `tail_chars` (default 200) characters after that fence restate what came before: at most
   `novelty_max` (default 0.25) of their word trigrams are absent from the earlier text.

Both are needed. A fence alone, or a stable tail alone, never fires. A tail that says something new never fires. A block
that opens in the tail voids the pending candidate. A window too short to judge counts as new information. The result does
not depend on how the stream was chunked (tested over six chunk sizes, including one character at a time and fences split
across chunks).

## What is never analysed

Recorded as `skipped` or `incomplete`, and **kept out of the share's denominator**:

- any response containing a block other than text or thinking, **tool_use above all** (a cut inside a tool call would
  corrupt an agent step). Agent traffic is full of these, so the analysable set is the plain-prose answers, and the
  `skipped.tool_use` count in the summary says how large that set really is;
- a stream that never reached `message_stop` (a disconnect: what came "after" is unknowable);
- text over 65,536 characters (memory stays bounded);
- non-streaming requests and any provider family other than Anthropic.

Thinking text is not fed to the sentinel.

## Configuration (off by default)

| Variable | Default | Meaning |
|---|---|---|
| `CHEAPER_LAYER_TERMINATE_SHADOW` | off | `1`, `true`, `yes` or `on` turns it on. Read once at import. |
| `CHEAPER_LAYER_TERMINATE_TAIL_CHARS` | 200 | Characters of tail judged after the fence. At least 20. |
| `CHEAPER_LAYER_TERMINATE_NOVELTY` | 0.25 | Largest share of new word trigrams still called "stable". 0 to 1. |

Both numeric defaults are starting values, not measured optima.

## What it records

One `layer_events` row per watched stream: `layer = "terminate_shadow"`, **`tokens_avoided = 0`** (nothing was avoided;
the stream ran to its end), `basis = "shadow_estimate"`, and in `detail` the status (`would_fire`, `no_fire`, `skipped`,
`incomplete`), `chars_total`, `fire_char`, `chars_after`, `tokens_after_est` and the provider's `output_tokens`. Because
`tokens_avoided` is 0, no layer-savings figure and no dollar figure can include a shadow row (tested, with a mutant that
books the hypothetical tokens as avoided).

`Metrics.layer_shadow_summary()` reads them back: streams, analysed, would_fire, no_fire, incomplete, skipped by reason,
characters, estimated tokens after the cut, output tokens, and `share_of_analysed_output`.

**To turn that share into a share of spend,** multiply it by the output share of spend (8 to 10 % on the traffic in the
feasibility doc). A share of 0.05 of analysed output is then about 0.4 to 0.5 % of spend, and only for the prose-only
fraction of calls.

**No endpoint or CLI command reads the summary yet.** Exposing it touches the dashboard and the CLI, which other threads
own, so it is a follow-up and not part of this change.

## The estimate, and which way it errs

`tokens_after_est` is **characters after the fire point divided by four**. That is an estimate, not a tokenizer, and the
ratio of four is unverified for code. The provider's `output_tokens` includes thinking tokens that are never in the text
deltas, so the share's denominator is inflated, and the share therefore errs **low**. For deciding whether the layer is
worth building, low is the safe direction; for claiming a saving it must not be quoted as one.

## What else it affects

- `_SseUsageSniffer` gains a slot and three `elif` branches that previously fell into the OpenAI-chunk `else`. Those events
  carry no top-level `usage` or `id`, so the old branch did nothing for them; usage parsing is unchanged (the existing
  `test_forward_usage.py` suite passes unchanged).
- With the flag off, `layers.new_sentinel()` returns `None`, the sniffer's extra work is one `is not None` test per
  event, and `apply_request` returns the same objects and a no-op callback as before (tested).
- The OpenAI-compatible route's sniffer would build a sentinel if the flag were on, but no handler consumes
  `usage["shadow_terminate"]` there, and it never receives Anthropic text events, so it records nothing.

## Proof, and what it does not cover

Run through `heavy-run --local` on Python 3.11. Selected by blast radius, computed by grep as every test file that imports
`app.py`, `metrics.py` or `layers.py`: 19 files (the three new ones plus `test_app`, `test_app_meta_wiring`, `test_auth`,
`test_codex_routing`, `test_forward_usage`, `test_layer_applied_edits`, `test_layer_events`, `test_layer_kit`,
`test_layer_seam`, `test_layer_seam_meta`, `test_layers`, `test_metrics`, `test_reporting`, `test_router`,
`test_router_grok_parity`, `test_router_kimi_parity`).

- **872 passed** over those 19 files, before two more tests were added from the mutation analysis. The first attempt exited 4
  with no tests run: my own command passed the file list to pytest as one argument under zsh. That is a defect in the command,
  not a test result, and the rerun used a proper argument array.
- **Mutation check, 13 of 13 caught** in scratch copies, each anchor asserted to match exactly once before the change and the
  new text present after: tail requirement dropped, novelty test inverted, new block not voiding a candidate, tool_use not
  unsafe, hypothetical tokens booked as avoided, `message_stop` never marked, split fences not re-scanned, sentinel built while
  off, over-long text kept, short window counted as stable, window not judged before a later fence in the same chunk, thinking fed
  as text, skipped streams entering the denominator. Each run failed and named its guarding test. The pristine control passed (80
  tests across the three shadow files, including the two added tests).
- Two of those mutants first survived my reasoning, not the check: removing the "new block voids the candidate" rule and removing
  the evaluate-before-fence ordering would both have passed my first test set. I wrote a test for each before running the check.

Not covered: the rest of the gateway suite, the JavaScript suites, CI, a real provider stream, **real traffic** (so the
analysable fraction and the share are unknown until the flag has run on real sessions), and speed (the per-event cost is
unmeasured; the sentinel scans only new text and judges each candidate once). Nothing is deployed and the flag is off.

## Pillars (App Development Mandate, backend)

- **Speed:** unmeasured. Designed for O(new text) per event with one bounded novelty check per candidate; capped at 64 KB per stream.
- **Reliability:** every function fails open; the sniffer's existing swallow-everything guard covers the feed; a failing ledger
  write is counted and cannot reach the routing row or the stream (tested).
- **Consistency:** one row per (request, layer); shadow numbers live in `detail`, never in a saving column.
- **Redundancy:** N/A. No new write path beyond the local SQLite file the gateway already owns.

## Lock-step record (sprint-reporter)

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter | done | feasibility doc, sections 4.3 and 10 |
| backlog-groomer | done | board row; follow-ups named in "What it records" and "Not covered" |
| sprint-planner | done | feasibility doc section 7; owner's go on 2026-12-21 |
| dev-implementer | done | this branch |
| reviewer | **not run** | author only; PR review is the open gate |
| qa-runner | done, scoped | 872 passed and a 13-mutant check, with what they did not cover |
| reviewer-qa | **not run** | no independent review of the test selection |
| uat-releaser | N/A | nothing is deployed or user-visible; the flag is off and no endpoint reads the result |
| auditor | partial | documentation lane only: each claim names its source and gap; no separate audit pass |
| sprint-reporter | this table | the only record that the lock-step ran, including what did not |
