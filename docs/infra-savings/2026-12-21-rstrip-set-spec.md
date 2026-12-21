# Six unique token-saving layers, rstrip set: the owner's spec

Owner text, verbatim, as sent to the dispatching thread on 2026-12-21. The survey beside it
(`2026-12-21-rstrip-set-survey.md`) holds the code facts, overlap map and premise checks, and
`2026-12-21-setnorm-set-lane-rules.md` holds how to work. Nothing below this line was edited.

# Spec: Six Unique Token-Saving Layers — Rstrip Collapsing, Class-Property Extraction, Top-A Reduction, Clear Collapsing, Frequency Reordering, If-Else Simplification. Each one started on their own sub-thread.

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping, pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching, adaptive temperature, whitespace normalization, boilerplate extraction, predictive model switch, constant propagation, adaptive max-tokens, duplicate-line collapse, tool-result compression, predictive eviction, format-string simplification, string internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening, prefetch elision, array truncation, signature caching, stop-sequence extension, comment promotion, summarization trigger, parenthesis reduction, dictionary normalization, constant table extraction, output-length prior, regex simplification, tool-argument elision, alias expansion control, multi-line collapsing, error templating, top-p reduction, path normalization, block merging, boolean simplification, list expansion, type-annotation caching, frequency-penalty increase, URL shortening, prompt-segment dropping, ternary flattening, set normalization, exception-handler extraction, presence-penalty increase, env-var collapsing, field pruning, slice simplification, dict expansion, assertion extraction, top-k reduction, method-call collapsing, message reordering, f-string simplification, tuple expansion, decorator extraction, repetition-penalty increase, attribute collapsing, window sliding, lambda simplification, generator expansion, logging extraction, temperature annealing, subscript collapsing, tool batching, match simplification, class-attribute hoisting, validation extraction, top-p annealing, pure-call collapsing, age-based compression, with-statement simplification, concat collapsing, constant-expression extraction, frequency annealing, append collapsing, result hash caching, await simplification, dict-update collapsing, format-specifier extraction, presence annealing, set-add collapsing, complexity temperature, try-except simplification, format collapsing, magic-method extraction, top-k annealing, increment collapsing, recency reordering, finally simplification, replace collapsing, property extraction, min-p reduction, extend collapsing, error caching, else simplification, split collapsing, class-method extraction, typical-p reduction, pop collapsing, prompt compression, for-else simplification, join collapsing, static-method extraction, eta-cutoff reduction, discard collapsing, density summarization, while-else simplification, strip collapsing, class-variable extraction, mirostat-tau reduction, remove collapsing, access-pattern truncation, try-finally simplification, lstrip collapsing, instance-method extraction, mirostat-eta reduction, insert collapsing, age-density dropping, or with-else simplification).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/ where local transformation is required.

Step zero: read the current string-rstrip, class-property, sampling-parameter, list-clear, system-prompt-frequency, and if-else paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Repeated String-Rstrip Collapsing

### 1.1 Problem

A sequence of rstrip calls on the same string is sent in full even though the result can be expressed more compactly.

### 1.2 Design

An rstrip_collapse.py module detects chains of rstrip calls. The chain is rewritten as a single rstripped literal when all arguments are pure. The original chain remains in the local cache.

### 1.3 Guardrails

Collapsing is skipped for chains shorter than three rstrips or for content marked as needing the original form. A unit test asserts that an rstrip chain is collapsed and a short chain is left intact. All collapses are logged with tokens saved.

## 2. Session-Level Common Class-Property Extraction

### 2.1 Problem

The same class-property definition is repeated across multiple classes. Each full copy is sent.

### 2.2 Design

A classprop_extract.py module identifies class-property patterns that appear more than twice. The property is extracted into a session-level reference. Later occurrences use a short application of the shared property. The original properties remain in the local cache.

### 2.3 Guardrails

Extraction is only applied after the same pattern has appeared at least three times. A unit test asserts that a repeated class property is shortened and a unique property is sent in full. All extractions are logged with tokens saved.

## 3. Adaptive Top-A Reduction for Deterministic Tasks

### 3.1 Problem

Deterministic tasks still use a default top-a that allows the model to sample from a wider set of tokens, producing longer or less direct output.

### 3.2 Design

A topa_adapt.py module classifies requests as deterministic using existing heuristics. For deterministic requests the top-a value is lowered (default reduction: 0.1). Open-ended requests keep the original value.

### 3.3 Guardrails

Top-a is never lowered below 0.0. A unit test asserts that a deterministic request receives a reduced top-a and an open-ended request does not. All adjustments are logged.

## 4. Local Repeated List-Clear Collapsing

### 4.1 Problem

A sequence of clear operations on the same list is sent in full even though the final list can be constructed more compactly.

### 4.2 Design

A clear_collapse.py module detects a sequence of clear calls on the same list. The sequence is rewritten as a single list construction when the subsequent additions are pure. The original sequence remains in the local cache.

### 4.3 Guardrails

Collapsing is skipped for sequences shorter than three clears or for lists marked as needing incremental modification. A unit test asserts that a clear sequence is collapsed and a short sequence is left intact. All collapses are logged with tokens saved.

## 5. Predictive System-Prompt Segment Reordering by Frequency

### 5.1 Problem

System-prompt segments are sent in a fixed order. Segments that are most frequently relevant to the current task class may appear late, forcing the model to process less relevant material first.

### 5.2 Design

A freq_reorder.py module tracks the frequency with which each system-prompt segment has been relevant to the current task class. Segments are reordered so the highest-frequency segments appear first. The original order remains available for retry.

### 5.3 Guardrails

Reordering is never applied to segments the user has marked as position-sensitive. A unit test asserts that a high-frequency segment moves forward and a low-frequency segment does not. All reorderings are logged.

## 6. Local If-Else Simplification for Constant Conditions

### 6.1 Problem

If-else constructs whose condition is a pure constant still include the if-else syntax and the untaken branch. The model must re-evaluate a decision that is already known.

### 6.2 Design

An if_else_simplify.py module identifies if-else constructs whose condition is a pure constant. The taken branch is kept and the if-else syntax plus the untaken branch are removed. The original construct remains in the local cache.

### 6.3 Guardrails

Simplification is skipped for non-constant conditions or for blocks under 60 tokens. A unit test asserts that a constant if-else is simplified and a non-constant one is left intact. All simplifications are logged with tokens saved.

## 7. Sequencing and Measurement

String-rstrip collapsing, list-clear collapsing, and if-else simplification ship first — all three are local and immediately measurable. Class-property extraction and top-a reduction follow. Predictive system-prompt segment reordering by frequency is phase two because it requires frequency tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on collapsing and simplification are absolute in v1.
