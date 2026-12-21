# Six unique token-saving layers, batch C: the owner's spec

Source: the owner's request in chat, 2026-12-21 (board time; chat time 2026-12-20 PT). Kept here so every
sub-thread reads the same text. Survey findings, collision rules and per-layer premise checks are in
`docs/infra-savings/2026-12-21-layers-c-survey.md`. Read both before writing code.

Batch naming: batch A is `2026-12-20-net-new-layers-*` (rewrite, tool subset, importance prune, model race,
pattern cache, quota scheduler). Batch B is `2026-12-21-unique-layers-*` (resize, constrain, validate, elide,
allocate, cluster). This is batch C. The owner's own title for it is "Six Unique Token-Saving Layers", which
collides with batch B's file name, hence the letter.

## 0. Scope and non-overlap

This spec defines six infrastructure techniques that have not been specified before. It does not modify
routing decisions, fingerprint tables, effort-level selection, or any previously specified layer (response
cache, semantic cache, retrieval, indexing, compression, tool dedup, early termination, batching, trimming,
speculative prefetch, output budgeting, delta context, model cascade, system-prompt hoisting, token-aware
decomposition, local query rewriting, dynamic tool subsetting, importance-weighted pruning, multi-model
racing, cross-session pattern cache, quota-aware scheduling, structured-output forcing, external memory,
provider packing, incremental tool results, template selection, semantic tool-result reuse, mid-stream
capping, intra-session tool sharing, skeleton reuse, non-LLM compression, request collapsing,
success-rate-driven preference, marginal-cost resizing, constrained decoding, cheap-model validation,
predictive tool elision, session budget allocation, or cheap-signal clustering).

Interactions with existing layers are noted but ownership of those layers remains unchanged. All six layers
are additive and ship with a per-request or per-session kill switch.

Repo: `ownasquare/cheaper`. Branch: `dev`. Primary home: `cli/assets/gateway/app/`. CLI-side helpers under
`cli/src/peek/` where local evaluation or pruning is required.

Step zero: read the current code-inclusion, tool-execution, multi-agent, conversation-history, and
agent-loop paths. Confirm insertion points. Flag any layer that needs new infrastructure as phase-two.

## 1. Local symbolic partial evaluation of code before inclusion (`partial_eval.py`)

### 1.1 Problem

Large code blocks are sent in full even when portions can be simplified or proven constant by a lightweight
local evaluator. The model then spends tokens re-deriving what is already known.

### 1.2 Design

A `partial_eval.py` module runs a small symbolic or constant-folding pass on code blocks before they enter
the model context. Expressions that evaluate to constants, dead branches, and redundant assignments are
replaced with their results. Only the residual code is sent. The original block remains available in the
local cache if the model requests it.

### 1.3 Guardrails

Partial evaluation is skipped for code marked as needing full fidelity or for blocks under 500 tokens. A
unit test asserts that a constant expression is folded and that a non-constant expression is preserved. All
evaluation events are logged with tokens saved.

## 2. Adaptive tool-call depth limiting based on task progress (`depth_limit.py`)

### 2.1 Problem

Agent loops continue issuing tool calls even after the task is nearly complete, producing low-value late
calls that still consume tokens.

### 2.2 Design

A `depth_limit.py` module tracks task progress (via completion signals, open-item count, or recent
tool-result novelty). As progress increases, it lowers the maximum allowed tool-call depth for the remainder
of the turn or session. The limit is advisory to the existing tool-execution path and can be overridden by
an explicit user or router flag.

### 2.3 Guardrails

The limit never drops below a minimum viable depth for the task class. All limit changes are logged. A test
verifies that a near-complete task rejects a low-value additional tool call.

## 3. Cross-session shared prefix forking for multi-agent (`prefix_fork.py`)

### 3.1 Problem

Multi-agent setups duplicate large shared prefixes (system prompt, common tools, shared context) for every
agent instance, multiplying input tokens.

### 3.2 Design

A `prefix_fork.py` module identifies a shared prefix across agent instances in the same workspace or
session. The prefix is cached once and forked by reference to each agent. Only agent-specific deltas are
sent in full. For providers that support prompt caching, the fork reuses the same cache key.

### 3.3 Guardrails

Forking is only enabled when the prefix is byte-identical across agents. A fallback full send exists. All
fork decisions are logged with tokens saved per agent.

## 4. Automatic unused conversation branch pruning (`branch_prune.py`)

### 4.1 Problem

Conversation histories accumulate branches that were explored (alternative approaches, abandoned
sub-tasks) but never referenced again. Those branches continue to be re-sent.

### 4.2 Design

A `branch_prune.py` module detects conversation branches that have not been referenced in the last N turns
and that contain no open decisions or keep-set items. Such branches are pruned or replaced with a one-line
summary. The full branch remains available in the local transcript store.

### 4.3 Guardrails

Branches containing user directives, error messages, or open items are protected. All pruning events are
logged. A test asserts that an abandoned branch is removed while a still-referenced branch is kept.

## 5. Local grammar-constrained short answers for common queries (`short_answer.py`)

### 5.1 Problem

High-frequency query classes (status checks, simple lookups, yes/no confirmations) still receive full
free-text answers that contain unnecessary tokens.

### 5.2 Design

A `short_answer.py` module maintains a set of common query classes and their corresponding ultra-short
grammars (e.g., a single token, a short JSON object, or a fixed template). When a request matches a class
with high confidence, the model is constrained to the short grammar. The constraint is applied locally or
via provider stop sequences.

### 5.3 Guardrails

Short-answer mode is only enabled for classes with a proven high success rate under constraint. A fallback
to normal generation exists. All constraint events are logged with tokens saved.

## 6. Cost-based early exit for multi-step agent loops (`early_exit.py`)

### 6.1 Problem

Multi-step agent loops continue even when the expected value of the next step is lower than its token
cost, producing diminishing returns.

### 6.2 Design

An `early_exit.py` module tracks the marginal value of each step (via novelty of tool results, reduction in
open items, or explicit progress signals) against the actual token cost of the step. When the expected value
of the next step falls below its estimated cost for two consecutive steps, the loop is exited early and the
current best result is returned.

### 6.3 Guardrails

Early exit is skipped for loops marked as requiring full completion. Two consecutive low-value steps are
required. All exit events are logged with tokens saved. A test verifies that a diminishing-returns loop
exits while a still-productive loop continues.

## 7. Sequencing and measurement

Partial evaluation and adaptive tool-depth limiting ship first: both are local and immediately measurable.
Branch pruning and grammar-constrained short answers follow. Shared prefix forking and cost-based early exit
are phase two because they require more careful multi-agent and loop-state handling.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and
dashboard. No layer's savings are blended into routing savings.

## 8. Non-negotiables

No routing logic, fingerprint tables, or effort-level code is modified. Every layer has a kill switch. No
layer may increase p95 latency by more than 200 ms on the critical path. All savings are attributed
separately. Local-only constraints on evaluation and pruning are absolute in v1.
