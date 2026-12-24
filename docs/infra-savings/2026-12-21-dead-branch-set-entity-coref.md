# `entity_coref` (dead-branch set, layer 3): step zero ends at a feasibility doc, no layer

Written 2026-12-21 (board time). Spec: `2026-12-21-dead-branch-set-spec.md` section 3. Survey: `2026-12-21-dead-branch-set-survey.md`
sections 2 and 5 (point 3). Counts and sizes are pinned at `origin/dev` `3576570ce557988adbd941e6917a7d12c113d927`.
**observed** = I read it or ran it in this thread; **inferred** = reasoned, not checked; **unverified** = nothing here can
check it. No session transcript or harness history was read: the corpus is this repository's own text and `git log -p`.

## 1. Verdict

**Not possible as specified, and no sound v1 exists on today's wire. This lane ends at a feasibility doc, a reproducible
ceiling script and its tests. No layer.** Five findings, evidence in sections 4 and 5:

1. **It folds into `substring_hoist`.** That library already exists on a sibling branch and is the same mechanism: the
   first use defines a pointer inline, later uses are the pointer. An entity alias differs only in its unit (a whole
   path or identifier instead of a paragraph, a line or a directory prefix). One pointer scheme, not two (section 3).
2. **Nothing can be restored.** The gateway relays the response bytes untouched and the model cannot call a proxy, so
   the spec's "restored if the model requests clarification" has no wire form (section 5).
3. **Reachable policies lose or only break even on session-sized editable text.** Defining the alias costs tokens, and a
   rewrite of an already-sent block moves the cached prefix, so the definition site may depend on the past only. Under
   that rule, at a = 2 and d = 4, tagging every first mention nets -0.31% (docs) and -0.33% (commit messages) of tokens
   and the other reachable policies sit between -0.03% and 0.00%; only if all 132 docs were ONE 519k-token session does it
   reach +0.43% (section 4). The most favourable constants and the directory unit reach +0.02% to +0.04% on a few cells,
   within about 0.05% of zero (roughly 200 tokens over the 132 docs).
4. **The only zone with a ceiling is the one the model must quote back.** On the `tool_result` proxy (diffs) the same
   policies save 1.07% to 2.38%, and an alias there is copied into the next `Read`, `Edit` or `Bash` input.
5. **A legend in the uncached tail is a token saving and a dollar loss.** For a 10-token path it needs 3 mentions to
   win in tokens and 19 to win in dollars, because the mentions it shortens mostly bill at the cache-read rate.

Nothing was registered: no `layer_kit.LAYERS` name, no `features.py` row (a switch for an uncalled layer is refused),
no `apply_more` stage, no `app.py` patch, so there is no cover note. Delivered: this doc,
`scripts/entity_coref_ceiling.py`, `scripts/entity_coref_mutation_check.py` and
`cli/assets/gateway/tests/test_entity_coref_ceiling.py`.

## 2. (a) Insertion point I confirmed (observed at the pinned commit)

| Fact | Where |
|---|---|
| The request seam: `layers.apply_request`, then `more_layers.apply_more`, then `json.dumps(up_body)`; `body` is never rebound | `app.py:1075`, `:1084`, `:1087` |
| `apply_more` returns `(body, headers, on_complete)`, acts only for `family == "anthropic"` and a dict body, one `try` per stage | `more_layers.py:103`, `:108`, `:110` |
| `layer_mode()` returns `off` for any name not in `LAYERS` (one line, six names today) | `layer_kit.py:43`, `:90` |
| Latency budget and timer | `layer_kit.py:50` (`LATENCY_BUDGET_MS = 200.0`), `:191` (`timed`) |
| `has_tools(body)` | `layer_kit.py:215` |
| `Feature(...)` row shape; `wired=False` first | `features.py:63`, `:80` |
| The response path: `_forward` yields `upstream.aiter_raw()` chunks unchanged when streaming and returns `upstream.content` as received when buffered; `_SseUsageSniffer` reads usage, ids, applied edits and the sentinel and rewrites nothing | `app.py:1430`, `:1488`, `:1248` |
| The survey's stage order puts `entity_coref` after `dead_branch`, `comment_strip`, `synonym_compress`, `schema_delta`, before `preflight_budget` | survey section 3 |

