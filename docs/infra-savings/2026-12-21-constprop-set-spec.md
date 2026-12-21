# Six unique token-saving layers, constant-propagation set: the owner's spec

Source: the owner's request in chat, 2026-12-20 (evening, Pacific), kept verbatim so every sub-thread reads the same
text. Survey, collision map and per-layer premise checks are in
`docs/infra-savings/2026-12-21-constprop-set-survey.md`. Read both before writing code. This is a different set from
the net-new, unique-layers, layers-c, AST-diff, code-text, import-prune and dead-branch sets; the survey records, with
evidence, where this set overlaps them.

Title as given: Six Unique Token-Saving Layers: Constant Propagation, Adaptive Max-Tokens, Duplicate-Line Collapse,
Tool-Result Compression, Predictive Eviction, Format-String Simplification. Each one started on their own sub-thread.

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
whitespace normalization, boilerplate extraction, or predictive model switch).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are
additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/
where local transformation is required.

Step zero: read the current code-inclusion, max-tokens control, line-processing, tool-result handling,
context-eviction, and format-string paths. Confirm insertion points. Flag any layer that needs new infrastructure as
phase-two.

## 1. Local Constant Propagation Across Statements

### 1.1 Problem
A constant assigned early in a block is referenced later by name. Both the assignment and the later references are
sent, even though the value is known.

### 1.2 Design
A const_prop.py module performs a single forward pass over a code block. When a variable is assigned a pure constant,
subsequent uses of that variable within the same block are replaced with the constant. The original assignment is
retained only if it is referenced outside the block.

### 1.3 Guardrails
Propagation is limited to pure constants and is skipped for variables that are reassigned. A unit test asserts that a
later use is replaced and a reassigned variable is left unchanged. All propagations are logged with tokens saved.

## 2. Adaptive Max-Tokens Reduction Based on Task Class

### 2.1 Problem
The default max_tokens value is set high enough for the worst case. Many task classes finish well before that limit,
yet the parameter still allows the model to continue generating.

### 2.2 Design
A max_tokens_adapt.py module maintains a rolling percentile of actual completion lengths per task class. On a new
request of a known class the max_tokens value is set to the 90th-percentile historical length plus a small buffer.
Unknown classes keep the default.

### 2.3 Guardrails
The reduced limit is never lower than 64 tokens. A unit test asserts that a known short class receives a lower limit
and an unknown class keeps the default. All adjustments are logged.

## 3. Local Duplicate-Line Detection and Collapse

### 3.1 Problem
Consecutive identical lines appear in code, logs, or repeated output. Each copy is sent even though one is sufficient.

### 3.2 Design
A dup_line.py module scans blocks for runs of identical lines. Runs longer than two are collapsed to a single line
plus a short count marker. The original run remains in the local cache.

### 3.3 Guardrails
Collapse is skipped for lines shorter than 10 characters or for content marked as literal. A unit test asserts that
three identical lines become one plus a count and that two identical lines are left unchanged. All collapses are
logged with tokens saved.

## 4. Session-Level Tool-Result Compression by Type

### 4.1 Problem
Tool results of known types (long lists, large objects, verbose logs) are inserted in full even when only a subset is
useful for the next step.

### 4.2 Design
A tool_compress.py module classifies tool results by type. Long lists are truncated to the first N and last M
elements with a count of omitted items. Large objects are reduced to their keys plus a size note. Verbose logs are
reduced to error and warning lines only. The full result remains in the local cache.

### 4.3 Guardrails
Compression is skipped for results under 200 tokens or for tools marked as needing full fidelity. A unit test asserts
that a long list is truncated and a short result is left intact. All compressions are logged with tokens saved.

## 5. Predictive Context Eviction Based on Reference Frequency

### 5.1 Problem
Context blocks that have not been referenced for several turns continue to occupy space until a generic decay
threshold is reached.

### 5.2 Design
An eviction_predict.py module tracks the number of turns since each block was last referenced. Blocks whose reference
frequency falls below a configurable rate are eligible for earlier eviction or summarization. The decision is
advisory to the existing pruning layers.

### 5.3 Guardrails
Eviction never removes a block the user has marked as required. A unit test asserts that an unreferenced block is
marked for early eviction and a recently referenced block is not. All eviction recommendations are logged.

## 6. Local Format-String Simplification

### 6.1 Problem
Format strings and templates contain placeholders or concatenations that can be partially resolved locally before the
model sees them.

### 6.2 Design
A fmt_simplify.py module identifies format strings whose arguments are pure constants. Those portions are evaluated
and the resulting literal is substituted. Unresolved placeholders remain. The original template stays in the local
cache.

### 6.3 Guardrails
Simplification is limited to pure string formatting and is skipped for templates marked as needing to remain
symbolic. A unit test asserts that a constant format is resolved and a variable format is left intact. All
simplifications are logged with tokens saved.

## 7. Sequencing and Measurement

Constant propagation, duplicate-line collapse, and format-string simplification ship first — all three are local and
immediately measurable. Adaptive max-tokens and tool-result compression follow. Predictive eviction is phase two
because it requires frequency tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No
layer's savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may
increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only
constraints on propagation, collapse, and simplification are absolute in v1.
