# Six unique token-saving layers, intern set: the owner's spec

Source: the owner's request in chat, 2026-12-21 (board time), kept here so every sub-thread reads the same text.
Survey findings, collision rules and per-layer premise checks are in
`docs/infra-savings/2026-12-21-intern-set-survey.md`. Read both before writing code.

Set naming: batch A is `2026-12-20-net-new-layers-*`, batch B `2026-12-21-unique-layers-*`, batch C
`2026-12-21-layers-c-*`, then `ast-diff-set-*`, `code-text-set-*`, `import-prune-set-*` and `dead-branch-set-*`.
This one is named after its first layer. Title in the owner's words: "Six Unique Token-Saving Layers: String
Internment, Reasoning-Effort Downgrade, Numeric Compression, Template Specialization, Control-Flow Flattening,
Prefetch Elision. Each one worked on their own sub-thread."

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
stripping, common-substring hoisting, predictive tool pre-injection, type-inference stripping, docstring
compression, unchanged-variable elision, tokenizer-aware normalization, local test generation, adaptive
parallelism throttling, import pruning, incremental diff context, stop-sequence optimization, constant folding,
result fingerprinting, adaptive context packing, dead-branch elimination, synonym compression, entity coreference,
comment stripping, pre-flight token estimation, incremental schema inference, loop unrolling, fragment caching,
adaptive temperature, whitespace normalization, boilerplate extraction, predictive model switch, constant
propagation, adaptive max-tokens, duplicate-line collapse, tool-result compression, predictive eviction, or
format-string simplification).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers are
additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: `cli/assets/gateway/app/`. CLI-side helpers under
`cli/src/peek/` where local transformation is required.

Step zero: read the current string-handling, effort-level control, numeric-literal, template, control-flow, and
prefetch paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local String Internment for Repeated Literals (`string_intern.py`)

### 1.1 Problem

The same string literal appears multiple times inside a single code or prompt block. Each copy is serialized and
sent.

### 1.2 Design

A `string_intern.py` module scans a block for identical string literals longer than a minimum length. The first
occurrence is left intact; later occurrences are replaced with a short intern reference that the local assembler
expands before the provider call. The original literals remain in the local cache.

### 1.3 Guardrails

Internment is skipped for strings shorter than 16 characters or for content marked as literal. A unit test asserts
that a repeated literal is interned and a unique literal is left full. All internments are logged with tokens saved.

## 2. Adaptive Reasoning-Effort Downgrade Based on Task Success History (`effort_downgrade.py`)

### 2.1 Problem

A task class that has already succeeded at a lower reasoning effort continues to be requested at a higher effort,
adding unnecessary tokens.

### 2.2 Design

An `effort_downgrade.py` module tracks, per task class and per session, the lowest effort level that produced a
successful result. On a subsequent request of the same class the effort is lowered to that level unless the user has
explicitly requested a higher effort. The original effort remains available for retry.

### 2.3 Guardrails

Downgrade is never applied to a task class that has a recorded failure at the lower effort. A unit test asserts that
a previously successful low-effort class is downgraded and a failed class is not. All downgrades are logged.

## 3. Local Numeric Literal Compression (`num_compress.py`)

### 3.1 Problem

Large integers and floats are written in full even when a shorter equivalent form (scientific notation, hex, or a
named constant) is equally clear and uses fewer tokens.

### 3.2 Design

A `num_compress.py` module identifies numeric literals above a size threshold. When a shorter equivalent form exists
that preserves the exact value, the shorter form is substituted. The original literal remains in the local cache.

### 3.3 Guardrails

Compression is skipped for numbers that appear in string contexts or for values marked as needing exact decimal
representation. A unit test asserts that a large integer is shortened and a small integer is left unchanged. All
compressions are logged with tokens saved.

## 4. Session-Level Instruction Template Specialization (`template_specialize.py`)

### 4.1 Problem

A general instruction template is re-sent with the same session-specific constants filled in on every turn. Both the
template and the constants are repeated.

### 4.2 Design

A `template_specialize.py` module detects an instruction template that has been filled with the same constants more
than once. After the first full expansion the template is replaced with a short reference to the already-specialized
form. The full specialized text remains in the local cache.

### 4.3 Guardrails

Specialization is only applied after the same filled template has appeared at least twice. A unit test asserts that a
repeated filled template is shortened and a new filling is sent in full. All specializations are logged with tokens
saved.

## 5. Local Control-Flow Flattening for Simple Conditionals (`cf_flatten.py`)

### 5.1 Problem

Simple if-else chains whose conditions are pure constants still include the branch syntax and both arms. The model
must re-evaluate a decision that is already known.

### 5.2 Design

A `cf_flatten.py` module identifies if-else constructs whose condition is a pure constant. The taken branch is kept
and the branch syntax plus the untaken arm are removed. The original construct remains in the local cache.

### 5.3 Guardrails

Flattening is skipped for conditions that are not pure constants or for blocks under 100 tokens. A unit test asserts
that a constant-true branch is kept and the false arm is removed. All flattenings are logged with tokens saved.

## 6. Predictive Tool-Result Prefetch Elision (`prefetch_elide.py`)

### 6.1 Problem

A tool result is prefetched because it might be useful, yet historical data from the same session shows the model has
not referenced that tool's output on the subsequent turn.

### 6.2 Design

A `prefetch_elide.py` module tracks, per tool and per session, whether the model actually used the previous
prefetch. When the recent usage rate falls below a threshold the next prefetch of that tool is skipped. The decision
is advisory to the existing prefetch logic.

### 6.3 Guardrails

Elision is never applied to a tool the user has explicitly requested to prefetch. A unit test asserts that a
low-usage tool is skipped and a high-usage tool is still prefetched. All elisions are logged.

## 7. Sequencing and Measurement

String internment, numeric compression, and control-flow flattening ship first: all three are local and immediately
measurable. Template specialization and reasoning-effort downgrade follow. Predictive prefetch elision is phase two
because it requires usage-rate tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No
layer's savings are blended into routing savings.

## 8. Non-Negotiables

No routing logic, fingerprint tables, or effort-level code is modified except for the advisory signal in layer 2.
Every layer has a kill switch. No layer may increase p95 latency by more than 200 ms on the critical path. All
savings are attributed separately. Local-only constraints on internment, compression, and flattening are absolute in
v1.
