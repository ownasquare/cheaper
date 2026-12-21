# Six unique token-saving layers, import-prune set: the owner's spec

Source: the owner's request in chat, 2026-12-20 (evening, Pacific), kept verbatim so every sub-thread reads the same
text. Survey, collision map and per-layer premise checks are in
`docs/infra-savings/2026-12-21-import-prune-set-survey.md`. Read both before writing code. This is a different set from
the net-new set (`2026-12-20-net-new-layers-spec.md`), the unique-layers set (`2026-12-21-unique-layers-spec.md`), the
layers-c set (`2026-12-21-layers-c-spec.md`) and the AST-diff set (`2026-12-21-ast-diff-set-spec.md`). The survey
records, with evidence, where this set overlaps them.

Title as given: Six Unique Token-Saving Layers: Import Pruning, Incremental Diff Context, Stop-Sequence Optimization,
Constant Folding, Result Fingerprinting, Adaptive Context Packing. Each one started on a separate sub-thread.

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
unchanged-variable elision, tokenizer-aware normalization, local test generation, or adaptive parallelism throttling).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are
additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/
where local analysis is required.

Step zero: read the current code-inclusion, context-assembly, edit-tracking, provider-request, and result-caching
paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Syntax-Aware Import Pruning

### 1.1 Problem
Code blocks frequently contain unused import statements. Those imports add tokens with no value to the model.

### 1.2 Design
An import_prune.py module runs a lightweight local syntax analysis (AST or regex-based) on code blocks before
inclusion. Imports that are not referenced anywhere in the block are stripped. The original file remains available in
the local cache.

### 1.3 Guardrails
Pruning is skipped for blocks under 100 tokens or for code marked as needing full imports. A unit test asserts that an
unused import is removed and a used import is preserved. All pruning events are logged with tokens saved.

## 2. Incremental Diff-Based Context for Iterative Edits

### 2.1 Problem
On iterative coding turns the full file is re-sent even when the user has only changed a few lines.

### 2.2 Design
A diff_context.py module tracks the last version of each file seen in the session. On the next turn it computes a
minimal unified diff of the user's changes and sends only the diff plus a short reference to the prior full version.
The full prior version remains in the local cache and can be restored if the model requests it.

### 2.3 Guardrails
Diff mode is skipped for the first occurrence of a file or when the change exceeds 40 % of the file. A unit test
asserts that a small edit produces a short diff and a large rewrite falls back to the full file. All diff events are
logged with tokens saved.

## 3. Provider-Specific Stop-Sequence Optimization

### 3.1 Problem
Default stop sequences are generic. Many providers continue generating after a complete answer because the stop
sequence is not tuned to their typical completion patterns.

### 3.2 Design
A stop_opt.py module holds a small per-vendor table of additional stop sequences that have been observed to end clean
answers early. The sequences are appended to the request's stop list. The table is updated only from logged
successful early stops; it is never learned online in v1.

### 3.3 Guardrails
Stop sequences are only added for vendors that have been explicitly tested. A fallback to the original stop list always
exists. All added stops are logged. A test verifies that a known early-stop pattern is respected and that incomplete
answers are not truncated.

## 4. Local Constant Folding and Simplification

### 4.1 Problem
Code and prompts contain constant expressions and pure computations that can be resolved locally. Sending them forces
the model to recompute trivial values.

### 4.2 Design
A const_fold.py module walks code blocks and simple arithmetic or string expressions in the prompt. Pure constant
sub-expressions are replaced with their computed result. The original expression is kept in the local cache.

### 4.3 Guardrails
Folding is limited to side-effect-free operations and is skipped for any expression marked as needing to remain
symbolic. A unit test asserts that a constant arithmetic expression is folded and a non-constant expression is left
intact. All folds are logged with tokens saved.

## 5. Session-Level Result Fingerprinting for Exact Reuse

### 5.1 Problem
Identical intermediate results (tool outputs, model snippets, computed values) are regenerated on later turns even
though the inputs have not changed.

### 5.2 Design
A result_fingerprint.py module computes a stable hash of the inputs that produced each intermediate result. On a later
turn the hash is checked; if an exact match exists the prior result is injected and the model or tool call is skipped.
The cache is session-scoped and cleared on session end.

### 5.3 Guardrails
Fingerprinting is only applied to results marked as pure or deterministic. A unit test asserts that an identical input
reuses the prior result and a changed input produces a fresh call. All reuse events are logged with tokens saved.

## 6. Adaptive Context-Window Packing with Priority Scoring

### 6.1 Problem
Context is assembled in arrival order. Low-value blocks can crowd out higher-value blocks and leave unused space at
the end of the window.

### 6.2 Design
A context_pack.py module assigns a priority score to every context block (recency, explicit user reference, prior
success correlation, token density). Blocks are sorted by score and packed until the remaining window budget is
exhausted. Low-score blocks are dropped or replaced with one-line summaries.

### 6.3 Guardrails
Packing never drops a block the user has explicitly marked as required. A unit test asserts that a high-priority block
is included and a low-priority block is summarized or dropped when space is tight. All packing decisions are logged
with tokens saved.

## 7. Sequencing and Measurement

Import pruning and constant folding ship first: both are local and immediately measurable. Incremental diff context and
result fingerprinting follow. Stop-sequence optimization and adaptive packing are phase two because they require
provider-specific validation and scoring calibration.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No
layer's savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may
increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only
constraints on pruning, folding, and fingerprinting are absolute in v1.