Where a stage would sit: a body transform in `apply_more`, after the other text stages (it must see their final text) and
beside `substring_hoist`. I did not add it, because there is no sound rewrite to place there.

## 3. (b) Boundary with the neighbours

I read each sibling's state read-only (`git log origin/dev..<branch> --stat`, `git status`, `gh pr list --state all`,
the board rows by `git grep`). The shared notes folder was empty. `external_memory.py` sits untracked in its worktree,
so `git log` cannot see it; I read its board row instead.

| Neighbour | State seen (observed) | How an entity alias differs | Decision |
|---|---|---|---|
| `substring_hoist` | Not on `origin/dev`. Branch `claude/layer-substring-hoist-850bc5`: `4f9f789` (doc) and `0873d76` (library, 661 lines, shadow-first, unwired). Inline online dictionary: `§n=text§` defines, `§n§` uses, a 60-token legend once per request. Units: paragraphs (160+ chars), lines (48+), directory prefixes of path tokens (32+). Rewrites only user text by default. Its own doc calls `tool_result` the quoted zone and leaves it alone. | Same mechanism. Its header describes causal gates and says they are "tested as prefix stability"; the branch at `0873d76` holds two files (the library and its step-zero doc) and no test file, so I did not verify that claim. The one unit it lacks is the whole path or identifier; section 4 measures that slice. | **Fold into it and stop.** If its live shadow counters ever show whole-path repeats matter, add a unit there. |
| `string_intern` (intern set) | Open PR #31, `wt/intern-string-intern`: boundary doc plus ceiling script, no layer. Its survey line 50: "One reference-table mechanism, not five." | Same rule: the earlier landed spec owns the pointer scheme. | Agree with it. |
| `external_memory` | Untracked `external_memory.py`; board row: it injects state for sources the model can no longer see, and the gateway never sees the model's reply. | A different mechanism (add a note, not shorten text). Shares one fact: no response seam. | No overlap. |
| `var_elision` (code-text set) | Spec only. No remote branch or PR matched (`git branch -r`, `gh pr list` over 47 PRs). I could not identify its worktree (their names are random), and the code-text dispatcher's board row (line 70) names no `var_elision` session or branch. Its survey: variable state has no wire form. | A variable's value is not a repeated string. | No overlap in the mechanism. |
| shipped `hoist.py`, `delta_context.py` | Observed: they place `cache_control` breakpoints and rewrite no text. | They keep the cache warm; an alias would change the text under it. | No overlap. |

## 4. (c) Break-even maths and the real repeat counts

