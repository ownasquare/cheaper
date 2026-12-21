# Layer `sig_cache` (array-truncation set, spec section 2): step zero and boundary

Written 2026-12-21 (board time) in worktree `layer-sig-cache-b308b5`, cut from `origin/dev`; the numbers below were run at
`8a6b2b7`. Spec: `2026-12-21-array-trunc-set-spec.md` section 2. Survey: `2026-12-21-array-trunc-set-survey.md`
(sections 1, 4, 5 and 6). **observed** = read or run in this thread, with the command or page named; **relayed** = a
sibling doc, a PR body or the board says it and I did not re-check; **inferred** = reasoned, not checked. No session
transcript and no harness history was read (survey section 5); every number is a ceiling on fixtures built from this
repository's own files and real `git` output, never a measurement of traffic.

## 1. Verdict

**No layer code. This is a boundary doc, a read-only ceiling script and its known-answer tests.**

* The spec's form ("session-level", "only the function name is sent") cannot be built (section 2). The only sound form
  is inside one request and prefix-causal: the first occurrence of a head stays full, a later identical head becomes a
  short plain-text pointer to text the model can see earlier in the same body.
* That form is worth at most **0.94% of a request's tokens (net of pointers and the legend)** on the most repetition-friendly fixture, **0.23%** (gross: repeated-head tokens before any pointer cost) if the
  whole repository were one request, and **0 once the exact-match edit hazard is applied**: in every fixture each
  tool result in which a Python head repeats is a result the model can copy an edit from (section 5).
