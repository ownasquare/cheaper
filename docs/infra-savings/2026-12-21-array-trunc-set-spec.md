# Six unique token-saving layers, array-truncation set: the owner's spec

Source: the owner's request in chat, 2026-12-20 (evening, Pacific), kept verbatim so every sub-thread reads the same
text. Survey, collision map and per-layer premise checks are in
`docs/infra-savings/2026-12-21-array-trunc-set-survey.md`. Read both before writing code. This is a different set from
the net-new set (`2026-12-20-net-new-layers-spec.md`), the unique-layers set (`2026-12-21-unique-layers-spec.md`), the
layers-c set (`2026-12-21-layers-c-spec.md`), the AST-diff set (`2026-12-21-ast-diff-set-spec.md`), the code-and-text
set (`2026-12-21-code-text-set-spec.md`) and the import-prune set (`2026-12-21-import-prune-set-spec.md`). The survey
records, with evidence, where this set overlaps them.

Title as given: Six Unique Token-Saving Layers: Array Truncation, Signature Caching, Stop-Sequence Extension, Comment
Promotion, Summarization Trigger, Parenthesis Reduction. Each one started on its own sub-thread.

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
internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening, or
prefetch elision).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are
additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/
where local transformation is required.

Step zero: read the current array-handling, function-signature, stop-sequence, comment, context-summarization, and
expression-parsing paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Array Literal Truncation with Ellipsis

### 1.1 Problem
Long array literals are sent in full even when the model only needs to see the shape and a few representative
elements.

### 1.2 Design
An array_trunc.py module detects array literals longer than a threshold (default: 12 elements). The array is rewritten
to the first three and last three elements plus an ellipsis and a count of omitted items. The original array remains in
the local cache.

### 1.3 Guardrails
Truncation is skipped for arrays shorter than the threshold or for content marked as needing full fidelity. A unit test
asserts that a long array is truncated and a short array is left intact. All truncations are logged with tokens saved.

## 2. Session-Level Function Signature Caching

### 2.1 Problem
Function signatures are re-sent in full on every call even after the model has already seen them in the same session.

### 2.2 Design
A sig_cache.py module records function signatures the first time they appear. On subsequent appearances within the
session only the function name is sent, together with a short reference to the cached signature. The full signature
remains in the local cache.

### 2.3 Guardrails
Caching is only applied after the signature has been sent at least once. A unit test asserts that a second occurrence
is shortened and the first occurrence is full. All cache hits are logged with tokens saved.

## 3. Adaptive Stop-Sequence Extension Based on Task Class

### 3.1 Problem
The default stop sequences are generic. Many task classes end with predictable patterns that the model continues past,
generating extra tokens.

### 3.2 Design
A stop_extend.py module maintains a short list of high-frequency ending patterns per task class. When a request matches
a class that has a reliable ending pattern, that pattern is added to the stop sequences for the call. The original stop
sequences remain.

### 3.3 Guardrails
An added stop sequence is only used if it has ended at least 70 % of prior responses for that class without cutting off
useful content. A unit test asserts that a known class receives an extra stop and an unknown class does not. All
extensions are logged.

## 4. Local Comment-to-Docstring Promotion for Critical Notes

### 4.1 Problem
A small number of critical comments are repeated across multiple blocks. Each copy is sent even though the information
is the same.

### 4.2 Design
A comment_promote.py module identifies comments that appear more than twice and contain an explicit critical marker.
Those comments are extracted into a single session-level note that is sent once. The original comments are removed from
the blocks. The full comments remain in the local cache.

### 4.3 Guardrails
Promotion is skipped for comments that do not carry the critical marker. A unit test asserts that a repeated critical
comment is promoted and a non-critical comment is left in place. All promotions are logged with tokens saved.

## 5. Predictive Context Summarization Trigger

### 5.1 Problem
A context block continues to be sent in full long after its token cost per recent reference has become high.

### 5.2 Design
A sum_trigger.py module tracks the token size of each block and the number of times it has been referenced in the last
N turns. When the cost-per-reference exceeds a threshold the block is eligible for earlier summarization. The decision
is advisory to the existing summarization logic.

### 5.3 Guardrails
Summarization is never triggered for a block the user has marked as required. A unit test asserts that a high-cost
low-reference block is marked and a low-cost block is not. All triggers are logged.

## 6. Local Operator Precedence Parenthesization Reduction

### 6.1 Problem
Expressions contain parentheses that are unnecessary given operator precedence. Those parentheses still consume tokens.

### 6.2 Design
A paren_reduce.py module parses expressions and removes parentheses that do not change the evaluation order under
standard operator precedence. The original expression remains in the local cache.

### 6.3 Guardrails
Reduction is skipped for expressions marked as needing explicit parentheses or for blocks under 60 tokens. A unit test
asserts that an unnecessary pair is removed and a necessary pair is kept. All reductions are logged with tokens saved.

## 7. Sequencing and Measurement

Array truncation, signature caching, and parenthesis reduction ship first — all three are local and immediately
measurable. Stop-sequence extension and comment promotion follow. Predictive summarization trigger is phase two because
it requires cost-per-reference tracking.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No
layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may
increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only
constraints on truncation, caching, and reduction are absolute in v1.
