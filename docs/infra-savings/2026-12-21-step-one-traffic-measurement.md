# Step one: traffic measurement for the caching, retrieval and index spec

Date: 2026-12-21. Branch: `dev`. Session: `local_21c881f1`. Status: **measured, no layer built; folded into the six-layer plan on the owner's word (2026-12-21).**
This is the "step one" of the spec "Token-Saving Infrastructure Beyond Model Routing: Caching,
Search, Indexing". It sits beside `2026-12-21-six-layer-feasibility.md`, which is another session's
step one for an overlapping spec (the owner approved that plan on 2026-12-21, board decision log).
Where the two disagree, section 4 says so.

Labels: **observed** = measured by the analyzer or read in this repo, with the source named.
**inferred** = follows from observed facts, no control run. **unmeasured** = the data cannot answer it.

## 1. Bottom line

| Question | Result | Reading |
|---|---|---|
| Does the gateway log every routed request? | **No, not here.** `~/.cheaper/metrics.db` holds 94 rows from about one day in August. All 645,014 event rows are transcript-derived (`prov: transcript`, writer `cli`). | The data is the harnesses' own usage records, not gateway traffic (observed). |
| Q1: calls sharing a prefix over 1,000 tokens with an earlier call in the session | **99.4%** (136,663 of 137,485). | Measured with the provider's own `cache_read` counter. **It is not layer one's hit rate** (below). |
| Layer one (exact response cache): hit rate | **Flagged ceiling 0.45% within a session and 8.3% across sessions. A chance control attributes 99% of the cross-session matches to coincidence: about 111 real repeats, 0.08% of calls.** | Far under the 10% gate. **Gate not cleared** on this traffic; the realistic hit rate is well under 1%. |
| Q2: share of input tokens that are repeated boilerplate | **98.2% of input tokens** are cache reads. | The spec's 40% rule fires on tokens. In dollars the same tokens are **76% of input spend**, because they bill at the cache-read rate. |
| Q3: files re-read across steps | **Unmeasured.** The store holds no content. | Proxies only: sessions are long (median 203 calls), prompts are large (median 256k tokens), half of all calls are sub-agent calls. |
| Layers two and three | **No place to attach as specified** (section 5). | Shared finding with the six-layer doc: the gateway does not assemble context. |

## 2. What was measured

- **Source (observed):** `~/.cheaper/events`, five segments, 645,014 log lines, 0 bad, 0 partial tails.
  Window 2026-08 to 2026-11 (last event 2026-11-19), plus 154 lines in a January segment (below).
- **Fold first.** Lines are not calls: one API turn spans several lines and a session is restated on
  every Stop. The analyzer folds through the product's own `store.fold`, which turns 645,014 lines
  into **180,903** distinct calls. A line count overstates calls about 3.6 times overall and 5.5
  times in September.
- **Population:** Claude Code calls with provider-reported usage and a 2xx status, from
  2026-08-01: **137,749 calls in 264 sessions.** Excluded and counted: 43,148 folded Codex rows
  (usage is estimated and has no cache split) and 6 earlier rows.
- **The 6 earlier rows** each carry exactly 1,000,000 input and 1,000,000 output tokens, all fresh.
  They look like seed data (inferred). Including them moves the output share of spend from 9.8% to
  10.5%, so the headline starts at 2026-08-01.
- **The fold's own quarantine (observed):** it dropped up to 2,248 identities (1.2%) whose output
  differed more than 2x between rows with the same provider id. They are absent here as they are
  from the product's reports. Whether they skew the shares is **unmeasured**. The product's own fold
  over full rows also reports **442** merges with a conflicting field, which it nulls (Python and JS
  equal; section 6). This analyzer keeps only the fields it reads, so a conflict in a field it drops
  cannot show: its output names that count `fold.field_conflicts_in_fields_read` (88 on the real
  store), a lower bound. Until the analyzer was changed it printed plain `field_conflicts`, and an
  earlier draft of this report quoted that 88 as the total, which was wrong. At most 88 of the 137,749 calls (0.06%) can be
  affected by a conflict in a field the analyzer reads, so no figure here moves by more than that,
  and no call in the population is unpriced, so none has a nulled `served`.
