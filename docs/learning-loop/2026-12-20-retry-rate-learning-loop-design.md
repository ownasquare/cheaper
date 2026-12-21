# Retry-rate learning loop: design (2026-12-20)

Status: **design only, no code**. Companion to `fingerprints_openai.py` (PR #5). Replaces section 6 of
the earlier capability-router spec, whose draft was set aside (it assumed "success" and "retry" are
observable at the gateway; they are not).

## 1. Recommendation in five lines

1. Build **record-only instrumentation first**, default off, writing hashes and counts, never text.
2. Define the outcome as **first-attempt acceptance**, labelled only from evidence the next request
   carries. Silence is *censored* (excluded), never counted as success.
3. Run a **randomized downward holdout** (cheaper-or-equal only, inside the caller's ceiling) so the
   data can say what a downgrade *causes* instead of what it merely correlates with.
4. Let the loop do exactly one thing: **raise the quality floor** for a task signature. It never
   spends above the caller's requested model and never writes an effort.
5. **Nothing influences routing until a pre-registered validation gate passes** (section 8). The gate
   cannot be evaluated on any data that exists today.

## 2. What the gateway can and cannot see

| Question | Observable? | How / why not |
|---|---|---|
| Which model and tier served a call | yes | its own decision, already in `metrics.db` |
| HTTP status, token usage, latency | yes | already recorded |
| Which human turn a call belongs to | **yes, from the request body** | the Messages API is stateless: every request carries the whole history, so `routable_text` already finds the latest human turn; its index is the count of non-echo user messages |
| Which conversation | yes, as a hash | `sha256(first human message)`; no session header is relied on |
| Whether a later turn re-asked the same thing | **yes, at the next request** | the next body contains this turn *and* the new one |
| Whether a tool call errored | yes, at the next hop | `tool_result` blocks can carry `is_error` |
| Whether the user was satisfied | **no** | no signal exists; only indirect evidence |
| Whether the user would have accepted a cheaper model | **no** | the counterfactual is never observed without an experiment (section 6) |

The gateway therefore labels turn *N* when request *N+1* arrives. A turn with no later request has no
label.

## 3. What the existing data can and cannot support (measured today)

Aggregate counts only, on this machine, from `~/.cheaper/metrics.db` and `~/.cheaper/events/*.jsonl`.
Private data, so these are **not reproducible by anyone else**; they are recorded as the reason for
the phasing, not as evidence about users in general.

| Observation | Value | Consequence |
|---|---|---|
| Gateway `metrics.db` | 94 rows; 60 from a test client, all HTTP 200, no session ids | it is test traffic: **no real routed traffic to validate on** |
| Event store (transcript ingest) | 645,014 rows, 782 sessions, 53% subagent rows | large, but pre-routing history |
| HTTP status across all 645,014 rows | 100% 200 | status has **zero variance**, so it cannot label anything |
| Sessions where the requested model changed | 0 of 763 multi-call sessions | "user switches model after a downgrade" has **no volume** |
| Rows where served tier differs from requested | 0% | there is **no counterfactual** in this corpus |
| Calls per session | median 38, p90 690, max 97,834 | hops dwarf turns; a hop is not a turn |

The event rows carry no turn id, text hash or outcome field, so re-asks cannot be recovered from them
either. Conclusion: **every proxy below is unvalidated.** Phase A exists to create the data.

## 4. The outcome label

Unit: one **human turn** (all hops of a tool loop belong to it). Recorded when the turn's first hop
is routed: `(conv_hash, turn_idx, signature, family, served_model, tier, caller_effort, ts)`.

Label, assigned when the next human turn arrives (or never):

* `reasked` (failure evidence): the new human turn is a near-duplicate of the previous one (shingled
  similarity at or above a threshold), **or** the turn's own loop ended in an errored `tool_result`
  followed by the same request restated, **or** the upstream returned a non-2xx for the turn.
* `moved_on` (weak success evidence): the next human turn is dissimilar to the previous one and does
  not open with a correction cue.
* `censored`: no next turn within the window, or any ambiguous case. **Excluded from every rate.**

Estimand: `P(reasked | a later turn exists)` per `(signature, tier)`. It is a *re-ask rate*, not an
accuracy. Known biases, all of which the validation gate must quantify rather than assume away: users
re-ask for reasons unrelated to the model; users give up instead of re-asking (a failure labelled
`moved_on`); a follow-up that builds on the answer looks like a topic shift.

## 5. What is stored

SQLite at `~/.cheaper/learning.db` (path override by env, mode 0600, opened lazily, never at import,
a write failure never breaks a request, default off so the default install creates no file).

Per turn: hashes, integers and enums only. **No prompt text, no assistant text.** The similarity
sketch (a fixed-size MinHash of word shingles) is a derivative of user content and is treated as
sensitive for that reason: same file mode as `metrics.db`, never exported, 30-day retention, and an
explicit `cheaper learning purge`. A sketch reveals overlap between turns, not content.

## 6. Exploration: the only way to learn a counterfactual

A router that always picks the cheapest tier never observes what the dearer tier would have done, and
the data then confirms its own choice. So, for requests where the ceiling already *permits* a
downgrade, a small fraction (default 5%, operator-set) is assigned at random between the heuristic
tier and **one tier cheaper**. Both arms are at or below what the caller asked for, so this stays
inside the existing consent rule (`allow_upgrade_above_requested = False`). The assignment probability
is stored with every turn so estimates are inverse-propensity weighted. There is deliberately **no
upward arm**: learning what a dearer tier does would spend the caller's money without their consent.

## 7. The decision rule and why the old threshold is wrong

The earlier draft bumped a tier when the retry rate exceeded a flat 0.25. On tokens alone that is far
too eager. With catalog prices (basket of 1M in + 1M out: haiku $6, sonnet $12, opus $30) and the
simple model that a failed attempt costs one more full run (expected attempts `1/(1-f)`), moving up a
tier pays for itself in tokens only when the cheaper tier's failure rate exceeds:

| Move | Price ratio | Break-even failure rate (`f_high` = 0 / 0.05 / 0.10) |
|---|---|---|
| haiku → sonnet | 2.0 | 50% / 52.5% / 55% |
| sonnet → opus | 2.5 | 60% / 62% / 64% |
| haiku → opus | 5.0 | 80% / 81% / 82% |

(The model is an assumption: prompt caching can make a retry cheaper; a long loop can make it dearer.)
So 25% cannot be justified by dollars. What justifies raising a floor at a lower rate is the cost the
catalog cannot price: **the user's time and trust**. That is a single policy number,
`attention_cost` (the dollar-equivalent of one re-ask), and it is the owner's to set, not something the
data can supply. The rule is then: serve the tier minimizing
`price_t / (1 - f_t) + attention_cost * f_t / (1 - f_t)`, where `f_t` is the **lower credible bound** of
the difference between arms, never a point estimate, and the result may only **raise the floor** for
that signature, capped by the caller's requested model. With `attention_cost = 0` the loop almost never
changes anything, which is the honest reading of the table.

## 8. Sample sizes and the validation gate

Five samples (the old draft's minimum) says almost nothing: 1 failure in 5 is a 95% interval of
[0.04, 0.62]; 6 in 30 is [0.10, 0.37]; 30 in 150 is [0.14, 0.27]. Minimum per `(signature, tier)` before
a cell may influence anything: **30 labelled turns**, and a difference only counts when its credible
interval excludes zero. Signature cardinality must start coarse (output type x cross-file, about 12
cells) or no cell fills; at 30 turns x 3 tiers x 12 cells that is 1,080 labelled turns, not the
tens of thousands a 360-cell signature would need.

**Validation gate (pre-registered, evaluated in phase B, before any influence):**
1. label coverage: at least 50% of turns end up `reasked` or `moved_on` (not censored);
2. hand-label check: the owner labels 100 randomly drawn turns (re-ask / accepted / unsure) from their
   own sessions and the proxy agrees on at least 85% of the non-"unsure" ones;
3. holdout effect: in the randomized arm, the re-ask rate of the cheaper arm exceeds the heuristic arm
   for at least one signature with a credible interval excluding zero (otherwise there is nothing for a
   floor to correct);
4. the loop's would-be floor changes are replayed offline and priced with `attention_cost`; a rise in
   spend with no measured re-ask reduction fails the gate.

If any item fails the loop stays record-only. That is a legitimate outcome, not a bug.

## 9. Effort and the OpenAI axis

The loop's arm is `(family, served_model, tier)`. **Effort is observation-only**: the gateway never
writes an effort today (`fingerprints_openai.adapt_effort` rewrites only a documented rejection, and is
not wired), so the loop cannot say what an effort *causes*. Caller effort is recorded as a covariate.
Learning an effort recommendation needs an explicit, opt-in injection arm with its own consent and its
own holdout; that is a separate decision.

## 10. Rollout

| Phase | Ships | Influences routing? | Exit |
|---|---|---|---|
| A | `learning_store.py`, record turns, label on next request, `ROUTER_LEARNING=record` | no | N weeks of real traffic |
| B | offline report + the section 8 gate, including the owner's 100 hand labels | no | gate passes or loop stays here |
| C | randomized downward holdout (`ROUTER_LEARNING_HOLDOUT`) | only the 5% arm, downward | holdout effect measured |
| D | floor raise from credible bounds (`ROUTER_LEARNING_FLOOR`) | yes, floor only, capped | kill switch + automatic fallback to the heuristic when a cell's evidence ages out (30 days) |

Each flag is off by default; the default install is byte-for-byte unchanged. Phase A needs one
decision the code cannot make: it adds a request-path write.

## 11. Failure modes to design against

* **Self-confirming data** (only ever observing the arm you chose): section 6.
* **Retry-by-design loops** (an agent retries on its own): labelled from the turn boundary, not the
  hop, so a tool loop's internal retries are not re-asks.
* **Feedback through the signature**: the classifier that builds the signature is the regex cascade
  `router.py` documents as a coin flip; a poor signature dilutes every cell. Mitigation: the gate's
  item 3 will show no effect if the signature carries no information.
* **Cardinality blow-up and cold start**: coarse signatures; a cell with fewer than 30 turns is
  ignored, not extrapolated.
* **Cross-vendor leakage**: cells are keyed by family; the vendor guard still applies upstream of
  any floor.
* **Stale evidence**: 30-day window; a model refresh (new id) starts a new cell.

## 12. Decisions needed from the owner

1. `attention_cost`: how many dollars is one re-ask worth? (Zero makes the loop nearly inert.)
2. Approve phase A's request-path write (hash-only, default off), and the 30-day sketch retention.
3. Approve the 5% randomized *downward* holdout, or set a different fraction, or forbid it (then the
   loop can only describe, never correct).
