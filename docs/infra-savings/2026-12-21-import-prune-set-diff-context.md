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

(filled in below as each check runs)
