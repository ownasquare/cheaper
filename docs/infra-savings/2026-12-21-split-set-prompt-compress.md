# Layer 5 of the split-collapse set: predictive system-prompt compression (`prompt_compress`), phase two

Spec: section 5 of `2026-12-21-split-set-spec.md` (owner text). Survey: `2026-12-21-split-set-survey.md` section 5 item 5. Written
2026-12-21 against `origin/dev` `d7d9979`. Deliverable asked for: a feasibility doc and a shadow-only library; nothing wired.

Labels: **observed** = I ran it or read it this session (file, line or URL named); **relayed** = a sibling doc or the board says
it and I did not re-derive it; **inferred** = reasoning, no control run. No session transcript was read: every number about live
traffic comes from `2026-12-21-step-one-traffic-measurement.md`, which I read and did not re-run.

## 1. Verdict (the page to read)

**Never worth it as specified.** The shadow library is delivered and wired to nothing. Four reasons, each enough alone.

1. **The gateway authors no `system` text** (observed, section 2). The relayed "Cheaper authors a few hundred tokens" is **inferred** to be
   the savings-line instruction: `cheaper taglines` writes a 918-character (263 `est_tokens`) block into seven non-Claude harnesses'
   instruction files, and the Cheaper plugin wires Claude Code with equivalent text, which I did not measure. Where a harness puts that
   text on the wire is its own choice and is unmeasured here. Cheaper's request-time text (the cascade instruction and the
   output-budget hint) goes in the last user turn, never in `system`.
2. **"Segment" and "required" have no wire form** (section 3). A system prompt is one string or a list of blocks, with no delimiter and no
   marker. Read honestly, a segment is one block and everything is required unless the caller says otherwise. With every client that
   exists today the would-compress set is empty by construction.
3. **The provider forbids the move** (section 4, read this session). `system` must stay identical for the life of a conversation. After a
   thinking block exists, a changed `system` fails the prefix check: a 400 on Fable 5.2, Mythos 5.2 and Mythos 5.1, a possible 400 on
   Fable 5.1, Opus 5.5, Sonnet 5.5 and Haiku 5.5. The only legal form is a pure function of the original `system`, applied on the first
   request and replayed unchanged on every later one, through a restart too. A task class that changes turn to turn is the opposite.
4. **The money is small and the sign flips mid-session** (section 5). Pinned from call 1 and independent of class, the ceiling is
   **0.218% of total spend per 1,000 head tokens removed** (I recompute the relayed 0.216% to 1%). One mid-session switch rewrites the
   whole prefix and breaks even after **295 to 3,904 calls** against a median session of 203, so it needs about 14,500 tokens removed at
   once; on the newer models whose reads cost 0.025 of base it takes about four times longer.

There is also a design contradiction. "Tracks relevance across turns" means the verdict exists only after turns have happened, which is
after the cache and the thinking already exist. The decision arrives exactly in the costly regime.

**What I recommend:** keep the library as a measuring device only, do not register the layer (no admin toggle for something that should
not be switched on), and if the owner wants the one real saving, shrink Cheaper's own savings-line text at the source, at install time, where
it takes effect from call 1 of every new session. If the Claude Code text is the size of the 263-token block (not measured), that is worth
about 0.057% of spend at the very most, and it belongs to the threads that own `tagline_install.js` and the plugin.

## 2. Step zero: premises and survey checks

