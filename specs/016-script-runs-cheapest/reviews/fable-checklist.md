# Fable review checklist: 016 script runs on the cheapest model

- **Pass**: review chain step 5 (the gap between spec, source and test results).
- **Model and effort**: Claude Fable 5.2. The effort is the one the coordinating thread started this agent with; it was
  not read back here.
- **Reviewer**: an independent agent. It wrote neither the spec nor the code, and it is not the max reviewer.
- **Reviewed commit**: `c6f778ba` (`origin/dev` when this file was written, 2026-12-30; plugin 0.5.36).
- **Order**: `spec.md`, `tasks.md`, `plan.md`, the max checklist, the feature doc, `script_rule.js`, the agent file and two
  test files were read before this file was written, because its lines are taken from them. Nothing was judged or
  changed before it. A resumed review starts at the first unticked line and redoes a ticked one only if that item
  changed.
- **Scope**: what the max pass (`max-checklist.md`, M1 to M16) did not see: its own fixes (`af111fbb`, `ca34afd2`), the
  commits after it, and every promise of the spec set against the result that is recorded for it. Its findings are not
  reported again.
- **How it is saved**: sections A to C in one commit, then D and E with the document fixes, then the close; every push
  to `dev` starts two CI runs.
- **Not run here**: test suites, live sessions and Cypress. CI on `dev` runs the suites; results are read from it. A
  `probe` is one function called with a temporary home.
- **Known open before this pass, not reported again**: M11, M12, M16 of the max pass; the model's own choice to hand off
  (SC-001, SC-003); T010 and T011.

Severity as in the max checklist: P1 breaks a promise a user can see or spends money wrongly; P2 a wrong or missing
behaviour in a real but narrower case; P3 a test or doc gap; P4 wording.

## A. What changed since the max pass read the source

- [x] A1 the max pass's own fixes, which no second reader has seen: `af111fbb` (plugin 0.5.32) and `ca34afd2` (0.5.34)
  - Read in their present form: `script_rule.js` and the agent file whole, the three test files whole, the 016 lines of
    `thrift.js`. The code does what FR-002, FR-007, FR-008 and FR-008a say since those commits, and every fix has a test
    that names it. One case is left without a line in Limits (F4), and the spec says "add nothing" where the agent
    allows a `cd` (F5).
  - Seen here with the shell tool of Claude Code 2.1.346, the version the max pass used: a background command that
    exits 1 leaves a log whose last line is `[exited with code 1]`. The wait in the agent's body matches that line.
  - The shell tool's own description tells a model not to poll the log of a background run; the agent's body tells the
    helper to wait in a loop. What a Haiku helper does with both, with the body as its own file, has not been seen: the
    live runs used the body of 0.5.26, or the new steps handed over as rules (F2).
- [x] A2 `thrift.js` in `aae67d14` (spec 014, plugin 0.5.35), and the 016 lines beside it
  - Two changed lines, both in `advisorOn()`. `scriptStep`, the start handler and the prompt handler are as the max pass
    left them.
- [x] A3 the doc commits `846ff3a9` and `960dc9d4`
  - Results only; judged under E.
- [x] A4 `dev` from `960dc9d4` to `c6f778ba` (plugin 0.5.36): does it touch a 016 path
  - 16 files of spec 014. Of 016's files only `plugin.json` and the content manifest, for the version.
  - CI on `dev` is red from `41ebfd36` on (F7), on tests of spec 014. The 25 tests of 016 read by name at `c6f778ba`
    all passed there.
- [x] A5 `reviews/mutations.js`: every anchor still matches the source exactly once
  - `--check` at `c6f778ba`: 23 faults, 0 anchors missing; the same after merging `653d3941`, and after this pass's own
    change to `script_rule.test.js`.
  - The run was made by the coordinating thread at `960dc9d4`, on a Mac: without a fault 40 tests and 0 red, then 23
    faults, 0 not killed. Its message arrived while section D was being closed. This pass recorded the result and did
    not read the run's output.

## B. Requirements: promise, source, test, result

"CI" means the run at `fe175fcd` (plugin 0.5.35, every fix of the max pass in it), the newest one in which all steps ran:
2,598 CLI tests, 2,597 passed, 1 skipped, 0 failed; 15,962 gateway tests passed; 1,094 browser tests passed. The 25 tests
of the three 016 files and of the text exception were read by name there: all passed.

- [x] FR-001 the agent's four fields
  - As asked; a test compares each field. The wiring run saw the helper's request with tools Bash and Read only and no
    user instruction file. No gap.
