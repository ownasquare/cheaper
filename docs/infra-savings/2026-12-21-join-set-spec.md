# Join-collapse set: the owner's spec (verbatim)

Saved 2026-12-21 by the dispatching thread, unchanged from the owner's message, so a sub-thread can quote it. The
dispatcher's survey is `2026-12-21-join-set-survey.md`. Everything below the next heading is the owner's text.

# Spec: Six Unique Token-Saving Layers — Join Collapsing, Static-Method Extraction, Eta-Cutoff Reduction, Discard Collapsing, Density Summarization, While-Else Simplification. Each one started on their own sub-thread.

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping, pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching, adaptive temperature, whitespace normalization, boilerplate extraction, predictive model switch, constant propagation, adaptive max-tokens, duplicate-line collapse, tool-result compression, predictive eviction, format-string simplification, string internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening, prefetch elision, array truncation, signature caching, stop-sequence extension, comment promotion, summarization trigger, parenthesis reduction, dictionary normalization, constant table extraction, output-length prior, regex simplification, tool-argument elision, alias expansion control, multi-line collapsing, error templating, top-p reduction, path normalization, block merging, boolean simplification, list expansion, type-annotation caching, frequency-penalty increase, URL shortening, prompt-segment dropping, ternary flattening, set normalization, exception-handler extraction, presence-penalty increase, env-var collapsing, field pruning, slice simplification, dict expansion, assertion extraction, top-k reduction, method-call collapsing, message reordering, f-string simplification, tuple expansion, decorator extraction, repetition-penalty increase, attribute collapsing, window sliding, lambda simplification, generator expansion, logging extraction, temperature annealing, subscript collapsing, tool batching, match simplification, class-attribute hoisting, validation extraction, top-p annealing, pure-call collapsing, age-based compression, with-statement simplification, concat collapsing, constant-expression extraction, frequency annealing, append collapsing, result hash caching, await simplification, dict-update collapsing, format-specifier extraction, presence annealing, set-add collapsing, complexity temperature, try-except simplification, format collapsing, magic-method extraction, top-k annealing, increment collapsing, recency reordering, finally simplification, replace collapsing, property extraction, min-p reduction, extend collapsing, error caching, else simplification, split collapsing, class-method extraction, typical-p reduction, pop collapsing, prompt compression, or for-else simplification).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/ where local transformation is required.

Step zero: read the current string-join, static-method, sampling-parameter, set-discard, context-density, and while-else paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Repeated String-Join Collapsing

### 1.1 Problem

A sequence of join calls on the same iterable is sent in full even though the result can be expressed more compactly.

### 1.2 Design

A join_collapse.py module detects chains of join calls. The chain is rewritten as a single joined literal when all parts are pure. The original chain remains in the local cache.

### 1.3 Guardrails

Collapsing is skipped for chains shorter than three joins or for content marked as needing the original form. A unit test asserts that a join chain is collapsed and a short chain is left intact. All collapses are logged with tokens saved.

## 2. Session-Level Common Static-Method Extraction

### 2.1 Problem

The same static-method definition is repeated across multiple classes. Each full copy is sent.

### 2.2 Design

A static_extract.py module identifies static-method patterns that appear more than twice. The method is extracted into a session-level reference. Later occurrences use a short application of the shared method. The original methods remain in the local cache.

### 2.3 Guardrails

Extraction is only applied after the same pattern has appeared at least three times. A unit test asserts that a repeated static method is shortened and a unique method is sent in full. All extractions are logged with tokens saved.

## 3. Adaptive Eta-Cutoff Reduction for Deterministic Tasks

### 3.1 Problem

Deterministic tasks still use a default eta-cutoff that allows the model to sample from a wider set of tokens, producing longer or less direct output.

### 3.2 Design

An eta_adapt.py module classifies requests as deterministic using existing heuristics. For deterministic requests the eta-cutoff value is lowered (default reduction: 0.05). Open-ended requests keep the original value.

### 3.3 Guardrails

Eta-cutoff is never lowered below 0.01. A unit test asserts that a deterministic request receives a reduced eta-cutoff and an open-ended request does not. All adjustments are logged.

## 4. Local Repeated Set-Discard Collapsing

### 4.1 Problem

A sequence of discard operations on the same set is sent in full even though the final set can be constructed more compactly.

### 4.2 Design

A discard_collapse.py module detects a sequence of discard calls on the same set. The sequence is rewritten as a single set construction when the discarded values are pure. The original sequence remains in the local cache.

### 4.3 Guardrails

Collapsing is skipped for sequences shorter than three discards or for sets marked as needing incremental modification. A unit test asserts that a discard sequence is collapsed and a short sequence is left intact. All collapses are logged with tokens saved.

## 5. Predictive Context Summarization by Token Density

### 5.1 Problem

Context blocks with high token density relative to their recent reference rate continue to be sent at full fidelity, consuming tokens that could be saved with earlier summarization.

### 5.2 Design

A density_sum.py module tracks the token density and recent reference rate of each context block. Blocks whose density-to-reference ratio exceeds a threshold are marked for earlier summarization. The decision is advisory to the existing summarization logic.

### 5.3 Guardrails

Summarization is never applied to blocks the user has marked as required. A unit test asserts that a high-density low-reference block is marked and a low-density block is not. All summaries are logged.

## 6. Local While-Else Simplification for Constant Conditions

### 6.1 Problem

While-else constructs whose condition is a pure constant still include the while-else syntax and the untaken branch. The model must re-evaluate a decision that is already known.

### 6.2 Design

A while_else_simplify.py module identifies while-else constructs whose condition is a pure constant. The taken branch is kept and the while-else syntax plus the untaken branch are removed. The original construct remains in the local cache.

### 6.3 Guardrails

Simplification is skipped for non-constant conditions or for blocks under 70 tokens. A unit test asserts that a constant while-else is simplified and a non-constant one is left intact. All simplifications are logged with tokens saved.

## 7. Sequencing and Measurement

String-join collapsing, set-discard collapsing, and while-else simplification ship first — all three are local and immediately measurable. Static-method extraction and eta-cutoff reduction follow. Predictive context summarization by token density is phase two because it requires density and reference tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on collapsing and simplification are absolute in v1.
