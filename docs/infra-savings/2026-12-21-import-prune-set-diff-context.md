# diff_context (layer 2 of the import-prune set): step zero, boundary and design

Spec: `2026-12-21-import-prune-set-spec.md` section 2. Survey: `2026-12-21-import-prune-set-survey.md`. This doc is
written before the code; the "Results" section at the end is filled in as the checks run. **observed** means I read
or ran it this session (origin/dev `541459a`, 2026-12-21); **inferred** means I did not check it.

## 1. Boundary: who owns what (step zero)

Siblings named by the brief: `ast_diff` (worktree `layer-ast-diff-4c8903`), `incremental-tools`
(`layer-incremental-tools-add073`), `tool-result-reuse` (`layer-tool-result-reuse-6d8d19`).

- **observed:** all three worktrees are 0 commits ahead of `origin/dev`, with a clean tree. No sibling has code, a
  doc or a tracker to defer to. `git grep` on `origin/dev` for `ast_diff`, `diff_context`, `incremental_tools` and
  `tool_result_cache` under `cli/assets/gateway` matched nothing (positive control: `tokens_avoided` matched three
  files). `gh pr list --state open` shows one PR (#25, the pattern-cache docs); none touches these names.
- **observed:** no gateway module names a file-read tool or reads a `tool_use` input. The tracker below is new.
- **observed (board):** the `ast_diff` session has no row yet; the other two rows describe the plan, not code.
  `tool_result_cache.py` is to own "an identical `tool_use` input with an identical `tool_result` body" (a duplicate
  scan and a deterministic rewrite).

So no sibling covers my mechanism, and I build it. The cut lines, so the three never rewrite the same block:

| A later result for the same call is... | Owner |
|---|---|
| byte-identical to an earlier one | `tool_result_reuse` (not rewritten here; counted as `identical` in `shadow`) |
| changed, Python, and a structural diff would be shorter | `ast_diff`, if it lands (it parses; this layer does not) |
| changed, any text | **`diff_context`**, a line diff |

Two rules make the three composable without talking to each other: text this project authored starts with
`[cheaper ` and is never a diff target and never a base; and a diffed block is never a base. If `ast_diff` lands and
wants the same "earlier block in the same request" tracker, it imports `diff_context.same_call_results` (section 3)
rather than writing a second one.

## 2. What the spec asks for, and what the wire allows

The spec says: keep the last version of each file seen "in the session", send a diff plus "a short reference to the
prior full version", and let the model "request" the full version back.

- The model cannot see a gateway cache, and a proxy runs no tool loop, so "restore on request" has no wire form
  (survey section 4). The only prior version the model can see is **an earlier block in the same request**.
- The client re-sends its own history every turn, so the layer is a pure function of the request: the same two
  blocks give the same bytes on every later turn. Nothing is stored between requests, so the "last version of each
  file seen in the session" is just the earlier tool result still sitting in `messages`.
- So the sound form is: a later `Read` result for the same call as an earlier one, rewritten as a unified diff
  against the nearest earlier result of that call that was itself sent in full.

## 3. Design

**Tracker (shared, importable).** `same_call_results(messages, tool_names)` walks the array once and returns, in
order, one record per `tool_result` whose `tool_use_id` resolves to an earlier `tool_use` with an allowed name. The
key is `(tool name, canonical JSON of the input)`, so `offset` and `limit` are part of the key and no path parsing
is needed. A later read of the same file with different `offset` or `limit` is a different call and is left alone.

**Which tools.** Default allow-list `("Read",)` (Claude Code's file read); `CHEAPER_DIFF_CONTEXT_TOOLS` overrides it.
Other harnesses' names are not known, so nothing else is assumed.

**Base.** For result k the base is the nearest earlier result with the same key that was sent in full. A diffed
block is never a base, so the model never has to apply two diffs in a row. The decision for k reads only results
before k, so `transform(messages[:n])` is a prefix of `transform(messages[:n+m])`. The prefix property is a test.

**Line numbers.** A Read result is `cat -n` form (`     12→text`). One inserted line renumbers every later line, so
a diff of the raw lines would exceed the 40 % limit on every insertion. The layer detects one uniform numbering
format strictly (same width and delimiter, consecutive numbers), compares the content only, and re-renders nothing:
the diff shows exact content lines and the hunk headers carry both numberings. Anything that is not strictly
uniform is compared as raw text. A trailer after the numbered run (a reminder block) is compared as raw lines.

**The diff.** `@@ -a,b +c,d @@` unified hunks, three context lines, built by `difflib` over content lines after
trimming the common head and tail. Lines are split on `\n` only, so `\r`, tabs, trailing spaces and a missing final
newline survive. Output is a pure function of the two texts (no clock, no randomness, no wall-clock abort); work is
bounded by a size cap (lines and characters), and a result over the cap is sent in full.

**What the model sees.**

```
[cheaper diff_context v1: this result is the same call as tool result toolu_01A with the changes below. Lines not
listed are unchanged. Hunk headers give old (that result) and new (this result) line numbers. Take text for an edit
from the + and context lines here, or from that result for lines not listed.]
@@ -12,5 +12,6 @@
 context
-removed
+added
```

**Exact-match hazard (survey section 4), and how it is closed.** The model edits by copying `old_string` from text it
was shown. Unchanged lines are the earlier result's lines, byte for byte; changed lines are the `+` lines, byte for
byte, with no prefix to strip. Before a block is replaced the layer applies its own diff to the base and requires the
result to equal the real later content exactly; a mismatch sends the block in full (`skip:self_check`). The test
suite repeats that check with tabs, trailing spaces, CRLF and a missing final newline, and takes an `old_string`
from the reconstruction and requires it to occur in the real file. **Not verified:** that a model reading this format
copies correctly. That needs real model traffic, which is why the layer ships off and `shadow` comes first.

**Gates (each is a counted skip reason).** Not Anthropic Messages; `context_management` on the body (the provider can
clear the base, leaving a diff with nothing to point at); thinking requested or any thinking block in history (see
below); `is_error`; content that is not one plain text block; first occurrence; identical to the base; change over
40 %; diff not shorter than the block by at least a margin; size cap; self-check failed; a `[cheaper ` block.

**Provider fact behind the thinking gate (observed in the docs this session, "Tool use with prompt caching", section
"Changes that can also cause a 400 error"):** on models with preserved thinking, editing an earlier message also
invalidates the thinking blocks after the edit, and a request that sends those blocks back can get a 400. This layer
rewrites earlier messages, so it stands down whenever thinking is in play. How much traffic that excludes is not
measured (the store keeps no thinking flag); `shadow` counts `skip:thinking`.

## 4. What is built, what is not

Built here: `cli/assets/gateway/app/diff_context.py` (library), `cli/assets/gateway/tests/test_diff_context.py`,
`scripts/diff_context_replay.py` (a read-only ceiling measurement over this repo's own `git log`) and this doc.
Delivered as a patch plus cover note, not applied: the `layer_kit.LAYERS` name and the three tests that pin that
tuple, the `features.py` row, and the `more_layers.apply_more` stage. Not touched: `app.py`, `router.py`,
`fingerprints_*`, effort code, `tagline.js`, `dashboard.html`, `delta_context.py`.

## 5. Results

Everything below ran through `heavy-run --local` on this Mac on 2026-12-21 (the first attempts expired at "NOT RUN"
because swap stayed above the 8 GB start limit for 47 minutes; they are not counted). Each job worked on temp copies, so the
working tree was never edited. The job scripts are in the shared notes folder, not in the repo.

**Tests.** `test_diff_context.py`: 64 passed (commit `58d19e4`). With the registration patch applied to a copy of
`origin/dev`, the seven files listed in the cover note: **201 passed**, with the features store pointed at an absent
file (see the next paragraph for why that matters).

**One red test that is not this change's.** With the home store as it is, `test_layers_endpoint.py::
test_the_body_shape_and_defaults` fails (`{'hoist': 'on'} != {'hoist': 'off'}`, line 61). Observed, in this order:
(1) it fails identically on a pristine export of `origin/dev` with no patch and none of my files, run alone and in
order, so it is not caused by this work; (2) `~/.cheaper/features.json` holds `{'hoist': 'on'}` (mode 0600, last
written Dec 20 23:00, not by this lane: its first run was at 23:34); (3) pointing `CHEAPER_FEATURES_FILE` at an absent
file turns that test green on pristine `origin/dev` (7 of 7) and the patched seven-file run green (201 of 201).
Inferred, not shown: that a test or a person on this Mac wrote the file; the `rig` fixture of that test does not
redirect the store. I did not delete the file (it is the operator's setting as far as I can tell) and did not edit the
test. Anyone running the gateway tests on this Mac sees the same red until the file is removed or the fixture redirects
the store: a one-line fix for the owner of `test_layers_endpoint.py`.

**Red-green-red.**
- The stage test (`test_more_layers_diff_context.py`) against the UNPATCHED tree: 6 failed, 1 passed (the
  off-by-default test, which holds either way).
- Mutation check, 26 mutants of `diff_context.py` each applied to a fresh copy with the unmutated copy green first:
  **25 killed, 1 equivalent.** The equivalent one is M25, removing the `text == base_text` fast path: the later
  all-equal check returns the same verdict, and a probe of six pairs (identical text raw and numbered, one-line edit
  raw and numbered, empty, one character) gave the same six verdicts with and without it. It is kept as a fast path.

| Mutant | First test that went red |
|---|---|
| change limit 0.40 to 0.99 | `test_the_forty_percent_boundary_is_strict_greater_than` |
| self-check off | `test_a_wrong_diff_is_caught_by_the_self_check_and_the_block_goes_in_full` |
| numbering never stripped (22 red) | `test_a_small_edit_to_a_numbered_read_gives_a_short_diff` |
| a diffed block becomes a base | `test_a_diffed_block_is_never_a_base` |
| thinking gate off, and history check off | `test_request_level_stand_downs`, `test_a_thinking_block_in_history_stands_the_layer_down` |
| `context_management` gate off | `test_request_level_stand_downs` |
| key ignores the input | `test_a_different_offset_is_a_different_call_and_is_not_diffed` |
| foreign `[cheaper ` block not skipped | `test_another_layers_block_is_never_a_target_or_a_base` |
| shadow applies the edit | `test_shadow_records_the_decision_and_never_changes_the_request` |
| string or block result loses `cache_control` | `test_cache_control_on_a_string_result_is_kept`, `test_untouched_messages_are_the_same_objects_and_cache_control_is_kept` |
| hunk header off by one (32 red) | `test_a_diffed_block_is_never_a_base` and 31 more |
| split on `splitlines` (CR lost) | `test_crlf_and_final_newline_survive` |
| odd ids allowed, work budget off, shortness gate off | `test_an_id_with_odd_characters_is_never_put_in_the_notice`, `test_the_per_request_work_budget_is_deterministic`, `test_a_small_block_is_not_worth_a_diff` |
| errors or non-text not skipped, provider gate off | `test_errors_non_text_and_other_shapes_are_skipped`, `test_another_provider_and_a_malformed_body_are_left_alone` |
| kill header ignored | `test_the_kill_switches_beat_on` |
| memo ignores the text, default tools widened, size cap off | `test_the_forty_percent_boundary_is_strict_greater_than`, `test_the_tool_allow_list_is_configurable_and_defaults_to_read`, `test_a_block_over_the_size_cap_is_sent_in_full` |
| the caller's body edited in place | `test_the_second_read_is_diffed_and_the_first_is_untouched` |

**Latency (measured, this Mac, `diff_context.decide` alone, cold memo).** A 3,600-line numbered file with three
scattered one-line insertions: 4.7 ms. The worst inputs for `difflib` at the 3,990-line cap: 18.2 ms (random lines
from a 150-line vocabulary, about 26 copies each), 8.1 ms (97 lines each just under the "popular" threshold, shuffled),
0.5 to 6 ms for the rest. All are far inside `LATENCY_BUDGET_MS` (200 ms) and three of them are asserted in the suite.
The bound is structural: with `autojunk`, no line has more than about n / 100 candidate matches, so the work is at most
about n**2 / 100 steps at the 4,000-line cap. This is `decide` only; the per-request overhead is the sum over
re-read pairs, capped at 2,000,000 characters of diff attempts, and is recorded as `overhead_ms` on every event.

**Ceiling, from this repository's own history (`scripts/diff_context_replay.py`, no transcripts).** 152 consecutive
version pairs of up to 80 files under `cli/assets/gateway/app`, `cli/assets/gateway/tests`, `cli/src` and `cli/test`,
each rendered in `Read` format and run through `decide`:

| | |
|---|---|
| pairs | 152 |
| sent as a diff | 136 (89.5%) |
| fell back to the full block (over 40%) | 16 |
| characters of the later block saved, over all 152 | 82.5% |
| median diff size as a share of the block, when diffed | 9.0% |

This is the saving PER RE-READ of a changed file, and nothing more. A commit often bundles several edits, so a model's
single edit is smaller, which would raise the share. The re-read RATE, how often a session reads a changed file again
inside one request, is unknown: the event store keeps no tool name or path. `shadow` counters
(`diff_context.shadow` and the `candidates` count in the event detail) on real traffic are how to learn it. A saving
per re-read of 82% means nothing for the bill until that rate is known.

**Not verified.** That a model reading this format copies `old_string` correctly from it (the byte-exactness of what
it is shown is tested; its behaviour is not). Any real traffic, any dollar figure, the share of requests excluded by
the thinking stand-down, the cache effect of the first `on` request in a warm session, tool names other than `Read`,
and a tool result that is not plain text. Reviewer, reviewer-qa, UAT and the auditor phases of the lock-step were not
run (a Process-deviation row on the board says so).

**Decisions for the owner.** (1) Land the registration and stage patch (cover note
`2026-12-21-import-prune-set-diff-context-registration.md`), after this PR. (2) Whether `shadow` may run on real
traffic first; it records counts and sizes only. (3) Whether the thinking stand-down is acceptable, since a thinking
session never gets this layer. (4) The home-store fixture above.
