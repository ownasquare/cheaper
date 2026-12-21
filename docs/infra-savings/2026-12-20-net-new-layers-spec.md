# Six net-new token-saving layers: the owner's spec

Source: the owner's request in chat, 2026-12-20. Kept here so every sub-thread reads the same text.
Survey findings, collision rules and per-layer premise checks are in
`docs/infra-savings/2026-12-20-net-new-layers-survey.md`. Read both before writing code.

## 0. Scope and non-overlap

Six additional infrastructure techniques for reducing token spend. They do not modify routing
decisions, fingerprint tables, effort-level selection, or any earlier layer (semantic cache,
response cache, retrieval, compression, tool dedup, early termination, batching, trimming,
speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting,
token-aware decomposition). Where a layer here interacts with an existing one (a rewritten query is
more likely to hit the semantic cache), the interaction is noted but ownership of the existing layer
stays unchanged. All layers are additive and ship with a per-request or per-session kill switch.

Repo: `ownasquare/cheaper`. Branch: `dev`. Primary home: `cli/assets/gateway/app/`. CLI-side helpers
live under `cli/src/peek/` where needed for local rewriting or pruning.

Step zero before any implementation: read the current request-assembly path, tool-registration path
and history-handling path in the gateway and CLI. Confirm which of the six can be inserted without a
rewrite. Flag any that need new infrastructure (local model runtime, embedding store, etc.) as phase two.

## 1. Local query rewriting (`query_rewrite.py`)

Problem: prompts are verbose or structured in ways that lower cache-hit probability. A denser rewrite
can cut input tokens and raise the chance of hitting a semantic or prefix cache.
Design: a local module runs a small local model (or a deterministic rule-based compressor as the
fallback) on the user-visible part of the prompt. The rewrite keeps intent, file references and hard
constraints and removes filler. The rewritten prompt replaces the original for the provider call; the
original is kept for the peek ledger and user-facing logs.
Guardrails: skipped when the prompt is under 200 tokens or the user marked the request literal. The
rewrite is logged with before and after token counts. A unit test asserts that a known constraint
(file path, error message, explicit instruction) survives the rewrite.

## 2. Dynamic tool-schema subsetting (`tool_subset.py`)

Problem: full tool schemas are sent on every call even when the task needs one or two tools.
Design: score the available tools against the current request by keyword overlap, recent tool-use
history and a static relevance map. Send only the top-k tools (default 3 to 5) plus any the router
requires. The full set stays registered for the session so a follow-up can expand it.
Guardrails: never drop a tool used in the previous turn or marked always-on. Log the decision. If the
model later asks for a missing tool, re-send the full set and count a subset-miss.

## 3. Importance-weighted history pruning (`importance_prune.py`)

Problem: age-based or turn-count trimming drops content that is still relevant and keeps content that
is not. Relevance to the current turn is a better signal.
Design: score each prior turn by lexical overlap with the current request, presence of open tasks or
error messages, and explicit user markers. Turns under a threshold are dropped or replaced with a
one-line digest. It runs after the existing compression and trimming layers.
Guardrails: turns with open decisions, file paths or user directives are in a keep-set. The scoring
function and threshold are configurable and logged. A test with a buried but still-relevant
constraint asserts it is not pruned.

## 4. Speculative multi-model racing with early cancel (`model_race.py`)

Problem: some tasks are ambiguous in difficulty. Cheap-only risks a retry; expensive-only wastes tokens.
Design: for eligible task classes (explain, review, light code fix) launch two calls in parallel, the
cheapest viable model and the next tier up. The first result that passes a lightweight quality check
(completeness, expected structure, no obvious repetition) is returned and the other is cancelled. If
both finish, pick the higher-quality or lower-cost result by a configurable preference.
Guardrails: off by default for high-stakes classes and for any request marked latency-sensitive. Track
total race cost; if it exceeds the single-call baseline by more than 20% over a rolling window, the
feature disables itself for that task class. Cancellation must be real (provider-supported or a
client-side abort) so the second call does not finish and bill.

## 5. Cross-session pattern cache, privacy-preserving (`pattern_cache.py`)

Problem: users solve similar problems across sessions; good low-token prompt templates and fix
patterns are rediscovered every time.
Design: store anonymized templates: the structure of a successful prompt with private identifiers
stripped, plus the model and effort that worked. On a new request, look for a high-similarity
structural match; if found, instantiate the template with the current private details. Matching is by
structural similarity only; raw user content never leaves the local machine or is shared.
Guardrails: stored patterns are stripped of file contents, credentials and unique identifiers. Local
by default; a future opt-in shared mode would use only the anonymized templates. Every hit is logged
and the user can disable the feature entirely.

## 6. Quota- and waste-aware scheduling (`quota_scheduler.py`)

Problem: requests that hit rate limits, or trigger known wasteful generation (repetition, rambling
after the answer is complete), still consume tokens and quota.
Design: watch remaining rate-limit headroom and recent generation patterns. When headroom is low,
delay non-urgent requests, switch them to a cheaper model, or inject an earlier stop instruction.
When the model repeats or continues after a completion signal, inject a soft-stop, or abort and retry
with a tighter output budget.
Guardrails: never delay a request the user marked urgent. Log every delay and switch with its reason.
The waste detector needs two independent signals before aborting, so valid long answers are not cut.

## 7. Sequencing and measurement

Local query rewriting and dynamic tool subsetting ship first (local, low risk, immediately
measurable). Importance-weighted pruning follows. Model racing and the pattern cache are phase two
because they need more careful cost accounting and privacy review. Quota-aware scheduling can be added
incrementally once the other layers log cleanly.

Every layer logs tokens avoided, dollars avoided and any secondary effects (cache-hit rate change,
retry rate change). Savings appear as distinct categories in the peek tagline and dashboard and are
never blended into routing savings.

## 8. Non-negotiables

- No routing logic, fingerprint tables or effort-level code is modified.
- Every layer has a kill switch.
- Privacy constraints on the pattern cache are absolute in v1.
- No layer may raise p95 latency by more than 200 ms on the critical path.
- All savings are attributed separately.
