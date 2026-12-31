# Feature Specification: Script runs on the cheapest model

**Feature**: `016-script-runs-cheapest` | **Created**: 2026-12-29 | **Status**: Built (T001 to T007); reviewed at high effort, at max effort and by Fable 2026-12-30; plugin 0.5.46 installed and read back on the owner's Mac 2026-12-30 (T009 not finished); not accepted yet: SC-001 and the first half of SC-003 have no result, SC-008 is open (acceptance tests, desktop app, npm)
**Input**: owner, 2026-12-29 (quoted under Why). Numbers and sources: [research.md](research.md).

## Who, what, when, where, how, why

- **Who.** Owner of the work: the thread "script runs on cheapest model" on the alignment board. Users: everyone who installs Cheaper and uses Claude Code. Reviewers: see "Reviews".
- **What.** When the session's model would run a script (test, build, gate, any command with real output) or read what a script printed, it hands that to a helper agent on the vendor's cheapest model. The helper runs the exact commands and answers pass or fail, counts, failing names, first error lines and the log path. A switch in the Features list, on by default, turns this off.
- **When.** From the start of a session, and at the next prompt when the switch changes while a session runs. The next prompt of a resumed or compacted session counts too.
- **Where.** This repository only: the Claude Code plugin, the installer and one registry row. Files are in [plan.md](plan.md). The desktop and web apps draw the row from `GET /api/v1/features`; their source does not change.
- **How.** Cheaper installs one agent file and one short instruction. No request is changed in the gateway: **zero lines of `cli/assets/gateway/app/app.py` and `cli/assets/gateway/app/router.py` change** (hard rule 1 of the alignment board holds trivially).
- **Why.** The owner's words: "if a script is being called or a readback on a script is being done by AI, that is using the cheapest possible model", not the chat's active model; "a new feature in cheaper and turned on by default"; "a toggle option, just like all the other feature toggles"; "in Claude, we already have a rule in place that allows for us to use Haiku 4.5, to be able to run the script and get readback". Test scripts and pass or fail readback are included. Script output read in the session is written to its cache at the session model's price and read again on every later turn; a helper pays that once at the cheapest price.

**In scope**: the agent, the instruction, the switch, both install paths (plugin and plain `cheaper install`), docs, release steps.
**Out of scope**: changing the model of a request in the gateway; Codex, Cursor, Grok, Gemini and API-only users (see "Support per harness"); a saving figure; plan gating (`tier=None`); any hook at a tool call; scripts that a helper agent of the session runs as part of its own task (the instruction is for the session, FR-008).
**Must not be touched**: `app.py`, `router.py`, `model_switch.py`; the rest of `context/router-policy.md`; the user's own agents and rules.

## Current state (read on `origin/dev`, 2026-12-29)

- Nothing in Cheaper hands script runs to a cheaper model. The plugin has three agents (`router-triage`, `router-solver-sonnet`, `router-solver-opus`), each told never to be chosen unasked.
- The gateway chooses a model per human turn. A turn that only carries a tool result keeps the model, on purpose (`routable_text` in `router.py`; spec 007 FR-018).
- Spec 007 FR-019 forbids default-installed text that asks for a smaller model without proof D. `cli/test/loss_policy_text.test.js` enforces it. This feature needs a recorded exception.
- The plugin's `thrift.js` reads feature switches. A plain `cheaper install` does **not** install the plugin; it wires `cat router-policy.md`, which knows no switches. A plugin-only feature would therefore miss default installs.
- `idle_thread_advisor` and `rule_compact` are the two existing default-on switches; both have an entry in `docs/release/feature-exceptions.json`.
- A row in `features.py` does not by itself follow the kill switch or treat a blank variable as "no choice". For a two-state row, `_state_of` and the `source` line of `describe()` do both only where the id is `rule_compact`.
- Nothing stops a plain `cheaper install` on a Mac that already has the plugin: `installHook` and `installAgents` then add the standalone copies beside it.
- Two existing tests pin the exact session-start text of the plugin: `cli/test/thrift_hooks.test.js` (`STARTED`) and `cli/test/rule_diet_hook.test.js`.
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
5. **Given** a session that got the instruction and was then closed, **When** the switch is turned off and the session is resumed, **Then** its next prompt carries the withdrawal, because the old instruction is still in its history. The same holds after a compaction.

### User Story 3 - It works after a plain install (Priority: P1)

**Why this priority**: people run `cheaper install` and expect the feature. **Independent test**: `cheaper install` into a temporary home, then the wired commands.

