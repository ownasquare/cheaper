# Layer 6 `cluster`: step zero (cheap-signal clustering for ultra-short prompt reuse)

Date: 2026-12-21. Branch `claude/reverent-kirch-fe4f02`, cut from `origin/dev` `eff7b99`. Phase two of
`docs/infra-savings/2026-12-21-unique-layers-spec.md`: this thread ends at a feasibility result and a
shadow-only measurement library. Nothing is wired, no `apply_more` stage exists, no template is stored.
The library, its tests and what it measured are in `2026-12-21-cluster.md`.

Labels: **observed** = read or run on this repo, source named. **inferred** = follows from observed facts
and was not checked directly. **unmeasured** = the data cannot answer it.

## 1. Bottom line

**No-go on the spec as written. Go on a text-free, shadow-only measurement, which this change ships and
does not wire.**

| Question | Result |
|---|---|
| Can the gateway extract, store and offer a one-line template? | **No.** Four of the spec's premises fail (section 3): a template is stored prompt text and the owner's question on that is open; the gateway has no way to ask a user to confirm; no label says which past interaction succeeded; and an unmemoised replacement costs more in cache misses than it saves for any prompt under about 12.5 skeleton lengths. |
| Is there reuse above chance in the real ledger? | **Not distinguishable from chance** on the only signals the ledger has (section 4). Both controls say so: 98.7% of calls carry a signature seen earlier in another session, but a permutation null predicts 99.1%, and the shifted-size control gives z = 1.3. Reported as reuse: 0 tokens, $0. |
| Is that "reuse does not exist"? | **No.** The ledger's signature has 836 distinct values over 137,749 calls, so every call recurs by construction. The result says these four signals cannot find reuse, not that none exists. |
| Best case, if every recurrence were real? | Treating every non-cached token as typed prompt text, which it is not: **16.7% of list-price spend saved on the turn, 71.4% of it given back by one cache miss a turn later, 4.8% of spend net.** An upper bound. |
| What ships | `cluster_reuse.py` (text-free signature, 0600 store, shadow observer whose request path never touches the disk, analysis against a chance control), 42 tests, 27 mutants all caught, two scripts, and an unwired `Feature` row. |
| What the owner decides | One question: may any string derived from prompt text be stored (section 5). |

## 2. What I read before writing code

All **observed**, on `origin/dev` `eff7b99` unless stated:

- The board (whole), the unique-layers spec and survey, the net-new survey sections 1 to 3 and 5,
  `2026-12-21-six-layer-feasibility.md` sections 5 to 10, and the step-one traffic measurement.
- `learning_store.py` (privacy design), `task_class.py`, `layer_kit.py`, `prefetch.py` (the observer shape),
  `features.py` (the registry and its pinned tests), `metrics.record_layer_event`, `cli/src/install.js`
  and the header of `cli/src/harnesses.js`.
- `scripts/traffic_analysis.py` (its reader, fold, `Call` and the shifted-size chance control).
- A real event row's keys, no values: `ctier`, `sub`, `served`, `harness`, `in`, `out`, `cr`, `c5`, `c1`,
  `cu`, `sess`, `ts`, `status` and a few more. **No task class, no tool name, no tool-call shape, no text.**
  Over the first 120,002 lines of the August and September segments: `ctier` opus 75,795 / haiku 27,390 /
  sonnet 16,817; `sub` true 81,261 / false 38,741.
- Sibling worktrees, checked with `git log origin/dev..HEAD` and `git status` on 2026-12-21:
  `layer-template-select` and `layer-patterns` have **0 commits and a clean tree**; `skeleton-reuse` has two
  untracked scripts about cache breakpoints, not prompt text; `layer-prune` has one untracked
  `prune_ceiling.py`. Nothing was reused: none of it is on `origin/dev`.

## 3. The spec's premises, one at a time

### Premise 1. "A one-line template extracted from the cluster": fails, it is stored text

