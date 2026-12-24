# Layer `block_merge`: step zero and feasibility (multi-line set, layer 5, phase two)

Written 2026-12-21 on a branch cut from `origin/dev` `d940cd4`; the boundary was re-checked at `9fa025e`. Spec:
`2026-12-21-multiline-set-spec.md` section 5. Survey: `2026-12-21-multiline-set-survey.md` (sections 1, 3, 4, 5, 6).
**observed** = read or run in this thread, with the file or command named; **inferred** = reasoned from what I read,
not checked; **unverified** = nothing available here can check it. A grep that matched nothing is written "my grep
did not match". No transcript, harness history or live traffic was read (survey section 5).

## 1. Verdict

**GO as a measurement-only library. NO-GO to wire it, and NO-GO for any `on` that rewrites, until the owner
decisions in section 8 (1 to 3) are answered.** Phase two, so it wires nothing, exactly as the survey says.

* **What is sound (section 4).** One unit: two or more consecutive plain `text` blocks of one *user* message that open
  with the same whole lines. Shorten each later block to a one-line label plus its own remaining lines and keep the first
  block whole. No block is removed, merged or reordered, so no `tool_use`/`tool_result` pairing, block count or
  `cache_control` position moves. The decision reads one message and nothing else, so it is a pure function of that
  message and needs no session state. Built and tested (43 test functions, six of them parametrised, section 7).
* **What is not sound.** Merging tool results with each other (the wire forbids it). The spec's literal form, one merged
  block (it moves markers and block count and costs the same labels). Any rewrite of an assistant, `system` or
  `tool_result` text. Switching the layer on, or off, in the middle of a session: it is a cache miss, and on a model with
  preserved thinking it can be a 400.
* **What the numbers say.** On real command output and this repo's own docs arranged as adjacent blocks the layer finds
  **0 tokens** (section 5). Only synthetic text with a planted 12-line opening reaches the floor. Whether a real request
  ever carries such blocks is **unmeasured**, and cannot be measured from the event store, which holds no text.
  Even where it exists, a run is worth about a hundred tokens: at the traffic figure on the board a 1% saving needs about
  7,600 tokens removed on every main-thread call (relayed from board row 76, not re-run here).
* **Boundary (section 3).** Nothing earlier covers *this* unit, but `substring_hoist` is the nearest and already claims
  whole repeated paragraphs and lines in the same zone. The honest slice left is a shared opening made of short lines or
  a partial paragraph. If anything is ever wired, it should be a fourth unit inside `substring_hoist`'s analyzer, not a
  second parser of the same blocks (survey section 3).

## 2. What I read

**Observed, in full unless marked:** the spec; the survey; the sibling surveys it names (layers-c sections 3 to 7, the
fragment-set survey, the import-prune survey's rule 1); `layer_kit.py`; `cache_prefix.py`; `hoist.py`; `features.py`
(the registry rows and the safety text) and the pinned tests at `test_layer_kit.py:30-31`, `test_features.py:53` and
`test_layers_endpoint.py:61`; the substring-hoist step-zero doc and, from its branch, the header and the list of
definitions of `substring_hoist.py` (140 of 661 lines); the first 60 lines of the `fragment_cache` boundary doc; the board.
**Provider docs, read 2026-12-21 through the Claude docs tool:** "Parallel tool use", "Handle tool calls", "Prompt
caching", "Prefix checks on thinking blocks", and "Change tools or instructions without failing the prefix check" (its
section on libraries, proxies and gateways). **Not read:** `more_layers.py`, `delta_context.py`, `metrics.py`
(`record_layer_event`): nothing here calls them; `scripts/prefix_share_analysis.py` in the `prefix-fork` worktree
(untracked, unread); the bodies of `substring_hoist.py` past its definitions list.

## 3. Boundary check (survey section 1)

Run 2026-12-21: `git fetch`; a loop over all **244** local and remote refs listing `cli/assets/gateway/app` (positive
control: `layer_kit.py` found on **202**); `gh pr list --base dev` (titles of PRs 25 to 51); `git log` and `git status`
in the sibling worktrees (read only; nothing edited, committed in or removed); the shared notes folder (it holds only
the `bool_simplify` hand-over).

