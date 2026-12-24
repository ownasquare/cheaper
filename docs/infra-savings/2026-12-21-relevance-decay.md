# relevance_decay: a scorer library, shadow numbers, net accounting

Spec: `2026-12-21-ast-diff-set-spec.md` section 2. Step zero (definitions, insertion point, premise checks):
`2026-12-21-relevance-decay-step-zero.md`. **observed** = run or read here; **inferred** = not checked.

## 1. What this is

An advisory scorer. It reads a Messages body, scores each tool result and assistant note by the rounds since it
was last mentioned, and says keep, compress or digest. **It edits nothing**, is not an `apply_more` stage, and has
no caller on `dev`. Off by default; `shadow` records what it would do; `on` only tells a consumer it may act.

| File | Role |
|---|---|
| `cli/assets/gateway/app/relevance_decay.py` | the library (`plan_decay`, `decide`, `observe`, `record_outcome`, `to_scores`, `reference_apply`) |
| `cli/assets/gateway/tests/test_relevance_decay.py` | 36 test functions, 66 cases |
| `scripts/relevance_decay_mutation_check.py` | breaks one line of a copy at a time (16 mutations) |
| `scripts/relevance_decay_fixture_ceiling.py` | the synthetic ceiling in section 4 |
| `layer_kit.py`, `features.py`, two tests | the name in `LAYERS`, one `Feature` row (`wired=False`), two pinning tests made additive |

Not touched: `router.py`, `fingerprints_*`, effort code, `app.py`, `_forward`, `tagline.js`, `dashboard.html`.

## 2. How it decides

* **Reference, no model:** a path or code-like name shared with a LATER assistant text, `tool_use` input or user
  text. A later `tool_result` is not a reference. Keep-set and "open decisions": a closed list of reasons, each
  counted (step zero 4b).
