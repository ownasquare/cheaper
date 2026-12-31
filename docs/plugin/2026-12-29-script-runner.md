# Script runs on the cheapest model (spec 016)

Spec: [`specs/016-script-runs-cheapest`](../../specs/016-script-runs-cheapest/spec.md). Switch `script_runner`, on by
default.

## What

In Claude Code, when a test, build, gate or other script has to be run, or its output read, the session is asked to hand
that to the agent `cheaper-script-runner` (the alias `haiku`, low effort, tools Bash and Read). The helper runs the exact
commands and answers `PASS`, `FAIL`, `NOT RUN` or `UNKNOWN` with the exit code, counts, failing names, first error lines
and the log path. The session's own model finds and fixes failures.

The helper starts each command in the background of Claude Code's shell tool and adds nothing to it. The tool writes the
whole output to a log outside the repository and ends it with the command's own exit code (`[exited with code 1]`, or
`[killed]` for a run that was stopped). The other ways lose something: behind a pipe (`... | tail`) the code is gone, a
failing run that is called directly comes back without the end of a long output, and a redirect needs a permission that
the command alone does not. A log with neither an exit code nor the run's own final summary is answered with `UNKNOWN`.

| Piece | File |
|---|---|
| Instruction text, switch reader, standalone hook | `cli/assets/plugin/hooks/script_rule.js` |
| Agent | `cli/assets/plugin/agents/cheaper-script-runner.md` |
| Plugin wiring | `cli/assets/plugin/hooks/thrift.js` |
| Plain install | `cli/src/install.js`, `paths.js`, `uninstall.js`, `freshness.js` |
| Registry row | `cli/assets/gateway/app/features.py` |

## Why

The owner asked for script runs and their readback to use the cheapest model, on by default, with a toggle like the
other features. Output read in the session is written to its cache at the session model's price and read again on every
later turn; a helper pays that once at the cheapest price. Figures in the spec are calculated at list price; none was
measured.

## Behaviour

- The instruction is given at each session start, or at the next prompt when the switch was turned on in a running
  session. It is at most 800 characters.
- Switched off, a session that holds it gets one withdrawal line at its next prompt, also after a resume or a compaction.
- A session that got the withdrawal and is resumed with the switch on again gets the instruction at its next prompt, not
  at the start: at a resume Claude Code leaves out a start text that the conversation already holds.
- An agent that a session starts gets nothing. Claude Code runs the start hook inside an agent when the agent's context is
  compacted; that event carries an `agent_id` and is ignored.
- It is given only after the record of it was written; without a session id or a writable state folder it is not given.
- A plain install copies the shared file to `~/.cheaper/script_rule.js`, wires it at session start and prompt, and stays
  silent while the plugin is enabled in Claude Code's user settings, or while the agent file is missing. Its state is
  `~/.cheaper/script-rule.json`: a digest of the session id and on or off, newest 50, mode 0600.
- The switch is read as the registry reads it: kill switch `CHEAPER_LAYERS_DISABLE`, stored choice,
  `CHEAPER_SCRIPT_RUNNER`, Quality profile (holds it off), on. A damaged features file is off unless the variable says
  otherwise.

## Limits

- Claude Code only. The model can ignore the instruction. No saving is measured and none is shown.
- It covers the main session, not work already given to another agent.
- A fork has a new session id and no record. Forked after the switch was turned off, it gets no withdrawal. Forked from a
  session that was withdrawn from, with the switch on again, it does not get the instruction back.
- A plugin switched on or off for one project only is not seen by the standalone hook: that project can get two lines or
  none.
- Two sessions writing the state at once can lose one entry, and a 51st session drops the oldest: one repeated
  instruction, or no withdrawal for that session.
- A session without a record that is resumed with the switch on gets the instruction at the start. If its conversation
  already holds the instruction and the withdrawal (the record was lost as above, or the plugin's data folder was
  emptied), Claude Code leaves that start text out and the session stays withdrawn until its next start that is not a
  resume.
- An enabled plugin from before this feature (0.5.25 or older) keeps the plain install's hook silent and has no script
  runner itself: the Features list says on and no session gets the instruction. `cheaper install plugin` repairs it; a
  plain `cheaper install` does not, because the plugin is not one of its default parts.
- Hook and Features list read two odd features files differently: one whose `version` is `true`, and one that holds a
  bare `NaN`. The hook calls both damaged (off), the list reads them (on). Nothing in Cheaper writes such a file.
