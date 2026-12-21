# Rjust set: spec (six unique token-saving layers)

Owner text, verbatim, as received 2026-12-21, under the title "Six Unique Token-Saving Layers — Rjust Collapsing,
Staticmethod Extraction, Length-Based Frequency, Reverse Collapsing, Similarity Merging, Ternary-to-If Simplification.
Each one started on their own sub-thread." The dispatcher's survey, collision rules and premise checks are in
`2026-12-21-rjust-set-survey.md`; read it with this file. (Line breaks inside the long paragraph below were added by
the dispatcher; the words are the owner's.)

## 0. Scope and Non-Overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory, provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision, session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers, cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding, result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference, comment stripping, pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching, adaptive temperature, whitespace normalization, boilerplate extraction, predictive model switch, constant propagation, adaptive max-tokens, duplicate-line collapse, tool-result compression, predictive eviction, format-string simplification, string internment, reasoning-effort downgrade, numeric compression, template specialization, control-flow flattening, prefetch elision, array truncation, signature caching, stop-sequence extension, comment promotion, summarization trigger, parenthesis reduction, dictionary normalization, constant table extraction, output-length prior, regex simplification, tool-argument elision, alias expansion control, multi-line collapsing, error templating, top-p reduction, path normalization, block merging, boolean simplification, list expansion, type-annotation caching, frequency-penalty increase, URL shortening, prompt-segment dropping, ternary flattening, set normalization, exception-handler extraction, presence-penalty increase, env-var collapsing, field pruning, slice simplification, dict expansion, assertion extraction, top-k reduction, method-call collapsing, message reordering, f-string simplification, tuple expansion, decorator extraction, repetition-penalty increase, attribute collapsing, window sliding, lambda simplification, generator expansion, logging extraction, temperature annealing, subscript collapsing, tool batching, match simplification, class-attribute hoisting, validation extraction, top-p annealing, pure-call collapsing, age-based compression, with-statement simplification, concat collapsing, constant-expression extraction, frequency annealing, append collapsing, result hash caching, await simplification, dict-update collapsing, format-specifier extraction, presence annealing, set-add collapsing, complexity temperature, try-except simplification, format collapsing, magic-method extraction, top-k annealing, increment collapsing, recency reordering, finally simplification, replace collapsing, property extraction, min-p reduction, extend collapsing, error caching, else simplification, split collapsing, class-method extraction, typical-p reduction, pop collapsing, prompt compression, for-else simplification, join collapsing, static-method extraction, eta-cutoff reduction, discard collapsing, density summarization, while-else simplification, strip collapsing, class-variable extraction, mirostat-tau reduction, remove collapsing, access-pattern truncation, try-finally simplification, lstrip collapsing, instance-method extraction, mirostat-eta reduction, insert collapsing, age-density dropping, with-else simplification, rstrip collapsing, class-property extraction, top-a reduction, clear collapsing, frequency reordering, if-else simplification, center collapsing, class-static extraction, length-based temperature, dict-clear collapsing, frequency compression, match-constant simplification, ljust collapsing, classmethod extraction, length-based top-p, set-clear collapsing, default elision, or lambda-to-def simplification).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: cli/assets/gateway/app/. CLI-side helpers under cli/src/peek/ where local transformation is required.

Step zero: read the current string-rjust, staticmethod, frequency-penalty, list-reverse, context-similarity, and ternary-to-if paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local Repeated String-Rjust Collapsing

### 1.1 Problem

A sequence of rjust calls on the same string is sent in full even though the result can be expressed more compactly.

### 1.2 Design

An rjust_collapse.py module detects chains of rjust calls. The chain is rewritten as a single rjusted literal when all arguments are pure. The original chain remains in the local cache.

### 1.3 Guardrails

Collapsing is skipped for chains shorter than three rjusts or for content marked as needing the original form. A unit test asserts that an rjust chain is collapsed and a short chain is left intact. All collapses are logged with tokens saved.

## 2. Session-Level Common Staticmethod Extraction

### 2.1 Problem

The same staticmethod definition is repeated across multiple classes. Each full copy is sent.

### 2.2 Design

A staticmethod_extract.py module identifies staticmethod patterns that appear more than twice. The method is extracted into a session-level reference. Later occurrences use a short application of the shared method. The original methods remain in the local cache.

### 2.3 Guardrails

Extraction is only applied after the same pattern has appeared at least three times. A unit test asserts that a repeated staticmethod is shortened and a unique method is sent in full. All extractions are logged with tokens saved.

## 3. Adaptive Frequency-Penalty Reduction by Session Length

### 3.1 Problem

As a session lengthens beyond an initial threshold, the model continues to use a frequency penalty that is higher than necessary for later, more constrained turns.

### 3.2 Design

A length_freq.py module tracks session turn count. After a second configurable threshold the frequency penalty is reduced by an additional step on each subsequent turn (default step: 0.02). The reduction is capped. The original penalty remains available for retry.

### 3.3 Guardrails

The penalty is never lowered below 0.0. A unit test asserts that a very long session receives a further reduced penalty and a moderately long session does not. All reductions are logged.

## 4. Local Repeated List-Reverse Collapsing

### 4.1 Problem

A sequence of reverse operations on the same list is sent in full even though the final list can be constructed more compactly.

### 4.2 Design

A reverse_collapse.py module detects a sequence of reverse calls on the same list. The sequence is rewritten as a single list construction when the subsequent modifications are pure. The original sequence remains in the local cache.

### 4.3 Guardrails

Collapsing is skipped for sequences shorter than three reverses or for lists marked as needing incremental modification. A unit test asserts that a reverse sequence is collapsed and a short sequence is left intact. All collapses are logged with tokens saved.


## 5. Predictive Context-Block Merging by Similarity

### 5.1 Problem

Adjacent context blocks that are highly similar are sent separately, duplicating shared content.

### 5.2 Design

A sim_merge.py module computes a similarity score between adjacent blocks. Blocks whose similarity exceeds a threshold are merged so the shared content appears only once, followed by the unique suffixes. The original blocks remain in the local cache.

### 5.3 Guardrails

Merging is skipped when the expected savings are under 50 tokens. A unit test asserts that two highly similar blocks are merged and two dissimilar blocks are left separate. All merges are logged with tokens saved.

## 6. Local Ternary-to-If Simplification for Complex Ternaries

### 6.1 Problem

Complex ternary expressions can sometimes be rewritten as if-else statements that use fewer tokens while remaining equivalent.

### 6.2 Design

A ternary_to_if.py module identifies complex ternary expressions. When the if-else form is shorter, the ternary is replaced with the if-else form. The original ternary remains in the local cache.

### 6.3 Guardrails

Simplification is skipped for ternaries under 40 tokens or when the if-else form is not shorter. A unit test asserts that a complex ternary is converted when shorter and a simple ternary is left intact. All simplifications are logged with tokens saved.

## 7. Sequencing and Measurement

String-rjust collapsing, list-reverse collapsing, and ternary-to-if simplification ship first — all three are local and immediately measurable. Staticmethod extraction and length-based frequency-penalty reduction follow. Predictive context-block merging by similarity is phase two because it requires similarity computation across blocks.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer’s savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on collapsing and simplification are absolute in v1.

## 9. Dispatch instruction (owner, same message)

Make sure you tell all sub-threads that the minute they are done with writing source code, tests and docs, they must immediately commit their changes, merge to origin/dev, and only run tests after all work has landed in origin/dev, not before. Do not raise a PR until after source, tests, and docs are committed and pushed to origin/dev. No exceptions. Also make sure to have each one of the 6 on a different sub-thread.

