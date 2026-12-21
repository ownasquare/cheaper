# Six unique token-saving layers, dead-branch set: the owner's spec

Source: the owner's request in chat, 2026-12-21 (board time). Kept here so every sub-thread reads the same text.
Survey findings, collision rules and per-layer premise checks are in
`docs/infra-savings/2026-12-21-dead-branch-set-survey.md`. Read both before writing code.

Set naming: batch A is `2026-12-20-net-new-layers-*`, batch B `2026-12-21-unique-layers-*`, batch C
`2026-12-21-layers-c-*`, then `ast-diff-set-*` and `code-text-set-*`. This one is named after its first layer.
Title in the owner's words: "Six Unique Token-Saving Layers: Dead-Branch Elimination, Synonym Compression, Entity
Coreference, Comment Stripping, Pre-Flight Token Estimation, Incremental Schema Inference".

## 0. Scope and non-overlap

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
stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring
compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive
parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding,
result fingerprinting, or adaptive context packing).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are
additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: `cli/assets/gateway/app/`. CLI-side helpers under
`cli/src/peek/` where local analysis is required.

Step zero: read the current code-inclusion, prompt-assembly, entity-tracking, comment-handling, token-estimation,
and structured-data paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local dead-branch elimination via control-flow analysis (`dead_branch.py`)

Problem: code blocks contain unreachable branches that are still serialized and sent. Those branches add tokens
with zero value.

Design: a `dead_branch.py` module performs lightweight static analysis on code blocks. Constant conditions that
resolve to false, and branches that are never entered under the visible control flow, are stripped. The original
block remains in the local cache.

Guardrails: elimination is skipped for blocks under 150 tokens or when analysis confidence is low. A unit test
asserts that a constant-false branch is removed and a live branch is preserved. All eliminations are logged with
tokens saved.

## 2. Prompt-level synonym compression (`synonym_compress.py`)

Problem: prompts and system messages use verbose multi-word phrases that have shorter, equally clear equivalents.
Those phrases add tokens on every turn.

Design: a `synonym_compress.py` module holds a curated dictionary of high-frequency verbose phrases and their
shorter replacements. The dictionary is applied as a final pass before the request is sent. Replacements are
limited to phrases that have been verified not to change meaning for the target models.

Guardrails: compression is skipped for user-authored text that has been explicitly marked as literal. A unit test
asserts that a known verbose phrase is shortened and an unmarked phrase is left intact. All replacements are
logged with tokens saved.

## 3. Cross-turn entity coreference resolution (`entity_coref.py`)

Problem: the same entity (file path, function name, variable, class) is spelled out in full on every turn even
after it has been established in the session.

Design: an `entity_coref.py` module tracks entities that have appeared in the session. After the first full
mention, subsequent occurrences are replaced with a short reference (for example a truncated path or a
session-local alias). The full form remains in the local cache and can be restored if the model requests
clarification.

Guardrails: coreference is only applied after the entity has been mentioned at least once in the current session.
A unit test asserts that a second mention is shortened and the first mention remains full. All substitutions are
logged with tokens saved.

## 4. Local regex-based comment stripping with preservation markers (`comment_strip.py`)

Problem: code comments are sent even when they are not needed for the current task. Most comments add tokens
without changing the model's ability to act.

Design: a `comment_strip.py` module removes line and block comments using regex or lightweight parsing. Comments
that contain an explicit preservation marker (for example `// keep` or `/* essential */`) are retained. The
original comments remain in the local cache.

Guardrails: stripping is skipped for files under 80 tokens or for code marked as needing full comments. A unit
test asserts that an unmarked comment is removed and a marked comment is preserved. All stripping events are
logged with tokens saved.

## 5. Provider token-budget pre-flight estimation (`preflight_budget.py`)

Problem: requests are assembled and then rejected or truncated by the provider when they exceed the model's
context window or a soft budget. The waste is discovered only after the request has been built.

Design: a `preflight_budget.py` module estimates token count using a local tokenizer approximation before the
request is finalized. If the estimate exceeds a soft threshold for the chosen provider and model, the
lowest-priority context blocks are summarized or dropped until the estimate falls under the threshold.

Guardrails: estimation is approximate and always errs on the side of keeping required blocks. A unit test asserts
that an oversized request is reduced and a request under the threshold is left unchanged. All reductions are
logged with tokens saved.

## 6. Incremental schema inference for structured data (`schema_delta.py`)

Problem: repeated JSON objects or structured payloads re-send the full schema or key list on every turn even when
the shape has not changed.

Design: a `schema_delta.py` module tracks the schema of structured data seen in the session. On subsequent turns
only the delta (new keys, changed types, or omitted fields) is sent, together with a short reference to the prior
schema. The full prior schema remains in the local cache.

Guardrails: delta mode is skipped for the first occurrence of a schema or when more than 30 % of keys have
changed. A unit test asserts that an unchanged schema produces a short delta and a substantially changed schema
falls back to the full form. All delta events are logged with tokens saved.

## 7. Sequencing and measurement

Dead-branch elimination, comment stripping, and synonym compression ship first: all three are local and
immediately measurable. Entity coreference and incremental schema inference follow. Pre-flight token estimation is
phase two because it requires calibration against real provider limits.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No
layer's savings are blended into routing savings.

## 8. Non-negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No layer
may increase p95 latency by more than 200 ms on the critical path. All savings are attributed separately.
Local-only constraints on dead-branch elimination, comment stripping, and synonym compression are absolute in v1.
