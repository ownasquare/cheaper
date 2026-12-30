# Max review checklist: 016 script runs on the cheapest model

- **Pass**: review chain step 4 (max effort, of what was built and its test results).
- **Model and effort**: Claude Opus 5.6, max.
- **Reviewer**: an independent `spec-author-max` agent. It did not write the spec or the code.
- **Reviewed commit**: `79ab9aca` (`origin/dev` when the review started, 2026-12-30), read again after merging
  `400c09ba`. Between the two, of the files below only `thrift.js` and `features.py` changed, for spec 014.
- **Order**: this file was written before any spec or code file was read. A resumed review starts at
  the first unticked line, and redoes a ticked one only if that item changed.
- **How it was saved**: all of the reading was done before the first tick, so the ticks and findings were committed by
  section and not line by line.
- **Not run here**: test suites. The parent routes every run to a test-runner session. Small read-only
  probes of one function with a temporary home are marked `probe`.
- **Already known, not reported again**: the CLI profile fixture drift (fixed in `53ca84f9`), the
  `rule_guard.test.js` failure (fixed on `dev` by `48a2c993`).
- **With the parent, not judged here**: `tests/e2e/features-tab.spec.js`, the live run T008, the
  screenshots, desktop T010, npm T011.

Severity: P1 breaks a promise a user can see or spends money wrongly; P2 a wrong or missing behaviour
in a real but narrower case; P3 a test or doc gap; P4 wording.

## Documents

- [x] D1 `spec.md`: requirements, edge cases, success criteria, Reviews table
  - Read whole. FR-002 does not say whose exit code counts, where the log goes or how a reader knows that a run ended
    (M1, M2, M3). The start text inside an agent is under "Not verified" and has now been seen twice (M4). The status
    line and the Reviews row were older than the build (M9).
- [x] D2 `plan.md`: contracts and landing order match what was built
  - Every contract and every file of the table matches the source. The table of `step` has no row for an event of an
    agent (M4). T001 to T005 reached `dev` as planned.
- [x] D3 `tasks.md`: every task's files, test and done condition match what landed
  - Files and tests of T001 to T005 are there. No box is ticked and nothing records a red run or a planted fault (M9).
- [x] D4 `reviews/high-checklist.md`: what it settled, so it is not redone; were its findings applied
  - All of its fixes are in the documents, and the code follows them (B2, B3, B5, C3, C4, C5 were compared line by line).
- [x] D5 `docs/plugin/2026-12-29-script-runner.md`: Results are true and match the code
  - Two statements are out of date: "Not run yet", above two sections of results, and the list of open work of the
    first results section (M9). What and Behaviour match the code. Limits lack two cases (M10).
- [x] D6 the list of commits that built 016 and the files each one touched
  - No line of `app.py`, `router.py` or `model_switch.py`. Each commit carries its tests and doc.

## Source, writer and reader of each contract