- **Dollars use the catalog** (`pricing.rates_for`: long-context tier, speed and service tier), split
  exactly into fresh input, cache read, cache write and output. They are list-price equivalents, not
  what was billed. Absolute totals are not reported; only shares.
- **Tool:** `scripts/traffic_analysis.py`, read-only, prints aggregates and never an id or path.
  Tests: `cli/assets/gateway/tests/test_traffic_analysis.py`, 21 pass. The expected values are
  computed by hand from a fixture. **15 of 15 mutations were caught** by the test predicted for each
  (boundary `>=` to `>`, fold skipped, unknown-TTL writes dropped, duplicate floor, cache TTL, reads
  priced as fresh, harness exclusion, empty ratio, gap unit, the weak-key crash guard, 1h writes
  left out of prompt size, calls under the floor left out of the ceiling, the control counting
  same-session pairs, the gate reading the flagged rate instead of the ceiling, the fold's conflict count printed under its old
  unqualified name or beside the new one).
- **Checks on this change (observed).** Collecting the whole gateway test directory finds 1,463 tests
  with no error. The four suites that share pricing and store state (`test_catalog_runtime`,
  `test_store_parity`, `test_reporting`, `test_metrics`) pass with this file, 279 passed, whether it
  runs first or last. CI on `fd5668a` failed at the Node CLI step. The commit before it failed there
  too, but with a different failing test (`install.test.js` crashing at file level, then a
  `cheaper forget` E2E failing with "Unexpected end of JSON input"), and the test totals differ (716
  and 740), so those runs are not the same experiment. **The gateway pytest step was skipped in both
  runs, so CI holds no evidence about this test file either way.** The forget E2E file passes 5 of 5
  at HEAD on this machine and references nothing this change touched; I take it for a flaky failure
  (inferred; not baselined at the earlier commit).

## 3. Results (Claude Code, 2026-08-01 to 2026-11-19, 137,749 calls)

### 3.1 Q1: provider-reported prefix sharing (a lower bound)

| Calls | with `cache_read` of 1,000 or more |
|---|---|
| Later calls (an earlier call exists in the session) | 136,663 of 137,485 = **99.40%** |
| ... within 5 minutes of the previous call | 135,556 of 136,323 = 99.44% |
| ... more than 5 minutes after it | 1,107 of 1,162 = 95.27% |
| ... main thread | 68,436 of 68,530 = 99.86% |
| ... sub-agent | 68,227 of 68,955 = 98.94% |
| First call of a session | 177 of 264 = 67.05% |

- It is a lower bound: the provider matched at least that many tokens. A shared prefix that has
  expired, or is under the provider's minimum cacheable length, would report zero (the provider's
  rule was not checked here).
- The match may come from another session. The 67% on first calls shows the system prompt and tool
  definitions are shared across sessions (inferred: those calls have no earlier call of their own).
- 95% still hit after 5 minutes, so longer cache lifetimes or refreshed writes are in play
  (inferred; the split by TTL was not analysed).

### 3.2 Q2: repeated input, in tokens and in dollars

| | Tokens | Share of input spend | Share of total spend |
|---|---|---|---|
| Cache read | **98.19%** | **76.33%** | 68.84% |
| Cache write (5m, 1h, unknown) | 1.77% | 23.54% | 21.23% |
| Fresh input | 0.04% | 0.13% | 0.12% |
| Output | n/a | n/a | 9.82% |

Mean prompt 339,466 tokens per call; mean output 876.

**Rewrite exposure:** if every cache read were instead a 5-minute write, spend would rise by 8.44
times its current total (+844%). It is a bound for a layer that breaks the stable prefix on every
call, not a forecast. The catalog's write-to-read price ratio is 12.5x for `claude-fable-5` (read 1,
write 12.5 per Mtok) and 50x for `claude-fable-5-1` and `claude-mythos-5-1` (read 0.25). Those are the
three entries I read, not the whole catalog.

