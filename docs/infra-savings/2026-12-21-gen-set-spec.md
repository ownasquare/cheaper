<!-- Owner text, verbatim, as given in chat on 2026-12-20 (Pacific). Written by the dispatching thread of the
generator set; the survey beside it is `2026-12-21-gen-set-survey.md` and records where the premises below meet the
code and the sibling specs. Nothing in this file is an instruction to bypass those findings. -->

# Spec: Six Unique Token-Saving Layers — Generator Expansion, Logging Extraction, Temperature Annealing, Subscript Collapsing, Tool Batching, Match Simplification. Each one worked on its own sub-thread

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping, pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching, adaptive temperature, whitespace normalization, boilerplate extraction, predictive model switch, constant propagation, adaptive max-tokens, duplicate-line collapse, tool-result compression, predictive eviction, format-string simplification, string internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening, prefetch elision, array truncation, signature caching, stop-sequence extension, comment promotion, summarization trigger, parenthesis reduction, dictionary normalization, constant table extraction, output-length prior, regex simplification, tool-argument elision, alias expansion control, multi-line collapsing, error templating, top-p reduction, path normalization, block merging, boolean simplification, list expansion, type-annotation caching, frequency-penalty increase, URL shortening, prompt-segment dropping, ternary flattening, set normalization, exception-handler extraction, presence-penalty increase, env-var collapsing, field pruning, slice simplification, dict expansion, assertion extraction, top-k reduction, method-call collapsing, message reordering, f-string simplification, tuple expansion, decorator extraction, repetition-penalty increase, attribute collapsing, window sliding, or lambda simplification).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/ where local transformation is required.

Step zero: read the current generator-expression, logging, temperature-control, subscript-access, tool-call, and match-statement paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Generator-Expression Expansion for Small Constant Sources

### 1.1 Problem

Small generator expressions whose source is a compile-time constant still include the generator syntax. The model must re-interpret a construct that can be expanded locally.

### 1.2 Design

A gen_expand.py module detects generator expressions whose source is a small constant (default threshold: 5 elements). The generator is replaced with an explicit list or sequence. The original generator remains in the local cache.

### 1.3 Guardrails

Expansion is skipped for generators larger than the threshold or for content marked as needing the generator form. A unit test asserts that a small constant generator is expanded and a larger one is left intact. All expansions are logged with tokens saved.

## 2. Session-Level Common Logging-Statement Extraction

### 2.1 Problem

The same logging pattern is repeated across multiple blocks. Each full copy is sent.

### 2.2 Design

A log_extract.py module identifies logging patterns that appear more than twice. The pattern is extracted into a session-level reference. Later occurrences use a short call to the shared logger. The original statements remain in the local cache.

### 2.3 Guardrails

Extraction is only applied after the same pattern has appeared at least three times. A unit test asserts that a repeated logging statement is shortened and a unique statement is sent in full. All extractions are logged with tokens saved.

## 3. Adaptive Temperature Annealing for Long Sessions

### 3.1 Problem

As a session lengthens, the model continues to use the initial temperature even though later turns benefit from more consistent, less variable output.

### 3.2 Design

A temp_anneal.py module tracks session turn count. After a configurable turn threshold the temperature is reduced by a small step on each subsequent turn (default step: 0.02). The reduction is capped. The original temperature remains available for retry.

### 3.3 Guardrails

Temperature is never lowered below 0.1. A unit test asserts that a long session receives a reduced temperature and a short session does not. All anneal steps are logged.

## 4. Local Repeated Subscript Collapsing

### 4.1 Problem

The same subscript is accessed multiple times on the same container within a block. Each access is sent even though the value is constant for the request.

### 4.2 Design

A sub_collapse.py module detects repeated subscript accesses on the same container. The first access is left intact; later accesses are replaced with a short local binding. The original accesses remain in the local cache.

### 4.3 Guardrails

Collapsing is skipped for accesses that appear fewer than three times or for containers marked as mutable in a way that invalidates the binding. A unit test asserts that repeated accesses are collapsed and a single access is left intact. All collapses are logged with tokens saved.

## 5. Predictive Tool-Call Batching by Dependency

### 5.1 Problem

Independent tool calls that the model has historically issued in the same turn are still sent sequentially, adding overhead and intermediate tokens.

### 5.2 Design

A tool_batch.py module tracks pairs of tools that have been called together without data dependence. When the current request is about to issue one of the pair the second is included in the same turn if it is still pending. The decision is advisory to the existing tool-execution logic.

### 5.3 Guardrails

Batching is never applied when a data dependence is detected. A unit test asserts that a historically co-issued pair is batched and a dependent pair is not. All batch recommendations are logged.

## 6. Local Match-Case Simplification

### 6.1 Problem

Match statements whose patterns are pure constants still include the full match syntax. The model must re-evaluate a decision that is already known.

### 6.2 Design

A match_simplify.py module identifies match statements whose patterns are pure constants. The matching case is kept and the match syntax plus non-matching cases are removed. The original statement remains in the local cache.

### 6.3 Guardrails

Simplification is skipped for non-constant patterns or for blocks under 80 tokens. A unit test asserts that a constant match is simplified and a non-constant match is left intact. All simplifications are logged with tokens saved.

## 7. Sequencing and Measurement

Generator expansion, subscript collapsing, and match simplification ship first — all three are local and immediately measurable. Logging extraction and temperature annealing follow. Predictive tool-call batching is phase two because it requires historical co-occurrence tracking.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on expansion, collapsing, and simplification are absolute in v1.
