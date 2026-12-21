# Dict-norm set: the owner's spec (verbatim)

Source: the owner's message to the dispatching thread, 2026-12-20 evening Pacific (file dated 2026-12-21 UTC like its
siblings). Everything below the rule is the owner's text unchanged, including its wording. Do not edit it; corrections
and premise checks go in `2026-12-21-dict-norm-set-survey.md`. Layers: `dict_norm`, `const_table`, `length_prior`,
`regex_simplify`, `arg_elide`, `alias_control`.

---

# Spec: Six Unique Token-Saving Layers — Dictionary Normalization, Constant Table Extraction, Output-Length Prior, Regex Simplification, Tool-Argument Elision, Alias Expansion Control. Each one started on their own sub-thread.

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping, pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching, adaptive temperature, whitespace normalization, boilerplate extraction, predictive model switch, constant propagation, adaptive max-tokens, duplicate-line collapse, tool-result compression, predictive eviction, format-string simplification, string internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening, prefetch elision, array truncation, signature caching, stop-sequence extension, comment promotion, summarization trigger, or parenthesis reduction).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/ where local transformation is required.

Step zero: read the current dictionary-handling, constant-usage, output-length, regex, tool-argument, and import-alias paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Dictionary Key Sorting and Deduplication

### 1.1 Problem

Dictionary literals contain unsorted or duplicate keys. Both the duplicates and the lack of order add tokens without adding information.

### 1.2 Design

A dict_norm.py module parses dictionary literals, removes duplicate keys (keeping the last occurrence), and sorts the remaining keys. The original dictionary remains in the local cache.

### 1.3 Guardrails

Normalization is skipped for dictionaries smaller than 6 keys or for content marked as order-sensitive. A unit test asserts that duplicates are removed and keys are sorted, and that a small dictionary is left unchanged. All normalizations are logged with tokens saved.

## 2. Session-Level Constant Table Extraction

### 2.1 Problem

The same constant value is written out in full many times across a session. Each full copy is sent.

### 2.2 Design

A const_table.py module tracks constant values that appear more than three times. Those constants are extracted into a session-level table that is sent once. Later occurrences are replaced with short table references. The full constants remain in the local cache.

### 2.3 Guardrails

Extraction is only applied after a constant has appeared at least four times. A unit test asserts that a repeated constant is replaced with a reference and a unique constant is left full. All extractions are logged with tokens saved.

## 3. Adaptive Output-Length Prior Based on Task Class

### 3.1 Problem

The model is given no strong prior on output length. For task classes that historically produce short answers it continues generating longer responses than necessary.

### 3.2 Design

A length_prior.py module maintains the median output length per task class. On a request of a known class a short system note is added stating the typical length. The note is omitted for unknown classes.

### 3.3 Guardrails

The prior is only added when the historical median is under 120 tokens. A unit test asserts that a known short class receives the prior and an unknown class does not. All priors are logged.

## 4. Local Regex Simplification

### 4.1 Problem

Complex regular expressions contain redundant groups, unnecessary escapes, or verbose character classes that can be shortened without changing the match behavior.

### 4.2 Design

A regex_simplify.py module applies a small set of safe rewrite rules (redundant groups, character-class ranges, unnecessary escapes). The original pattern remains in the local cache.

### 4.3 Guardrails

Simplification is skipped for patterns marked as needing exact form or for patterns under 20 characters. A unit test asserts that a redundant group is removed and a necessary group is kept. All simplifications are logged with tokens saved.

## 5. Predictive Tool-Argument Elision

### 5.1 Problem

Optional tool arguments are included in the call even when the model has not used them on recent invocations of the same tool.

### 5.2 Design

An arg_elide.py module tracks, per tool and per session, which optional arguments have been referenced in the model’s subsequent output. Arguments whose recent usage rate is zero are omitted from the next call. The full argument list remains available for retry.

### 5.3 Guardrails

Elision is never applied to required arguments or to arguments the user has explicitly requested. A unit test asserts that an unused optional argument is omitted and a used argument is kept. All elisions are logged.

## 6. Local Import-Alias Expansion Control

### 6.1 Problem

Short import aliases are expanded to full module names (or vice versa) even when the shorter form is sufficient and clearer for the model.

### 6.2 Design

An alias_control.py module prefers the shortest form that remains unambiguous within the current context. If the alias is unique it is kept; if it collides it is expanded. The original import remains in the local cache.

### 6.3 Guardrails

Control is skipped for imports marked as needing the full name. A unit test asserts that a unique alias is kept short and a colliding alias is expanded. All decisions are logged with tokens saved.

## 7. Sequencing and Measurement

Dictionary normalization, regex simplification, and alias control ship first — all three are local and immediately measurable. Constant table extraction and output-length prior follow. Predictive tool-argument elision is phase two because it requires usage tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on normalization, simplification, and alias control are absolute in v1.