| Sibling | State observed | Unit | What is left for `block_merge` |
|---|---|---|---|
| shipped `hoist` | `hoist.py:1-31`: marks the end of tools and system with a `cache_control` breakpoint; "Nothing here shrinks a request" (`cache_prefix.py`) | the head of the cache | nothing in common: it moves a marker, it never substitutes text |
| `boilerplate_extract` | spec only; no file on any ref (my loop found none of `boilerplate_extract.py`, `fragment_cache.py`, `prefix_fork.py`) | a block seen more than twice | whole repeated blocks: not my unit |
| `fragment_cache` | worktree `fragment-cache`, commit `970f9e8`: a NO-GO boundary doc, a measurement script, no module | an identical fragment | its doc (section 3.3) puts a pointer the model resolves under `substring_hoist`, `tool_result_reuse` and `session_tool_share`; the survey gives label schemes to `boilerplate_extract` |
| `prefix_fork` | worktree `prefix-fork`: one untracked script, no commit | a prefix shared by two *sessions* | a different unit: a cached prefix across sessions, not adjacent blocks |
| `substring_hoist` | branch `claude/layer-substring-hoist-850bc5`: doc `4f9f789` and library `0873d76` (661 lines), registration edits uncommitted; **not on `origin/dev`** | whole paragraphs (160+ chars), whole lines (48+), path prefixes (32+), user messages, an inline dictionary | a shared opening that is **not** a whole repeated paragraph or line: short lines, or the first lines of a longer paragraph |

**Where they overlap, and how the costs differ (inferred from that library's own constants, not measured).** If the shared
opening is itself one or more long repeated paragraphs, `substring_hoist` claims it and so would this layer: the two must
never both rewrite the same blocks. For a single pair whose shared opening is 100 tokens, the label form nets about
76 (100 minus a 24-token label); `substring_hoist` nets about 31 (100 minus a 5-token definition, a 4-token pointer and its
60-token legend). When the same opening recurs many times in a session, its once-only legend and 4-token pointers win.
That is the whole case for a separate unit: **no legend and no session state**, at a price per occurrence.

**Nothing was copied from an unmerged branch**; the sibling's constants are cited as read.

## 4. Premise checks (survey section 4, `block_merge`)

**(a) A `tool_use` needs its `tool_result`; tool results are never merged with each other. Verified (observed in the
provider docs).** Every `tool_use` gets one `tool_result` with the matching `tool_use_id`, all in the very next user
message, the results first and any text after them (a text block before a result is a 400). Adjacent `tool_result` blocks
are therefore addressed by id and cannot be combined. The library counts them in their own zone, `tool_result_pair`, and
never claims them. The label form is legal here because it only touches `text` blocks, which sit after the results.

**(b) Merging moves `cache_control` and the cached prefix. Verified for the wire, decided for the layer.** A breakpoint
writes one entry, a hash of everything up to that block; changing any block at or before it changes the hash; a read
looks back at most 20 positions, where a run of consecutive `tool_use` or of `tool_result` blocks counts as one. The
spec's literal form (one merged block) shrinks the block count and moves any marker that sat inside the run. The label
form moves neither. The client re-sends its history every turn, so the decision must give the same output for the same
message every time, which it does because it reads one message only (tested: `test_appending_messages_never_changes...`).
Two rules follow and are tested. (1) **`cache_control` is ignored by the decision.** The obvious rule, "skip a block that
carries a marker", would flip the output on the next turn, because the documented pattern (the prompt caching page puts
the breakpoint on the final block of a growing conversation) moves the marker to the newest block each turn; that
a given client does so is **inferred**. Bytes earlier in the history would change and miss. The marker stays on its
block. (2) **Blocks with any other key
(`citations`) end a run**, because their offsets refer to the text.