| # | Premise (spec or survey) | Verdict | Evidence |
|---|---|---|---|
| 1 | Cheaper authors a few hundred tokens of the head | **Holds, but not in `system`** | Observed: `cli/src/tagline_install.js:52-74` `instruction()` is 918 characters, 263 `est_tokens` (1,045 characters and 299 with the markers, run with node); that file wires seven non-Claude harnesses, and its lines 24-25 say Claude Code is wired by the plugin instead. That this block is the relayed "few hundred tokens" is inferred. Every `"system"` read or write in `cli/assets/gateway/app/*.py` on `origin/dev`: `cache_prefix.py` (adds `cache_control`, text unchanged), `decompose.py:257` (copies the caller's `system` into sub-requests), `router.py:543` (reads it). The two strings the gateway appends are `cascade.py:60` and `output_budget.py:68`, both through `append_to_last_user`. `hoist.py:19-20` says the same ("the gateway injects none"). The grep printed 13 `system` lines in those three files; its positive control, `append_to_last_user`, printed 3. |
| 2 | A system prompt has segments | **Fails as a wire fact** | `cache_prefix.analyze` (read) yields one segment per `system` block, or one for a string. No delimiter exists inside a block. |
| 3 | A "required" marker exists | **Fails** | My `git grep` of `docs` and `cli` on `origin/dev` for `x-cheaper-(required\|compressible\|literal\|keep)` and "marked as required" matched only specs and surveys, no code (the same guard appears in five sibling specs: array-trunc, constprop, import-prune, list-expand and this one). `x-cheaper-literal` is implemented only on the unmerged `relevance_decay` branch (section 6). Control: `x-cheaper-layers-off` matched 2 lines in `layer_kit.py`. |
| 4 | Compression keyed on the task class can pay | **Fails** | Sections 4 and 5. |
| 5 | The decision is "advisory to the existing compression layers" | **No consumer exists** | None of `prune`, `docstring_compress`, `relevance_decay`, `context_pack` is on `origin/dev` (module list below). |
| 6 | It tracks relevance in memory, bounded | **Holds, and is built** | `Tracker` in the library: LRU of sessions, capped segments and turns, digests and small integers only. |
| 7 | Never compress a required segment | **Holds, and is built** | Fail-closed default plus a test that a zero-relevance required segment is never marked. |
| 8 | Break-even with `est_tokens` and the relayed numbers | **Done** | Section 5. |

Modules on `origin/dev` at `d7d9979` (observed `ls-tree`): `analytics app auth cache_prefix cascade decompose delta_context export_fmt
features hoist layer_kit layers learning_store max_tokens_adapt meta_gateway metrics model_discovery more_layers output_budget periods
prefetch pricing reporting router store task_class`. No `prompt_compress`, `prompt_drop`, `msg_reorder`, `template_select`,
`relevance_decay`, `prune`, `context_pack` or `docstring_compress`. My `git grep` for `prompt_compress` on `origin/dev` hit only the
spec, the survey and the board; repeated before the PR at `origin/dev` `541bb6c`: still no hit in `cli` or `scripts` (control: `max_tokens_adapt` matched).

## 3. What a "segment" and a "required" segment can honestly mean

**Segment.** One `system` content block when `system` is a list; the whole string when it is a string. These are the units
`cache_prefix.analyze` already produces, so the library imports it and writes no second segmenter. Block boundaries are the harness's own.
Inside a block there is nothing the gateway can rely on: a markdown heading is one author's habit. A string `system` is therefore one
segment, which can never be "low relevance" in part, so the layer is inert there.

**Required.** No marker exists on the wire, so the only honest default is the fail-closed one: **every segment is required unless the
caller declared it compressible.** Four rules, all in the library:

- a segment is required unless its 12-hex digest is in the request's `x-cheaper-compressible` list (a header I propose and no client
  sends; `_fwd_headers` forwards only an allow-list, `app.py:498-509`, so an `x-cheaper-*` header never reaches the provider and has to be read from the request headers; observed) or in the `compressible` argument;
- a block that carries `cache_control` is required, because it is the client's own cache anchor;
- a request is left alone when its class is `code_fix`, `code_gen` or `default`, or when it carries `x-cheaper-literal`;
- a request with no session id is skipped, because relevance needs a session.

The consequence is stated plainly: **on real traffic today the would-compress set is empty.** The spec's unit test (a low-relevance segment
is marked, a high-relevance one is not) passes only when a test declares the segment compressible, which is the point.

## 4. What the provider documents say (read 2026-12-21, platform.claude.com)

