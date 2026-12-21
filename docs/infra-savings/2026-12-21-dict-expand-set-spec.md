# Six unique token-saving layers, dict-expand set: the owner's spec

Source: the owner's request in chat, 2026-12-21 (board time). Kept here so every sub-thread reads the same text.
Survey findings, collision rules and per-layer premise checks are in
`docs/infra-savings/2026-12-21-dict-expand-set-survey.md`. Read both before writing code.

Set naming: batch A is `2026-12-20-net-new-layers-*`, batch B `2026-12-21-unique-layers-*`, batch C
`2026-12-21-layers-c-*`, then `ast-diff-set-*`, `code-text-set-*`, `import-prune-set-*`, `dead-branch-set-*`,
`constprop-set-*` and `fragment-set-*`. This one is named after its first layer.
Title in the owner's words: "Six Unique Token-Saving Layers: Dict Expansion, Assertion Extraction, Top-K Reduction,
Method-Call Collapsing, Message Reordering, F-String Simplification. Each one worked on a different thread."

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing
decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic
cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch,
output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query
rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache,
quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results,
template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse,
non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained
decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering,
partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained
short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code
stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression,
unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling,
import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting,
adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping,
pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching, adaptive temperature,
whitespace normalization, boilerplate extraction, predictive model switch, constant propagation, adaptive max-tokens,
duplicate-line collapse, tool-result compression, predictive eviction, format-string simplification, string
internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening,
prefetch elision, array truncation, signature caching, stop-sequence extension, comment promotion, summarization
trigger, parenthesis reduction, dictionary normalization, constant table extraction, output-length prior, regex
simplification, tool-argument elision, alias expansion control, multi-line collapsing, error templating, top-p
reduction, path normalization, block merging, boolean simplification, list expansion, type-annotation caching,
frequency-penalty increase, URL shortening, prompt-segment dropping, ternary flattening, set normalization,
exception-handler extraction, presence-penalty increase, env-var collapsing, field pruning, or slice simplification).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are
additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/
where local transformation is required.

Step zero: read the current dict-comprehension, assertion, sampling-parameter, method-call, system-message, and
f-string paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Dict-Comprehension Expansion for Small Constant Sources

### 1.1 Problem

Small dictionary comprehensions whose source is a compile-time constant still include the comprehension syntax. The
model must re-interpret a construct that can be expanded locally.

### 1.2 Design

A dict_expand.py module detects dictionary comprehensions whose source is a small constant (default threshold: 5
items). The comprehension is replaced with an explicit dictionary literal. The original comprehension remains in the
local cache.

### 1.3 Guardrails

Expansion is skipped for comprehensions larger than the threshold or for content marked as needing the comprehension
form. A unit test asserts that a small constant comprehension is expanded and a larger one is left intact. All
expansions are logged with tokens saved.

## 2. Session-Level Common Assertion Extraction

### 2.1 Problem

The same assertion pattern is repeated across multiple blocks. Each full copy is sent.

### 2.2 Design

An assert_extract.py module identifies assertion patterns that appear more than twice. The assertion is extracted
into a session-level reference. Later occurrences use a short call to the shared assertion. The original assertions
remain in the local cache.

### 2.3 Guardrails

Extraction is only applied after the same pattern has appeared at least three times. A unit test asserts that a
repeated assertion is shortened and a unique assertion is sent in full. All extractions are logged with tokens saved.

## 3. Adaptive Top-K Reduction for Deterministic Tasks

### 3.1 Problem

Deterministic tasks still use a default top-k that allows the model to sample from a wider set of tokens, producing
longer or less direct output.

### 3.2 Design

A topk_adapt.py module classifies requests as deterministic using existing heuristics. For deterministic requests the
top-k value is lowered (default reduction: 20). Open-ended requests keep the original value.

### 3.3 Guardrails

Top-k is never lowered below 10. A unit test asserts that a deterministic request receives a reduced top-k and an
open-ended request does not. All adjustments are logged.

## 4. Local Repeated Method-Call Collapsing

### 4.1 Problem

The same method is called multiple times on the same object within a block. Each call is sent even though the result
is constant for the request.

### 4.2 Design

A method_collapse.py module detects repeated method calls on the same receiver. The first call is left intact; later
calls are replaced with a short local binding. The original calls remain in the local cache.

### 4.3 Guardrails

Collapsing is skipped for calls that appear fewer than three times or for methods marked as having side effects. A
unit test asserts that repeated calls are collapsed and a single call is left intact. All collapses are logged with
tokens saved.

## 5. Predictive System-Message Reordering

### 5.1 Problem

System-message segments are sent in a fixed order. Segments that are most relevant to the current task class may
appear late, forcing the model to process less relevant material first.

### 5.2 Design

A msg_reorder.py module tracks relevance of system-message segments to the current task class. Segments are
reordered so the highest-relevance segments appear first. The original order remains available for retry.

### 5.3 Guardrails

Reordering is never applied when the user has marked a segment as position-sensitive. A unit test asserts that a
high-relevance segment moves forward and a low-relevance segment does not. All reorderings are logged.

## 6. Local F-String Simplification

### 6.1 Problem

F-strings contain interpolations that are pure constants. The interpolation syntax is still sent even though the
value is known.

### 6.2 Design

An fstring_simplify.py module evaluates pure constant interpolations and substitutes the resulting literal. The
surrounding f-string is rewritten accordingly. The original f-string remains in the local cache.

### 6.3 Guardrails

Simplification is skipped for interpolations that are not pure constants or for strings under 40 tokens. A unit test
asserts that a constant interpolation is resolved and a variable interpolation is left intact. All simplifications
are logged with tokens saved.

## 7. Sequencing and Measurement

Dict expansion, method-call collapsing, and f-string simplification ship first — all three are local and immediately
measurable. Assertion extraction and top-k reduction follow. Predictive system-message reordering is phase two
because it requires relevance tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No
layer's savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may
increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only
constraints on expansion, collapsing, and simplification are absolute in v1.