### 3.3 Exact-duplicate ceiling and the chance control (what bounds layer one)

A call is flagged if its (served model, prompt size of 1,000 tokens or more) was already seen
earlier. An identical request has an identical prompt size, assuming volatile fields such as
timestamps and request ids are not tokenized into the prompt, so equal size is necessary and never
sufficient. The population has **no call under 1,000 tokens**, so nothing hides below the floor: the
ceiling, which would add every such call as a possible repeat, equals the flagged rate.

| Scope | Flagged calls | Share of calls | Share of spend |
|---|---|---|---|
| Within a session | 614 | **0.45%** | 0.44% |
| Across sessions | 11,455 | **8.32%** | 6.93% |

**Most of the 8.3% is coincidence.** With about 138,000 calls spread over prompt sizes up to roughly
a million tokens, unrelated prompts often share an exact size. The control counts, for each call, an
earlier call of the same model in a **different** session whose size equals this call's size plus an
offset. Offset 0 is the repeat test. The eight other offsets (plus or minus 7, 13, 29 and 61 tokens)
are copies of it that a real repeat cannot satisfy, so they measure chance.

| | Cross-session size matches |
|---|---|
| Offset 0 | 10,938 |
| Offsets of 7 to 61 tokens, either side | 10,723 to 10,908, mean 10,826.75, sd 63.8 |
| Excess at offset 0 | **111 calls = 0.08% of calls**, 1.74 sd of the spread between offsets |

So 99.0% of the cross-session matches are explained by chance, and the real repeat count is about
111 calls, **not clearly distinguishable from zero** (the offset-to-offset spread alone is about 64
calls). The within-session figure (0.45%) is not chance-corrected, so it stays a ceiling. The control
assumes the density of prompt sizes is about the same within 61 tokens of any size; a cluster of
exactly identical sizes from identical content would show as excess, not as baseline.

**Q1 and this are different numbers:** in an agent loop every request extends the last one, so the
prefix matches (99.4%) while the whole request almost never does. Only the second bounds a response
cache.

### 3.4 Q3 proxies (not the question asked)