- **Prompt caching** (`build-with-claude/prompt-caching`). The prefix is hashed in the order `tools`, `system`, `messages`; a change at one
  level invalidates that level and every later one. Its table: a tool change invalidates all three, a change in `system` (a toggle that
  edits it) invalidates `system` and `messages` and leaves `tools` valid. Pricing multipliers: 5-minute write 1.25, 1-hour write 2, read
  0.1 of base, with **0.05 on Opus 5.5 and Sonnet 5.5 and 0.025 on Fable 5.1, Fable 5.2, Mythos 5.1 and Mythos 5.2**. Minimum cacheable
  prompt: 512 tokens on Fable 5.x, Mythos 5.x, Opus 5 and 5.5, Sonnet 5.5 and Haiku 5.5; 1,024 on Sonnet 5, Sonnet 4.6 and Opus 4.8; up to 4,096 on older models.
- **Mid-conversation system messages.** Editing the top-level `system` mid-conversation invalidates the cache for everything after it. The
  provider's own remedy is to append a `role: "system"` message at the end, which adds text and removes none.
- **Prefix checks on thinking blocks** (`preserved-thinking/prefix-checks`). A request that sends thinking back is checked: a changed
  `system`, `tools` or earlier message after the block was produced fails. Result by model: **400** on Fable 5.2, Mythos 5.2, Mythos 5.1;
  **possible 400** (or the stale thinking reaches the model, billed) on Fable 5.1, Opus 5.5, Sonnet 5.5, Haiku 5.5. `cache_control`
  markers, JSON key order and `model`, `effort`, `max_tokens` are not compared.
- **Libraries, proxies and gateways** (`preserved-thinking/change-tools-or-instructions`). Keep the top-level system prompt the same on
  every request. A gateway's rewrites change the caller's history and the caller may not see them; do not hide the 400. A running
  conversation must keep receiving the `system` of its last successful request.

Two consequences for this layer. A rewrite that is a pure function of the original `system` and is applied from call 1 is consistent
with all four pages. Anything that depends on state the gateway can lose (an in-memory tracker, a restart, the kill switch flipped
mid-conversation) is not, because the next request carries a different `system` than the thinking was produced under.

## 5. Break-even, priced two ways

Inputs, all read from `2026-12-21-step-one-traffic-measurement.md` sections 3.2 and 3.4 (137,749 Claude Code calls, 264 sessions; I did
not re-run its analyzer): mean prompt 339,466 tokens, median prompt 256,116; cache reads are 98.19% of input tokens and 68.84% of total
spend (76.33% of input spend); median session 203 calls. `r` is the read multiplier and `w` the 5-minute write multiplier, nominally
0.1 and 1.25. The arithmetic is the library's `session_saving_share` and `switch_penalty` (the Python snippet in section 11 reproduces it).

**Regime A, pinned from call 1 and independent of the task class.** Removing `d` head tokens before the first call means they are written
once and read on every later call. As a share of total spend, per 1,000 tokens:

- steady state: `1000 * 0.6884 / (0.9819 * 339,466)` = **0.2065%**;
- plus the one write of those tokens at call 1 instead of a read, over a median session: `(w + (n-1) r) / (n r)` = 1.0567, so
  **0.2182%**.

The relayed `template_select` figure is 0.216% (board row 72). I recompute it to 1.0% from step-one's own numbers (**inferred**: same
formula, different weighting). Both are ceilings: the tokens are removed entirely and nothing is lost. For Cheaper's own 263-token block the
ceiling is **0.057%** of spend, and removing it removes the savings line itself.

**Regime B, a mid-session switch.** Everything from the changed block onward misses the cache and is written instead of read. The
penalty is `P (w - r)` base-token equivalents, the gain is `d r` per later call, so break-even is `P (w - r) / (d r)` calls.

| Prompt size `P` | Penalty | Break-even, `d` = 1,000 | `d` = 10,000 | `d` that pays inside a median session |
|---|---|---|---|---|
| mean, 339,466 | 390,386 | 3,904 calls | 391 calls | 19,231 tokens |
| median, 256,116 | 294,533 | 2,946 calls | 295 calls | 14,509 tokens |

Calls are rounded up (2,945.3 calls do not repay the penalty). The relayed 399 to 3,990 calls (10,000 to 1,000 tokens) is within 2.2% of
the mean-prompt row. Both are from `r` = 0.1. The provider's
table (section 4) gives newer models cheaper reads, and a cheaper read makes a token worth less while the rewrite penalty stays the same:
at the median prompt and `d` = 10,000, break-even is 295 calls at `r` = 0.1, **615 at 0.05 and 1,255 at 0.025**. The `$1.92` mid-session
switch is relayed and not re-derived.

