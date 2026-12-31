# Contract: the lab, the scorecard and the decision

Covers FR-018, FR-036 to FR-047, FR-060 to FR-062, FR-068, FR-069 (the full-load run), FR-072 to FR-074. Entities: `LabResult`, `EditZone`,
`ScorecardRow`, `RemovalMarker`. Files: `scripts/scorecard/*`, `scorecard.py`, `scorecard_api.py`, `cli/src/scorecard.js`.

**Where** and **what** are named above; **how** is this file; the **acceptance criteria** are under "Must be tested". **Who**, **when**, **why**,
**current state**, the wording of the **requirements** and the **definition of done**: [spec.md](../spec.md).

## Lab rules

- It uses `scripts/baseline/baseline_sandbox.py`: own home, own stores, free port, no inherited `CHEAPER_*` variable or key.
- It never opens a session transcript, never reaches a real provider and never writes in the repository except the summary the runner is told
  to write.
- Conversations are made by code from a seed. The same seed gives the same bytes.
- Every run includes the planted features. `instrument_ok` is false if one of them gets the wrong result.

## Made-up conversations (`workloads.py`)

`make(shape, seed, turns, tokens) -> iterator of requests`, where each request is built from the provider's earlier answers.

| Shape | What it is |
|---|---|
| `claude_main` | System text, 20 tools, tool calls and results, thinking blocks, cache markers and headers as Claude Code sends them, streaming |
| `claude_agent` | The same with an agent id |
| `claude_two_agents` | Two agents of one session, taking turns |
| `claude_compacted` | The first message changes half-way |
| `claude_late` | The first request already holds answers |
| `claude_small` | One short request, no tools |
| `claude_check` | A permission check of auto mode: no tools, `system` holds only Claude Code's own first block; one half also has `fallback_check` in `metadata.user_id` |
| `anthropic_plain` | Copilot, OpenCode and Pi style: same format, no Claude headers, no cache markers |
| `openai_chat` | Aider, Qwen and OpenCode style chat format |

Content is generated code, logs, diffs, JSON and search output of the sizes in research.md section 6. Default 12 turns at 32k tokens;
`--full` is 40 turns at 256k.

The Claude shapes carry what Claude Code really sends: its own first `system` block, `metadata.user_id`, `anthropic-beta`, a `safeguards` field, and
`role: "system"` messages in mid-conversation. Their exact form comes from the public gateway guide and from one run of the installed Claude Code
against a local stand-in with a made-up key, never from a transcript.

Codex has no shape. It speaks the Responses format, for which the gateway has no route, so it cannot be routed today
(`docs/harnesses/2026-12-15-harness-coverage-matrix.md`, R1). Dimension 10 covers the tools that can be routed, and the scorecard says so.

## Strict stand-in provider (`strict_provider.py`)

Built on `scripts/baseline/fake_provider.py` by import, without editing it. It adds:

1. **Thinking with a signature** over the exact `system`, `tools` and earlier messages received. `cache_control`, `model`, `max_tokens`, `metadata`
   and key order are left out of the digest.
2. **The check**: a later request whose earlier part gives another digest is refused with 400, `invalid_request_error` and the text "The block is
   bound to a different conversation". Its record says which part changed and at which message, by position only.
3. A model that cannot read a block drops it, by a small table (research.md section 3).
4. Streaming with `ping` events, `request-id`, `anthropic-ratelimit-*` headers, `/v1/models`, `count_tokens`, `HEAD`, 401 without a key, and 429,
   500 and 529 on demand.
5. A counter by request content, so a doubled request is seen.
6. The chat format for the last shape.
7. **What must arrive as sent**: the first `system` block, first and unchanged; `safeguards`; `metadata`; the `anthropic-beta` values; every tool-use
   id. A difference is recorded, and dimension 10 fails. For `claude_check` the whole body and the model must be the client's.

Self-test: an unchanged conversation passes 40 turns; changing one character in each of the three parts is refused; changing only
the ignored fields passes.

## Instruments

