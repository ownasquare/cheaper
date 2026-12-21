# relevance_decay: step zero

Read on `origin/dev` `96dd963` (2026-12-21). Spec: `2026-12-21-ast-diff-set-spec.md` section 2. Survey:
`2026-12-21-ast-diff-set-survey.md`. **observed** = read here, with file:line. **inferred** = not checked.
Nothing here was measured on real traffic.

## 1. Go / no-go

**GO: a scorer library plus shadow numbers, not wired.** The spec asks for it, the sibling `prune` has no code to
fold into, and the hard part (prefix stability) can be solved in a pure library. Expect a small payoff: the
cold-cache pool is thin (3, row 7), so v1 acts only at a cold checkpoint, and a warm checkpoint almost never pays (5).

## 2. Insertion point (observed)

| What | Observed |
|---|---|
| Seam | `more_layers.py:103-161` `apply_more`; its mode map is the fixed tuple `("hoist","delta","budget","prefetch")` at `:110`. `relevance_decay` is **not** a stage: it scores and never edits. |
| Mode switch | `layer_kit.py:90-108`: `layer_mode` returns `off` for a name not in `LAYERS` (`:43`). A kill switch needs the name there. |
| Ledger | `metrics.py:744` `record_layer_event(layer, *, tokens_avoided, tokens_spent, calls_avoided, model, token_class, request_id, session, basis, detail, ts)`; dollars valued there, NULL when unknown; one row per `(request_id, layer)`. |
| Cache | `cache_prefix.py:45` `TTL_SECONDS = 300`; `:283` `PrefixTracker` (bounded per-session LRU), copied in shape only. |
| Consumers | None on `dev`. The trim layer (`layers.py:88` `TrimConfig`) uses provider-native `context_management` (`exclude_tools`, `keep_tool_uses`): by age and tool name, no per-item input. |
| Pinning tests | `tests/test_layer_kit.py:30-31` asserts `LAYERS` is exactly the six; `tests/test_features.py:50,53` asserts every `states == MODES` feature id equals `set(LAYERS)`. Adding a layer edits both, in one commit. |
| Literal marker | `x-cheaper-literal` is **not** on `dev` (grep matched two survey docs only). Proposed: `literal=True` or that header keeps everything. |

## 3. Premise checks

