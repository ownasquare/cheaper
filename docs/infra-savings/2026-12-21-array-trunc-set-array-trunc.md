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

**Marker (observed).** `"... 94 of 100 items omitted ..."` is 33 characters with its quotes, about 8 tokens at the low
basis (chars / 4, `chars_div_4_low`; inferred, no tokenizer is available here). `layer_kit.est_tokens` (chars /
3.5, deliberately high) is not used for any saving claim.

**The floor (inferred arithmetic, not measured).** `min_saved_chars` is 4,000, about 1,000 tokens at the low basis;
`min_elements` stays at the spec's 12 as a floor on the count only. Basis: the `tool_compress` worked example (Opus
5.5, rates from `pricing.py` as that doc read them; relayed). A block of T tokens riding k later requests saves
`T (w + k r)` and a model that needed the omitted part costs about 99,200 token-dollars per Mtok once, so shortening
pays only while the need rate stays under about `9 T / 99,200`: 0.09 at T = 1,000, 0.45 at T = 5,000. Nobody has
measured the need rate. The data below cannot confirm the floor: no array in them saves between 1,000 and 8,000
characters (the sweep admits the same arrays at 1,000, 2,000, 4,000 and 8,000). It is a judgement, and a `Config` field.

**Ceiling on fixtures (observed, `scripts/array_trunc_measure.py`, counts and sizes only).**

| Fixture, read as ONE result | Characters | Elements | Saved by v1 |
|---|---|---|---|
| this repo's tracked JSON, 11 of its 14 files (the three grok fixtures under percent-encoded paths were not passed) | 0 top-level arrays | n/a | 0 |
| `gh api` list of pull requests of this repo | 1,163,234 | 62 | 1,047,685 (90.1%) |
| `gh api` list of commits | 494,841 | 100 | 458,474 (92.7%) |
| `gh api` list of issues | 370,054 | 62 | 330,695 (89.4%) |

The repo's own JSON has no top-level array, so v1 changes none of those files; its 4 nested arrays of 12 or more
elements (median element 108 characters) would save 38,193 characters at a 2,000-character floor if nested arrays
were in scope, which they are not. The three API arrays have a median element near 6,000 characters, clear every floor
and lose about 90% of their bytes. They are repository metadata fetched read-only with `gh api`, never a transcript,
and they bound ONE result. **The share of traffic that is a JSON-array result is unmeasured**, and a `gh api` result
reaches the gateway as a Bash result, which no default admits. These numbers show the size of the prize, not a path
to it: the path is an operator naming a tool (an MCP list tool is the likely one; its result shape is unmeasured).

**Latency (observed).** Cold scan plus hash, 25 runs each: 370 KB p95 1.4 ms, 495 KB p95 1.6 ms, 1.16 MB p95 4.2 ms; a
3.5 MB array 9.1 ms (one run). Spec budget 200 ms at p95. The scan keeps only the first and last spans, so memory is
bounded however many elements there are; the cap `max_text_chars` is 4,000,000 and a larger result is left alone. The
tests assert p95 under 100 ms for a 600 KB and a 3.5 MB result through `layer_kit.timed` and `layer_kit.p95`.

**Registration (observed in the diff).** `array_trunc` is the 7th name in `layer_kit.LAYERS`; one `Feature` row with
`wired=False` (switching it does nothing until something calls it); three pins relaxed so each later layer can register
without editing them: `test_layer_kit.py` (the six originals are present, no duplicates, and the "on" list is
filtered to them), `test_features.py` (the two libraries are among the unwired, not the only ones) and
`test_layers_endpoint.py` (the `modes` map has one key per registered layer). `/api/v1/layers` gains the key
`array_trunc: off`, because `app.py` builds `modes` from `LAYERS`; no handler is edited.

**Full-fidelity marker.** No sibling had landed one (`git grep -F -i x-cheaper-literal` over `cli` on `origin/dev`: 0
files, positive control `hoist`: 22), so this layer proposes `x-cheaper-literal: all` or a comma list of exact tool
names (`literal_marks`). It is a per-request header, so like `x-cheaper-layers-off` it is a prefix flip if it changes
between calls of one session.

**Tests, blast radius and mutation check (observed; heavy-run `--local`, 2026-12-21 03:24 PST, PR head `0b3a9fb`).**
`python3 -m pytest` under heavy-run, explicit paths, `CHEAPER_FEATURES_FILE` pointed at an absent file (the real
`~/.cheaper/features.json` leaks into `test_layers_endpoint`).

- **Own file:** `tests/test_array_trunc.py`, 54 passed in 0.42 s. Run through `layer_kit.timed` and `layer_kit.p95`
  where the budget is asserted (600 KB and 3.5 MB results, p95 under 100 ms).