- `omitClaudeMd` needs Claude Code 2.1.271 or later. On Bedrock, Google Cloud and Foundry `haiku` is Haiku 4.5.
- The shell tool stops a background run at its longest time limit, two hours in Claude Code 2.1.346
  (`BASH_MAX_TIMEOUT_MS`). The answer is then `UNKNOWN`. The log's last line was seen in that version; older versions
  were not tested, and the helper also accepts the tool's own notice that a command ended.
- With background tasks switched off in Claude Code (`CLAUDE_CODE_DISABLE_BACKGROUND_TASKS`) the helper calls the command
  directly. The exit code stays right; of a long failing output it sees only parts of the first 30,000 characters, and
  says that it read only a part.
- With `node` not on the path of Claude Code's hooks, the two plain-install commands fail without stopping anything.
- The plugin and a plain install keep separate records. A session that was told by one and is served by the other later
  (plugin added, removed, switched on or off meanwhile) gets no withdrawal, or a second line with the other agent name.
- "Cheapest tier" is Claude Code's alias `haiku`. Its own settings for the Haiku model or for all subagents, and the
  gateway's option to upgrade requests, can point the helper at another model.
- Hook and Features list each read their own process's variables. `CHEAPER_SCRIPT_RUNNER` or `CHEAPER_LAYERS_DISABLE` set
  for only one of the two makes them differ; a choice stored on the Features tab reaches both.

## Rollback

Switch `script_runner` off (at once), or `cheaper install` of the earlier version and `cheaper gateway restart`. No data
changes.

## Results (2026-12-30), at `c273741d`

- **Gateway tests:** 485 passed, 0 failed (9 files, remote run).
- **CLI tests:** 444 of 445 passed (23 files). The one failure is `cli/test/rule_guard.test.js`, "the switch: one table
  for the two features": it asserts `DEFAULT === false` ("off until T008" of spec 014), which commit `a2453be8`
  changed to `true`. This feature touched neither that test nor `rule_guard.js`. No baseline run was made.
- **Browser test** `tests/e2e/features-tab.spec.js`: **not run**. The remote machine's gateway Python lacks `uvicorn`;
  on this Mac heavy-run found no free slot (exit 75).
- **Decide path (T007):** the feature's commits change no line of `app.py`, `router.py` or `model_switch.py`
  (`features.py` is listed by the same diff command, as the control).
- **Installed on the owner's Mac (T009):** `cheaper install cli gateway plugin` from `c273741d`; plugin 0.5.26;
  `cheaper doctor` 0 failing, 2 warnings. The active Quality profile held the switch off (source `default`); it was set
  on through `PUT /api/v1/features/script_runner` and read back as `on`, source `override`. To undo: turn it off in the
  Features tab. The installed hook gave the line once at session start and not at the next prompt, and a running
  session then received it at its next prompt.
- **Not done or not verified at that commit** (see the later sections for what followed): screenshots of the row; a live
  hand-off with its tier and start-up tokens (T008); the desktop app (T010); npm publish (T011, waits on the owner: no
  npm login or `NPM_TOKEN`); the max, Fable and Warrior reviews.

### Follow-up: the CLI's profile fixture (2026-12-30)

`cli/test/fixtures/features_payload_profile.json` held the gateway's answers from before the last registry rows (351
features against 361) and nothing compared the two files. The copy is now the gateway's file byte for byte, and
`cli/test/profile_cmd.test.js` fails when they differ. Whoever rewrites the gateway fixture
(`CHEAPER_WRITE_PROFILE_FIXTURE=1`) copies it over the CLI's in the same commit. Nothing in the product reads either.

## Results (2026-12-30), second session

- **CLI tests** at `53ca84f9`: 150 of 150 (`profile_cmd`, `profile_dashboard`, `rule_guard`). The earlier `rule_guard`
  failure is gone.
- **Screenshots of the row**, from a sandbox gateway on this source: light and dark at 1024 px and at 375 px, opened
  and compared with the neighbouring rows. The row matches them, its two-segment switch reads On, and at 375 px nothing
  scrolls sideways. Kept outside git.
- **The helper, run by name** (the installed plugin agent, started from a desktop session on a made-up 220-case suite):

  | Run | Answer against the planted truth | Model | First-call input tokens |
  |---|---|---|---|
  | passing suite | PASS, 220 of 220 | Haiku | 6,264 |
  | suite with 3 planted failures | FAIL, exit 1, all 3 names and their error lines | Haiku | 6,264 |
  | readback of a finished log | FAIL, the same 3 names | Haiku | 6,275 |

  `git status --porcelain` of the scratch repository was empty afterwards. This covers SC-002 and SC-006 for the agent's
  body of plugin 0.5.26, which was the installed one; the body changed in 0.5.32 (see the table of success criteria at
  the end). The agent was named by hand, so it does **not** show that a session chooses to hand off (SC-001).
