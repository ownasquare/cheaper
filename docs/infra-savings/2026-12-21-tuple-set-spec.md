# Six unique token-saving layers, tuple set: the owner's spec

The owner's text, verbatim, as given to the dispatching thread on 2026-12-21. Survey, collision map and
premise checks: `docs/infra-savings/2026-12-21-tuple-set-survey.md`. Nothing below was edited.

---

# Spec: Six Unique Token-Saving Layers — Tuple Expansion, Decorator Extraction, Repetition-Penalty Increase, Attribute Collapsing, Window Sliding, Lambda Simplification. Each one worked on its own sub-thread.

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping, pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching, adaptive temperature, whitespace normalization, boilerplate extraction, predictive model switch, constant propagation, adaptive max-tokens, duplicate-line collapse, tool-result compression, predictive eviction, format-string simplification, string internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening, prefetch elision, array truncation, signature caching, stop-sequence extension, comment promotion, summarization trigger, parenthesis reduction, dictionary normalization, constant table extraction, output-length prior, regex simplification, tool-argument elision, alias expansion control, multi-line collapsing, error templating, top-p reduction, path normalization, block merging, boolean simplification, list expansion, type-annotation caching, frequency-penalty increase, URL shortening, prompt-segment dropping, ternary flattening, set normalization, exception-handler extraction, presence-penalty increase, env-var collapsing, field pruning, slice simplification, dict expansion, assertion extraction, top-k reduction, method-call collapsing, message reordering, or f-string simplification).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/ where local transformation is required.

Step zero: read the current tuple-unpacking, decorator, sampling-parameter, attribute-access, context-window, and lambda paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Tuple-Unpacking Expansion for Small Constant Sources

### 1.1 Problem

Small tuple unpackings whose source is a compile-time constant still include the unpacking syntax. The model must re-interpret a construct that can be expanded locally.

### 1.2 Design

A tuple_expand.py module detects tuple unpackings whose source is a small constant (default threshold: 4 elements). The unpacking is replaced with explicit assignments. The original unpacking remains in the local cache.

### 1.3 Guardrails

Expansion is skipped for unpackings larger than the threshold or for content marked as needing the unpacking form. A unit test asserts that a small constant unpacking is expanded and a larger one is left intact. All expansions are logged with tokens saved.

## 2. Session-Level Common Decorator Extraction

### 2.1 Problem

The same decorator pattern is repeated across multiple functions. Each full copy is sent.

### 2.2 Design

A decorator_extract.py module identifies decorator patterns that appear more than twice. The decorator is extracted into a session-level reference. Later occurrences use a short application of the shared decorator. The original decorators remain in the local cache.

### 2.3 Guardrails

Extraction is only applied after the same pattern has appeared at least three times. A unit test asserts that a repeated decorator is shortened and a unique decorator is sent in full. All extractions are logged with tokens saved.

## 3. Adaptive Repetition-Penalty Increase for Looping Tasks

### 3.1 Problem

Task classes that historically produce looping or highly repetitive output continue to use a default repetition penalty, allowing the model to repeat itself and consume extra tokens.

### 3.2 Design

A rep_adapt.py module tracks looping rate per task class. For classes whose historical looping rate is high the repetition penalty is increased (default increase: 0.25). Other classes keep the original value.

### 3.3 Guardrails

The penalty is never raised above 1.2. A unit test asserts that a looping class receives a higher penalty and a non-looping class does not. All adjustments are logged.

## 4. Local Repeated Attribute-Access Collapsing

### 4.1 Problem

The same attribute is accessed multiple times on the same object within a block. Each access is sent even though the value is constant for the request.

### 4.2 Design

An attr_collapse.py module detects repeated attribute accesses on the same receiver. The first access is left intact; later accesses are replaced with a short local binding. The original accesses remain in the local cache.

### 4.3 Guardrails

Collapsing is skipped for accesses that appear fewer than three times or for attributes marked as having side effects. A unit test asserts that repeated accesses are collapsed and a single access is left intact. All collapses are logged with tokens saved.

## 5. Predictive Context-Window Sliding

### 5.1 Problem

When the context window approaches capacity, older low-relevance items continue to occupy space that could be used by more recent or more relevant material.

### 5.2 Design

A window_slide.py module monitors estimated context size. When the window is within a threshold of capacity the oldest items whose recent relevance score is below a cutoff are dropped or summarized. The decision is advisory to the existing pruning layers.

### 5.3 Guardrails

Sliding is never applied to items the user has marked as required. A unit test asserts that an old low-relevance item is marked for removal and a recent high-relevance item is not. All slides are logged.

## 6. Local Lambda Simplification

### 6.1 Problem

Simple lambdas whose body is a pure expression still include the lambda syntax. The model must re-interpret a construct that can be inlined or shortened.

### 6.2 Design

A lambda_simplify.py module identifies simple lambdas. When the body is a pure expression the lambda is replaced with an equivalent inline form or a short named helper. The original lambda remains in the local cache.

### 6.3 Guardrails

Simplification is skipped for lambdas with side effects or for expressions under 30 tokens. A unit test asserts that a simple lambda is simplified and a complex lambda is left intact. All simplifications are logged with tokens saved.

## 7. Sequencing and Measurement

Tuple expansion, attribute collapsing, and lambda simplification ship first — all three are local and immediately measurable. Decorator extraction and repetition-penalty increase follow. Predictive context-window sliding is phase two because it requires relevance and capacity tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on expansion, collapsing, and simplification are absolute in v1.

