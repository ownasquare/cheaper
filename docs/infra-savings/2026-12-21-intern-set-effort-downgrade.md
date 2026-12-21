# Intern set, layer 2: `effort_downgrade` (advice only, phase one-b)

Written 2026-12-21 against `origin/dev`. Spec: `2026-12-21-intern-set-spec.md` section 2. Survey:
`2026-12-21-intern-set-survey.md` (sections 1, 2 and 5.2). For the decide-path owner:
`2026-12-21-intern-set-effort-downgrade-cover-note.md` and `2026-12-21-intern-set-effort-downgrade.patch`.
**observed** means read in code on `origin/dev` or in the provider docs fetched 2026-12-21; **inferred** means
reasoned, not checked. A grep that matched nothing is written "my grep did not match".

## 1. Verdict

Build the advisor and keep it off and unwired. It recommends nothing today, and that is the honest result: the one
input it needs, an outcome label, does not exist on the gateway. It is still worth having, for two reasons that
no landed code covers: it reads the field the provider actually uses (the gateway's own reader does not), and it
counts how much traffic any effort policy could ever reach. The saving is bounded above by 7.6% of spend before any
eligibility filter (section 5); nothing here claims a saving.

Shipped: `app/effort_downgrade.py` (pure advisor, `advise(task_class, session, requested, *, model, ...)`, per-session
state, shadow counters, `observe_request` for the handler), `tests/test_effort_downgrade.py`,
`scripts/effort_downgrade_ceiling.py` with its test, a mutation check, one `layer_kit.LAYERS` name, one `wired=False`
`Feature` row, and a `git apply` patch plus cover note. It writes no effort and edits no router, handler or
fingerprint code (board hard rule 1).

## 2. The premise checks (survey section 5.2, and the ones step zero added)

| Premise | Result | Evidence |
|---|---|---|
| (a) A success label exists | **No.** | Observed: my grep for `stop_reason` over `app.py` did not match (control: `effort`, case-insensitive, matched on 44 lines). `learning_store.observe_request` is called from `app.py` (record only, off unless `ROUTER_LEARNING=record`; its own docstring still says "NOT WIRED", which is stale) and stores `sim_next`, a similarity, not a label; `success_bias.py` is not on `origin/dev` (my `git ls-tree` over `app/` for `success`, `resize`, `ledger` and `outcome` names printed nothing; control `model_switch.py` printed 1). `~/.cheaper` has 19 entries and none named `learning` (control: `metrics` matched 3). |
| (b) "Explicit" can be told from a default | **No.** | The Anthropic field is the top-level `output_config.effort` (low, medium, high, xhigh, max); absent means the model's default (`medium` on opus-5-5 and haiku-5-5, `high` on the others). `app._extract_effort` never reads it (my grep for `output_config` over `app/` matched only `temp_adapt.py`, about `.format`), and `metrics.normalize_effort` folds xhigh and max into high. The gateway's own database here has 94 decisions, 4 with an effort (3 high, 1 medium; 81 `none`, 9 null). |
| (c) The original effort is available for retry | **No wire form.** | A retry is a new client request. `advise` returns `restore_to`, the level the request would otherwise have run at, for a consumer that detects a re-ask. |
| (d) New: lowering effort between requests is free | **No.** | Provider doc, effort page: top-level effort "shapes the rendered prompt", so changing it between requests can invalidate all or part of the cached prefix. The cache-safe form is per-message effort (section 4). |
| (e) New: the output saving is real and sizeable | **Unmeasured, capped.** | The provider says effort changes all output tokens, but on Claude Opus 5 "changing effort does not reliably shorten responses": it moves thinking volume. The events store has no effort field, and `metrics._THINK_TOKENS` is labelled illustrative. Section 5 bounds it. |

## 3. Boundary: one outcome ledger, not a third (survey section 2)

| Thread or code | What it owns | Where `effort_downgrade` stops |
|---|---|---|
| `model_switch` (landed; board row says `838a7d3`) | The one injected evidence seam, `(task class, model) -> True / False / None`, its strict-bool rule, its eligible classes and its conversation key. | The same seam with a level added, `(task class, model, level)`; a test pins the bool rule and the class tuple equal to `model_switch`'s, and the key is `model_switch.conversation_key`. This module stores no outcome. |
| `success_bias` (unmerged, worktree only) | The one outcome rule (`outcome(sim_next, status, tau)` per `model_switch`'s doc) and its threshold. | Not read from the unmerged worktree, not copied. When it lands, one function over `(task class, model, level)` can answer both layers. |
| `learning_store` (landed and called from `app.py`; record only, off unless `ROUTER_LEARNING=record`) | The only persisted turns: `effort`, `task_class`, `status`, `sim_next`. | Not read. Its `effort` column is filled by `_extract_effort`, which cannot see `output_config.effort`, so no `(class, model, level)` cell can be filled from it until that reader is fixed (cover note, fact 1). |
| `resize` (PRs #49 and #53, open; `marginal_resize` in the spec) | Shrinking the prompt, mostly to a pricing cliff. | A different lever (input, not effort). Inferred from the PR titles and `model_switch`'s doc, not read. |
| shipped `fingerprints_grok.advise_effort` | The only effort WRITE: xai route, off by default, only where the caller wrote none. | The same fail-closed rule for a present field. Effort writes are decide-path ground. |

## 4. Design

The first rule that applies stops the advice, and its name is the recorded `reason`: `no_session`, `unknown_model`,
`no_cache_safe_form`, `client_per_message`, `thinking_pinned`, `mid_tool_loop`, `ineligible_class`, `unknown_level`,
`explicit_raise`, `explicit_request`, `client_varies`, `already_lowest`, then `recorded_failure` or `no_evidence`,
and last a downgrade. `applied` is always False.

- **Per-message wire only.** A recommendation names `wire="per_message"`, the one form that keeps the cache: beta
  header `mid-conversation-output-config-2026-07-01`, models fable-5-2, mythos-5-2, fable-5-1, mythos-5-1, opus-5-5,
  opus-5, sonnet-5-5 and haiku-5-5. Every other model stands down (`no_cache_safe_form`): pinning a whole
  conversation to a lower level at its first call would also lower its later code and tool turns. The provider
  returns 400 for a per-message change when thinking is `disabled` (opus-5, haiku-5-5) or `between_tools`
  (sonnet-5-5), so those stand down (`thinking_pinned`); a client that sends its own per-message effort is steering
  (`client_per_message`); the new level starts only at a user turn with new input, so a tool-result turn stands
  down (`mid_tool_loop`).
- **Fail-closed on a present field.** Any present `output_config.effort` counts as an explicit request and stands
  down. Only a request with no field is lowered, below the model default. `policy="constant"` (off, not wired) also
  lowers a level the client never changed in this conversation. A level the client RAISES mid-conversation is an
  explicit raise and latches the stand-down for that conversation.
- **Target.** The lowest level below the effective one with evidence True and above every level with a recorded
  failure, so the spec's test holds: a previously successful low class is downgraded, a failed class is not. An
  unknown cell is never success; a non-bool answer or a fault is unknown.
- **State.** Per conversation, in memory, 2,048 entries, one hour: the levels the client sent and two latches. Never an
  outcome, text or raw id.
- **Deviations, recorded.** (1) `advise(task_class, session, requested, *, model, ...)`: the survey's signature plus
  `model`, because levels are calibrated per model and `decide` can change models between turns, so evidence is
  keyed `(class, model, level)`. (2) The spec tracks success "per task class and per session"; the session state
  holds levels only, and the success evidence is read across sessions from the shared ledger, since one session has
  too few labelled turns. (3) `est_tokens_avoided` is always None.

## 5. The ceiling, from the real per-call ledger

`python3 scripts/effort_downgrade_ceiling.py` reads the local event store read-only and prints counts and rounded
dollars (run 2026-12-21, observed): 68,796 main-thread calls in 267 sessions (sub-agent calls excluded: 68,959; other
harnesses excluded: 43,148). The repriced total is [amount omitted], of which OUTPUT is [amount omitted], **9.59%**.

| Served model | Calls | Output $ | Total $ | Advisor can act (per-message form) |
|---|---|---|---|---|
| claude-opus-5 | 59,001 | [amount omitted] | [amount omitted] | yes |
| claude-fable-5-1 | 3,350 | 330.32 | [amount omitted] | yes |
| claude-opus-4-8 | 5,252 | 217.71 | [amount omitted] | no |
| five other rows (sonnet-5, haiku-4-5, opus-4, gemini, gpt) | 1,193 | 234.64 | 381.09 | no |

Four calls (claude-opus-4 x3, claude-haiku-4-5 x1) carry [amount omitted] of output at an identical 0.8333 share, which
looks like fixture data; without them the output share is 8.67% ([amount omitted] of [amount omitted]). They are not actionable
and not in the figure below. The two models it can act on carry [amount omitted] of output, **7.58% of all spend**. That is the physical upper bound
(every output token removed on every call), not an estimate. A lower level removes only part of the output, and the
share `q` is not in the ledger (the store has no effort field). For scale only: `q` = 25% on every call would be at
most [amount omitted], 1.89% of spend. The ledger holds no text, so the eligible share (explain, summarize, review, outside a
tool loop) is unknown, and the cover note of `model_switch` records that real Claude Code traffic is mostly a tool
loop or code, which stands down. **Inferred, not measured:** the real ceiling is a small fraction of that 1.89%. The
layer therefore stays off, and its first product is the `COUNTS` measurement (how many requests carry the field, how
often a conversation changes it), not a saving.

## 6. Tests and mutation check: NOT YET READ

The proof of record is one heavy-run job, queued 2026-12-21 03:03: the existing handler and registration tests on
`bee6558` (the control), the same plus the new files on the registered tree, the seam test without the patch (must
be red) and with it (must be green), then the 34-mutant check. At 03:17 it was still waiting for the Mac's memory
pressure and load to fall and had printed nothing, so **no pytest result is claimed here**. What exists and is
unrun: 29 test functions in `test_effort_downgrade.py` (some parametrized), 5 in `test_effort_downgrade_ceiling.py`,
and 5 in the seam test that ships inside the patch. This section is replaced by the real output when the job prints it.

## 7. What it touches

New: `app/effort_downgrade.py`, `tests/test_effort_downgrade.py`, `tests/test_effort_downgrade_ceiling.py`,
`scripts/effort_downgrade_ceiling.py`, the mutation check, this doc, the cover note and the patch. Edited:
`layer_kit.LAYERS` (one name) and `features.py` (one `wired=False` row in "Model choice"); `test_features.py` needs
no edit, because dev's unwired check is a subset check that later libraries may join. Not touched: `app.py`, `router.py`, `fingerprints_*`, `_forward`, `tagline.js`,
`dashboard.html`. The patch is the only proposal for `app.py`; it collides textually with the unapplied
`model_switch` patch at one anchor (cover note).

## 8. What is not verified

- The per-message wire form was read from the provider docs and never sent to the provider.
- Whether Claude Code sends `output_config.effort` at all: no request was captured, and the gateway's own database
  has 94 rows. The shadow `COUNTS` (`field:present`, `field:absent`) exist to answer exactly that.
- `q`, the share of output a lower level removes, and the eligible share of traffic: both unmeasured.
- The patch against the live tip after today; the seam against a real provider (the upstream is mocked); the counters
  on `/api/v1/layers`; the Features tab; CI.

## 9. Follow-ups (proposed, none started)

1. The decide-path owner reads `output_config.effort` in `_extract_effort` (cover note, fact 1). Until then every
   effort column on the gateway is blind to the main Anthropic field.
2. After the seam runs in shadow on real traffic, read `COUNTS` and decide whether `policy="constant"` is worth
   offering; that is a product decision.
3. When `success_bias` or the learning loop lands, one function over `(task class, model, level)` serves both this
   layer and `model_switch`.