| File | Measures | How |
|---|---|---|
| `static_facts.py` | Dimension 11, kind, family, own stand-down reasons, whether it is wired | Reads the registry and the source. No request |
| `edit_zones.py` | `EditZone` | Runs each feature `on` over every shape and compares input and output part by part. Runs the same request again in a fresh process without the earlier ones: another result means `stateful` |
| `feature_bench.py` | 4, 5, 6, 7, 8, 9 | One fresh Python process per feature. Imports it, runs 200 calls after 20 warm-up calls, then 2,000 for memory. Lists files, children and threads before, after, and after switching off |
| `conformance.py` | 1, 2, 10 | Whole gateway and strict provider. Each feature alone, `on` (or shadow if that is all it has), every shape, the seven situations |
| `full_load.py` | All of Cheaper at full load as the spec defines it: waiting, requests that went round, broken conversations, memory and CPU by role, hooks included. The 50 chats' hooks are run for real | Whole gateway and front door, the strict provider with slow answers, a client that repeats a request as Claude Code does. Ten chats are edited by `planted_ok`; everything else is in shadow. Once as it is, once with a planted slow feature |
| `soak.py` | The same as the bench for sets of features and for Cheaper as a whole, 2,000 requests, two at once. Also each hook, 200 times, and the time to the first byte and to the end against a direct run | Whole gateway, helper, housekeeping |

Tools for one question each are described in their tasks: `stage_breakdown.py`, `machine_baseline.py`, `reach_probe.py`, `router_cost.py`,
`ninety_days.py`.

The seven situations of dimension 2, each on `claude_main` in its middle: next turn; engine restart; feature switched off then on;
profile changed; breaker trip forced; level 1 then 2 then 0; two agents (`claude_two_agents`).

## Planted features (`planted.py`)

They exist only in the lab's own entry point (`lab_app.py`), never in the product's list.

| Name | Fault | Must be reported as |
|---|---|---|
| `planted_ok` | None: trims spaces at line ends in the newest tool result | Passes 1, 2, 4 to 10 |
| `planted_slow` | Waits 250 ms | 4 fails |
| `planted_busy` | 120 ms of work | 5 over its limit |
| `planted_leak` | Keeps 100 KB per call | 6 over its limit |
| `planted_litter` | Writes an unlisted file per call | 7 fails |
| `planted_orphan` | Starts a sleeping child | 8 fails |
| `planted_sticky` | Goes on editing after it is switched off | 9 fails |
| `planted_late_edit` | Shortens tool results older than three turns | 2 fails, next turn |
| `planted_forgets` | Its edit depends on memory lost at a restart | 2 fails, restart |
| `planted_shared` | Mixes the state of two agents | 2 fails, two agents |
| `planted_never` | Never acts, gives a reason | 1 fails, no missing input |
| `planted_needs_id` | Acts only when it gets a session id | 1 explained by a missing input when the id is withheld |
| `planted_raises` | Throws | 10 fails |
| `planted_known` | None: removes exactly 1,000 made-up tokens from the newest tool result | Counted by `trials.py` within its stated error |

## Decision (`scorecard.py`)

`decide(row, limits, today) -> {decision, rule, reason, missing, hold_until, locked}`. Pure: the date is an argument. It follows the nine rules of
the spec in order, with these details:

- A dimension **fails** only when it was measured and is over a limit that acts, or breaks a rule without a figure (2, 7, 8, 9, 10, 11).
- A figure over a `proposed` limit gives `pass` with a warning in `reason`.
- `not_measured` never fails. It stops "keep" and goes into `missing`. `not_applicable` counts as passed.
- For each dimension that fails, `dimensions[].correctable` says `yes`, `no` or `not_judged`, `how` says what to change, and `judged_by` who said so.
  The repair list sets them (T059). `no` needs a reason: the saving would be lost with the fault.