| # | Premise | Result |
|---|---|---|
| 1 | "Referenced" without a model | **Defined** (4a): identifier or path overlap with a LATER assistant text, `tool_use` input or user text. A later `tool_result` is not a reference: a tool returns what was asked for, which says nothing about whether the model still needs the old result. |
| 2 | Keep-set, open decisions | **Defined**, a closed list (4b); each reason is counted. |
| 3 | Shorter digest, no model | **Defined**, a deterministic template (4c); not shorter by a floor means `keep` (`no_gain`). |
| 4 | Interface to `prune` | observed: `git -C .claude/worktrees/layer-prune-97cba8 log origin/dev..HEAD` is empty; its one file is an untracked `scripts/prune_ceiling.py` (a ledger model of the cold-call pool; it says it cannot measure the removable share `f`). Its feasibility doc `2026-12-20-importance-prune-feasibility.md` is **not on `origin/dev`**. No scorer exists to agree with, so I **defer on what to do with a candidate** (drop, digest, threshold: prune's) and **publish the scoring interface** (6). `to_scores` is the one adapter if prune lands a scorer first. |
| 5 | Prefix stability | **Solved by construction** (5): decisions are a pure function of the history up to a checkpoint step, replayed between cold checkpoints. |
| 6 | Overlapping siblings | observed, all at 0 commits: `ast-diff`, `dead-code`, `substring-hoist`, `multi-probe`, `incremental-tools`, `tool-result-reuse`, `packing`, `external-memory`, `patterns`, `quota`, `race`, `rewrite`, `template-select`, `toolsubset` (the last two have an untracked `scripts/*_ceiling.py`). Shared bytes: `LAYERS`, `FEATURES`, the board. Re-checked before the PR. |
| 7 | How often is the cache cold | observed in `2026-12-21-step-one-traffic-measurement.md` 3.1 (read, not re-measured): 1,162 of 137,485 later calls (0.85%) came over 5 minutes after the previous call, and 95% of those still read the cache (a 1-hour entry is in play). A gap over 300 s is **not** proof of a cold cache. |

## 4. Definitions

**(a) Referenced.** A round is one assistant message. `step(i)` = assistant messages before message `i`, plus one
if `i` is itself assistant; `now` = the number of assistant messages. Anchors: paths (with a slash, or a bare name
with a known extension: weight 1.0) and code-like identifiers (an `_`, an inner capital or a digit; 10+ chars 1.0,
shorter 0.5). A `tool_result` also takes the anchors of the `tool_use` that produced it. An item is referenced at
step `s` when its shared anchor weight with one later message at step `s` is at least 1.0. No stop-list: counting
a common anchor keeps more, the safe direction. An item with no anchors cannot be seen referenced, so its silence
says nothing: exempt (`unanchored`).

**(b) Keep-set.** Decay applies only to `tool_result` payloads and assistant `text`. Exempt, each reason counted:
`first_user`, `user_text`, `tool_use`, `open_tool_use` (no result yet), `error_result`, `thinking` (signed), `binary`,
`client_breakpoint` (the client's own `cache_control`), `recent` (referenced within `keep_last_rounds`),
`open_marker` (assistant text with a question, TODO, decision or option marker), `too_small`, `unanchored`,
`literal`, `no_gain`. `system` and `tools` are never items. Misses (inferred): a decision stated only inside a tool
result the model never names again; a digest keeps the names, and a consumer acts only at a cold checkpoint.

**(c) Replacement.** `compress` keeps head and tail lines and marks the elision; `digest` is one bracketed line
(line and char counts, up to six anchors, first and last non-empty line cut to 80 chars). Deterministic, made for the
request; the library stores and logs only counts and hashes.

**(d) Decay.** `exp`: `0.5 ** (age / half_life)`; `linear`: `max(0, 1 - age / horizon)`; `age = now -
last_referenced_step`. `compress` under `compress_below`, `digest` under `digest_below`. Defaults, untuned: exp,
half-life 12 rounds, 0.5 and 0.25, keep the last 6.

## 5. Prefix stability and the net saving

A decision that changes between turns moves the cached prefix. So the decision is a pure function of the history
**up to a checkpoint step `c`** (same prefix in, same output out), and `c` moves only at a cold call:

* first sight of a session: no decisions (an unknown cache state is treated as warm);
* a gap longer than the session's cache lifetime (3,600 s until usage shows no 1-hour write, then 300 s): **cold
  checkpoint**, `c = now`, decisions recomputed (an item referenced again un-decays here: the prefix is written
  anyway);
* any later call: **replay**, decisions as of the stored `c`; turns after `c` are untouched;
* history shorter than `c` (the client compacted): reset;
* two replays that read nothing from the cache: the session switches itself off (as `cache_prefix` does).

Net, in fresh-input-token equivalents (read 0.1, 5-minute write 1.25), `D` = tokens removed:

* cold commit `1.25*D` (the prompt is written anyway; fewer tokens written; a 1-hour write would be 2.0);
* replay `0.1*D` per call;
* warm commit (off by default) `0.1*T - 1.25*(T - D)`, `T` = tokens from the first changed message to the end. With
  `T = 50,000`, `D = 10,000` that is `-45,000`: 45 replays to break even. In general `N = (1.15*T - 1.25*D) /
  (0.1*D)`: within 20 replays only when `D` is at least 35% of `T`. **Corrected after the build** (the first draft
  said it almost never pays): that depends on `D/T`, which is unmeasured, so v1 keeps it off.

## 6. Interface

`plan_decay(body, cfg, as_of_step, literal) -> DecayPlan` (pure scorer); `DecayMemo` (bounded per-session state);
`decide(...) -> DecayDecision` (cache-aware: the levels that apply to THIS request, `D`, the equivalents);
`observe(...)` (mode switch, timer, event; the one entry a gateway would call); `record_outcome(...)` (one ledger row,
only when a consumer reports it applied and the provider reported usage); `to_scores(plan)` (the `prune` adapter);
`reference_apply(body, decision)` (copy-on-write, for consumers and tests; the gateway never calls it). Item identity
is `"<message>.<block>"` plus a content hash, checked before a replay.

## 7. Tests, instrument, unverified

Tests that fail without the change: recent preserved vs unreferenced flagged; the keep-set never decays (each
reason); determinism; prefix bytes identical across replays, with a naive every-turn control that must differ; cache
gating; net arithmetic; kill switches (env, `CHEAPER_LAYERS_DISABLE`, header); shadow never edits; no prompt text in
events; p95 under budget on a 400-message fixture; bounded input. A mutation script breaks one line at a time and
requires the named test to go red. Fixtures only; no transcripts, no event store.

Unverified: the real share of items a session leaves unreferenced (needs shadow on live traffic), the real
cold-checkpoint pool per session (prune's script is the instrument), whether any consumer will exist. Defaults are
guesses.
