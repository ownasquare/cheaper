# classprop_extract: Repeated class property extraction

Written 2026-12-21. Spec: the owner's `rstrip 2` set, section B (`docs/infra-savings/2026-12-21-owner-layer-specs-digest.md`).
Engine: `2026-12-21-repeat-hoist-engine.md`. Module: `cli/assets/gateway/app/classprop_extract.py`. Catalog row: `layer_catalog.py`.

## What it does

A `@property` (also cached_property, `.setter`, `.getter`, `.deleter`) whose definition repeats across classes.

Wire form of a later copy: `@property
    def name(self): ...  # identical to A.name above`

## Guardrails as built

- Counted over the python-fenced blocks of the WHOLE request (system text, then USER text, in order), never a
  `tool_result`, an assistant turn or a thinking block. The first 3 occurrences stay byte-identical; only from the fourth identical copy on.
- A later copy is replaced only by a form the model can resolve from text it still sees in the same request (the
  spec's local cache has no wire path). The result must parse, be shorter, and the line must end in nothing but a comment.
- The pattern key is `ast.dump` with the class name and the receiver masked, so equal definitions on different classes
  match; any difference (a name, a default, a decorator, one statement) is a different pattern and is sent in full.
- Stub bodies (`pass`, `...`, a lone docstring) are never counted. A rewrite that saves less than the comment costs is
  skipped (`skipped.no_gain`). Blocks over 60,000 characters or that do not parse are left alone.
- Pure and prefix-stable: a later copy depends only on earlier text, so earlier messages never change between turns.

## Kill switch and numbers

`CHEAPER_LAYER_CLASSPROP_EXTRACT` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed
over 3.5, no tokenizer, no measured saving on real traffic yet; a separate category from routing savings.

## Tests and what it touches

`cli/assets/gateway/tests/test_repeat_hoist_layers.py` (shortened after the threshold, unique pattern in full, first
copies identical, pure and prefix-stable, shadow/on/off, session-level counting across messages). Touches only its own
module, `repeat_hoist.py`, `repeat_detect.py` and one catalog row; no routing, fingerprint or app edits.

## Spec conformance (2026-12-24)

Audit against sections 2, 7 and 8 of `2026-12-21-rstrip-set-spec.md` and the dispatcher's acceptance criteria. "Before" is
the module at `b35cc532`; "now" is the module at `e3d5a7a9`. **Probed** means a small read-only script was run on both,
Python 3.11.0. The rest was read from source. Test results are at the end of this section. Line numbers of this
audit predate the originals fix. Where it disagrees with the text above (wire form, the local cache), this section is right. Files are in `cli/assets/gateway/`; tests are in
`tests/test_classprop_extract_spec.py`; every test named there exists now.

| Requirement | Current behavior (file and symbol) | Gap | Failing test |
|---|---|---|---|
| 2.2 identifies repeated class-property patterns | `app/classprop_extract.py` `_detect`, for `repeat_detect.method_kind` "property": property, cached_property, setter, getter, deleter. The key is the syntax tree with class name and receiver masked | holds. Comments are not in the key; see limit 2 | `test_three_copies_are_untouched_and_the_fourth_is_shortened` |
| 2.3 only after the pattern appeared at least three times | `THRESHOLD = 3`: three copies stay in full, the fourth is shortened (probed) | holds; the stricter reading, see "Threshold" | `test_three_copies_are_untouched_and_the_fourth_is_shortened` |
| 2.2 a later copy is a short application of the shared property | signature and decorators stay; the body becomes `...  # identical to A0.label above` | **failed, fixed**: a setter, getter or deleter pointer also read `A0.label`, the same as the property's own pointer. It now reads `A0.label setter` (probed) | `test_a_setter_pointer_says_which_accessor_it_points_at` |
| The short form must mean what the original meant | a body with its own class name, `__class__`, zero-argument `super()` or `self.__x` is left intact and counted in `skipped.class_specific` (`repeat_detect._class_specific`) | **failed, fixed**: before, all three probed cases (own class name, `super()`, `self.__x`) were shortened | `test_a_body_that_names_its_own_class_is_never_shortened`, `test_a_body_using_super_or_a_private_name_is_never_shortened` |
| 2.3 a unique property is sent in full | any difference in the syntax tree is a different pattern | holds | `test_a_unique_property_is_sent_in_full` |
| 2.2 the reference is session-level | the ordered python blocks of system and user text in ONE request (`app/repeat_hoist.py` `RepeatLayer._slots`). No counts cross requests, no session id | holds with a narrow meaning | `test_session_means_one_request_and_nothing_carries_to_the_next` |
| 2.2 the original properties remain in the local cache | `_remember` and `original_of`: memory only, whole blocks, at most 256 entries and `code_layer.MEMO_CHARS` (4,000,000) characters | **built; one fault fixed**: two blocks differing only in a comment inside the shortened copy share one rewrite, and `original_of` returned the first block for both (probed). It now returns None for a shared rewrite, as `if_else_simplify._keep` does | `test_the_original_block_stays_in_a_memory_only_cache`, `test_the_original_cache_is_bounded`, `test_two_blocks_with_one_rewrite_never_return_the_wrong_original`, `test_the_original_cache_is_bounded_by_characters` |
| 2.3 every extraction is logged with tokens saved, under this layer | one row per applied call that succeeded (`app/more_layers.py` `_Sink.flush_code`). Shadow or a failed call books none | holds; tokens are an estimate (characters over 3.5) | `test_an_applied_extraction_is_logged_under_this_layer_with_tokens_and_no_prompt_text`, `test_shadow_books_no_row_and_every_kill_switch_leaves_the_body` |
| 7, 8 tokens and dollars are separate and never in routing savings | separate `layer_events` columns (`app/metrics.py` `record_layer_event`, `layer_summary`) | holds. Every turn is valued at the fresh input rate, though re-sent history may be a cache read, so the value may be too high | `test_dollars_are_a_separate_field_and_never_enter_routing_savings` |
| 7 both shown in the peek tagline and dashboard | tokens can show; dollars cannot. The basis `chars_over_3.5_no_tokenizer` is in neither `LAYER_BASES` (`cli/src/peek/tagline.js`) nor `LS_BASES` (`app/dashboard.html`), so both print "basis not stated" and withhold the dollar value | **not met, report only**: not this lane's files, and every layer with this basis has it. Read from code, not seen on screen | none here (`cli/test/layer_display_bases.test.js` owns the tables) |
| 8 kill switch | `CHEAPER_LAYER_CLASSPROP_EXTRACT` (default off), `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`; `x-cheaper-literal` also skips the request | holds | `test_shadow_books_no_row_and_every_kill_switch_leaves_the_body` |
| 8 p95 adds no more than 200 ms | the key masks names in place (`inst_extract._key`), and python is read in request order up to 200,000 characters (`inst_extract._BudgetedLayer`); later blocks are sent in full (`skipped.budget`) | **failed, fixed**: `process_text`, cold memo, median of 5 runs at load 21 to 23, went from 270 to 120 ms at 264k characters and from 680 to 125 ms at 660k. These are medians; the p95 test (10 cold runs) passed under 200 ms on FMP | `test_p95_added_latency_is_under_the_spec_200_ms`, `test_the_detector_never_deep_copies`; `test_the_budget_cuts_in_request_order_and_never_changes_earlier_bytes` (probed: holds) |
| 8 no routing, fingerprint or effort code; local only | the module imports the standard library, `code_layer`, `inst_extract` and `repeat_detect` | holds | `test_only_message_text_changes_and_no_routing_module_is_imported` |

### Threshold: two readings, an open choice for the owner

- **As built, kept (dispatcher, 2026-12-24):** three full copies, then shorten from the fourth. This meets 2.3 ("only applied
  after the same pattern has appeared at least three times") and matches `inst_extract`'s reading.
- **The other reading:** 2.2 says patterns that "appear more than twice", which can support shortening the third. The change
  would be `THRESHOLD = 2` in the module, plus the shared test's `THRESHOLD` entry, this layer's spec test, the catalog
  summary and this doc.

### Does the `method_extract` NO-GO apply? (`2026-12-21-split-set-method-extract.md`)

- **Applies: the ceiling.** Its only three-copy group in this repo was four `@property` forwarders in `router.py`, at the
  loose `names` tier, below break-even under its conservative costs. This layer's key is stricter: it keeps the method and
  attribute names. A count with that key over the 918 python files at this HEAD, all parsed, found 63 properties, 5 groups
  of two or more and **0 groups of three or more**, so 0 edits here under either threshold (counted twice, same result).
- **Does not apply: the shared table and the session key.** Those blocked a pointer into a table kept across requests. This
  layer writes a comment that names a copy still visible in the same request.
- **Its quote-back risk is smaller here, not gone.** `tool_result` text is never read, but a model can still quote pasted
  user text that was shortened.
- **Result:** the layer stays, default off. How often real traffic repeats a property four times is `unverified`.

### Known limits

1. **A pointer can be ambiguous.** If a class of the same name is defined again with another body for that property,
   `identical to A.x above` fits both (probed). So do nested classes: `O0.Meta.x` is labelled `Meta.x`. The first-label
   logic is in the shared `repeat_hoist.py`.
2. **A comment inside a shortened copy is lost on the wire** (probed), even `# KEEP`; there is no in-content opt-out.
3. **The store of originals has no reader in the gateway.** Only `original_of`, called by tests, reads it; the model cannot.
   It also fills in shadow mode, where nothing was replaced (probed); off stores nothing. Sibling docs disagree on it:
   `clear_collapse` and `if_else_simplify` built one, `rstrip_collapse` and `insert_collapse` declined to hold prompt text
   nobody reads, and `2026-12-21-inst-extract.md` asks for an owner decision.
4. **The request budget belongs to `inst_extract`.** `MAX_REQUEST_CHARS` there bounds both layers. The number of blocks is
   not bounded, only their characters.
5. **Out of date elsewhere, not edited:** `setter-extract`, `getter-extract` and `deleter-extract` docs say
   `classprop_extract` has no class-specific check; it does now. Those three layers still write the pointer without the
   accessor (probed for setter). `repeat_detect.SPECS["classprop_extract"]` still describes the old detector, unused here.

### Scope, acceptance and done

**Who:** the classprop_extract lane; affects only people who turn the layer on. **What and where:**
`app/classprop_extract.py`, its spec test and this doc; not the shared engine, the display, routing or effort code.
**When:** before a request is forwarded, in `shadow` or `on`. **How:** its own detector on the shared engine, reusing
`inst_extract`'s key and budget. **Why:** pointers could be misleading or untrue, and a large request could add more than
200 ms. **Rollback:** the kill switch, or revert the commit.

**Acceptance criteria.** Every test named above passes, as do `test_repeat_hoist_layers.py`, `test_b4_dunders.py` and
`test_inst_extract_spec.py`. Proving each fix by undoing it alone is the mutation check.

**Definition of done.** Module, tests and this doc are read back on `origin/dev` and the tests pass at that commit.
Always reported as not met or not verified: dollars in the tagline and dashboard, and how common repeats are in real traffic.

**Lock-step.** issue-reporter, backlog-groomer, sprint-planner and dev-implementer: the table above. reviewer and reviewer-qa:
`spec-author` checked the first change; no independent code review of the later fix. qa-runner: the tests above. auditor:
the table. uat-releaser, production-monitor, rollback-handler: N/A, the layer ships off and nothing was deployed.
sprint-reporter: the board row. Spec Kit: N/A, a small follow-up to a built module.

**Test results (2026-12-24, at `8b4adeeb` on `origin/dev`).** Six gateway test files on FMP with `/usr/local/bin/python3.11`
through heavy-run: 357 passed, 2 xfailed, 1 failed. The failure is `test_inst_extract_spec.py::test_dollars_are_a_separate_field_and_never_enter_routing_savings`,
in another lane's file: it compares two routing summaries that carry the wall clock (`timeseries.now`), so it fails when the
two calls land in different milliseconds. This layer's twin of that test drops the block. Mutation check on the spec test,
each guard undone alone in a copy: class-specific skip, threshold 2, shared-rewrite answer, accessor label and originals
store each turned their named tests red; the unchanged control passed 18 of 18.