- Rule 1 has two ways in: `repair.tried` and the same dimension fails again, or a failed dimension with `correctable: no`.
- Rule 2 needs dimension 1 to fail in every shape, or a stand-down rule in the code that is true for every supported tool.
- Rule 3 has three ways in: enough *eligible* calls by the verdict policy's own sample sizes and even the most generous estimate under 0.1% of spend
  (watching is enough for this); under 0.1% added to its family; or the lab shows that a **kept** feature already removes the same text.
- Dimension 3 reads runs of `scripts/baseline/`. None exist yet, so it is `not_measured` for every feature that drops or changes content. It is
  `not_applicable` for observers. A rewrite that loses nothing may pass by its class in `layer_class.py`; then `basis` says "by class".
- Dimension 12 and rule 8 read `attribution_report.features_payload()` and `trials.report()`. The lab never feeds them.
- `repair.tried`: the module that failed has changed since (`repair.module_sha`) and has been measured again.
- **Rule 8** needs `evidence_step` `tried` or `compared` (`watched` or higher for observers and the savings line, which remove no text), and names it. A saving of 1% of spend or more is enough by itself. Between 0.1% and 1% the
  feature must also be light. If it is not: rule 7, `fix`, when the light limits act; `keep` with a warning while they are `proposed`.
- **Hold**: `missing_from` is the date from which the missing evidence could be collected, and `hold_until` is 30 days after it. While that date is
  not known, `hold_until` is null and the row says that the time does not run. That is so for:
  real traffic before the gateway carries any; a trial before the user agreed, or for a feature that passed the lab and was never given one; the
  answer-quality run before the owner allows it to be paid for. After `hold_until`: `remove`, rule `hold_ended`.
- Observers: `keep` when a kept feature or a named decision reads them, they are light and they were at least watched; otherwise rule `observer`,
  `remove`, or `hold` while the reader, the lightness or the watching is not known.

**Families**: features with the same group and the same edit zones. Best first by tokens removed alone, then each next one by what it still
removes after those chosen. Lab tokens are used only to order and to find copies.

**The waiting budget** (FR-045): `fit_budget(rows, limits)`, pure, after all rows are decided. It adds up the mean waiting of the kept features. While
the sum is over the limit `wait_p95_ms.hard`, the kept feature that saves least per millisecond goes to `hold`, with that as its reason.

**Evidence in three steps** (FR-072). Every row says which it has reached:

| `evidence_step` | From | Counts in the view as | In the feature's evidence record |
|---|---|---|---|
| `none` | Lab only | not shown | unchanged |
| `watched` | Observe mode or shadow on real requests | estimated | `estimate_only` |
| `tried` | `trials.py`: tokens counted with their possible error | billed | `measured_real_traffic` |
| `compared` | The two arms of a trial, or a paired run of the baseline protocol | proven | `measured_real_traffic` |

A row also holds `bill`: `yes`, `no` or `not_known_yet`, for whether the whole bill went down. Only `compared` can answer it. The policy's own grade
`counted` is not used for any of this: it means how often a feature acted.

**The rows that are not in the feature list**, from one list, `EXTRA_ROWS` in `scorecard.py`:

| Row | What it judges | Specialities |
|---|---|---|
| `model_router` | The gateway's model choice | Below |
| `plugin_routing_advice` | The routing text at a session start, the reminder of it, the skills and the three agents | Its text counts as a cost |
| `plugin_savings_line` | The line at each prompt and stop | The only one that skips dimension 12 |
| `plugin_reminders` | Hints about a long, old or heavy session | They are shown to the user and add no text to the conversation; checked, not assumed |
| `plugin_compact_guide` | The instructions for summarising a chat | |
| `plugin_limit_tool_calls`, `plugin_limit_tool_output`, `plugin_limit_session_tokens` | Each limit it can enforce, switched on | Dimension 1 is judged with the limit on. Off, it must start no process |
| `cheaper` | The whole product against the product limits, with the money of the view | Never `remove`. `keep`, `fix` or `hold` |

The plugin's rows follow the same nine rules and can become removal candidates. They are measured with the hooks part of the soak and from the
hooks' own reports. A dimension that cannot apply says so and counts as passed.

