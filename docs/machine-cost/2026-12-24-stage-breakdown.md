# Where a request's time goes: the 1.2 seconds (spec 002, T011)

Measured 2026-12-24. Lab figures only: made-up conversations, a stand-in provider, a sandbox gateway.

## Answer

The time is **the features, run one after another on the request path**. With every feature that allows it in shadow
(328 switches, 323 to 325 features timed per request), they take 643 of the 658 ms of a later request (98%). It grows
with the conversation: over a chat whose body reaches 163 kB (32k tokens) the median later request takes 0.66 s and the
95th percentile 1.16 s; at 256k tokens (1.1 MB) the mean is 2.5 s and the 95th percentile 4.6 s. That is consistent with
the reported 1.2 s (inferred: the original replay was not repeated, and its body size and machine are not recorded here).

The **first** request of a fresh gateway is different: 249 of its 383 ms (65%) is importing modules (370 of them), and
102 ms (27%) is the features.

**After T019** (2026-12-24, `13316ac4` against `3a6e2bd6`, same machine and method, 3 runs): the switched-on and
watching features are imported when the gateway starts. First request, `shadow`: 397.9 to 132.6 ms mean, importing
266.6 to 2.6 ms, modules 369 to 15, none of them a feature module. `off`: 19.5 and 20.8 ms, 15 modules both times. The
import time moved to start-up, which was not measured. The tables below are the figures from before.

## The four explanations of research.md section 6

| Explanation | Holds? | Measured (32k tokens, `shadow`) |
|---|---|---|
| 1. The first request imports the feature modules | **Yes, for the first request only** | 249 of 383 ms; 370 modules. Later requests: 0.7 ms |
| 2. The plain sum of the features, one after another | **Yes, for later requests** | 643 of 658 ms later; 102 of 383 ms first |
| 3. Failed model discovery, repeated on every request (before patch A3; see the note under this table) | **Repeated: yes. The cause: no** | 50 model list requests for 50 requests, but 0.9 ms each against an immediate refusal. Answered at once: 1 request, 0.1 ms. Total unchanged (656 ms) |
| 4. Parsing and re-writing a large JSON body | **No** | The gateway's own parse and write: 0.5 ms (2.2 ms at 1.1 MB). Copying that a feature does itself is inside its own time and was not separated |

Patch A3 (spec 002 T018, 2026-12-24) since remembers a failed discovery and asks off the request path, so a repeat
run asks once, and only with a key: in the lab only `shadow_discovery_ok` (and the model-list tests) log in with
one, so the other arms ask for no model list. The figures here were not measured again.

A provider that does not answer the model list at all was not measured. The code allows it 2 s, and the test shows that
any wait there is paid by every request.

## Figures

Totals, in milliseconds. "First" is the first request of a fresh gateway (3 runs, one sample each); "later" is requests
2 to 50 of those runs (147 samples). "Waiting p95" is from the gateway getting the request to its call to the provider.

| Arm | Which | Mean | Median | p95 | Waiting p95 | Named parts |
|---|---|---|---|---|---|---|
| `shadow` | first | 383.1 | 385.1 | 388.6 | 383.0 | 98.2% |
| `shadow` | later | 657.6 | 664.7 | 1164.0 | 1156.1 | 100.0% |
| `shadow_discovery_ok` | first | 389.2 | 388.4 | 393.6 | 388.0 | 97.9% |
| `shadow_discovery_ok` | later | 656.0 | 663.1 | 1164.9 | 1156.2 | 100.0% |
| `off` | first | 37.1 | 36.8 | 39.3 | 32.3 | 76.9% |
| `off` | later | 9.2 | 9.1 | 11.2 | 4.7 | 98.5% |
| `shadow_breaker` | first | 376.2 | 381.5 | 389.7 | 384.2 | 98.1% |
| `shadow_breaker` | later | 656.3 | 662.3 | 1163.8 | 1155.7 | 100.0% |
| `shadow_bare` (no timers) | first | 383.0 | 384.6 | 385.7 | | |
| `shadow_bare` (no timers) | later | 654.2 | 659.9 | 1163.2 | | |

"Named parts" is the share that a timer put into a named part, so not into `everything else`. The one figure under 90% is
the first request with everything off: 8.6 of its 37 ms are in `everything else`. In a first run of the same day that
request took 18 ms (75% named), so this small figure moves between runs.

The three runs, first request and later median, in ms: `shadow` 376, 385, 389 and 669, 663, 664. `off` 39, 35, 37 and
9.2, 9.0, 9.1. The timers cost under 1% (`shadow` against `shadow_bare`).

Mean milliseconds by part (32k tokens):

| Part | `shadow` first | `shadow` later | `off` first | `off` later |
|---|---|---|---|---|
| features | 101.9 | 643.2 | 0.0 | 0.0 |
| import | 248.9 | 0.7 | 5.6 | 0.6 |
| provider answer | 1.5 | 3.2 | 2.4 | 2.9 |
| switch lookups | 3.2 | 2.0 | 0.2 | 0.1 |
| evidence records | 2.4 | 1.9 | 2.9 | 0.9 |
| feature stage bookkeeping | 2.9 | 1.7 | 0.5 | 0.2 |
| route decision | 3.1 | 1.6 | 3.9 | 1.6 |
| model discovery | 3.1 | 0.9 | 3.7 | 0.9 |
| outside the gateway app | 1.0 | 0.7 | 0.9 | 0.6 |
| parse and write | 0.4 | 0.5 | 0.5 | 0.5 |
| relaying the answer | 0.6 | 0.5 | 1.0 | 0.4 |
| web framework before the handler | 2.8 | 0.1 | 2.8 | 0.1 |
| conversation plan | 3.9 | 0.1 | 3.9 | 0.1 |
| forwarding, after the answer, learning record | 0.4 | 0.3 | 0.4 | 0.1 |
| everything else | 7.1 | 0.2 | 8.6 | 0.1 |

