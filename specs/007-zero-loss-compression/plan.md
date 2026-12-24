# Implementation Plan: Zero quality loss

**Date**: 2026-12-24 | **Spec**: [spec.md](spec.md) | **Evidence**: [research.md](research.md) | **Inventory**: [inventory.md](inventory.md)

## Summary

One data file gives each feature its class. A second holds proof records. One small module reads both and tells the live switch point whether a feature may act;
if not, it only watches. A second small module decides whether an allowed feature is worth using now: act, watch or skip. Programs prove what programs can prove. A paired
comparison, at most $5 for all runs together, covers a small part of the rest. CI refuses gaps. Model swaps pass a table of evidence per task type, which starts empty.

**Who, scope**: see the spec. **When**: before the release candidate of spec 005 is frozen. **Why**: the owner wants no loss of quality from any feature, and a saving never pays for one.

**Current state** (research R1 to R4, R7, R10, R11): 351 features, none with a proof; a cheaper model and texts that ask for less act today; `tool_diet` only watches since `4d9df89b`, and what it sees is lost at a
restart; answers and faults were never checked; 26 layers are slow on large blocks.

**Accepted when** tests A1 to A19 of the spec pass on one commit. **Done when** the spec's six points under "Definition of done" hold; what stays unverified is listed there.

## Technical context

Python 3.11 with the standard library only in the gateway; Node 20 in `cli/`; pytest and `node --test`. No new dependency. No network in any test. Budget: 5 ms at the
95th percentile for 1 MB. Every test runs through heavy-run with explicit paths.

## Constitution check

| Principle | How this plan meets it |
|---|---|
| I. Never break the harness | A missing or damaged proof file means "nothing acts". The original request always goes out. The choice stays fixed in a conversation |
| II. The machine comes first | One file read at start, a lookup per request; the time is tested (T012). `skip` spares the work of watching where it leads nowhere |
| III. Honest numbers | A record names its limits. "Proven" is never shown without them. Real-traffic savings and quality stay apart. Misses and second tries come off the saving |
| IV. Evidence before promotion | This spec is that rule for quality |
| V. The user is in control | Off always works. **Tension**: a user can no longer force an unproven feature on (owner question 6). The screen says so |
| VI. Bounded storage | Two small files in the package. Lab results have a size limit and hold no text from users |
| VII. Content stays here | Made-up text only. Paid runs send only made-up tasks |
| VIII. Source, test, document | Each task names all three |

## Design

`GW` = `cli/assets/gateway`.

### 1. Classes and records (data)

`GW/app/loss_classes.json`: `{"version":1,"classes":{"hoist":"same", ...}}`, one entry per registry id and per outside id (`route.decide`, `wire.reencode`, `policy.full`, ...).
The first version comes from inventory.md; T001 then checks each row at the code. `on_request` has no member until T019.

`GW/app/loss_proofs.json`: only features that passed.

```json
{"version": 1, "corpus": "<sha256>", "withdrawn": [], "proofs": {"hoist": {
  "class": "same", "passed": ["A"],
  "code_digest": "<sha256 of the module, what it imports in app/, the stage files and its data files>",
  "live_digest": "<sha256 of the values it reads from the live price and model list, only for the models this record names, or null>",
  "settings": {"<NAME OF EVERY SETTING IT READS>": ["<tested value>"]},
  "output_digest": "<sha256 of its output over the corpus>",
  "changed_cases": 212,
  "limits": {"api": ["anthropic"], "max_bytes": 5000000, "thinking": true},
  "with": ["delta"], "date": "2026-12-24", "result": "docs/quality/proofs/hoist.json"}}}
```

A record with proof D adds `"paired"`: task types, from and to (model, effort, thinking), pairs, difference, upper end of the loss, margin, critical losses, end date. A record with proof F adds
`"on_request"`: the sign of a miss, and the lowest likely share of cases in which each model asked for what was left out.