- [x] FR-001a the agent's name per install
  - A test builds the plugin's name from `plugin.json` and the agent file; the wiring runs saw both names listed. No gap.
- [x] FR-002 the agent's body
  - Every clause is there and pinned by a test, and the wait is tried on logs as the tool writes them. Gaps: F5
    (wording), and the body has not run live as its own file (F2).
- [x] FR-003 the agent's description does not offer itself
  - As asked, tested, and no exception in the text scan. No gap.
- [x] FR-004 the instruction: length and clauses
  - 710 and 688 characters (probe), one assertion per clause, a budget test. No gap.
- [x] FR-005 "cheapest" is tied to the price catalog
  - Tested against the catalog with a count that cannot be empty; no versioned id in either file. No gap.
- [x] FR-006 the registry row and its text
  - Row read at `c6f778ba`: label, variable, two states, on, no tier, client side; the four phrases are tested. No gap.
- [x] FR-007 hook and registry show the same state in every case
  - The shared table has 29 cases and both languages run it in CI. "Every case" has two known exceptions that only the
    max checklist named (F3).
- [x] FR-008 what each session event gets
  - The table of `step` is tested row by row, for both hooks. One reachable case is not in Limits (F4).
- [x] FR-008a the instruction only after its record
  - Both halves are tested for both hooks since 0.5.32. No gap.
- [x] FR-009 off from the start is byte for byte the old output
  - Compared for every start source and for prompts, against a copy of the plugin without the shared file. No gap.
- [x] FR-010 plain install, the enabled plugin, status, freshness, uninstall
  - Tested through real processes with a home whose path has a space. A case that is not in Limits: an enabled plugin
    from before this feature (F6). M11 stays open.
- [x] FR-011 one shared file; without it the other hook text stays
  - Tested with the file removed and with one that throws. No gap.
- [x] FR-012 the standalone state and the three `stores.json` rows
  - Three rows read at `c6f778ba`; digest, newest 50 and the mode are tested; a planted file is named. No gap.
- [x] FR-013 no saving figure, row or claim
  - The row's text says so and nothing writes a saving row. No gap.
- [x] FR-014 the recorded exception and the text test
  - All three records read: `text-for-the-model.md` (its own section, and the three sentences T001 named are
    corrected), spec 007 under FR-019, `feature-exceptions.json`. The test allows two texts for one pattern. No gap.
- [x] FR-015 the plugin's description
  - Tested for the helper, the default and the switch since 0.5.32. No gap.
- [x] FR-016 `app.py` and `router.py` unchanged
  - Repeated at `c6f778ba`: no commit since the first commit of this spec touches `app.py`, `router.py` or
    `model_switch.py`, by any thread. The same command lists the 016 commit for `features.py` as its control.

## C. Success criteria: is there a recorded result, and does it measure what the criterion says

- [x] SC-001 3 of 3 live runs go to the helper, on the Haiku tier
  - **No result.** The wiring runs show that a hand-off reaches the helper on the Haiku tier; the model was a stand-in
    that answers fixed text, so nothing chose.
- [x] SC-002 3 of 3 planted failures named, `git status --porcelain` unchanged
  - Measured, 3 of 3 and an empty status, with the agent named by hand and the body of 0.5.26 (1,677 bytes). The body
    shipped since 0.5.32 (2,807 bytes, other steps) has one run, with its steps handed over as rules: 3 of 3. As its own
    file: no run (F2).
- [x] SC-003 switch off: 0 of 3 use the helper, hook output as without the feature
  - First half: **no result.** Second half: held by the tests of FR-009 in CI.
- [x] SC-004 one withdrawal at the next prompt, then nothing
  - Seen with the real client and a stand-in model, for the plugin and the plain install. The criterion is about what
    the hook sends, so this measures it. The feature doc still said "not measured" in an earlier section (F2).
- [x] SC-005 exactly one instruction per session start, in all three install orders
  - Plugin alone and plain install alone: seen once each with the real client. Plugin after plain and plain after
    plugin: install tests through real hook processes, no session.
- [x] SC-006 the helper's first call under 50,000 input tokens
  - 6,264 and 6,275, with the body of 0.5.26. The body has grown by 1,130 bytes since, a few hundred tokens. Not
    measured again; nowhere near the limit.
- [x] SC-007 0 changed lines in `app.py` and `router.py`
  - See FR-016.
