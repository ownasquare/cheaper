# Split-collapse set: owner spec (verbatim)

Owner text of 2026-12-21, copied unchanged from the dispatching chat. The dispatcher's reading, overlap map and
premise checks are in `2026-12-21-split-set-survey.md`; nothing below the rule was edited.

---

# Spec: Six Unique Token-Saving Layers — Split Collapsing, Class-Method Extraction, Typical-P Reduction, Pop Collapsing, Prompt Compression, For-Else Simplification. Each one started on their own sub-thread.

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping, pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching, adaptive temperature, whitespace normalization, boilerplate extraction, predictive model switch, constant propagation, adaptive max-tokens, duplicate-line collapse, tool-result compression, predictive eviction, format-string simplification, string internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening, prefetch elision, array truncation, signature caching, stop-sequence extension, comment promotion, summarization trigger, parenthesis reduction, dictionary normalization, constant table extraction, output-length prior, regex simplification, tool-argument elision, alias expansion control, multi-line collapsing, error templating, top-p reduction, path normalization, block merging, boolean simplification, list expansion, type-annotation caching, frequency-penalty increase, URL shortening, prompt-segment dropping, ternary flattening, set normalization, exception-handler extraction, presence-penalty increase, env-var collapsing, field pruning, slice simplification, dict expansion, assertion extraction, top-k reduction, method-call collapsing, message reordering, f-string simplification, tuple expansion, decorator extraction, repetition-penalty increase, attribute collapsing, window sliding, lambda simplification, generator expansion, logging extraction, temperature annealing, subscript collapsing, tool batching, match simplification, class-attribute hoisting, validation extraction, top-p annealing, pure-call collapsing, age-based compression, with-statement simplification, concat collapsing, constant-expression extraction, frequency annealing, append collapsing, result hash caching, await simplification, dict-update collapsing, format-specifier extraction, presence annealing, set-add collapsing, complexity temperature, try-except simplification, format collapsing, magic-method extraction, top-k annealing, increment collapsing, recency reordering, finally simplification, replace collapsing, property extraction, min-p reduction, extend collapsing, error caching, or else simplification).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/ where local transformation is required.

Step zero: read the current string-split, class-method, sampling-parameter, dict-pop, system-prompt, and for-else paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Repeated String-Split Collapsing

### 1.1 Problem

A sequence of split calls on the same string is sent in full even though the result can be expressed more compactly.

### 1.2 Design

A split_collapse.py module detects chains of split calls. The chain is rewritten as a single split literal when all arguments are pure. The original chain remains in the local cache.

### 1.3 Guardrails

Collapsing is skipped for chains shorter than three splits or for content marked as needing the original form. A unit test asserts that a split chain is collapsed and a short chain is left intact. All collapses are logged with tokens saved.

## 2. Session-Level Common Class-Method Extraction

### 2.1 Problem

The same class-method definition is repeated across multiple classes. Each full copy is sent.

### 2.2 Design

A method_extract.py module identifies class-method patterns that appear more than twice. The method is extracted into a session-level reference. Later occurrences use a short application of the shared method. The original methods remain in the local cache.

### 2.3 Guardrails

Extraction is only applied after the same pattern has appeared at least three times. A unit test asserts that a repeated method is shortened and a unique method is sent in full. All extractions are logged with tokens saved.

## 3. Adaptive Typical-P Reduction for Deterministic Tasks

### 3.1 Problem

Deterministic tasks still use a default typical-p that allows the model to sample from a wider set of tokens, producing longer or less direct output.

### 3.2 Design

A typicalp_adapt.py module classifies requests as deterministic using existing heuristics. For deterministic requests the typical-p value is lowered (default reduction: 0.1). Open-ended requests keep the original value.

### 3.3 Guardrails

Typical-p is never lowered below 0.5. A unit test asserts that a deterministic request receives a reduced typical-p and an open-ended request does not. All adjustments are logged.

## 4. Local Repeated Dict-Pop Collapsing

### 4.1 Problem

A sequence of pop operations on the same dictionary is sent in full even though the final dictionary can be constructed more compactly.

### 4.2 Design

A pop_collapse.py module detects a sequence of pop calls on the same dictionary. The sequence is rewritten as a single dictionary construction when the popped keys are pure. The original sequence remains in the local cache.

### 4.3 Guardrails

Collapsing is skipped for sequences shorter than three pops or for dictionaries marked as needing incremental modification. A unit test asserts that a pop sequence is collapsed and a short sequence is left intact. All collapses are logged with tokens saved.

## 5. Predictive System-Prompt Compression by Task Class

### 5.1 Problem

System-prompt segments that have low relevance to the current task class continue to be sent at full fidelity, consuming tokens that could be saved with stronger compression.

### 5.2 Design

A prompt_compress.py module tracks relevance of system-prompt segments to the current task class. Segments with low relevance receive an additional compression pass. The decision is advisory to the existing compression layers.

### 5.3 Guardrails

Compression is never applied to segments the user has marked as required. A unit test asserts that a low-relevance segment is marked for stronger compression and a high-relevance segment is not. All compressions are logged.

## 6. Local For-Else Simplification for Constant Loops

### 6.1 Problem

For-else constructs whose loop is a pure constant still include the for-else syntax and the untaken branch. The model must re-evaluate a decision that is already known.

### 6.2 Design

A for_else_simplify.py module identifies for-else constructs whose loop is a pure constant. The taken branch is kept and the for-else syntax plus the untaken branch are removed. The original construct remains in the local cache.

### 6.3 Guardrails

Simplification is skipped for non-constant loops or for blocks under 70 tokens. A unit test asserts that a constant for-else is simplified and a non-constant one is left intact. All simplifications are logged with tokens saved.

## 7. Sequencing and Measurement

String-split collapsing, dict-pop collapsing, and for-else simplification ship first — all three are local and immediately measurable. Class-method extraction and typical-p reduction follow. Predictive system-prompt compression by task class is phase two because it requires relevance tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on collapsing and simplification are absolute in v1.