- [x] S1 `cli/assets/plugin/hooks/script_rule.js` (the rule's text, conditions and output)
  - Text, switch order, table of events, state and failure path as FR-004, FR-007, FR-008, FR-008a and FR-012, except M4.
- [x] S2 `cli/assets/plugin/hooks/thrift.js` (who calls it, when, what it reads; read only)
  - Lines 125-141, 1067-1072 and 1137-1140 do what plan section 2 says. When the session token cap blocks a prompt, the
    record is written before the script step, so a withdrawal is not lost: it comes at the next prompt that passes.
    Nothing to change here: M4 is fixed in the shared file.
- [x] S3 `cli/assets/plugin/agents/cheaper-script-runner.md` (front matter, model, effort, tools)
  - Front matter as FR-001 and FR-003. The body lacks M1, M2 and M3.
- [x] S4 `cli/assets/gateway/app/features.py` (the switch and its default per plan and profile; read only)
  - Probe: registry and hook gave the same state in 7,106 of 7,106 cases (34 features files, among them damaged ones, a
    folder and an unreachable path; 19 values of the variable; 11 of the kill switch; 1,848 on and 5,258 off). Each
    reads its own process's variables (M10).
- [x] S5 `stores.json` (the switch in the Labs/Features surface)
  - It is the list of files Cheaper writes, not the switch. Rows for the hook file, the state (with its temporary
    names) and the agent are there, each with `uninstall: remove`; the installer and uninstaller do so.
- [x] S6 `cli/src/install.js` (what installs the agent file and the user-level copy)
  - As plan section 5. Older than 016: a whole settings entry goes when one command in it is ours (M11).
- [x] S7 `cli/src/paths.js` (the paths both sides use)
  - The command names the copied file in quotes, so a home with a space works; `HOME` and `CLAUDE_CONFIG_DIR` are read
    the same way by installer and hook.
- [x] S8 `cli/src/uninstall.js` (is everything installed also removed; read only)
  - Entries, hook file, state, its temporary names and the agent. Nothing to report.
- [x] S9 `cli/src/freshness.js` (is a stale or missing copy noticed)
  - Both commands, the file's content and the agent. `cheaper status` prints these rows, so FR-010 is met.
- [x] S10 the plugin version and the content manifest
  - 0.5.28 (spec 014) at `400c09ba`, 19 files. Any plugin change of this review needs the next free number.
- [x] S11 any other reader of the switch or the agent name (web tab, desktop, harness rule text)
  - Computed with grep. The tab, the desktop app and the web app draw the row from the API. `SKILL.md` counts three
    agents where four ship (M12). The gateway treats the requested model as a ceiling, so it never raises the helper's
    calls unless the operator allows upgrades (M10).

## Tests: would each fail without the change

- [x] T1 the plugin hook tests for the rule
  - Yes, except the one that passes for another reason (M5). Two halves of FR-008a and the prompt half of FR-009 have no
    test (M6, M7).
- [x] T2 the install, uninstall and freshness tests
  - Yes. That the agent and the hook are default parts is not held by a test (M8).
- [x] T3 the gateway feature and profile tests
  - Yes. The shared table has 26 cases with both answers, and pytest asks the real hook through node.
- [x] T4 the parity and contract tests (stores, profiles, content manifest)
  - Yes. `stores.test.js` installs with the plugin and cannot see the plain files; `script_rule_install.test.js` does,
    with a planted file. The two copies of the profile fixture are now compared.
- [x] T5 the test results given with the brief, read against what they cover
  - Gateway 485 of 485 and CLI 444 of 445, then 150 of 150 after the fix, at the commits named in the feature doc. They
    cover FR-001 to FR-015 apart from the gaps M5 to M8. They do not show that a session chooses to hand off (SC-001).

## Promises against proof

- [x] R1 every functional requirement: built, and named by a test that can fail
  - All built. Without a test that can fail: parts of FR-008a (M5, M6), FR-009 at prompts (M7), the default parts of
    FR-010 (M8), the positive half of FR-015 (M13). FR-016 is a diff check.
- [x] R2 every success criterion: measured, or said to be unverified
  - SC-002 and SC-006 measured on runs where the agent was named by hand. SC-005 rests on install tests, SC-007 on the
    diff. SC-001, SC-003 and SC-004 not measured (usage limit), said so in the feature doc. SC-008 is open for the
    desktop app and npm.
- [x] R3 every edge case and failure mode in the spec
  - Each has its words in the instruction or the agent, a test, or a line in Limits, except the readback of a run that
    was cut short (M2).
- [x] R4 public repository: no private name, home path or dollar amount in any 016 file
  - 21 files scanned for home and volume paths, session ids and money, with a control line: none.

## Close

- [ ] C1 every finding fixed, or listed with severity, file and line, and a failure scenario
- [ ] C2 `spec.md` Reviews table records that this pass ran
- [ ] C3 everything on `origin/dev`, read back

## Findings

Line numbers are those of `400c09ba`. "To fix" means in this review.

- **M1 (P2), to fix.** `cli/assets/plugin/agents/cheaper-script-runner.md:16-19`: nothing says that the exit code must be
  the command's own. **Failure:** the helper runs `npm run build 2>&1 | tail -40`, or trusts the notice of a shell call
  that went to the background. Both say 0 for a run that failed. If the error stands far above the part it read, it
  answers PASS: the first risk in the spec's table.
  - Probe: a script that exits 7 shows `exit 0` behind a pipe, in bash, zsh and sh.
  - One live run by this reviewer with the text as built, on a made-up suite of 225 seconds with three planted failures:
    the shell's completion notice said exit code 0 and the suite had exited 1. The helper answered FAIL, exit 1, with all
    three names, because it had printed the suite's code by its own choice. No wrong answer was seen in four live runs.
- **M2 (P2), to fix.** Same file, lines 18-20: a log of a run that was cut short looks like the log of a finished one.
  **Failure:** the first group prints "400 passed, 0 failed", then the run is stopped. Claude Code's documentation says
  that a background command of a foreground helper stops when the helper ends, and that unattended sessions put a time
  limit on background commands. The helper has answered UNKNOWN, "still running"; the session later hands over the log, as
  the spec's edge case says; the next helper finds passes, no failure and no sign that the run did not end, and answers
  PASS.
- **M3 (P3), to fix.** Same file, lines 16-17: not said where the log goes. **Failure:** a log inside the repository
  changes `git status --porcelain` (SC-002, story 1.2) and can be committed. In four live runs it went outside. The
  parent had listed this as open in `blind-spots.md`.
- **M4 (P3), to fix.** `cli/assets/plugin/hooks/script_rule.js:61`, `step()`: a start event inside a helper agent is
  treated as one of the session. The high reviewer and this one, both such agents, were given the line when their context
  was compacted, although the spec, the row and the doc say main session only. **Failure:** the switch is turned on in a
  running session, an agent of that session is compacted before the next prompt, the session counts as told and never
  gets the line. Also, an agent has no prompt event, so what it was given can never be withdrawn (FR-008a).
  - Probe on the standalone hook: agent start gives the instruction, the session's next prompt gives nothing.
  - That the event carries the session's own id is inferred: the line came, so its record was written, and no state file
    has the agent's id. `agent_id` in such an event is in Claude Code's list of common fields and was not observed.
- **M5 (P3), to fix.** `cli/test/script_rule.test.js:198-199`: "a home that cannot be written gives nothing" makes
  `~/.cheaper` a file. The features file then cannot be read either, so the switch is off and nothing is given for that
  reason. **Failure:** remove the check that the record was written (`script_rule.js:130`) and the test stays green
  (probe: both versions give nothing; with the switch on by its variable the version without the check gives the line).
- **M6 (P3), to fix.** FR-008a has two halves without a test: the withdrawal that is given although its record cannot be
  written (neither hook), and the plugin's prompt that must not give the instruction then (`thrift.js:1140`;
  `script_rule_hook.test.js:98` looks at starts only). **Failure:** a change that drops either stays green.
