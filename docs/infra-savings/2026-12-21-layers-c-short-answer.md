# Layer 5 of batch C: `short_answer` (step zero). Result: not built, overlap, dispatcher decides

Date: 2026-12-21 (board time). Lane: `layers-c-short-answer`, branch `wt/layers-c-short-answer`, cut from `origin/dev`
`96dd963` and rebased onto `523cc00` on 2026-12-20 (no PR is open: section 8 and the board row say why). Spec: `2026-12-21-layers-c-spec.md` section 5. Survey:
`2026-12-21-layers-c-survey.md` sections 3 to 7.

Labels: **observed** = read in this repo, in a sibling worktree, or in the provider docs (platform.claude.com, read
2026-12-21 through the docs connector), with the place named. **inferred** = follows from observed facts, no control
run. **unverified** = not checked. No model call was made.

## 0. Bottom line

No `short_answer.py`, no test file, no `Feature` row and no `LAYERS` name ship from this lane. The survey's order of
work said to stop and report when a sibling covers the whole mechanism, and to write a near-zero ceiling up and keep
the layer off. Both apply:

1. **The mechanism is already built or written off in several places, and one copy is shipped.** The request-side form of "constrain the answer"
   is a hint on the tail of the last user turn, optionally with one stop sequence, gated by task class, with a control
   group and a per-class success window. `output_budget.py` (shipped, wired) does the hint, the class gate and the
   control group. `structured_output.py` (sibling, uncommitted when read) does the stop sequence, the per-class
   success window with the 15 % fallback, and the holdout. `template_select.py` (sibling, uncommitted when read) does
   the per-class success gate for tail text. After the dispatcher's note the sweep widened: `stop_opt` (batch E) is
   a doc on `origin/dev` that writes the stop-sequence half off as a no-go and names this layer "the same
   mechanism"; `stop_extend` (array-truncation set) is a spec that `stop_opt` calls a duplicate; `midstream_cap` has
   observer code on its branch; `max_tokens_adapt` (constant-propagation set) is a module that writes the field this
   layer must never write. Section 3 lines them up against the spec's sentences.
2. **The provider removes every other form.** Prefill is rejected on every Claude 4.6-and-later model. A stop
   sequence is matched only outside thinking and the tokens before it are billed. The only real grammar is
   `output_config.format`, which invalidates the thread's prompt cache. Section 2.
3. **The ceiling is small by the earlier figures, and the part that matters is not measurable offline.** The ledger run
   was NOT RUN: heavy-run gave up at 23:22 on 2026-12-20, with swap at 8.7 GB against its 8 GB start limit. Section 4.
4. **The spec's "proven high success rate" has no feed.** `on_complete` carries counts, never text or a stop reason,
   so no class can be proven on this gateway until a handler seam lands. Section 5.

What this lane offers instead: a possible follow-up that is a configuration change to shipped files, owned by the
dispatcher and the owner (section 6), and one correction to the survey about the dollar column (section 5.3).

## 1. Premise check for step zero (survey section 5, item 5)

| Premise (survey) | Result | Evidence |
|---|---|---|
| "There is no local decoding, so constrained means a request-side hint, stop sequences or prefill, whichever the docs allow" | Hint and stop sequence allowed; **prefill not allowed** on any model the docs list except Haiku 4.5 and the deprecated Opus 4.5 | section 2 |
| "Never lower `max_tokens`" | Confirmed, and the provider repeats it: thinking counts toward `max_tokens`, so a cap of 1 or 5 can end a response with no text block | section 2 |
| "Stop sequences end the output but the tokens up to the stop are billed" | Confirmed, and a stop sequence only fires on text the model was asked to write | section 2 |
| "Sibling `structured-output`, `template-select` and batch B `constrain` may cover the mechanism" | `budget` (shipped) plus `structured_output` and `template_select` (in flight) cover the machinery: hint, stop sequence, class gate, success window, control group. None has the status/yes-no class table. `constrain` has no module yet | section 3 |
| "Measure class frequency and typical output length first" | Output length: ledger, section 4. **Class frequency: not in any local store** | section 4 |
| "Correctness classes are left alone" | Already enforced by `task_class.CRITICAL` and the budget layer; nothing to add | `output_budget.py:160` |