- **Not measured in this session: SC-001, SC-003, SC-004** (SC-004 was seen later, with a stand-in model). No live headless model session could be
  run then. The longer-than-ten-minute command, the resume-after-off run, the plain-install live run and the gateway run
  of T008 were not made for the same reason. SC-005 rests on the install tests, not on a live session.
- **Seen on the way, older than this feature:** the Features tab's count sentence says 351 features while the list holds
  361. It counts the attribution rows, which leave out the ten client-side features, `script_runner` among them.

## Max review of the build (2026-12-30), plugin 0.5.32 and 0.5.34

Findings, what was fixed and what was not:
[`reviews/max-checklist.md`](../../specs/016-script-runs-cheapest/reviews/max-checklist.md). Changed: how the helper runs
a command and waits for it, the answer for a run that was cut short, the instruction after off, on again and a resume,
and no instruction for an agent of the session. With 0.5.34 a features file that holds a byte that is not UTF-8 counts as
damaged in the hook too, as it does in the Features list: off, unless the variable says otherwise.

Tests, all in CI on Linux:

- At `aae67d14`, which holds both versions, the CLI step and the gateway step passed. The gateway step asks the registry and
  the hook the same table of cases, those of 0.5.34 included.
- The nine tests added in 0.5.32 were read by name at `ca34afd2`: passed. One test failed there, in
  `rule_compact_hook.test.js`. It belongs to spec 014, had failed since `893b8fc4` and was fixed by that thread in
  `aae67d14`; while it was red, CI skipped the gateway tests.
- The browser test `tests/e2e/features-tab.spec.js`, which could not be run on the owner's machines, passed at `fe1d0755`,
  after T001 to T005: 30 of 30 (six tests in five projects).
- The planted faults (`reviews/mutations.js`) and the added tests on a Mac had not run when this section was written.
  They ran later, at `960dc9d4`, on a Mac: without a fault 40 tests and 0 red; 23 faults, 0 not killed. Result reported
  by the coordinating thread, which ran it; the Fable review recorded it and did not read the run's output.

Seen with the real `claude` program (2.1.346, headless, temporary home) and a stand-in model on localhost that answers
fixed text. This shows what reaches the model and what the shell tool gives back, not what a model would choose.

| In one session | Before | Now |
|---|---|---|
| on, off, on again, with a resume before each change | after the last resume the model has the withdrawal and no instruction; the record says told | the instruction comes back once, at the prompt |
| off; the switch goes on while an agent of the session works; the agent is compacted; next prompt | the agent has the instruction, the session never gets it | the agent has nothing, the session gets it at that prompt |
| on, off, on, off, on, on without a restart | not run | each change arrives once, at the next prompt (SC-004) |
| on, compacted, off, compacted, off, on | not run | the instruction again after the compaction, one withdrawal, nothing, nothing, the instruction |
| plain install: on, off, on, on, off, with a resume before each | not run | the same as the plugin, one line per change |

| How the helper calls a command that exits 3 (only that command allowed, 200 KB of output) | What comes back |
|---|---|
| `... \| tail -5` | the last lines, no exit code |
| directly | the exit code and parts of the first 30,000 characters; not the failure, not the summary, no file |
| with `> <log>` or `; echo "exit $?"` | a question for permission; refused where nobody can answer |
| in the background, nothing added | the whole output in a file outside the repository, last line `[exited with code 3]` |

One live run with these steps handed to the installed helper as rules (Haiku; a made-up suite of 150 seconds and 1,500
cases, three planted failures; the wait ran from a script file with the same line): FAIL, exit 1, right counts, 3 of 3
names, three tool calls, and `git status --porcelain` empty afterwards. The sentences for a shell tool without the
background option and for the tool's own notice were added after that run.

### Wiring runs with a stand-in model (2026-12-30, second session)

The real `claude` program 2.1.346, headless, temporary home, against a model on localhost that answers fixed text.