1. **Given** a home without the plugin, **When** `cheaper install` runs with its default parts, **Then** the agent file exists and the settings hold one session-start and one prompt command that print the instruction.
2. **Given** that install, **When** the plugin is added, **Then** the standalone commands, their copied file, their state file and the standalone agent copy are removed, and one session gets the instruction once.
3. **Given** a home with the plugin on, **When** a plain `cheaper install` runs after it, **Then** the standalone hook says nothing and one session still gets the instruction once. With the plugin installed but disabled, the standalone hook does the work.
4. **Given** either install, **When** `cheaper uninstall` runs, **Then** neither the files, the commands nor the state file is left, and other hooks and agents are unchanged.

### Edge cases

- The session already runs on the cheapest tier, or cannot start an agent (denied by settings, or at the nesting limit): it runs the command itself.
- The user's own instructions name another agent for this work: that one is used, not both.
- The helper is refused a permission: it stops and says which command was refused. It does not try another way.
- The command never ends (a server, a watcher): not handed over; the helper has no way to keep it.
- The command runs longer than one shell call of the helper may take: it goes on in the background and the helper repeats its wait. If it cannot wait to the end, it answers `UNKNOWN`, "had not ended", with the log path; a helper that the session started in the foreground stops the run with that answer. Reading the log later is a new hand-over. If the run was cut short, its log ends with `[killed]` or has neither an exit code nor a final summary, and the answer is `UNKNOWN` again, not `PASS`.
- The helper does not see the user's instruction files (FR-001). A rule the command must follow has to be in the hand-over, and the instruction says so.
- The state cannot be written, or the event has no session id: no instruction is given, because it could not be withdrawn (FR-008). The rest of the hook output is unchanged.
- `node` is not on the path that Claude Code gives its hooks: after a plain install the two new commands fail without stopping anything, and the policy still arrives. The plugin and rule compaction already have the same need.
- A session is forked: the fork has a new id and no record. Forked after the switch was turned off, it gets no withdrawal. Forked from a session that was withdrawn from, with the switch on again, it does not get the instruction back, because Claude Code leaves out the repeated start text there too. Known limits, named in the feature doc.
- The log is larger than the helper can read: it reads the end and searches for error lines, and says it read only a part.
- The result cannot be read or the command never ran: it answers `NOT RUN` or `UNKNOWN`, never PASS.
- The features file is damaged: the switch reads off, as for the other switches.
- Provider is Bedrock, Google Cloud or Foundry: `haiku` means Haiku 4.5 there. It is still the cheapest tier, but the gain is smaller (research, table 3).

## Requirements

### Agent and instruction