- **Stage files**, in every digest: `more_layers.py`, `layer_catalog.py`, `layer_kit.py`, `adopt_adapters.py`, `layers.py`. They decide the order and what a feature is given. So most changes end the records, and one command
  renews A to C. `output_digest` is taken behind the whole stage, not behind the module alone.
- **Data files** that change behaviour today: `tool_diet_registry.json`, `output_budgets.json`, `tokenizer_norm_approved.json`, `tool_relevance.json`. T001 completes the list.
- **`withdrawn`** names features whose proof was taken back for a fault that harms. It is looked at on every request, also in running conversations.

### 2. The lock (`GW/app/loss_proof.py`)

- `allows(id) -> bool`, `why(id) -> str`, `limits(id)`, `guard(env) -> Mapping`. It never raises. It imports nothing from the gateway, so no import circle.
- Digests are checked once at start and only for features that have a record. The file is part of the package; there is no way to point the gateway at another
  one from the environment.
- **Two places, because each alone has holes** (review, findings 11 and 12):
  1. The **answer** of `layer_mode` goes through `loss_proof.clamp(id, mode)`: `on` without permission becomes `shadow`, and a state that the registry row does not offer becomes the nearest one it does. This also covers a
     default and a caller that passes its own `env=`.
  2. `layer_kit._default_env()` returns `loss_proof.guard(...)`, the same rule on the environment, for modules that read their own switch from it. When nothing needs changing, `guard` returns the **same object**, because
     `test_profiles_store.py` checks identity. Its error path (`except: return os.environ`) must be guarded too.
- **18 modules read a switch or a setting themselves**: `constrained_decode`, `diff_context`, `effort_downgrade`, `env_collapse`, `except_extract`, `field_prune`, `incremental_inject`, `max_tokens_adapt`, `model_switch`, `packing`,
  `prefetch_elide`, `presence_adapt`, `prompt_compress`, `prompt_drop`, `sampling_plan`, `sum_trigger`, `temp_adapt`, `template_select`. Those that go to `os.environ` ask `layer_mode` or `clamp` instead. T010 begins by
  completing this list; a test reads the syntax tree of all modules and fails on a reader that is not on it.
- **Second settings** (for example `CHEAPER_ERROR_TEMPLATE_ALLOW_THINKING`, `CHEAPER_SCHEMA_DELTA_SCOPE`, `CHEAPER_VAR_ELISION_KINDS`, `CHEAPER_NONLLM_FULL_TOOLS`, `CHEAPER_TOOL_DIET_MIN_DROP`): `allows()` compares each with the
  record's `settings`. Another value means watching.
- **Spec 002's conversation plan.** Its contract lets the plan answer `on` as the last step of `layer_mode`. So the lock is asked when a plan or a trial **takes** a feature, at the conversation's first request. After that the
  plan decides, apart from `withdrawn`.
- Six settings do not pass there and ask `allows()` themselves: `trim` and `terminate_shadow` (`layers.py`), `constrain` (`constrained_decode.py`), Grok effort, Meta, triage
  (`app.py`, patch).
- Tests that switch features on directly go on working: `conftest.py` sets `loss_proof.ALLOW_ALL_IN_TESTS = True`, a module attribute with no setting behind it. The tests of the lock switch
  it off. A test checks that the package never sets it.
- **The laboratory** needs features that act before they are proven. `scripts/baseline/lab_gateway.py`, outside the package, sets the same attribute for the features named on its command line and then starts the gateway (T028).

### 3. Proofs by program (`GW/tests/loss/`)

- `corpus.py` builds the cases of FR-008 from a fixed seed: single requests, growing conversations with an id, and whole requests with address and headers. `must_act.py` holds one case per feature in which it must act (T005).
  `checks.py` has the four pure checks: `same`, `rebuild`, `equal_program`, `edit_safe`. `faults.py` has the planted faults.
