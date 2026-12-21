# Six unique token-saving layers, set-normalization set: the owner's spec

The owner's text, verbatim, as given to the dispatching thread on 2026-12-21. Survey, collision map and
premise checks: `docs/infra-savings/2026-12-21-setnorm-set-survey.md`. Nothing below was edited.

---

# Spec: Six Unique Token-Saving Layers — Set Normalization, Exception-Handler Extraction, Presence-Penalty Increase, Env-Var Collapsing, Field Pruning, Slice Simplification. Each one started on their own sub-thread.

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping, pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching, adaptive temperature, whitespace normalization, boilerplate extraction, predictive model switch, constant propagation, adaptive max-tokens, duplicate-line collapse, tool-result compression, predictive eviction, format-string simplification, string internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening, prefetch elision, array truncation, signature caching, stop-sequence extension, comment promotion, summarization trigger, parenthesis reduction, dictionary normalization, constant table extraction, output-length prior, regex simplification, tool-argument elision, alias expansion control, multi-line collapsing, error templating, top-p reduction, path normalization, block merging, boolean simplification, list expansion, type-annotation caching, frequency-penalty increase, URL shortening, prompt-segment dropping, or ternary flattening).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/ where local transformation is required.

Step zero: read the current set-handling, exception-handling, sampling-parameter, environment-variable, tool-result, and slice-expression paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Set Literal Sorting and Deduplication

### 1.1 Problem

Set literals contain unsorted or duplicate elements. Both the duplicates and the lack of order add tokens without adding information.

### 1.2 Design

A set_norm.py module parses set literals, removes duplicates, and sorts the remaining elements. The original set remains in the local cache.

### 1.3 Guardrails

Normalization is skipped for sets smaller than 5 elements or for content marked as order-sensitive. A unit test asserts that duplicates are removed and elements are sorted, and that a small set is left unchanged. All normalizations are logged with tokens saved.

## 2. Session-Level Common Exception-Handler Extraction

### 2.1 Problem

The same try/except pattern is repeated across multiple blocks. Each full copy is sent.

### 2.2 Design

An except_extract.py module identifies try/except patterns that appear more than twice. The handler is extracted into a session-level reference. Later occurrences use a short call to the shared handler. The original handlers remain in the local cache.

### 2.3 Guardrails

Extraction is only applied after the same pattern has appeared at least three times. A unit test asserts that a repeated handler is shortened and a unique handler is sent in full. All extractions are logged with tokens saved.

## 3. Adaptive Presence-Penalty Increase for Off-Topic Tasks

### 3.1 Problem

Task classes that historically drift off-topic continue to use a default presence penalty, allowing the model to introduce irrelevant content.

### 3.2 Design

A presence_adapt.py module tracks off-topic rate per task class. For classes whose historical off-topic rate is high the presence penalty is increased (default increase: 0.15). Other classes keep the original value.

### 3.3 Guardrails

The penalty is never raised above 1.0. A unit test asserts that an off-topic class receives a higher penalty and an on-topic class does not. All adjustments are logged.

## 4. Local Environment-Variable Reference Collapsing

### 4.1 Problem

The same environment variable is looked up multiple times within a block. Each lookup is sent even though the value is constant for the request.

### 4.2 Design

An env_collapse.py module detects repeated environment-variable lookups. The first lookup is left intact; later lookups are replaced with a short local binding. The original lookups remain in the local cache.

### 4.3 Guardrails

Collapsing is skipped for lookups that appear fewer than three times or for content marked as needing repeated lookups. A unit test asserts that repeated lookups are collapsed and a single lookup is left intact. All collapses are logged with tokens saved.

## 5. Predictive Tool-Result Field Pruning

### 5.1 Problem

Tool results contain fields that the model has not accessed on recent calls of the same tool. Those fields continue to be sent.

### 5.2 Design

A field_prune.py module tracks, per tool and per session, which result fields have been referenced in the model’s subsequent output. Fields with zero recent access are omitted from the next result. The full result remains in the local cache.

### 5.3 Guardrails

Pruning is never applied to fields the user has marked as required. A unit test asserts that an unused field is omitted and a used field is kept. All prunings are logged.

## 6. Local Slice Notation Simplification

### 6.1 Problem

Slice expressions use default start, stop, or step values that can be omitted without changing meaning.

### 6.2 Design

A slice_simplify.py module rewrites slices to the shortest form that preserves the same selection. Default values are dropped. The original slice remains in the local cache.

### 6.3 Guardrails

Simplification is skipped for slices marked as needing explicit bounds or for expressions under 30 tokens. A unit test asserts that a default-bounded slice is shortened and a non-default slice is left intact. All simplifications are logged with tokens saved.

## 7. Sequencing and Measurement

Set normalization, environment-variable collapsing, and slice simplification ship first — all three are local and immediately measurable. Exception-handler extraction and presence-penalty increase follow. Predictive field pruning is phase two because it requires access tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on normalization, collapsing, and simplification are absolute in v1.
