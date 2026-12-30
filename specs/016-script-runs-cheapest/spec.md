# Feature Specification: Script runs on the cheapest model

**Feature**: `016-script-runs-cheapest` | **Created**: 2026-12-29 | **Status**: Draft, ready to build
**Input**: owner, 2026-12-29 (quoted under Why). Numbers and sources: [research.md](research.md).

## Who, what, when, where, how, why

- **Who.** Owner of the work: the thread "script runs on cheapest model" on the alignment board. Users: everyone who installs Cheaper and uses Claude Code. Reviewers: see "Reviews".
- **What.** When the session's model would run a script (test, build, gate, any command with real output) or read what a script printed, it hands that to a helper agent on the vendor's cheapest model. The helper runs the exact commands and answers pass or fail, counts, failing names, first error lines and the log path. A switch in the Features list, on by default, turns this off.
- **When.** From the start of a session, and at the next prompt when the switch changes while a session runs.
- **Where.** This repository only: the Claude Code plugin, the installer and one registry row. Files are in [plan.md](plan.md). The desktop and web apps draw the row from `GET /api/v1/features`; their source does not change.
- **How.** Cheaper installs one agent file and one short instruction. No request is changed in the gateway: **zero lines of `cli/assets/gateway/app/app.py` and `cli/assets/gateway/app/router.py` change** (hard rule 1 of the alignment board holds trivially).
- **Why.** The owner's words: "if a script is being called or a readback on a script is being done by AI, that is using the cheapest possible model", not the chat's active model; "a new feature in cheaper and turned on by default"; "a toggle option, just like all the other feature toggles"; "in Claude, we already have a rule in place that allows for us to use Haiku 4.5, to be able to run the script and get readback". Test scripts and pass or fail readback are included. Script output read in the session is written to its cache at the session model's price and read again on every later turn; a helper pays that once at the cheapest price.

**In scope**: the agent, the instruction, the switch, both install paths (plugin and plain `cheaper install`), docs, release steps.
**Out of scope**: changing the model of a request in the gateway; Codex, Cursor, Grok, Gemini and API-only users (see "Support per harness"); a saving figure; plan gating (`tier=None`); any hook at a tool call.
**Must not be touched**: `app.py`, `router.py`, `model_switch.py`; the rest of `context/router-policy.md`; the user's own agents and rules.

## Current state (read on `origin/dev`, 2026-12-29)

- Nothing in Cheaper hands script runs to a cheaper model. The plugin has three agents (`router-triage`, `router-solver-sonnet`, `router-solver-opus`), each told never to be chosen unasked.
- The gateway chooses a model per human turn. A turn that only carries a tool result keeps the model, on purpose (`routable_text` in `router.py`; spec 007 FR-018).
- Spec 007 FR-019 forbids default-installed text that asks for a smaller model without proof D. `cli/test/loss_policy_text.test.js` enforces it. This feature needs a recorded exception.
- The plugin's `thrift.js` reads feature switches. A plain `cheaper install` does **not** install the plugin; it wires `cat router-policy.md`, which knows no switches. A plugin-only feature would therefore miss default installs.
- `idle_thread_advisor` and `rule_compact` are the two existing default-on switches; both have an entry in `docs/release/feature-exceptions.json`.
- The Quality profile holds every default-on switch off unless the user chose `on` for it.

## User Scenarios & Testing

### User Story 1 - A script run goes to the cheapest model (Priority: P1)

**Why this priority**: it is the request. **Independent test**: a Claude Code session with the plugin and a scratch repository.

1. **Given** a default install and a session on Opus or Sonnet, **When** the user asks to run a test suite whose output is over 8 KB, **Then** the session starts the helper agent with the exact commands and folder, and the transcript shows that agent's calls on the Haiku tier.
2. **Given** the suite fails, **When** the helper answers, **Then** the answer has FAIL, the exit code, the counts, the failing names, the first error lines and the log path, the helper changed no file, and the session's own model finds the cause.
3. **Given** a very small command (`git status`), **When** the session needs it, **Then** it runs in the session.
4. **Given** a log that a finished script wrote, **When** the session needs its result, **Then** the helper reads the log and gives the same short answer.

### User Story 2 - One switch, on by default, off at once (Priority: P1)

**Why this priority**: the owner asked for a toggle like every other, and constitution V needs a working off. **Independent test**: the hook scripts with a temporary home.

1. **Given** no stored choice, **When** `GET /api/v1/features` is read, **Then** the row `script_runner` is `on` with source `default`, and a new session gets the instruction once.
2. **Given** a running session that got the instruction, **When** the user turns the switch off, **Then** the next prompt carries one line that withdraws it, later prompts carry nothing, and a new session gets nothing.
3. **Given** the switch is off, **When** the user names the agent, **Then** it still runs: the user's own request is not blocked.
4. **Given** the Quality profile with no choice for this switch, **When** a session starts, **Then** the switch reads off in the list and in the hook alike.

### User Story 3 - It works after a plain install (Priority: P1)

**Why this priority**: people run `cheaper install` and expect the feature. **Independent test**: `cheaper install` into a temporary home, then the wired commands.

