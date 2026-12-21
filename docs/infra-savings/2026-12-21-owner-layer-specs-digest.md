# Digest of the owner's layer specs (the text the agents cannot otherwise see)

Written 2026-12-21 by the all-layers orchestrator thread from the owner's 31 pasted specs ("Six Unique Token-Saving Layers"). Every
spec shares sections 0 and 8: layers are additive, each has a per-request or per-session kill switch, no routing/fingerprint/effort code
is modified, no layer may add more than 200 ms at p95 on the critical path, savings are logged as tokens avoided and dollars avoided in
categories separate from routing savings, and local-only constraints on rewriting are absolute in v1. Every layer's guardrail text also
requires: an unit test for the handled case and the left-intact case, and every event logged with tokens saved. "Original stays in the
local cache" has no wire path (see `2026-12-21-code-layer-engine.md`). `min` = a block under that many tokens is skipped (tokens ~ chars / 3.5).

Format: `id` (set, section): design. Guard: the owner's guardrail with its numbers. Seq = the owner's shipping order for that set
("first" = ship first, "phase two" = needs tracking across turns).

## A. Expression folding and text normalization (kind code; reuse `const_eval.py`, `code_layer.py`)

- `const_fold` (import-prune 4): walk code blocks and simple arithmetic or string expressions in the prompt; replace pure constant sub-expressions with the computed result. Guard: side-effect-free operations only; skip expressions marked needing to stay symbolic. Seq first.
- `bool_simplify` (multi-line 6): evaluate pure constant sub-expressions of boolean expressions and substitute the result. Guard: skip side effects; min 80. Seq first.
- `paren_reduce` (array-trunc 6): parse expressions and remove parentheses that do not change evaluation order under standard precedence. Guard: skip expressions marked needing explicit parentheses; min 60. Seq first.
- `fmt_simplify` (constant-propagation 6): format strings whose arguments are pure constants are evaluated and the literal substituted; unresolved placeholders remain. Guard: pure string formatting only; skip templates marked symbolic.
- `format_collapse` (format 1): chains of `.format` calls rewritten as one formatted literal when all arguments are pure. Guard: chains under three skipped; skip content marked needing the original form.
- `incr_collapse` (format 4): a sequence of increment operations on the same counter rewritten as one assignment when the increments are pure. Guard: under three increments skipped; skip counters marked needing incremental updates.
- `concat_collapse` (concat 1): chains of string concatenations rewritten as one join or literal when all parts are pure. Guard: chains under three skipped. Seq first.
- `fstring_simplify` (dict-expand 6): evaluate pure-constant interpolations in f-strings and substitute the literal. Guard: skip non-constant interpolations; min 40. Seq first.
- `tuple_expand` (tuple 1): tuple unpackings whose source is a small compile-time constant (default threshold 4 elements) become explicit assignments. Guard: larger skipped. Seq first.
- `gen_expand` (gen 1): generator expressions over a small constant source (threshold 5 elements) become an explicit list or sequence. Guard: larger skipped.
- `list_expand` (list-expand 1): list comprehensions over a small constant iterable (threshold 6) become an explicit list literal. Guard: larger skipped.
- `dict_expand` (dict-expand 1): dict comprehensions over a small constant source (threshold 5 items) become a dict literal. Guard: larger skipped.
- `lambda_simplify` (tuple 6): simple lambdas with a pure-expression body replaced by an equivalent inline form or a short named helper. Guard: skip side effects; min 30.
- `cf_flatten` (intern 5): if-else chains whose conditions are pure constants are flattened to the taken arm. Guard: min 100. Seq first.
- `num_compress` (intern 3): numeric literals above a size threshold replaced by a shorter exact equivalent (scientific notation, hex, named constant). Guard: skip numbers in string contexts or marked needing exact decimal. Seq first.
- `string_intern` (intern 1): identical string literals (>= 16 characters) inside one block: first intact, later copies replaced by a short intern reference expanded locally before the provider call. Guard: shorter than 16 characters or marked literal skipped. Seq first.
- `multiline_collapse` (multi-line 1): string literals whose internal newlines are only whitespace rewritten as single-line strings. Guard: skip when internal lines hold non-whitespace content or the content needs literal newlines. Seq first.
- `ws_norm` (fragment 4): collapse consecutive blank lines to one, strip trailing whitespace, normalize punctuation spacing; applied after the other local transformations. Guard: skip literal content; min 50. Seq first.
- `comment_strip` (dead-branch 4): remove line and block comments (regex or light parsing); comments with a preservation marker (`// keep`, `/* essential */`) stay. Guard: skip files under 80 tokens or marked needing full comments. Seq first.
- `slice_simplify` (set-norm 6): rewrite slices to the shortest form selecting the same items (drop default bounds). Guard: skip slices marked needing explicit bounds; min 30. Seq first.
- `dict_norm` (dict-norm 1): dedupe dictionary literal keys (keep the last) and sort the rest. Guard: dictionaries under 6 keys or marked order-sensitive skipped. Seq first.
- `split_collapse` (split 1): chains of `split` calls rewritten as one split literal when pure. Guard: chains under three skipped. Seq first.
- `dead_branch` (dead-branch 1): lightweight static analysis strips constant-false branches and branches never entered. Guard: min 150; skip when confidence is low. Seq first.
- `import_prune` (import-prune 1): strip imports not referenced in the block. Guard: min 100; skip code marked needing full imports. Seq first.
- `regex_simplify`, `type_strip`, `dead_code`, `docstring_compress`: check origin/dev first; they may already exist (`cli/assets/gateway/app/`).