* Signature-aware keying, the only slice the spec leaves to this layer, finds **0 extra repeats** beyond exact text on
  every fixture, and multi-line heads are 4.1% of heads (section 4). The mechanism itself belongs to
  `substring_hoist` (PR #54), and whole-file re-reads to `ast_diff` (PR #44).
* What would reopen it is one number that only live shadow counts can give (section 8). It does not come from this lane.

## 2. Premise checks (survey section 4)

**2.1 "Session-level" fails, and the reason is in the provider's own docs.** observed: `hoist.py` and `cache_prefix.py`
keep bounded per-session state (`SessionState`, `MAX_SESSIONS`), so a gateway can remember a session; relayed (six-layer
feasibility doc, section 4): the harness resends the whole transcript every call with the original bytes. So a pointer
into what the gateway remembers refers to text the current request no longer contains. A gateway-side "already sent"
flag would shorten the first occurrence on the very next call, move the cached prefix and leave the model a pointer to
text it does not hold. Provider page "Prefix checks on thinking blocks" (read this session,
platform.claude.com/docs/en/build-with-claude/preserved-thinking/prefix-checks), paraphrased: the check fails when
`system`, `tools` or an earlier message differs from what existed when Claude produced a thinking block; each block is
compared with what its own signature recorded about what came before it, and the previous request plays no part; JSON
key order and `cache_control` markers do not count. So a rewrite is safe only when block i's output depends on block i
and on the blocks before it, never on a later block and never on state that differs between call N and call N+1.

**2.2 A hazard the survey does not name: changing what was already sent.** observed, paraphrased, from the same page and
from "Change tools or instructions without failing the prefix check" (its sections on shortening old results and on
libraries, proxies and gateways): a result or image may be shortened before it is first sent, but shortening, clearing
or re-encoding one that was already sent makes the thinking after it invalid; a change affects only the thinking that
follows it; a gateway's rewrites change the caller's history, the caller may not be able to see or fix them, and the
page says to test with `prefix_mismatch_behavior` at `"error"`; and a release that changes the system prompt or tools
is a change in conversations already running. With no setting, a failed check is a 400 on Fable 5.2, Mythos 5.2 and Mythos 5.1, and
may be a 400 or no error on Fable 5.1, Opus 5.5, Sonnet 5.5 and Haiku 5.5. inferred: a rewrite is safe only if it is
applied from the first send of a block and never changes afterwards, and a release that changes a rewrite is the same
kind of change. Flipping the mode, sending `x-cheaper-layers-off`
on one request (spec section 8 requires a per-request kill switch), changing the pointer text in a release, or a restart
that loses memo state would each change bytes the provider saw before a thinking block. `cache_prefix.py` keeps the same
rule for its one rewrite (its docstring: a str becomes a one-block list only when the body holds no thinking block at
all). Every layer in this batch that rewrites the body (`array_trunc`, `comment_promote`, `paren_reduce`) and
`substring_hoist` needs it: skip when the body holds a thinking block, or make the switch inert for history already
rewritten. For the owner: the spec's kill switch and its rewriting layers conflict for sessions that think. A hand-over
note for those lanes is in the shared notes folder (`sig-cache-prefix-toggle-hazard.md`).

**2.3 "No provider accepts a block by reference" (relayed, `cache_prefix.py` docstring) is too broad and still right for
this purpose.** observed (Files API page), paraphrased: a `document` or `image` block can take `{"type":"file",
"file_id":...}`; file content used in a Messages request is billed as input tokens; uploaded files are visible to the
whole workspace and are not eligible for zero data retention. A reference form exists for documents, bills in full and
cannot name a function head inside tool-result text. The pointer has to be plain text the model reads and trusts.

**2.4 The tool name is joinable, but the gateway does not do it yet.** observed: the provider page "Handle tool calls"
says a `tool_result` carries a `tool_use_id` naming the `tool_use` block it answers, and repo fixtures use
`{"type": "tool_use", "id", "name", "input"}` (`test_layer_kit.py:212`, `test_layer_shadow_route.py:123`). `git grep -n
tool_use_id` over `cli/assets/gateway/app` matches nothing, so a default-deny allowlist by tool name is new code.

## 3. Boundary with the pointer siblings (survey section 1)

observed 2026-12-21 at `origin/dev` `c031cae`: `git grep -il -F` over `cli/assets/gateway` and `cli/src` matches 0 files
each for `substring_hoist`, `string_intern`, `fragment_cache`, `boilerplate_extract` and `sig_cache`; the control
`hoist` matches 20. So **nothing that tracks repeated text has landed**, and there is no tracker to import. Two open PRs
hold the nearest code (read with `gh pr view`, not checked out, nothing copied):

* **#54 `substring_hoist`** (head `2a6bfcfe`, open): an inline online dictionary, "defined once at its first use", whose
  rewrite of block i depends only on blocks 0..i; `tool_result` text is treated as the quoted zone and rewritten only if
  the operator names it. Its body (relayed) says eight later specs, `sig_cache` among them, propose the same mechanism
  and asks the owner to choose one. That is the mechanism this spec asks for, and it was specified and built first.
* **#44 `ast_diff`** (open): a later `tool_result` that re-reads a Python file already read in the same request is
  replaced by the changed definitions plus markers for unchanged runs, rebuilt byte for byte. That covers my
  "read, edit, read again" case (S2 below), signatures included.

Slice left to `sig_cache` by the survey: signature-aware keying (a function head found with stdlib `ast`, so a head
spread over several lines, or reformatted, still keys equal). Section 4 measures what that adds. Answer: nothing on
these fixtures.

## 4. Measurement (ceiling on fixtures; `scripts/sig_cache_ceiling.py`, tests `test_sig_cache_ceiling.py`)

Method, observed: the script reads this repository's 102 tracked `.py` files (at `8a6b2b7`, before this lane's script and test were added) and runs real `git grep`, `git show` and
`git log -p`; it builds five "requests" in the shapes the tools print (`cat -n` with an arrow, `path:line:text` for grep,
unified diff), strips the prefixes, finds complete function heads (a head counts only when `head + body` parses, so a
head truncated by a diff hunk header does not), and applies the rule **first occurrence full, each later identical head a
pointer**. Tokens are estimated, not counted: no tokenizer exists in the gateway. HI is `layer_kit.est_tokens` (3.5
chars/token, deliberately high); LO is 4.5. The pointer is the literal text `def name(...)  # signature as above`, and
the one-time legend that explains it (about 30 tokens) is charged once per request. A pointer that is not shorter than
its head saves 0, never a negative.

Whole repository as one request (the loosest bound): 2,356 heads, 2,241 distinct (95.1%); 97 are multi-line (4.1%);
heads are 7.61% of the source tokens (LO). Repeated heads would be 996 LO tokens = **0.228%**; 211 of those sit
inside a single file. The commonest repeats are small local helpers, not signatures worth a pointer
(`def handler(request):` 14 times, mostly in `test_forward_usage.py`; `def work():` 6 times, all in `app.py`;
`def __init__(self):` 6). The average head is 14.1 tokens LO, 18.1 HI.

| Request (constructed from real output) | Tokens (HI) | Heads | Repeats | In which tools | Net saved (HI) | After the legend | Share of the request |
|---|---|---|---|---|---|---|---|
| S1 read two modules, then `git grep` for every `def` in both | 14,816 | 93 | 35 | Grep 33, Read 2 | 142 | 112 | 0.76% |
| S2 read one module, then read it again (whole file twice) | 5,316 | 10 | 5 | Read 5 | 66 | 36 | 0.68% |
| S3 read a module, then three `git show` diffs of it | 5,376 | 11 | 6 | Bash(git) 6 | 69 | 39 | 0.73% |
| S4 one `git log -p` of one module | 5,421 | 25 | 0 | none | 0 | 0 | 0% |
| S5 eight reads, three def greps, two `git log -p` | 42,788 | 198 | 87 | git 44, Grep 34, Read 9 | 434 | 404 | 0.94% |