**Why the per-turn, class-keyed form is worse than Regime B.** Every change in the would-compress set from one request to the next is
another switch. The class comes from the last user turn (`task_class.classify`), so it can change every turn. The library tallies each
change in shadow and books its penalty against the per-call gain, so the number can be read off real traffic once something calls it. Today
nothing does, so there is no live flip rate. It is **unmeasured**.

**Not measured, and why.** The size of `system` on the wire: the store keeps totals, not parts, and reading transcripts to measure it is
barred. Whether harnesses send `system` as one block or several. The share of calls on a model with preserved thinking. The 1-hour write
share, which moves `w`.

## 6. Boundary with the neighbours

Rule: the earlier spec owns the mechanism. Read-only look at sibling worktrees and PRs; nothing edited.

| Layer | State this session (observed unless marked) | Boundary |
|---|---|---|
| `prompt_drop` (list-expand 5, earlier spec) | Worktree `layer-prompt-drop-bd3d75` clean, 0 commits ahead of `origin/dev`, no pushed branch; no worktree holds a `prompt_drop.py` (same scan). | Same segments, same relevance tracker, action is "drop". **It owns the mechanism.** This lane built a small tracker because none exists; if `prompt_drop` lands one, the scorer here should be replaced by it. Sections 3 to 5 apply to both unchanged. |
| `msg_reorder` (dict-expand 5, earlier spec) | No worktree holds a `msg_reorder.py` (a scan of the `app/` folder of all 95 worktrees under `.claude/worktrees`; control: `max_tokens_adapt.py` matched in many) and `ls-remote` shows no branch of that name. Its survey already finds it saves no tokens and costs cache. | Moves position, not tokens; the same prefix cost applies, and I add nothing to it. |
| `template_select` | Worktree `layer-template-select-6b9b8b` holds uncommitted `template_select.py` and seven test files (`status`; contents not read). | Chooses among Cheaper-authored templates, pinned per session. Source of the relayed numbers, which section 5 re-derives. |
| `relevance_decay` (PR #28, open) | Read its docstring and diffstat only: scores items in `messages` by turns since last referenced; a decision is a pure function of the history up to a checkpoint that moves only on a cold call; proposes `x-cheaper-literal`. | Different target (messages) and a different relevance. The same prefix-stability principle, reached independently. No shared code. |
| `prune`, `context_pack` | `layer-prune-97cba8` holds an uncommitted scorer (relayed by PR #29). PR #29 is a boundary doc; I read its first 40 lines. | Messages, not `system`. PR #29 finds the per-model read price and the thinking prefix check too (relayed), which agrees with sections 4 and 5. |
| `docstring_compress` | Board row 88 (relayed). | Code in text. |
| shipped `hoist` | `hoist.py` read in full. | Places a breakpoint at the end of the head and never edits text. |

## 7. What is built

`cli/assets/gateway/app/prompt_compress.py` (pure; imports `cache_prefix`, `layer_kit`, `layers`, `task_class`; nothing imports it) and
`cli/assets/gateway/tests/test_prompt_compress.py`. Off by default; `on` behaves as `shadow`; the caller's own body object comes back in
every mode (the layer returns `(body, ctx)` and writes nothing).

- **Segments and "required":** section 3. `plan()` is pure and reads the tracker. `pre_forward()` judges the turn against history that has
  not seen it, then records its scores, and only on a judged request commits the would-compress digests (a tool-result turn or a skipped
  turn leaves them alone).
- **Per request it computes** the declared, not-required segments that were low relevance for the last `MIN_TURNS` (6) turns of the same
  class, their ceiling in `est_tokens`, whether this is the first call, the prefix-check risk, the switch penalty if the would-compress
  digests changed, the per-call gain, the break-even, and a verdict: `none`, `blocked_prefix_check`, `pin_candidate`, `held`,
  `switch_pays_within_horizon` or `switch_over_horizon`.
- **`report()`** answers, from counters only, what real traffic would show once something calls it: how many `system` blocks and how many
  tokens a request carries (the two unmeasured numbers of section 5), the required share, how many turns are tool-result turns or
  critical (inert), how often a marked segment was relevant to the very turn (`harm_rate`), how many switches the policy would have made
  and their penalty against their gain. It claims no saving.
- **Kill switches:** `CHEAPER_LAYER_PROMPT_COMPRESS`, `CHEAPER_LAYERS_DISABLE=1`, `x-cheaper-layers-off`, pinned equal to
  `layer_kit.layer_mode` for 384 combinations. `x-cheaper-literal` (proposed, whole request) and `x-cheaper-compressible` (proposed,
  per segment) are read from the request headers.
- **Not registered, deliberately.** `max_tokens_adapt` has no `LAYERS` entry and no `features.py` row on `origin/dev` (my grep matched
  neither file; control: `features.py` holds 10 `Feature(` rows), and this lane follows that precedent. Lane rule 5(d) would add both in
  a tiny last commit. I did not, because the verdict is that nothing should switch this on, and the board's own `template_select` row
  finds that registration breaks three pinned tests (`test_layer_kit.py:30-31`, `test_features.py:53`, `test_layers_endpoint.py:61`;
  relayed, not run). No `app.py` patch and no cover note: nothing is wired.
- **Memory:** `Tracker` keeps at most 500 sessions, 64 (class, digest) keys per session and 12 scores per key: integers 0 to 100, class
  names and 12-hex digests. Never on disk (a test denies `open`). Events and counters carry counts and digests; a test searches
  everything they and the tracker hold for a sentinel phrase from the prompt.

## 8. Tests, mutation check, latency

- **471 tests pass** in `test_prompt_compress.py` (heavy-run `--local`, explicit path; 384 of them are the switch-combination
  agreement). They include the spec's pair (a low-relevance declared segment is marked, a relevant one is not), "a required segment is
  never marked even at zero relevance", and "a cache_control block is required even when declared".
- **The tests found a bug in my first version.** An empty `Tracker` has `__len__` 0, so `tracker or DEFAULT` silently swapped it for the
  shared one. The regression test `test_an_empty_tracker_passed_in_is_used_and_not_replaced_by_the_shared_one` is red when the old
  line is restored (mutation `empty_tracker_dropped`).
- **Mutation check: 20 of 20 caught** by the test named for each, then the module restored with `git checkout --` and `git diff` empty
  (`scripts/prompt_compress_mutation_check.py`, one heavy-run job). They cover the low bound, the minimum turns, the declaration, the
  cache_control rule, the scoring skip, the size cap, the critical class, the first-call penalty, the horizon, the prefix check, both
  price and risk tables, the empty-turn score, the relevance operator, the write premium, the commit-only-when-judged rule, the harm
  count, the global kill switch, the empty tracker and the same-object guarantee.
- **Latency, measured with `layer_kit.timed`:** a body of 988,934 characters (40 tools of 2,100 characters, 6 system blocks of about
  26,000, 301 messages; the test asserts the head is at least 67,000 `est_tokens`). 120 requests each: nothing declared, today's
  traffic, **p50 4.1 ms, p95 4.2 to 4.4 ms, max 4.6 ms**; three blocks declared and judged, **p50 5.1, p95 5.4, max 5.5 to 5.6 ms** (two runs). The 200 ms
  budget is `layer_kit.LATENCY_BUDGET_MS`; the test asserts it. One machine, one run, a synthetic body; `scripts/prompt_compress_latency.py` reproduces it (it imports the test module, so pytest must be importable).

- **Blast radius (observed).** The only importer of the new module is its own test (`git grep`). I ran the derived list together:
  `test_prompt_compress`, `test_max_tokens_adapt` (the same pattern), `test_layer_kit`, `test_cache_prefix`, `test_hoist`. Result:
  **17 failed, 1,007 passed**, and all 17 failures are in `test_max_tokens_adapt.py`: 16 cases of
  `test_layer_mode_agrees_with_layer_kit_for_every_switch_combination` and one of
  `test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards`.
  **Control, same file and flags, alone:** at my HEAD and in a clean detached checkout of `origin/dev` `a3254d2` (no `prompt_compress`
  file in it): **17 failed, 418 passed in both, identical failure ids.** They are not caused by this lane and I did not touch the file.
  The 16 look like the case my own first version hit (a kill header naming `budget` kills the reference layer and not the layer under
  test); that cause is inferred, not isolated. They belong to the `max_tokens_adapt` owner.

## 9. Decisions for the owner

1. **Accept the verdict** and close `prompt_compress` (and, by the same arithmetic, `prompt_drop` and `msg_reorder`, which share sections 3
   to 5) as "never worth it as specified", keeping the library only as a measuring device?
2. **One marker design.** Five specs guard on "a segment the user has marked as required" and no marker exists. Define one pair now
   (`x-cheaper-literal` for a whole request, `x-cheaper-compressible` for a segment) or leave every such layer inert?
3. **Cheaper's own savings-line text.** It can be shortened at the source (`tagline_install.js` for the seven non-Claude harnesses, the
   plugin for Claude Code) from call 1 of every new session. At the 263-token size, and only if Claude Code's text is that size (not
   measured), the ceiling is 0.057% of spend. Worth a ticket to the threads that own those files?