## B. Session-level extraction and repeated-pattern layers (stateful: they use the `session` argument; the first occurrence always stays in full)

Wire-form rule: a later copy may be replaced only by a reference the model can resolve from text it still sees in the SAME request (the first full copy, or a table sent once at the head). If no such sound form exists, the layer is measure-only and its doc says so.
- `inst_extract` (lstrip 2), `magic_extract` (format 2), `static_extract` (join 2), `staticmethod_extract` (rjust 2), `classmethod_extract` (ljust 2), `method_extract` (split 2, class-method), `classprop_extract` (rstrip 2), `classstatic_extract` (center 2): the same instance / magic / static / classmethod / class-method / class-property / class-static definition repeated across classes; extract into a session-level reference; later occurrences use a short application of the shared definition. Guard: only after the same pattern appeared at least THREE times; a unique definition is sent in full.
- `decorator_extract` (tuple 2): same decorator pattern repeated across functions; Guard: at least three times.
- `class_hoist` (class-hoist 1): class attributes appearing more than three times go to a session table sent once. Guard: at least FOUR times.
- `valid_extract` (class-hoist 2), `assert_extract` (dict-expand 2), `log_extract` (gen 2): validation checks / assertion patterns / logging statements repeated; extract into a shared reference, later ones a short call. Guard: at least three times.
- `lambda_to_def` (ljust 6): a simple lambda repeated more than twice becomes a short named function sent once. Guard: at least three times.
- `const_expr` (concat 2), `const_table` (dict-norm 2), `fmt_spec` (dict-update 2): pure constant expressions / constant values / format specifiers appearing more than three times go to a session table sent once; later ones are table references. Guard: at least FOUR times.
- `pure_collapse` (class-hoist 4), `attr_collapse` (tuple 4), `sub_collapse` (gen 4), `method_collapse` (dict-expand 4): the same pure-function call / attribute access / subscript / method call on the same receiver repeated within a block; first stays, later ones become a short local binding. Guard: fewer than three occurrences skipped; skip anything with side effects or marked mutable.
- `template_specialize` (intern 4): an instruction template filled with the same constants more than once; after the first full expansion replace by a short reference. Guard: only after the same filled template appeared at least twice.
- `boilerplate_extract` (fragment 5): blocks appearing more than twice and over a minimum length extracted into a session table, replaced by pointers. Guard: skip when total savings are under 80 tokens.
- `type_cache` (list-expand 2), `sig_cache` (array-trunc 2): type annotations / function signatures seen once are later sent as a short reference (signature: name plus reference). Guard: only after the first full send.
- `comment_promote` (array-trunc 4): comments appearing more than twice that carry an explicit critical marker become one session-level note; non-critical comments stay.
- `entity_coref` (dead-branch 3): after the first full mention in the session an entity (file path, function, variable, class) is replaced by a short reference or alias. Guard: only after one full mention.
- `alias_control` (dict-norm 6): prefer the shortest unambiguous import alias; keep a unique alias short, expand a colliding one. Guard: skip imports marked needing the full name.
- `url_short` (list-expand 4): URLs of 40 characters or more replaced by short local keys with a key-to-URL map sent once. Guard: shorter URLs left intact.
- `synonym_compress` (dead-branch 2): a curated dictionary of verbose phrases replaced by verified shorter ones, a final pass. Guard: skip user text marked literal.