- [x] SC-008 installed CLI, plugin, gateway and desktop app report the new version and the row
  - The recorded readback is of plugin 0.5.26. Read back today on that Mac: still 0.5.26, source 0.5.36 (F1). Desktop
    app and npm: open (T010, T011).
- The acceptance line of the spec asks for a recorded result for each. SC-001 and the first half of SC-003 have none, and
  SC-008 is out of date: **not accepted yet.**

## D. `tasks.md`: does the doc or CI show what each "Done when" asks

One rule for all: a box in `tasks.md` is ticked only where the doc or CI shows everything the task asks, its planted
faults included. The result is a table at the end of `tasks.md`.

- [x] T001 shared file, agent, exception
  - Files landed, tests pass in CI, the doc has what, why, limits and rollback. Its three planted faults were first
    without a recorded run; with the run of A5 they are killed. **Ticked.**
- [x] T002 plugin hook
  - The same: tests pass in CI, its two planted faults killed in the run of A5. **Ticked.**
- [x] T003 plugin version and texts
  - Its two tests pass in CI on the merged tree; it has no planted fault. **Ticked.**
- [x] T004 plain install, uninstall, freshness, state listing
  - Tests pass in CI; its two planted faults killed in the run of A5. **Ticked.**
- [x] T005 registry row and release gate
  - Tests pass in CI. Its three faults belong to pytest, are not in `mutations.js`, and were checked by a probe in memory
    during the max pass only. **Left open for that line.**
- [x] T006 the union of the named tests on one merged commit
  - CI at `fe175fcd` ran more than the union on one merged commit, with nothing red, so no baseline was needed.
    **Ticked.**
- [x] T007 the decide path is untouched
  - In the doc at `c273741d`, repeated at `c6f778ba` with the control path. **Ticked.**
- [x] T008 live proof
  - **Open.** Done: the names as Claude Code lists them, the hand-off's wiring, the withdrawal after a resume and a run
    through a sandbox gateway, all with a stand-in model; three runs of the helper by name. Not done: SC-001, the first
    half of SC-003, a command longer than ten minutes, a real model after a plain install, the body since 0.5.32 as its
    own file.
- [x] T009 install on the owner's Mac
  - **Open again** (F1): its readback is of plugin 0.5.26.
