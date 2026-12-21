# Rjust set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-21 against `origin/dev` (tips seen: `d1efbc8`, then `32ce004` when the
dispatch worktree was cut; the board and docs move every minute, so re-fetch before you rely on any line). Spec (owner
text, verbatim): `docs/infra-savings/2026-12-21-rjust-set-spec.md`. **observed** = I read it in git or ran it in this
thread. **relayed** = a sibling doc or board row says it and I did not re-read the code. **inferred** = not checked, so
verify it in your step zero. A grep that matched nothing is written "my grep did not match", never "there is no X".

Read first, they apply to you unchanged: `2026-12-21-gen-set-survey.md` (sections 3 and 4: collision rules, the
exact-match edit hazard, prefix stability, net accounting, the rule for Python edits, defaults),
`2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5), and the one sibling doc named for your layer in section 2.

## 1. What the code shows (observed unless marked)

- `layer_kit.py` on `origin/dev`: `LAYERS` is a ten-name tuple (`prefetch`, `budget`, `delta`, `cascade`, `hoist`,
  `decompose`, `model_switch`, `tool_subset`, `array_trunc`, `loop_unroll`). `layer_mode()` returns `off` for any other
  name, so your code takes the mode as an argument until you add your name. Switches: `CHEAPER_LAYER_<NAME>`,
  `CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off`. `LATENCY_BUDGET_MS = 200.0` (spec section 8 is the same number).
- `more_layers.apply_more` acts for the `anthropic` family only and has five stages (`tool_subset`, then the cache
  layers `hoist` and `delta`, then `budget`, then `prefetch`). It is called from `app.py`, which is board hard rule 1
  ground (the decide-path owner is `local_10d3b300`). `features.py` holds one `Feature(...)` row per layer; a row for a
  layer nothing calls is `wired=False`.
- `cli/assets/gateway/app/` has 58 modules on `origin/dev`. The sampling-parameter modules `presence_adapt.py` and
  `temp_adapt.py` are among them (listed by `git ls-tree`; I did not read their code). That changes the premise in
  `2026-12-21-list-expand-set-freq-adapt.md`, which said no sampling-field writer existed: **read both files before
  you decide anything about layer 3.**
- None of `rjust_collapse`, `staticmethod_extract`, `length_freq`, `reverse_collapse`, `sim_merge`, `ternary_to_if`
  matches in `docs` or `cli` on `origin/dev` (my `git grep -F`; the positive control `method_extract` matched in
  `cli/assets/gateway/tests` and several docs). My grep for `rjust`, `ljust` and `center_collapse` did not match
  anywhere in `docs` or `cli`, so the spec's `ljust collapsing` and `center collapsing` are named with no doc.
  `staticmethod` matches only `query_rewrite.py` and `template_select.py` (decorators in their own classes, inferred).
- I read the titles of the 42 open PRs (`gh pr list --state open --limit 60` returned 42, so nothing was cut off):
  none names one of your six modules. **The six names are free as of that read.**
- Spec section 7 says every layer logs tokens and dollars as distinct categories in the tagline and dashboard. Open PR
  #68 (`wt/layer-savings-ui`, "token-saving layer savings per chat, in the closing line and on the dashboard") is the
  renderer; board hard rule 2 gates `cli/src/peek/tagline.js`. You log through `record_event`; you edit neither file.

## 2. Overlap: the spec's "not specified before" is only partly true (the dispatcher's reading, inferred)

Verify each row in your step zero. **Rule: the earlier spec owns the mechanism** (import-prune and list-expand
surveys). Build only the slice no earlier layer covers; if nothing is left, your deliverable is a boundary doc with
the evidence, a ceiling script, known-answer tests and your board row, no layer code. That is a valid result.

1. `rjust_collapse`. Closest: `method_collapse` (dict-expand set), `const_fold`, `const_prop`, `slice_simplify` (merged,
   PR #80, ceiling near zero), and the named-but-undocumented pad family (`ljust`, `center`, `strip` collapsing).
   Check: `s.rjust(5).rjust(8)` equals `s.rjust(8)` only when the fill character is the same and every width is a
   literal; a different fill changes the text. Prevalence of chains of three or more is expected near zero: measure it.
2. `staticmethod_extract`. Closest: `method_extract` (PR #43, merged: boundary doc, ceiling script and tests, no layer;
   doc `2026-12-21-split-set-method-extract.md`), `boilerplate_extract`, `substring_hoist` (PR #54), `string_intern`.
   Read the method_extract doc first: a repeated `@staticmethod` is a repeated block, which is its mechanism.
3. `length_freq`. Closest: `freq_adapt` (boundary doc, no code: `2026-12-21-list-expand-set-freq-adapt.md`),
   `presence_adapt.py` and `temp_adapt.py` on `origin/dev`, `temp_anneal` and `topp_adapt` (specs), and the spec's own
   exclusion list (`frequency annealing`, `length-based temperature`). That doc says the Anthropic Messages request has
   no `frequency_penalty` field, so the measured traffic (100% Claude Code on that API) has a ceiling of zero. Check
   it against the docs again, and against what `presence_adapt.py` now does. Never invent a penalty the caller did not send.
4. `reverse_collapse`. Closest: `method_collapse`, `pop_collapse` (PR #41, docs only), `split_collapse` (PR #37, docs
   only), `const_fold`. Check the semantics: `list.reverse()` is in place and returns `None`, `reversed()` and `[::-1]`
   are different calls, and an even number of reverses is a no-op. "A single list construction" is not obviously
   shorter. Prevalence of three reverses in a row is expected near zero: measure it.
5. `sim_merge`. Closest: `block_merge` (PR #58, open, phase two, measurement-only library, multi-line set; spec in
   `2026-12-21-multiline-set-spec.md`), `substring_hoist`, `diff_context` (PR #33), `context_pack` (PR #29, boundary doc),
   `cluster` (PR #48, shadow measurement). It is phase two by the spec's own words. Check whether merging two adjacent
   blocks breaks the API (one `tool_result` per `tool_use`, prefix stability): if it does, the layer ends as a shadow
   measurement and a feasibility doc, wired to nothing.
6. `ternary_to_if`. Closest: `ternary_flat` (`2026-12-21-list-expand-set-ternary-flat.md`), `cf_flatten` (intern set),
   `bool_simplify` (multi-line set), `dead_branch`, and the named `if-else simplification` and `lambda-to-def`.
   Check: `x = a if c else b` against the four-line `if`/`else` form. By the estimator in `layer_kit` the statement
   form is usually longer, and it exists only where the ternary is a whole assignment or return, so measure how many
   candidates are shorter at all before building anything.

Waves (spec section 7): wave 1 `rjust_collapse`, `reverse_collapse`, `ternary_to_if`; wave 2 `staticmethod_extract`,
`length_freq`; phase two `sim_merge` (feasibility doc plus a measurement-only library, no wiring). All six start now,
each on its own sub-thread; the waves set the merge order for any seam patch.


## 3. Collision rules (the earlier surveys' rules, restated for your names)

Layer names, one per layer, equal to the module name: `rjust_collapse`, `staticmethod_extract`, `length_freq`,
`reverse_collapse`, `sim_merge`, `ternary_to_if`.

- `layer_kit.LAYERS`: add your own name in a tiny commit rebased on `origin/dev`, one name per line; on a conflict keep
  every name. A bare append turns pinned tests red (relayed from earlier rows: `test_layer_kit.py`, `test_features.py`,
  `test_layers_endpoint.py`, `test_features_api.py`), so the registration commit also relaxes them, ideally to derive
  from the registry. Until then your code takes the mode as an argument.
- `features.py`: one `Feature(...)` row in your commit, `wired=False` until something calls the layer; `proof=` says what
  is not measured. Owner rule 2026-12-20: every net-new token-saving feature gets an admin on/off control.
- `apply_more` stages and `app.py` handlers, `_forward`: not yours (board hard rule 1). Deliver a `git apply` patch
  plus a cover note under `docs/infra-savings/`. The six layers are libraries in v1.
- `tagline.js`, `dashboard.html`: never edited (board hard rule 2). Log tokens and dollars per layer name through
  `record_event` and never add them to routing savings; PR #68 renders them.
- `router.py`, `fingerprints_*.py`, effort code, `store.py`, `metrics.py`: never edited. Pass `tokens_avoided`,
  `token_class`, `model` and `basis` to `record_event`; `Metrics.record_layer_event` values the dollars (relayed).
- The board: your own row only, committed alone with an explicit path. Rows go in by content anchor (after the last
  `|` row before the next `##` heading), never by line number.
