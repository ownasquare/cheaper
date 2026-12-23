# Contract: the lab, the scorecard and the decision

Covers FR-018, FR-036 to FR-047, FR-060 to FR-062, FR-068. Entities: `LabResult`, `EditZone`, `ScorecardRow`, `RemovalMarker`.
Files: `scripts/scorecard/*`, `scorecard.py`, `scorecard_api.py`, `cli/src/scorecard.js`.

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
| `soak.py` | The same for sets of features and for Cheaper as a whole, 2,000 requests, two at once. Also each hook, 200 times, and the time to the first byte and to the end against a direct run | Whole gateway, helper, housekeeping |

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

## Decision (`scorecard.py`)

`decide(row, limits, today) -> {decision, rule, reason, missing, hold_until, locked}`. Pure: the date is an argument. It follows the nine rules of
the spec in order, with these details:

- A dimension **fails** only when it was measured and is over a limit that acts, or breaks a rule without a figure (2, 7, 8, 9, 10, 11).
- A figure over a `proposed` limit gives `pass` with a warning in `reason`.
- `not_measured` never fails. It stops "keep" and goes into `missing`. `not_applicable` counts as passed.
- Rule 2 needs dimension 1 to fail in every shape, or a stand-down rule in the code that is true for every supported tool.
- Rule 3 needs the verdict policy's own sample sizes, counted in eligible calls, or `added_to_family` under 0.1% of the family's tokens on lab
  conversations *and* a kept member that covers the same text.
- Dimension 3 reads runs of `scripts/baseline/`. None exist yet, so it is `not_measured` for every feature that drops or changes content. It is
  `not_applicable` for observers. A rewrite that loses nothing may pass by its class in `layer_class.py`; then `basis` says "by class".
- Dimension 12 and rule 8 read `attribution_report.features_payload()`. The lab never feeds them.
- `hold_until` is 30 days after the later of: `first_decided_at`, and the date from which the missing evidence can be collected. For real
  Claude traffic that is the day the gateway first carries it. After it, the decision is `remove` with rule `hold_ended`.
- Rule 1 needs `repair.tried`: the module that failed has changed since (`repair.module_sha`), and the same dimension fails again.
- Observers: `keep` when a kept feature or a named decision reads them and they are light; otherwise rule `observer`, `remove`.

**Families**: features with the same group and the same edit zones. Best first by tokens removed alone, then each next one by what it still
removes after those chosen. Lab tokens are used only to order and to find copies.

**The waiting budget** (FR-045): `fit_budget(rows, limits)`, pure, after all rows are decided. It adds up the mean waiting of the kept features. While
the sum is over the limit `wait_p95_ms.hard`, the kept feature that saves least per millisecond goes to `hold`, with that as its reason.

**The three extra rows**: `model_router` (below); `hooks`, from the hook part of the soak, without dimension 12; `cheaper`, the whole product
against the product limits, with the money of the resource view as dimension 12. The last two can be `keep`, `fix` or `hold`, never `remove`.

**The router's row**: `static_facts.py` lists where it changes the model inside a conversation. Its cost side needs prices: cache write on
the new model for the whole prompt, less the cache read on the old one, plus output with the lost thinking. `router_cost.py` computes it for the
median session of research.md section 6 from the price table, marked `estimated`. `build.py` puts the result into the row.

## Output

- `build.py --run <dir> --out docs/scorecard/<date>-scorecard.md` writes the published table, one line per feature with decision, rule and reason, and
  the lists "remove", "fix" and "hold until". It refuses a run with `instrument_ok: false`.
- The same command writes `scorecard_data.json` (shipped): the lab dimensions with `module_sha`. A changed module makes the row `stale`. It reads
  the file it is about to replace, keeps each `first_decided_at`, and sets `repair.tried` where a failed module has changed.
- `GET /api/v1/scorecard` and `/api/v1/scorecard/<feature>`: shipped lab data joined with live verdicts. `cheaper scorecard [feature] [--decision
  keep|fix|remove|hold] [--json]`.
- A locked feature is refused by `PUT /api/v1/features/<id>` for `on`, with the reason. Shadow stays allowed.

## Removal

1. `build.py --removal-list` writes `docs/scorecard/<date>-removal-list.md`: feature, reason, evidence, files, tests and documents that go.
2. The owner approves that file by name. The approval is copied into each `RemovalMarker`.
3. One commit per family removes module, tests, catalog row, class facts and documents, adds the marker, and runs `scripts/gen_layer_class.py`.
4. Reports keep showing old history under the old name with "removed".

## Must be tested

Each of the nine rules, and each pair where two could match. A `proposed` limit never fails a row. A lab-only row is never "keep". A hold that
has ended. A second build keeps the first date and notices a repair. The waiting budget with one feature too many. The verdict policy file and
`POLICY_V` are unchanged. The published table has exactly the features of the registry plus three rows.
