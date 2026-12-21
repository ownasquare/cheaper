# Six unique token-saving layers, ljust set: spec

The owner's spec of 2026-12-21, dispatched as six sub-threads, one layer each. Sections 0 to 8 are the owner's text, lightly
formatted. Section 0's list of about 230 previously specified layers is not copied (every earlier spec of this series repeats it,
for example `2026-12-21-concat-set-spec.md`). Section 9 is the dispatcher's overlap map. Lane rules, which override older ones
where they differ: `2026-12-21-ljust-set-lane-rules.md`.

## 0. Scope and non-overlap

Six infrastructure techniques that have not been specified before. They do not modify routing decisions, fingerprint tables,
effort-level selection, or any previously specified layer. Interactions with existing layers are noted, but ownership of those
layers stays unchanged. All six are additive and ship with a per-request or per-session kill switch.

Repo: ownasquare/cheaper. Branch: dev. Primary home: `cli/assets/gateway/app/`. CLI-side helpers under `cli/src/peek/` where
local transformation is required.

Step zero: read the current string-ljust, classmethod, top-p control, set-clear, tool-argument-default and lambda-to-def paths.
Confirm insertion points. Flag any layer that needs new infrastructure as phase two.

## 1. Local repeated string-ljust collapsing

- **1.1 Problem.** A sequence of ljust calls on the same string is sent in full even though the result can be expressed more
  compactly.
- **1.2 Design.** An `ljust_collapse.py` module detects chains of ljust calls. The chain is rewritten as a single ljusted literal
  when all arguments are pure. The original chain remains in the local cache.
- **1.3 Guardrails.** Collapsing is skipped for chains shorter than three ljusts or for content marked as needing the original
  form. A unit test asserts that an ljust chain is collapsed and a short chain is left intact. All collapses are logged with
  tokens saved.

## 2. Session-level common classmethod extraction

- **2.1 Problem.** The same classmethod definition is repeated across multiple classes. Each full copy is sent.
- **2.2 Design.** A `classmethod_extract.py` module identifies classmethod patterns that appear more than twice. The method is
  extracted into a session-level reference. Later occurrences use a short application of the shared method. The original methods
  remain in the local cache.
- **2.3 Guardrails.** Extraction is only applied after the same pattern has appeared at least three times. A unit test asserts
  that a repeated classmethod is shortened and a unique method is sent in full. All extractions are logged with tokens saved.

## 3. Adaptive top-p reduction by session length

- **3.1 Problem.** As a session lengthens beyond an initial threshold, the model continues to use a top-p that is higher than
  necessary for later, more constrained turns.
- **3.2 Design.** A `length_topp.py` module tracks session turn count. After a second configurable threshold the top-p value is
  reduced by an additional step on each subsequent turn (default step: 0.02). The reduction is capped. The original top-p
  remains available for retry.
- **3.3 Guardrails.** Top-p is never lowered below 0.5. A unit test asserts that a very long session receives a further reduced
  top-p and a moderately long session does not. All reductions are logged.

## 4. Local repeated set-clear collapsing

- **4.1 Problem.** A sequence of clear operations on the same set is sent in full even though the final set can be constructed
  more compactly.
- **4.2 Design.** A `set_clear_collapse.py` module detects a sequence of clear calls on the same set. The sequence is rewritten
  as a single set construction when the subsequent additions are pure. The original sequence remains in the local cache.
- **4.3 Guardrails.** Collapsing is skipped for sequences shorter than three clears or for sets marked as needing incremental
  modification. A unit test asserts that a clear sequence is collapsed and a short sequence is left intact. All collapses are
  logged with tokens saved.

## 5. Predictive tool-argument default elision

- **5.1 Problem.** Tool arguments that have matched their default value on all recent calls of the same tool continue to be
  sent, consuming tokens that could be saved by omitting them.
- **5.2 Design.** A `default_elide.py` module tracks, per tool and per session, which arguments have matched their default on
  recent calls. Arguments that have always matched their default are omitted from the next call. The full argument list remains
  available for retry.