LO estimates give the same shares to within 0.02 points. `min pointer` (`def f(…)`, the smallest text that still names
the function) raises the S5 net from 434 to 943 and S1 from 142 to 350; the ceiling then is about 2% of S5, and it needs
the model to read a bare `(…)` as "same as above" with no comment, which nothing here can show (inferred, unverified).

Controls (the numbers come from the script run; the tests that pin them had not run when this was written, see section 11): the scanner finds 5 heads in `more_layers.py` where `ast.walk` counts 5 (a test pins it); S2
repeats exactly the 5 heads it should; S4 reports 0 and still inspected 25 heads; a changed signature is not a repeat, the stale-pointer case, which only the unrun test covers; the AST key lifts 0 tokens on every
fixture. That last 0 is partly by construction: the fixtures show the same source through different tools, so the text
agrees. Real lift would need the same function printed with different spacing or comments, and then the file did not
change, so the cost-benefit is the same as for exact text. Cost: the whole scan of S5 took 7.4 ms, S1 4.3 ms, one run
each on this Mac (not a p95; no layer exists to put under `layer_kit.timed`).

## 5. The exact-match edit hazard, by tool (default-deny)

A harness edits by exact string match on text the model copied from a result, and the gateway runs no tool loop, so
"the full signature remains in the local cache" (spec 2.2) gives the model nothing: it cannot ask for it. A shortened
head is therefore a head the model may copy into an `old_string` that no longer matches, or into new code where the
pointer is a syntax error (`def f(...)` does not parse; observed with `ast.parse`). The failure is loud and costs a
turn, which is more than the 4 to 13 tokens a hit saves in section 4 (net divided by repeats, S1 to S2). Rewrite only results of tools that cannot be the basis of an
edit, by an allowlist in code, never a denylist.

| Tool result | Python heads repeat here | Can be an edit basis | Verdict |
|---|---|---|---|
| Read | yes, whole files | yes. Claude Code's Edit requires a prior Read in the conversation (observed: that tool's own description in this session; other harnesses unverified) | deny |
| Grep | yes, one `path:line:text` line per head | yes, a one-line head is a natural `old_string` | deny |
| Bash | yes: `cat`, `sed -n`, `git diff`, `git show`, test output with source lines | the command text is in the earlier `tool_use` input, but telling a read from a listing is a shell parser's job | deny |
| Edit, Write results | an echo of the edited region | yes | deny |
| Task, WebFetch, WebSearch | possible, as prose with code | not against the user's files, but a pointer copied into written code breaks it | candidate allowlist, no fixture, unmeasured |
| MCP tools (`mcp__*`) | unknown | unknown | deny: a name not in the allowlist is denied |

Every repeat in every fixture in section 4 sits in the first four rows, so the rewritable share is **0** there. The
candidate row is the only zone left and the survey's own premise names it: the share of repeated heads in it is
unknown and only shadow counts split by tool name can say.

## 6. Economics

A head averages 18.1 HI tokens and the readable pointer costs 76% of that on S5 (1,104 of 1,445), so a hit nets about
5 tokens on S5 (10.8 with the smallest pointer), and the 30-token legend needs 6 hits (3) in one request to pay for
itself.
S1 has 35 hits and still nets 112. Where a removed token would have been a cache read, it is valued at the cache-read
rate, which the board's step-one numbers (relayed: cache reads are 98.2% of input tokens and 76.3% of input spend; a
full-price count overstates a cached saving about 9.7x) put far below the token share. Dollars are not computed here
because no layer exists to log them.

## 7. Decision

1. **No `sig_cache` layer.** Not built: the library, the `Feature` row, the `LAYERS` name, the relaxed pins, the
   `apply_more` stage and the kill-switch tests do not exist, so the survey's collision rules (its section 3) never
   come into play.