| | |
|---|---|
| Sessions | 264 |
| Calls per session | median 203, p90 1,201, p99 5,542, max 6,795 |
| Calls in sessions of 50 or more calls | 99.44% (73.1% of sessions) |
| Prompt size per call | median 256,116, p90 686,574, p99 931,705 tokens |
| Resend factor (sum of prompt sizes over the sum of each session's largest) | 273.7 overall, per session median 112.2, p90 526.2 |
| Sub-agent share of calls | **50.06%** |

The resend factor says how many times an average context token is sent. **Which files** were re-read,
and how much of the repo, needs content and is **unmeasured**.

### 3.5 Stability by month

| Month | Calls | Cache-read share of input | Mean input per call | Mean output per call | Q1 | Dup bound (within session) |
|---|---|---|---|---|---|---|
| 2026-08 | 59,699 | 97.91% | 243,701 | 699 | 99.29% | 0.56% |
| 2026-09 | 53,854 | 98.47% | 386,862 | 916 | 99.50% | 0.48% |
| 2026-10 | 7,304 | 98.00% | 485,323 | 1,649 | 99.55% | 0.05% |
| 2026-11 | 16,892 | 98.06% | 463,745 | 1,042 | 99.42% | 0.09% |

No month changes a conclusion. October is thin (7,304 calls).

## 4. Comparison with `2026-12-21-six-layer-feasibility.md` section 3

- **Its "Calls" column is raw log lines, not calls (observed).** My raw count of Claude Code lines is
  296,330 for 2026-09 and 74,274 for 2026-11, matching its table exactly. Folded calls are 53,854 and
  16,892. Its ratios reproduce on the line-weighted basis (98.25% and 98.73% against its 98.3% and
  98.8%); on folded calls they are 98.47% and 98.06%.
- **Mean input per call:** its 342,843 and 501,977 match the line-weighted 342,862 and 502,170; folded
  they are 386,862 and 463,745.
- **Its spend split is off by a few points.** It estimated reads 74 to 79%, writes 12 to 16%, output 8
  to 10%, assuming `claude-opus-4-8` ratios and 5-minute writes only. With catalog rates per call the
  split of total spend is reads 68.8%, writes 21.2%, output 9.8% (by month: reads 62.9 to 71.5%, writes
  19.3 to 23.9%, output 9.3 to 13.2%). Writes weigh more than estimated. The cause is **unverified**:
  1-hour writes at a higher rate and the real model mix are candidates.
- **Its claim that 99% or more of calls sit in sessions of 50 or more calls holds:** 99.44%.
- **Its claim that exact-duplicate prompts are rare was "inferred"; it is now bounded and tested
  against chance:** flagged at most 0.45% within a session and 8.3% across sessions, of which 99% of
  the cross-session figure is coincidence (section 3.3).
- **Its cache arithmetic still holds on these inputs.** Sessions are long (median 203 calls) and
  prompts are large (median 256k tokens), so a one-time prefix rewrite is amortised, as it argued.

## 5. What this says about each layer

All ceilings are inferred upper bounds, not forecasts.

- **Layer one, exact response cache.** The flagged ceiling is 0.44% of spend within a session and
  6.9% across sessions, and the chance control shows 99% of the cross-session matches are
  coincidence, so the realistic hit rate is well under 1%. The spec gates
  this layer on a hit rate above 10%. It is not cleared for Claude Code traffic. Codex and other
  harnesses are **unmeasured** (their usage is estimated). This agrees with the approved plan, which
  puts the cache last and default off.
- **An exact-response cache already exists, unmerged.** Board row 55 reports it, and I confirmed the
  branch: `wt/gw-safeguards` is local-only, 3 commits, 108 behind `origin/dev`, with `cache.py` (561
  lines), `safeguards.py` (853), coalescing, budgets and race tests, 3,582 lines in all, and it edits
  `app.py` and `router.py`. Its own doc says the exact cache rarely fires at default sampling, which
  the bound above supports. **I read its file list, module headings and doc defaults, not its code.**
  My bound covers the exact-cache component only. Its coalescing, idempotency and batch routing are
  **unmeasured**. A third implementation of layer one would duplicate it.
- **The spec's Q2 rule misleads on dollars.** It says retrieval is the highest-leverage layer when
  boilerplate is over 40% of input tokens. That fires at 98.2%, but those tokens bill at the cache-read
  rate (a tenth of the fresh rate or less in the catalog entries I read) and are 76% of input spend. Removing a fraction f of the context, without
  disturbing the prefix, saves at most f times input spend, which is 90.2% of total spend. The spec's
  30% target is therefore at most about 27% of spend, **before** the rewrite penalty above. A cut in
  the middle of the context changes every token after it from a cheap read to a write, once.
  **Recommendation:** replace the spec's success metric of input-token reduction with cache-weighted
  cost per call, so a layer cannot "save" tokens while raising spend.
- **Layers two and three have no seam as specified (observed: `app.py:690-755` and
  `cli/src/harnesses.js:16-19`; the six-layer doc reaches the same reading).** The gateway is a
  pass-through: it sets `body["model"]`, re-serialises and forwards. The harness assembles the context
  and resends the full transcript. Nothing in the codebase sets `ANTHROPIC_BASE_URL`; the user must
  export it, which fits the 94-row gateway ledger. A
  retrieval layer "between the CLI input and the router" has nothing to sit between. Two ways to act
  anyway both have costs: rewriting request bodies (breaks the provider's thinking-prefix check on
  current models and the prefix cache, and conflicts with "never silently drop content"), or exposing
  the index as a tool the model calls (changes harness behaviour, and its saving cannot be estimated
  from this data). The provider-native `context_management` edits in the approved plan reach the same
  dollars without either. The repo's own catalog agrees on where retrieval lives: items 45 and 97 of
  `docs/strategy/2026-12-15-token-savings-catalog.md` are classed as **harness** items.
- **Half of all calls are sub-agent calls (50.06%).** That is the one measured fact that favours a
  persistent index or a shared read cache over per-call retrieval: sub-agents plausibly start with
  cold context and re-read (inferred). It is not enough to size one, because file-level re-reads are
  unmeasured.
- **Router `decide` path.** None of this touches routing, and the board's rule 1 (callers of `decide`
  are owned by `local_10d3b300`) still blocks any hook in `messages()` and `chat_completions()`.

