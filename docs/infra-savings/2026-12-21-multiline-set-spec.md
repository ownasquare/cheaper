# Six unique token-saving layers, multi-line set: the owner's spec

Source: the owner's request in chat, 2026-12-20 (evening, Pacific), kept verbatim so every sub-thread reads the same
text. Survey, collision map and per-layer premise checks are in
`docs/infra-savings/2026-12-21-multiline-set-survey.md`. Read both before writing code. This is a different set from
the net-new set (`2026-12-20-net-new-layers-spec.md`), the unique-layers set (`2026-12-21-unique-layers-spec.md`), the
layers-c set, the AST-diff set, the code-text set, the import-prune set, the constant-propagation set, the dead-branch
set and the fragment set. The survey records, with evidence, where this set overlaps them.

Title as given: Six Unique Token-Saving Layers: Multi-Line Collapsing, Error Templating, Top-P Reduction, Path
Normalization, Block Merging, Boolean Simplification. Each one started on their own sub-thread.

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
simplification, tool-argument elision, or alias expansion control).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are
additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/
where local transformation is required.

Step zero: read the current string-handling, error-message, sampling-parameter, path, context-block, and
expression-simplification paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Multi-Line String Collapsing

### 1.1 Problem
Multi-line string literals that contain only insignificant internal newlines still consume extra tokens for the line
breaks and indentation.

### 1.2 Design
A multiline_collapse.py module detects string literals whose internal newlines are only whitespace. Those strings are
rewritten as single-line strings. The original multi-line form remains in the local cache.

### 1.3 Guardrails
Collapsing is skipped for strings that contain non-whitespace content on internal lines or for content marked as
needing literal newlines. A unit test asserts that a whitespace-only multi-line string is collapsed and a string with
real content is left intact. All collapses are logged with tokens saved.

## 2. Session-Level Error-Message Templating

### 2.1 Problem
Common error messages are re-sent in full even when only a small variable portion changes between occurrences.

### 2.2 Design
An error_template.py module identifies error-message patterns that have appeared more than twice. The static template
is extracted and sent once. Later occurrences send only the variable fields plus a short template reference. The full
messages remain in the local cache.

### 2.3 Guardrails
Templating is only applied after the same pattern has appeared at least three times. A unit test asserts that a
repeated error is shortened and a unique error is sent in full. All templating events are logged with tokens saved.

## 3. Adaptive Top-P Reduction for Deterministic Tasks

### 3.1 Problem
Deterministic tasks still use a default top-p that allows the model to sample from a wider distribution, producing
longer or less direct output.

### 3.2 Design
A topp_adapt.py module classifies requests as deterministic using the same heuristics as the temperature adapter. For
deterministic requests the top-p value is lowered (default reduction: 0.15). Open-ended requests keep the original
value.

### 3.3 Guardrails
Top-p is never lowered below 0.5. A unit test asserts that a deterministic request receives a reduced top-p and an
open-ended request does not. All adjustments are logged.

## 4. Local Path Normalization

### 4.1 Problem
File paths are sent in non-canonical forms (mixed separators, redundant segments, long absolute prefixes) that use
more tokens than necessary.

### 4.2 Design
A path_norm.py module converts paths to a shorter canonical form (forward slashes, collapsed segments, and a
session-relative prefix when possible). The original path remains in the local cache.

### 4.3 Guardrails
Normalization is skipped for paths marked as needing exact form or for paths shorter than 20 characters. A unit test
asserts that a redundant path is shortened and a short path is left unchanged. All normalizations are logged with
tokens saved.

## 5. Predictive Context-Block Merging

### 5.1 Problem
Adjacent context blocks that share a long common prefix are sent separately, duplicating the shared text.

### 5.2 Design
A block_merge.py module scans adjacent blocks for a common prefix longer than a threshold. Matching blocks are merged
so the prefix appears only once, followed by the unique suffixes. The original blocks remain in the local cache.

### 5.3 Guardrails
Merging is skipped when the expected savings are under 40 tokens. A unit test asserts that two blocks with a long
shared prefix are merged and two unrelated blocks are left separate. All merges are logged with tokens saved.

## 6. Local Boolean Expression Simplification

### 6.1 Problem
Boolean expressions contain constant sub-expressions that can be evaluated locally, yet the full expression is still
sent.

### 6.2 Design
A bool_simplify.py module evaluates pure constant sub-expressions and substitutes the result. The surrounding
expression is rewritten accordingly. The original expression remains in the local cache.

### 6.3 Guardrails
Simplification is skipped for expressions that contain side effects or for blocks under 80 tokens. A unit test asserts
that a constant sub-expression is resolved and a non-constant expression is left intact. All simplifications are
logged with tokens saved.

## 7. Sequencing and Measurement

Multi-line collapsing, path normalization, and boolean simplification ship first — all three are local and immediately
measurable. Error templating and top-p reduction follow. Predictive block merging is phase two because it requires
adjacent-block analysis across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No
layer's savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may
increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only
constraints on collapsing, normalization, and simplification are absolute in v1.