- Worktrees: a sparse worktree off `origin/dev` under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/<task>`
  (load `lean-worktrees`). Never edit the main checkout, whose local `dev` trails `origin/dev`.

## 4. Premise checks for step zero (all inferred until you check them)

- *The wire form.* "The original remains in the local cache" has no wire path: the gateway runs no tool loop and the
  model cannot ask a proxy for anything. In v1 the cache is a measurement aid, not a recovery path; say so in your doc.
  A harness edits a file by exact string match on text the model copied from a `tool_result`, so a rewritten block the
  model will quote or edit must be shown harmless or left alone. Measure in `shadow` how often a later `tool_use`
  input holds text that exists only in the original.
- *Prefix stability.* The client re-sends its history every turn, so a rewrite must be a pure function of the block's
  content (memoize by hash, in memory, bounded) or the cached prefix moves. Say what turning the layer on mid-session
  costs once. Cache reads are 98.2% of input tokens and 76.3% of input spend (relayed, step-one report).
- *Net accounting.* `tokens_avoided` is net of any cache write or miss the change causes. `est_tokens(chars)` is
  `chars / 3.5 + 1`, deliberately high and not a tokenizer: name the basis, and log only a candidate that is shorter by
  that estimator. A figure the gateway did not measure is stored as unknown, never a guess.
- *Python edits.* Stdlib `ast` for node positions only; apply exact-span text replacements on the original text and
  never `ast.unparse`. Python only; any other language is a shadow count. A parse failure, a bound exceeded or a
  timeout leaves the caller's body unchanged and is counted.
- *Prevalence first.* Measure how often your pattern occurs before building: over this repo's own Python and
  `git log -p`, with a ceiling script. Do not read raw harness session transcripts (secret-safe rule: only a named,
  tested sanitizer may). Many earlier layers ended with a ceiling near zero; that is a result, not a failure.
- *Defaults.* Everything ships `off`; `shadow` never changes a request. No prompt text on disk: counts, hashes and
  sizes only. Kill switches (env, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`) are tested; p95 comes from `layer_kit.timed`.

