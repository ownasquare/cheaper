# Handoff: rule diet and MCP diet (specs 013, 015), step 4 review

Written 2026-12-30 by the coordinating Claude session, which was stopping because the account's weekly usage was
nearly used up. It can be continued from this file alone.

## Goal (owner)

Do not load global rules or MCP servers that a project never uses. Monitor first; a feature toggle like the sibling
switches.

## Who, what, when, where, how, why

- **Who:** the next Claude session continues; users are people who run the diets; the owner decides the switches.
- **What:** finish the two test results and the checklists of review step 4. Out of scope: spec 014's files.
- **When:** next session with usage available; before review step 5 and before any diet switch is turned on.
- **Where:** this repository, `cli/src/{diet_core,rule_diet,mcp_diet,uninstall}.js`, `cli/test/diet_*.test.js`,
  `specs/013-rule-diet`, `specs/015-mcp-diet`.
- **How:** the two commands under "Not finished", through heavy-run on a remote machine.
- **Why:** the diets edit users' settings files and keep the undo record; a fix no test holds can be lost unnoticed.

## Acceptance criteria and definition of done

Every one of the 88 changes is noticed by a test (or the test is repaired, red first); the 39 files show only the
known spec 014 failure or none; T1 and T3 are ticked in both checklists with real counts; the result is committed and
pushed to `origin/dev`; what was not run is named.

## Standing rules that matter here

- Public repo: no real rule or project names, personal data or spend in files.
- Owner, 2026-12-29: "always merge to origin/dev immediately after implementation work is done, don't wait for tests."
- Read `docs/alignment/2026-12-20-thread-alignment-board.md` first. A hook blocks tools until it is read at the
  current commit.
- Own sparse worktree under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/`; commit explicit paths; remove
  the worktree when done.
- Spec 014 (rule compaction) is another live thread. Do not edit `rule_compact*`, `rule_watch*` or its `thrift.js` work.
- Installs need no owner approval. No diet switch gets turned on without the owner.

## Done

- 013 and 015 built; review step 2 and its fixes (`e574c902`).
- **Review step 4 (Opus, max): review and fixes finished and on `origin/dev`.** Findings G1 to G18 and M1 to M3, with
  their state, are in `specs/013-rule-diet/reviews/step4-checklist.md` and
  `specs/015-mcp-diet/reviews/step4-checklist.md`. Key commits: `840d8709`, `4c235c66`, `7ccd4dab`, `e6af37c8` (last
  source change), tests up to `be239cae`.
- Tests with a result:
  - `84db449d`, macOS (FMP): 39 files, 798 tests, 797 passed, 1 failed.
  - `be239cae`, CI on Linux, whole CLI suite: 2,510 tests, 2,508 passed, 1 skipped, 1 failed.
  - The one failure is spec 014's: `cli/test/rule_guard.test.js`, "the switch: one table for the two features" (014 T008
    turned that switch on). Whether it is still red on the current tip is `unverified`.

## Not finished

The reviewer subagent was stopped while these two runs were queued or running. **No result of either was read.**

1. **T1, the one-change-at-a-time (mutation) run.** 88 changes. The script was only in scratch space; it is now
   `specs/013-rule-diet/reviews/step4-mutations.js`. It edits source in place, so run it only on the throwaway remote
   copy, from the worktree root, in the background:

```bash
/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --remote-only --no-apply --wait 7200 --label step4-mutations -- node specs/013-rule-diet/reviews/step4-mutations.js
```

   Read the lines starting `SURVIVED`, `ANCHOR` and `mutations`. `ANCHOR` means later commits moved that source line.
   `BEFORE ... not run` lines are expected (they need old source copies that were not kept). Tick T1 only if every
   change is noticed; otherwise repair the test.
2. **T3, the 39 affected files at `be239cae` on macOS.** A confirmation only: CI covered the whole CLI suite at that
   commit on Linux. The files, each `cli/test/<name>.test.js`: account-uninstall autostart brand_drift cli_help
   diet_core diet_review diet_step4 install link loss_policy_text mcp_diet mcp_diet_apply mcp_diet_hook mcp_diet_probe
   mcp_diet_uninstall peek_no_prompt_on_disk plugin_model_ids render_changelog rule_compact rule_compact_continuation
   rule_compact_ends rule_compact_hook rule_compact_install rule_compact_uninstall rule_diet rule_diet_apply
   rule_diet_hook rule_diet_uninstall rule_guard rule_ledger rule_watch rule_work rule_writer stop_trippin stores
   thrift_hooks tool_diet tool_diet_backups uninstall_residue. Run with heavy-run `--remote-only --at be239cae --
   node --test <files>`. Record the counts under T3 in both checklists.
3. Then update the two checklists' T1 and T3 lines, and check both `spec.md` files record step 4 as complete
   (the reviewer added G17 and G18 to them; the final wording is `unverified`).

## Not run at all

- Review step 5 (Fable, high) and step 6 (Warrior Army Core) for 013 and 015.
- Gateway pytest and browser tests (step 4 changed nothing under `cli/assets/`).
- **Install of the step 4 source.** The installed CLI, gateway and plugin 0.5.23 are from `e6308ea4`, before these fixes.
  Install from the current `origin/dev` (it also carries other threads' work) and read it back.
- SC-006 of both specs (needs seven days of `shadow`).

## Left open on purpose

- G14: one dangling link in the rules folder hides every rule from the plugin's memory notice. It is in `thrift.js`,
  which belongs to the spec 014 thread. Not passed on to that thread yet.
- M2: the "used afterwards" counter can only be too high.
- Lines with no test: `status` counting the history of a removed worktree, the "incomplete" mark carried to a second
  listing, two lines of `cheaper mcp` text.

## Waiting on the owner

Turn the rule diet and MCP diet on (to `shadow` first)?

## Background work at the time of writing

One subagent (the step 4 reviewer): stopped. No other sub-thread was started by this session. The `diet-step4`
worktree is removed after this file is pushed. A search for processes with `diet` in their arguments found none.
