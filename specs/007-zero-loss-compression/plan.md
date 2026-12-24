# Implementation Plan: Zero quality loss

**Date**: 2026-12-24 | **Spec**: [spec.md](spec.md) | **Evidence**: [research.md](research.md) | **Inventory**: [inventory.md](inventory.md)

## Summary

One data file gives each feature its class. A second holds proof records. One small module reads both and tells the live switch point whether a feature may act;
if not, it only watches. Programs prove what programs can prove. A paired comparison, not run without the owner's word, covers the rest. CI refuses gaps.
Model swaps pass a table of evidence per task type, which starts empty.

**Who, scope**: see the spec. **When**: before the release candidate of spec 005 is frozen. **Why**: the owner wants no loss of quality from any feature, and a saving never pays for one.

**Current state** (research R1 to R4, R7): 351 features, none with a proof; a cheaper model, one tool-removing feature and texts that ask for less act today; the switches can be set in six ways; 26 layers are slow on
large blocks.

**Accepted when** tests A1 to A13 of the spec pass on one commit. **Done when** the spec's six points under "Definition of done" hold; what stays unverified is listed there.

## Technical context

Python 3.11 with the standard library only in the gateway; Node 20 in `cli/`; pytest and `node --test`. No new dependency. No network in any test. Budget: 5 ms at the
95th percentile for 1 MB. Every test runs through heavy-run with explicit paths.

## Constitution check

| Principle | How this plan meets it |
|---|---|
| I. Never break the harness | A missing or damaged proof file means "nothing acts". The original request always goes out. The choice stays fixed in a conversation |
| II. The machine comes first | One file read at start, a lookup per request; the time is tested (T012) |
| III. Honest numbers | A record names its limits. "Proven" is never shown without them. Real-traffic savings and quality stay apart |
| IV. Evidence before promotion | This spec is that rule for quality |
| V. The user is in control | Off always works. **Tension**: a user can no longer force an unproven feature on (owner question 6). The screen says so |
| VI. Bounded storage | Two small files in the package. Lab results have a size limit and hold no text from users |
| VII. Content stays here | Made-up text only. Paid runs send only made-up tasks |
| VIII. Source, test, document | Each task names all three |

## Design

`GW` = `cli/assets/gateway`.

### 1. Classes and records (data)

`GW/app/loss_classes.json`: `{"version":1,"classes":{"hoist":"same", ...}}`, one entry per registry id and per outside id (`route.decide`, `wire.reencode`, `policy.full`, ...).
The first version comes from inventory.md; T001 then checks each row at the code.

`GW/app/loss_proofs.json`: only features that passed.

```json
{"version": 1, "corpus": "<sha256>", "proofs": {"hoist": {
  "class": "same", "passed": ["A"],
  "code_digest": "<sha256 of the module and everything it imports in app/>",
  "output_digest": "<sha256 of its output over the corpus>",
  "changed_cases": 212,
  "limits": {"api": ["anthropic"], "max_bytes": 5000000, "thinking": true},
  "with": ["delta"], "date": "2026-12-24", "result": "docs/quality/proofs/hoist.json"}}}
```

A record with proof D adds `"paired"`: task types, from and to (model and effort), pairs, difference, 95% range, margin, critical losses, end date.

### 2. The lock (`GW/app/loss_proof.py`)

- `allows(id) -> bool`, `why(id) -> str`, `limits(id)`, `guard(env) -> Mapping`. It never raises. It imports nothing from the gateway, so no import circle.
- Digests are checked once at start and only for features that have a record. The file is part of the package; there is no way to point the gateway at another
  one from the environment.
- `layer_kit._default_env()` returns `loss_proof.guard(...)`: a feature that is `on` without permission becomes `shadow`, also when `on` comes from a default, and a state its registry row
  does not offer becomes the nearest one it does. When nothing needs changing, `guard` returns the **same object**, because `test_profiles_store.py` checks identity.
- Its error path (`except: return os.environ`) must be guarded too.
- T010 begins by listing every place in `app/` that reads a feature's switch. Known besides `layer_mode`: own copies of the rule in `effort_downgrade.py`, `model_switch.py`, `sampling_plan.py`,
  `max_tokens_adapt.py` and `constrained_decode.py`. A test reads the syntax tree of all modules and fails on a reader that is not on the list.
- Six settings do not pass there and ask `allows()` themselves: `trim` and `terminate_shadow` (`layers.py`), `constrain` (`constrained_decode.py`), Grok effort, Meta, triage
  (`app.py`, patch).
- Tests that switch features on directly go on working: `conftest.py` sets `loss_proof.ALLOW_ALL_IN_TESTS = True`, a module attribute with no setting behind it. The tests of the lock switch
  it off. A test checks that the package never sets it.

### 3. Proofs by program (`GW/tests/loss/`)

- `corpus.py` builds the cases of FR-008 from a fixed seed. `checks.py` has the four pure checks: `same`, `rebuild`, `equal_program`, `edit_safe`. `faults.py` has the planted faults.
- `rebuild` gets only the sent request. Each `recoverable` family supplies one rebuild function beside its tests, never by calling the feature's own memory.
- `equal_program` compares the syntax tree **and** the list of comments, strings, names and number spellings. What differs must be named in the record.
- `edit_safe` strips the reader's line numbers, takes every run of 1 to 20 shown lines, and applies a real exact-match edit to both texts.
- `scripts/loss_proof_run.py [ids] [--write]` runs a feature's proofs and writes its record and result file. It never writes D.

