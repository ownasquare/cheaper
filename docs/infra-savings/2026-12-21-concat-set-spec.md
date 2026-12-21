<!-- Owner text, verbatim, as given in chat on 2026-12-20 (Pacific). Written by the dispatching thread of the
concat set; the survey beside it is `2026-12-21-concat-set-survey.md` and records where the premises below meet the
code and the sibling specs. Nothing in this file is an instruction to bypass those findings. -->

# Spec: Six Unique Token-Saving Layers — Concat Collapsing, Constant-Expression Extraction, Frequency Annealing, Append Collapsing, Result Hash Caching, Await Simplification. Each one started on their own sub-thread.

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping, pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching, adaptive temperature, whitespace normalization, boilerplate extraction, predictive model switch, constant propagation, adaptive max-tokens, duplicate-line collapse, tool-result compression, predictive eviction, format-string simplification, string internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening, prefetch elision, array truncation, signature caching, stop-sequence extension, comment promotion, summarization trigger, parenthesis reduction, dictionary normalization, constant table extraction, output-length prior, regex simplification, tool-argument elision, alias expansion control, multi-line collapsing, error templating, top-p reduction, path normalization, block merging, boolean simplification, list expansion, type-annotation caching, frequency-penalty increase, URL shortening, prompt-segment dropping, ternary flattening, set normalization, exception-handler extraction, presence-penalty increase, env-var collapsing, field pruning, slice simplification, dict expansion, assertion extraction, top-k reduction, method-call collapsing, message reordering, f-string simplification, tuple expansion, decorator extraction, repetition-penalty increase, attribute collapsing, window sliding, lambda simplification, generator expansion, logging extraction, temperature annealing, subscript collapsing, tool batching, match simplification, class-attribute hoisting, validation extraction, top-p annealing, pure-call collapsing, age-based compression, or with-statement simplification).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/ where local transformation is required.

Step zero: read the current string-concatenation, constant-expression, sampling-parameter, list-append, tool-result, and async-await paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Repeated String-Concatenation Collapsing

### 1.1 Problem

A sequence of string concatenations within a block is sent in full even though the result can be expressed more compactly.

### 1.2 Design

A concat_collapse.py module detects chains of string concatenations. The chain is rewritten as a single join or literal when all parts are pure. The original chain remains in the local cache.

### 1.3 Guardrails

Collapsing is skipped for chains shorter than three concatenations or for content marked as needing the original form. A unit test asserts that a concatenation chain is collapsed and a short chain is left intact. All collapses are logged with tokens saved.

## 2. Session-Level Common Constant-Expression Extraction

### 2.1 Problem

The same pure constant expression is written out in full many times across a session. Each full copy is sent.

### 2.2 Design

A const_expr.py module tracks pure constant expressions that appear more than three times. Those expressions are extracted into a session-level table that is sent once. Later occurrences are replaced with short table references. The full expressions remain in the local cache.

### 2.3 Guardrails

Extraction is only applied after an expression has appeared at least four times. A unit test asserts that a repeated expression is replaced with a reference and a unique expression is left full. All extractions are logged with tokens saved.

## 3. Adaptive Frequency-Penalty Annealing for Long Sessions

### 3.1 Problem

As a session lengthens, the model continues to use the initial frequency penalty even though later turns benefit from stronger discouragement of repetition.

### 3.2 Design

A freq_anneal.py module tracks session turn count. After a configurable turn threshold the frequency penalty is increased by a small step on each subsequent turn (default step: 0.03). The increase is capped. The original penalty remains available for retry.

### 3.3 Guardrails

The penalty is never raised above 1.0. A unit test asserts that a long session receives a higher penalty and a short session does not. All anneal steps are logged.

## 4. Local Repeated List-Append Collapsing

### 4.1 Problem

A sequence of append operations on the same list is sent in full even though the final list can be constructed more compactly.

### 4.2 Design

An append_collapse.py module detects a sequence of append calls on the same list. The sequence is rewritten as a single list construction when the appended values are pure. The original sequence remains in the local cache.

### 4.3 Guardrails

Collapsing is skipped for sequences shorter than three appends or for lists marked as needing incremental construction. A unit test asserts that an append sequence is collapsed and a short sequence is left intact. All collapses are logged with tokens saved.

## 5. Predictive Tool-Result Caching by Content Hash

### 5.1 Problem

Identical tool results are re-sent in full even when the content has not changed since the previous occurrence.

### 5.2 Design

A result_hash.py module computes a stable hash of each tool result. On a subsequent identical result the full content is replaced with a short hash reference that the local assembler expands before the provider call. The cache is session-scoped.

### 5.3 Guardrails

Caching is only applied to results longer than 100 tokens. A unit test asserts that an identical result is replaced with a reference and a unique result is sent in full. All cache hits are logged with tokens saved.

## 6. Local Async-Await Simplification for Constant Awaits

### 6.1 Problem

Await expressions whose argument is a pure constant still include the await syntax. The model must re-interpret a construct that can be simplified.

### 6.2 Design

An await_simplify.py module identifies await expressions whose argument is a pure constant. The await is replaced with the constant value. The original expression remains in the local cache.

### 6.3 Guardrails

Simplification is skipped for non-constant arguments or for expressions under 30 tokens. A unit test asserts that a constant await is simplified and a non-constant await is left intact. All simplifications are logged with tokens saved.

## 7. Sequencing and Measurement

String-concatenation collapsing, list-append collapsing, and await simplification ship first — all three are local and immediately measurable. Constant-expression extraction and frequency-penalty annealing follow. Predictive tool-result caching by hash is phase two because it requires content-hash tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on collapsing and simplification are absolute in v1.
