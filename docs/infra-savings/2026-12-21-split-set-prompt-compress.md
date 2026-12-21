# Layer 5 of the split-collapse set: predictive system-prompt compression (`prompt_compress`), phase two

Spec: section 5 of `2026-12-21-split-set-spec.md` (owner text). Survey: `2026-12-21-split-set-survey.md` section 5 item 5. Written
2026-12-21 against `origin/dev` `d7d9979`. Deliverable asked for: a feasibility doc and a shadow-only library; nothing wired.

Labels: **observed** = I ran it or read it this session (file, line or URL named); **relayed** = a sibling doc or the board says
it and I did not re-derive it; **inferred** = reasoning, no control run. No session transcript was read: every number about live
traffic comes from `2026-12-21-step-one-traffic-measurement.md`, which I read and did not re-run.

## 1. Verdict (the page to read)

**Never worth it as specified.** The shadow library is delivered and wired to nothing. Four reasons, each enough alone.

1. **The gateway authors no `system` text** (observed, section 2). The relayed "Cheaper authors a few hundred tokens" is the 918-character
   (263 `est_tokens`) instruction block that `cheaper taglines` writes into a harness's own instruction file. Where the harness puts
   that file on the wire is the harness's choice and is unmeasured here. Cheaper's request-time text (the cascade instruction and the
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
not be switched on), and if the owner wants the one real saving, shrink Cheaper's own 263-token block at the source, at install time, where
it takes effect from call 1 of every new session. That is worth about 0.057% of spend at the very most and belongs to the thread that owns
`tagline_install.js`.

## 2. Step zero: premises and survey checks

| # | Premise (spec or survey) | Verdict | Evidence |
|---|---|---|---|
| 1 | Cheaper authors a few hundred tokens of the head | **Holds, but not in `system`** | Observed: `cli/src/tagline_install.js:52-74` `instruction()` is 918 characters, 263 `est_tokens` (1,045 characters and 299 with the markers, run with node). Every `"system"` read or write in `cli/assets/gateway/app/*.py` on `origin/dev`: `cache_prefix.py` (adds `cache_control`, text unchanged), `decompose.py:257` (copies the caller's `system` into sub-requests), `router.py:543` (reads it). The two strings the gateway appends are `cascade.py:60` and `output_budget.py:68`, both through `append_to_last_user`. `hoist.py:19-20` says the same ("the gateway injects none"). The grep printed 13 `system` lines in those three files; its positive control, `append_to_last_user`, printed 3. |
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
spec, the survey and the board; it is repeated before the PR (section 9).

## 3. What a "segment" and a "required" segment can honestly mean

**Segment.** One `system` content block when `system` is a list; the whole string when it is a string. These are the units
`cache_prefix.analyze` already produces, so the library imports it and writes no second segmenter. Block boundaries are the harness's own.
Inside a block there is nothing the gateway can rely on: a markdown heading is one author's habit. A string `system` is therefore one
segment, which can never be "low relevance" in part, so the layer is inert there.

**Required.** No marker exists on the wire, so the only honest default is the fail-closed one: **every segment is required unless the
caller declared it compressible.** Four rules, all in the library:

- a segment is required unless its 12-hex digest is in the request's `x-cheaper-compressible` list (a header I propose and no client
  sends; `_fwd_headers` strips `x-cheaper-*`, so it is read from the request headers) or in the `compressible` argument;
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
  prompt: 512 tokens on the 5.x models.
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
0.1 and 1.25. The arithmetic is the library's `session_saving_share` and `switch_penalty` (the Python snippet in section 10 reproduces it).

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
| mean, 339,466 | 390,386 | 3,904 calls | 390 calls | 19,231 tokens |
| median, 256,116 | 294,533 | 2,945 calls | 295 calls | 14,509 tokens |

The relayed 399 to 3,990 calls (10,000 to 1,000 tokens) is within 2.2% of the mean-prompt row. Both are from `r` = 0.1. The provider's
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
| `prompt_drop` (list-expand 5, earlier spec) | Worktree `layer-prompt-drop-bd3d75` clean, 0 commits ahead of `origin/dev`, no pushed branch. | Same segments, same relevance tracker, action is "drop". **It owns the mechanism.** This lane built a small tracker because none exists; if `prompt_drop` lands one, the scorer here should be replaced by it. Sections 3 to 5 apply to both unchanged. |
| `msg_reorder` (dict-expand 5, earlier spec) | No worktree and no pushed branch (`ls` of worktrees and `ls-remote`). Its survey already finds it saves no tokens and costs cache. | Moves position, not tokens; the same prefix cost applies, and I add nothing to it. |
| `template_select` | Worktree `layer-template-select-6b9b8b` holds uncommitted `template_select.py` and seven test files (`status`; contents not read). | Chooses among Cheaper-authored templates, pinned per session. Source of the relayed numbers, which section 5 re-derives. |
| `relevance_decay` (PR #28, open) | Read its docstring and diffstat only: scores items in `messages` by turns since last referenced; a decision is a pure function of the history up to a checkpoint that moves only on a cold call; proposes `x-cheaper-literal`. | Different target (messages) and a different relevance. The same prefix-stability principle, reached independently. No shared code. |
| `prune`, `context_pack` | `layer-prune-97cba8` holds an uncommitted scorer (relayed by PR #29). PR #29 is a boundary doc; I read its first 40 lines. | Messages, not `system`. PR #29 finds the per-model read price and the thinking prefix check too (relayed), which agrees with sections 4 and 5. |
| `docstring_compress` | Board row 88 (relayed). | Code in text. |
| shipped `hoist` | `hoist.py` read in full. | Places a breakpoint at the end of the head and never edits text. |

<!-- PART 3 -->