A template is a string derived from prompt text. Survey rule 6 (net-new survey section 3, item 6) says
ledgers hold counts, hashes and sizes, never content. The owner's question "may it store prompts on disk" is
**still open** (**observed**): feasibility doc section 8 item 4, the board decision log (2026-12-21 row, "Not
yet answered") and the dispatcher row ("owner decision pending: whether layer 6 may keep prompt-derived
templates on disk"). `learning_store.py` already treats even a MinHash sketch of word shingles as
user-derived data (0600, 30 days, "not anonymous in the legal sense"). A template is more revealing than a
sketch: it is the text.

### Premise 2. "Offered to the user", "confirmed by the user": fails, the gateway cannot ask

The gateway answers one request. The step-one doc (section 5, citing `app.py:690-755` and
`cli/src/harnesses.js:16-19`; read there and **not re-read by me**) records that it sets the model,
re-serialises and forwards, while the harness assembles the context and resends the transcript. No handler
returns a question to the user. What a harness exposes for a confirm step is **unmeasured** (section 6).

### Premise 3. "Or by a high confidence score": fails, nothing to calibrate it against

A score needs a label that says which past request was "the same task". The learning loop has none
validated: its gate items 3 and 4 are reported `NOT_EVALUABLE_IN_PHASE_B`, and item 2 awaits 100 hand-labelled
turns (board, learning-loop row). Equal structure is not equal intent: two prompts of one class and length
are indistinguishable to this layer by design, and a test pins that
(`test_two_prompts_of_one_class_and_length_leave_identical_rows_so_nothing_is_derived_from_the_words`).

### Premise 4. "Past successful interactions": fails, no success signal exists

The ledger carries `status` (HTTP) and token counts. An HTTP 200 is not a successful interaction. The
retry-rate store records `sim_next` as a similarity and calls any threshold on it unvalidated.

### Premise 5. "A skeleton saves the prompt's tokens": fails unless the same substitution is repeated every later turn

The client resends its original history each call (step-one doc, observed there). A skeleton in turn t makes
the provider cache the skeleton. In turn t+1 the original N tokens are no longer in the cached prefix, so
they are written at the cache-write rate instead of read. Catalog rates, read with `pricing.rates_for` for
`claude-opus-5`, `claude-sonnet-5`, `claude-opus-4-8`, `claude-opus-4-5`, `claude-haiku-4-5` and
`claude-fable-5` (**observed**): write is 1.25x and read 0.1x the input rate for every one of them.

Replacing N tokens with a K-token skeleton, unmemoised, nets `x(N-K) - 1.15N` in input-rate units, where 1.15
is write minus read and x is the rate the replaced tokens would have cost on turn t (1.25 if they would have
been cache-written, 1.0 if billed fresh). With x = 1.25 it breaks even at N = 12.5 K (300 tokens for K = 24);
with x = 1.0 it never does. Memoising the replacement needs the stored template (premise 1). This is
**inferred**: observed rates plus a prefix-cache model I did not re-read in `cache_prefix.py`. Section 4 prices
the same trade on the real ledger: the cache miss gives back 71.4% of the saving.

### Premise 6. "Token overlap" as a cluster signal: not available without storing words

Overlap needs the tokens. The brief for this layer is a hash of structure, never of words, so the library
clusters on a task-class label, size and depth buckets, a tool-use bucket and a salted tool-set hash. That is
a few bits, so it cannot name a task.

### Premise 7. "Reuse applies to the traffic the gateway sees": mostly tool hops and sub-agents

Step-one doc (observed there): 50.06% of calls are sub-agent calls, the median session has 203 calls, and
99.4% of later calls read a cached prefix. A tool-result hop has no new human text to replace, so the library
skips it (`tool_hop`). The ledger cannot tell a human-typed turn from a hop, so its ceiling includes both.

## 4. The ledger measurement (`scripts/cluster_measure.py`)

Run 2026-12-21 through heavy-run on this machine, library at `fed228e` (the analysis code is identical at the
final commit). All **observed**.

**Population.** The store `~/.cheaper/events`: 645,014 log lines fold to 180,903 rows, of which **137,749**
are Claude Code calls with provider-reported usage and a 2xx status from 2026-08-01, in **264 sessions**.
That is exactly the step-one population (the script calls `traffic_analysis._build_calls`, so the two cannot
drift). Excluded and counted: 43,148 folded Codex rows (estimated usage) and 6 earlier rows.

**Signature.** The ledger has no task class, tool name or tool shape, so the only structure it can support is
(complexity tier, sub-agent flag, log2 bucket of non-cached input tokens, log2 bucket of output tokens). That
is coarser than the live library's five signals, which have never run on live traffic.

| What | Value |
|---|---|
| Distinct signatures | 836 |
| Calls per signature, median | 14 |
| Share of calls in the top signature, top 10 | 3.3%, 21.8% |
| Entropy | 7.43 bits (the most 836 values allow is 9.71) |
| Calls in signatures that span 3 or more sessions | 99.7% |
| Calls whose signature was seen earlier in another session | 135,962 (98.7%) |
| Permutation null, same marginals, no dependence (20 shuffles) | 136,495 expected, sd 22.8 |
| **Excess over the null** | **-533 calls (z = -23.4)** |
| Shifted-size control, offset 0 against offsets of 7 to 61 either side | 57,007 against a mean of 53,866 (sd 2,382): excess 3,141 = 5.5% of the matches, **z = 1.3** |
| Reported as reuse | **No. `tokens_avoided` 0, `dollars_avoided` 0** |

**Reading.**

1. Neither control separates the recurrence from chance, so nothing is reported as reuse. This is the
   step-one lesson applied: there, 99% of the cross-session exact repeats were coincidence.
2. **The instrument is too coarse to have had a chance.** With 836 cells over 137,749 calls every cell is
   populated by dozens of sessions, so a recurrence test cannot fail, and "98.7% recur" is a property of the
   signature and not of the traffic. The result does not show that reuse is absent. It shows these four
   signals cannot find it.
3. **The negative excess is a property of the null, not a finding.** The null shuffles each signal across
   all calls, which destroys the fact that one session's calls resemble each other and sit together in time.
   Real traffic is more session-local than that, so it recurs slightly less across sessions than independent
   draws would. A null that kept session structure would be a better instrument; it was not built.
4. The shifted-size control compares like with like and has z = 1.3. Step one found z = 1.7 on a different
   population with a different signature. Both are within noise.

**The ceiling, as shares of list-price spend** (the step-one report publishes shares and not absolute spend,
and this follows it). It is a ceiling twice over: it assumes every recurrence is real, and that every
non-cached token is typed prompt text.

| | Share |
|---|---|
| The pool: non-cached tokens (fresh input plus cache writes) | 1.8% of input tokens, **21.3% of spend** |
| Saved on the turn the skeleton is used, net of its 24 tokens | 16.7% of spend |
| Given back one turn later, when the client resends the original text and it is written again instead of read | **71.4% of that saving** |
| Net | **4.8% of spend** |

- The mean replaceable amount is about 5,760 tokens per flagged call (783,045,575 over 135,962). That is far
  more than anyone types, so most of the pool is tool results and generated text, which a skeleton cannot
  replace (**inferred**). The ledger cannot say how much is typed; the live library measures it.
- The result does not depend on the skeleton size: 784.7 million tokens at 12, 783.0 million at 24, 779.8
  million at 48 (a 0.6% spread).
- The cache-miss cost is priced at the 5-minute write rate, so the net is an upper bound; a 1-hour write is
  dearer.

**Limits.** The ledger is transcript-derived Claude Code traffic from August to November 2026, not gateway
traffic (the gateway's own ledger holds 94 rows). Codex is not in it. Tool hops are in it. Nothing here
measures what the live library's richer signature would show.

## 5. What the owner must decide before anything text-derived is stored

1. **The blocking question: may any string derived from prompt text be kept on disk** (a template, a hash of a
   prompt, a sketch, a shingle set)? It is the same question the response cache is waiting on (feasibility
   doc section 8 item 4), so one answer should cover both. Until it is answered **nothing text-derived is
   stored**, and this library keeps to that: `clusters.db` holds labels, counts, buckets, salted hashes of
   session ids and tool names, and the turn's length.
2. **If yes, in what form.** A template derived by the gateway is the riskiest option. The alternatives are an
   opt-in, user-visible, user-editable list kept by the harness (so the user authors or approves every line),
   or nothing.
3. **Where the substitution happens.** See section 6: it belongs in the harness, not the gateway.
4. **Whether to run the shadow observer on live traffic.** It needs one call in `messages()`, the decide-path
   owner's ground (board rule 1), shaped like the `prefetch` observer, plus the owner's yes to the text-free
   `clusters.db`. It does not need item 1. Given section 4, the honest expectation is a small number.

## 6. What harness UI the "confirm" step needs

The spec says a match "must be confirmed by the user". The gateway cannot do that (premise 2), so the step
needs a harness-side component. What Cheaper has today, **observed** in `cli/src/install.js` (lines 98 to 112)
and the header of `cli/src/harnesses.js`: for Claude Code, a `SessionStart` and a `UserPromptSubmit` command
hook that prints a policy file into the context every turn, a hook that adds context and nothing else; for
every other harness, only a Markdown instruction block appended to its global-instructions file; and nothing
that sets `ANTHROPIC_BASE_URL`, so the user routes traffic through the gateway by hand. No installed component
shows the user a proposal or takes an answer.

What the step has to do (**inferred** from the premises above; I did not read any harness's hook
documentation, so whether Claude Code or Codex let a hook rewrite or confirm a prompt is **unverified**):

- run **before the prompt is sent**, with the user's own text in hand;
- show the proposed one-line skeleton next to what the user typed and take an explicit accept or reject, with
  a way to edit it;
- **write the accepted text into the harness's own transcript**, so every later resend of the history carries
  the same words. This is the point that matters most: the harness owns the transcript and the gateway does
  not, so a harness-side substitution stays consistent turn after turn and the cache-prefix cost in premise 5
  does not arise, while a gateway-side one cannot avoid it without storing the template;
- keep the template list on the user's disk under the user's control, where the user can read and delete it.

## 7. Not measured

- **The share of new tokens that is human-typed text.** The ledger has no task class or tool shape and cannot
  tell a typed turn from a tool hop, so section 4's ceiling counts every non-cached input token. The live
  library measures the real figure (`chars` per human turn) once a shadow run exists.
- What a harness exposes for a pre-send confirm step (section 6).
- Gateway-side traffic: the ledger holds 94 rows from about one day in August with no provider-reported
  usage (step-one doc). Codex and other harnesses: usage is estimated.
- Any label for "success", so any claim about which past interactions were good.
- A null that preserves session structure (section 4, reading 3).
- `cache_prefix.py` was not re-read; the prefix-cache model in premise 5 is inferred.
- Whether the real provider bills a skeleton turn the way the arithmetic assumes.

## 8. Reproduce

```bash
/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason cluster-measure -- /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 scripts/cluster_measure.py --events-dir ~/.cheaper/events
```

## 9. Task-support lock-step status

Step zero, a library with tests and a mutation check, and a measurement. No independent `reviewer`,
`reviewer-qa`, UAT or auditor phase ran, and no UI team was consulted: each is **N/A or not run**, not done.
Any wiring of this layer needs the full lock-step and the decide-path owner.
