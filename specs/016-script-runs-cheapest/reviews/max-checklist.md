# Max review checklist: 016 script runs on the cheapest model

- **Pass**: review chain step 4 (max effort, of what was built and its test results).
- **Model and effort**: Claude Opus 5.6, max.
- **Reviewer**: an independent `spec-author-max` agent. It did not write the spec or the code.
- **Reviewed commit**: `79ab9aca` (`origin/dev` when the review started, 2026-12-30), read again after merging
  `400c09ba`. Between the two, of the files below only `thrift.js` and `features.py` changed, for spec 014. The fixes
  were made on `e3324a0a` (plugin 0.5.32) and, for M15, on `73ae61ff` (0.5.34).
- **Order**: this file was written before any spec or code file was read. A resumed review starts at
  the first unticked line, and redoes a ticked one only if that item changed.
- **How it was saved**: all of the reading was done before the first tick, so the ticks and findings were committed by
  section and not line by line.
- **Not run here**: test suites. The parent routes every run to a test-runner session. Small read-only
  probes of one function with a temporary home are marked `probe`. "Seen with the real client" means the `claude`
  program with a temporary home and a stand-in model on localhost that answers fixed text: it shows what reaches the
  model, and nothing about what a model would choose.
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
  - Text, switch order, table of events, state and failure path as FR-004, FR-007, FR-008, FR-008a and FR-012, except M4 and M14.
- [x] S2 `cli/assets/plugin/hooks/thrift.js` (who calls it, when, what it reads; read only)
  - Lines 125-141, 1067-1072 and 1137-1140 do what plan section 2 says. When the session token cap blocks a prompt, the
    record is written before the script step, so a withdrawal is not lost: it comes at the next prompt that passes.
    Nothing to change here: M4 and M14 are fixed in the shared file.
- [x] S3 `cli/assets/plugin/agents/cheaper-script-runner.md` (front matter, model, effort, tools)
  - Front matter as FR-001 and FR-003. The body lacks M1, M2 and M3.
- [x] S4 `cli/assets/gateway/app/features.py` (the switch and its default per plan and profile; read only)
  - Probe: registry and hook gave the same state in 7,106 of 7,106 cases (34 features files, among them damaged ones, a
    folder and an unreachable path; 19 values of the variable; 11 of the kill switch; 1,848 on and 5,258 off). Each
    reads its own process's variables (M10).
  - Repeated on `73ae61ff`, because `893b8fc4` (spec 014) had changed the registry's reader: the same. A second grid, 23
    files that are odd at the level of bytes, gave M15. After its fix two differences are left, `"version": true` and a
    bare `NaN`: on in the registry, off in the hook. Nothing writes such a file.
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
  - CI at `af111fbb`, read by name: 2,597 CLI tests, 2,595 passed, among them the nine new ones; one skipped; one failed,
    `rule_compact_hook.test.js:173`, the same as at `e3324a0a` before the fixes and first at `893b8fc4`. Not 016's: for
    `"overrides": []` the idle-chat advisor's reader (`thrift.js:180` at `73ae61ff`) said on and the guard's said off. Its
    own thread fixed it in `aae67d14`. While it was red, CI skipped the gateway tests and the browser suite.
  - CI at `ca34afd2`, with M15: 2,598 tests, 2,596 passed, among them the shared table with its new cases and the check of
    the plugin's digest; the same one failed.
  - CI at `aae67d14`, with everything of this review: the CLI step and the gateway step passed. The browser suite was
    still running when this was written.
  - The browser test that the parent could not run on its machines passed in CI at `fe1d0755`, after T001 to T005: 30 of
    30. The Windows job runs no test of this feature.

## Promises against proof

- [x] R1 every functional requirement: built, and named by a test that can fail
  - All built. Without a test that can fail: parts of FR-008a (M5, M6), FR-009 at prompts (M7), the default parts of
    FR-010 (M8), the positive half of FR-015 (M13). FR-016 is a diff check.
- [x] R2 every success criterion: measured, or said to be unverified
  - SC-002 and SC-006 measured on runs where the agent was named by hand. SC-005 rests on install tests, SC-007 on the
    diff. SC-001, SC-003 and SC-004 not measured (usage limit), said so in the feature doc. SC-008 is open for the
    desktop app and npm. What SC-004 asks was seen during this review with the real client and a stand-in model.
- [x] R3 every edge case and failure mode in the spec
  - Each has its words in the instruction or the agent, a test, or a line in Limits, except the readback of a run that
    was cut short (M2).
- [x] R4 public repository: no private name, home path or dollar amount in any 016 file
  - 21 files scanned for home and volume paths, session ids and money, with a control line: none.

## Close

- [x] C1 every finding fixed, or listed with severity, file and line, and a failure scenario
  - Fixed in `af111fbb` (plugin 0.5.32): M1 to M8, M10, M13, M14 and the documents of M9; in `ca34afd2` (0.5.34): M15.
    Listed with the fix, not made here: M11, M12, M16 and the rest of M9.