- **FR-001** Cheaper MUST ship the Claude Code agent `cheaper-script-runner`: `model: haiku`, `effort: low`, `tools: Bash, Read`, `omitClaudeMd: true`.
- **FR-001a** The instruction MUST name the agent as that install lists it: `adaptive-model-router:cheaper-script-runner` from the plugin (Claude Code puts the plugin's name before a plugin agent), `cheaper-script-runner` after a plain install. One text, with the name as its only variable part.
- **FR-002** The agent's body MUST say: run exactly the given commands in the given folder; start each one in the background of the shell tool with its longest time limit and add nothing to it apart from a `cd` to the given folder, so that the whole output goes to a log outside the repository that ends with the command's own exit code, and nobody is asked for a permission that the command alone does not need; where the shell tool has no such option, call the command directly; wait for the end, also when it takes longer than one shell call, or answer UNKNOWN with the log path; read what is needed, and say so when only a part was read; answer PASS, FAIL, NOT RUN or UNKNOWN per command with exit code, counts, failing names, the first error lines as printed and the log path; PASS only for a run that reached its end with exit code 0 and no failure in its output; UNKNOWN for a log that has neither an exit code nor a final summary; never diagnose, never edit a file, never retry in a loop, never report as passed something not read.
- **FR-003** The agent's description MUST NOT ask to be chosen by itself: it is used when Cheaper's script-runner line is in the session or the user asks. This is what makes "off" real while the file stays installed.
- **FR-004** The instruction MUST be at most 800 characters and MUST say: hand over script runs and readback; give exact commands and folder; pass on any rule the run must follow; do not also run or read them; keep it here when the output is under about 8 KB, when already on the cheapest tier, when no agent can be started, when the command does not end by itself, or when the user's instructions name another agent for it; a failure comes back to this session to find and fix; nothing that already runs without a model is handed to one.
- **FR-005** "Cheapest" MUST NOT be a versioned model id in plugin files. The agent uses the alias `haiku`; a test MUST tie it to the price catalog: `representative.anthropic.cheap` is of the haiku family, and no other Anthropic model that may be routed to has a lower input or output price.

### Switch

- **FR-006** The registry MUST hold `script_runner` (label "Script runs on the cheapest model", variable `CHEAPER_SCRIPT_RUNNER`, states off and on, default `on`, `tier=None`, live and wired, in `CLIENT_SIDE`). Its text MUST say Claude Code only, that it covers the main session and not work already given to another agent, that no saving is measured, and that the instruction can be ignored by the model.
- **FR-007** The hook and the registry MUST show the same state (`on` or `off`) for every case, by the rule that `rule_compact` followed on 2026-12-29 (since `893b8fc4` a damaged file beats its variable too, which is not the case here): the kill switch `CHEAPER_LAYERS_DISABLE` means off; then a stored `on` or `off`; then the variable, where a blank one is no choice; then the Quality profile, which holds it off (only when its `members` is a plain object, as the registry reads it); then on. No file means the default. A damaged file (unreadable, not UTF-8, another version, `overrides` missing or not a plain object, a stored word that is neither on nor off) means off unless the variable says otherwise.
- **FR-008** While on, the instruction MUST be given once at each session start (startup, resume, clear, compact, fork), and once at the next prompt when the switch was turned on in a running session or the hook saw no start. Once off, a session that was given the instruction and not yet the withdrawal MUST get one withdrawal line of at most 160 characters at its next prompt, once, also when it was resumed or compacted in between. `startup` and `clear` forget an earlier hand-out, since their context is empty. A session that holds a withdrawal and is resumed with the switch on again MUST get the instruction at its next prompt and not at the start, because Claude Code leaves out a start text that the resumed conversation already holds. An event inside an agent of the session (it carries an `agent_id`) gives nothing and changes no record.
- **FR-008a** The instruction MUST be given only after the record of it was written. Without a session id or a writable state folder it is not given. The withdrawal is given even when its record cannot be written.
- **FR-009** With the switch off from the start, the hook output MUST be byte-for-byte what it is without this feature.

### Install

- **FR-010** A plain `cheaper install` MUST install the agent and a toggle-aware hook; while the plugin is enabled in Claude Code's settings only the plugin's copy may act, whichever was installed last. Running it again MUST add no second entry. `status`, freshness and `uninstall` MUST know both.
- **FR-011** The instruction text and the switch reader MUST exist once, in one file used by both install paths. If that file is missing, the plugin's other hook text MUST still be given.
- **FR-012** The standalone hook's state MUST hold only a digest of the session id and on or off, keep the newest 50 sessions and be written with mode 0600. The state file, the copied hook file and the agent file MUST each be listed in `stores.json`. A failure inside the hook MUST print nothing and exit 0.

### Honesty and records

- **FR-013** No saving figure, row or claim MUST be shown for this feature. The helper's calls already appear in Cheaper's per-model counts as subagent calls; that stays as it is.
- **FR-014** The exception to spec 007 FR-019 MUST be recorded with the owner's words in `docs/quality/text-for-the-model.md`, spec 007 and `docs/release/feature-exceptions.json`, and the text test MUST scan the instruction (today it scans a fixed list that would miss it) and allow it by name for the pattern `smaller_model` only. No other text gets an exception: the agent's description, the plugin's description and every other scanned text MUST still match no pattern. The patterns MUST NOT be weakened.
- **FR-015** The plugin's description in `plugin.json` MUST name the helper agent, that it runs by default, and the switch `script_runner`, in words that match no pattern of FR-014.
- **FR-016** `app.py` and `router.py` MUST be unchanged by this feature.

## Support per harness

| Harness | This version | Evidence |
|---|---|---|
| Claude Code | full | agent fields and model order read in its documentation; the hand-off, the helper's tools and its tier seen with the real client and a stand-in model; a model that chooses to hand off is task T008 |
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
- **SC-005** A plain `cheaper install` into an empty home gives the instruction exactly 1 time per session start; with the plugin added after it, or before it, still 1 time.
- **SC-006** The helper's first call holds under 50,000 input tokens in the live run. At 100,000 or more the hand-off can cost more than it saves (research, table 3).
- **SC-007** `git diff` of the finished feature shows 0 changed lines in `app.py` and `router.py`.
- **SC-008** After release, the installed CLI, plugin, gateway and desktop app each report the new version and the row `script_runner`; each readback is recorded or marked `unverified`.

## Acceptance criteria

Accepted when SC-001 to SC-008 each have a recorded result. SC-008's npm part may stay `blocked: owner` ([tasks.md](tasks.md), T011).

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
| A user's own agent of the same name | the name carries the `cheaper-` prefix. An install writes over a file of that name and an uninstall removes it, as for the three agents today |
| The helper breaks one of the user's rules, which it does not see | the instruction asks for the exact command and any rule the run must follow; the helper runs nothing else |
| The answer arrives late, because agents start in the background | the helper's answer comes back as a message; the instruction forbids running the same command meanwhile. T008 records it |

**Rollback**: switch off (at once), or `cheaper install` of the earlier version. No data changes.

## Reviews

| Pass | Result |
|---|---|
| Author's own analysis, 2026-12-29 | [analyze.md](analyze.md) |
| High review, 2026-12-30, by a reviewer who did not write the spec (Claude Opus 5.6, high) | ran on `224eec41`, source read at `789c2a48` and `e823240b`; findings and fixes in [reviews/high-checklist.md](reviews/high-checklist.md). It read documents and source; it ran no test and no live session |
| Max review after the first build, 2026-12-30, by a reviewer who wrote neither the spec nor the code (Claude Opus 5.6, max) | ran on `400c09ba`; findings and fixes in [reviews/max-checklist.md](reviews/max-checklist.md). It ran no test suite itself. The CLI and the gateway tests passed in CI at `aae67d14`, with its fixes in. [reviews/mutations.js](reviews/mutations.js) ran later, at `960dc9d4`: 23 of 23 planted faults killed |
| Fable review of the gap between spec, source and results, 2026-12-30, by a reviewer who wrote neither and is not the max reviewer (Claude Fable 5.2) | ran on `c6f778ba`; findings F1 to F7 and their fixes in [reviews/fable-checklist.md](reviews/fable-checklist.md). It ran no test suite and no live session; CI was read by test name at `fe175fcd`. Its one source change is M12 of the max review, in plugin 0.5.39. Open after it: the installed copy was older than the max review's fixes (F1; plugin 0.5.46 with those fixes was installed later the same day, see T009), and SC-001 and half of SC-003 have no result, which is still so. M11 of the max review was fixed later that day; M16, older than this feature, is not fixed |
| Warrior pass | **not run**. The Fable review advises against it for this spec, with the reason in its checklist (line Z4); the coordinating thread decides |

## Not verified

- No session with a real model has chosen to hand off, with the switch on or off (SC-001, SC-003). The hand-off itself was seen with the real client and a stand-in model: the helper's request went out on the Haiku tier with the tools Bash and Read and without the user's instruction files, also through a sandbox gateway. All savings are calculated from list prices.
- The helper with the body that ships (plugin 0.5.46) ran only when named by hand, from a desktop session on macOS: 6,622 to 6,637 input tokens in the first call, 3 of 3 planted failures named. Not verified: the same after a session chose it, on another system, or in a plain install with a real model.
- A run longer than one shell call was seen once, at eleven minutes: the helper's waits moved to the background after three minutes each and its first answer was `UNKNOWN` with the log path, never `PASS`. When the run ended it replaced that answer with the true result (FAIL, exit 1, 3 of 3 names).
- Whether a `cd` in front of a command changes what permission is asked for (FR-002).
- Behaviour on Bedrock, Google Cloud and Foundry. `haiku` is Haiku 4.5 there, which Claude Code's documentation does not list among the models with effort levels; what `effort: low` then does is not stated.
- `omitClaudeMd` on Claude Code older than 2.1.271 (the documented first version; an unknown field is documented as ignored, so the helper would start large there).
- How a permission question of the helper looks in a session that a person watches (T008). The helper's request held Bash and Read in the wiring runs, and the max review saw, without a window, which ways of calling a command ask for a permission.
- A resumed session keeps its session id, and the start hook runs inside an agent when that agent's context is compacted, with the session's id and an `agent_id`. Both were seen in Claude Code 2.1.346 without a window (headless); the desktop app, an interactive terminal and older versions were not tested. The withdrawal after a resume rests on the first, FR-008's last sentence on the second.
- A plugin switched on or off for one project only: the standalone hook reads the user settings, so such a project can get two lines or none. Known limit.
- A told session with a real model that is closed, switched off and resumed; the withdrawal was seen with a stand-in model only (T008).
- A session with a real model whose requests go through the Cheaper gateway. With a stand-in model, both helper requests left a sandbox gateway on the Haiku tier.
- The installed copy on the owner's Mac is plugin 0.5.46, the source version at the install. Not verified there: the clean-install acceptance tests (a remote run failed because the browser was missing on that machine; a rerun is queued, result unknown), the line in a real new session (the installed hook, called directly, gave it once), and that `code_sha` changed (the earlier value was not noted).
- Whether another tool that reads Claude Code's settings file (Grok does) runs the plain-install hook and shows the instruction there.
- The desktop app: the installed one is still 0.4.1, without this feature's readback; a new build is queued (T010). That the new one starts is `unverified`. The Linux CI runs on `dev` that were red on 2026-12-29 were green at `fe1d0755`; why they had been red was not looked into here.