## 6. Defect found in the product: `store.fold` raises where its JS twin does not (fixed in `dec151a`)

- **Observed.** The analyzer's first run on the real store raised `KeyError: 'source_mask'` at
  `cli/assets/gateway/app/store.py:906`. Minimal repro on synthetic rows: two rows with the same
  weak-key id (`wk:...`), same source, `rev` 1 then 2. Python `store.fold` raises. The JS
  `reconcile.fold` returns one folded row. With a provider id (`rid:`) both succeed, and with
  `source_mask` pre-set on the rows Python succeeds.
- **Cause (observed in the source).** `merge()` returns the incoming row untouched for a same-source
  restatement, so it has no `source_mask`; line 906 indexes it. The JS reads `m.source_mask & SRC.GW`
  (`reconcile.js:162`), and `undefined & 2` is 0. `store.py` documents itself as behaviourally
  identical to the JS.
- **Reach.** The only caller in the gateway is `reporting.py:259`, which every report endpoint uses.
  When I first wrote this I had only inferred that the endpoints raise. The fix session then observed
  it: nothing in `app.py` catches the exception, and four report endpoints answer 500 before the fix
  and 200 after on a synthetic store over HTTP. I did not reproduce the HTTP result; I observed the
  test that asserts it fail on the unfixed `store.py` (below). The live gateway has not been called
  on the real store, by the fix session or by me.