**Costs.** A path costs c tokens: 37 characters is 11.6 by the repo's own `est_tokens` rule (chars/3.5 + 1), the spec says
about 10; there is no tokenizer in the tree, so every figure is an estimate (**unverified** against the provider's count).
An alias costs a (about 2). Defining it in the same request costs d more (a tag such as ` (=§1)`, about 4), and a one-line
legend L is paid once per request that tags anything (`substring_hoist` uses 60). The client may have compacted the first
mention away, so the definition must travel in the request that uses the alias.

**The definition site is not free to choose.** The client re-sends its history each turn (inferred) and a sent block was
cached as sent. Adding a tag to an old block because a repeat showed up later changes its bytes, and every block after it
is then written at 1.25x instead of read at 0.1x (the standard multipliers are read 0.1x and 5-minute write 1.25x, per
`cache_prefix.py:323-325`; `substring_hoist`'s header calls every gate "causal" for this reason). So block i may depend on blocks 0..i only. "Tag a path only if it will repeat" needs the
future and is **unreachable**; the reachable policies tag at the Nth mention, whether or not another comes. For a path
seen k times: lookahead net = max((k-1)(c-a) - d, 0); policy mN net = (k-N)(c-a) - d when k >= N. A memo keyed on one
block's own hash is wrong, because the rewrite depends on the entities seen earlier; the key is a chained hash
(h_i = H(h_(i-1), block_i)). A table in the uncached tail avoids the prefix problem and moves the cost: it is billed
fresh on every request, while the mentions it shortens mostly bill at 0.1.

| Path cost c (a = 2, d = 4) | lookahead (unreachable) | m1 | m2 | m3 | tail legend, tokens | tail legend, dollars (read ratio 0.1, assumed) |
|---|---|---|---|---|---|---|
| 6 tokens | 3 mentions | 3 | 4 | 5 | 4 | 27 |
| 10 tokens | 2 | 2 | 3 | 4 | 3 | 19 |
| 13 tokens | 2 | 2 | 3 | 4 | 3 | 17 |

**Real repeat counts (observed).** `scripts/entity_coref_ceiling.py --ref 3576570ce557988adbd941e6917a7d12c113d927`, two runs
byte-identical. Net is a share of the corpus's estimated tokens. `each` reads every unit as its own session, `one` joins a
whole corpus into one session (an extreme upper bound on repeats).

| Corpus (proxy for) | Units, tokens | Path mentions, distinct | Paths seen 1 / 2 / 3 / 4+ | lookahead | m1 | m2 | m3 |
|---|---|---|---|---|---|---|---|
| docs, each (user prose) | 132 docs, 519,379 | 962, 761 | 620 / 102 / 24 / 15 | +0.17% | **-0.31%** | -0.03% | -0.01% |
| docs, one session | 1, 519,323 | 962, 424 | 244 / 85 / 36 / 59 | +0.62% | +0.43% | +0.32% | +0.24% |
| commit messages, each (assistant prose) | 12 windows, 34,092 | 44, 40 | 37 / 2 / 1 / 0 | +0.10% | **-0.33%** | -0.01% | -0.01% |
| commit messages, one session | 1, 34,087 | 44, 34 | 25 / 8 / 1 / 0 | +0.24% | -0.06% | -0.08% | -0.01% |
| diffs, each (**tool_result**) | 4 windows, 414,842 | 1,090, 302 | 119 / 66 / 15 / 102 | +2.15% | +2.04% | +1.61% | +1.34% |
| diffs, one session (**tool_result**) | 1, 414,840 | 1,090, 215 | 59 / 36 / 15 / 105 | +2.43% | +2.38% | +1.98% | +1.67% |

Sensitivity (same pin; reachable policy m1 unless noted): a = 1, d = 2 gives docs each +0.02%, docs one +0.69%, diffs one
+2.69%. a = 3, d = 6 gives -0.64%, +0.16%, +2.06%. `substring_hoist`'s pointer 4, wrapper 5 and legend 60 give -1.97%,
+0.13%, +1.89%, and its lookahead policy gives docs each 0.00%. The directory-prefix unit (`--dirs`) gives docs each
-0.16%, docs one +0.35%, diffs one +0.86%. The favourable cells on session-sized units: a = 1, d = 2 gives docs each m1
+0.02% and m2 +0.03%; with `--dirs`, docs each m3 is +0.03% and m4 +0.04%. **The best reachable editable-text cell anywhere is +0.69%** (docs as one session, m1,
a = 1, d = 2); with the constants above it is at most +0.43%.

**Reading.** 81% of (path, doc) pairs are seen once and 5% (39 of 761) three times or more, so a tag on every first mention
pays for itself only on the few repeaters. The prose proxies are repository docs, which cite paths on purpose; chat prose is
likely sparser (inferred). The one place repeats are dense is diff text, a proxy for `tool_result`, which v1 must not touch.

**Dollars.** Observed in the step-one traffic doc (137,749 calls): 98.2% of input tokens are cache reads and 76.3% of input
spend. A token removed from a cached block is worth about 0.1 of a fresh one on each later turn plus one 1.25 write. The
definition token sits in an earlier block than the mentions it enables, so it is read on more later turns than the tokens it
saves. Example (T = 200 turns, tag at turn 50, third mention at turn 100, weight w(t) = 1.25 + 0.1(T - t)): 8 x 11.25 -
4 x 16.25 = +25 fresh-token equivalents per aliased path per session. That is the whole per-path dollar value of a win.
**Not measured:** the share of a real request that is editable text (inferred small, because tool results dominate), the
share of requests that carry no tools (the ledger has no such column that I found), and real tokenization.

## 5. (d) The hazard, and what can honestly be restored

**Every text the model reads can become a tool argument.** A user text that names a file is an instruction to open it; the
assistant's own narration and the `CLAUDE.md` block name the files it will edit. With `has_tools(body)` true, which is every
agentic request (inferred), every block can become a tool argument, so the surface that is safe to rewrite is empty. A request with no tools has no such hazard, but then
the alias lands in the reply a human reads ("see §3"), which cannot be resolved. An alias the model echoes also reaches the
client untouched and comes back as history, so a literal alias in history must be treated as ordinary text.

**The cost of a leak.** The best realistic cell (docs as one session, m1) nets 2,233 tokens over 424 distinct paths, about
5.3 tokens per path per session. If one failed tool call plus its retry costs F fresh-token equivalents, the layer breaks
even only when fewer than 5.3 / F of aliased paths leak: about 1.8% for an assumed F of 300 (F is an assumption, not a
measurement). **Shadow cannot measure the leak rate**, because in shadow the model never sees an alias; only `on` can, and it
spends real requests.

**What can be restored.**
- *Request path:* nothing. The model cannot call a proxy, and `on_complete(usage)` carries counts only.
- *Response path:* nothing today. `_forward` returns the upstream bytes unchanged on both branches: streamed `aiter_raw()`
  chunks (`app.py:1430`) and the buffered `Response(content=upstream.content)` (`app.py:1488`). A restore would need a
  stateful SSE rewriter that holds back `input_json_delta` fragments across chunk boundaries and swaps each alias for its
  full path before the client sees it. That is a handler change on the decide-path owner's ground (board hard rule 1) and
  it needs an A/B on leak rate first.
- *"The full form stays in the local cache":* in v1 that can only be an in-memory, bounded memo of counts and hashes, a
  measurement aid for an exposure counter (a path in editable text at message i that also occurs in a `tool_use` input at
  message j > i, readable from one request because the client re-sends earlier tool calls; inferred). It is not a recovery.

## 6. Premise checks (survey section 5, point 3)

| Premise | Result |
|---|---|
| There is no wire form for a "reference" | **Confirmed** (section 5): raw relay, usage-only callback. |
| The alias must be defined in the same request | **Confirmed**, and it forces a prefix-causal definition site (section 4). |
| Break-even mention count | 2 for the unreachable lookahead, **3** for the reachable m2, 3 (tokens) and 19 (dollars) for a tail legend, at c = 10. |
| Real repeat counts | Section 4: 81% of paths are seen once; best editable-text cell +0.43% on a one-session upper bound. |
| Decide against `substring_hoist` | Fold into it (section 3). |
| How often a later `tool_use` contains text that exists only in the original | **Not measurable here** (no live traffic, shadow never shows an alias); the counter is defined in section 5 and not built. |

## 7. What would change the verdict

1. A response-side restore in `_forward` (decide-path owner), plus an A/B showing the leak rate is far under the break-even
   in section 5. Without it there is no `on`.
2. Live shadow counters, counts and sizes only, with a whole-path unit added to `substring_hoist`, giving the editable-text
   share and the real repeat counts. That is the cheapest next step and it is not this lane's.
3. **Owner decision requested:** confirm "entity coreference folds into `substring_hoist`; no `entity_coref` layer", so no
   other lane builds a second pointer scheme.

## 8. Not verified

Real token counts (estimates only); real request text; the editable-text share of a request; the no-tools share; the leak
rate; that the provider and each target model treat `§` pointers as intended; that every client re-sends history verbatim
(inferred from the earlier surveys); the corpora are this repository's text, not chat traffic. Only file paths with an extension were measured; the spec also
names functions, variables and classes. From the break-even table, a 6-token name needs 3 mentions (lookahead or m1) to 5
(m3) to net a saving, and shorter names need more, so they are no better candidates (inferred, not measured).

## 9. Reproduce, tests and the mutation check

```bash
python3 scripts/entity_coref_ceiling.py --ref 3576570ce557988adbd941e6917a7d12c113d927
python3 scripts/entity_coref_ceiling.py --ref 3576570ce557988adbd941e6917a7d12c113d927 --alias 4 --define 5 --legend 60
python3 scripts/entity_coref_ceiling.py --ref 3576570ce557988adbd941e6917a7d12c113d927 --dirs
```

**A correction to my own first run.** My first measurement was not reproducible: at the same `--ref` the docs corpus read
400,102 tokens in three runs and 398,572 in a fourth. The cause is unconfirmed (the script ignored git exit codes, so a failed
`git show` read as an empty doc). The script now pins the commit, raises on any non-zero git exit, reads every doc blob in one
`git cat-file --batch`, and fails when it gets a different blob count than names. Two runs at the pinned commit are
byte-identical, and every number in this doc comes from those runs. A second fix: the reachable policies were first clamped at
zero per unit, which hid their losses (a reachable policy cannot know a unit will not pay back); they now show negative.

**Tests (observed).** `cli/assets/gateway/tests/test_entity_coref_ceiling.py`: **8 passed** in 0.64 s, run with
`heavy-run --local` (remote hosts lack pytest). Every expected value is worked out by hand in the file's header. The tests
cover the path pattern (a URL, a bare `v1/ok` and `input/output` are not paths; an absolute path is), the lookahead and
reachable policies without and with a legend, the directory variant, the break-even table, a failed git call being loud, the
blob reader and corpus determinism on a throwaway repository, and the command line printing the pinned sha. **Blast radius:**
nothing imports the script and no file under `app/` changed, so the file's own test is the radius; I ran no other suite.

**Mutation check (observed).** `scripts/entity_coref_mutation_check.py`, run once through `heavy-run --local`: control green,
**11 of 11 mutants killed**, each by the test named for it.

| Mutant (one line broken on a copy) | Killed by |
|---|---|
| first tag one mention late (`k >= m` to `k > m`) | `test_policies_known_answers_without_a_legend` |
| legend paid with no tag | `test_the_legend_is_paid_once` |
| lookahead policy keeps a losing unit | `test_the_legend_is_paid_once` |
| lookahead policy keeps a losing path | `test_policies_known_answers_without_a_legend` |
| a failed git call is ignored | `test_a_failed_git_call_is_loud` |
| a URL counts as a path (the `/` guard removed) | `test_the_path_pattern_keeps` |
| the directory variant aliases the whole path | `test_the_directory_variant` |
| non-markdown blobs are read | `test_docs_reads_every_markdown_blob` |
| read ratio 0.1 to 0.5 | `test_break_even_for_a_ten_token_path` |
| break-even threshold `a + 2` to `a + 9` | `test_break_even_for_a_ten_token_path` |
| sha line not printed | `test_the_command_line_pins_the_sha` |

My first draft of the URL mutant removed `:` from the same guard. I reasoned it equivalent (the `/` before the host already
blocks the match) and replaced it before running; I did not run the equivalent one.

**Not applicable, because no layer exists:** the p95 latency measurement, the kill-switch tests (env and header), the
`Feature(...)` row and the `LAYERS` name. Each of those belongs to the layer a later owner decision might allow.

## 10. Deliverables and process

| File | What |
|---|---|
| `docs/infra-savings/2026-12-21-dead-branch-set-entity-coref.md` | this doc |
| `scripts/entity_coref_ceiling.py` | read-only ceiling, pinned commit, five policies, break-even table |
| `scripts/entity_coref_mutation_check.py` | the 11-mutant check |
| `cli/assets/gateway/tests/test_entity_coref_ceiling.py` | 8 known-answer tests |

Phases run in substance: the step-zero reads, two advisor reviews (the first caught the irreproducible run, the unreachable
definition site, the width of the hazard and three unread boundary sources; the second caught an over-broad verdict line, a citation of a file I had not opened and an
unchecked `var_elision` claim), the tests and the mutation check. The task-support
phases not run as phases are recorded on the board's Process-deviation row, each N/A and not done.
