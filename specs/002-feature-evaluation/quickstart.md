# Quickstart: how to check each story

For whoever verifies the work. Nothing here exists until its tasks are done. Placeholders in angle brackets are yours to fill in.
Tests go through the shared heavy-run tool; add `--local --reason "<why>"` for gateway pytest.

**Corrected 2026-12-24** for newer decisions of the owner: US7 needs a made-up paid plan, because the free plan has no switches for single features (spec.md, FR-059).

**What** and **how**: the numbered steps. **When**: after the last task of a story; all but parts 2 and 3 of the last section in T085 (*built*), those
two in T097 to T100 (*judged on real use*). **Where**: a sandbox, except the last section. **Acceptance criteria**: the "Expect" in each step. **Who**
asked for it, **why**, **current state**, **requirements** and **definition of done**: [spec.md](spec.md).

## Before you start

- A checkout of this repository at the commit under test, with `npm ci` run once in the main checkout.
- An empty folder on an external volume for the local build: `<BUILD-ROOT>`.
- Do not use your own Cheaper folder or Claude settings. Every check below runs in a sandbox, except the last one.

## At once - no process at a tool call

1. `cli/test/thrift_hooks.test.js`, `inject_tagline.test.js`, `install.test.js`, `freshness.test.js`, `sessions.test.js`.
2. In a sandbox with default settings, install the plugin and look at the hooks Claude Code lists: none for `PreToolUse` or `PostToolUse` from Cheaper.
3. Set `CHEAPER_MAX_TOOL_CALLS` to 2 and start a session: one line says that the limit is not enforced until `cheaper install plugin` has run. Run it.
   The third tool call is now refused, and only `PreToolUse` is listed.
4. `node cli/scripts/session-count.js` prints sessions by day and app, and two shares.

## US5 - the local build

1. Run `node scripts/local-build/up.mjs --root <BUILD-ROOT>`. Expect three commits, one content identity, no warning, and three addresses or windows.
2. Open them. Open the pictures and look at them.
3. Read the report: every finished item is "there", and every thread that was meant for this build and is not in it has a reason, an owner and a next
   step.
4. Run `node scripts/local-build/stop.mjs --root <BUILD-ROOT>`. Expect no process and no port left.

*Prove the check*: remove one item's proof text from the packed copy and run `node scripts/local-build/check.mjs --root <BUILD-ROOT>`. It must name
that item.

## US1 - Claude always works

1. `cli/test/front_door.test.js`, `engine_keeper.test.js`, `link.test.js` and `connect.test.js`.
2. `tests/e2e/fail-safe.spec.js`: 100 requests, 20 forced failures, with a client that repairs and repeats a request as Claude Code does.
   - Observe mode: 100 answers and no refusal. Requests that were not claimed waited at most 1.1 seconds longer; a claimed one takes the time of
     the client's own repeat.
   - Save mode, with one byte-changing feature: 100 answers, and at most one refusal for each conversation that went round the engine.
   - Both: the counting provider saw every request that was not claimed exactly once. A claimed one may come a second time from the client,
     never from Cheaper.
3. In the sandbox: `cheaper connect --dry-run` shows one changed line. `cheaper connect --yes`, then compare the settings file with its copy.
   `cheaper connect --save` is refused as long as a memory, CPU or disk limit is `proposed`. `cheaper install` does not mention connecting.
4. Kill the front door and delete the sandbox's installed copy. Run the hook once by hand. The address is the provider's again.
5. Stop the front door's process without ending it, so that its port stays open (`kill -STOP` with its pid). The engine ends it within 20 seconds and
   it starts again, or the hook changes the address back within 2 seconds.
6. Take the stand-in provider away as well and run the hook: offline, the address stays.
7. Switch the plugin off and start the front door: it changes the address back and says why.
8. `cheaper connect status` gives two shares, and says that the desktop app's requests are not covered while its hooks run.

## US2 - the machine stays fast

1. `test_request_scope.py`, `test_room.py`, `test_conversation_plan.py`, `test_shadow_worker.py`, `test_stage_deadline.py`, `test_backoff.py`,
   `test_limits.py`.
2. `scripts/scorecard/soak.py` with everything allowed in shadow: added waiting at the 95th percentile is at most 200 ms, memory and disk within
   limits, no process left. With every feature off: at most 20 ms (`proposed`).