- **M7 (P3), to fix.** FR-009, byte for byte the same output with the switch off, is compared for starts only
  (`script_rule_hook.test.js:127`). **Failure:** a stray separator at the first prompt or at the reminder goes unseen.
- **M8 (P3), to fix.** No test holds that `agents` and `hook` are default parts: the test called "default parts" names
  them itself (`script_rule_install.test.js:71`). **Failure:** take one out of `DEFAULT_KEYS` and a plain install has no
  script runner, with all tests green.
- **M9 (P3), partly to fix.** The records: all boxes of `tasks.md` are open although T001 to T007 landed; no red run and
  no planted fault is recorded, which the definition of done asks for; the feature doc says "Not run yet" above its
  results. T009 names `tests/e2e/acceptance` as its test, which checks nothing about agents or hooks.
- **M10 (P4), to fix.** The feature doc's Limits lack three cases.
  - A session that one hook told and the other serves later (plugin added, removed, switched on or off meanwhile) gets
    no withdrawal, or a second line with the other name.
  - "Cheapest tier" is Claude Code's alias: its own variables for the Haiku model or for all subagents, and the
    gateway's option to upgrade requests, can point the helper at another model.
  - A variable that is set only for the gateway, or only for Claude Code, is seen by one of them. With the kill switch
    given to the gateway alone, the list says off and sessions go on getting the line. The sibling switches do the same.
- **M11 (P4), older than 016, not fixed.** `cli/src/install.js:43-46`, used at `:80` and `:125`: an entry goes as a whole
  when one of its commands is ours. **Failure:** a person who added a command of their own to Cheaper's entry loses it at
  the next `cheaper install` or `uninstall`. Fix: filter `e.hooks`, and drop the entry only when none is left.
- **M12 (P4), not fixed.** `cli/assets/plugin/skills/adaptive-model-router/SKILL.md:156` says "Three ready-made agents
  ship in `agents/`"; since 016 there are four. Fix: "Three ready-made routing agents", with the next plugin version.
- **M13 (P4), to fix.** FR-015 asks that the plugin's description names the helper, the default and the switch. The tests
  only check that it matches no forbidden pattern. **Failure:** the sentence is dropped in a later rewording and nobody
  is told that an agent runs by default; all tests stay green.