- [x] T010 desktop app (not this pass's; state only)
  - Open; nothing recorded.
- [x] T011 npm (blocked: owner; state only)
  - Open; waits on the owner's go-ahead and a login.

## E. Results in `docs/plugin/2026-12-29-script-runner.md`, each against what it covers

- [x] E1 first results section: gateway 485, CLI 444 of 445, browser test not run
  - Runs of the named files at `c273741d`, before every review fix. Replaced as evidence by CI at `fe175fcd`, where the
    whole suites ran, the browser test among them. The doc now gives those numbers.
- [x] E2 first results section: decide path, install on the owner's Mac, what was not done
  - Decide path: repeated, still true. The install: true for `c273741d` and out of date since (F1).
- [x] E3 the profile fixture follow-up
  - The two files are compared by `profile_cmd.test.js`, which passes in CI. Nothing in the product reads either.
- [x] E4 second session: CLI 150 of 150, screenshots
  - Three files; covered by CI since. The screenshots were not opened by this pass: the doc names no folder, and a
    public repository cannot hold a private path. Recorded as not verified here.
- [x] E5 second session: the helper run by name (three runs, model, first-call tokens)
  - Covers SC-002 and SC-006 for the agent's body of 0.5.26 only; the doc said so nowhere (F2, fixed).
- [x] E6 second session: what was not measured, and why
  - True for SC-001 and SC-003. SC-004 was seen later; the sentence now says so (F2).
- [x] E7 max review section: the CI results it names
  - `aae67d14`, `ca34afd2` and `fe1d0755` were taken as that pass read them. This pass read `fe175fcd` and `c6f778ba`
    itself, by test name.
- [x] E8 max review section: the two tables seen with the real client and a stand-in model
  - Not repeated. They agree with the source as read (the table of `step`, the agent's step 2). One row was seen again
    here: a background command's log ends with its exit code.
- [x] E9 max review section: the one live run with the new steps handed over as rules
  - One run, and not the agent's own file; it carries SC-002 for the shipped body no further than "3 of 3 once" (F2).
- [x] E10 the wiring runs with a stand-in model (six rows)
  - Not repeated. They cover FR-001, FR-001a, SC-004 and two of the three orders of SC-005, and say themselves that
    they do not cover SC-001 or SC-003.
- [x] E11 the "Not verified" lists of the doc and of the spec, against the results above
  - The doc's lists are right. The spec's had four lines with results since (F2, fixed), and lacked the installed copy
    (F1), the body as its own file, and the `cd` (F5).

## Z. Close

- [x] Z1 every finding fixed with source, test and doc in one commit, or listed with severity, place, failure and owner
  - F2 to F6 are fixed in the documents. F1 and F7 are listed with their owners. No finding of this pass needed a
    source change.
  - One source change, for M12 of the max pass, in plugin 0.5.39: `SKILL.md` says "Three ready-made routing agents",
    with a test in `cli/test/script_rule.test.js` and a line in the feature doc, in one commit. The test's assertions
    were tried outside the test runner: red on the old sentence, green on the new one. The plugin's digest was computed
    with the function of `inject_tagline.test.js`, which first gave the recorded digest of 0.5.38 for the unchanged
    tree.
  - In CI at `017172aa`, read by name: the new test passed, and so did the two tests of the plugin's version and
    content manifest. The CLI step as a whole is red there for F7; the gateway and browser steps did not run.
  - Still open from the max pass: M11 (`install.js`; owner: the coordinating thread; its fix changes what `uninstall`
    removes through a helper that `uninstall.js` imports, and its tests could not be run here) and M16 (`thrift.js`,
    spec 012; owner: the thread that holds `thrift.js`).
- [x] Z2 `tasks.md` boxes ticked where the evidence is, the open ones named with the reason
  - Ticked: T001, T002, T003, T004, T006, T007. Open: T005 (its three pytest faults have no recorded run), T008, T009
    (F1), T010, T011. The table at the end of `tasks.md` says why.
- [x] Z3 `spec.md` Reviews table records this pass
- [x] Z4 is the Warrior Army Core pass worth running for this spec: yes or no, with the reason
  - **No.** It is for a short shared contract and for specs that touch money, sign-in, uploads or shared serving code.
    Checked against the commits, not taken from the brief: this feature has no billing, sign-in or upload; no commit
    since its first touches `app.py`, `router.py` or `model_switch.py`; in the gateway it adds one registry row, one id in
    two existing lists of ids, the same id beside `rule_compact` in two lines of the listing (`_state_of`, `describe`),
    and three rows in `stores.json`. Nothing on the path of a request.
  - Warrior reads the spec and not the code. The spec has had three independent readings, and what is unproven is not in
    it: whether a model chooses to hand off (SC-001, SC-003), the helper with its present body, and an installed copy
    that holds none of the review fixes (F1). A spec-only pass cannot judge any of the three; the same budget spent on
    T008 and T009 can.
  - What would change the answer: if the owner counts the plain install's two commands in the user's Claude Code
    settings file as shared serving code. FR-010 and FR-012 are that contract, and they are short.
- [x] Z5 everything on `origin/dev`, read back; this pass's worktree and branch removed
  - On `origin/dev`, each read back after its push: `3a84985a` (this file), `9a947939` (A to C), `e4c45beb` (documents,
    D and E), `aa9d48ef` (M12 with plugin 0.5.39, merged and pushed as `017172aa`). The commit that ticks this line is
    read back after its push; the removal of the worktree and its branch follows it and is in the reviewer's report.

## Findings

Numbered F1 to F7; the max pass's are M1 to M16. "Fixed" means in this pass.

- **F1 (P2), open; owner: the coordinating thread, with T009.** The only real install is older than every fix of the max
  pass. `claude plugin list` on the Mac where T009 ran, 2026-12-30: `adaptive-model-router` 0.5.26, enabled; the source
  is 0.5.36. Missing there: the agent's steps of M1 to M3 and the hook's M4, M14 and M15.
  - **Failure:** on that Mac a session that was withdrawn from, with the switch on again, stays withdrawn after a resume
    (M14), and a helper may put a failing build behind `| tail` and answer PASS (M1), although the documents say both
    are fixed. The definition of done asks that the installed copies are read back, and T009's readback "installed
    plugin version equals source" has not been true since `af111fbb`.
  - Not fixed here: an install replaces the hook under every running session of that Mac, and `dev` was red when this
    was written (F7), so there was no verified commit to install from. Fix: repeat T009 from the final commit and write
    the new readback into the feature doc.
  - **Note, 2026-12-30, after this pass:** the old copy is replaced. Plugin 0.5.46 was installed from `e5ba526b` and read
    back as the source version; the installed agent file and `script_rule.js` are byte for byte the source's (feature doc,
    last two sections). T009 itself stays open: its acceptance tests have not passed (a remote run lacked the browser; a
    rerun is queued, result unknown).
- **F2 (P3), fixed in the documents.** No single place says where each success criterion stands, which the acceptance
  line needs. The feature doc called SC-004 "not measured" in one section and showed it seen in a later one; "this
  covers SC-002 and SC-006" did not say that the agent's body was the one of 0.5.26; and four lines under the spec's
  "Not verified" have had results since (a live hand-off, the helper's start-up size, the helper's tool set, a run
  through the gateway).
  - **Failure:** a reader of the first results section takes SC-002 as shown for the agent that ships, or SC-004 as
    open.
  - Fix: a table of SC-001 to SC-008 in the feature doc, and the spec's list brought up to date.
- **F3 (P4), fixed in the documents; the code is left as it is.** FR-007 says the hook and the registry show the same
  state "for every case". Two cases differ, and only the max checklist said so: a features file with `"version": true`,
  and one that holds a bare `NaN`. Probe: the hook answers off for both (control: on for the same file with version 1).
  The registry's side was read, not run: `_read_doc` in `features.py` compares with `!=`, which takes `True` for 1, and
  Python's reader accepts `NaN`.
  - **Failure:** with such a file the Features tab shows the switch on and no session gets the instruction. Nothing
    writes such a file.
  - Fix: named under Limits. The stricter side is the hook's; making the registry as strict belongs to the thread that
    owns `features.py`.
- **F4 (P4), fixed in the documents; a code change is left to the spec's owner.** A resumed session without a record gets
  the instruction at the start (`step`, probe: `{give: 'rule', told: true}`). If its conversation holds the instruction
  and the withdrawal, Claude Code leaves that start text out (the cause of M14), the record says told, and no prompt
  gives it. A session loses its record as the 51st of a plain install, or when the plugin's data folder is emptied.
  - **Failure:** plain install, more than 50 sessions; one of the older ones was told, then withdrawn from; the switch
    goes on again and that session is resumed: it stays withdrawn until its next start that is not a resume. Limits said
    only "one repeated instruction, or no withdrawal".
  - Fix: the case is in Limits. Giving nothing at such a resume and the line at the next prompt would close it, and the
    fork case with it, for the price of a repeated instruction in the common case. That changes the line of M14, on
    which a queued planted fault is anchored, so it is not done here.
- **F5 (P4), fixed.** FR-002 says "add nothing to it"; the agent's body says "apart from a `cd` to the folder", which a
  helper needs when the folder is not the session's own. The spec now says the same. Whether a `cd` in front of a command
  changes what permission is asked for has not been seen; it is under "Not verified".
- **F6 (P4), fixed in the documents.** Limits lacked the plugin from before this feature. The standalone hook stays
  silent while the plugin is enabled, whatever its version, and `plugin` is not a default part of `cheaper install`
  (`DEFAULT_KEYS` in `install.js`). Read from the source, not run.
  - **Failure:** a Mac with plugin 0.5.25 or older, enabled; the CLI is brought up to date with a plain
    `cheaper install`: the row says on, the plain hook defers to the plugin, the plugin knows no script runner, and no
    session gets the instruction until `cheaper install plugin`.
- **F7 (P3), not 016's; owner: the thread of spec 014.** CI on `dev` is red. The last green run is the one at
  `fe175fcd`; the first red one is at `41ebfd36`, a merge of the rule-compaction branch (the run at `960dc9d4` between
  them had not ended when this was read). There the CLI test "another address or key for claude: an automatic run makes
  no call and says why (FR-027)" fails, and it fails in every run read after it: `0fc5f643`, `c6f778ba`, and `3a84985a`,
  which is this pass's first commit and adds one document. The two before that one do not hold it and fail the same
  test, so it is not this pass's.
  - At `96b0beba`, 2026-12-30 late in the day, five tests fail, all of rule compaction: that one, "off typed during the
    self-check of an install by hand wins", "verbatim and moved entries need an answer too; moved takes only
    \"background\"", "a moved line judged a requirement comes back" and "writer text in known keys reaches neither the
    reviewer nor the ledger of a passed copy". The run at `017172aa`, this pass's plugin commit, fails the same five by
    name and no other: 2,631 tests, 2,625 passed, where `96b0beba` has 2,630 and 2,624. The one more is this pass's
    test.
  - **Effect on 016:** while that step is red CI skips the gateway tests and the browser suite, so no commit after
    `fe175fcd` has a gateway or browser result, plugin 0.5.39 included.
