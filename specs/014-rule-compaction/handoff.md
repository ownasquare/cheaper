# Handoff: spec 014 rule compaction (final, 2026-12-30)

State: **built and on `origin/dev`; closed with open items.** Not released, not installed by this session.
This file is a lead, not proof. Check a claim against `origin/dev` before acting on it.

## Who, what, when, where, how, why

- **Who:** the session that built 014 has ended. The coordinator (its row on the alignment board) or a new session picks
  up. The owner decides the points under "Open decisions". Users affected: everyone who runs Claude Code with Cheaper.
- **What:** a switch, `rule_compact`, on by default, that loads a shorter checked copy of each always-loaded user rule,
  `CLAUDE.md` and `AGENTS.md`, keeps the originals untouched, and does it again when a file is added or changed.
  Out of scope: choosing which rules apply (013), loading copies in other harnesses.
- **When:** the real-model measurements before anybody relies on a saving, and before a release. T010 and T012 after that.
- **Where:** this repository, `cli/src/rule_*.js`, `cli/assets/plugin/hooks/rule_guard.js` and `thrift.js`,
  `cli/assets/gateway/app/features.py`, documents `docs/plugin/2026-12-29-rule-compaction*.md`. T012 only: the
  owner's private configuration repository.
- **How:** Spec Kit tasks in this folder; land on `origin/dev`, then test; tests through heavy-run with temporary homes only;
  invented rule text only, since this repository is public.
- **Why:** always-loaded rules cost tokens in every new chat. The owner asked for about a third of the size with nothing lost.

## Requirements and acceptance criteria

Requirements: FR-001 to FR-028 in [spec.md](spec.md). Acceptance: SC-001 to SC-011 there.

| Criterion | State |
|---|---|
| SC-002, SC-010 | held by tests in the CLI suite |
| SC-001, SC-003, SC-008, SC-009, SC-011 | passed by hand with the real program and a stand-in model (T009), **on the code before the review fixes**; not repeated since. `--purge` was not run by hand; waiting was simulated for SC-011 |
| SC-004 | seen by hand with the switch off only; the rest by tests |
| SC-005, SC-006, SC-007 | **unmeasured**: no real-model run completed |

## Definition of done: what is unmet

The full text is in `spec.md`. Unmet:

- [ ] SC-005 to SC-007 have no result, so no compaction ratio, saving or equal behaviour is shown.
- [ ] T010, T011 and T012 are open (below). T012 is reported separately.
- [ ] The installed CLI and plugin have not been read back at the final code: nothing was installed.
- [ ] Captures of the notices: my search of the captures folder found none, only the Features tab.
- [ ] The fixed code has not been run with the real Claude program or a real login.

## Done, with evidence

| What | Evidence |
|---|---|
| Tasks ticked in [tasks.md](tasks.md) | T001 to T009, T013, T014, T015 |
| Last code commit | `89c0d8b5`; tests `00d6ab20`; `8294b36d` and later are documents only. Plugin 0.5.46 |
| Linux CI at `8294b36d` | run 52879771665, green: CLI suite, three parity gates, gateway pytest, Playwright |
| Windows CI at `8294b36d` | run 52879771599, green: two parity gates, launcher tests, `--help` smoke. It does not run the CLI suite |
| Planted faults | 36 of 36 killed at `00d6ab20`, heavy-run 20261230T171803-95843, [mutations.js](reviews/mutations.js) |
| Reviews | high ([list](reviews/high-review-checklist.md)), max ([list](reviews/max-checklist.md)), Fable at high ([list](reviews/fable-checklist.md); it could not read its own effort back) |
| Warrior pass | not run: it reads the spec only, and the open risks are in the code |
| Features tab, light and dark | four images, opened, in `014-captures/` of the group's shared notes folder, outside git; the two `-final` ones show the present text |

Limits kept from `tasks.md`: T003's own planted fault and T014's were not run.

## Still to do, in order

1. **Real program, final code.** Repeat the by-hand steps of T009 for SC-001 and SC-003 in a throwaway config folder with a
   login: the guard's `echo`, the edited-copy line, a restore by a look. Capture the notices, open them. Done when each
   has a result in `docs/plugin/2026-12-29-rule-compaction.md`.
