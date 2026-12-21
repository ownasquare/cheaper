# Six unique token-saving layers, class-hoist set: the owner's spec

The owner's text, verbatim, as given to the dispatching thread on 2026-12-20 (Pacific). Survey, collision map and
premise checks: `docs/infra-savings/2026-12-21-classhoist-set-survey.md`. Nothing below was edited (line breaks in the
long paragraph of section 0 were added for width only).

---

# Spec: Six Unique Token-Saving Layers — Class-Attribute Hoisting, Validation Extraction, Top-P Annealing, Pure-Call Collapsing, Age-Based Compression, With-Statement Simplification. Each one started on their own sub-thread.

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
exception-handler extraction, presence-penalty increase, env-var collapsing, field pruning, slice simplification, dict
expansion, assertion extraction, top-k reduction, method-call collapsing, message reordering, f-string
simplification, tuple expansion, decorator extraction, repetition-penalty increase, attribute collapsing, window
sliding, lambda simplification, generator expansion, logging extraction, temperature annealing, subscript collapsing,
tool batching, or match simplification).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are
additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/
where local transformation is required.

Step zero: read the current class-attribute, validation, sampling-parameter, pure-function, context-age, and
with-statement paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Class-Attribute Hoisting

### 1.1 Problem

The same class attribute is written out in full many times across a session. Each full copy is sent.

### 1.2 Design

A class_hoist.py module tracks class attributes that appear more than three times. Those attributes are extracted into
a session-level table that is sent once. Later occurrences are replaced with short table references. The full
attributes remain in the local cache.

### 1.3 Guardrails

Hoisting is only applied after an attribute has appeared at least four times. A unit test asserts that a repeated
attribute is replaced with a reference and a unique attribute is left full. All hoistings are logged with tokens
saved.
## 2. Session-Level Common Validation Extraction

### 2.1 Problem

The same validation check is repeated across multiple blocks. Each full copy is sent.

### 2.2 Design

A valid_extract.py module identifies validation patterns that appear more than twice. The check is extracted into a
session-level reference. Later occurrences use a short call to the shared validator. The original checks remain in the
local cache.

### 2.3 Guardrails

Extraction is only applied after the same pattern has appeared at least three times. A unit test asserts that a
repeated validation is shortened and a unique validation is sent in full. All extractions are logged with tokens saved.
## 3. Adaptive Top-P Annealing for Long Sessions

### 3.1 Problem

As a session lengthens, the model continues to use the initial top-p even though later turns benefit from more
consistent, less variable output.

### 3.2 Design

A topp_anneal.py module tracks session turn count. After a configurable turn threshold the top-p value is reduced by a
small step on each subsequent turn (default step: 0.01). The reduction is capped. The original top-p remains available
for retry.

### 3.3 Guardrails

Top-p is never lowered below 0.6. A unit test asserts that a long session receives a reduced top-p and a short session
does not. All anneal steps are logged.

## 4. Local Repeated Pure-Function Call Collapsing

### 4.1 Problem

The same pure function is called multiple times with the same arguments within a block. Each call is sent even though
the result is constant for the request.
### 4.2 Design

A pure_collapse.py module detects repeated calls to functions marked as pure. The first call is left intact; later
calls are replaced with a short local binding. The original calls remain in the local cache.

### 4.3 Guardrails

Collapsing is skipped for calls that appear fewer than three times or for functions not marked pure. A unit test
asserts that repeated pure calls are collapsed and a non-pure call is left intact. All collapses are logged with
tokens saved.

## 5. Predictive Context Compression by Age

### 5.1 Problem

Older context blocks continue to be sent at full fidelity long after their relevance has declined, consuming tokens
that could be saved with stronger compression.

### 5.2 Design

An age_compress.py module tracks the age (turns since last reference) of each context block. Blocks older than a
threshold receive an additional compression pass (summarization or truncation). The decision is advisory to the
existing compression layers.

### 5.3 Guardrails

Compression is never applied to blocks the user has marked as required. A unit test asserts that an old unreferenced
block is marked for stronger compression and a recent block is not. All compressions are logged.
## 6. Local With-Statement Simplification

### 6.1 Problem

With statements whose context manager is a pure constant still include the with syntax and the manager expression. The
model must re-interpret a construct that can be simplified.

### 6.2 Design

A with_simplify.py module identifies with statements whose context manager is a pure constant. The body is kept and
the with syntax plus the manager are removed. The original statement remains in the local cache.

### 6.3 Guardrails

Simplification is skipped for non-constant managers or for blocks under 50 tokens. A unit test asserts that a constant
with-statement is simplified and a non-constant one is left intact. All simplifications are logged with tokens saved.

## 7. Sequencing and Measurement

Class-attribute hoisting, pure-call collapsing, and with-statement simplification ship first — all three are local and
immediately measurable. Validation extraction and top-p annealing follow. Predictive context compression by age is
phase two because it requires age tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No
layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may
increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only
constraints on hoisting, collapsing, and simplification are absolute in v1.