**(c) Preserved thinking makes any rewrite that is not identical on every request a hazard. Verified (observed).**
The provider docs say a thinking block is bound to everything before it, and a prefix check fails when `system`, `tools`
or an earlier message changed after the block was produced; changing, inserting, moving or deleting an earlier message
counts, `cache_control` markers and JSON key order do not. The result is a 400 on Fable 5.2, Mythos 5.2 and Mythos 5.1
and "a 400 or no error" on Fable 5.1, Opus 5.5, Sonnet 5.5 and Haiku 5.5. The same docs address gateways directly: a
rewrite must be applied before the first send and kept, and a gateway should not hide the 400. So a pure, identical
rewrite is survivable, but **a restart, a changed rule, the `x-cheaper-layers-off` header or the env switch flipping
mid-session is exactly the forbidden change**. The library therefore stands down (`blocked_by`) whenever a `thinking` or
`redacted_thinking` block is in the history or thinking is requested, and still reports what it would have saved.
Whether that leaves any traffic is **unmeasured** (`blocked_by` counts it in shadow). Against a real model: **not run**.
**A consequence worth stating plainly:** the per-message decision is pure and needs no state, but the stand-down looks at
the whole request. A session that was rewritten while it had no thinking and then gains a thinking block would have its
earlier messages revert the moment the layer stood down, which is a prefix change. So "pure and stateless" holds for the
decision, not for the decision combined with a rewriting `on`; that combination needs either the activation state of
`substring_hoist` or a rule that never rewrites a session that could think (owner decision 4).

**(d) Does the unit exist in real traffic? Unmeasured, and not measurable from here.** The event store holds no text, so
no existing source says how often adjacent `text` blocks of one message share an opening. The way to find out is the
`shadow` counters (`pairs` compared, `runs`, `net`, `blocked_by`, per zone), which need a caller (a handler seam, not
mine). Until then the only numbers are fixtures, section 5.

**(e) The merged form, and whether a model reads it unambiguously. Defined and round-trip tested; comprehension
unverified.** Two candidate forms, for a run of blocks B1..Bn whose texts open with the same whole lines P:

