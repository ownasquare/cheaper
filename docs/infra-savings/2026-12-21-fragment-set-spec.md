<!-- Owner text, verbatim, as given in chat on 2026-12-20 (Pacific). Written by the dispatching thread of the
fragment set; the survey beside it is `2026-12-21-fragment-set-survey.md` and records where the premises below
meet the code and the sibling specs. Nothing in this file is an instruction to bypass those findings. -->

# Spec: Six Unique Token-Saving Layers — Loop Unrolling, Fragment Caching, Adaptive Temperature, Whitespace Normalization, Boilerplate Extraction, Predictive Model Switch. Each one started on their own sub-thread.

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping, pre-flight token estimation, or incremental schema inference).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/ where local transformation is required.

Step zero: read the current code-inclusion, prompt-assembly, temperature-control, whitespace-handling, boilerplate-detection, and model-selection paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Loop Unrolling for Small Constant Iterations

### 1.1 Problem

Small loops with a known constant bound still consume tokens for the loop syntax and control variables. The model must re-interpret the loop on every request.

### 1.2 Design

A loop_unroll.py module detects loops whose iteration count is a small compile-time constant (default threshold: 8). The loop body is expanded in place and the loop construct is removed. The original loop remains in the local cache.

### 1.3 Guardrails

Unrolling is skipped for loops larger than the threshold or when the body contains side effects that cannot be safely duplicated. A unit test asserts that a 4-iteration loop is expanded and a larger loop is left intact. All unrolls are logged with tokens saved.

## 2. Prompt-Fragment Caching with Content-Addressable Storage

### 2.1 Problem

Identical multi-line fragments (tool descriptions, repeated instructions, example blocks) are re-serialized and re-sent on every request even though their content has not changed.

### 2.2 Design

A fragment_cache.py module computes a stable hash of each candidate fragment. On a subsequent request the hash is looked up; if a match exists the fragment is replaced with a short reference token that the local assembler expands before the provider call. The cache is session-scoped.

### 2.3 Guardrails

Caching is only applied to fragments longer than 40 tokens. A unit test asserts that a repeated fragment is replaced with a reference and a unique fragment is sent in full. All cache hits are logged with tokens saved.

## 3. Adaptive Temperature Reduction for Deterministic Tasks

### 3.1 Problem

Tasks that require exact or near-exact output (code generation, data extraction, structured answers) still use a default temperature that encourages longer, more varied completions.

### 3.2 Design

A temp_adapt.py module classifies the request as deterministic or open-ended using lightweight heuristics (presence of code fences, JSON schema, or explicit “exact” language). For deterministic requests the temperature is lowered (default reduction: 0.3) before the call. The original temperature is restored for open-ended requests.

### 3.3 Guardrails

Temperature is never lowered below 0.0. A unit test asserts that a code-generation request receives a reduced temperature and a creative-writing request does not. All adjustments are logged.

## 4. Local Whitespace and Punctuation Normalization

### 4.1 Problem

Redundant blank lines, trailing whitespace, and inconsistent punctuation add tokens without changing meaning.

### 4.2 Design

A ws_norm.py module collapses consecutive blank lines to a single blank line, strips trailing whitespace on each line, and normalizes common punctuation spacing. The pass is applied after other local transformations and before the final token estimate.

### 4.3 Guardrails

Normalization is skipped for content marked as literal or for blocks under 50 tokens. A unit test asserts that multiple blank lines are reduced and a single blank line is preserved. All normalizations are logged with tokens saved.

## 5. Session-Wide Common Boilerplate Extraction

### 5.1 Problem

The same instructional or formatting boilerplate appears in multiple places within a session and is re-sent in full each time.

### 5.2 Design

A boilerplate_extract.py module scans the assembled context for blocks that appear more than twice and exceed a minimum length. Matching blocks are extracted into a session-level reference table and replaced with short pointers. The table is sent once per session or when it changes.

### 5.3 Guardrails

Extraction is skipped when the total expected savings is under 80 tokens. A unit test asserts that a repeated instruction block is hoisted and a unique block is left in place. All extractions are logged with tokens saved.

## 6. Predictive Model Switch Based on Remaining Context Budget

### 6.1 Problem

As context grows, the cost of continuing with an expensive model increases faster than the benefit. The session continues on the expensive model even after a cheaper model would be sufficient for the remaining work.

### 6.2 Design

A model_switch.py module monitors the estimated remaining context size against a per-model cost curve. When the projected cost of the next turn on the current model exceeds a configurable multiple of the cost on a cheaper model that has previously succeeded on the same task class, the cheaper model is selected for the remainder of the session. The switch is advisory to the existing router.

### 6.3 Guardrails

The switch is never applied to a task class that has a recorded failure on the cheaper model. A unit test asserts that a large context triggers a switch recommendation and a small context does not. All switch recommendations are logged.

## 7. Sequencing and Measurement

Loop unrolling, whitespace normalization, and fragment caching ship first — all three are local and immediately measurable. Boilerplate extraction and adaptive temperature follow. Predictive model switch is phase two because it requires cost-curve calibration and success-rate data.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified except for the advisory signal in layer 6. Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on unrolling, normalization, and extraction are absolute in v1.

