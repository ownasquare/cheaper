# Layer 6, `pre_inject`: feasibility and the shadow-only predictor

Written 2026-12-21. Step zero: `2026-12-21-pre-inject-step-zero.md`. Spec: `2026-12-21-ast-diff-set-spec.md` section 6.
Code: `cli/assets/gateway/app/pre_inject.py`, tests `cli/assets/gateway/tests/test_pre_inject.py`, mutation runner
`scripts/mutation_pre_inject.py`. **observed** = run or read in this session; **inferred** = reasoned; **unverified** = said so.

## 1. Result

**Payload pre-injection at the gateway is a no-go, in every form tried.** The gateway runs no tool and holds no
result cache, so a "predicted result" can only be one the request already carries; and a gateway-made turn never
reaches the client's history. The one sound form is a **pointer note** in the last user turn ("the result of this call
is already above"), which is `tool_result_reuse` seen from the other side. It is not worth wiring until a shadow run
has measured its ceiling. What ships is the part that is this layer's own, **off by default and never editing a
request**: a call predictor scored from one request body, an injectability classifier, the outcome definitions the
10 % rule needs, and the break-even maths on the real catalog. Nothing is wired and no `app.py` hunk is offered.

## 2. The forms, and why each stands or falls

| Form | Sound? | Why (observed unless marked) |
|---|---|---|
| A. A fabricated `tool_use` + `tool_result` pair before the last user turn | **No** | The client never receives it (the stream is raw pass-through), so the next request drops it and the model's answer rests on evidence that vanished; `cache_prefix.py` says an earlier-message rewrite breaks the prefix; a synthetic assistant turn carries no thinking block (inferred). |
| B. The predicted result as a payload in a text note | **No source** | Nothing in the gateway can produce a result the request does not hold (step zero, section 3). Running a read the model did not ask for would bypass the client's permission prompts. The note vanishes next turn, and a result the client never ran leaves `Edit`'s "you must Read the file first" precondition false (this harness's tool definitions). |
| C. A pointer note naming a result already in the request | **Sound in form** | A text block after the `tool_result` blocks is legal (docs: tool_result blocks first, text after). It carries no new content. It stays in the uncached tail only when the client's last breakpoint is explicit; a top-level `cache_control` moves the breakpoint onto it (inferred). Value is conditional (section 6). |
| D. The gateway answers with a synthetic assistant `tool_use` | **Not pursued** | The turn is client-held, so prefix and read-before-edit hold, but it replaces the upstream call (a `cascade`-style handler seam, not mine), invents a model decision, fails under thinking, and a mispredicted large result then sits in context at the cache-read rate for every later turn. The `incremental-tools` board row stops at the same place. |
| E. A harness hook injects it | **The only sound route for a payload** | The CLI installs `SessionStart` and `UserPromptSubmit` hooks that print a policy file (`cli/src/install.js:97` to `106`), and hook output reaches the model as context in this very session (observed). Whether it is retained in the next request, and whether a `PreToolUse` hook may supply a result, is unverified. Not gateway work. |

## 3. Definitions (the 10 % rule needs them; shadow and `on` read the same fact in opposite ways)

- **hit** (shadow): the model's next turn made the predicted call (same key). Here that means the model wanted the
  result, so a hit is what a note could have served. **target hit**: same tool and primary argument, other arguments
  (a different slice): a note would not have covered it.
- **false injection** (`on`): the same observation after a note was added. `outcome_of(predicted, next_turn_calls)`
  returns `redundant` (the call was made anyway), `overridden` (same target, other arguments) or `absent`. It reads
  the next request's history alone, so the rate is measurable from the next request.
- **used** is **not** observable from one request: a saved call is only an absence, and the model may never have meant
  to call. It is estimated as the shadow group's call rate minus the `on` group's (`avoided_rate`, withheld until both
  groups hold 30). Assignment to the two groups must be random per request. `layer_kit` modes are per process or per
  header, so the wiring owner needs a deterministic per-request split (a hash of the newest `tool_use` id, because no
  session id is available).
- **The 10 % rule** (spec) is the `on` false-injection rate per tool class, latched (`OnTracker`, window 30, verdict
  from 20). In `on` the error rate is `p(1 - u) + overridden`, where `p` is the shadow hit rate and `u` the rate at
  which the model heeds the note, so at `p = 0.9` it needs `u >= 0.89`. It does not catch a note nobody needed (a
  `p` near 0 keeps the error near 0), so the shadow gate is the break-even precision of section 6, not the 10 %.

## 4. The allowlist (named; an allowlist, not a blocklist)

`Read`, `Glob`, `Grep`: reads that write nothing, the same three as the `elide` step zero. **Every other tool name
is not on it and invalidates**: a turn holding one clears every held result and holds none of its own (`Bash`,
`Edit`, `Write`, `MultiEdit`, `NotebookEdit`, `Task`, `TodoWrite`, `WebFetch`, `WebSearch`, every MCP tool). `Read` is
allowed as a **pointer only**, never a payload (section 2, form B). `LS` and `NotebookRead` are left off: neither name
is verified in real traffic (`tool_result_reuse` lists both). The names are inferred from the harness, because the
event store keeps no tool names (`elide` step zero, section 5). A mixed turn (an allowlisted call beside a
non-allowlisted one) holds nothing, because the order is unknown; an error result is never held.

## 5. The predictor, and its accuracy on fixtures

A pure function of one request body (no session id, which the ledger does not hold). `prequential` replays the
history's tool turns in order: predict, score against what the model did, learn. The last turn's trial is the score
of the prediction made for the **previous** request, so each request carries its own answer (a test pins that it
equals what a prefix-only call would have predicted). Rules: `transition` (what followed this call before, seen
twice or more), `derived` (a Glob or Grep that named exactly one path, then a Read of it), `reverify` (an Edit or
Write of a path, then a Read of it). A rule's confidence is its own running hit rate, Laplace-smoothed after 3 trials,
and it speaks only at 0.6 or above.

Seeded fixtures with a **known answer** (the next call follows a 3-call cycle with probability `q`, else a
never-seen read; 900 turns, seed 7), measured by running the shipped functions:

| fixture | predictions | coverage | exact precision | class of the predictions |
|---|---|---|---|---|
| cycle q = 0.95 | 838 | 0.93 | 0.940 | history 838 |
| cycle q = 0.90 | 793 | 0.88 | 0.887 | history 793 |
| cycle q = 0.80 | 706 | 0.78 | 0.805 | history 706 |
| cycle q = 0.70 | 633 | 0.70 | 0.727 | history 633 |
| cycle q = 0.60 | 552 | 0.61 | 0.659 | history 552 |
| cycle q = 0.50 | 29 | 0.03 | 0.517 | history 29 |
| cycle q = 0.40 | 1 | 0.00 | 0 of 1 | history 1 |
| cycle q = 0.00 (pure noise) | **0** | 0 | none | none |
| derived q = 0.80 (400 Glob + Read pairs) | 397 | 0.50 of 800 turns | 0.788 | **needs_execution 397** |
| derived q = 1, the Read adds `limit` | 0 | 0 | exact 0 of 400, **target 400 of 400** | none |

What these show, and do not:

- Precision tracks the generator (0.887 at q = 0.9) and the predictor stays silent on noise. That is a mechanics
  check. **No real-traffic accuracy is known**: the event store holds no tool names and no transcript was read.
- A rule fires on its own lucky streaks near the edge (q = 0.5 fired 29 times at 0.517), which is why the shadow gate
  and the `on` gate are separate and neither is the threshold.
- **The accurate rule is the one with nothing to inject.** `derived` is right 79 % of the time, but it predicts a path
  that was never read, so its class is `needs_execution` on every prediction. `reverify` predicts a Read after an
  edit, class `invalidated` (a test pins it). Only a read loop (a poll, or a repeat after a pure-read turn) is
  `history`. The layer's ceiling is the share of tool turns that repeat an earlier read with no write between, which
  nothing here can size (section 7).
- Exact and target accuracy are reported apart (`rule_accuracy`): a name-only figure would call the `limit` fixture
  100 % accurate while a note could serve none of it.

## 6. Net accounting, priced with the real catalog (`pricing.cost_of_model`, catalog as of 2026-12-15)

An injection always costs the note, used or not. A hit avoids one request: its prefix read, the result it would have
written, and the `tool_use` it would have emitted. `breakeven()` prices both; `p*` is the shadow precision above which
an injection pays. Result 2,000 tokens, note 48, output 100 (all deliberately low; sizes are chars over 4):

| model | prefix | avoided per hit | note | `p*`, explicit breakpoint | `p*`, top-level `cache_control` |
|---|---|---|---|---|---|
| claude-opus-5-5 | 20k | $0.01600 | $0.000192 | 1.20 % | 61.2 % |
| claude-opus-5-5 | 90k | $0.03000 | $0.000192 | 0.64 % | 32.6 % |
| claude-sonnet-5-5 | 20k | $0.00800 | $0.000096 | 1.20 % | 61.2 % |
| claude-sonnet-5-5 | 90k | $0.01500 | $0.000096 | 0.64 % | 32.6 % |
| claude-haiku-4-5 | 20k | $0.00500 | $0.000048 | 0.96 % | 47.0 % |
| claude-haiku-4-5 | 90k | $0.01200 | $0.000048 | 0.40 % | 19.6 % |

The note is cheap against one avoided request, so price is not the problem: with an explicit breakpoint it pays at
about 1 % precision. A top-level automatic `cache_control` makes the note re-write the tail and costs about fifty
times more, so `pre_inject` stands down on it. What decides value is three things nobody has measured: how often a
model repeats a call whose result is already above (the ceiling), whether it heeds a note (`u`), and whether a note
that makes it skip a re-read leaves it worse informed. The last is a quality cost the ledger cannot see.

## 7. How the ceiling would be measured, and what is recorded

In `shadow` the layer writes one `layer_events` row per scored turn when a `record_event` is passed:
`tokens_avoided` 0, `tokens_spent` 0, `basis` `shadow_estimate`, and a `detail` holding only the rule name, the hit
flags and the class, so it can never add a dollar to any total (the `terminate_shadow` precedent). Counters
(`scored.<class>.<hit|target|miss>`, `<action>.<reason>`) give the class mix. The question to answer from them is what
share of scored predictions are `history` and exact; if it is small the layer is closed. A sanitized transcript pass
would size it sooner and is the owner's decision (`elide` step zero, decision 1); no transcript was read.

## 8. Guardrails and measurements

- **Kill switches** (each tested): `CHEAPER_LAYER_PRE_INJECT=off|shadow|on` (default off; a typo is off),
  `CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off: pre_inject|all`. `on` behaves as `shadow` (`on_not_built`).
- **Never raises, never edits**: a fault is counted and the caller's own body object is returned; a pass past 150 ms
  stands down (`budget_exceeded`). Tests feed garbage bodies and an injected fault.
- **Stands down** on `thinking`, a top-level `cache_control`, `context_management` (the provider clears results, so
  the history is not reliable), a non-Anthropic provider, a non-allowlisted predicted tool, no held result, an
  auto-disabled tool class, an unpriced model, and an unproven precision window.
- **Latency** (observed, `layer_kit` timer, 60 calls each): p95 0.48 ms on a 50-turn 200 KB body, 1.90 ms on a
  200-turn 800 KB body, 4.18 ms on a 200-turn 8 MB body. The spec's ceiling is 200 ms.
- **No prompt text**: a path is held in memory for one request (`repr=False`) and never emitted; a test feeds a
  sentinel path and body through events, rows and `repr` and searches the output.
- **Tests and mutation check** (heavy-run, `--local`, 2026-12-21). `test_pre_inject.py` is 39 tests. Its first run
  found one wrong count in my own test (ten error turns give 4 predictions, not 5, because a rule needs two repeats
  and three scored trials before it speaks); fixed, then 38 passed, and 39 once a test that feeds a real `Metrics`
  ledger was added (final run: 39 passed, baseline of the mutation runner). `scripts/mutation_pre_inject.py` breaks one line
  at a time in a temporary copy: **24 of 24 mutants killed, each by the test that names it** (the allowlist gaining
  `Bash`, the epoch bump removed, a mixed turn holding results, an error result held, threshold 0, uncalibrated
  confidence, no dedupe, outcome labels swapped, the tracker's `>=` and its missing latch, `cache_control`,
  `thinking` and `context_management` ignored, a copied body, a row claiming tokens, the shift sign, `derived`
  accepting many paths or errors, the window fed by every class, `reverify` dead, the time budget ignored, target
  hits uncounted, unpriced not checked, auto-disable ignored). Blast radius of the registration (importers of
  `LAYERS` and `FEATURES`: 7 files, run under an empty HOME because this machine's real `features.json` fails
  `test_layers_endpoint` on its own): first run **200 passed, 1 failed**. The failure was
  `test_layers_endpoint.py::test_the_body_shape_and_defaults`, which asserts `len(modes) == 6` and got `7 == 6`: a
  fifth pin my registration broke, now following `LAYERS`. Second run **201 passed**; third run, after the ledger test
  and the two `not_wired` refusal cases were added, **204 passed**, and the 24 mutants were killed again on the final
  tree. Not run: the full gateway
  suite, the app-importing files outside those seven, Cypress, any browser.

## 9. Overlap and the shared contract

One tool-call contract with `elide` and `tool_result_reuse`: key = tool name plus the hash of the canonical input,
allowlist `Read`/`Glob`/`Grep`, epoch invalidation, no session id. A test pins my side of it. The agreement is in
meaning, not in bytes: `elision.py` (`READ_ONLY_ALLOWLIST`, salted digests) and `tool_result_cache.py` (`call_key` is
SHA-256 over tool, canonical input and cwd, and `READ_ONLY_DEFAULT` lists five names) were read on their unmerged
branches on 2026-12-21, and neither is on `origin/dev`. `pre_inject` owns only the call predictor; whichever layer
lands second adapts `make_call`, `call_key` and `ALLOWLIST` (about ten lines) rather than importing them. **My
`history` class duplicates `elide`'s candidate rule** (allowlisted tool, same key earlier with a non-error result, no
non-allowlisted call since, a mixed turn skipped; `elision.py` `_scan` and `_pair`, read on its unmerged branch) until
one of us lands, and `elision.py`'s `predict(key, tool, input)` could answer my class. Only the next-call rules, the
outcome definitions and the break-even maths are this layer's alone. The contract note is in the shared notes folder.

