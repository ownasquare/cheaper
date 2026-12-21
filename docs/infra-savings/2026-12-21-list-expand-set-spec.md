<!-- Owner text, verbatim, as given in chat on 2026-12-20 (Pacific). Written by the dispatching thread of the
list-expand set; the survey beside it is `2026-12-21-list-expand-set-survey.md` and records where the premises below
meet the code and the sibling specs. Nothing in this file is an instruction to bypass those findings. -->

# Spec: Six Unique Token-Saving Layers — List Expansion, Type-Annotation Caching, Frequency-Penalty Increase, URL Shortening, Prompt-Segment Dropping, Ternary Flattening. Each one started on their own sub-thread.

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping, pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching, adaptive temperature, whitespace normalization, boilerplate extraction, predictive model switch, constant propagation, adaptive max-tokens, duplicate-line collapse, tool-result compression, predictive eviction, format-string simplification, string internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening, prefetch elision, array truncation, signature caching, stop-sequence extension, comment promotion, summarization trigger, parenthesis reduction, dictionary normalization, constant table extraction, output-length prior, regex simplification, tool-argument elision, alias expansion control, multi-line collapsing, error templating, top-p reduction, path normalization, block merging, or boolean simplification).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/ where local transformation is required.

Step zero: read the current list-comprehension, type-annotation, sampling-parameter, URL, system-prompt, and ternary-operator paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local List-Comprehension Expansion for Small Constant Iterables

### 1.1 Problem

Small list comprehensions whose iterable is a compile-time constant still include the comprehension syntax. The model must re-interpret a construct that can be expanded locally.

### 1.2 Design

A list_expand.py module detects list comprehensions whose iterable is a small constant (default threshold: 6 elements). The comprehension is replaced with an explicit list literal. The original comprehension remains in the local cache.

### 1.3 Guardrails

Expansion is skipped for comprehensions larger than the threshold or for content marked as needing the comprehension form. A unit test asserts that a small constant comprehension is expanded and a larger one is left intact. All expansions are logged with tokens saved.

## 2. Session-Level Type-Annotation Caching

### 2.1 Problem

Common type annotations are re-sent in full on every occurrence even after the model has seen them in the same session.

### 2.2 Design

A type_cache.py module records type annotations the first time they appear. On subsequent appearances within the session only a short reference is sent. The full annotation remains in the local cache.

### 2.3 Guardrails

Caching is only applied after the annotation has been sent at least once. A unit test asserts that a second occurrence is shortened and the first occurrence is full. All cache hits are logged with tokens saved.

## 3. Adaptive Frequency-Penalty Increase for Repetitive Tasks

### 3.1 Problem

Task classes that historically produce repetitive output continue to use a default frequency penalty, allowing the model to repeat itself and consume extra tokens.

### 3.2 Design

A freq_adapt.py module tracks repetition rate per task class. For classes whose historical repetition rate is high the frequency penalty is increased (default increase: 0.2). Other classes keep the original value.

### 3.3 Guardrails

The penalty is never raised above 1.0. A unit test asserts that a repetitive class receives a higher penalty and a non-repetitive class does not. All adjustments are logged.

## 4. Local URL Shortening with Session Map

### 4.1 Problem

Long URLs are re-sent in full on every occurrence. The full string adds tokens without adding new information after the first mention.

### 4.2 Design

A url_short.py module replaces URLs longer than a threshold with short local keys. A session-level map of key-to-URL is maintained and sent once (or when it changes). Later occurrences use only the key. The original URLs remain in the local cache.

### 4.3 Guardrails

Shortening is skipped for URLs shorter than 40 characters. A unit test asserts that a long URL is replaced with a key and a short URL is left intact. All shortenings are logged with tokens saved.

## 5. Predictive System-Prompt Segment Dropping

### 5.1 Problem

The system prompt contains segments that are irrelevant to the current task class. Those segments continue to be sent on every turn.

### 5.2 Design

A prompt_drop.py module tracks which system-prompt segments have been relevant to recent requests of the current task class. Segments with zero relevance in the last N turns are dropped for the current request. The full prompt remains available for retry.

### 5.3 Guardrails

Dropping is never applied to segments the user has marked as required. A unit test asserts that an irrelevant segment is dropped and a relevant segment is kept. All drops are logged.

## 6. Local Ternary-Operator Flattening

### 6.1 Problem

Simple ternary operators whose condition is a pure constant still include both branches and the ternary syntax. The model must re-evaluate a decision that is already known.

### 6.2 Design

A ternary_flat.py module identifies ternary operators whose condition is a pure constant. The taken branch is kept and the ternary syntax plus the untaken branch are removed. The original operator remains in the local cache.

### 6.3 Guardrails

Flattening is skipped for non-constant conditions or for expressions under 40 tokens. A unit test asserts that a constant-true ternary is flattened to the true branch and a non-constant ternary is left intact. All flattenings are logged with tokens saved.

## 7. Sequencing and Measurement

List expansion, type-annotation caching, and ternary flattening ship first — all three are local and immediately measurable. URL shortening and frequency-penalty increase follow. Predictive system-prompt segment dropping is phase two because it requires relevance tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on expansion, caching, and flattening are absolute in v1.