1. **Given** a home without the plugin, **When** `cheaper install` runs with its default parts, **Then** the agent file exists and the settings hold one session-start and one prompt command that print the instruction.
2. **Given** that install, **When** the plugin is added, **Then** the standalone commands and the standalone agent copy are removed and one session gets the instruction once.
3. **Given** either install, **When** `cheaper uninstall` runs, **Then** neither the file, the commands nor the state file is left, and other hooks and agents are unchanged.

### Edge cases

- The session already runs on the cheapest tier, or cannot start an agent (it is a subagent): it runs the command itself.
- The user's own instructions name another agent for this work: that one is used, not both.
- The helper is refused a permission: it stops and says which command was refused. It does not try another way.
- The command never ends (a server, a watcher): not handed over; the helper has no way to keep it.
- The log is larger than the helper can read: it reads the end and searches for error lines, and says it read only a part.
- The result cannot be read or the command never ran: it answers `NOT RUN` or `UNKNOWN`, never PASS.
- The features file is damaged: the switch reads off, as for the other switches.
- Provider is Bedrock, Google Cloud or Foundry: `haiku` means Haiku 4.5 there. It is still the cheapest tier, but the gain is smaller (research, table 3).

## Requirements

### Agent and instruction

- **FR-001** Cheaper MUST ship the Claude Code agent `cheaper-script-runner`: `model: haiku`, `effort: low`, `tools: Bash, Read`, `omitClaudeMd: true`.
- **FR-001a** The instruction MUST name the agent as that install lists it: `adaptive-model-router:cheaper-script-runner` from the plugin (Claude Code puts the plugin's name before a plugin agent), `cheaper-script-runner` after a plain install. One text, with the name as its only variable part.
- **FR-002** The agent's body MUST say: run exactly the given commands in the given folder; send long output to a log file and read what is needed; answer PASS, FAIL, NOT RUN or UNKNOWN per command with exit code, counts, failing names, the first error lines as printed and the log path; never diagnose, never edit a file, never retry in a loop, never report as passed something not read.
- **FR-003** The agent's description MUST NOT ask to be chosen by itself: it is used when Cheaper's script-runner line is in the session or the user asks. This is what makes "off" real while the file stays installed.
- **FR-004** The instruction MUST be at most 800 characters and MUST say: hand over script runs and readback; give exact commands and folder; do not also run or read them; keep it here when the output is under about 8 KB, when already on the cheapest tier, when no agent can be started, when the command does not end by itself, or when the user's instructions name another agent for it; a failure comes back to this session to find and fix; nothing that already runs without a model is handed to one.
- **FR-005** "Cheapest" MUST NOT be a versioned model id in plugin files. The agent uses the alias `haiku`; a test MUST tie it to the price catalog: `representative.anthropic.cheap` is of the haiku family, and no other Anthropic model that may be routed to has a lower input or output price.

### Switch

- **FR-006** The registry MUST hold `script_runner` (label "Script runs on the cheapest model", variable `CHEAPER_SCRIPT_RUNNER`, states off and on, default `on`, `tier=None`, live and wired, in `CLIENT_SIDE`). Its text MUST say Claude Code only, that no saving is measured, and that the instruction can be ignored by the model.
- **FR-007** The hook and the registry MUST agree for every case: kill switch, stored choice, variable, Quality profile, no file, damaged file.
- **FR-008** The instruction MUST be given once per session start (also after a resume, a clear and a compaction), and once at the next prompt when the switch was turned on in a running session. Turned off, one withdrawal line of at most 160 characters MUST be given at the next prompt, once.
- **FR-009** With the switch off from the start, the hook output MUST be byte-for-byte what it is without this feature.

### Install

- **FR-010** A plain `cheaper install` MUST install the agent and a toggle-aware hook; with the plugin installed only the plugin's copy may act. Running it again MUST add no second entry. `status`, freshness and `uninstall` MUST know both.
- **FR-011** The instruction text and the switch reader MUST exist once, in one file used by both install paths. If that file is missing, the plugin's other hook text MUST still be given.
- **FR-012** The standalone hook's state MUST hold only a digest of the session id and on or off, keep the newest 50 sessions, be written with mode 0600 and be listed in `stores.json`. A failure of the hook MUST print nothing and exit 0.

### Honesty and records

- **FR-013** No saving figure, row or claim MUST be shown for this feature. The helper's calls already appear in Cheaper's per-model counts as subagent calls; that stays as it is.
- **FR-014** The exception to spec 007 FR-019 MUST be recorded with the owner's words in `docs/quality/text-for-the-model.md`, spec 007 and `docs/release/feature-exceptions.json`, and the text test MUST scan the instruction (today it scans a fixed list that would miss it) and allow it by name for the pattern `smaller_model` only. No other text gets an exception: the agent's description, the plugin's description and every other scanned text MUST still match no pattern. The patterns MUST NOT be weakened.
- **FR-015** The plugin's description in `plugin.json` MUST stop saying that smaller models act only when asked, and name this one exception and its switch.
- **FR-016** `app.py` and `router.py` MUST be unchanged by this feature.

## Support per harness

| Harness | This version | Evidence |
|---|---|---|
| Claude Code | full | agent fields and model order read in its documentation; a live run is task T008 |
| Codex | none | custom agents exist in its documentation; which cheap id an account may use, and switching text off at once, are `unverified` |
| Gemini CLI | none | agents documented; not installed here, `unverified` |
| Cursor | none claimed | documentation says it also reads `~/.claude/agents`; what `haiku` means there is `unverified` |
| Grok, Copilot | none | `unverified` |
| API or keys only | none | there is no agent to hand work to; the gateway's own routing per human turn is unchanged |

The row's text says "Claude Code only". A harness is added only after a live run there shows both the hand-off and the off switch.

## Success Criteria

- **SC-001** In 3 of 3 live runs in a scratch repository (over 8 KB of output, one passing, one failing, one log readback), the run or reading happens in the helper agent, whose recorded calls are 100% on the Haiku tier.
- **SC-002** For the failing run the answer names every failing test planted (3 of 3), and `git status --porcelain` is the same before and after the helper.
- **SC-003** With the switch off, 0 of 3 of the same runs use the helper, and the hook output is identical to the recorded one without the feature.
- **SC-004** After turning the switch off in a running session, the next prompt carries the withdrawal once and 0 further lines.
- **SC-005** A plain `cheaper install` into an empty home gives the instruction exactly 1 time per session start; with the plugin added, still 1 time.
- **SC-006** The helper's first call holds under 50,000 input tokens in the live run. At 100,000 or more the hand-off can cost more than it saves (research, table 3).
- **SC-007** `git diff` of the finished feature shows 0 changed lines in `app.py` and `router.py`.
- **SC-008** After release, the installed CLI, plugin, gateway and desktop app each report the new version and the row `script_runner`; each readback is recorded or marked `unverified`.

## Acceptance criteria

Accepted when SC-001 to SC-008 each have a recorded result. SC-008's npm part may stay `blocked: owner` (below).
## Definition of done

Every task in [tasks.md](tasks.md) is ticked or listed as blocked with its owner; source, tests and docs are in the same commits on `origin/dev`; each new test was red without the change; the documents of FR-014 are written; the installed copies on the owner's Mac are read back; screenshots of the row (light and dark) were opened; what was not verified is listed in the feature doc.

## Clarifications

### Session 2026-12-29 (answered from the brief, the repository and measured prices)

- Q: Should the gateway move a single tool-result turn to the cheap model? → A: No. For Opus to Haiku 5.5 under 100,000 tokens the money would work; it costs more above that, with Haiku 4.5, and about breaks even from Sonnet. It is refused even where it pays: the model that answers a tool result also decides the next step, Haiku cannot read the earlier reasoning of another model (constitution I), and spec 007 FR-018 says a tool result never changes the model.
- Q: What is "very small"? → A: under about 8 KB (2,000 tokens) of output. Break-even for one command lies between about 800 and 4,400 tokens with Haiku 5.5; for three or more commands the hand-off pays at once.
- Q: Which model is "cheapest"? → A: the vendor's cheap representative in the price catalog, checked by a test; in Claude Code the alias `haiku`. The owner said Haiku 4.5; on Anthropic's own API the alias is now Haiku 5.5, which is ten times cheaper.
- Q: Does an on-by-default line that asks for a cheaper model break spec 007 FR-019? → A: Yes, so it is a named exception on the owner's explicit request, limited to running scripts and reading their output. The helper never judges, so the answer's quality rests on the session's model.
- Q: Should Cheaper show a saving? → A: No. What the session would have spent is not observable. The harness records which agent ran, so runs and tokens can be counted by hand in T008.
- Q: Does it touch hooks, scheduled scripts or think-ahead steps? → A: No. Nothing in this feature starts a model; free stays free.
- Q: What about the Quality profile? → A: unchanged rule: it holds default-on switches off. The feature's text says so. On the owner's Mac that profile is active, so T009 stores an explicit `on`, which is undone with one click.

## Risks and rollback

| Risk | Answer |
|---|---|
| The helper says PASS wrongly | FR-002: exit code and counts are always given; UNKNOWN is allowed; SC-002 |
| The model ignores the instruction | nothing breaks, nothing is saved; the row's text says so |
| The start-up size of the helper eats the gain | FR-001 leaves the user's instruction files out; SC-006 measures it |
| Two agents for one job on a Mac that already has such a rule | FR-004: the user's own instructions win |
| A user's own agent of the same name | the name carries the `cheaper-` prefix |

**Rollback**: switch off (at once), or `cheaper install` of the earlier version. No data changes.

## Reviews

Done in this pass: the author's own analysis ([analyze.md](analyze.md)). **Not run**: the independent high review, the max review after the first build, the Fable review and the Warrior pass; they belong to the coordinating thread.

## Not verified

- No live hand-off was run; all savings are calculated from list prices.
- The helper's real start-up size. A measuring script had printed no result when this was written.
- Behaviour on Bedrock, Google Cloud and Foundry, and `omitClaudeMd` on Claude Code older than 2.1.271 (documented as the first version that knows it).
- That the desktop app starts; and the cause of the red Linux CI runs on `dev`.