### The features

Later requests, `shadow`, 32k: 325 features, 643 ms, about 2 ms each on average. It is not even: the 15 slowest take
212 ms (a third), each about 14 to 15 ms, and each about 55 to 63 ms at 1.1 MB. They are the reorder, drop, truncate and
compress families: `sys_reorder` 15.5, then `toolref_compress`, `tool_density_age_drop`, `freq_recency_reorder`,
`freq_tokencount_truncate`, `last_access_drop`, `density_reorder`, `recency_freq_reorder`, `lowtoolref_drop`,
`last_access_sum`, `density_recency_age_drop`, `density_value_trunc`, `last_access_compress`, `zero_ref_drop` and
`lowdensity_drop` at 14.0 to 14.1 each. In all, 45 features take 10 ms or more and together 611 of the 643 ms. That they cost so nearly the same suggests one shared piece of work done once per
feature. The seven of them that were opened all import `b4_context` and `context_advice`; that the time is spent there is
inferred, not profiled. It is the first thing to look at. `--json` writes the figure of every feature.

The latency breaker does not help. It limits one feature to 200 ms; no call went over it at 32k and one at 1.1 MB, so
`shadow_breaker` is the same as `shadow`.

### At 256k tokens (one run of 50 requests)

| Arm | Which | Mean | Median | p95 | Waiting p95 | Features | Named parts |
|---|---|---|---|---|---|---|---|
| `shadow` | first | 515.6 | | | 509.2 | 208.7 | 98.6% |
| `shadow` | later | 2517.0 | 2513.8 | 4569.7 | 4548.0 | 2480.5 | 100.0% |
| `off` | first | 53.3 | | | 47.7 | 0.0 | 87.9% |
| `off` | later | 29.7 | 29.5 | 39.3 | 19.1 | 0.0 | 97.9% |

The route decision is 12.8 ms of a later request at this size (12.4 ms with everything off).

## What this means for the next tasks

- **T041** (features leave the request path) is what removes the time. SC-003 allows 200 ms of waiting at the 95th
  percentile in shadow (today 1156 ms at 32k, 4548 ms at 256k) and 20 ms with everything off (today, later requests, 4.7 ms
  and 19.1 ms; the first request of a fresh gateway waits 32 ms and 48 ms, which is over it).
- **T019** (no import on the first request) removes about 250 ms from the first request only.
- **T018** (remember a failed discovery) is right for a slow provider, but it will not move these figures.
- `backoff` and `sniffio` are looked for again on every request, on every arm. Probably optional packages that are not
  installed (inferred).

## Method

`scripts/scorecard/stage_breakdown.py`. A sandbox gateway (own home and stores, no inherited key, routing defaults of the
product) gets one made-up `claude_main` chat of 50 requests (`workloads.py`, seed 1) against the strict stand-in provider,
with a fresh gateway for every run. Timers are put around the gateway's own seams from outside; no product file changes.
Each part is exclusive: a part inside another is taken out of it, so the parts of a request add up to its total.

| Arm | Switches | Model list | Latency breaker |
|---|---|---|---|
| `shadow` | every connected feature that allows shadow, in shadow | refused (501), as with the stand-in of the replay, which answered only `POST` | off |
| `shadow_discovery_ok` | the same | answered at once | off |
| `off` | every feature off | refused | off |
| `shadow_breaker` | as `shadow` | refused | on, as in the product |
| `shadow_bare` | as `shadow`, no timers | refused | off |

The breaker is off so that every request does the same work.

```
python3 scripts/scorecard/stage_breakdown.py --commit <SHA> --json <FILE>
python3 scripts/scorecard/stage_breakdown.py --arms shadow,off --tokens 256000 --repeats 1
```

**Machine**: FMP-2022-1, Apple M1 Max, 10 cores, 32 GB, Darwin 27.2.0, Python 3.11.0, run through heavy-run while no
other run held a slot there. **Gateway code**: `cbdecc7b` (`dev` with app.py patches A1 and A2).

**At the landed commit** `9a1b8ec7` (its parent `076b7bca` added T091's line and connection limit; `app.py` unchanged) the test passed (8 of 8) and
one run of `shadow` and `off` gave the same figures: first 394 and 37 ms, later mean 659 and 9.2 ms, p95 1169 and 11.4 ms.

## Why this script and its test exist

The programme fixes nothing about the 1.2 s before it is explained (tasks.md, Phase 2). T018 and T019 need this split, and
T019 and T041 run it again. `scripts/scorecard/tests/test_stage_breakdown.py` plants a 300 ms wait in a feature, in an
import, in parsing and at the provider's model list, and requires it to appear in that part and no other. It also checks
that the parts add up, that nine tenths are in named parts in shadow, that no feature runs with everything off and that an
answered model list is asked once. Its first run failed: the model list wait was being booked as the provider's answer.

CI does not run this test: its pytest step covers `cli/assets/gateway/tests` only.

It imports `baseline_sandbox.py`, `strict_provider.py` and `workloads.py`, and wraps private names of the gateway
(`_routed_messages`, `_account_model_map`, `_client.send` and others). A renamed one stops the run with an error; it is
not silently skipped.

## Not measured

- A real Claude Code conversation or a real provider. The original replay is not repeated here: it removed thinking and
  sent a session id, and this chat keeps thinking and, as the product does today, keys nothing on Claude Code's ids. So
  features that stand down on thinking do less work here than they could.
- Other machines and operating systems, other chat shapes, two requests at once, and a disk under load.
- Memory and CPU (T012).
- A profile of what the slowest features share.