## C. Sampling-parameter planners (kind plan; shadow-first, write-gated exactly like `temp_adapt.py` / `presence_adapt.py`: the API rejects sampling fields on current models, so these record the value they would set)

- Deterministic-task reductions (use the existing deterministic heuristics): `mirostat_eta_adapt` (lstrip 3) mirostat-eta -0.1, floor 0.01; `eta_adapt` (join 3) eta-cutoff -0.05, floor 0.01; `topa_adapt` (rstrip 3) top-a -0.1, floor 0.0; `topk_adapt` (dict-expand 3) top-k -20, floor 10; `typicalp_adapt` (split 3) typical-p -0.1, floor 0.5. Open-ended requests keep the original value.
- Session-length annealing (a configurable turn threshold, then one step per turn, capped; the original stays available for retry): `topk_anneal` (format 3) top-k -5, floor 10; `freq_anneal` (concat 3) frequency penalty +0.03, cap 1.0; `presence_anneal` (dict-update 3) presence penalty +0.02, cap 1.0; `temp_anneal` (gen 3) temperature -0.02, floor 0.1; `topp_anneal` (class-hoist 3) top-p -0.01, floor 0.6.
- Second-threshold further reductions after a longer session: `length_topp` (ljust 3) top-p -0.02, floor 0.5; `length_freq` (rjust 3) frequency penalty -0.02, floor 0.0; `length_temp` (center 3) temperature -0.03, floor 0.05.
- Task-class adaptations: `rep_adapt` (tuple 3) repetition penalty +0.25 (cap 1.2) for classes with a high looping rate; `freq_adapt` (list-expand 3) frequency penalty +0.2 (cap 1.0) for classes with a high repetition rate; `complexity_temp` (dict-update 5) temperature -0.2 (floor 0.1) for low-complexity requests, from lightweight heuristics (code present, length, keywords); phase two.
- Output shaping: `length_prior` (dict-norm 3) keep the median output length per task class and add a short system note of the typical length, only when the median is under 120 tokens; `stop_opt` (import-prune 3) a per-vendor table of extra stop sequences, only for explicitly tested vendors, table updated only from logged early stops, original stop list always kept; `stop_extend` (array-trunc 3) per task class, a stop sequence only if it ended at least 70 percent of prior responses without cutting useful content; `short_answer` (batch C 5) high-frequency query classes (status checks, simple lookups, yes/no) constrained to an ultra-short grammar through provider stop sequences, only for classes with a proven success rate, normal generation as fallback.

## D. Advisory scorers over context blocks, tools and requests (kind advise; they record counts and sizes of what they WOULD drop, reorder, merge or summarize and never edit the request; the existing pruning layers stay the deciders; never touch a block the user marked required or position-sensitive)

