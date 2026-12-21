# Center set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-21. Code re-read at `origin/dev` `6d2e760`; spec in
`docs/infra-savings/2026-12-21-center-set-spec.md`, working rules in `2026-12-21-center-set-lane-rules.md`.
**observed** = read in git at that commit by this thread; **inferred** = not checked, so verify it in your step zero.

Read first, they apply unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5),
`2026-12-21-layers-c-survey.md` (sections 3 to 7), `2026-12-21-code-text-set-survey.md` (section 4, point 1),
`2026-12-21-dead-branch-set-survey.md` (sections 3 to 5) and `2026-12-21-setnorm-set-survey.md` (sections 1 and 3). They
fix the seam shape, prefix stability, net accounting, shadow first, never raise, latency, no prompt text stored, honest
results and the definition of done. Two landed layers of the previous set are the closest pattern to copy:
`cli/assets/gateway/app/env_collapse.py` (PR #84) and `set_norm.py` (PR #57); both ended as honest boundary results.

## 1. What the code shows (observed)

- `cli/assets/gateway/app/` holds 58 files. None is named for this set: `git grep -F -i -l` over `origin/dev` (paths `cli`
  and `docs`) for `dict_clear`, `clear_collapse`, `class_static`, `classstatic`, `length_temp`, `freq_compress` and
  `match_const` matched nothing; the control `env_collapse` matched six files. `center` matched `app.py`, `dashboard.html`,
  `report.html` and one savings-tagline doc, all UI wording, no layer.
- Neighbours that have landed: `temp_adapt.py` (+ `test_temp_adapt.py`), `presence_adapt.py`, `importance_prune.py`,
  `prompt_compress.py`, `prompt_drop.py`, `field_prune.py`, `loop_unroll.py`, `array_trunc.py`, `except_extract.py`,
  `env_collapse.py`, `set_norm.py`. Read the ones you touch before you say what you own.
- The names of this set already appear as **names in earlier owner specs' non-overlap lists**, which makes them
  "specified" there: `match simplification` in the dict-update, format, gen and split specs (the gen spec also has the
  words "match statement"); `class-attribute` in the dict-update, format and split specs; `complexity temperature` in the
  dict-update, format and split specs; `turn count` in the dict-update, format and gen specs; `reference frequency` in the
  array-trunc survey and the const-prop spec and survey. `.clear()` appears in one file, `more-layers-seam.patch`.
  Whether any of those lanes builds the same thing is **inferred**: read those specs, `gh pr list` and
  `git worktree list` before step one.
- Seam facts from the previous survey (observed at `a22fd08`, re-verify): `layer_kit.LAYERS` was six names; `layer_mode()`
  returns `off` for any other name; `timed()`; `LATENCY_BUDGET_MS = 200.0`; `est_tokens(chars)` is a function of length;
  `more_layers.apply_more` has no stage that rewrites existing text; `Metrics.record_layer_event` values dollars itself;
  `Feature` rows are frozen with `wired` and `default="off"`; no sampling-parameter plumbing existed. `temp_adapt.py` has
  landed since: whether it writes `temperature` into a request, or only records, is **not read**, and lane 3 must read it.
- The shell guard refuses any Bash command that contains the bare token `env`; the word `set` is refused too. Put such
  text in files written with the Write tool.

## 2. Lanes, modules and the boundary each lane must state

Layer name equals module name. Wave order from spec section 7: lanes 1, 4 and 6 first, then 2 and 3, lane 5 is phase two.
All six start now; the wave only says what to expect to ship.

| Lane | Module (spec) | Overlaps (inferred) | The boundary you must state |
|---|---|---|---|
| 1 | `center_collapse.py` | `const_fold`, `pure-call collapsing`, `concat collapsing`, `string internment` | Python `str.center` chains on ONE string only. Say why it is not constant folding. |
| 2 | `classstatic_extract.py` | `substring_hoist`, boilerplate extraction, `class-attribute hoisting`, `static-method extraction`, `decorator extraction` | Repeated class-level static definitions across classes, session scope. Say why it is not generic substring hoisting. |
| 3 | `length_temp.py` | `temp_adapt.py`, `temperature annealing`, `complexity temperature`, `presence_adapt` | Owns only the turn-count step. Say who writes the sampling field and how two writers do not fight. |
| 4 | `dict_clear_collapse.py` | `dict-update collapsing`, `clear collapsing`, dead-branch and dead-code layers, `env_collapse` | Python `dict.clear()` sequences on ONE name only. Say why it is not dead-store removal. |
| 5 | `freq_compress.py` | `importance_prune.py`, `prompt_compress.py`, `prompt_drop.py`, `relevance decay`, `age-based compression`, `predictive eviction` | A reference-frequency signal that other layers read (advisory). Say what it adds to `importance_prune.py`. |
| 6 | `match_const_simplify.py` | `dead-branch elimination`, `const_fold`, `partial_eval`, `match simplification` (named in four specs) | Python `match` with a constant subject only. Say who else claims `match simplification`. |

## 3. Premise checks to run in step zero (all inferred, none run by the dispatcher)

1. **`center_collapse`: a collapsed literal can be longer than the chain.** `s.center(20).center(40).center(80)` is about
   35 characters; the centered literal it evaluates to is 80. Net saved tokens = chain tokens minus literal tokens, and it
   is negative for ordinary widths. Also, CPython's `center` puts the odd pad on the left or right by the parity of the
   width, so a chain is not always equal to one call, and fill characters may differ. Run a differential test over many
   strings, widths and fills before you claim any rewrite is value-preserving. Then count real chains of three or more
   (counts only): zero real chains is zero savings, and that is a valid result.
2. **`classstatic_extract`: the first copy stays full.** Savings are (n minus 1) times the body, minus the reference text and
   the once-sent map. A rewrite must touch only new content (an edit to an earlier turn breaks the cached prefix). Name the
   session store you would use and check it exists (`learning_store.py`, `delta_context.py`, `hoist.py`); if it does not,
   that is phase-two.
3. **`length_temp`: temperature does not change the token count.** Say exactly what saving is claimed and how it is
   measured. With no A/B, report events and claim zero dollars. Check against the platform docs (the claude-platform docs
   tool) which request fields are accepted for the current Claude models, including with extended thinking or an effort
   setting, and what `temp_adapt.py` already writes. The floor is 0.05 and the step 0.03 after the second threshold; the
   original value must stay recoverable for a retry, which needs the request body kept.
4. **`dict_clear_collapse`: `d.clear()` mutates in place and `d = {...}` rebinds.** They differ when `d` has an alias, is
   a parameter, an attribute or a global, or is read between the statements. List the refusals. A run of clears makes the
   earlier statements dead stores, which may already be a dead-code lane's job; say what is left for you.
5. **`freq_compress`: define "reference" mechanically** (a later turn quoting an identifier, path or hash of the block;
   counts and hashes only). "Advisory" means other layers read your decision: check whether `importance_prune.py`,
   `prompt_compress.py` and `prompt_drop.py` have any input for it. If they do not, a cross-turn frequency store and a
   consumer are new infrastructure, so flag phase-two and ship only the pure tracker with its tests.
6. **`match_const_simplify`: `ast.Match` needs Python 3.10 or later** (check the supported minimum, as for `end_lineno`).
   A case can bind names (capture patterns), carry a guard, or be a class, sequence or mapping pattern; refuse what you
   cannot evaluate exactly, and emit an assignment when a capture binds a name the code uses later. Count real `match`
   statements with a constant subject first; they are rare in most code.

## 4. Collision rules (the earlier surveys' rules, plus these)

Kill switches: `CHEAPER_LAYER_<NAME>`, `CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | One name per line, in a tiny last commit after a fresh `git merge origin/dev`; on a conflict keep both sides. Make the pinned tests registry-derived in the same commit. Until then take the mode as an argument. |
| Python edits (1, 2, 4, 6) | `ast` for node positions only, exact-span text replacements, never `ast.unparse`. Four lanes need this; copy about 30 lines, do not wait for each other or for `env_collapse`. |
| Sampling field (3) | Lane 3 is the only lane here that may name a request field it writes. Read `temp_adapt.py` and `presence_adapt.py` first and state the order of writers. |
| `app.py`, `apply_more`, `tagline.js`, `dashboard.html`, router, fingerprints | Not yours. A `git apply` patch and a cover note under `docs/infra-savings/`, nothing more. |
| Board | Your own row only, committed alone, pushed with a retry loop; the table has one stray blank line, so insert after the last `|` row before the next `##` heading. |