- [x] C2 `spec.md` Reviews table records that this pass ran
- [x] C3 everything on `origin/dev`, read back
  - `af111fbb` and `ca34afd2` were read back from `origin/dev`, each with its plugin version and the digest computed from
    the files. Still to run by the coordinating thread: `mutations.js` in a throwaway copy.

## Findings

Line numbers are those of `400c09ba`. "Fixed" means in this review, in plugin 0.5.32 where a plugin file changed. Each
fixed finding has a test and a planted fault of the same number in [mutations.js](mutations.js), except the documents
(M9, M10). M15 is in plugin 0.5.34.

- **M1 (P2), fixed.** `cli/assets/plugin/agents/cheaper-script-runner.md:16-19`: long output goes "to a log file", and
  nothing says whose exit code counts. Every way that is open to the helper loses something. Seen with the real client's
  shell tool, default permission mode, only `node suite.js` allowed, 200 KB of output, exit 3:
  - `... | tail -5`: the last lines as a normal result, no exit code. **Failure:** `npm run build 2>&1 | tail -40` fails,
    the error stands above the part that was read, the answer is PASS: the first risk in the spec's table.
  - Called directly: the exit code and parts of the first 30,000 characters. **Failure:** the failing names and the
    summary near the end are not there, and no file is named.
  - `> <log> 2>&1`, inside or outside the repository, and `; echo "exit $?"`: a question for permission. **Failure:** a
    user who allowed `npm test` is asked at every hand-over, and where nobody can answer the run is refused.
  - The background option with nothing added: the whole output in a file outside the repository, last line
    `[exited with code 3]`, no question. That is the fix, with a wait for that line; the wait was allowed in a helper
    that runs in the foreground and in one that runs in the background.
  - With background tasks switched off in Claude Code the shell tool has no such option, and naming it is an error. The
    text then says to call the command directly: the code is right, a long failing output is cut, and the helper says so.
  - Two live runs by this reviewer, Haiku. With the text as built, a suite of 225 seconds with three planted failures:
    FAIL, exit 1, all three names, because the helper printed the code by its own choice; the shell's completion notice
    said 0. With the new steps handed over as rules, a suite of 150 seconds and 1,500 cases, three planted failures: FAIL,
    exit 1, right counts, all three names, three tool calls. Its wait ran from a script file with the same line, and the
    sentences for a missing option and for the tool's own notice came later. No wrong answer was seen in five live runs.
- **M2 (P2), fixed.** Same file, lines 18-20: a log of a run that was cut short looks like the log of a finished one, and
  "still running" is not always true. **Failure:** the first group prints "400 passed, 0 failed", then the run is
  stopped; the session later hands over the log, as the spec's edge case says; the next helper finds passes, no failure
  and no sign that the run did not end, and answers PASS.
  - Seen with the real client: a helper that was started in the foreground is told that its answer stops the run, and the
    log then ended with `[killed]`; so did the log of a run that reached the tool's time limit. A helper in the
    background is called again when the run ends, and the session is told that the first answer may be interim.
  - Fix: no answer before the end; UNKNOWN for a log that ends with `[killed]` or has neither an exit code nor a final
    summary; PASS only for a run that reached its end.
- **M3 (P3), fixed.** Same file, lines 16-17: not said where the log goes. **Failure:** a log inside the repository
  changes `git status --porcelain` (SC-002, story 1.2) and can be committed. In four live runs it went outside. The
  parent had listed this as open in `blind-spots.md`.
  - Fix: the shell tool's own log, which is outside the repository. The helper writes no file itself.
- **M4 (P3), fixed.** `cli/assets/plugin/hooks/script_rule.js:61`, `step()`: a start event inside a helper agent was
  treated as one of the session. The high reviewer and this one, both such agents, were given the line when their context
  was compacted, although the spec, the row and the doc say main session only. **Failure:** the switch is turned on in a
  running session, an agent of that session is compacted before the next prompt, the session counts as told and never
  gets the line. Also, an agent has no prompt event, so what it was given can never be withdrawn (FR-008a).
  - Seen with the real client (Claude Code 2.1.346, headless, stand-in model): the start event after a compaction inside
    an agent has `source: compact`, an `agent_id`, an `agent_type` and the session's own id. With the plugin as built the
    agent's next request held the line, the session's next request did not, and the record said told.
  - Fix: an event with an `agent_id` gives nothing and leaves the record. `agent_type` alone is not enough: a session
    started as an agent has one too (Claude Code's documentation).
- **M5 (P3), fixed.** `cli/test/script_rule.test.js:198-199`: "a home that cannot be written gives nothing" makes
  `~/.cheaper` a file. The features file then cannot be read either, so the switch is off and nothing is given for that
  reason. **Failure:** remove the check that the record was written (`script_rule.js:130`) and the test stays green
  (probe: both versions give nothing; with the switch on by its variable the version without the check gives the line).
- **M6 (P3), fixed.** FR-008a has two halves without a test: the withdrawal that is given although its record cannot be
  written (neither hook), and the plugin's prompt that must not give the instruction then (`thrift.js:1140`;
  `script_rule_hook.test.js:98` looks at starts only). **Failure:** a change that drops either stays green.