- `age_density_drop` (lstrip 5, phase two): track each block's age and token density; blocks both old and high-density are marked for dropping or summarization.
- `recency_reorder` (format 5, phase two): track the most recent reference turn per block; most recently referenced first. Guard: never position-sensitive blocks.
- `density_sum` (join 5, phase two): density-to-recent-reference-rate ratio over a threshold marks a block for earlier summarization.
- `age_compress` (class-hoist 5, phase two): blocks older than a turn threshold get an additional compression pass (summarize or truncate).
- `window_slide` (tuple 5, phase two): near capacity, the oldest items under a relevance cutoff are dropped or summarized.
- `freq_reorder` (rstrip 5, phase two): reorder system-prompt segments so those most often relevant to the task class come first; original order kept for retry. `msg_reorder` (dict-expand 5, phase two): same idea for system-message segments by relevance.
- `freq_compress` (center 5, phase two): blocks whose reference frequency falls below a threshold get a stronger compression pass.
- `sim_merge` (rjust 5, phase two): adjacent highly similar blocks merged (shared content once plus unique suffixes). Guard: skip when expected savings are under 50 tokens.
- `eviction_predict` (constant-propagation 5, phase two): turns since last reference below a configurable rate marks a block for earlier eviction or summarization.
- `preflight_budget` (dead-branch 5, phase two): estimate tokens before the request is finalized; over the soft threshold for the provider and model, summarize or drop the lowest-priority blocks; errs toward keeping required blocks.
- `tool_batch` (gen 5, phase two): pairs of tools historically called together with no data dependence are batched into one turn; never when a dependence is detected.
- `default_elide` (ljust 5, phase two): tool arguments that matched their default on all recent calls of that tool, per session, are omitted; never required arguments or arguments the user asked for.
- `incremental_tools` (second-wave 4): tool results over a size threshold first get a short manifest (path, size, structure summary); the model asks for ranges; skip results under 2,000 tokens or atomic tools; a manifest-then-full-result request is a miss and above a 10 percent miss rate the layer disables itself for that tool.
- `tool_compress` (constant-propagation 4): by result type, long lists keep first N and last M plus a count, large objects keep keys plus a size note, verbose logs keep error and warning lines; full result stays cached. Guard: skip results under 200 tokens or tools needing full fidelity.
- `result_fingerprint` (import-prune 5), `result_hash` (concat 5): session-scoped hash of the inputs / of the content of pure tool results; an identical later result is replaced by a short reference. Guard: only deterministic results; result_hash only above 100 tokens.
- `fragment_cache` (fragment 2): fragments over 40 tokens hashed; a repeated one replaced by a reference the local assembler expands; session scoped.
- `skeleton_reuse` (fourth-wave 3): stable structural blocks hashed and stored; later calls send them by reference; a full render fallback always exists.
- `request_collapse` (fourth-wave 5): identical in-flight requests (same normalized fingerprint) served the first one's result within a 500 ms window; never for non-idempotent or latency-sensitive requests; never delays the first.
- `model_race` (net-new 4): for eligible task classes (explain, review, light code fix) launch the cheapest viable model and the next tier in parallel, return the first result passing a lightweight quality check, cancel the other for real; disabled by default for high-stakes or latency-sensitive requests; auto-disables for a task class when race cost exceeds the single-call baseline by more than 20 percent over a rolling window.
- `cheap_validate` (unique six 3): a small model watches the expensive model's stream and, when it judges the answer complete and valid, the stream is cancelled; skipped for high-stakes classes; two signals preferred before cancelling; a long valid answer must not be cut early.
- `budget_allocator` (unique six 5): track the remaining session budget (user set or derived), estimate remaining turns, give a per-turn token ceiling that tightens as the budget depletes; never below a minimum viable size for the task class; the user can override.
- `tool_result_cache` (second-wave 6): key a tool result by a hash of tool name, arguments and a content fingerprint (file mtime plus size, or command plus cwd); a hit skips re-execution; invalidated when the fingerprint changes; local only; disabled for tools with side effects.

## E. Already built (do not rebuild; check `cli/assets/gateway/app/` first)
Chain layers (lstrip, rstrip, ljust, rjust, center, join), the ten sequence collapsers, the twelve constant-condition layers (in progress), and all modules merged from the old account's PRs. The authoritative list is `layer_catalog.py` plus the module files on origin/dev.