2. **The mechanism is `substring_hoist`'s** (PR #54) **and the re-read case is `ast_diff`'s** (PR #44). If the owner
   picks one repeated-text mechanism, a Python head is one more unit it may key on; nothing in this lane has to ship
   for that.
3. **Delivered:** this doc, `scripts/sig_cache_ceiling.py` (stdlib only and read-only: it runs `git` and writes
   nothing) and `cli/assets/gateway/tests/test_sig_cache_ceiling.py` (11 known-answer tests, expected values counted
   by hand). The tests belong to the instrument, not to a layer: they show the script can say "repeat" and "no repeat".
4. **Survey section 6 against this outcome:** the step-zero doc and tests that fail without the change (for the
   instrument), yes; a mutation check, section 11; kill switches, p95 through `layer_kit.timed` and the prefix-stability
   byte test, not applicable because no code rewrites a request. The prefix-causal property holds by construction of
   the rule measured here (a block's result is a function of the blocks before it), but it is not run against a
   rewrite, because none exists.

## 8. What would reopen it

A shadow run of `substring_hoist`, or a counter of about 20 lines in a shadow stage, that splits repeated Python heads
by tool name (counts and sizes only) and shows them in the allowlisted tools at **1% of input tokens or more** over at
least 1,000 requests. The 1% is my proposal, not a rule; the owner may move it. The work is then small and half done:
`scan_heads` in the script is tested, and what is left is a key function for the owner's chosen tracker, the tool
allowlist from section 5, net accounting at the cache-read rate and the skip-on-thinking rule from 2.2.

## 9. Mutation check and unverified

Mutation check of the instrument: recorded in section 11.

**Unverified:** repetition and path length in real traffic; whether a model reads `# signature as above` or a bare
`(…)` as "same as above" and does not copy it into code; real token counts (estimates only); dollars; whether any
other harness's edit tool requires a prior read; Python heads in Task, WebFetch and WebSearch results; non-Python
languages (the spec makes them a no-op); and the cost of a gateway restart in the middle of a session.

## 10. Files and what this touches

`scripts/sig_cache_ceiling.py`, `cli/assets/gateway/tests/test_sig_cache_ceiling.py` and this doc. No edit to `app/`,
`layer_kit.LAYERS`, `features.py`, any pin, `apply_more`, `app.py`, `router.py`, `fingerprints_*`, `metrics.py`, the
tagline or the dashboard. To reproduce section 4, run `python3 scripts/sig_cache_ceiling.py` from the repository root
at `8a6b2b7`; later commits move the file-based numbers.

## 11. Test and mutation record

**Proof of record (observed 2026-12-21 about 02:32 PT): pytest through `heavy-run --local`, one job, exit 0, peak memory
70 MB.** Command inside the job: `python3 -m pytest cli/assets/gateway/tests/test_sig_cache_ceiling.py -q` on a scratch
copy of the tree, first unmutated, then once per mutant of `scripts/sig_cache_ceiling.py`, then restored. Unmutated:
**`11 passed in 0.03s`**. Restored: **`11 passed in 0.03s`**. All 9 mutants were killed by their named test, none
survived (9 KILLED lines, 0 SURVIVED lines in the log). An earlier plain-function hand-run, which is not pytest, gave the
same table; this run replaces it as the proof.

| Mutant | Named test that went red | pytest summary for the mutant |
|---|---|---|
| M1 drop the `max(..., 0)` clamp | `test_a_pointer_that_is_not_shorter_than_its_head_saves_nothing_not_a_negative` | 1 failed, 10 passed |
| M2 never remember a head | `test_first_occurrence_stays_full_and_each_later_one_nets_the_hand_counted_saving` | 3 failed, 8 passed |
| M3 key heads by name only | `test_a_changed_signature_is_not_a_repeat_negative_control` | 2 failed, 9 passed |
| M4 heads limited to one line | `test_scan_finds_single_line_async_and_multi_line_heads` | 2 failed, 9 passed |
| M5 grep prefix not stripped | `test_prefix_strippers_known_answers` | 1 failed, 10 passed |
| M6 legend never charged | `test_first_occurrence_stays_full_and_each_later_one_nets_the_hand_counted_saving` | 1 failed, 10 passed |
| M7 every head counts as a repeat | `test_no_repeats_means_zero_and_a_stated_zero_is_not_an_empty_scan` | 6 failed, 5 passed |
| M8 AST key made as strict as the text | `test_only_the_ast_key_sees_a_reformatted_signature` | 1 failed, 10 passed |
| M9 parse gate always passes | `test_scan_rejects_a_truncated_head_and_a_non_def_that_looks_like_one` | 3 failed, 8 passed |

Mutants that turn several tests red (M2, M3, M4, M7, M9) break a rule more than one test reads, which is expected. The
control for the run itself: the unmutated baseline is green first and the restored copy is green last, so a red in
between is the mutant's.

Not covered by a mutant: the 30-token legend text, the minimum-pointer variant, and the corpus and scenario builders,
which read the repository and `git` and are not tested here.

**CI adds no result of record, and says so (observed 2026-12-21 at `aa6ebce`).** This PR's Linux run `50779832837` fails
at the CLI test step on exactly one test, `not ok 462 - no script spawns a LITERAL interpreter name`, and skips the
gateway pytest step; `dev` run `50772772223` has the same single failing name and the same step conclusions (the two
failing-name lists were diffed: identical). The Windows launcher job (run `50779823620`) fails on the same test, 7 passed and 1 failed, as
`dev` run `50772772211`. This PR changes no JavaScript file. The pytest log above is therefore the only execution of
these tests.