- `rebuild` gets only the sent request. Each `recoverable` family has one rebuild function **in the package** (`GW/app/loss_rebuild_*.py`), because FR-016 needs it on every request. It never calls the feature's own memory.
- `equal_program` compares the syntax tree **and** the list of comments, strings, names and number spellings. What differs must be named in the record.
- `edit_safe` strips the reader's line numbers, takes every run of 1 to 20 shown lines, and applies a real exact-match edit to both texts.
- `scripts/loss_proof_run.py [ids] [--write]` runs a feature's proofs and writes its record and result file. It never writes D.

### 4. The release check (`scripts/loss_gate.py --check`)

It reads the registry, both files, the profile table, the policy texts and the inventory, needs no network, and prints one line per fault: id, what is missing, how to
fix it. Exit 1 on any fault. CI also runs proofs A to C again for every feature with a record. Spec 005's common run (T010) has two legs after the lock: **as shipped**, where `on` without a record must change no byte, and **acting**, through the
laboratory gateway (T028), to see what each feature would change. Its author is told when T010 of this spec lands. `--export` prints the list of features that passed, for spec 005's T011.

### 5. Exact bytes and true answers (`GW/app/wire_exact.py`, patches T042 and T043)

`encode(raw, before, after)` returns `(bytes, exact)`. Nothing changed: `raw`. Changed: parse `raw` with hooks that notice repeated keys, numbers that would be spelled differently, and
values that are not finite. If one is there, `exact` is false and the caller sends `raw` with the user's own model. Text values may be escaped differently; the values stay equal.

Four places build a request today: `app.py` lines 1318, 1949 and 2219, and `meta_gateway.prepare_body` (at `472ecf2a`). All four use it.

**The rest of the request and the answer** (T043), all in `app.py`: `ANTHROPIC_MSG_URL` has no query, so the address is built from the client's own, without Cheaper's token. `_fwd_headers` returns a table with one value per name; it becomes a list.
`_forward` unpacks an answer (`upstream.content`) and copies its headers, so `content-encoding` goes away with the packing. The bypass and `passthrough` read the whole answer before they send; they stream like the normal path. One guard round
everything before `_forward` in `messages()` and `chat_completions()` sends the raw request on any fault and counts it.

### 6. Model and effort (`GW/app/route_evidence.py`)

`permit(body, asked, chosen, effort) -> (decision, note)` runs **after** `decide()`. It looks up `(task type, from, to, effort)` in the records. No valid record, an unclear task type or a tool loop
of a type without evidence: the user's own model. The same if the request holds a risk word, or if the other model cannot do what the request uses: size, output length, effort, tools, beta functions (from the model list; not listed means cannot).
The type comes from the last message that a person wrote and stays until the next one. The model that the answer names is compared with the record. The note goes to the log as "would have used ...", never as a saving. `decide()` and its JavaScript copy stay untouched. The same call covers
the subscription, OpenAI-format, OpenRouter, Meta and success-bias paths. Task types come from `task_class.py`; two new types, `office` and `sort`, are added there with a labelled test set. Its `confidence` counts patterns; the share of right guesses
measured by T041 takes its place.

### 7. Text for the model

- `router-policy.md` keeps: risky work goes to a stronger model, correctness before cost, parallel calls, no polling, the savings line. It loses: fewest words, line ranges, targeted
  edits as an order, lower effort, sizing down.
- `thrift.js`: the reminder loses the same parts. The summary guide is sent only if the user chose it (`CHEAPER_COMPACT_GUIDE=1`).
- Skills and agents stay installed for people who ask for them. Their descriptions no longer say "always".
- The `hook` component sends the text at session start only.
- **Rule files of other tools** (`cli/src/stop_trippin.js`): `thriftBody` asks for the same things as the policy and goes to seven tools on every default install. It leaves the default text (T032).
- Hints to the user (`/compact`, `/clear`, memory files, unused servers) are no text for the model. They stay, and say what is lost.

### 8. Profiles

`profiles._derive` gets one gate, `loss_unproven`, after the kind gate and before the evidence gate. `features._profile_features` supplies `loss_ok`. Names, copy, store and
interface stay. Expected sets after the first proofs: Quality and Balanced *wait* for `hoist` and `delta` (they still need real-traffic evidence); Speed waits for nothing.