- **Fixed separately, and checked.** Commit `dec151a` on `origin/dev` has four files: `store.py`
  (+9/-1), two test files, and `docs/parity-gates/2026-12-21-weak-key-restatement-fold.md`. It reads
  the mask as `m.get("source_mask") or 0` once, as the JS does, and changes nothing else in `fold`. I
  reviewed that diff and ran my own check pinned to the commit with `git archive`:
  - **Red and green (observed).** With `store.py` taken from the parent commit, asserted to lack the
    fix, the new tests give **6 failed, 183 passed**: four of the six parity cases (`restated_up`,
    `restated_twice`, `replayed_after_a_restatement`, `restated_onto_a_different_served_model`), the
    `unified_rows` reach test and the four-endpoint HTTP test. The controls (`restated_in_reverse_order`,
    the stored-mask case, the table guard) pass. At `dec151a` the two changed test files give 189
    passed.
  - **Real store (observed), the product's own `read_all` plus `fold`.** Before the fix: `KeyError:
    'source_mask'`. After it, Python and JS both fold 645,014 lines to 180,903 rows with an identical
    row digest (a digest I defined myself over id, rev, in, out, cr, c5, c1, cu, ts and served) and
    equal values on all nine counters, including 2,248 quarantined and 442 field conflicts. My
    analyzer's 180,903 folded rows and 2,248 quarantined agree with that.
  - **Not rerun by me:** the wrong-default mutant (the session reports 5 red), the 369-test blast
    radius, the JS store tests (the session reports 64 of 65 before and after, the known
    `CONCURRENT MUTATORS` failure) and the live gateway over HTTP. When I wrote this nobody had
    looked for other Python reads that differ from the JS (the fix session's later sweep is in the
    update below); a search of the gateway and CLI source shows nothing else indexes `source_mask`.
  - **Who hit it (inferred).** The fix session's doc counts 43,148 weak-key ids, the same number as
    the folded Codex rows this report excludes. Equal counts from two different instruments suggest
    the crash came from the Codex rows and the Claude Code calls measured here never reached it. I
    did not check row by row.
- **The analyzer's workaround was removed in `73674e2`, and I checked that change.** It deleted the
  `source_mask` pre-set. On the real store the analyzer's result is unchanged: all 182 values of the
  `--since 2026-08-01` output match my earlier run, apart from the one counter renamed below
  (observed). With `store.py` taken from the parent of `dec151a`, asserted to lack the fix,
  `test_a_weak_key_restatement_does_not_crash_the_fold` is the one failing test in
  `test_traffic_analysis.py` (1 failed, 20 passed; observed), so it now guards the product fold and
  not the analyzer. The analyzer also reports the fold's conflict count as
  `fold.field_conflicts_in_fields_read`, a lower bound, and a test pins that with one pair that
  conflicts in a field the analyzer keeps and one that conflicts only in a field it drops (the
  product's fold counts both). The mutation check that deleted the pre-set no longer applies and was
  replaced by two for that counter; all 15 are caught (observed).
- **Update from the fix session, after the check above.** The analyzer's workaround is removed
  (`scripts/traffic_analysis.py`). Over one in-memory read of the real store (645,014 rows) the
  analysis is identical with and without it. `test_a_weak_key_restatement_does_not_crash_the_fold`
  now drives the product fold: against a `store.py` reverted to its pre-fix version it is the one
  failing test in `test_traffic_analysis.py` (1 failed, 19 passed). A mutation check that deletes the
  pre-set has no line left to delete. The search the bullet above says nobody made was made: no other
  unguarded indexed read of a field a writer can omit in `store.py`, `reporting.py` or
  `export_fmt.py`, classified by variable name (follow-up 3 in
  `docs/parity-gates/2026-12-21-weak-key-restatement-fold.md`).

## 7. Not measured

- Which files are re-read and how much of the repo (spec question three). It needs content. A
  counts-only pass over transcript tool-use paths could answer it, but raw transcripts can carry
  credential-bearing output, so it would need an authorised, tested sanitizer. It was **not** run.
- Codex and other harnesses: usage is estimated and has no cache split.
- Gateway-side traffic: 94 rows, none with provider-reported usage.
- Whether the 2,248 quarantined identities skew the shares.
- The within-session repeat rate net of chance (the control covers cross-session pairs only), and
  any real repeats whose prompt size differs because a volatile field changed length (the bound
  assumes they do not).
- The share of 1-hour writes, and the effect of the real model mix on the split.
- Any effect of a layer. Nothing was built.

## 8. Decisions (one decided, one done, one moot)

1. **Fold this spec into the six-layer thread? Decided 2026-12-21 by the owner, in chat: yes.**
   Layer one becomes that plan's layer 6 (default off, behind the seam). Layers two and three are
   dropped as specified. The owner has since decided that `wt/gw-safeguards` and
   `wt/gateway-optimizer` are reused as source and not landed (board decision log). A port of the
   exact cache should read section 3.3: the flagged ceiling is 0.44% of spend within a session and
   6.9% across sessions, and the chance control puts the real cross-session repeat rate near 0.08% of
   calls, so the port needs a reason other than hit rate.
2. **Whether to authorise the sanitized file re-read pass** (section 7), which is the only way to
   answer spec question three and size a persistent index. **Moot as of the fold:** its only consumer
   was layer three, which was dropped as specified. Revisit it only if the owner revives that layer.
3. **Who fixes the `store.fold` parity defect** (section 6). Done: `dec151a` on `origin/dev`,
   started by the owner as session `fix-store-fold-keyerror` (`local_32ee8b2f`) and checked
   independently in section 6.

## 9. Reproduce

```bash
python3 scripts/traffic_analysis.py --since 2026-08-01 --summary
```

Tests (the gateway suite needs the Python 3.11 interpreter that has pytest):

```bash
/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason traffic-analyzer-tests -- /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 -m pytest cli/assets/gateway/tests/test_traffic_analysis.py -q -p no:cacheprovider -rs
```

## 10. Task-support lock-step status

This is step one of the spec: a read-only measurement, one script and its tests. The implementer,
test and mutation steps ran. No independent reviewer, UAT or auditor phase ran, and no layer code was
written. Each of those phases is **N/A or not run**, not done. Any layer build needs the full
ten-phase lock-step, and nothing here claims it.