| Run | Seen |
|---|---|
| plugin, switch on | listed as `adaptive-model-router:cheaper-script-runner`; the instruction once, with that name |
| the hand-off | helper request on `claude-haiku-5-5`, tools Bash and Read only, no user instruction file in it, no instruction line in it |
| plain install | listed as `cheaper-script-runner`; instruction once; helper the same |
| off from the start | no instruction |
| one session resumed: on, off, off, on (hook of 0.5.34) | instruction, one withdrawal, nothing new, the instruction once more |
| through a sandbox gateway on this source | 5 requests reached the gateway; both helper requests left it on `claude-haiku-5-5` |

`git status --porcelain` of the scratch repositories stayed empty. This does **not** show that a model chooses to hand
off (SC-001, SC-003). The command longer than ten minutes was not run.

**Not verified:** the same in the desktop app and in an interactive terminal, apart from that live run; the helper with the
new text as its own file; a session that chooses to hand off; what the shell tool gives back on Linux and Windows (the
client was run on macOS only). On Windows no test of this feature runs at all: that CI job covers the launcher and two
parity gates. An installed copy, the owner's Mac included, changes only with the next `cheaper install`.

## Fable review (2026-12-30): spec, source and results side by side

Checklist and findings F1 to F7:
[`reviews/fable-checklist.md`](../../specs/016-script-runs-cheapest/reviews/fable-checklist.md). It read what the max
review did not see and set every promise of the spec against its recorded result. It ran no test suite and no live
session.