2. **SC-005**, one real build of the six invented fixture rules. Steps: "Re-running the build" in
   `docs/plugin/2026-12-29-rule-compaction-continuation.md`. Done when the ratio, the open findings, the planted losses
   caught and the tokens are recorded, target met or missed.
3. **SC-006 and SC-007 (T011).** Files and test exist (`cli/test/rule_compact_continuation.test.js`). Needs a login in a
   throwaway config folder and two sessions. Done when both have a result; then tick T011.
4. **Install and read back**, only after the switch decision below: build from the final `origin/dev`, read back the CLI
   and plugin versions.
5. **T010, project and folder files.** Built as report only (`FOLDER_SWAP` is `false` in `cli/src/rule_compact.js`). Repeat
   research P10, P11 and P14 with the installed copy, and an edit between two sessions. Open the gate only if the edit is
   seen in the same session; the `report only` pin in `cli/test/rule_compact.test.js` then changes. Its planted fault has
   no recorded run. Test: `cli/test/rule_compact_folder.test.js`.
6. **T012, the owner's own set** (private repository). 26 files are in ledgers, 6 judged, 19 dropped, 1 rejected. Lost lines
   were put back in commit `017a35b` and taken out again by `02812c3`, because that repository's own test failed; both are
   on its `origin/dev`. Wait for the two decisions below, then finish, install and measure.
7. **Leftover points** at the end of `spec.md`, "Open after the max review" and "Open after the Fable review".

## Open decisions (owner)

Carried over, still open:

1. **D1, first automatic run.** Built: a notice, a day's wait, then it edits the settings file and uses tokens. The other
   choice is one yes on each machine.
2. **D3, on by default for everyone** before there is evidence from a real model and real traffic. The spec recommends the
   owner's own machines first. This decides whether a release may carry the switch as it is.
3. **Machine choice in the heavy-run rule** (rank by spare capacity, or always prefer a remote). It belongs to the private
   configuration repository, not to 014, and was not looked at again here.

New, from T012:

4. **Put-back or size target.** With the lost lines back, most copies are no smaller than their source. Keep the original
   wording and miss the target, or keep the shorter text and accept named losses.
5. **Who may judge.** The task asks for another session. The judge was a fresh subagent of the writer's session, which did not
   write the copies. Does that count as independent? If not, the 6 judgements are done again.

**Coordinator or owner:** the switch is stored `off` on the owner's Mac (read back 2026-12-30; no copy is loaded there). The
coordinator switched it off. It stays off until the coordinator or the owner decides.

## Risks

- Equal behaviour with shorter rules is not shown; the release exception entry says so. Rollback: `cheaper rules compact
  off`, or the switch. The originals never move.
- One kind of sign-in profile in the user's own Anthropic configuration folder is not checked for before an automatic
  run (`spec.md`, Fable review F1).
- `unverified`: the desktop app window, Cowork, Linux by hand, and how long real model calls take.
- If hooks are switched off after an install, an edited source goes unnoticed until the next look (`spec.md`, edge cases).

## Leftovers and first steps

- This session leaves no job running that is known. The old handoff's sandbox gateway on port 8765 is gone: the port now
  belongs to another project, so do not stop it.
- The worktree and branch `rule-compaction` are removed after this commit. The worktree for T012 in the private repository is
  being removed; its last commit is on that repository's `origin/dev`.
- To resume: `git fetch origin`, make a new sparse worktree from `origin/dev`, read this file, the 014 row of the alignment
  board and the end of `spec.md`, then start at item 1.

Added after this was written: the notices and `status` were captured as text (`014-captures/notices-and-status.txt`,
see T008 in `tasks.md`). One low point seen there is open: `status` says `can be swapped` for swapped files until a
session records what loaded.
(Fixed later the same day, `254cede9`.)

Not cleared for install or default-on: the last change to the environment of automatic model calls has had no
review and has never been tried with the real program or a real login. `status` on a large history was timed on
2026-12-30 with the fixed code: under 2 s.