| | **E, the label form (built)** | **M, the spec's literal form** |
|---|---|---|
| shape | B1 whole; each later block becomes `[The first 12 lines are the same as in the first similar text above.]`, a newline, then its own remaining lines | one block: P once, then each remainder behind a separator, under a header line saying what the parts are |
| blocks after | the same count, order and keys, so every marker and position stays | fewer blocks; a marker inside the run has to move |
| label cost | 24 tokens per later block (derived from the longest label, charged at 3.0 chars/token) | a header plus a separator per remainder: about the same |
| a decoder needs | the label text and B1: `expand_run` rebuilds every block exactly | a delimiter that cannot occur in the content |
| unambiguous because | the referent (B1's first lines) is shown whole, directly above, and the count is stated | the reader must learn a delimiter convention |

Any lossless form carries a model-readable label, so the label is a prompt change in either form, in the same family
as `substring_hoist`'s legend and pointers. The difference is that E points at text that is visible a few lines above,
with no vocabulary to learn. **Round trip proves the form loses nothing; it does not prove a model reads it right.**
The cut is at a whole line, so the label can name a line count and the remainder starts at a line start. Shared
characters after the last shared line break (a long shared single line) are out of scope and are counted as
`no_line_boundary` whether or not whole lines before them formed a run. The test design is section 9.

**(f) The 40-token floor, derived, not chosen.** Spec 5.3: skip a merge that saves under 40 tokens. The library nets the
labels first (24 tokens per later block), so the smallest qualifying run of two blocks credits 64 tokens, which is a
288-character opening (`MIN_PAIR_CHARS` 113 is only the cheaper pre-filter, below it a label can never be repaid).
Pinned both sides: a 288-character opening merges, a 287-character one does not
(`test_the_forty_token_floor_is_inclusive_and_net_of_the_label`).

**(g) Counting.** There is no tokenizer in the tree. Saved text is credited at 4.5 chars/token (a high ratio for prose and
code, so fewer tokens are credited; **not** high for a long run of one character such as a rule or padding, which can
tokenise to far fewer tokens, so such text can be over-credited and the threshold fixtures that use `"a" * 287` are
arithmetic devices, not claims about a tokenizer), the label is charged at 3.0 (a low ratio, so more are charged);
`layer_kit.est_tokens` (3.5, built to over-count for size gates) is not used for savings. Every figure carries `est_basis` `est_cpt4.5_label3.0_fixed`.
When wired, the avoided tokens would be valued at the cache-read rate: the run sits in history that is read from cache
on every later turn. **Dollars are not computed here** (no price is read; survey section 2 says dollars come from the
catalog, and the shadow writes no ledger row).

## 5. Ceiling: fixtures, a census, latency (all estimates)

Reproduce: `python3 scripts/block_merge_ceiling.py fixtures .` and `... census . <REF>`. **Fixtures, not traffic.**

| Fixture (one user message of adjacent text blocks) | Blocks | Pairs compared | Runs | Est net tokens | Est tokens in message |
|---|---|---|---|---|---|
| SYNTHETIC: 2 blocks, 12 shared lines | 2 | 1 | 1 | 133 | 408 |
| SYNTHETIC: 5 blocks, 12 shared lines | 5 | 4 | 1 | 532 | 1,023 |
| SYNTHETIC: 4 reminder wrappers (18-char shared tag) | 4 | 3 | 0 | 0 | 318 |
| REPO: `git log --stat`, one block per commit (this branch's HEAD) | 12 | 11 | 0 | 0 | 909 |
| REPO: `git grep -n layer_kit`, one block per file (this branch's HEAD) | 13 | 12 | 0 | 0 | 652 |
| REPO: heads of 12 adjacent `docs/infra-savings` docs | 12 | 11 | 0 | 0 | 10,286 |

**Census of sibling files** at `origin/dev` `597b975` (445 tracked files): 33 directories hold two or more text files;
**368 adjacent pairs were examined and 0 runs reached the floor** (0 of 324,598 estimated tokens in the first 3,000
characters of each file). The control for that zero: a planted three-file directory with a 12-line header gives 2 pairs
and 1 run in `test_the_census_script_finds_a_planted_run...`, so the instrument can find one. This is sibling files, not
request blocks. (An earlier run at `05285b2` gave 350 pairs and 0 runs under a counter that counted a rescanned pair twice;
the independent review caught it, section 10, and `pairs` now counts each adjacent pair once.)

**Reading.** The layer finds a run only where the text was built to share lines. Real command output and real docs share
openings of a few characters (`commit `, a path directory, a title), well under the 113-character pre-filter. That is the
expected shape: the harness already de-duplicates its own prompt, and tool output arrives as `tool_result`, which is the
zone this layer may not touch. Whether user text blocks carry anything else is the open measurement of (d).

**Materiality (relayed, not re-run).** Board row 76 records a mean input of 339,495 tokens per call from
`scripts/traffic_analysis.py`, cache reads at 98.18% of input tokens and 76.2% of input spend, and that 1% of spend needs
about 7,600 tokens removed per main-thread call. The best fixture run here is 133 tokens, 0.04% of one call. Even at
the first send, where the saved tokens are uncached, a run saves 133 tokens once, then about a tenth of that per later turn.

**Switching on mid-session costs a cache miss (inferred arithmetic, multipliers from `cache_prefix.py`: read 0.1x,
5-minute write 1.25x).** A message rewritten after it was cached misses, with everything after it, once: about 1.15x the
tokens from that message to the end of the history (`exposure_tokens`, reported per request) against a saving of 0.1x
of the removed tokens per later turn. For a 100,000-token tail and a 133-token run that is about 8,600 turns to repay it.
So the only economical place is from a session's first request, which needs either state (an activation index like
`substring_hoist`'s) or an owner who accepts a miss.

**Latency (observed, this Mac, `layer_kit.timed`, 40 runs each).** `plan_body` on a 1.29 MB body of 36 messages (two 30 KB
tool results and a text pair in each user turn, plus one message of two tool results that share 60 KB, the slowest shape
for the prefix bisection): cold p95 **1.5 ms**; a 2.1 MB body of nothing but adjacent tool results: cold p95 **2.0 ms**
(earlier run). Budget: 200 ms. The test asserts the budget on that body with the memo cleared before every run, and that
the plan found real work (at least 10 runs and 10 result pairs), so a fast empty plan cannot pass. **Relayed from the
independent review, not re-run here:** 400 blocks of about 63.5K characters sharing a 62K prefix took 24 ms cold, and
a 90 MB body took 147 ms; the API's own request limit is far below that.

## 6. What was built, and what it never does

`cli/assets/gateway/app/block_merge.py`: `plan_body(body)` (pure: the plan, or an exception on a malformed body),
`pre_forward(body, ..., mode=None)` returning `(body, plan)`, and `render_run` / `expand_run` for the form in (e).
`mode=None` reads the kill switches through `layer_kit.layer_mode`; a test passes the mode directly.

* **`off`** does nothing and records nothing. **`shadow`** records one `LayerEvent` and returns the caller's own object.
  **`on` is clamped to `shadow`** and the event says so: this library has no rewrite path, by design (section 8, 1).
  `applied` is always `False`; no ledger row is written; `est_tokens_avoided` is set only for a claimable plan, with
  `est_basis`, and never for a blocked one (the would-be figure is in `detail.would_net_tokens`).
* **The event holds counts, sizes and names only**: per zone `pairs` compared, `runs`, `net`, `identical`,
  `below_floor`, `no_line_boundary`; `blocked_by`; `exposure_tokens`. No prefix text, no hash of text, no id.
  The memo (at most 2,048 entries, and never a sequence with more than 64 runs, so an entry stays small) maps a digest of
  a block sequence to a tuple of integers, in process memory only. The digest is keyed with a per-process random value, so
  it is not a dictionary hash of the text.
* **Zones.** Claimable: `user_text`. Counted and never claimed: `assistant_text`, `system`, `tool_result_inner`,
  `tool_result_pair`. Cross-message pairs are not looked at: adjacent messages normally alternate roles, and a block of
  one message cannot be a block of another (**inferred**; my search of the provider docs for how consecutive same-role
  messages are treated returned nothing that says).
* **Never raises**: a fault, a non-Anthropic provider and any malformed body return the body untouched; faults and
  skips carry a reason (`error:<Type>`, `provider`, `shape`).

**Not touched** (survey section 3 and the brief): `router.py`, `fingerprints_*`, `decide`, effort code, `app.py`
handlers and `_forward`, `more_layers.py`, `store.py`, `metrics.py`, `tagline.js`, `dashboard.html`. No column was added.
The whole tree is read-only toward the request: nothing under `app/` imports `block_merge`.

## 7. Tests and checks

* **Tests:** `cli/assets/gateway/tests/test_block_merge.py`, run through heavy-run with `--local` (the remote hosts lack
  pytest). They pin the plan on both sides of every threshold, the cut at a line, the zones, the stand-down rules,
  prefix stability (planning a prefix of the history gives the same runs for those messages), cold-and-warm memo
  equality, the round trip over 200 seeded random runs (with a count of runs actually checked, so the loop cannot pass
  over nothing), the exact byte saving, "shadow and on return the same object and an equal deep copy", the three kill
  switches, malformed bodies, an injected fault, and the 200 ms budget on a 1 MB body.
* **Mutation check:** `scripts/block_merge_mutation_check.py` applies 23 one-line mutants to a copy and requires a
  named test to go red for each; the result is in section 10. **They cannot show** that a model reads the label, that any
  real request has the unit, or that the estimate matches a tokenizer.
* **Independent review.** A fresh-context subagent read the library and tests without my conclusions and ran one-off
  snippets (it did not run pytest). Nothing found in body identity, run formation (20,000 random `_cpl` cases against a
  naive loop; run invariants over 1,757 runs), raising or hanging, leaks (a canary string appeared nowhere) or cold-versus-warm
  differences (1,500 bodies). **What it found, and what I did:** (1) the memo was bounded by entries, not bytes: an entry
  with 10,000 runs held about 1.4 MB, so a sequence with more than 64 runs is now never kept; (2) three tests, among them
  the prefix-stability one, passed against a planner that finds nothing: each now asserts it ran over real runs, and the
  1 MB latency body is now adversarial (two results sharing 60 KB) and asserts it planned real work; (3) `pairs` counted a
  rescanned pair twice and extension comparisons as pairs: it now counts each adjacent pair once, and an earlier census
  figure was recomputed; (4) `identical` counted blocks cut for comparison: no longer; (5) `no_line_boundary` missed a long
  shared line behind a short first line: it now counts shared characters after the last shared line break; (6) the 4.5
  chars/token direction is wrong for runs of one character: stated in (g), not fixable without a tokenizer; (7) the memo
  digest is now keyed with a per-process random value; (8) the one-line label form was never round-tripped: now it is.
  It also confirmed that two defects I had already fixed (the vacuous lookalike test, the fixture standing in for
  registration) were real at its first read.

## 8. Owner decisions this needs (none is taken here)

1. **Is this a unit worth having at all, and where does it live?** Recommended: keep this library as the *measurement*
   (it is the only thing that can say whether adjacent user text blocks share openings), and if a shadow run shows a real
   share, add a "line-aligned shared opening of adjacent blocks" unit to `substring_hoist`'s analyzer rather than wire a
   second layer over the same blocks. If the shadow shows nothing, delete the layer and keep this doc. That decision
   belongs with the owner of `substring_hoist`, whose library is not on `origin/dev` yet.
2. **Who wires a shadow call, and where.** It is a body observer in `more_layers.apply_more`, beside `substring_hoist`
   (survey section 2 proposes that slot), or a handler call; both are rule-1 ground and not this thread's. No patch is
   delivered because phase two wires nothing and nobody asked.
3. **May a comprehension test be run, and who pays?** Design in section 9. About 600 short requests, a few cents to a
   dollar depending on the model; not priced here. Without it the label form stays unproven for any model.
4. **The thinking policy.** v1 stands down on any request with thinking in its history or requested (the safe default),
   but a stand-down is itself a whole-request change (section 4 (c)): a rewriting `on` needs either an activation index in
   memory, as `substring_hoist` has, which still fails on a gateway restart, or a rule that never rewrites a session that
   could think. Until it is chosen the library has no rewrite path.
5. **Prompts on disk.** Nothing is stored. The memo is in memory and holds integers. The standing question (can any
   string derived from prompt text go to disk) does not need an answer for this layer.

## 9. How a model's reading of the label would be tested, and what can be done without spend

**Without spend, done:** the round trip (`expand_run(render_run(x)) == x` over 200 seeded runs, including CRLF, unicode
and an empty remainder) proves the form carries every character; a lookalike guard keeps a client block that already
reads like the label out of the layer; the shadow counters measure the unit's frequency. **Not possible without a
model:** whether the model answers from the elided lines. A proxy script cannot stand in for that.

**With spend, for the owner to authorize:** 200 synthetic items, each a user message of three to five text blocks that
share an opening of 12 to 40 lines in which each line holds a distinct value; the question asks for a value on a given
line *of the second or later block*, so the answer is only reachable through the label. Three variants of every item:
the original text (control), form E, and form M. Exact-match grading, no model judge. Run on each model the gateway
serves, with thinking off (the only case where the layer would act). Also a copy probe: ask for a tool call that quotes
a line of the elided opening, and compare it to the control. A pass is an accuracy for E no worse than the control by
more than the noise of n=200 (about 4 points either way at 90% accuracy, so a smaller n cannot see a 7-point drop);
anything else keeps the layer off. Then a shadow-versus-on trial on live
traffic, with `shadow` as the control group, before any default changes.

## 10. Results

| Check | Result |
|---|---|
| Tests, heavy-run `--local`, nine files (this layer, `layer_kit`, `features`, `features_api`, `layers_endpoint`, `more_layers`, `more_layers_order`, `layers`, `layer_events`), at `5ee1ad4` | **282 passed, 2 failed**, both environmental, neither in this layer. (1) `test_every_doc_path_in_the_registry_exists` stopped at `grok_effort` because my sparse worktree lacked `docs/model-catalog`; its loop runs in registry order, so it never reached the `block_merge` row (the next run has `docs` checked out). (2) `test_layers_endpoint.py::test_the_body_shape_and_defaults` failed on `{'hoist': 'on'} != {'hoist': 'off'}`: the machine's real `~/.cheaper/features.json` holds `hoist: on` and the rig does not redirect `CHEAPER_FEATURES_FILE`; the board and my notes record the same failure on a pristine `origin/dev`. The diff in the message also shows `block_merge` listed as `off`, so the registration is visible. |
| Tests, importer set: the 21 gateway test files that import `layer_kit`, `features` or `more_layers`, plus `test_auth.py`, with `docs` checked out and `CHEAPER_FEATURES_FILE` redirected, at `4b03fdb` | **954 passed, 17 failed, all 17 in `test_max_tokens_adapt.py`**: 16 ids of `test_layer_mode_agrees_with_layer_kit_for_every_switch_combination` (every one with `kill="budget"`) and `test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards` (`30 == 31`). Reading the first test: it maps a `budget` kill header onto `max_tokens_adapt` for one side only, so the two sides disagree whatever the registry holds. No other file failed, `test_features`, `test_layer_kit`, `test_layers_endpoint` and `test_auth` included. **Control, observed:** the same file with the same flags and environment, run in one heavy-run job on a detached worktree at `origin/dev` `f766591` (where `layer_kit.py` holds no `block_merge`, counted 0) and on this branch, gave `17 failed, 418 passed` on both trees, and the two lists of failing test ids are identical (`diff` empty). So the 17 exist without this change and are not caused by it. |
| Mutation check | **23 of 23 killed**, control green, run in the same job as the nine files. History: the first run (15 mutants) left 2 alive, a vacuous lookalike test and an equivalent mutant; both fixed; then 15 of 15; then 18; the independent review added 5 more, and 23 of 23 were killed at `5ee1ad4` |
| p95 on a 1.29 MB body with an adversarial pair | 1.5 ms cold (section 5) |
| Kill switches | env, `CHEAPER_LAYERS_DISABLE`, the header, a typo: all tested through `layer_mode` |
| CI on PR #58 | The CLI step fails on one test, `no script spawns a LITERAL interpreter name`: `cli/scripts/thread-watchdog.js` spawns `python3` (`:475`, `:483` on `origin/dev`). The same test fails in the `dev` runs 50776243942 (`8bed626`) and 50776011803 (`3fe27e0`). This PR changes no JavaScript file. **The gateway pytest step was skipped behind it, so CI says nothing about the Python here**; the local heavy-run is the proof of record. |

## 11. Unverified, stated now

* Whether any real request carries adjacent text blocks that share an opening of 288 or more characters (no source has text).
* Whether a model reads the label correctly; whether it ever copies an elided opening into a tool call.
* How often the stand-down fires: the share of requests with thinking in the history is not measured.
* True token counts: every figure is the estimate named by `est_basis`; a tokenizer run by the owner would replace it.
* The behaviour on a gateway restart or a rules change in a thinking session: read from the docs, never run against a model.
* Anything on a non-Anthropic family (`apply_more` acts on none; the library skips them with a reason).
* `substring_hoist`'s numbers are read from its branch, which has uncommitted edits; its constants may move.

## 12. Shared lines (survey section 3)

`layer_kit.LAYERS` gets `block_merge` (one name per line, the tuple reformatted because it was still on one line), the
`features.py` row (`wired=False`: a switch for an uncalled layer does nothing and is refused; appended at the end of
`FEATURES`) and the pinned tests change in **one last commit**, with `origin/dev` merged in right before it, keeping every
other lane's name on a conflict. The edits to the pinned tests are small and aimed at ending the conflicts: the exact
tuple of `test_layer_kit.py` becomes "the first six keep their names and order, and none repeats", the "on" list becomes
derived from `LAYERS`, and `test_layers_endpoint.py` compares the length with `len(layer_kit.LAYERS)`. The one exact set
that stays exact is the unwired features in `test_features.py`, which now names `block_merge`. A lane that lands after this
one needs no edit to the first two. Adding the name changes `GET /api/v1/layers` (a seventh mode, `off`) and the Features
tab (a read-only "Not wired" row). `layer_mode("block_merge")` is `off` until then, so the kill-switch tests also assert
the registration. Stage order if it is ever a stage: after `substring_hoist`'s analyzer or inside it, never beside it
(survey section 2).
