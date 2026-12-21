# `error_template` (multi-line set, layer 2): step zero, boundary and premise checks

Spec: `2026-12-21-multiline-set-spec.md` section 2. Survey: `2026-12-21-multiline-set-survey.md`. Written 2026-12-21
(Pacific) against `origin/dev` `b180b97`, the tip I cut my worktree from. **observed** = I read it or ran it this
session; **relayed** = a sibling doc says it and I did not re-run it; **inferred** = reasoning, no control run.

## 1. Result

**A slice remains, and it is narrower than the spec reads.** No sibling covers "the same error shape again, with
different paths, ids and numbers, in a different tool result". I build a pure, shadow-first library and wire nothing.
Two of the brief's own rules (decide once on first sight; keep the newest error in full) shrink what it can act on
to almost nothing (section 4, premise 3). That is a result, and the owner decides whether to relax one of them.

**Read in full:** the spec, the survey, `layer_kit.py`, the fragment-set spec and its survey (sections 2 and 4.5),
the constant-propagation spec (section 4), the `tool_compress` boundary doc, the `nonllm_compress` feasibility doc,
the `substring_hoist` layer doc, the `tool_result_reuse` doc and the `request_collapse` feasibility doc.
**Not read yet:** `substring_hoist.py`, `more_layers.py`, `features.py`, `app.py`; section 6 says where that matters.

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

**The derivation for row 3.** The gateway sees a `tool_result` first in the LAST user message, where it is also the
newest block. A block not rewritten at that moment is part of the prefix the provider has already seen; rewriting it
on a later request moves the prefix, and on a thinking-checked model that has already produced a thinking block it
can fail the request (relayed: `nonllm_compress` table row 8; `tool_compress` hazard 3, quoting the provider's rule
that an earlier message must not change "after Claude produced a block"). So each block has ONE decision point, its first send. "Keep the newest in full"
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

## 7. Not verified

The provider's prefix rule is relayed from two sibling docs, not re-read here. Not read: `substring_hoist.py`,
`more_layers.py`, `features.py`, `app.py`. No model was called, so quality is unmeasured; no traffic was read.
Whether Claude Code marks failing results `is_error` is inferred from sibling notes, not checked.