## 2. What the provider allows (observed, docs read 2026-12-21)

| Form | Docs say | Consequence for this layer |
|---|---|---|
| Prefill (assistant message last) | "Claude 4.6 and later models and Claude Mythos Preview reject prefill" (Thinking configuration, "Other request fields"). Messages API page: models after Claude 4.5 return a 400; Sonnet 4.5 is retired and Opus 4.5 deprecated | Dead for Opus 5.x, Sonnet 5.x, Fable, Haiku 5.5, Opus/Sonnet 4.6 to 4.8. Of the models the docs list, only Haiku 4.5 (and the deprecated Opus 4.5) would accept it. A grammar "single token" via prefill plus `max_tokens: 1` is not available |
| `stop_sequences` | "Matched only outside thinking. A sequence that Claude writes while it thinks doesn't end the response" (same page). `stop_reason` is `stop_sequence` and `stop_sequence` names the one that fired (Stop reasons page) | A stop sequence fires only on a string the model writes, so it needs a hint that asks the model to write the marker. It cuts the tail after the answer, never the thinking or the text before it |
| Thinking | Opus 5.5, Sonnet 5.5 and Fable 5.x think adaptively by default and return a 400 for `thinking: disabled`; Haiku 5.5 can turn it off at `high` effort or lower (Thinking configuration, table). The Messages API page's own one-letter-answer example reports 31 output tokens, because "thinking is still billed as output" | A hint cannot shrink thinking. The floor on a "one token" answer is the thinking the model chooses to do, so the saving per hit is bounded by the visible text only |
| `max_tokens` | "covers thinking and text together". The earlier feasibility doc and `output_budget.py` quote the provider that a lower cap "does not make the model economize" and that discarded turns "are still billed" (quoted from those files; not re-read here) | Never written. A cap small enough for a one-token grammar would also cut thinking |
| Structured outputs (`output_config.format`) | Real grammar-constrained output; an `enum` limits a value to fixed options. "Changing `output_config.format` invalidates any prompt cache for that conversation thread"; the API adds a system prompt for the format; prefill is refused with it | The only true constraint, and it moves the cached prefix, so it fails the survey's prefix-stability rule. It belongs to `structured_output` and batch B `constrain`, not here |

## 3. Overlap (observed)

State of each sibling, read 2026-12-20 about 22:47 local. The two live siblings had uncommitted files at that
moment; re-read at 22:52 and noted in section 8. `stop_opt`, `stop_extend`, `midstream_cap` and `max_tokens_adapt`
were added after the dispatcher's note and read at `origin/dev` `523cc00` (worktrees and branch as named).

