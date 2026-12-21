# `error_template` (multi-line set, layer 2): step zero, boundary and premise checks

Spec: `2026-12-21-multiline-set-spec.md` section 2. Survey: `2026-12-21-multiline-set-survey.md`. Written 2026-12-21
(Pacific) against `origin/dev` `b180b97`, the tip I cut my worktree from. **observed** = I read it or ran it this
session; **relayed** = a sibling doc says it and I did not re-run it; **inferred** = reasoning, no control run.

## 1. Result

**A slice remains, and it is narrower than the spec reads.** No sibling covers "the same error shape again, with
different paths, ids and numbers, in a different tool result". I build a pure, shadow-first library and wire nothing.
Two of the brief's own rules (decide once on first sight; keep the newest error in full) shrink what it can act on
to almost nothing (section 4, premise 3), and the provider's prefix check, which I read on the provider's page, makes
it stand down on any request that uses thinking (premise 7). That is a result; the owner decides whether to relax a rule.

**Read in full:** the spec, the survey, `layer_kit.py`, the fragment-set spec and its survey (sections 2 and 4.5),
the constant-propagation spec (section 4), the `tool_compress` boundary doc, the `nonllm_compress` feasibility doc,
the `substring_hoist` layer doc, the `tool_result_reuse` doc and the `request_collapse` feasibility doc.
**Not read:** `substring_hoist.py` and `app.py`; `more_layers.py` and `features.py` for their shape only (section 11).

## 2. Module-name check (observed)

On `origin/dev` the files `error_template.py`, `boilerplate_extract.py`, `fragment_cache.py`, `tool_compress.py`,
`request_collapse.py` and `tool_result_reuse.py` do not exist (`git ls-tree -r` over the tip, one grep each, count 0).
A scan of 267 local and remote refs (at `42e93da`) found no `app/error_template.py` on any of them; the positive control, `app/layer_kit.py`,
matched 226 refs. So nothing can be imported from `dev`, and the siblings below are read from their own branches.

## 3. Boundary, row by row (observed unless marked)

| Neighbour | State | What it owns | Verdict for `error_template` |
|---|---|---|---|
| `boilerplate_extract` (fragment set) | no module, no ref, no worktree, no board row of its own; the fragment survey calls it "a strict duplicate of `substring_hoist`'s mechanism" (relayed) | blocks seen more than twice become a session table | I build no table. A block that repeats BYTE for byte is not mine. |
| `substring_hoist` (AST set) | library on `origin/claude/layer-substring-hoist-850bc5`, 10 commits ahead, shadow-first, unwired | exact repeated units (paragraph 160 chars, line 48, directory prefix 32), an opaque `§n§` pointer, online and causal, the `tool_result` zone off in `on` | Exact units are theirs. Mine is a block whose lines differ in a few variable fields, so no exact unit covers it, and the form is a plain-language reference, not an opaque pointer. |
| `tool_result_reuse` (`tool_result_cache.py`) | one local commit `8ce66b1` plus an untracked doc, not pushed | the SAME call with the SAME result becomes a one-line pointer | A result identical to an earlier one is theirs. I skip it and count it apart (`skip:identical`). |
| `tool_compress` | boundary doc on `dev` (`8cf4058`), no module | nothing: it defers to `nonllm_compress` | Nothing to import. |
| `nonllm_compress` (layers3) | doc only, `origin/wt/nonllm-compress` `fe7e108` | shortens ONE result (head, tail, error-looking lines), first send only, stands down on thinking-checked models | A different axis: inside one result, not across results. I take its design points (section 4) and run before it, since a block I shorten falls under its floor. |
| `fragment_cache` | boundary doc plus a measurement script, `origin/wt/fragment-cache` `970f9e8` | the stable head of the request | No overlap: it is not about tool results. |
| `request_collapse`, `dup_line`, `ws_norm` | `request_collapse`: a feasibility draft in a sibling worktree; the other two: not landed | whole requests; runs of identical lines in a block; whitespace | No overlap. |

**Rule applied:** the earlier spec owns the mechanism. The mechanism here (a model-readable back-reference, decided at
first sight) is not in any of them, so the layer is not folded into one. The slice is a template with variable fields.

## 4. Premise checks (survey section 4, each settled or marked)