- **Blast radius, with a control.** The 36 test files that mention `layer_kit`, `features` or `more_layers` (computed by
  grep in the tree, not recalled), same explicit paths and flags in two trees: this branch, and a sparse detached
  worktree at `4a7d033` (the `origin/dev` this branch had merged; its `layer_kit.py` holds no `array_trunc`, checked in
  the script). Control: 17 failed, 2,046 passed. This branch: 17 failed, 2,050 passed (the 4 extra passes are the new
  name in four parametrized `test_layer_kit` tests). The 17 failing ids are identical by name and none is introduced or
  fixed. They are 16 cases of `test_layer_mode_agrees_with_layer_kit_for_every_switch_combination` and
  `test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards`, all in
  `test_max_tokens_adapt.py`. Cause not isolated (the test passes `budget` as the kill header to both modules, which
  kills only the reference: inferred).
- **CI on the same head (read with `gh`):** Windows passes; Linux fails only at "Gateway pytest suite" with
  `17 failed, 4243 passed, 2 xfailed`, and its 17 ids are identical by name to the control's (compared with a
  space-safe pattern; a first `grep -o` cut the ids that contain ` ON ` at the space and read as 4 false differences).
  Earlier heads failed one step sooner, at the CLI test `no script spawns a LITERAL interpreter name` (it names
  `thread-watchdog.js`, identical on two `origin/dev` runs), with the gateway pytest step skipped.
- **Mutation check (`scripts/array_trunc_mutants.py`, 22 mutants, each must be killed by its NAMED test):** 22 of 22 killed,
  against a green control of 54. The first run killed 20 of 22. Two tests were too weak and were rewritten: the purity
  test never varied what was in the memo beforehand (mutant `output_depends_on_state`), and the thinking test put its
  thinking block after the results (mutant `thinking_stands_down`, which a new test now kills; the driver named the
  wrong test and now prints the red tests of any survivor).

## 6. Not verified

The provider's prefix-check and `tool_use` pages (relayed, not re-read); any traffic share of JSON-array results (never
measured; the relayed bounds are Bash 69% and Read 26% of large results, and `field_prune` puts JSON-object results at
about 3% of spend if every large Bash result were one); the need rate (how often a model needs an omitted element); any
quality effect; other harnesses; Python 3.9 (the code avoids 3.10-only syntax, but every run above used 3.11); the
exact tool names an MCP list tool reports in a real session (my fixtures follow the provider's `tool_use` shape,
relayed). Touches no `decide`, `router.py`, `app.py`, `metrics.py`, tagline or dashboard code.

## 7. Wiring (not done) and owner decisions

PR #77 landed the library with nothing calling it; `array_trunc` is off, default-deny and unwired. To wire it:

1. A body stage in `more_layers.apply_more`, ahead of the cache layers (the survey's order: strip stages, then caches,
   then request parameters), calling `array_trunc.rewrite_body(body, mode=..., req_headers=..., session=..., sink=...)`.
   It is its own small PR and needs the decide-path owner for any `app.py` change.
2. **Pin per session.** On a thinking-checked model a rewrite is safe only while the SAME bytes go out on every request
   of a session from its first. Pin `mode_for(...)` and `Config.digest()` at the first request and fail closed (send
   whole) on any change. Off to on, a config change, `x-cheaper-layers-off` and `x-cheaper-literal` changing between
   calls are all flips. The library cannot detect them; it is a pure function and keeps no session.
3. **Money.** Events carry `est_tokens_avoided` on basis `chars_div_4_low`, GROSS of cache effects and of the re-run a
   model pays when it needed the omitted part. Nothing is valued. A saving claim needs a `token_class` choice
   (`cache_read` for a block inside a cached prefix), net tokens, and the need rate, which is unmeasured.
4. **Admission.** The allowlist is empty. An operator names tools in `CHEAPER_ARRAY_TRUNC_TOOLS`. Shadow records which
   tools produce array results over the floor (counts and sizes, tool names capped at 64 characters, never content), which
   is the measurement that decides the allowlist.

Owner decisions: (1) whether `x-cheaper-literal` is the shared full-fidelity marker (this layer proposed it; nobody else
had one); (2) whether to keep the 4,000-character floor; (3) who owns text results if `nonllm_compress` lands (it can
call `truncate_array_text` for arrays and keep its line compressor for the rest); (4) the shared pins, now relaxed in
`test_layer_kit.py`, `test_features.py` and `test_layers_endpoint.py`. Two sibling registrations (`model_switch`, then
`tool_subset`) landed while this was open and each conflicted with mine on the `LAYERS` tuple; both were resolved by
keeping every name, and `model_switch`'s own relaxation of the `test_layer_kit.py` pin replaced mine. Expect the same
conflict for any layer that registers next.