| Sibling | Where | What it has | Spec sentence it covers |
|---|---|---|---|
| `budget` (shipped) | `cli/assets/gateway/app/output_budget.py`, called from `more_layers.apply_more`, called from `app.py:1084` | One brevity sentence appended to the last user turn; `max_tokens` never touched; stands down for `tools`, a `tool_result` turn, critical classes, `default`, an existing hint, a client cap at or below target; shadow is the control group; `compare_groups` | "Constrained ... a high-confidence gate", "correctness classes left alone", "shadow records what it would have done", "never lower max_tokens" |
| `structured_output` | worktree `.claude/worktrees/kimi-upstream-6fbba2`, branch `claude/layer-structured-output-0b0ebf`, commit `95c8036` plus uncommitted `structured_output.py`, test, doc and seam patch | Instruction on the last user turn **plus one `stop_sequences` marker**; refuses `tools`, tool results, assistant prefill, a client `stop_sequences`, `output_config.format`, top-level `cache_control`; `Ledger` keeps a per-(family, kind) window and falls back to free text above 15 % failures, with a probe; a holdout control group; `compare_groups`; `ResponseProbe` | "Constrained via provider stop sequences", "proven success rate under constraint, with fallback to normal generation", "logged" |
| `template_select` | worktree `.claude/worktrees/layer-template-select-6b9b8b`, uncommitted `template_select.py` and tests | Per-task-class selection among approved variants of text Cheaper appends to the last user turn, with a success-rate tolerance of 5 points, a holdout on full, and a state machine | "A per-class success-rate gate with a fallback to normal generation", for the tail slot |
| `constrain` (batch B) | worktree `.claude/worktrees/determined-almeida-60790e` | Only an uncommitted `scripts/constrain_measure.py` (output-size buckets from the ledger, and a transcript mode that counts filler around grammar-valid spans). No module, no doc at the time | Measurement only |
| `stop_opt` (batch E, import-prune set layer 3) | `docs/infra-savings/2026-12-21-import-prune-set-stop-opt.md` **is on `origin/dev`** (`523cc00`); worktree `.claude/worktrees/ip-stop-opt-a09315` has an uncommitted edit to it and no code | Verdict "no-go as specified", four reasons: the ceiling is small; no `stop_reason` is stored anywhere and `app.py` never reads one; the evidence source for a per-vendor stop table does not exist (three of four vendors return the same finish value for a fired stop and a natural end); a wrong stop is not recoverable by the gateway. Its boundary table says of this layer: "the same mechanism. If `short_answer` is ever built, a stop table is one input to it, not a second layer" | "Constrained ... via provider stop sequences", and the measurement this lane could not make |
| `stop_extend` (array-truncation set, spec section 4) | spec only: the board names `local_a4e4fb24`; worktree `.claude/worktrees/layer-stop-extend-92e33f` has no commit and no change; no file on `origin/dev` | Per-task-class ending patterns merged into the stop list. `stop_opt`'s doc calls it "a duplicate of this layer, and the earlier spec owns it" | The same request field: two layers must never both write `stop_sequences` |
| `midstream_cap` (fourth wave) | branch `wt/midstream-cap`, 3 commits ahead of `origin/dev` (`ab8679a` doc, `cf527aa` module, `77b7fc8` tests); not merged | An observer: it reuses `ShadowSentinel`, never cuts a stream, stores `tokens_avoided = 0`. Its step zero found that a request is fixed once sent, so `max_tokens` and `stop_sequences` cannot change in flight; that billing after a client disconnect is unverified; and that a cut stream would be stored as about one output token | The stream-side measurement of what follows a stop point: the instrument `stop_opt` says is missing |
| `max_tokens_adapt` (constant-propagation set; the board names `local_21e39913`) | worktree `.claude/worktrees/cp-max-tokens-706b6e`: uncommitted `max_tokens_adapt.py` and `test_max_tokens_adapt.py`; not read in full | The board says it is "contradicted by `output_budget.py`" (a lower `max_tokens` saves nothing). It writes the one field this layer must never write | A boundary, not a cover: if both ran, `max_tokens` and the stop list would be set by two layers |
| batch D | none of its six layers touches output length | | |

Boundary, in the survey's terms. The one thing `short_answer` would add is a **class table for requests that carry
no explicit opt-in** (yes/no, status, simple lookup) with a grammar per class. `structured_output` refuses to infer
that from text, and says why: whether a reply is consumed programmatically is not knowable at a proxy. A person who
asks "is the build passing?" wants an answer they can use, not necessarily one word, so a one-word grammar on
human-facing text is a quality change, not a format change, and no quality measure exists here. That leaves a hint
on the tail with a new class entry, which is `budget`'s mechanism with one more row in `output_budgets.json`. The
stop-sequence half is owned by `structured_output` (behind an opt-in header) and was written off as a no-go by
`stop_opt`, whose own boundary table says a stop table would be "one input to" `short_answer`, "not a second layer".
Taken together, `budget` + `structured_output` + `stop_opt` cover the whole mechanism; what is left uncovered is only
the class table and its unproven premise.

**Stacking rule.** The agreed order puts `short_answer` after `budget`, and both append to the same tail. A request
eligible for both would carry two instructions ("no more than about N tokens" and "answer in one word"). That is a
reason not to run two modules, not a detail to patch around.

