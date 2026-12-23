# Complexity Rubric

Calibration for whoever is classifying — the orchestrator in-loop, the
`router-triage` agent, or the gateway's cascade. The core question is never "does
this look impressive" — it's **"what is the cheapest model that returns a correct
and complete answer?"** Length, formality, and jargon are not difficulty. A
three-paragraph request to reformat a list is Tier 1. A one-line request to prove
a lemma is Tier 3.

## The one principle: volume is not difficulty — COUPLING is

This rubric used to assert "Volume ≠ difficulty" in its tie-breakers while listing
"long, dense context that must be synthesized" as a Tier 3 signal. Both are right;
stated that way they contradict each other, and a classifier told both will follow
whichever it read last. The distinction that dissolves it:

- **Decoupled volume stays cheap.** If the input decomposes into independent,
  identical operations — reformat each line, extract a field from each record,
  rename a symbol in each file — then doubling the length doubles the work and
  changes nothing about the *judgement* required. No amount of it escalates. This
  is also the shape that fans out well to parallel cheap workers.
- **Coupled volume escalates.** If the parts constrain each other — the answer must
  stay consistent with material spread across the whole, an omission anywhere
  corrupts the result, a fact on page 1 changes what page 9 means — then length is
  a genuine multiplier on the chance of dropping or contradicting something, and
  that is what the top tier is better at.

So the Tier 3 signal is not "long". It is **"long AND jointly constrained."** Ask
"could I split this across ten workers who never talk to each other, and staple the
results together?" If yes, it is Tier 1 work however long it is. If no, size for
the coupling.

The same test settles the other surface features: **the presence of code is not
difficulty either.** "Fix this typo" with a code fence around it is Tier 1; "find
the race in this" without one is Tier 3. Classify the task, not the formatting.

## Tier 1 — Haiku (triage tier answers directly)

The cheap model should just answer. Signals:

- Factual lookup or recall with a short, unambiguous answer.
- Mechanical text work: rephrasing, summarizing short text, formatting, tone edits,
  extracting fields, simple find/replace.
- Simple, single-file code: a small function, a regex, a shell one-liner, an obvious
  syntax fix, boilerplate.
- Definitions, explanations of common concepts, straightforward how-to steps.
- Classification/routing decisions that follow a clear rule.

Worked examples:
- "What's the capital of Australia?" → HANDLED.
- "Rewrite this sentence to sound more formal: ..." → HANDLED.
- "Write a Python function that returns the nth Fibonacci number." → HANDLED.
- "Turn these bullet points into a short paragraph." → HANDLED.

## Tier 2 — Sonnet (escalate tier=sonnet)

Real reasoning or engineering, but well-scoped with a clear target. Signals:

- Ordinary coding across a few files, a normal feature, a standard refactor.
- Multi-step analysis where the steps are clear and the domain is familiar.
- Drafting substantial writing that needs structure and coherence but not deep
  originality.
- Data analysis with a defined method.
- Explaining a moderately complex system where accuracy matters but the material
  isn't subtle.

Worked examples:
- "Add pagination to this REST endpoint and update the tests." → ESCALATE sonnet.
- "Summarize these 6 meeting notes into themes with action items." → ESCALATE sonnet.
- "Walk through why this SQL query is slow and suggest indexes." → ESCALATE sonnet.

## Tier 3 — Opus (escalate tier=opus)

Hard, subtle, ambiguous, or high-stakes. A wrong answer is costly and correctness
is hard to verify. Signals:

- Tricky debugging: race conditions, heisenbugs, subtle state, security flaws.
- Multi-step math/logic/proofs where one slip invalidates the result.
- Ambiguous or underspecified requirements needing judgment and trade-off analysis.
- Novel design: architecture from scratch, open-ended strategy, hard trade-offs.
- High-stakes framing: legal, financial, medical, safety, irreversible actions.
- Long context that is **jointly constrained** — a synthesis where the parts must
  agree with each other and an omission anywhere corrupts the whole. (Long-but-
  decoupled material is Tier 1 no matter its size; see the coupling principle.)
- Anything the cheaper tiers tried and weren't confident about.

Worked examples:
- "Our service deadlocks under load maybe once a day — here are the logs and the
  thread code. Find it." → ESCALATE opus.
- "Design the sharding and consistency model for this multi-region datastore." →
  ESCALATE opus.
- "Is this contract clause enforceable and what are the risks?" → ESCALATE opus
  (and the answering tier should add the usual not-a-lawyer caveat).

## Tie-breakers

- **Low stakes + uncertain** → handle at the current tier; a small miss is cheap.
- **High stakes + uncertain** → escalate; the cost of being wrong dwarfs the tokens.
- **"Looks hard but is rote"** (long boilerplate, big but mechanical edit) → do NOT
  escalate on size alone. Volume is not difficulty; coupling is.
- **"Looks easy but is subtle"** (a one-line question hiding a deep problem) →
  escalate. Difficulty is not length, in either direction.

---

## Where this rubric and the shipped gateway DISAGREE

This file is the policy a *model* is told to apply. `cli/assets/gateway/app/router.py` is the regex cascade that
decides the same question for API traffic. Measured 2026-12-22 by running the shipped `decide()` over the ten
worked examples above; `cli/test/rubric_router_agreement.test.js` fails when the table goes stale.

| Caller model | Agrees with rubric | Routed BELOW rubric tier |
|---|---|---|
| Haiku-tier caller | 4/10 | 6/10 |
| Sonnet-tier caller | 7/10 | 3/10 |
| Opus-tier caller | 10/10 | 0/10 |

The whole gap is the requested-model ceiling. `RouterConfig.allow_upgrade_above_requested` is `False` by
default, so a request that matches an auto-escalate pattern is still capped at the caller's model: a Haiku
caller asking about a deadlock is answered by Haiku. That default costs nothing extra and is kept.

### Ordinary requests that must stay Tier 1

These once escalated on a single word or on size alone. `test_rubric_corpus_parity.py` checks the gateway
against each row, so keep the wording.

| Request | Tier |
|---|---|
| "Update the API contract doc for the new field." | 1 |
| "Explain the architecture of this file in two sentences." | 1 |
| "What does this cryptocurrency ticker symbol stand for?" | 1 |
| "Add a sanitizer flag to the build script." | 1 |
| "Where is the lock file for this package manager?" | 1 |
| "Diagnose why this unit test is flaky." | 1 |
| 6,250-char "reformat this list, one per line" | 1 |
| one-typo fix wrapped in a code fence | 1 |

### What the gateway must change

Nothing is required for an Opus caller. For cheaper callers, escalation above the requested model is opt-in
(`allow_upgrade_above_requested`), and any text that promises automatic escalation must say it is opt-in.
The older findings (size and code-fence escalation, false-positive category patterns) no longer reproduce:
each example from that list routed to Haiku when re-run on 2026-12-22.