### 4. The release check (`scripts/loss_gate.py --check`)

It reads the registry, both files, the profile table, the policy texts and the inventory, needs no network, and prints one line per fault: id, what is missing, how to
fix it. Exit 1 on any fault. Spec 005's common run (T010) has two legs after the lock: **as shipped**, where `on` without a record must change no byte, and **acting**, in a separate lab process with the test exemption,
to see what each feature would change. Its author is told when T010 of this spec lands. `--export` prints the list of features that passed, for spec 005's T011.

### 5. Exact bytes (`GW/app/wire_exact.py`)

`encode(raw, before, after)` returns `(bytes, exact)`. Nothing changed: `raw`. Changed: parse `raw` with hooks that notice repeated keys, numbers that would be spelled differently, and
values that are not finite. If one is there, `exact` is false and the caller sends `raw` with the user's own model. Text values may be escaped differently; the values stay equal.

### 6. Model and effort (`GW/app/route_evidence.py`)

`permit(body, asked, chosen, effort) -> (decision, note)` runs **after** `decide()`. It looks up `(task type, from, to, effort)` in the records. No valid record, an unclear task type or a tool loop
of a type without evidence: the user's own model. The note goes to the log as "would have used ...", never as a saving. `decide()` and its JavaScript copy stay untouched. The same call covers
the subscription, OpenAI-format, OpenRouter, Meta and success-bias paths. Task types come from `task_class.py`; a new type `office` is added there with its own labelled test set.

### 7. Text for the model

- `router-policy.md` keeps: risky work goes to a stronger model, correctness before cost, parallel calls, no polling, the savings line. It loses: fewest words, line ranges, targeted
  edits as an order, lower effort, sizing down.
- `thrift.js`: the reminder loses the same parts. The summary guide is sent only if the user chose it (`CHEAPER_COMPACT_GUIDE=1`).
- Skills and agents stay installed for people who ask for them. Their descriptions no longer say "always".
- The `hook` component sends the text at session start only.

### 8. Profiles

`profiles._derive` gets one gate, `loss_unproven`, after the kind gate and before the evidence gate. `features._profile_features` supplies `loss_ok`. Names, copy, store and
interface stay. Expected sets after the first proofs: Quality and Balanced *wait* for `hoist` and `delta` (they still need real-traffic evidence); Speed waits for nothing.

### 9. Paired comparison (`scripts/baseline/loss_paired.py`)

Uses the existing runner, its limits and its stand-in provider. New: tasks per type that need what a feature removes, the pass rule of FR-025, the two controls of FR-022, and the
fixed plan file. A dry run is the default; a paid run needs the runner's existing confirmation flag **and** the owner's word.

## Files and owners

| File | Tasks | Rule |
|---|---|---|
| `GW/app/loss_classes.json`, `loss_proofs.json` | T001; then T020 to T023 through the tool, one at a time | New |
| `GW/app/loss_proof.py`, `GW/app/layer_kit.py`, `GW/tests/conftest.py` | T010 only | `conftest.py` is also in spec 005's T001: after it |
| `GW/app/features.py`, `GW/app/profiles.py` | T011, then T013 | One writer. Spec 005's T012 changes only the default of `tool_diet` |
| `GW/app/layers.py`, `GW/app/constrained_decode.py` | T014 | |
| `GW/app/app.py` | T042 | **Patch for the router's owner.** Nobody else edits it. Spec 006 sends patches for the same file (its T022, T030 to T032): made and tested on top of those that have landed, else before them, as the owner says |
| `GW/app/seq_fold.py`, `container_fold.py` | T026 | |
| `cli/assets/plugin/**`, `cli/src/install.js` | T030, then T031 | Spec 002's hook tasks touch `thrift.js`: agree the order first |
| `.github/workflows/ci.yml` | T025 | After spec 005's T001, T003 and T020 |
| `GW/app/dashboard.html`, `cli/src/attribution*.js` | T051 | |

## Order

1. **Know**: classes, corpus, checks, planted faults (T001 to T004).
2. **Lock**: with `hoist` proven first, so that the maintainer's own setting goes on working (T010 to T014, T020).
3. **What people get today**: wire bytes, policy text, install question, model swaps (T030, T031, T040 to T042).
4. **Prove**: the families by program; CI (T021 to T025).
5. **Compare**: tool and plan, then stop for the owner (T050, T052 to T054).
6. **Show and tell**: screens, documents, read-back from the package (T051, T060 to T062).

The lock comes before the family proofs on purpose: with it, 202 unproven features are safe on the first day.

## Risks and rollback

| Risk | Answer |
|---|---|
| The gateway saves close to nothing at first | Said plainly to the owner (question 1). Notes of possible savings go on |
| An old test passes because of the test exemption and hides a hole in the lock | Lock tests run a separate process, without the exemption, through the real gateway |
| A shared file changes and ends many records | One command renews A to C. CI fails only for features that are on by default |
| Someone copies a record to a new feature | The digest differs. The gate also compares the class with the classes file |
| The router's owner is away | T040 and T041 are complete and tested without `app.py`. Until T042 lands, `ROUTER_MIN_TIER=opus` keeps Sonnet, Haiku and Opus 5.5 requests on their model (observed in `decide()`), but still turns Opus 5.6 into 5.5; only the header `x-router-bypass: 1` is exact. The release waits |
| The provider changes how it treats cache marks | `hoist` and `delta` lose their record; the gateway goes on |

**Rollback**: each part is its own commit. Undoing the lock's one line in `layer_kit.py` brings back the present behaviour.