4. **One lane for the three head layers.** `prompt_drop`, `prompt_compress` and `msg_reorder` share a segmenter, a tracker and a
   verdict. Fold them into one thread so a single scorer lands?
5. **Wire it as an observer for a week?** Only if the owner wants the two unmeasured numbers (block count and size of `system`, and the
   harm rate) before closing the question. That is a seam change for the decide-path owner and is not started.

## 10. What is unverified

- The size and block structure of `system` on real traffic, the share of calls on a preserved-thinking model, the 1-hour write share and
  any flip rate. The store holds totals, not parts, and reading transcripts to measure them is barred.
- Where each harness puts the instruction file Cheaper writes (system, or the first user message).
- That vocabulary overlap tracks anything a user would call relevant. No outcome label exists on the gateway (relayed, board row 72).
- The `$1.92` mid-session switch, the 98.2% and 76.3% shares and the 137,749-call population: relayed from step-one, not re-run.
- The contents of `template_select.py`, `relevance_decay.py` beyond its docstring, and the uncommitted `prune` scorer. The sibling
  checks in section 6 are file lists, a docstring and a diffstat.
- The size of the Claude Code plugin's savings-line text (only the seven-harness block was measured).
- The pytest result in CI. Local result only; CI is read back after the PR is open, by step, because step-one records the gateway
  pytest step being skipped when an earlier step failed.

