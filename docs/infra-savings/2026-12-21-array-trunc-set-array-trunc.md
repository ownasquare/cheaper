# `array_trunc` (array-truncation group, layer 1): step zero and boundary

Spec: `2026-12-21-array-trunc-set-spec.md` section 1. Survey: `2026-12-21-array-trunc-set-survey.md` sections 1 and 4.
Read against `origin/dev` `07d14d4` on 2026-12-21. **observed** = I ran it or read it this session. **relayed** = a
sibling's doc says it and I did not re-run it. **inferred** = reasoning, no control run. This doc starts as step zero;
the PR adds the build results (section 5).

## 1. Result

**Build the slice nobody else covers: a pure library that shortens a tool result whose whole text is a JSON array.
Default off, shadow first, nothing wired.** It is not a boundary-doc-only lane: the survey's trigger for that ("its code
is landing or landed") is false on both hops of the chain, and the one sibling that names the JSON-array reducer names
it as mine.

## 2. Boundary, row by row

| Neighbour | What it says | Verdict |
|---|---|---|
| `tool_compress` (constprop group, boundary doc `2026-12-21-constprop-set-tool-compress.md`, **observed** on `origin/dev`) | no module; "`array_trunc` ... the same list reducer ... I do not build a JSON-array reducer"; leaves the generic compressor to `nonllm_compress` | the JSON-array reducer is left to me |
| `nonllm_compress` (layers3 group, `local_3918f8dc`) | step-zero doc `fe7e108` on `origin/wt/nonllm-compress`: head, tail and error lines of TEXT, plus a marker, keyed on the earlier `tool_use` name | owns the generic text compressor. **observed:** the branch is 1 commit ahead of `origin/dev`, 1 file, 82 lines, docs only; its worktree on disk holds one untracked file (`scripts/tool_result_share.py`) and no module; no open PR names it (30 read). No JSON parsing, so no exact omitted count |
| `field_prune` (setnorm group, PR #35, relayed from board row 106) | drops named fields of a JSON OBJECT result; "not possible as specified", stays off | objects are its ground; I act only when the whole text is an array. One result, one rewriter |
| `dup_line`, `schema_delta`, `elide`, `tool-result-reuse`, `prune`, `relevance_decay` | repeated lines, schema deltas, whether to send, which blocks to drop | a different question: how to shrink the one result that is sent |

**observed** at `07d14d4`: `git grep -l -F -i` over `cli` and `scripts` found 0 files for each of `array_trunc`,
`tool_compress` and `nonllm_compress` (positive control `hoist` over `cli`: 22 files), and 0 files for
`x-cheaper-literal` in `cli` (same control). Nothing exists to import, and no full-fidelity marker exists.

**If `nonllm_compress` lands first** it calls `array_trunc.truncate_array_text(text)` for a result that parses as an
array and keeps its line compressor for the rest; the function is pure and keeps no state, so no coordination is needed.
If it lands second it is the adapter, not a rival. I copy nothing from its unmerged branch.

## 3. What this layer carries that its siblings lack

1. **Threshold from measured element size, not a count.** The spec's 12 elements drops 6. With a marker of `M`
   characters and a mean element of `e` characters the saving is `(n - 6) e - M`, so a 12-element array saves anything
   only when `e` exceeds `M / 6`; an array of small numbers saves nothing. The gate is saved characters, and 12 is a
   floor on the count. The floor and its basis are in section 5.
2. **Default-deny by tool name.** The name comes from the `tool_use` block with the same id in an earlier assistant turn
   (relayed from the provider page `tool_compress` read; my fixtures follow that shape, I did not re-read the page). An
   allowlist in code, never a denylist, and empty of built-in names: `Glob`, `Grep` and `LS` return line text, never a
   JSON array (inferred), `Read` is a file read, and Bash cannot be proved read-only without a command predicate (the
   last two are the `tool_compress` and `nonllm_compress` reasoning, relayed).
3. **Prefix stability, proved by a test.** A block's output is a pure function of that block's bytes and the
   configuration. The test feeds one growing transcript twice and compares the bytes of the shared prefix.
4. **Exact bytes for what is kept.** The first three and last three elements keep their original text (found with
   `json.JSONDecoder.raw_decode` offsets, not re-serialised), so an exact-match copy of a kept element still matches.
   The marker is itself a JSON string element, so a valid array stays a valid array.

## 4. Premises that bind this design

| Premise | Verdict |
|---|---|
| "The original remains in the local cache" (spec 1.2) | **false as a wire path** (relayed: the gateway runs no tool loop; `tool_use` appears in `app.py` only in stream analysis). v1 keeps no text: the memo holds a content hash and three integers |
| A rewrite is safe for the provider's prefix check (relayed, `nonllm_compress` premise 8, `tool_compress` hazard 3) | only while the SAME bytes go out on every request of a session from its first. Three things flip it and a pure function does not stop them: off to on in a live session, a threshold, allowlist or marker change, and the per-request `x-cheaper-layers-off` header on alternate calls. Wiring must pin the mode per session and fail closed on a change; the library exposes `config_digest()` for that. It does **not** stand down because a thinking block appears in the history: that is a flip too |
| 99.8% of sampled calls carry a thinking block (relayed, `nonllm_compress` doc, the owner's 14-day sample, counts only) | a layer that stands down on thinking-checked models acts on almost nothing. This one does not stand down; the per-model decision belongs to the wiring, and the ceiling below is measured on bytes, not traffic |
| No raw transcripts | none read; the ceiling comes from this repo's own JSON and synthetic fixtures |

## 5. Results

Added by the PR: the marker and its measured cost, the floor, the ceiling on this repo's JSON, the test and mutation
results, p95 from `layer_kit.timed`, and the registration state.

## 6. Not verified

The provider's prefix-check and `tool_use` pages (relayed, not re-read); any traffic share of JSON-array results (never
measured; the relayed bounds are Bash 69% and Read 26% of large results, and `field_prune` puts JSON-object results at
about 3% of spend if every large Bash result were one); the need rate (how often a model needs an omitted element); any
quality effect; other harnesses. Touches no `decide`, `router.py`, `app.py`, `metrics.py`, tagline or dashboard code.
