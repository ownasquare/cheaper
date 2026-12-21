# Format-collapse set: the owner's spec (verbatim)

Received from the owner in chat on 2026-12-21 and copied unchanged below the rule, apart from this header. The survey beside it is `2026-12-21-format-set-survey.md`.

---

# Spec: Six Unique Token-Saving Layers — Format Collapsing, Magic-Method Extraction, Top-K Annealing, Increment Collapsing, Recency Reordering, Finally Simplification. Each one started on their own sub-thread.

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping, pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching, adaptive temperature, whitespace normalization, boilerplate extraction, predictive model switch, constant propagation, adaptive max-tokens, duplicate-line collapse, tool-result compression, predictive eviction, format-string simplification, string internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening, prefetch elision, array truncation, signature caching, stop-sequence extension, comment promotion, summarization trigger, parenthesis reduction, dictionary normalization, constant table extraction, output-length prior, regex simplification, tool-argument elision, alias expansion control, multi-line collapsing, error templating, top-p reduction, path normalization, block merging, boolean simplification, list expansion, type-annotation caching, frequency-penalty increase, URL shortening, prompt-segment dropping, ternary flattening, set normalization, exception-handler extraction, presence-penalty increase, env-var collapsing, field pruning, slice simplification, dict expansion, assertion extraction, top-k reduction, method-call collapsing, message reordering, f-string simplification, tuple expansion, decorator extraction, repetition-penalty increase, attribute collapsing, window sliding, lambda simplification, generator expansion, logging extraction, temperature annealing, subscript collapsing, tool batching, match simplification, class-attribute hoisting, validation extraction, top-p annealing, pure-call collapsing, age-based compression, with-statement simplification, concat collapsing, constant-expression extraction, frequency annealing, append collapsing, result hash caching, await simplification, dict-update collapsing, format-specifier extraction, presence annealing, set-add collapsing, complexity temperature, or try-except simplification).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/ where local transformation is required.

Step zero: read the current string-format, magic-method, sampling-parameter, counter-increment, context-recency, and finally-block paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Repeated String-Format Collapsing

### 1.1 Problem

A sequence of format calls on the same string is sent in full even though the result can be expressed more compactly.

### 1.2 Design

A format_collapse.py module detects chains of format calls. The chain is rewritten as a single formatted literal when all arguments are pure. The original chain remains in the local cache.

### 1.3 Guardrails

Collapsing is skipped for chains shorter than three formats or for content marked as needing the original form. A unit test asserts that a format chain is collapsed and a short chain is left intact. All collapses are logged with tokens saved.

## 2. Session-Level Common Magic-Method Extraction

### 2.1 Problem

The same magic-method definition is repeated across multiple classes. Each full copy is sent.

### 2.2 Design

A magic_extract.py module identifies magic-method patterns that appear more than twice. The method is extracted into a session-level reference. Later occurrences use a short application of the shared method. The original methods remain in the local cache.

### 2.3 Guardrails

Extraction is only applied after the same pattern has appeared at least three times. A unit test asserts that a repeated magic method is shortened and a unique method is sent in full. All extractions are logged with tokens saved.

## 3. Adaptive Top-K Annealing for Long Sessions

### 3.1 Problem

As a session lengthens, the model continues to use the initial top-k even though later turns benefit from more consistent, less variable output.

### 3.2 Design

A topk_anneal.py module tracks session turn count. After a configurable turn threshold the top-k value is reduced by a small step on each subsequent turn (default step: 5). The reduction is capped. The original top-k remains available for retry.

### 3.3 Guardrails

Top-k is never lowered below 10. A unit test asserts that a long session receives a reduced top-k and a short session does not. All anneal steps are logged.

## 4. Local Repeated Counter-Increment Collapsing

### 4.1 Problem

A sequence of increment operations on the same counter is sent in full even though the final value can be expressed more compactly.

### 4.2 Design

An incr_collapse.py module detects a sequence of increment operations. The sequence is rewritten as a single assignment when the increments are pure. The original sequence remains in the local cache.

### 4.3 Guardrails

Collapsing is skipped for sequences shorter than three increments or for counters marked as needing incremental updates. A unit test asserts that an increment sequence is collapsed and a short sequence is left intact. All collapses are logged with tokens saved.

## 5. Predictive Context Reordering by Recency

### 5.1 Problem

Context blocks are sent in a fixed order. Blocks that have been referenced most recently may appear late, forcing the model to process older material first.

### 5.2 Design

A recency_reorder.py module tracks the most recent reference turn for each context block. Blocks are reordered so the most recently referenced blocks appear first. The original order remains available for retry.

### 5.3 Guardrails

Reordering is never applied to blocks the user has marked as position-sensitive. A unit test asserts that a recently referenced block moves forward and an old block does not. All reorderings are logged.

## 6. Local Finally-Block Simplification for Constant Cleanup

### 6.1 Problem

Finally blocks whose cleanup actions are pure constants still include the finally syntax. The model must re-interpret a construct that can be simplified.

### 6.2 Design

A finally_simplify.py module identifies finally blocks whose cleanup actions are pure constants. The body is kept and the finally syntax is removed. The original block remains in the local cache.

### 6.3 Guardrails

Simplification is skipped for non-constant cleanup or for blocks under 50 tokens. A unit test asserts that a constant finally block is simplified and a non-constant one is left intact. All simplifications are logged with tokens saved.

## 7. Sequencing and Measurement

String-format collapsing, counter-increment collapsing, and finally-block simplification ship first — all three are local and immediately measurable. Magic-method extraction and top-k annealing follow. Predictive context reordering by recency is phase two because it requires recency tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on collapsing and simplification are absolute in v1.
