# Analysis: Script runs on the cheapest model

Self-run on 2026-12-29 by the author of the spec, so not an independent review. The independent high review of 2026-12-30 changed the documents after this; its findings are in [reviews/high-checklist.md](reviews/high-checklist.md).

**Score** (constitution IX): `cheaper plan-score specs/016-script-runs-cheapest` gives 0.98, minimum 0.80. One finding, kept: T010 is said to name no test path. It names three test scripts of the desktop repository, which keeps them under `scripts/`; the scorer only knows `test/` and `tests/`.

## Found and fixed

| # | Finding | Fix |
|---|---|---|
| 1 | The premise "a one-turn downgrade costs more" is wrong for Haiku 5.5 under 100,000 tokens | research table 1; the refusal now rests on quality, spec 007 FR-018 and constitution I |
| 2 | Plugin-only wiring would miss a plain `cheaper install`, which prints a fixed file | FR-010, T004 |
| 3 | An on-by-default line asking for a cheaper model breaks spec 007 FR-019 | FR-014: named exception, patterns stay as strict |
| 4 | The agent file stays when the switch is off, so its description alone could start it | FR-003 |
| 5 | A helper that loads large instruction files costs more than it saves | FR-001 `omitClaudeMd`, SC-006, a stop in T008 |
| 6 | "Off" would only reach new sessions | FR-008 withdrawal line, also for plain installs |
| 7 | T001 and T002 change plugin files; without the new version and digest `dev` turns red | T001 to T003 land in one push (since the high review T001 to T005) |
| 8 | T002 and T004 both wrote `script_rule.js` | the standalone part moved to T001 |
| 9 | The row could be on before anything read it | T005 lands last (since the high review as the last commit of the one push) |
| 10 | Two agents for one job where the user already has such a rule | FR-004: the user's instructions win |
| 11 | Claude Code lists a plugin's agent as `plugin:agent`, so one bare name would be wrong for plugin users | FR-001a; T002 pins it, T008 checks the listed name |
| 12 | The text test reads a fixed list and would never have seen the new instruction | FR-014: it is added to the scan; the exception covers that one text |

## Coverage

18 of 18 requirements (FR-001a and FR-008a included) and 8 of 8 success criteria map to a task. No task lacks a requirement or criterion, except T006, which runs the union. No two tasks that run side by side write the same file.

## Left open, on purpose

- Every saving is calculated. T008 measures the hand-off itself, never "what would have been spent".
- The 8 KB limit is proposed from the break-even range, not from use.
- "Never edits" is an instruction: the helper has Bash. SC-002 checks it in the live run only.
- Whether models follow the instruction often is not known; the row's text says so.
- The max review, the Fable review and the Warrior pass have not run.