* **Prefix stability:** a decision is a pure function of the history up to a checkpoint step. The checkpoint moves
  only on a cold call (a gap past the session's cache lifetime, 3,600 s until usage shows no 1-hour write); a
  warm call replays it; a session's first call decides nothing. Tested: for nine replays the decided prefix is
  byte-identical, and a scorer that re-scores every turn is NOT (the control).
* **Net accounting**, fresh-input-token equivalents, `D` = tokens removed, `r` and `w` = the served model's cache
  read and 5-minute write price over its input price: cold commit `w*D`, replay `r*D` per call, a warm checkpoint
  `r*T - w*(T - D)` (`T` = tokens from the first changed message to the end). It pays back in
  `N = ((w - r)*T - w*D) / (r*D)` replays, so within 20 calls only when `D` is at least 35% of `T` at `r` = 0.1,
  53% at 0.05 and 70% at 0.025 (the fixtures' `D/T` 74% pays in 4 replays and 27% needs 31, both at `r` = 0.1).
  Off by default (`allow_warm`). **This corrects step zero 5, which said a warm checkpoint almost never pays: that
  depends on `D/T`, which is unmeasured on real traffic.**
* **Ledger:** `record_outcome` writes one `layer_events` row under `relevance_decay`, basis `decay_net_estimate`,
  `token_class="in_tok"`; a net loss goes in `tokens_spent`. Only when a consumer says it applied the levels and
  the provider reported usage. Counts, sizes and hashes only; a test checks no prompt text reaches an event.

## 3. For a consumer (`prune`, a compression layer)

There is no consumer on `dev`, and the `prune` worktree holds no commits, so no interface was agreed. Mine, and
who owns what: **decay owns the score and the cache gating; the consumer owns what to do with a candidate** (drop,
digest, its own threshold). If `prune` lands its own scorer first, `to_scores(plan)` (`key -> 0..1`, 1.0 for the
whole keep-set) is the one adapter.

```python
d = relevance_decay.observe(body, session=sid, headers=req_headers, env=env, sink=sink)   # None when off
if d is not None and d.act:                       # mode "on", a cold checkpoint or a replay, something to do
    body = relevance_decay.reference_apply(body, d)          # or the consumer's own edit of d.levels
...
relevance_decay.observe_usage(sid, usage)                    # after the answer: learn the cache lifetime
relevance_decay.record_outcome(d, usage, record_event=METRICS.record_layer_event, model=m,
                               session=sid, request_id=rid, applied=True)
```

`x-cheaper-literal` is proposed here (not on `dev`): with it set the plan keeps everything.

## 4. Fixture ceiling (synthetic, not a forecast)

`python3 scripts/relevance_decay_fixture_ceiling.py`: a session of `R` rounds, each reading a file of about 860
tokens, no system prompt or tools in the count, one cold gap at round `R/2`, the checkpoint replayed after it.
"Named again" is the share of old results the model mentions 15 to 34 rounds later.

| Rounds | Named again | Prompt at the cold call | Removed `D` | `D` / prompt | Saved, share of the session's input cost |
|---|---|---|---|---|---|
| 60 | 0% / 30% / 60% | 18.6k | 6.4k / 5.4k / 4.5k | 35 / 29 / 24% | 15.4 / 12.8 / 10.8% |
| 100 | 0% / 30% / 60% | 31.2k | 17.6k / 14.7k / 12.3k | 56 / 47 / 39% | 26.0 / 21.7 / 18.1% |
| 200 | 0% / 30% / 60% | 62.7k | 45.6k / 42.9k / 39.1k | 73 / 68 / 62% | 34.2 / 32.1 / 29.2% |

How to read it: a **session with no cold gap saves nothing**, because v1 never moves a warm prefix. The table is
the saving for a session that has exactly one. The real prompt carries a system prompt and tool definitions that
decay never touches (mean real prompt: 339k tokens, `2026-12-21-step-one-traffic-measurement.md` 3.2), so `D` /
prompt will be lower than here. Real traffic: 1,162 of 137,485 later calls (0.85%) came over 5 minutes after the
previous one, and 95% of those still read the cache, so a true cold call is rarer still. **The real ceiling is the
share of sessions with a true cold call times these figures, and neither factor is measured.** Shadow counts it.

## 5. Verification

| Check | Result | Layer of proof |
|---|---|---|
| The 36 test functions (66 cases), run in-process by a shim that supplies only `parametrize`, `monkeypatch` and `tmp_path` | 66 passed, 0 failed | **in-process, not pytest** |
| The same file under pytest through heavy-run (`--local`; the remote host has Python 3.9 and no pytest) | **not run.** The heavy-run job waited 30 minutes and ended `NOT RUN` (swap at 8 GB or more, pressure 2). CI on PR #28 is the pytest proof and was queued when this was written | pytest |
| Mutation check, 16 one-line breaks of a copy of the module, with the in-process shim | 16 of 16 caught | in-process |
| Latency, `plan_decay` on 401 messages, 25 runs, the `layer_kit` timer, a machine at load 20 to 30 | p95 53 to 58 ms (budget 200) | measured |
| Added latency on a request when the layer is `off` | one env read, no analysis (a test makes `decide` fail if it is reached) | tested |

What running it found, none of which a read of the code showed:

1. `memo or MEMO`: an empty `DecayMemo` defines `__len__`, so it is falsy and every fresh memo silently became the
   process-wide one. Fixed (`MEMO if memo is None else memo`); five gating tests failed before.
2. A quadratic path regex made 401 messages cost 254 ms, over the 200 ms layer budget. Now linear: 49 to 58 ms.
   Same plan hashes before and after, so the output did not change.
3. The mutation check found two vacuous or mis-aimed tests: the abort test never had a checkpoint in force, so it
   could not tell "reset on abort" from "never set"; fixed, then caught. (A third "survivor" was a bug in my own
   harness: it compared a test name for equality where the real script uses a substring.)
4. My first fixture for the warm-checkpoint test put a shared name in a kept user turn, which made every old
   result "recently referenced" and the plan empty. A name shared with old results is a reference to all of them.

Kill switches, each tested: `CHEAPER_LAYER_RELEVANCE_DECAY` (off, shadow, on; a typo is off), `CHEAPER_LAYERS_DISABLE=1`,
header `x-cheaper-layers-off` (`relevance_decay`, `all`, a list). Another layer's name in that header does not
switch this one off. `shadow` and `on` compute the same decision; neither touches the body.

## 6. Affects, unverified, follow-ups

* **Affects:** the name `relevance_decay` in `layer_kit.LAYERS`; one `Feature` row (`wired=False`, so the Features
  tab lists it and refuses a switch with `not_wired`); `test_layer_kit.py` and `test_features.py` no longer pin the
  exact six layers and the exact two unwired ones (every sibling layer edits the same lines). Nothing else runs it.
* **Unverified:** the real share of items a session leaves unreferenced; the share of sessions with a true cold
  call (the figure that bounds the saving); whether a digest costs the model an extra round trip to re-read what
  it needed; the defaults (half-life 12, thresholds 0.5 and 0.25, keep 6), which are guesses; pytest on the final
  commit (section 5).
* **Known limit:** a re-read of a file counts as a reference to the old result, which keeps it. That is the safe
  direction and lowers the ceiling.
* **Follow-ups, none started:** a consumer that applies `levels` (the `prune` owner, at a handler seam: board hard
  rule 1); a shadow run on live traffic to measure the two unverified shares; the `prune` adapter once its scorer
  exists; `x-cheaper-literal` as a shared marker.

## 7. Catalog cache ratios (2026-12-23, spec 003 T5)

* **Was:** `relevance_decay` and `cache_prefix` (`hoist`, `delta`) assumed a cache read costs 0.1x input. The price
  catalog says 0.05x for Opus and Sonnet 5.6 and 5.5 and 0.025x for Fable and Mythos 5.2 and 5.1, so the figures were
  wrong for current models.
* **Now:** `cache_prefix.cache_ratios(model)` reads `pricing.rates_for(pricing.resolve_model(model))` and divides by
  the input price. `CacheCtx` carries the request body's `model` (the model the gateway serves). No model, no
  catalog row, a zero read price or a fault keeps 0.1 / 1.25 / 2.0. A catalog row that publishes no cache price
  bills that traffic at the input price, as `pricing` does everywhere else.
* **Which figures change:** estimates only (`hoist` and `delta` `est_tokens_avoided`; `relevance_decay` `equiv`,
  `warm_net`, `warm_breakeven` and so which warm checkpoints it accepts). No served request changes: nothing
  applies a `relevance_decay` decision. 10,000 cache-read tokens on `claude-opus-5-6` now estimate 9,500, not 9,000.
* **Checked:** the Anthropic ratios against `model_prices.json` (as of 2026-12-15) and against the provider's
  pricing page (platform.claude.com/docs/en/about-claude/pricing, read 2026-12-23). Other providers' rows were
  not checked against their own pages.
* **Tests:** `test_cache_prefix.py` and `test_relevance_decay.py` (new catalog-ratio cases). The older
  `relevance_decay` arithmetic tests now run on `claude-sonnet-4-6`, whose catalog read ratio is 0.1.
  The expected estimates in `test_hoist.py`, `test_delta_context_usage.py` and `test_more_layers.py` moved to
  the 0.05 figures, because their fixtures are `claude-sonnet-5-5`.
* **Open, same constants, not changed:** `arg_elide`, `early_exit`, `prompt_compress`, `prompt_drop`,
  `query_rewrite`, `prefetch_elide`, `packing`, `result_hash`.
