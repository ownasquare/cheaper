# if_else_simplify: Constant if-else simplification (if_else_simplify)

Written 2026-12-21 by the constant-branch layer thread against `origin/dev`. Spec: if-else set, section 1. Module:
`cli/assets/gateway/app/if_else_simplify.py` (thin module over `const_branch.py`, `const_rules.py`, `const_eval.py`, `const_scope.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_if_else_simplify_spec.py` (the owner's section 6), `test_const_branch_layers.py` (and `test_const_eval.py` for the evaluator). Engine doc: `2026-12-21-const-branch-engine.md`.

## What it does

An if-else whose condition is a pure constant (const_eval) keeps only the taken branch, dedented, and drops the if-else syntax and the untaken branch; a false `if` with no else is removed. Skipped for blocks under 60 tokens (210 chars), non-constant conditions and one-line bodies.

## How, and the honesty note

A pure-constant condition decides the branch at write time. `if <true>:` keeps the body and drops `else`/`elif`; `if <false>:` keeps the `else` body (or promotes the next `elif` to `if`); a false `if` with nothing else is removed (`pass` if it was the only statement).

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needle `"if "`; blocks under 210 characters are skipped (`short_block`).
- Only a PURE CONSTANT (`const_eval`: literals and arithmetic, no names, calls or attributes, never an operation that would raise) decides anything.
- Every edit is exact-span text, re-parsed, compared with the expected tree, and the whole block re-parsed; any mismatch leaves the code alone (`verify_failed`).
- A dropped branch that bound names, or held `yield`, `await`, `global`, `nonlocal`, is refused unless that is invisible (`scope_effect`, see the engine doc).
- `elif` clauses are never simplified on their own; the head `if` decides.
- One-line bodies (`if 1: x = 1`) are left alone (`inline_body`).

## Kill switch and toggles

`CHEAPER_LAYER_IF_ELSE_SIMPLIFY` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|if_else_simplify` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; real code rarely has constant conditions, which is why the layer is default-off and shadow-first.

## Tests

Run on FMP through heavy-run at `c2058d58` (2026-12-24), three times: `test_if_else_simplify_spec.py`,
`test_const_branch_layers.py`, `test_const_eval.py` and `test_text_norm_layers.py`, 283 passed, 0 failed each time. The
interpreter there is `/usr/local/bin/python3` (the default `python3` has no pytest).

Red results fixed on the way: a 48,000-character block with 80 constant `if`s took 774 ms and a 900,000-character request
827 ms against the 200 ms limit, and one test had lost its helper (`NameError`).

Mutation check (at `f4829344`): removing the token floor, the constant-condition test, the originals store, the
collision guard, the block budget or the request budget each turned at least one named test red.

## Work budgets (the latency guardrail)

- One block: length times (constant `if`s + 1) over `WORK_MAX` (200,000) is left whole, `work_bound`.
- One request: text blocks with a literal-looking `if` spend length times (candidates + 1) from `REQUEST_WORK_MAX`
  (220,000) in request order, `request_budget`. Later turns never change what earlier blocks got, so in a long
  conversation with much constant-`if` code the later blocks are not rewritten.
- A text with no literal-looking `if` is not parsed. A constant written some other way is left unchanged.

So this layer works only on small amounts of code per request. That is the price of the 200 ms limit while the transform
re-parses after every edit (`const_branch.py`, shared with the other constant-branch layers, which have no such budget;
their latency was not measured here).

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.

## Spec conformance (2026-12-24)

Audited against `2026-12-21-rstrip-set-spec.md` section 6, with sections 7 and 8. That is the owner's text for this layer; the
header's "if-else set, section 1" is only the catalog's label. The note 2 collision fix and the tests once marked *to write* landed in the commit after `b7e9de48`. Line numbers and the text of note 4 are as audited before the run, at commit `b7e9de48`, under
`cli/assets/gateway/app/`. This audit read code and ran nothing, so **every "met" below means met by reading; no test in this
table has been run**. Tests are in `cli/assets/gateway/tests/test_if_else_simplify_spec.py`; all of them now exist.

| Requirement | Current behaviour | Gap | Test |
|---|---|---|---|
| 6.2 Constant condition: keep the taken branch, drop the syntax and the other branch | Met. `const_rules.py:25-38` decides, `const_branch.py:224-241` proves each edit. A false head before an `elif` promotes the `elif`. | At most 40 edits per block (`const_branch.py:33`); later constants stay. | `test_a_constant_condition_keeps_only_the_taken_branch` |
| 6.3 Non-constant condition left intact | Met. `const_rules.py:29-31`: names, calls, attributes and walrus are not constants. | None found | `test_a_non_constant_condition_is_left_intact` |
| 6.3 Blocks under 60 tokens skipped, per block | Met. `if_else_simplify.py:24`, applied to each fence by `code_layer.py:119` and `:144`. | None; see note 1 | `test_the_floor_is_210_characters_which_is_60_tokens_at_chars_over_3_5`, `test_the_floor_is_applied_to_the_block_not_the_message` |
| 6.2 Original stays in the local cache | Built in `b7e9de48`: `if_else_simplify.py:33-69`, read with `original(rewritten)`; memory only, 128 entries and 2,000,000 characters. | None found after the note 2 fix | `test_the_original_block_is_kept_and_returned`, `test_the_original_store_is_bounded`; `test_two_blocks_with_one_rewrite_never_return_the_wrong_original`, `test_the_original_store_is_bounded_by_characters` |
| 6.3 Tokens saved logged under this layer | Met. Event at `code_layer.py:266-272`; ledger row at `more_layers.py:164-177`, only for an applied call that succeeded. | The basis and the event fields are not asserted | `test_tokens_saved_are_logged_under_this_layer_apart_from_routing`, `test_shadow_changes_nothing_and_books_nothing`; `test_the_event_and_the_row_carry_the_estimate_and_its_basis` |
| 7 Tokens and dollars avoided shown apart from routing savings | Met in the ledger (`layer_events`). | **Shared:** the basis `chars_over_3.5_no_tokenizer` is in neither `LAYER_BASES` (`cli/src/peek/tagline.js:450`) nor `LS_BASES` (`dashboard.html:4065`), so the dashboard gives this layer no dollar value, and the tagline uses the same lookup. | N/A here: both files belong to another owner |
| 8 Kill switch | Met. `layer_kit.py:148-158`: unset or `off`, `CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off` with `all` or this name. | None found | `test_every_kill_switch_leaves_the_request_alone` |
| 8 Adds at most 200 ms at p95 | Met by the budgets above; measured on FMP only | None found on the cases tested | `test_the_worst_block_adds_no_more_than_200_ms`; `test_a_cold_request_of_many_blocks_stays_under_200_ms_at_p95`, `test_a_block_of_refused_and_accepted_ifs_stays_under_200_ms` |
| Never rewrites the same text as `dead_branch` | Met when both are `on` (note 3) | In shadow both estimate the same saving | `test_with_dead_branch_on_too_one_construct_is_rewritten_once`; `test_two_shadow_layers_estimate_the_same_construct_and_book_nothing` |
| 8 Local only; no routing, fingerprint or effort code | Met. The module imports the standard library and three local modules. | None found | N/A: checked by reading the imports |

### Notes

1. **Floor.** 210 characters is exactly 60 tokens under `code_layer.est_tokens_saved`, `int(chars / 3.5)`. `layer_kit.est_tokens` adds
   1, so it calls 207 to 209 characters 60 tokens, and those blocks are skipped. 210 stays, as in every code layer. "Block" is the
   fenced block, not the construct, so a small constant `if` inside a long fence is rewritten.
2. **Originals.** The key is the hash of the rewrite, and different originals can share one rewrite: `if True: A else: B` and
   `if True: A else: C` both become `A`. At `b7e9de48` the last one won; now `original()` returns `None` when two
   different blocks share a rewrite. Two accepted limits: the engine memo
   holds 512 entries and a memo hit does not store the original again, so `original()` may be `None` for a rewrite still being served;
   and shadow stores originals too. "No prompt text is recorded" above therefore means never on disk, in events or in the ledger;
   both the memo and this store hold block text in memory. Nothing in the gateway reads the store.
3. **`dead_branch`.** Both take a false `if` with no `else`. Only this layer handles a true `if`, an `else` or an `elif`. Only
   `dead_branch` removes statements after `return`, `raise`, `continue` or `break`; it starts at 525 characters, and refuses a run whose
   names are used elsewhere even at module level, where this layer allows it (`dead_branch.py:77-88`, `const_scope.py:116-118`).
   - **Both on:** `RUN_NAMES` follows catalog row order (`layer_catalog.py:52`, `:86`, `:324`), and the stage passes `cur` along
     (`more_layers.py:309-321`). This layer runs first and `dead_branch` sees its output. The shorter block can then fall under a
     later layer's floor.
   - **Shadow:** each layer returns the caller's body (`code_layer.py:263-264`), so both see the original. The ledger books neither
     (`more_layers.py:210-217`), but the per-call evidence keeps an estimate under each name (`attribution.py:303-310`). I found no
     reader that adds features together (`attribution_report.py`, `attribution_features.py`; other readers unverified), so the risk is a
     person adding the rows. `cf_flatten`, `if_elif_simplify` and `if_const_simplify` call the same `if_rule` and overlap the same way.
   - **Proposed patch, not applied; owner: attribution.** Each estimate is right on its own, so label it rather than change it. In
     `attribution_features._caveats`, before the answer-quality line:

         if effect and effect["est_would_tokens"]:
             out.append("Would-save estimates overlap between features; do not add them up.")

4. **Latency.** After every edit the transform starts again: two parses and two dumps of the whole block, plus a site scan from the top
   (`const_branch.py:229-239`, `:252-273`). About 40 edits on a block of about 49,000 characters should be far over 200 ms (inferred from the code, not
   measured). Two cases the present test misses:
   - **Whole request:** the needle `"if "` matches most Python, and nothing limits a cold request with many blocks. `lstrip_collapse`
     had this fault: 311 ms at p95 on 231 kB before its request budget (its doc).
   - **Refused constants:** a constant `if` that is refused, such as a one-line body, still pays the scope check on every pass.

   If a measurement is over, the fix goes in `if_else_simplify.py`, with no clock: (a) a per-request character budget counted in request
   order, as in `lstrip_collapse.py`; (b) skip a whole block, counted as `work_bound`, when its number of constant `if`s times its
   length passes a constant chosen from the measurement. The breaker in `layer_timing.py` is not a substitute: it acts after three slow
   calls, and switching the layer off changes text already in the provider's cached prefix.
5. **One-line bodies.** Only a kept branch is refused (`inline_body`). A false one-line `if 0: x()` with no `else` is deleted, because
   `_build_delete` has no such check (`const_branch.py:180-187`). Same behaviour, so this corrects the wording above, not the code.
6. **Dollars are probably overstated.** Rows use the fresh input rate (`more_layers.py:172`), while repeated turns are mostly cache
   reads (inferred). Shared code, not changed here.

### Brief for the implementer

- **Who:** the `if_else_simplify` lane implements; the dispatching thread reviews; gateway users who turn the layer on are affected.
- **What:** the tests added after the audit, the collision fix (note 2) and, if measured over, the bounds (note 4). Out of scope: `code_layer.py`,
  `const_*.py`, `more_layers.py`, `dead_branch.py`, attribution, the tagline, the dashboard and routing.
- **When:** in the product, per request before forwarding, only in `shadow` or `on`. In order: collision fix, tests, land, run, bounds.
- **Where:** `if_else_simplify.py`, its spec test file and this doc.
- **How:** as in the notes. Rollback: leave the layer off, which is the default.
- **Why:** the owner's section 6.1: "The model must re-evaluate a decision that is already known."
- **Current state, requirements and acceptance criteria:** the table; each named test is the criterion for its row.

### Definition of done

- [x] Every test in the table exists. The collision test fails at `b7e9de48` and passes after the fix.
- [x] Source, tests and this doc are on `origin/dev` before the test run (owner rule), and the commit is read back.
- [x] `test_if_else_simplify_spec.py`, `test_const_branch_layers.py`, `test_const_eval.py` and `test_text_norm_layers.py` pass at that commit.
- [ ] Measured times for the three latency cases are written in note 4. Any over 200 ms is bounded in `if_else_simplify.py` and measured again.
- [x] "Written, not yet run" under Tests is replaced by the real result: commit, command, counts and any failures.
- [ ] The three shared gaps (dollar display, shadow overlap, fresh-rate dollars) are reported to their owners; they do not block this layer.
- [ ] Anything still unmeasured, including how often real traffic has constant conditions, is reported as unverified.

### Proposed patch for the dollar-display gap (not applied)

Owner: the thread that holds `tagline.js` and `dashboard.html`. The basis `chars_over_3.5_no_tokenizer` was not found in
`cli/src/peek/tagline.js` at `origin/dev` (2026-12-24); it is every code layer's basis, not only this one. Add the same entry
to `LAYER_BASES` in `tagline.js` and to `LS_BASES` in `cli/assets/gateway/app/dashboard.html`:

    'chars_over_3.5_no_tokenizer': { label: 'characters/3.5 estimate, fresh input rate', estimate: true },

Unverified: the effect on the tagline and dashboard tests.