## 4. Measurement

### 4.1 What no local store can say (observed)

- The per-call ledger `~/.cheaper/events` carries tokens, model, tier verdict (`ctier`), `sub` (sub-agent) and cache
  counters. Its row keys (names only): `base, bsrc, c1, c5, conf, cr, ctier, cu, cver, elig, erule, fsha, harness,
  id, in, ingested_at, inst, out, pday, prov, reason, req, rev, sbase, served, sess, sessions, sfile, speed, status,
  sub, svc, ts, tzo, usrc, v, vok, w`. No request text, no `tools` flag, no `stop_reason`
  (`cli/src/peek/emit.js` forbids text and prompt fields).
- `ctier` is the router classifier's frozen content-tier verdict (`cli/src/peek/events.js`, `classify.js`), not a
  short-answer class.
- The database file `~/.cheaper/metrics.db` on this Mac holds 94 `decisions` rows and **no `layer_events` table**
  (read-only query, 2026-12-20). Whether a running gateway writes somewhere else is unverified; this file holds no
  layer data.
- Therefore **how often status checks, simple lookups and yes/no confirmations occur is not measurable from local
  data.** A transcript reader could estimate it, but that is raw session history, which the secret-safe rule allows
  only through a named, tested count-only sanitizer; none was written or run here, and writing one is the
  dispatcher's and the owner's call.

### 4.2 Ledger run (output size, a ceiling, not an estimate)