**A list for what cannot fail yet**: while limits are `proposed`, `build.py` writes the features over them, worst first, for each such limit.

**The router's row**: `static_facts.py` lists where it changes the model inside a conversation. Its cost side needs prices: cache write on
the new model for the whole prompt, less the cache read on the old one, plus output with the lost thinking. `router_cost.py` computes it for the
median session of research.md section 6 from the price table, marked `estimated`. `build.py` puts the result into the row.

## Output

- `build.py --run <dir> --out docs/scorecard/<date>-scorecard.md` writes the published table, one line per row with decision, rule, evidence step and
  reason, and the lists "remove", "fix" (largest estimated saving first, by rank only), "hold until", "time does not run" and "over a proposed limit".
  It refuses a run with `instrument_ok: false`.
- **What may be published** (FR-074). The repository is public. The written file holds decisions, rules, evidence steps and lab figures. It holds no
  figure from a person's own use: no number of requests, chats, days or tokens, no amount, no date of use. A reason that rests on such a figure
  says only which test it met ("under 0.1% of spend, with enough calls"). A percentage from real use appears only when it is in
  `docs/scorecard/approved-percentages.json` (feature, percentage, step, the owner's approval). The full table with figures goes to `scorecard.json`
  in the user's Cheaper folder and is shown by `cheaper scorecard`. Neither holds message text.
- The same command writes `scorecard_data.json` (shipped, so public by the same rule): the lab dimensions with `module_sha`. A changed module makes
  the row `stale`. It reads the file it is about to replace, keeps each `first_decided_at`, and sets `repair.tried` where a failed module has changed.
- `GET /api/v1/scorecard` and `/api/v1/scorecard/<feature>`: shipped lab data joined with live verdicts. `cheaper scorecard [feature] [--decision
  keep|fix|remove|hold] [--json]`.
- **From "keep" to a profile** (FR-073). `accept_keep.py --feature <id> --approval <file>` changes the feature's row in the classification facts to
  `measured_real_traffic`, names the scorecard as its basis, runs `scripts/gen_layer_class.py`, and updates
  `cli/assets/gateway/tests/golden/profile_on_sets.json`. It refuses when the row is not `keep`, the owner's approval does not name it, or the feature
  has no facts row yet; then it prints the fields a reviewer has to fill in first. The change goes through review like any other. Until it lands a
  "keep" switches nothing on.
- A locked feature is refused by `PUT /api/v1/features/<id>` for `on`, with the reason. Shadow stays allowed.

## Removal

1. `build.py --removal-list` writes `docs/scorecard/<date>-removal-list.md`: feature, reason, evidence, files, tests and documents that go.
2. The owner approves that file by name. The approval is copied into each `RemovalMarker`.
3. One commit per family removes module, tests, catalog row, class facts and documents, adds the marker, and runs `scripts/gen_layer_class.py`.
4. Reports keep showing old history under the old name with "removed".

## Must be tested

Each of the nine rules, each way into rules 1 and 3, and each pair where two could match. A `proposed` limit never fails a row. A lab-only row and a
watched saver are never "keep"; a watched observer or savings line can be. A saving between 0.1% and 1% that is light, not light, and not light with `proposed` limits. A hold that has ended; one
whose time does not run, 90 days later. A second build keeps the first date and notices a repair. The waiting budget with one feature too many. The
verdict policy file and `POLICY_V` are unchanged. The published table has exactly the features of the registry plus `EXTRA_ROWS`, each once.

*Full load* (`test_full_load.py`): on a small copy of the run, taking away "served first" breaks at least one of the ten edited chats and fails it; so
does a limit of 100 connections. A planted 50 MB in a hook shows up in its figures.

*Public* (`test_build.py`): a made-up ledger with known counts, dates and amounts; none of them, in any usual way of writing a number, is in the two
written files, and an unapproved percentage is not either.

*Accepted* (`test_accept_keep.py` and the profile tests): an accepted "keep" is on in each profile it is allowed in; without the evidence record nothing
changes; a missing approval and a missing facts row are refused.