### 9. Paired comparison (`scripts/baseline/loss_paired.py`) and the $5 (`spend_ledger.py`)

Uses the existing runner and its stand-in provider. New: tasks per type, a model, effort and thinking **per side**, the pass rule of FR-025, a harmful version, the two controls of FR-022 (worked out from the same answers), and the fixed
plan file. The pass rule is a score interval for pairs, with the known answers of research R5 as its test. The simple formula is not used: with few differing pairs it passes harmful features.

A dry run is the default. A paid run needs the plan file, the runner's confirmation flag, the owner's key, and room in the limit:

- `TOTAL_USD = 5` stands in the code, once. A test pins it. Changing it takes a new word of the owner and a commit.
- **One record of spending**, `~/.cheaper/lab/spend.jsonl`, one line per event, locked while a run is going, for the paid runs of specs 002 and 007. Each run's id also goes into the committed register (without an amount), so that a lost record
  is noticed and the tool refuses to start. Paid runs never go through heavy-run, because another computer would have its own record.
- **Before a run**: pairs still to do × measured size × list price × 1.25 must fit into what is left. **Before a call**: its input at the dearest input price plus its whole output limit is put aside; if that does not fit, the run stops. **After**: the
  reported use replaces it. No report (a cut stream, a timeout): the whole amount stays spent. No call is repeated by itself. An unknown price is the dearest known one.
- $0.50 is never planned. It covers answers that were lost.
- The provider's limits on all keys add up to at most $5. That holds even if all of the above has a fault.

### 10. Act, watch or skip (`GW/app/act_gate.py`, `GW/app/act_rules.json`)

`decide(facts, rules) -> Answer(result, reason, numbers, rules_version)`. A pure function, asked only for features that the lock allows. The strictest answer of all conditions wins: `skip`, then `watch`, then `act`.

| Fact | Comes from | If it is missing |
|---|---|---|
| class, sign of a miss, loss from proof D, share in which the model asks (proof F, part 3) | the proof record | not allowed; asks: 0 |
| kind of request, risk | `task_class` on the last message that a person wrote | unknown, high |
| conversations seen in which the feature would have acted, those with a miss, the latest 50, days, pace | `watch_history` (T016), same feature, settings, kind, model and tool | 0 |
| expected saving and cost of a miss over the whole conversation, in input tokens at list price | `act_cost` (T018), with the typical length of such conversations | 0, and everything again |
| is the provider's cache warm, and does the change touch what it holds | the conversation's last request | warm, yes |

| # | Condition | Answers | Reason kept | Can be changed |
|---|---|---|---|---|
| 1 | Class `same` | `act`, unless 2 or 3 object | `same` | no |
| 2 | Is there anything to gain? | `skip` if the saving is under `min_saving` or below zero | `no_saving` | `min_saving` |
| 3 | Would it break a warm cache in a running conversation? | `skip` | `breaks_cache` | no |
| 4 | High risk | uses the values of the next stricter profile | `high_risk` with the reason of another | which kinds are high |
| 5 | More misses among the latest 50 than the limit explains, 19 times in 20: 10, 6 or 4 at the starting limits | `watch`; what was seen before no longer counts | `recent_misses` | the 50; the number follows from the limit |
| 6 | Highest likely share of misses over the limit, or too few days | `watch` | `needs_evidence` | the limit, the days |
| 7 | Highest likely share × share not asked for, over 2 points | `watch` | `silent_misses` | **no** |
| 8 | Saving not larger than factor × share × cost of a miss | `watch` | `does_not_pay` | the factor, never under 1 |
| 9 | The conversations still needed do not come within 30 days | turns `watch` into `skip` | `out_of_reach` | the 30 |
| 10 | Chosen by chance as a check (not for class `same`) | `watch` although all agree | `check` | the share |

