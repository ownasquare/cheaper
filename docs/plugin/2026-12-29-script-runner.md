# Script runs on the cheapest model (spec 016)

Spec: [`specs/016-script-runs-cheapest`](../../specs/016-script-runs-cheapest/spec.md). Switch `script_runner`, on by
default.

## What

In Claude Code, when a test, build, gate or other script has to be run, or its output read, the session is asked to hand
that to the agent `cheaper-script-runner` (the alias `haiku`, low effort, tools Bash and Read). The helper runs the exact
commands and answers `PASS`, `FAIL`, `NOT RUN` or `UNKNOWN` with the exit code, counts, failing names, first error lines
and the log path. The session's own model finds and fixes failures.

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
- A session forked after the switch was turned off has a new id, so no withdrawal can be matched to it.
- A plugin switched on or off for one project only is not seen by the standalone hook: that project can get two lines or
  none.
- Two sessions writing the state at once can lose one entry, and a 51st session drops the oldest: one repeated
  instruction, or no withdrawal for that session.
- `omitClaudeMd` needs Claude Code 2.1.271 or later. On Bedrock, Google Cloud and Foundry `haiku` is Haiku 4.5.
- With `node` not on the path of Claude Code's hooks, the two plain-install commands fail without stopping anything.

## Rollback

Switch `script_runner` off (at once), or `cheaper install` of the earlier version and `cheaper gateway restart`. No data
changes.

## Results

Not run yet. Tests (spec task T006), the check that the decide path is untouched (T007), the live proof (T008), the
install (T009), the desktop app (T010) and the npm release (T011, needs the owner) are open.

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
- **Not done or not verified:** screenshots of the row; a live hand-off with its tier and start-up tokens (T008);
  the desktop app (T010); npm publish (T011, waits on the owner: no npm login or `NPM_TOKEN`); the max, Fable and
  Warrior reviews (weekly usage limit at 99%).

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

  `git status --porcelain` of the scratch repository was empty afterwards. This covers SC-002 and SC-006. The agent was
  named by hand, so it does **not** show that a session chooses to hand off (SC-001).
- **Not measured: SC-001, SC-003, SC-004.** Headless `claude` sessions on this Mac answered "You've hit your weekly
  limit" (resets 2027-01-03). A configuration folder of its own also answered "Not logged in". The longer-than-ten-minute
  command, the resume-after-off run, the plain-install live run and the gateway run of T008 were not made for the same
  reason. SC-005 rests on the install tests, not on a live session.
- **Seen on the way, older than this feature:** the Features tab's count sentence says 351 features while the list holds
  361. It counts the attribution rows, which leave out the ten client-side features, `script_runner` among them.