3. `scripts/scorecard/full_load.py`: 50 chats, 150 answers under way, one moment in which all send. Every request finishes, none waits in Cheaper for
   more than 1.1 seconds, none of the ten edited chats is broken. Read the memory and CPU of every process, hooks included. Then run its test without
   "served first": it must fail.
4. The planted slow and leaking features: a level change or a replaced engine is recorded with its reason, and every request is answered.

## US4 - the scorecard

1. Run the lab on the planted features only. Each must get the result in `contracts/scorecard.md`.
2. Run it on all features. `instrument_ok` is true.
3. `docs/scorecard/<date>-scorecard.md` has one row per feature in `cheaper features --json` plus the rows of `EXTRA_ROWS`: the model router, each
   thing the plugin does, and Cheaper as a whole. No row is "keep". Each names its evidence step, and each failed dimension says whether it can be
   corrected and how. Features over a `proposed` limit are listed, worst first.
4. Search that file and `scorecard_data.json` for the counts, dates and amounts of the made-up ledger in `test_build.py`: none is there.
5. `test_trials.py`, and `test_accept_keep.py` with the profile tests: a planted "keep" with an approval is on in its profiles, and nothing is without
   one.

## US3 - resources beside dollars

1. `test_resources.py`, `cli/test/resources.test.js`, `tests/e2e/resources.spec.js`.
2. `cheaper resources` in the sandbox: the sentence comes first, both columns cover the same period. In observe mode it says "Watching only". Each of
   the seven sentences appears with its made-up case, and the same one for every period. Side costs have their own line; a model without a price shows
   "price unknown".
3. Stop the engine and run it again: it says the engine is stopped and shows the last figures with their time.
4. With 30 made-up days of observing, the view asks whether to save, go on or disconnect.

## US6 - clean-up

1. `cli/test/stores.test.js`, `cli/test/processes.test.js`, `cli/test/maintenance.test.js`.
   Housekeeping that has not run for 7 days is named by `cheaper doctor`.
2. The 90-day simulation: working data at most 200 MB, history totals equal before and after sealing.

## US7 - the profile switch

Pick Speed, off, reload, on: Speed is back. Repeat with `cheaper profile off` and `on`, in the desktop app (its window shows the dashboard) and on the
website admin page. With a made-up paid plan, switch one feature on by hand first (the free plan has no such switch, 008 FR-098): with the profile off it stays on, and the screen names it and the one action that stops
everything.

## US8 - removal

Remove the planted feature through the normal steps. Start with a saved switch for it: one message, no error. Old reports still show it.

## Real Claude traffic (only after the owner has agreed)

Write yes or no and decisions into the repository, never counts, amounts or dates of use (FR-074).

**Part 1, one conversation**

1. The owner agrees to connect their own Claude Code, in observe mode.
2. `cheaper connect` and one ordinary terminal session in auto mode.
3. In that session, `/status` shows "Auto mode server" as `Enabled`, before the first answer and again after it. If it does not, or Claude starts to
   refuse actions it allowed before, run `cheaper disconnect` and report it: Cheaper has damaged the safety check (FR-068).
4. `cheaper connect status` counts the session as routed. `cheaper resources` shows its requests. The provider refused nothing.
5. `cheaper disconnect`. The next session goes straight to the provider.

**Part 2, observing daily work** (the owner agrees to leave it on)

6. `cheaper connect`, and work as usual, with as many chats as usual. Once a day at most, look at `cheaper resources`. Is the machine as fast as
   before? If not, disconnect and report it.
7. Within 30 days the view asks by itself whether to save, go on or disconnect. The owner answers.

**Part 3, trials** (only with calibrated limits, and only after a second yes)

8. `cheaper connect --save --trials`. Read what it says about chance, share and the one request that may be refused. Confirm.
9. The first edited conversation of ten turns finishes without a refusal. If not: `cheaper connect --save --no-trials`, and report it.
10. `cheaper scorecard` shows, for each feature that was tried, the tokens it removed with the possible error, and "yes", "no" or "not known yet" for
   the whole bill.
11. After an accepted "keep" and a new local build: the feature is on in its profiles, in a new conversation.