- **Highest likely share**, for `m` conversations with a miss among `n`: the share at which so few misses would come up only 1 time in 20 (exact, by the binomial sum; without a miss `1 - 0.05^(1/n)`). Known answers in research R8. For a feature with proof D it is
  the upper end of the loss in its record, and the days do not apply.
- **Still needed** (9): the smallest `n` with which 6, 7 and 8 would pass if no further miss came. So the time of watching follows from the case: a large saving needs little, a small one much, and a hopeless one none.
- The share in which the model must ask is no setting. It follows from 7: with a limit of 10% it is 80%, with 5% it is 60%, with 2% none.
- **Rules file**: `{"version":1,"profiles":{"speed":{"limit":0.10,"days":2,"factor":1,"check":0.05}, ...},"min_saving":500,"recent":50,"reach_days":30,"high_risk":["unknown","code_fix","code_gen"],"conditions":[...]}`. A user's
  `~/.cheaper/act_rules.json` may hold any part of it. Ranges: limit 0.5 to 20%, days 1 to 30, factor 1 to 10, check 1 in 50 to 1 in 2. No environment variable.
- **A new condition**, for example "the wait for a second try is too long under Speed": one function `(facts, rules) -> answer or nothing`, one entry in `conditions`, one test. No feature is touched. It can only make the answer stricter,
  because the strictest wins and 1, 7 and the forms of 6 and 8 do not come from the file.
- A change that stays in place (tools, system text) is decided at the conversation's first request and kept for it. Check conversations (10) are chosen by a hash of the conversation's id and the feature's, so that they stay the same after a restart.

### 11. What was watched, on disk (T016)

No new store: `call_attr` in the gateway's database already has one row per request with a salted conversation key, the model, the tool and one entry per watching feature.

| Needed | Today | Change |
|---|---|---|
| What would have been saved | in memory (`tool_diet.sum.would_drop_tokens_est`) | the entry's present slot for an estimate |
| Would it have been wrong? | in memory (`widened`) | new column, by `attribution_schema`'s own way |
| Kind of request; answer and reason of the step | nowhere | new column; reasons as `skip_reasons.json` has them |
| Which conversation | key without the agent's id; two agents look like one | new column with the agent's id, salted the same way. `chat` stays, because the Logs tab groups by it; a conversation is the pair |
| Counts when a request comes | every row is read from the database | `watch_history` keeps the last 30 days in memory and renews them in the background |

A conversation counts once it has been quiet for an hour (`proposed`), and only if the feature would have acted in it. Rows with a key that was guessed from time gaps (`key_kind=inferred`) do not count. This record says "may it act now". The
verdict in `feature_verdict.py` says "is it useful to this user"; it reads the same rows and stays as it is.

### 12. A way back for left-out tools (T019, after 0.5.0)

Order of preference: the provider's own held-back tools with a search (`defer_loading`; `unverified` here), because the model then finds them by itself and nothing is sent twice. Else one short tool of Cheaper's that names what was left out; when the
model uses it, the next request carries the full list. A hidden second sending is ruled out: once the first words are with the user they cannot be taken back, and spec 002 (FR-006) forbids it.

## Files and owners

