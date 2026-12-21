# Six unique token-saving layers, AST-diff set: the owner's spec

Source: the owner's request in chat, 2026-12-20 (evening, Pacific), kept verbatim so every sub-thread reads the
same text. Survey, collision map and per-layer premise checks are in
`docs/infra-savings/2026-12-21-ast-diff-set-survey.md`. Read both before writing code. This is a different set from
`2026-12-20-net-new-layers-spec.md` (rewrite, tool subset, prune, race, pattern cache, scheduler) and from
`2026-12-21-unique-layers-spec.md` (resize, constrained decode, cheap validate, elision, budget allocator, clustering).
Both are named in section 0 as already specified.

Title as given: Six Unique Token-Saving Layers: AST Diff Minimization, Relevance Decay, Multi-Provider Probe,
Dead-Code Stripping, Common-Substring Hoisting, Predictive Tool Pre-Injection. Each one done as a separate sub-thread.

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
short answers, or cost-based early exit).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are
additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/
where local AST, string, or prediction logic is required.

Step zero: read the current code-inclusion, context-assembly, multi-provider, tool-execution, and session-history
paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local AST-Based Code-Diff Minimization

### 1.1 Problem
Code blocks or patches are sent in full even when only a small structural portion has changed since the last
inclusion. The model re-processes unchanged code.

### 1.2 Design
A ast_diff.py module parses code blocks into an AST (using tree-sitter or an equivalent already present in the
workspace). It computes a minimal structural diff against the previously sent version of the same block and sends
only the changed nodes plus a short anchor. The full block remains available in the local cache.

### 1.3 Guardrails
Diff minimization is skipped for blocks under 300 tokens or for code marked as needing full fidelity. A unit test
asserts that an unchanged function is omitted and a changed function is sent. All diff events are logged with tokens
saved.

## 2. Adaptive Context Relevance Decay

### 2.1 Problem
Context items that remain relevant but with decreasing importance continue to be sent at full size, accumulating
cost over long sessions.

### 2.2 Design
A relevance_decay.py module applies a configurable decay function (linear or exponential) to the importance score of
each context item based on turns since last reference. Items whose decayed score falls below a threshold are
progressively compressed or replaced with shorter digests. The decay is advisory to the existing pruning and
compression layers.

### 2.3 Guardrails
Keep-set items and open decisions are exempt from decay. All decay decisions are logged. A test verifies that a
recently referenced item is preserved while an unreferenced item is compressed.

## 3. Multi-Provider Parallel Probe with First-Success Cancel

### 3.1 Problem
Non-critical tasks are sent to a single provider even when several cheap providers could answer them. Waiting for
one provider can be slower and more expensive than racing a few cheap ones.

### 3.2 Design
A multi_probe.py module, for task classes marked as probe-eligible, launches the same request to two or three of the
cheapest available providers in parallel. The first result that passes a lightweight quality check is returned and
the remaining calls are cancelled. The feature is disabled for any task class that requires a specific provider.

### 3.3 Guardrails
Probing is only enabled for non-critical task classes and when multiple cheap providers are configured. Total probe
cost is tracked; if it exceeds the single-provider baseline by more than 15 % the feature auto-disables. All probe
events are logged.

## 4. Automatic Unused-Import and Dead-Code Stripping

### 4.1 Problem
Code blocks frequently contain unused imports, unreachable statements, or dead functions that add tokens without
contributing to the model's next step.

### 4.2 Design
A dead_code.py module runs a lightweight local analysis (import usage, reachability) on code blocks before
inclusion. Unused imports and unreachable code are stripped. The original block remains available in the local cache
if the model later requests it.

### 4.3 Guardrails
Stripping is skipped for blocks under 200 tokens or for code marked as needing full fidelity. A unit test asserts
that an unused import is removed and a used import is preserved. All stripping events are logged with tokens saved.

## 5. Session-Wide Common-Substring Extraction

### 5.1 Problem
Long sessions contain repeated phrases, error messages, file paths, or boilerplate that are re-sent in full on every
turn.

### 5.2 Design
A substring_hoist.py module scans the current session context for substrings that appear more than a configurable
number of times and exceed a minimum length. Those substrings are extracted into a shared reference table and
replaced in the context with short pointers. The table is sent once per session or when it changes.

### 5.3 Guardrails
Extraction is skipped for short sessions or when the total savings would be under 100 tokens. Private or sensitive
substrings are excluded. All hoisting events are logged. A test verifies that a repeated path is hoisted and a unique
string is left intact.

## 6. Predictive Next-Tool-Result Pre-Injection

### 6.1 Problem
Models frequently request tool results that can be predicted from the immediately preceding context and recent
tool-call patterns, causing an extra round-trip.

### 6.2 Design
A pre_inject.py module maintains a short-term model of likely next tool calls based on the current request and recent
history. When confidence exceeds a threshold it pre-injects the predicted tool result (from cache or a fast local
computation) into the context before the model call. If the model does not use the pre-injected result, it is
ignored.

### 6.3 Guardrails
Pre-injection is disabled for tools with side effects. A false pre-injection (model ignores or overrides the result)
is logged. Above a 10 % error rate the feature auto-disables for that tool class. All pre-injection events are logged
with tokens saved.

## 7. Sequencing and Measurement

AST diff minimization and dead-code stripping ship first: both are local, low-risk, and immediately measurable.
Relevance decay and common-substring extraction follow. Multi-provider probing and predictive pre-injection are
phase two because they require more careful cost accounting and correctness testing.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No
layer's savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may
increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only
constraints on analysis and extraction are absolute in v1.