- **M7 (P3), fixed.** FR-009, byte for byte the same output with the switch off, is compared for starts only
  (`script_rule_hook.test.js:127`). **Failure:** a stray separator at the first prompt or at the reminder goes unseen.
- **M8 (P3), fixed.** No test holds that `agents` and `hook` are default parts: the test called "default parts" names
  them itself (`script_rule_install.test.js:71`). **Failure:** take one out of `DEFAULT_KEYS` and a plain install has no
  script runner, with all tests green.
- **M9 (P3), partly fixed.** The records: all boxes of `tasks.md` are open although T001 to T007 landed; no red run and
  no planted fault is recorded, which the definition of done asks for; the feature doc says "Not run yet" above its
  results. T009 names `tests/e2e/acceptance` as its test, which checks nothing about agents or hooks.
  - Fixed: the feature doc, and a script for the planted faults of T001, T002 and T004. T005's three faults were checked
    by a probe in memory: with the id taken out of the hook-read switches 3 of 26 cases are wrong, and the tests name the
    exception entry and `CLIENT_SIDE` literally. Left to the coordinating thread: the boxes, and the record of the run.
- **M10 (P4), fixed.** The feature doc's Limits lack three cases.
  - A session that one hook told and the other serves later (plugin added, removed, switched on or off meanwhile) gets
    no withdrawal, or a second line with the other name.
  - "Cheapest tier" is Claude Code's alias: its own variables for the Haiku model or for all subagents, and the
    gateway's option to upgrade requests, can point the helper at another model.
  - A variable that is set only for the gateway, or only for Claude Code, is seen by one of them. With the kill switch
    given to the gateway alone, the list says off and sessions go on getting the line. The sibling switches do the same.
- **M11 (P4), older than 016, fixed 2026-12-30 after the pass** (test in `cli/test/script_rule_install.test.js`; planted
  fault "M11 a shared entry goes whole" in mutations.js). `cli/src/install.js:43-46`, used at `:80` and `:125`: an entry goes as a whole
  when one of its commands is ours. **Failure:** a person who added a command of their own to Cheaper's entry loses it at
  the next `cheaper install` or `uninstall`. Fix: filter `e.hooks`, and drop the entry only when none is left.
- **M12 (P4), not fixed.** `cli/assets/plugin/skills/adaptive-model-router/SKILL.md:156` says "Three ready-made agents
  ship in `agents/`"; since 016 there are four. Fix: "Three ready-made routing agents", with the next plugin version.
- **M13 (P4), fixed.** FR-015 asks that the plugin's description names the helper, the default and the switch. The tests
  only check that it matches no forbidden pattern. **Failure:** the sentence is dropped in a later rewording and nobody
  is told that an agent runs by default; all tests stay green.
- **M14 (P2), fixed; reported by the coordinating thread, repeated here.** `script_rule.js:64`, `step()`: a session that
  got the withdrawal and is resumed with the switch on again was given the instruction at the start. Claude Code leaves
  out a start text that the resumed conversation already holds, the record said told, and no later prompt gave it.
  **Failure:** off, on again, resume: the switch shows on and the session stays withdrawn for good.
  - Seen with the real client, over two rounds of off and on: request `... OFF, question` with the record at told.
  - What is left out is only a text that is the same as an earlier one, and only at a resume: a different start text
    arrives, the same text after a compaction arrives, and the same line at a prompt arrives every time.
  - Fix: with such a record a resume gives nothing and the next prompt gives the line. Seen with the real client over the
    same two rounds: it arrives once each time and is not repeated.
- **M15 (P4), fixed.** `script_rule.js:45`, `isOn()`: Node's own `utf8` read puts a stand-in character for a byte that is
  not UTF-8 and goes on; the registry calls such a file unreadable (its row says so since `893b8fc4`). **Failure:** a
  features file is saved as Latin-1 or cut in the middle of a character: the Features tab shows the switch off and every
  session goes on getting the instruction, against FR-007.
  - Fix: the strict read that rule compaction has. Two cases and a control are in the shared table that both languages
    read, with the bytes written the same way by both.
- **M16 (P3), not 016's, not fixed.** `cli/assets/plugin/hooks/thrift.js:1088` and `:168` at `73ae61ff` (spec 012, block
  hand-over): the same mistake as M4. **Failure:** the switch `block_handover` is turned on in a running session and an
  agent of that session is compacted before the next prompt: the session counts as told and never gets the rule, and the
  agent is told to start a new session and to end.
  - Seen by calling the hook's `handle()`: without the agent's event the next prompt gives the rule, with it no prompt
    does. Fix: for an event with an `agent_id` leave `handoverTold` as it is and leave the rule out of the start text.
