# 012 Block handover

**Who:** people running long tasks in Claude Code sessions of the Claude desktop app with the plugin. Owner request, 2026-12-29.
**What:** a switch that tells the model to end a session after one block of work and continue in a clean session with the same title.
**Why:** every turn of a long thread re-sends its whole history. Owner: "be able to archive the old one when it's done with its block and start a new one ... The new one having the same name as the old one, but on a clean slate that doesn't have to carry up all of the previous chat history ... a short standing brief so a fresh sub-thread needs little to start, and every sub-thread told to stop after its current block." and "Make sure we add a feature toggle for it."
**When:** at the end of each block. No size or time threshold: each new block is a new chat (owner).
**Where:** `cli/assets/plugin/hooks/thrift.js`, `cli/assets/gateway/app/features.py`, their tests, the plugin README and version (0.5.12), `docs/plugin/2026-12-29-block-handover.md`, `CHANGELOG.md`. Also check `content-manifest.json`, `docs/quality/text-for-the-model.md` and the counts in `tests/fixtures/features_payload_profile.json` (356 rows, 337 wired today).
**How:** a plugin hook cannot start or archive a session, so it only gives the model a rule; the model uses the app's session tools. Rollback: switch it off.
**Current state** (`5c0a2604`, plugin 0.5.11): the hook tells the model to prefer a fresh thread (010); nothing tells it to hand over.

## Requirements
1. A switch `block_handover`, "Block handover", in the Features tab, group Observation, in `CLIENT_SIDE`. Off by default: no saving is measured (constitution IV). Order: stored choice, then `CHEAPER_BLOCK_HANDOVER`, then off. A missing or unreadable store leaves only the environment.
2. On: the rule is added to the policy at every SessionStart. A session already running gets it once, at its next prompt, and not again unless the switch goes off and on. Off: the rule is never sent.
3. The rule tells the model, when a block of a long-running task ends:
   - do not start the next block here; commit and push;
   - write a brief under 2 KB to `~/.cheaper/handover/<title-slug>.md`: goal, standing rules, paths and branch, what is done, next block;
   - start a fresh-context session with the same title, whose prompt is to read that file and do that block, never living in this session's worktree;
   - only once it is listed as running, update any list that names this session's id, tell the user this chat can be archived, and end; it never archives itself (auto mode refused that in the 2026-12-29 probe);
   - if start is refused or unavailable, reply `HANDOVER <path>` and end;
   - no work left means no handover.
4. The hook itself starts, archives and blocks nothing, and does not read or write the brief.
5. No saving is claimed or recorded; the switch's own text says so.

**Limits:** the model may not follow the rule. It needs the desktop app's session tools. A turn started by another session's message cannot start sessions, so it ends with `HANDOVER <path>`. Switching off does not withdraw a rule already in a session's context.
**Store (constitution VI):** `~/.cheaper/handover/*` has a row in `cli/assets/gateway/app/stores.json`: temporary, removed by maintenance after 30 days. One file per title, under 2 KB, is a request to the model, not an enforced bound.

Out of scope: other harnesses, session control by the hook, subagents inside a session, `cli/scripts/thread-watchdog.js`.

## Acceptance criteria and definition of done
- Hook tests, each failing before the change: rule present at SessionStart when on and absent when off; one injection into a running session, none at the following prompt, one more after off and on; stored `off` beats the variable at `1`; the rule text holds each point of requirement 3.
- Feature tests: the row is listed, off by default, in `CLIENT_SIDE`, with its variable; no other default changes.
- `cli/test/thrift_hooks.test.js`, the new hook test and `cli/assets/gateway/tests/test_*feature*.py` and `test_profiles_api.py` pass; docs, README, CHANGELOG and version 0.5.12 are written; landed on `origin/dev`.
- Reported as not verified until seen: one real handover in the desktop app (new session running, old one left for the user to archive), and any token saving.

Process note: a small change, so one spec file and no plan or tasks; `cheaper plan-score` does not apply.