| # | Premise | Result |
|---|---|---|
| 1 | The model cannot dereference a reference it was not shown | **Settled by design.** The only sound form points at an earlier block of the SAME request, and that block is always sent in full (it is the first occurrence, which is never rewritten). The reference is a sentence the model reads, not a token: it names the earlier `tool_use_id` and lists exact substitutions (`"a.py" -> "b.py"`). Before a block is rewritten the library rebuilds the original from the earlier block and the list and compares; a mismatch leaves the block alone (`skip:not_reconstructable`). |
| 2 | Decide once on first sight, memoize | **Needed, and stronger than the survey says.** A later request resends the client's FULL history, so a block's rewrite must be the same bytes every time. The memo stores a decision only, keyed on session, `tool_use_id` and a digest of the content, never the text; the rewrite is rebuilt from the body each time. A block with no memo (first seen in history, or after a restart) is left in full. `shadow` writes no binding memo. |
| 3 | Keep the newest error in full; skip `is_error` on the latest turn | **These two rules shrink the reach to parallel results (inferred, derived below).** |
| 4 | Find paths, ids and timestamps without a model | **Settled.** Regex classes: ISO timestamp, clock time, UUID, `0x` address, long hex id, path-shaped token, quoted string up to 80 characters, digit run. An over-broad mask costs savings, never correctness, because of the rebuild check in row 1 and the net gate (80 tokens). |
| 5 | Never touch a `tool_use` | **Settled by construction:** only `tool_result` blocks of USER messages are read for rewriting; `system`, `tools`, assistant turns, thinking blocks, images and documents are never copied or edited. |
| 6 | The spec's threshold, three occurrences | Kept: a block is rewritten only when at least two EARLIER blocks of the same body share its skeleton. |
| 7 | A rewrite the layer does not repeat later | **Observed, and it changes the default.** A thinking block is bound to the prefix it was produced after, so a block this layer rewrote and then sends in full (a gateway restart, a mode flip, a client that compacts) counts as a changed earlier message: the thinking after it is invalid, a 400 on Fable 5.2 and Mythos, possible on Opus 5.5, Sonnet 5.5 and Haiku 5.5. The memo lives in process memory, so a restart forgets it. In `on` the layer therefore stands down when the request enables `thinking` or the history holds a thinking block, unless `CHEAPER_ERROR_TEMPLATE_ALLOW_THINKING` is set; `shadow` still counts and records `thinking_in_play`. A sibling sample (relayed) found thinking in 99.8% of calls, so on that traffic the reach may be near zero. |

**The derivation for row 3.** The gateway sees a `tool_result` first in the LAST user message, where it is also the
newest block. A block not rewritten at that moment is part of the prefix the provider has already seen; rewriting it
on a later request moves the prefix, and on a thinking-checked model that has already produced a thinking block it
can fail the request (**observed**, the provider's page "Prefix checks on thinking blocks", read 2026-12-21: the check fails if an
earlier message "changed after Claude produced a block", and it compares what the gateway sent). So each block has ONE decision point, its first send. "Keep the newest in full"
therefore means "decide full at the only decision point", and "skip `is_error` on the latest turn" removes the
other likely class (a failing shell command usually returns `is_error`). What remains is a result in the latest user
message that is not the last error-shaped block of that message and is not `is_error`: parallel results of one turn,
such as a lint or test run over several files, whose skeleton repeats an earlier result. That is policy A, the default.
Policy B (template the newest block too, at its first send, with the same exact rebuild) is a decision for the owner;
the shadow event counts both, so the data to decide exists once the layer is wired.

## 5. Reach and what was measured

Nothing is measured on traffic: the survey forbids reading transcripts, and no event-store field holds a tool result.
The only relayed size figures are the `nonllm_compress` ones (large results re-sent are at most 5.8% of billed
prompt tokens, Bash 69% of them); none says how often an error skeleton repeats. A fixture ceiling will be added with
the library and labelled synthetic. Real reach comes from `shadow` events (counts and sizes, never text).

## 6. Owner decisions that would change this

1. Policy A or B for the newest block, and whether an `is_error` result may ever be rewritten at first send.
2. Whether a model reads a substitution reference as well as the original (a quality measure, before any `on`).
3. Order: `error_template` before `substring_hoist` and `nonllm_compress`, so each sees the shorter text.
4. Wiring into `more_layers.apply_more` (its own small change; this thread edits no seam).
5. Whether the layer may ever run with thinking in play. That needs a memo that survives a restart, which is on disk and
   needs the owner's privacy sign-off.

## 7. Not verified

See section 11, which is the full list.

## 8. What was built (a shadow-first library; nothing calls it)

New: `cli/assets/gateway/app/error_template.py`, `cli/assets/gateway/tests/test_error_template.py`,
`scripts/error_template_mutations.py`. Edited, in the last commit only: `layer_kit.LAYERS` (one name on its own line),
`features.py` (one `Feature` row, `wired=False`) and the exact-list pins in `test_layer_kit.py`, `test_features.py`
and `test_layers_endpoint.py` (the last now follows `LAYERS` instead of the number six). No edit to `app.py`,
`more_layers.py`, `router.py`, `store.py`, `metrics.py`, the tagline or the dashboard. Wiring is not in this change.