**Not run.** The read-only script (about 100 lines, aggregates only: output-size buckets
with their share of spend, split by served family, main versus sub-agent and the `ctier` verdict, plus four "no more
than" ceilings) was queued through heavy-run `--local` at 22:29 on 2026-12-20. It was still waiting for room at 22:51
(`pressure 2, swap 16.3 GB`; the start rule needs pressure 1, swap under 8 GB and load under 28). It was not forced
and not run bare: the guard exists because this Mac took a panic from unbounded parallel runs. It was re-queued with
its output in the dispatcher's notes folder, as `short_answer_ledger.out.json` and `short_answer_ledger.err.log`
beside the script `short_answer_ledger.py` (set `CHEAPER_CHECKOUT` to point it at another checkout). If those files
are empty, the run was not admitted.

**Outcome (observed, the job's own log).** After 30 minutes in the re-queued job (the first one, queued from 22:29,
was stopped by me at about 22:52 to move its output), heavy-run printed at 23:22:11
`NOT RUN: free 63%, pressure 1, swap 8.7 GB, load 20.2: swap at 8 GB or more. Report this rather than retrying.`
The output file is 0 bytes. Memory had recovered on every other measure (free 63 %, pressure 1, load 20) and missed
only the swap limit, by 0.7 GB. I did not retry in a loop and did not run the script bare. A single re-run is cheap
when swap is under 8 GB: `heavy-run.py --local --reason ... -- python3 short_answer_ledger.py`, output to the notes
folder.

What stands in its place, **taken from the step-one report and not recomputed here**
(`2026-12-21-step-one-traffic-measurement.md`: the table row "Output ... 9.82%" at line 97 and "mean output 876" at line
99, both found by grep; the same figure `stop_opt` cites; the earlier feasibility doc's 8 to 10 % and 953 to 968
tokens agree): output is 9.82 % of total spend and the mean output is 876 tokens per call. A 39 % cut of ALL output,
the provider's own figure for "ask for shorter answers", would be about 3.8 % of spend (0.0982 x 0.39). `short_answer`
could reach only the tool-free requests of a few classes inside that, so its ceiling is a small fraction of 3.8 %.
That is a bound, not an estimate, and it is why the layer stays unbuilt.

The result of the run does not change the verdict: the ledger can bound output by size and cannot say which calls were
short-answer requests (section 4.1). An advisor consult read it the same way. A second copy of
`constrain_measure.py`'s bucket table was deliberately not committed.

### 4.3 How the missing numbers would be gathered (the instrument exists)

`budget` in `shadow` already counts, per request, `budget.skip:has_tools`, `budget.skip:tool_result_turn`,
`budget.skip:class_not_hinted` and the shadow group's output tokens per class
(`budget.out_n.shadow.<class>`, `budget.out_sum.shadow.<class>`; `more_layers.py:77-86`). Run it in shadow
(`CHEAPER_LAYER_BUDGET=shadow`; nothing is changed on the wire) and read `/api/v1/layers`. The share of requests with
no `tools` bounds the population any short-answer class could ever reach; `budget.skip:class_not_hinted` (which is
the `default` class: the critical classes have their own `skip:critical_class` counter) bounds the part a new class
could take. **Limit:** `budget` records output tokens only for requests it would have hinted (`post_usage` returns
for the rest), so it gives a count for the `default` class and no output length for it; a new class would need its own
observe event. This lane did **not** turn the layer on: that is an operator switch on a live gateway.

Reading it before it exists, **inferred**: in agent traffic every request carries `tools`, and a status check or a
lookup almost always needs a tool to be answered at all, so the tool-free, class-matching, correctness-safe
population is small. The earlier feasibility doc reached the same reading for `budget` (six-more-layers-feasibility
sections 4 and 5: output is 8 to 10 % of spend and the layer skips any request with tools). Unconfirmed until the
shadow counters run.

## 5. Gaps found outside this lane (for the dispatcher)

1. **No success signal.** `more_layers.on_complete` builds `norm` from five usage keys only (`more_layers.py:60`,
   `:154`). The dict `app.py` hands it (`_forward`, `app.py:1383-1500`) gets `status`, `request_id`, `usage_source`,
   the sniffed token counts, `message_id`, `applied_edits` and `shadow_terminate`. No response text. A grep of
   `app/*.py` for `stop_reason` matched only `cascade.py`, `decompose.py` and `output_budget.py`, so neither `app.py`
   nor `layers.py` reads it. The spec's "proven high success rate under constraint" cannot be computed for any layer
   until a handler seam feeds one (`structured_output.ResponseProbe` is waiting for the same hunk, and `stop_opt`'s
   section 5 item 1 asks for the same line: record the stop value on every call).
2. **Thinking floor.** Output tokens include thinking (provider usage), so a ledger figure for a "short" call is not
   the visible answer length. Any saving estimate from `compare_groups` is noisy for the same reason.
3. **Survey correction, dollars.** The survey (section 1 and rule 2) says no dollar column was seen. There is one:
   `layer_events.dollars_avoided REAL` (`metrics.py:578-591`), valued inside `record_layer_event`
   (`metrics.py:744-790`). But it values only two rates: `cache_read`, or else the **input** rate
   (`kw = {"cache_read": avoided} if token_class == "cache_read" else {"in_tok": avoided}`, `metrics.py:787`). An
   avoided OUTPUT token (this layer's only kind) would be recorded at the input rate, several times too low. So the
   instruction to log `tokens_avoided` with a `token_class` and derive dollars in the reader still stands for output
   layers, and the fix, an `out_tok` token class in `record_layer_event`, is a `metrics.py` change that is not this
   lane's (the survey's rule 2 keeps layers out of `metrics.py`). A second lane, `partial_eval`, recorded the same
   correction on the board. `structured_output` documents the same limit in `est_savings`.
4. **LAYERS and `features.py`.** Not touched. `layer_kit.LAYERS` was not edited, so there is no tiny last commit.

## 6. If the owner wants this class anyway (options, none started)

1. **Data first (no code).** Run `budget` in shadow and read the counters in section 4.3. Decide on measured
   frequency.
2. **A class row, not a module.** If tool-free yes/no and status requests turn out to be frequent, the smallest change
   is one new class in `task_class.py` (for example `confirm`) and one entry in `output_budgets.json` with a small
   target. That edits two shipped files, owned by the budget thread and the dispatcher; it keeps one hint on the tail
   and avoids a stack. It still needs the per-class outcome feed from section 5.1 to be called "proven".
3. **A stop-sequence form** belongs in `structured_output` (it already owns the marker) behind its explicit header,
   not in a second module. `stop_opt` already wrote the stop table up as a no-go. Its section 5 (read) lists what
   would turn it into a go: (1) record the stop value on every call, a `_forward` patch that is not its lane's;
   (2) run the shipped sentinel with `CHEAPER_LAYER_TERMINATE_SHADOW=1` and read `layer_shadow_summary()`, where a
   share under roughly 2 % kills it; (3) one live Anthropic call pair at the owner's spend; (4) only then a table,
   which it says "would live inside `short_answer` if that layer exists by then". That list applies here unchanged,
   and it is the reason to wait rather than build now. `stop_extend` and `max_tokens_adapt` write the same two request
   fields, so any of these layers going live needs one owner for `stop_sequences` and one for `max_tokens`.
4. **A grammar with a real guarantee** (`output_config.format` with an `enum`) is batch B `constrain`'s question and
   costs the thread's prompt cache.

## 7. Lock-step status

| Phase | State | Reason |
|---|---|---|
| issue-reporter | done | sections 0 to 5 |
| backlog-groomer | done | the options in section 6 and the board row |
| sprint-planner | done | order of work: overlap, docs, measure, then decide; stopped at the decision |
| dev-implementer | **N/A, not run** | no source written, by the survey's own stop rule |
| reviewer | **not run** | no code to review; this doc was checked by an advisor consult, which is not an independent review |
| qa-runner | **N/A** | no code, so no test, no mutation check. The measurement is read-only |
| reviewer-qa | **N/A** | as above |
| uat-releaser | N/A | nothing is wired, deployed or user-visible |
| auditor | partial | section 8 lists what was and was not checked |
| sprint-reporter | this table | the record that the lock-step ran, including what did not |

Not run: the account and community teams and both AI plan sub-agents (requirements, teams). A skipped phase, not a
completed one. Recorded on the alignment board as a process deviation.

## 8. Not verified

- The live siblings' final shape. Re-read at 22:52 on 2026-12-20 (second read; first at about 22:47): `structured_output`
  still has one commit (`95c8036`, the `LAYERS` registration) and uncommitted module, test, doc and seam patch;
  `template_select` has uncommitted module and six test files; batch B `constrain` has an uncommitted
  `scripts/constrain_measure.py` and `test_constrain_measure.py`. None of `structured_output`, `template_select`,
  `short_answer` or `constrain` is on `origin/dev` (`d5115b2`; `git ls-tree -r` grep, with `output_budget` as the
  positive control). If one of them changes shape before this doc is read, section 3 is the part to redo.
- The four siblings added later (`stop_opt`, `stop_extend`, `midstream_cap`, `max_tokens_adapt`). `stop_opt`'s doc was
  read in its sections 0, 1, the first half of 2, and 5 to 6 (the headings for the rest); I did not read its sections
  3 and 4 (provider pages and risks). `max_tokens_adapt` was found by its
  untracked file names and the board's words, not read. `midstream_cap` was read through its feasibility doc's premise
  table and its module docstring, not its code. `stop_extend` has no code to read. I did not search every worktree for
  other siblings by content, only by `git worktree list`, `git branch -a`, `git ls-tree` on `origin/dev` and the
  board's dispatcher rows.
- That `budget` has ever run: `~/.cheaper/metrics.db` has no `layer_events` table (a running gateway may write
  elsewhere; unverified).
- The ledger output-size run (section 4.2): NOT RUN, heavy-run exit at 23:22 (swap 8.7 GB over its 8 GB limit).
- Whether `git push` for this branch can be done at all: the secret-safe launcher refused it (see the board row), so
  the branch exists only in the lane's worktree and was never pushed.
- The share of requests with no `tools`; the frequency of any short-answer class; whether a one-word answer is as good
  for the person. None is in a local store.
- Provider behaviour for any non-Anthropic family: this lane read only the Anthropic docs.
- CI state: K1 to K4 fail on `dev` and are not touched by a docs-only change.