## 10. Registration, and what is not done

One commit adds `pre_inject` to `layer_kit.LAYERS` (one name per line), one `Feature` row with `wired=False` (so the
admin switch is refused until something calls it), and relaxes the pins that assert the exact tuple, its length, the
not-wired set and the header-kill list; a later commit relaxes a fifth, `len(modes) == 6` in `test_layers_endpoint.py`,
which only a red run showed. The refusal cases in `test_features.py` and `test_features_api.py` and the "Not wired"
row of `docs/feature-toggles/2026-12-21-features-tab.md` follow PR #38 (`multi_probe`), the same shape. Any sibling
that registers conflicts on the same lines, and a conflict keeps both names. Not done, by design: any seam in `app.py` or
`more_layers.py` (board hard rule 1), any `on` behaviour, a holdout assignment, the tagline and dashboard.

## 11. Decisions for the owner

1. Close the gateway form of payload pre-injection (this doc), or ask for the harness-hook route (form E), which needs
   its own spike on what a hook may supply.
2. Whether to spend a sanitized transcript pass on the repeat-call ceiling before any shadow run.
3. Whether the shadow observer is worth a seam at all, given `tool_result_reuse` covers the in-history duplicate.

## 12. Not verified

- That a model heeds a pointer note, how often it repeats the call anyway, and what a skipped re-read costs in quality.
- Real-traffic accuracy and the real share of `history` predictions.
- That the harness sends `x-session-id`; the real tool names; which cache-control form Claude Code sends.
- That a hook's output is retained in the next request, and what a `PreToolUse` hook may supply.
- The API's behaviour for an inserted assistant turn under thinking.