**What the model sees (observed, synthetic fixture):** a 1,518-character traceback whose host, request id and
timestamp differ from the first one becomes 224 characters:

    [Same tool output as tool_result t0 above, except that each of these strings is replaced wherever it appears:
    "2000" -> "2002"; "\"h0.example.com\"" -> "\"h2.example.com\""; "2026-12-21T10:00:00Z" -> "2026-12-21T10:00:02Z".]

The substitutions are applied in one pass, longest first, and the library applies exactly that operation to the
first result and compares the output with this one before it rewrites anything. A value that sits inside another
field, a value mapped two ways, or more than 8 changes leaves the block in full (each is a named skip and a test).

**Pipeline.** `_collect` reads the plain-text `tool_result` blocks of user turns (at most 400,000 characters in
all, 60,000 per block, with the cheap guards: error-shaped, no credential-shaped string, no `citations`, one text
block). `_decide` walks them in order, so block `i` depends on blocks `0..i` only. `apply` rewrites a copy of the
body and returns the same object when nothing changed. A memo of decisions (digest keys, no text) makes a resent
history rewrite to the same bytes; `reset_state` forgets it as a restart does.

**Switches.** `CHEAPER_LAYER_ERROR_TEMPLATE=off|shadow|on` (default off), `CHEAPER_LAYERS_DISABLE=1`, the header
`x-cheaper-layers-off: error_template|all`. Policy: `CHEAPER_ERROR_TEMPLATE_KEEP_NEWEST` (default 1) and
`CHEAPER_ERROR_TEMPLATE_SKIP_IS_ERROR` (default 1). A `context_management` body, a non-Messages body and any error
inside the layer leave the request untouched.

**The event.** One `LayerEvent` per request: `action` is `apply`, `shadow` or `skip:<reason>`; `est_tokens_avoided`
is set only when a block was rewritten and always carries `est_basis` (`est_cpt4.5_error_template`, 4.5 characters
per token, a high ratio so fewer tokens are credited); `detail` holds counts and sizes, including `candidates`
(policy B, both rules waived) next to `would_template` (the configured policy). No schema column is added, and a
test pins that no text from a block reaches the event. In `shadow` nothing is written to the memo.

**Order.** Run it before `substring_hoist` and `nonllm_compress`, so each sees the shorter text; they do not
double count a block it already replaced.

## 9. Measured (synthetic fixtures only; no traffic, no transcript, no model call)

| Figure | Value | How |
|---|---|---|
| fixture block to reference | 1,518 to 224 characters; 575 estimated tokens for two blocks | `et_bench` run by hand, plain python |
| `shadow`, 216 KB request, 50 results, cold | p95 41.5 ms, max 47.1 ms | the event's `overhead_ms` (`layer_kit.timed`), 40 runs |
| same, warm (analysis memoized) | p95 0.5 ms | 40 runs |
| 59,000-character blocks of `a`, `a/` and `1 ` | 3.3 to 6.0 ms | one run each |
| budget | 200 ms | `LATENCY_BUDGET_MS`; asserted in `test_added_latency_stays_inside_the_budget_on_a_large_request` |

**Tests, blast radius and mutation check** (`heavy-run --local`, 2026-12-21, my tree at `c861f63`, `CHEAPER_FEATURES_FILE`
pointed at an absent path so the real `~/.cheaper/features.json` cannot colour the endpoint tests):

* `test_error_template.py`: **31 passed in 1.06 s** (25 test functions; 7 of the cases are one parametrized test).
* Blast radius, **26 files**: every test file that imports `layer_kit`, `features`, `more_layers` or `layers`, derived
  by a regex over the tests folder and printed at the top of the run. **1,026 passed, 18 failed.** The 18 are
  `test_features.py::test_every_doc_path_in_the_registry_exists` (it first named
  `docs/model-catalog/2026-12-20-grok-effort-routing.md`, a folder my sparse worktree did not hold; I added it to the
  cone afterwards, and the A/B below finds the next missing folder) and 17 in `test_max_tokens_adapt.py`: 16 cases of
  `test_layer_mode_agrees_with_layer_kit_for_every_switch_combination`, all `[budget-*-*]`, and
  `test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards`. Other lanes recorded the same
  17 by name as red on `dev` (relayed); my own control is the A/B below.
* Mutation check (`scripts/error_template_mutations.py`): the unmutated copy is green (31 passed), and **17 of 17
  mutants are killed by their named test, none survived**: the spec's threshold of three, the rebuild check, the
  ambiguity check, the pair cap, keep-newest, the `is_error` skip, shadow rewriting, the memo read and the memo write,
  the credential check, the net gate, the `context_management` stand-down, the character budget, the block length cap,
  the thinking stand-down, the kill switch for an explicit mode, and error containment.