| File | Tasks | Rule |
|---|---|---|
| `GW/app/loss_classes.json`, `loss_proofs.json` | T001; then T020 to T023 through the tool, one at a time | New |
| `GW/app/layer_kit.py`, `GW/tests/conftest.py` | T010 only | `conftest.py` is also in spec 005's T001: after it. Spec 002's T019 comes after T010 |
| `GW/app/loss_proof.py` | T010, T024, T027 | In this order |
| `GW/app/features.py`, `GW/app/profiles.py` | T011, then T013, T017 | One writer at a time, also with spec 008's T035 and T061 and 002's T073 |
| `GW/app/act_gate.py`, `act_rules.json`, `act_cost.py` | T015; T018 | New |
| `GW/app/more_layers.py` | T017 | In turn with spec 002's T019, T041, T095 |
| `GW/app/tool_diet.py` | T016, T018, T019 | In this order |
| `GW/app/attribution*.py`, `watch_history.py` | T016 | The constants of `feature_verdict.py` stay |
| `GW/app/layers.py`, `GW/app/constrained_decode.py` | T014 | |
| `GW/app/app.py` | T043, then T042 | **Patches for the router's owner.** Nobody else edits it. T043 is one patch with spec 002's T033. Spec 006 (its T022, T030 to T032) and spec 008 (its T011, T035, T061) send patches for the same file: made and tested on top of those that have landed, else before them, as the owner says |
| `GW/app/seq_fold.py`, `container_fold.py` | T026 | |
| `cli/assets/plugin/**`, `cli/src/install.js`, `cli/src/stop_trippin.js` | T030, then T031 and T032 | Spec 002's hook tasks touch `thrift.js`: agree the order first |
| `scripts/baseline/**` | T028, then T052 and T055 | Each its own files |
| `docs/quality/zero-loss.md` | T001, T060 | T012 and T030 write notes of their own |
| `.github/workflows/ci.yml` | T025 | After spec 005's T001, T003 and T020 |
| `GW/app/dashboard.html`, `cli/src/attribution*.js` | T051 | |

## Order

0. **Stop what may hurt people now**: answers, lost parts, faults (T043). It needs nothing else.
1. **Know**: classes, corpus, checks, planted faults, a case in which each feature must act (T001 to T005). Beside it, start keeping what is watched (T016).
2. **Lock**: with `hoist` proven first, so that the maintainer's own setting goes on working (T010 to T014, T020, T028).
3. **What people get today**: texts, install, model swaps, wire bytes (T030 to T032, T040 to T042), then CI and the wire test (T025, T029). **With T060 and T061, release 0.5.0 can go after this step.**
4. **Decide well**: act, watch or skip; misses in the figures (T015, T017, T018).
5. **Prove**: the families by program (T021 to T024, T026, T027).
6. **Compare**: tool, limit, plan, the $5 round (T050, T052 to T055).
7. **Show and tell**: screens, documents, read-back from the package (T051, T060 to T062). Later: a way back for tools (T019).

The lock comes before the family proofs on purpose: with it, 202 unproven features are safe on the first day.

## Risks and rollback

| Risk | Answer |
|---|---|
| The gateway saves close to nothing at first | Said plainly to the owner (question 1). Notes of possible savings go on |
| An old test passes because of the test exemption and hides a hole in the lock | Lock tests run a separate process, without the exemption, through the real gateway |
| A shared file changes and ends many records | One command runs A to C again and renews the records that still pass. CI fails until that was done. At first there are two records, so this is quick |
| Someone copies a record to a new feature | The digest differs. The gate also compares the class with the classes file |
| The router's owner is away | T040 and T041 are complete and tested without `app.py`. Until T042 lands, `ROUTER_MIN_TIER=opus` keeps Sonnet, Haiku and Opus 5.5 requests on their model (observed in `decide()`), but still turns Opus 5.6 and Fable 5.2 into Opus 5.5. **No setting is exact today**: the header `x-router-bypass: 1` keeps model and body, but loses the address query and repeated headers and holds a stream back (observed). The only exact way is not to go through the gateway. The release waits |
| The provider changes how it treats cache marks | `hoist` and `delta` lose their record; the gateway goes on |
| Evidence grows too slowly to be of use | The step says `out_of_reach` and stops watching. Light users will see few features act, and are told so |
| The values per profile are wrong | They are data, not code. The fixed part (no evidence, no action; 2 points for silent misses) holds whatever they say |
| Nobody notices a silent miss | It is limited by how often such things are used at all, seen with everything sent, and by the check conversations. It is never weighed against tokens |
| The $5 end before there is a verdict | The result is "not shown", never "passed". The number of differing answers tells what a real round would need |

**Rollback**: each part is its own commit. Undoing the lock's two lines in `layer_kit.py` brings back the present behaviour. Undoing T017 leaves the lock as it is: features that can miss go back to watching.