## 5. Landing protocol (owner's instruction for this set, no exceptions)

1. Write source, tests and docs for your layer together (known-answer tests that can fail, a doc entry, the
   `Feature` row, your board row). Do not run any test while writing.
2. The minute all three are written, commit them with explicit paths (never `git add -A`), then fetch and merge
   `origin/dev` (a merge, not a rebase), then push to `origin/dev`, then read it back with `git log origin/dev -1`.
   Run each git step as its own Bash call, or as one scratch script run with `bash <file>`: a loop of `git fetch origin
   dev`, `git merge --no-edit origin/dev`, `git push origin HEAD:dev`, stopping on a conflict. A bare chained push can
   be refused (`RELEASE_BLOCKED`); a push naming a literal branch passed in earlier lanes.
3. Run tests only after all of that work has landed on `origin/dev`, never before. Then run the blast radius at that
   pushed commit through heavy-run (`--local` for pytest; remote hosts lack pytest), plus the mutation check. A red
   result is fixed forward with a new commit that is pushed at once.
4. Raise no PR until source, tests and docs are committed and pushed to `origin/dev`. After that, a PR is only for
   what is still left to review (a seam patch and its cover note, a CI read-back doc).
5. Clean up: remove your worktree and branch once its head is contained in `origin/dev` (non-forced; no `git branch -D`).
6. A thread that stops mid-spec writes its row `stalled` (board hard rule 4).

## 6. Definition of done

Source (or a boundary doc where nothing is left to build), known-answer tests, a doc with the measured prevalence and
the estimator basis, a `Feature` row (`wired=False`), a board row, all on `origin/dev`; tests then run at that commit and
their result recorded, including what was not run; worktree removed. Report negative results plainly.


## 7. Addendum: five sibling sets landed on `origin/dev` while this was written (observed in git at `7c8d6a1`)