**CI, read by test name.** The newest run in which every step ran is the one at `fe175fcd` (plugin 0.5.35, every fix of
the max review in it): 2,598 CLI tests, 2,597 passed, 1 skipped, 0 failed; 15,962 gateway tests passed; 1,094 browser
tests passed, the 30 of `features-tab.spec.js` among them. The 25 tests of `script_rule.test.js`,
`script_rule_hook.test.js`, `script_rule_install.test.js` and of the text exception all passed. The gateway step prints
no file names, so `test_script_runner_feature.py` is covered by the step as a whole. From `41ebfd36` on, CI on `dev` is
red on tests of spec 014, one at first ("another address or key for claude: an automatic run makes no call and says
why") and five at `96b0beba`; while it is red CI skips the gateway tests and the browser suite. The same 25 tests passed
at `c6f778ba` (plugin 0.5.36), in such a run. At `017172aa` (plugin 0.5.39) the same five tests of spec 014 fail and no
other.

**The installed copy is older than the fixes (F1).** `claude plugin list` on the Mac of T009, 2026-12-30: plugin 0.5.26,
enabled; the source was 0.5.36. Everything under "Max review of the build" above is in the source only. T009 has to be
repeated from the final commit, and its readback written here.

**Decide path, repeated.** No commit since the first commit of this spec touches `app.py`, `router.py` or
`model_switch.py`; the same command lists the 016 commit for `features.py` as its control.

**Planted faults.** All 23 anchors of `reviews/mutations.js` match the source at `c6f778ba` and again after merging
`653d3941`. The run was made by the coordinating thread at `960dc9d4` (see the max review section above): 23 of 23
killed. The three faults of T005 belong to pytest and are in `reviews/mutations_t005.py`: run at `1686414b`, 3 of 3
killed, 19 tests green without them.

**One fix in the plugin (0.5.39): M12 of the max review.** The routing skill said "Three ready-made agents ship in
`agents/`" although this feature added a fourth, which the skill does not use. It now says "routing agents", and a test
in `cli/test/script_rule.test.js` holds the sentence and that the script runner is the only agent that is not a routing
agent. The test's assertions were tried outside the test runner, red before the change and green after it. In CI at
`017172aa` the new test passed, and so did the two tests of the plugin's version and content manifest.

### Where each success criterion stands

Brought up to date 2026-12-30, after the install of plugin 0.5.46 (the last two sections of this document). When the Fable
review wrote this table the installed plugin was 0.5.26; that state is in its checklist.

| | Asked | Result | Stands |
|---|---|---|---|
| SC-001 | 3 of 3 live runs go to the helper, on the Haiku tier | none: with a stand-in model the hand-off reaches the helper on the Haiku tier, and by name the helper runs on Haiku, but no session chose it; no live model run was possible | **open** (T008) |
| SC-002 | 3 of 3 planted failures named, `git status --porcelain` unchanged | 3 of 3 and an empty status with the body of 0.5.46, agent named by hand; the same earlier with the body of 0.5.26 | met, with the agent named by hand |
| SC-003 | off: 0 of 3 use the helper; hook output as without the feature | first half none; second half held by tests in CI, for starts and prompts | **half open** (T008) |
| SC-004 | one withdrawal at the next prompt, then nothing | seen with the real client and a stand-in model, plugin and plain install | met |
| SC-005 | one instruction per session start, in all three install orders | plugin alone and plain alone seen once each with the real client; the two mixed orders by install tests through real hook processes | met by tests; the mixed orders not in a session |
| SC-006 | the helper's first call under 50,000 input tokens | 6,622 to 6,637 with the body of 0.5.46; 6,264 and 6,275 with the body of 0.5.26 | met |
| SC-007 | 0 changed lines in `app.py` and `router.py` | none, repeated at `c6f778ba` | met |
| SC-008 | installed CLI, plugin, gateway and desktop app report the new version and the row | installed from `e5ba526b`: plugin 0.5.46, the row on in the gateway's features route and in the Features tab; no version readback of the CLI is recorded; the desktop app is still 0.4.1 | **open**: two T009 readbacks missing, desktop app not rebuilt (T010), npm waits on the owner (T011) |

The spec is accepted when each has a recorded result. SC-001 and the first half of SC-003 have none, and SC-008 is not
complete: **not accepted yet.**

**Not verified by this review:** the registry's side of the two odd features files (read in `features.py`, not run);
the old-plugin case of Limits (read in `install.js` and `script_rule.js`, not run); whether a `cd` in front of a command
changes what permission is asked for; the screenshots of the row, which were not opened again; everything the earlier
sections list as not verified.

## Install from `5b7276b7` (2026-12-30)

The coordinating thread installed the CLI, gateway and plugin from this commit and restarted the gateway. Read back here: plugin 0.5.43 enabled; `cheaper doctor` 0 failing, 2 warnings (both about sealing old log files); the stored switches show `script_runner` on and `rule_compact` off. T009 stays open: its acceptance tests, the `code_sha` and features-route readback and the screenshots of the installed dashboard were not done.

**Desktop install on hold** (2026-12-30): spec 014's review found one of its own fixes in `5b7276b7` incomplete, so the desktop app is not replaced from that commit. The installed app is still 0.4.1, and `rule_compact` is off. T010 waits for a newer commit.

## Install from `e5ba526b` (2026-12-30), T009 readback

The coordinating thread installed the CLI, gateway and plugin from this commit (code as CI passed it at `8294b36d`; only
docs and specs after it) and restarted the gateway. The desktop hold above is lifted. Read back here:

- Plugin 0.5.46, enabled, the source version.
- `cheaper doctor`: 0 failing, 2 warnings (both about sealing old log files), 10 ok.
- `GET /api/v1/features`: `script_runner` on and `rule_compact` off, both stored overrides; `code_sha`
  `793382424a12a343`. The value before this install was not noted, so a change of it is not shown.
- Screenshots of the installed Features tab, row and neighbours, dark and light, desktop and 375 px: opened and
  checked. The row, its badge, info button, Off/On control and reset link match the neighbouring rows; at 375 px the
  name wraps to two lines and nothing scrolls sideways. Kept outside git, in the coordinator's notes folder
  (`016-captures`).
- To undo the switch: turn it off in the Features tab.

Still open for T009: the acceptance tests (`tests/e2e/acceptance`) and the line shown once in a new session at 0.5.46
(the second is read back below).

## Checks after the install (2026-12-30), plugin 0.5.46

- **Line once, new session:** the installed `thrift.js`, run with a `startup` event and then a first prompt, a
  throwaway home holding a copy of the switch file: the line came once at the start and not at the prompt. This is the
  installed hook called directly, not a session.
- **The installed agent file and `script_rule.js`** are byte for byte the source's.
- **A session that chooses to hand off (SC-001, SC-003): still no result.** A headless `claude -p` run on the owner's
  account was refused before any model call, and one with an empty configuration folder is not logged in. Nothing was
  measured.
- **The helper, named by hand from a desktop session,** on a made-up 220-case suite that prints 11 KB:

  | Run | Answer against the planted truth | Model | First-call input tokens |
  |---|---|---|---|
  | passing suite | PASS, exit 0; said it read only the last lines, so it gave no pass count | Haiku | 6,622 |
  | suite with 3 planted failures | FAIL, exit 1, 217 and 3, all 3 names and their error lines | Haiku | 6,624 |
  | readback of a finished log | FAIL, exit 1, 217 and 3, the same 3 names | Haiku | 6,637 |

  It started both commands in the background of the shell tool, which the body of 0.5.26 did not ask for. The scratch
  repository's `git status --porcelain` was empty. A first readback, of a log that was not there, answered `UNKNOWN`.
  A tool hook told the helper to hand the run on; it said so and ran the command itself.
- **A command of eleven minutes** (`node suite.js fail 660`, by name): the helper's first answer was `UNKNOWN`, the run had
  not ended, with the log path and no counts; never `PASS`. Each of its waits moved to the background after three minutes.
  The run was not killed. When it ended the helper replaced that answer with the true one: `FAIL`, exit 1, 217 and 3,
  all 3 planted names.

One open point of spec 014, recorded at the coordinator's request and not checked here: a profile stored in the
Anthropic config folder is still not blocked for automatic runs. `rule_compact` stays off.

## A person's own command in Cheaper's hook entry (M11 of the max review, 2026-12-30)

`cheaper install` and `cheaper uninstall` removed a whole `settings.json` hook entry when one of its commands was
Cheaper's, so a command a person had added to that entry was lost. Now only Cheaper's commands leave the entry
(`withoutCheaperHooks` in `cli/src/install.js`), and the entry goes when none is left. This serves every standalone hook
removal: plain install, plugin install and uninstall (`uninstall.js` calls `dewireStandaloneHook`; unchanged). Proof:
`cli/test/script_rule_install.test.js`, "a command of the person's own inside one of Cheaper's entries stays". It is in
the source only: the copy installed from `e5ba526b` does not have it.


Result at `6722ba89`, on a remote Mac: the six install, uninstall, freshness and store test files of this change, 132
of 132 passed. The planted faults had not run when this was written.

## Clean-install acceptance (T009), 2026-12-31

`tests/e2e/acceptance` at `bacc2f25` (plugin 0.5.47, the M11 fix in it), on a remote Mac with the installed Google Chrome:
9 passed, 0 failed, 15 skipped. All 15 are by design, from the two `test.skip` lines of
`install-and-prove.accept.js`: four data checks and one auth check run in `desktop-light` only (5 tests × the 3 other
projects). The dashboard check, the only one that draws the page, ran and passed in all four projects (light and dark,
desktop and phone). The bare-link page is opened in `desktop-light` only, so it is not shown in the other three. This
suite checks nothing about the script runner, its hooks, its agent or the Features tab.

Screenshot review of that run (17 captures, kept outside git in the session notes folder,
`016-captures/acceptance-bacc2f25/`; sandbox data only). Dashboard, Logs and the bare link read correctly in light and
dark, desktop and phone. Two phone defects, both on screens this feature did not change, fixed in `dashboard.html` with
tests in `tests/e2e/fit.spec.js`: in Reports, the words "not covered" were printed over their card labels, and in
Monitor the Chats table reached past the screen with its right columns unreachable. The fixed screens have not been
captured again yet. It installs from the source tree into a throwaway home; it does not test the copy on the owner's Mac.
An earlier run on that machine failed because the variable that picks Chrome did not reach it (`heavy-run --env` passes it).

## Gap audit (2026-12-31)

**Read back without a login.**
- The running gateway's `code_sha` equals the fingerprint computed from the app files of the installed commit
  `e5ba526b` (`793382424a12a343`), and `GET /api/v1/features` shows `script_runner` on and `rule_compact` off, both
  stored. This replaces T009's "code_sha changed", which could not be shown because the earlier value was not noted.
  `dev` has moved since (fingerprint `634273adce5586e8`), so a new install changes the value again.
- A real desktop session with the installed plugin 0.5.46 got the script-runner line once at a start after a compaction,
  naming `adaptive-model-router:cheaper-script-runner`, and listed that agent with the tools Bash and Read. That is not a
  new session, so T009's line stays open. It says nothing about SC-001: that session was told by its own brief not to
  use the helper.

**Fixed.** Parts of FR-002, the refused-permission edge case and FR-015 had no test: two tests in
`cli/test/script_rule.test.js` and four planted faults in `reviews/mutations.js`. The changelog lacked the two phone
fixes. Spec, tasks and the blind-spot list still called M16 open or live sessions "not run".

**Left as it is, with the reason.** F4 of the Fable review (a resumed session without a record can stay withdrawn): it
needs a plain install, more than 50 sessions and a switch off and on again, and changing it moves the plugin version
under an install in progress. F3 (a features file with `"version": true` or `NaN` reads on in the list, off in the
hook): the stricter side would be `features.py`, another thread's file; nothing writes such a file.

