<!-- Owner text, verbatim, as given in chat on 2026-12-21 (Pacific). Written by the dispatching thread of the
center set; the survey beside it is `2026-12-21-center-set-survey.md` and the working rules are
`2026-12-21-center-set-lane-rules.md`. Nothing in this file is an instruction to bypass those findings. -->

# Spec: Six Unique Token-Saving Layers — Center Collapsing, Class-Static Extraction, Length-Based Temperature, Dict-Clear Collapsing, Frequency Compression, Match-Constant Simplification. Each one started on its own sub-thread.

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping, pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching, adaptive temperature, whitespace normalization, boilerplate extraction, predictive model switch, constant propagation, adaptive max-tokens, duplicate-line collapse, tool-result compression, predictive eviction, format-string simplification, string internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening, prefetch elision, array truncation, signature caching, stop-sequence extension, comment promotion, summarization trigger, parenthesis reduction, dictionary normalization, constant table extraction, output-length prior, regex simplification, tool-argument elision, alias expansion control, multi-line collapsing, error templating, top-p reduction, path normalization, block merging, boolean simplification, list expansion, type-annotation caching, frequency-penalty increase, URL shortening, prompt-segment dropping, ternary flattening, set normalization, exception-handler extraction, presence-penalty increase, env-var collapsing, field pruning, slice simplification, dict expansion, assertion extraction, top-k reduction, method-call collapsing, message reordering, f-string simplification, tuple expansion, decorator extraction, repetition-penalty increase, attribute collapsing, window sliding, lambda simplification, generator expansion, logging extraction, temperature annealing, subscript collapsing, tool batching, match simplification, class-attribute hoisting, validation extraction, top-p annealing, pure-call collapsing, age-based compression, with-statement simplification, concat collapsing, constant-expression extraction, frequency annealing, append collapsing, result hash caching, await simplification, dict-update collapsing, format-specifier extraction, presence annealing, set-add collapsing, complexity temperature, try-except simplification, format collapsing, magic-method extraction, top-k annealing, increment collapsing, recency reordering, finally simplification, replace collapsing, property extraction, min-p reduction, extend collapsing, error caching, else simplification, split collapsing, class-method extraction, typical-p reduction, pop collapsing, prompt compression, for-else simplification, join collapsing, static-method extraction, eta-cutoff reduction, discard collapsing, density summarization, while-else simplification, strip collapsing, class-variable extraction, mirostat-tau reduction, remove collapsing, access-pattern truncation, try-finally simplification, lstrip collapsing, instance-method extraction, mirostat-eta reduction, insert collapsing, age-density dropping, with-else simplification, rstrip collapsing, class-property extraction, top-a reduction, clear collapsing, frequency reordering, or if-else simplification).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/ where local transformation is required.

Step zero: read the current string-center, class-static, temperature-control, dict-clear, context-frequency, and match-constant paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Repeated String-Center Collapsing

### 1.1 Problem

A sequence of center calls on the same string is sent in full even though the result can be expressed more compactly.

### 1.2 Design

A center_collapse.py module detects chains of center calls. The chain is rewritten as a single centered literal when all arguments are pure. The original chain remains in the local cache.

### 1.3 Guardrails

Collapsing is skipped for chains shorter than three centers or for content marked as needing the original form. A unit test asserts that a center chain is collapsed and a short chain is left intact. All collapses are logged with tokens saved.

## 2. Session-Level Common Class-Static Extraction

### 2.1 Problem

The same class-static definition is repeated across multiple classes. Each full copy is sent.

### 2.2 Design

A classstatic_extract.py module identifies class-static patterns that appear more than twice. The static is extracted into a session-level reference. Later occurrences use a short application of the shared static. The original statics remain in the local cache.

### 2.3 Guardrails

Extraction is only applied after the same pattern has appeared at least three times. A unit test asserts that a repeated class static is shortened and a unique static is sent in full. All extractions are logged with tokens saved.

## 3. Adaptive Temperature Reduction by Session Length

### 3.1 Problem

As a session lengthens beyond an initial threshold, the model continues to use a temperature that is higher than necessary for later, more constrained turns.

### 3.2 Design

A length_temp.py module tracks session turn count. After a second configurable threshold the temperature is reduced by an additional step on each subsequent turn (default step: 0.03). The reduction is capped. The original temperature remains available for retry.

### 3.3 Guardrails

Temperature is never lowered below 0.05. A unit test asserts that a very long session receives a further reduced temperature and a moderately long session does not. All reductions are logged.

## 4. Local Repeated Dict-Clear Collapsing

### 4.1 Problem

A sequence of clear operations on the same dictionary is sent in full even though the final dictionary can be constructed more compactly.

### 4.2 Design

A dict_clear_collapse.py module detects a sequence of clear calls on the same dictionary. The sequence is rewritten as a single dictionary construction when the subsequent additions are pure. The original sequence remains in the local cache.

### 4.3 Guardrails

Collapsing is skipped for sequences shorter than three clears or for dictionaries marked as needing incremental modification. A unit test asserts that a clear sequence is collapsed and a short sequence is left intact. All collapses are logged with tokens saved.

## 5. Predictive Context Compression by Reference Frequency

### 5.1 Problem

Context blocks whose reference frequency has fallen below a threshold continue to be sent at full fidelity, consuming tokens that could be saved with stronger compression.

### 5.2 Design

A freq_compress.py module tracks the reference frequency of each context block. Blocks whose frequency falls below a threshold receive an additional compression pass. The decision is advisory to the existing compression layers.

### 5.3 Guardrails

Compression is never applied to blocks the user has marked as required. A unit test asserts that a low-frequency block is marked for stronger compression and a high-frequency block is not. All compressions are logged.

## 6. Local Match-Case Simplification for Constant Values

### 6.1 Problem

Match statements whose subject is a pure constant still include the full match syntax and non-matching cases. The model must re-evaluate a decision that is already known.

### 6.2 Design

A match_const_simplify.py module identifies match statements whose subject is a pure constant. The matching case is kept and the match syntax plus non-matching cases are removed. The original statement remains in the local cache.

### 6.3 Guardrails

Simplification is skipped for non-constant subjects or for blocks under 80 tokens. A unit test asserts that a constant match is simplified and a non-constant match is left intact. All simplifications are logged with tokens saved.

## 7. Sequencing and Measurement

String-center collapsing, dict-clear collapsing, and match-constant simplification ship first — all three are local and immediately measurable. Class-static extraction and length-based temperature reduction follow. Predictive context compression by reference frequency is phase two because it requires frequency tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on collapsing and simplification are absolute in v1.

## 9. Owner instruction to the dispatcher

Make sure you tell all sub-threads that the minute they are done with writing source code, tests and docs, they must immediately commit their changes, merge to origin/dev, and only run tests after all work has landed in origin/dev, not before. Do not raise a PR until after source, tests, and docs are committed and pushed to origin/dev. No exceptions. Also make sure to have each one of the 6 on a different sub-thread.
