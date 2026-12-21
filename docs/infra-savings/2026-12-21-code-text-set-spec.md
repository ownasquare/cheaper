# Six unique token-saving layers, code-and-text set: the owner's spec

Source: the owner's request in chat, 2026-12-21, kept here so every sub-thread reads the same text.
Survey, collision rules and per-layer premise checks are in
`docs/infra-savings/2026-12-21-code-text-set-survey.md`. Read both before writing code. This is a
different set from `2026-12-20-net-new-layers-spec.md`, `2026-12-21-unique-layers-spec.md` and
`2026-12-21-ast-diff-set-spec.md`; their layers are named in section 0 as already specified.

## 0. Scope and non-overlap

Six infrastructure techniques that have not been specified before. They do not modify routing
decisions, fingerprint tables, effort-level selection, or any previously specified layer (response
cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching,
trimming, speculative prefetch, output budgeting, delta context, model cascade, system-prompt
hoisting, token-aware decomposition, local query rewriting, dynamic tool subsetting,
importance-weighted pruning, multi-model racing, cross-session pattern cache, quota-aware
scheduling, structured-output forcing, external memory, provider packing, incremental tool results,
template selection, semantic tool-result reuse, mid-stream capping, intra-session tool sharing,
skeleton reuse, non-LLM compression, request collapsing, success-rate-driven preference,
marginal-cost resizing, constrained decoding, cheap-model validation, predictive tool elision,
session budget allocation, cheap-signal clustering, partial evaluation, adaptive tool-depth
limiting, shared prefix forking, unused branch pruning, grammar-constrained short answers,
cost-based early exit, AST diff minimization, relevance decay, multi-provider probe, dead-code
stripping, common-substring hoisting, or predictive tool pre-injection).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six
layers are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: `cli/assets/gateway/app/`. CLI-side helpers
under `cli/src/peek/` where local inference, compression, or generation is required.

Step zero: read the current code-inclusion, context-assembly, variable-tracking, provider-request,
test-related, and parallelism paths. Confirm insertion points. Flag any layer that needs new
infrastructure as phase-two.

## 1. Local type inference to reduce explicit annotations (`type_strip.py`)

Problem: code blocks frequently contain explicit type annotations that a local type checker can
already infer. Those annotations add tokens without giving the model new information.

Design: a lightweight local type-inference pass (an existing type checker or a simple heuristic) runs
on code blocks before inclusion. Annotations that are fully inferred and not required for
disambiguation are stripped. The original annotated code remains available in the local cache.

Guardrails: skipped for code marked as needing full annotations or for blocks under 200 tokens. A unit
test asserts that a fully inferred annotation is removed and a necessary annotation is preserved. All
stripping events are logged with tokens saved.

## 2. Automatic docstring and comment compression (`docstring_compress.py`)

Problem: docstrings and comments are sent in full even when many of them are non-critical for the
model's current task.

Design: identify docstrings and comments. Non-critical ones (not marked essential and not recently
referenced) are compressed to a one-line summary or dropped. Critical docstrings are preserved in
full. Compression uses extractive methods only.

Guardrails: docstrings containing user directives, API contracts, or error-handling notes are
protected. All compression events are logged. A test verifies that a non-critical comment is
compressed while an essential docstring is kept.

## 3. Cross-turn unchanged variable state tracking and elision (`var_elision.py`)

Problem: variable state that has not changed since the previous turn is re-sent in full on every
subsequent turn.

Design: track the state of variables mentioned in the session. When a variable's value or structure
has not changed, replace it in the next context with a short "unchanged" marker plus a reference to
the last full inclusion. The full state remains available in the local cache.

Guardrails: skipped for variables marked volatile or for the first occurrence in a session. A unit
test asserts that an unchanged variable is elided and a changed variable is sent in full. All elision
events are logged with tokens saved.

## 4. Provider-specific tokenizer-aware text normalization (`tokenizer_norm.py`)

Problem: different providers' tokenizers produce different token counts for the same text depending on
whitespace, punctuation, and formatting. A layout that is efficient for one tokenizer can be wasteful
for another.

Design: lightweight normalization rules per vendor family (whitespace collapsing, punctuation
spacing, line-break preferences) that are known to reduce token count for that provider's tokenizer,
applied to non-semantic portions of the prompt before the request is sent. Normalization never
changes meaning.

Guardrails: skipped for code blocks or any content marked as needing exact formatting. All
normalization decisions are logged with before and after token counts. A test verifies that semantic
content is unchanged.

## 5. Local symbolic test-case generation (`local_test_gen.py`)

Problem: models are frequently asked to generate simple test cases or assertions that can be produced
by local symbolic or template-based methods.

Design: detect requests for basic test generation (equality checks, boundary values, simple property
tests). When the request matches a supported pattern, generate the tests locally and inject them,
avoiding a model call. Complex or open-ended test requests still go to the model.

Guardrails: enabled only for a whitelist of simple patterns. A fallback to the model exists. All local
generations are logged with tokens saved. A unit test asserts that a simple equality test is
generated locally.

## 6. Adaptive parallelism throttling by remaining session budget (`parallelism_throttle.py`)

Problem: parallel model or tool calls continue at full width even when the session's remaining token
budget is low, risking budget exhaustion on low-priority parallel work.

Design: monitor the remaining session token budget. As it decreases, reduce the maximum number of
concurrent model or tool calls. The throttle is advisory to the existing parallelism controls and can
be overridden.

Guardrails: never drops below a minimum concurrency of one. All throttle changes are logged. A test
verifies that low remaining budget reduces concurrency while high budget leaves it unchanged.

## 7. Sequencing and measurement

Type-inference stripping and docstring compression ship first: both are local and immediately
measurable. Unchanged-variable elision and tokenizer-aware normalization follow. Local test
generation and adaptive parallelism throttling are phase two because they need more careful pattern
matching and budget integration.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and
dashboard. No layer's savings are blended into routing savings.

## 8. Non-negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch.
No layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed
separately. Local-only constraints on inference, compression, and generation are absolute in v1.