## 11. Reproduce

```bash
cd cli/assets/gateway/app && python3 -c "import prompt_compress as pc; print(pc.session_saving_share(1000), pc.breakeven_calls(256116, 10000, 0.1), pc.breakeven_calls(339466, 1000, 0.1))"
```

```bash
HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run /Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason prompt_compress-tests -- /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 -m pytest cli/assets/gateway/tests/test_prompt_compress.py -q -p no:cacheprovider
```

The mutation check is the command in the header of `scripts/prompt_compress_mutation_check.py`; the latency figures come from
`python3 scripts/prompt_compress_latency.py` (pytest must be importable).

## 12. Lock-step status and process deviations

Issue-reporter, backlog-groomer and sprint-planner ran as the dispatcher's survey. Dev-implementer, qa-runner (tests, mutation check,
latency) ran here. **Not run:** an independent reviewer (reviewer-qa) other than two advisor consults (before writing and before the PR), UAT and the
auditor lanes (nothing is wired, so there is no hosted surface). **Deviations:** this lane used the full worktree the app created
(`.claude/worktrees/prompt-compress-acd42f`) and not a sparse one under General-Cache; it did not register the layer (section 7); it left the alignment board's own pinned-test finding unverified; and
it wrote no post-chat handoff `.mdc` to the Beladed docs repo, because this is a Cheaper lane (the record is this doc, the board row and
a hand-over note in the shared notes folder). No file named in the hard rules (`router.py`, `decide`,
`fingerprints_*`, effort code, `tagline.js`, `dashboard.html`, any `app.py` handler) was touched.