The center, rstrip, classhoist, tuple and concat sets (specs and surveys under `docs/infra-savings/`, sections named
below read by heading only, not their code) were dispatched in the same hour. Each of your layers has a sibling in
every one of them, so the "earlier spec owns the mechanism" rule applies hard. Re-run the boundary check before step
one and again before you land; if a sibling lands first, reuse its function.

- `rjust_collapse`: `center_collapse` (center-set section 1), `rstrip_collapse` (rstrip-set section 1). One pad and strip
  family: a run-of-calls finder written once, not three times.
- `staticmethod_extract`: class-static extraction (center-set section 2), class-property extraction (rstrip-set
  section 2), decorator extraction (tuple-set section 2), validation extraction (classhoist-set section 2), and the merged
  `method_extract` boundary doc. One repeated-block mechanism.
- `length_freq`: `freq_anneal` (concat-set, wave 2), length-based temperature (center-set section 3), top-a reduction
  (rstrip-set section 3), repetition-penalty increase (tuple-set section 3), top-p annealing (classhoist-set section 3).
  Relayed from the concat survey (section 7), not re-read by me: `presence_adapt.py` and `temp_adapt.py` are planners
  that write their field only when the caller passes `allow_write=True`, and nothing does. Reuse that gate, its holdout
  arm and its harm bound; write no second writer.
- `reverse_collapse`: list-clear collapsing (rstrip-set section 4), dict-clear collapsing (center-set section 4),
  `append_collapse` (concat-set), and the pop, split and increment collapse docs. One list-method-run family.
- `sim_merge`: `freq_compress` (center-set section 5), `freq_reorder` (rstrip-set section 5), context-window sliding
  (tuple-set section 5), compression by age (classhoist-set section 5), `block_merge` (PR #58).
- `ternary_to_if`: if-else simplification for constant conditions (rstrip-set section 6), match-constant simplification
  (center-set section 6), lambda simplification (tuple-set section 6), with-statement simplification (classhoist-set
  section 6), `ternary_flat`. The constant-condition analyzer exists once (`dead_branch`, `const_fold`); do not write a second.


### 7.1 Three more sibling sets (listed in `docs/infra-savings` on `origin/dev` at `85c7674`, headings read only)

- Join set (`2026-12-21-join-set-spec.md`, survey beside it). Its layer 2 is `static_extract.py`, and its section 2 reads
  "The same static-method definition is repeated across multiple classes", the same text as your section 2: **a strict
  duplicate candidate, so `staticmethod_extract` starts by checking which spec landed first.** Its eta-cutoff reduction
  (3), discard collapsing (4) and while-else simplification (6) sit in the families of `length_freq`, `reverse_collapse`
  and `ternary_to_if`.
- Ljust set (`2026-12-21-ljust-set-spec.md`, `-lane-rules.md`): `classmethod_extract` (2), top-p reduction by session
  length (3, the same schedule as `length_freq`), set-clear collapsing (4), lambda-to-def (6), and ljust collapsing (1),
  the pad family of `rjust_collapse`.
- Lstrip set (`2026-12-21-lstrip-set-spec.md`, survey beside it): `inst_extract` (2), mirostat-eta reduction (3), insert
  collapsing (4), age-density dropping (5, the family of `sim_merge`), with-else simplification (6), lstrip collapsing (1).

Not one of these sets holds code on `origin/dev` yet that I know of (I read headings, not modules). Whoever lands a
module first owns the mechanism; the others reuse it or end at a boundary doc.

## 8. Working rules for every lane

Read `docs/infra-savings/2026-12-21-center-set-lane-rules.md` and follow it as written, with this set's names in place
of the center set's. It holds the operational rules that cost earlier lanes hours: the board gate (a narrow Read listed
first, a new `offset` each time, Writes under about 4 KB), the sparse worktree recipe (`init` and `add`, never the bare
word `set` in a Bash command), the exact heavy-run command for gateway pytest, the 17 known-red baseline ids, the
registration commit, the commit trailer, the PR body route (`gh api -X PATCH`, not `gh pr edit`) and the `LANE DONE` /
`LANE OPEN` closing words. Its rule 0 is the owner's landing order, which is section 5 of this file: source, tests and
docs are committed and merged to `origin/dev` the minute they are written, tests run only after that, no PR before that.
Do not message other lanes or threads; coordinate through the board and `origin/dev` only.
