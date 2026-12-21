# Six unique token-saving layers, dict-update set: the owner's spec

The owner's text, verbatim, as given to the dispatching thread on 2026-12-20 (Pacific). Survey, collision map and
premise checks: `docs/infra-savings/2026-12-21-dict-update-set-survey.md`. Nothing below was edited.

---

# Spec: Six Unique Token-Saving Layers — Dict-Update Collapsing, Format-Specifier Extraction, Presence Annealing, Set-Add Collapsing, Complexity Temperature, Try-Except Simplification. Each one started on their own sub-thread.

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping, pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching, adaptive temperature, whitespace normalization, boilerplate extraction, predictive model switch, constant propagation, adaptive max-tokens, duplicate-line collapse, tool-result compression, predictive eviction, format-string simplification, string internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening, prefetch elision, array truncation, signature caching, stop-sequence extension, comment promotion, summarization trigger, parenthesis reduction, dictionary normalization, constant table extraction, output-length prior, regex simplification, tool-argument elision, alias expansion control, multi-line collapsing, error templating, top-p reduction, path normalization, block merging, boolean simplification, list expansion, type-annotation caching, frequency-penalty increase, URL shortening, prompt-segment dropping, ternary flattening, set normalization, exception-handler extraction, presence-penalty increase, env-var collapsing, field pruning, slice simplification, dict expansion, assertion extraction, top-k reduction, method-call collapsing, message reordering, f-string simplification, tuple expansion, decorator extraction, repetition-penalty increase, attribute collapsing, window sliding, lambda simplification, generator expansion, logging extraction, temperature annealing, subscript collapsing, tool batching, match simplification, class-attribute hoisting, validation extraction, top-p annealing, pure-call collapsing, age-based compression, with-statement simplification, concat collapsing, constant-expression extraction, frequency annealing, append collapsing, result hash caching, or await simplification).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/ where local transformation is required.

Step zero: read the current dictionary-update, format-specifier, sampling-parameter, set-add, complexity-estimation, and try-except paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Repeated Dictionary-Update Collapsing

### 1.1 Problem

A sequence of update operations on the same dictionary is sent in full even though the final dictionary can be constructed more compactly.

### 1.2 Design

A dict_update_collapse.py module detects a sequence of update calls on the same dictionary. The sequence is rewritten as a single dictionary construction when the updated values are pure. The original sequence remains in the local cache.

### 1.3 Guardrails

Collapsing is skipped for sequences shorter than three updates or for dictionaries marked as needing incremental construction. A unit test asserts that an update sequence is collapsed and a short sequence is left intact. All collapses are logged with tokens saved.

## 2. Session-Level Common Format-Specifier Extraction

### 2.1 Problem

The same format specifier is written out in full many times across a session. Each full copy is sent.

### 2.2 Design

A fmt_spec.py module tracks format specifiers that appear more than three times. Those specifiers are extracted into a session-level table that is sent once. Later occurrences are replaced with short table references. The full specifiers remain in the local cache.

### 2.3 Guardrails

Extraction is only applied after a specifier has appeared at least four times. A unit test asserts that a repeated specifier is replaced with a reference and a unique specifier is left full. All extractions are logged with tokens saved.

## 3. Adaptive Presence-Penalty Annealing for Long Sessions

### 3.1 Problem

As a session lengthens, the model continues to use the initial presence penalty even though later turns benefit from stronger discouragement of off-topic content.

### 3.2 Design

A presence_anneal.py module tracks session turn count. After a configurable turn threshold the presence penalty is increased by a small step on each subsequent turn (default step: 0.02). The increase is capped. The original penalty remains available for retry.

### 3.3 Guardrails

The penalty is never raised above 1.0. A unit test asserts that a long session receives a higher penalty and a short session does not. All anneal steps are logged.

## 4. Local Repeated Set-Add Collapsing

### 4.1 Problem

A sequence of add operations on the same set is sent in full even though the final set can be constructed more compactly.

### 4.2 Design

A set_add_collapse.py module detects a sequence of add calls on the same set. The sequence is rewritten as a single set construction when the added values are pure. The original sequence remains in the local cache.

### 4.3 Guardrails

Collapsing is skipped for sequences shorter than three adds or for sets marked as needing incremental construction. A unit test asserts that an add sequence is collapsed and a short sequence is left intact. All collapses are logged with tokens saved.

## 5. Predictive Temperature Adjustment by Task Complexity

### 5.1 Problem

Low-complexity requests continue to use a temperature suited for open-ended work, producing longer or more variable output than necessary.

### 5.2 Design

A complexity_temp.py module estimates request complexity using lightweight heuristics (presence of code, length, keyword signals). For low-complexity requests the temperature is lowered (default reduction: 0.2). High-complexity requests keep the original value.

### 5.3 Guardrails

Temperature is never lowered below 0.1. A unit test asserts that a low-complexity request receives a reduced temperature and a high-complexity request does not. All adjustments are logged.

## 6. Local Try-Except Simplification for Constant Exception Types

### 6.1 Problem

Try-except blocks whose exception type is a pure constant that cannot be raised still include the try-except syntax. The model must re-interpret a construct that can be simplified.

### 6.2 Design

A try_simplify.py module identifies try-except blocks whose exception type is a pure constant known not to be raised by the body. The body is kept and the try-except syntax is removed. The original block remains in the local cache.

### 6.3 Guardrails

Simplification is skipped for non-constant exception types or for blocks under 60 tokens. A unit test asserts that a constant try-except is simplified and a non-constant one is left intact. All simplifications are logged with tokens saved.

## 7. Sequencing and Measurement

Dictionary-update collapsing, set-add collapsing, and try-except simplification ship first — all three are local and immediately measurable. Format-specifier extraction and presence-penalty annealing follow. Predictive temperature adjustment by complexity is phase two because it requires complexity calibration.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on collapsing and simplification are absolute in v1.