- **5.3 Guardrails.** Elision is never applied to required arguments or to arguments the user has explicitly requested. A unit
  test asserts that a consistently default argument is omitted and a non-default argument is kept. All elisions are logged.

## 6. Local lambda-to-def simplification for repeated lambdas

- **6.1 Problem.** The same simple lambda is written out in full many times. Each full copy is sent.
- **6.2 Design.** A `lambda_to_def.py` module identifies simple lambdas that appear more than twice. The lambda is converted into
  a short named function that is sent once. Later occurrences use a short call to the named function. The original lambdas
  remain in the local cache.
- **6.3 Guardrails.** Simplification is only applied after the same lambda has appeared at least three times. A unit test asserts
  that a repeated lambda is converted and a unique lambda is left intact. All simplifications are logged with tokens saved.

## 7. Sequencing and measurement

String-ljust collapsing, set-clear collapsing and lambda-to-def simplification ship first: all three are local and immediately
measurable. Classmethod extraction and length-based top-p reduction follow. Predictive tool-argument default elision is phase two
because it requires default-matching tracking across turns.

Every layer logs tokens avoided and dollars avoided as distinct categories in the peek tagline and dashboard. No layer's savings
are blended into routing savings.

## 8. Non-negotiables

No routing logic, fingerprint tables or effort-level code is modified. Every layer has a kill switch. No layer may increase p95
latency by more than 200 ms on the critical path. All savings are attributed separately. Local-only constraints on collapsing and
simplification are absolute in v1.

## 9. Dispatcher's overlap map (observed at `origin/dev` `f6284ff`, 2026-12-21)

How I looked: `git grep -l -i -F` over `docs/infra-savings` on `origin/dev` (control: `env_collapse` matched 6 files), the
`origin` branch names, and the titles and branch names of the 92 PRs `gh pr list --state all` returned. A search, not an
enumeration of every thread. Earlier lanes also found that "the original remains in the local cache" has no wire path (the model
cannot ask a proxy for anything; `2026-12-21-setnorm-set-env-collapse.md` section 2): check that claim for your layer.

| Layer | Nearest neighbour seen | What was seen | Step-zero question |
|---|---|---|---|
| 1 `ljust_collapse` | the owner's "center collapsing", "strip collapsing" | `ljust` matches no doc, module, branch or PR title | does real code chain `.ljust` on one string three times as one pure expression? |
| 2 `classmethod_extract` | merged PR #43 `method_extract` (`2026-12-21-split-set-method-extract.md`) | `classmethod` matches no doc by name; "class-method" is in the split-set docs | is this what `method_extract` already measured? If so, a boundary doc and no second library |
| 3 `length_topp` | open PR #66 `wt/topp-adapt` (multi-line batch, layer 3); `temp_adapt.py` | `temp_adapt.py` lines 13 and 124-125: `temperature` with `top_p` is a 400, and it refuses when `top_p` is present | which providers accept `top_p` alone, what the request already carries, how a length step differs from `topp_adapt` |
| 4 `set_clear_collapse` | landed `set_norm`; the owner's "clear collapsing", "dict-clear collapsing" | no doc, module or PR names set clear | does real code call `.clear()` on one set three times in one function with pure additions between? |
| 5 `default_elide` | open PR #56 `arg_elide` (dict-norm batch, layer 5, phase two); `2026-12-21-dict-norm-set-*.md` | the same topic: arguments dropped from tool calls | what can the gateway elide on the wire, given a model writes its own tool-call arguments; how does this differ from `arg_elide` |
| 6 `lambda_to_def` | the owner's "lambda simplification" | `lambda_to` matches nothing; "lambda simplification" is in every earlier spec's section 0 list but names no module | does real code repeat one simple lambda three times, and is the def shorter than the copies |

Waves: 1 = layers 1, 4, 6; 2 = layers 2, 3; phase two = layer 5 (step-zero doc, boundary doc and a shadow-only library, no wiring).
