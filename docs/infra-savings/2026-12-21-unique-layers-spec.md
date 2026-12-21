# Six unique token-saving layers: the owner's spec

Source: the owner's request in chat, 2026-12-21, kept here so every sub-thread reads the same text.
Survey, collision rules and per-layer premise checks are in
`docs/infra-savings/2026-12-21-unique-layers-survey.md`. Read both before writing code. This is a
different set from the one in `2026-12-20-net-new-layers-spec.md` (rewrite, tool subset, prune, race,
pattern cache, scheduler); that spec's layers are named in section 0 below as already specified.

## 0. Scope and non-overlap

Six infrastructure techniques that have not been specified before. They do not modify routing
decisions, fingerprint tables, effort-level selection, or any previously specified layer (response
cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching,
trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt
hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting,
importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware
scheduling, structured-output forcing, external memory, provider packing, incremental tool results,
template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing,
skeleton reuse, non-LLM compression, request collapsing, or success-rate-driven preference).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All
six layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: `cli/assets/gateway/app/`. CLI-side helpers
under `cli/src/peek/` where local state or constrained generation is required.

Step zero: read the current context-assembly, streaming, tool-execution, and session-state paths.
Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Dynamic context-window resizing by marginal cost (`marginal_resize.py`)

Problem: models with long-context pricing charge significantly more per token beyond certain
thresholds. Including low-value context blocks can cost more than the benefit they provide.

Design: estimate the cost of each candidate context block (history summary, tool result, memory
record) against the model's current pricing tier. Blocks whose estimated cost exceeds a
configurable value threshold are dropped or replaced with a one-line pointer. The threshold is
per-model and can be tightened as the session's cumulative spend rises.

Guardrails: blocks marked as keep-set or containing open decisions are never dropped. All resize
decisions are logged with tokens and dollars saved. A unit test asserts that a high-value block
survives while a low-value block is removed.

## 2. Local constrained decoding for structured tasks (`constrained_decode.py`)

Problem: even with structured-output instructions, models still emit filler tokens before and after
the required structure. A local constrained decoder can force the model to produce only valid tokens.

Design: for task classes that already prefer structured output, apply a local grammar or
finite-state constraint during streaming. Invalid tokens are suppressed or the stream is steered
back onto the grammar. The expensive model therefore emits fewer total tokens for the same valid
result.

Guardrails: only enabled for task classes with a known grammar and a high historical success rate
under constraint. A fallback to unconstrained generation exists. All constraint events are logged.

## 3. Cheap-model validation and early stop (`cheap_validate.py`)

Problem: expensive models continue generating after a usable answer has already appeared. A small
model can confirm completeness faster and allow the expensive generation to be cancelled.

Design: launch a small local or Haiku-low model in parallel (or on a short delay) that watches the
expensive model's stream. When the small model judges the answer complete and valid, the expensive
stream is cancelled. The small model's judgment is advisory and can be overridden by a second
signal from the existing mid-stream capper.

Guardrails: validation is skipped for high-stakes task classes. Two signals are preferred before
cancellation. All early-stop events are logged with tokens saved. A test with a long valid answer
asserts it is not cancelled prematurely.

## 4. Predictive tool-call elision (`elision.py`)

Problem: many tool calls are issued even when their results are predictable from recent context
(unchanged file, repeated search, known command output).

Design: maintain short-term fingerprints of recent tool results and context. When a new tool call's
expected result matches a fingerprint with high confidence, the call is skipped and the predicted
result is injected instead. Confidence is based on mtime, content hash, or lexical overlap.

Guardrails: disabled for tools with side effects. A false elision (the model later requests the
real result) is logged and counts against the feature. Above a 5 % error rate the feature
auto-disables for that tool.

## 5. Session-level token-budget allocator (`budget_allocator.py`)

Problem: sessions have implicit or explicit token budgets. Without allocation, early turns can
consume the budget and force later turns into expensive models or truncated contexts.

Design: track remaining session budget (user-set or derived from recent spend). Estimate the number
of remaining turns and assign a per-turn token ceiling that tightens as the budget depletes. The
ceiling is passed to the existing output-budget and pruning layers as a dynamic limit.

Guardrails: the allocator never sets a ceiling below a minimum viable size for the task class. All
allocation decisions are logged. The user can disable or override the budget.

## 6. Cheap-signal clustering for ultra-short prompt reuse (`cluster_reuse.py`)

Problem: similar tasks are re-prompted in full even when a one-line template derived from a past
success would suffice.

Design: cluster past successful interactions using only cheap signals (token overlap, structural
shape, task-class tags). When a new request matches a cluster above a threshold, a one-line template
extracted from the cluster is offered as the prompt skeleton. No embeddings are used.

Guardrails: clustering is local-only. Templates are stripped of private content. A match must be
confirmed by the user or by a high confidence score before the short template is used. All matches
are logged.

## 7. Sequencing and measurement

Marginal-cost resizing and cheap-model validation ship first: both are immediately measurable and
low-risk. Predictive tool elision and session budget allocation follow. Constrained decoding and
cheap-signal clustering are phase two because they require more careful correctness testing.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and
dashboard. No layer's savings are blended into routing savings.

## 8. Non-negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill
switch. No layer may increase p95 latency by more than 200 ms on the critical path. All savings are
attributed separately. Local-only constraints on clustering and memory are absolute in v1.