* CI on PR #72 fails at one CLI test, `not ok 462 - no script spawns a LITERAL interpreter name` (`thread-watchdog.js`),
  852 of 853, identical on dev runs 50775101489 and 50774924950; my diff has no `.js` file. That step stops CI before
  the gateway pytest step, so CI says nothing about these tests.

**A/B control** (one heavy-run job, five explicit files: `test_max_tokens_adapt`, `test_features`, `test_features_api`,
`test_layer_kit`, `test_layers_endpoint`; the control tree is the `origin/dev` side of my merge, `fca9741`, proved to have no
`error_template` in `layer_kit.py`, no module and no `Feature` row; `test_max_tokens_adapt.py` is byte-identical in both):

* control: **18 failed, 539 passed**; mine: **18 failed, 544 passed** (the five extra passes are the new `LAYERS` cases and
  the new refusal row). **The 18 failing ids are identical by name in both trees: nothing only in mine, nothing only in
  the control.** 17 are in `test_max_tokens_adapt.py` (the 16 `[budget-*-*]` cases and
  `test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards`), so they are pre-existing by that
  control, not by argument. I did not isolate their cause.
* The 18th, `test_features.py::test_every_doc_path_in_the_registry_exists`, also fails in the control. Its cause is my
  sparse trees: `meta_fallback` names `docs/meta-routing/2026-12-20-meta-gateway-wiring.md`, which exists on `origin/dev`
  and was not in either cone. The same `os.path.isfile` check run by hand over `features.FEATURES` finds only that row
  missing, and `error_template`'s own doc present. That hand check is not pytest and is not the proof of record.

**After the second merge with `dev`** (`93109a5`; conflicts in the `LAYERS` tuple, the `Feature` rows and the pinned
tests, resolved by keeping both, with dev's generalized pins taken as they are): the same A/B over **every test file that
imports `layer_kit`, `features`, `more_layers` or `layers`**, 40 files in my tree and 39 in the control (`a2058e4`, the dev
side of the merge, again proved free of `error_template`; only `test_error_template.py` is mine alone), `docs/meta-routing`
now in both cones: control **17 failed, 2,135 passed**; mine **17 failed, 2,171 passed**; **the 17 failing ids are identical
by name**, all in `test_max_tokens_adapt.py`, and nothing in `test_error_template.py`, `test_features.py` (the doc-path test
passes once the cone holds `docs/meta-routing`), `test_layer_kit.py` or `test_layers_endpoint.py` fails. The mutation check
ran at `c861f63`; the merge left `error_template.py` byte-identical (`git diff` of it against the commit before the merge
is empty), so it was not re-run. Not run: the rest of the gateway suite (files that do not import those four modules).

## 10. The wiring seam (not in this change)

`error_template.apply(cur, headers=req_headers, session=session, sink=sink, env=env)` returns `(body, event)`. It
belongs in `more_layers.apply_more`, on the body before the hoist and delta block, and the ledger row is written
from the event by whoever owns that seam (`est_tokens_avoided` with its `est_basis`; no new column). `app.py` and
`more_layers.py` are not this thread's, so this is its own small change; no patch is produced here, because the
decision on policy A or B (section 6) comes first and the call site would not change with it.

## 11. Unverified, stated plainly

* **Whether a model reads the substitution sentence as well as the original text.** Nothing here calls a model. A
  wrong read of a variable value is the failure to measure before any `on`.
* **How often an error shape repeats in real traffic, and how often a result carries `is_error`.** No traffic was
  read. `shadow` events (counts and sizes) are the instrument; they need the wiring above.
* **The provider's prefix rule, run against a provider.** It was read on the provider's page (section 4, premise 7); no request was sent to a provider. Which models return a 400 and which accept an invalid thinking block is the page's word, not a test of mine. The layer ships off, and stands down whenever thinking is in play, for that reason.
* **A restart or a mode flip mid-session.** A restart leaves earlier blocks in full, so a block that was rewritten
  before it is sent in full after. With no thinking in play that costs one cache write; with thinking the layer is
  off in `on`, so no thinking block is bound to a rewrite. Turning the layer off mid-session does the same.
* **Token figures** are estimates at 4.5 characters per token; the gateway has no tokenizer. The fixtures are
  synthetic and show the mechanism, not a saving.
* **`tool_use_id` as a reference.** The reference names an id the model can read in its own earlier turn; whether
  every client shows it was not checked.
* **Not read:** `substring_hoist.py`, `app.py`. `more_layers.py` and `features.py` were read for their shape only.

## 12. Process deviations

Each skipped lock-step phase is recorded as a Process-deviation row on the alignment board: the independent
`reviewer` and `reviewer-qa`, UAT, auditor and reporter phases, both plan sub-agents and the team manifests, and the
post-chat handoff file. The doc, the tests, the mutation check and the board rows are this lane's record.
