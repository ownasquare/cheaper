# Quickstart: how to check each story

For whoever verifies the work. Nothing here exists until its tasks are done. Placeholders in angle brackets are yours to fill in.
Tests go through the shared heavy-run tool; add `--local --reason "<why>"` for gateway pytest.

**What** and **how**: the numbered steps. **When**: after the last task of a story, and all of it in T085. **Where**: a sandbox, except the last
part. **Acceptance criteria**: the "Expect" in each step. **Who** asked for it, **why**, **current state**, **requirements** and **definition of
done**: [spec.md](spec.md).

## Before you start

- A checkout of this repository at the commit under test, with `npm ci` run once in the main checkout.
- An empty folder on an external volume for the local build: `<BUILD-ROOT>`.
- Do not use your own Cheaper folder or Claude settings. Every check below runs in a sandbox, except the last one.

## US5 - the local build

1. Run `node scripts/local-build/build.mjs --root <BUILD-ROOT>`. Expect three commits, one content identity, no warning.
2. Run `node scripts/local-build/run.mjs --root <BUILD-ROOT>`. Open the three printed addresses or windows.
3. Run `node scripts/local-build/check.mjs --root <BUILD-ROOT>`. Expect every finished item "there". Open the pictures and look at them.
4. Run `node scripts/local-build/stop.mjs --root <BUILD-ROOT>`. Expect no process and no port left.

*Prove the check*: remove one item's proof text from the packed copy and run step 3 again. It must name that item.

## US1 - Claude always works

1. `cli/test/front_door.test.js`, `engine_keeper.test.js`, `link.test.js` and `connect.test.js`.
2. `tests/e2e/fail-safe.spec.js`: 100 requests, 20 forced failures, with a client that repairs and repeats a request as Claude Code does.
   - Observe mode: 100 answers and no refusal. Requests that were not claimed waited at most 1.1 seconds longer; a claimed one takes the time of
     the client's own repeat.
   - Save mode, with one byte-changing feature: 100 answers, and at most one refusal for each conversation that went round the engine.
   - Both: the counting provider saw every request that was not claimed exactly once. A claimed one may come a second time from the client,
     never from Cheaper.
3. In the sandbox: `cheaper connect --dry-run` shows one changed line. `cheaper connect --yes`, then compare the settings file with its copy.
4. Kill the front door and delete the sandbox's installed copy. Run the hook once by hand. The address is the provider's again.

## US2 - the machine stays fast

1. `test_request_scope.py`, `test_conversation_plan.py`, `test_shadow_worker.py`, `test_stage_deadline.py`, `test_backoff.py`, `test_limits.py`.
2. `scripts/scorecard/soak.py` with everything allowed in shadow: added waiting at the 95th percentile is at most 200 ms, memory and disk within
   limits, no process left.
3. The planted slow and leaking features: a level change or a replaced engine is recorded with its reason, and every request is answered.

## US4 - the scorecard

1. Run the lab on the planted features only. Each must get the result in `contracts/scorecard.md`.
2. Run it on all features. `instrument_ok` is true.
3. `docs/scorecard/<date>-scorecard.md` has one row per feature in `cheaper features --json` plus three. No row is "keep".

## US3 - resources beside dollars

1. `test_resources.py`, `cli/test/resources.test.js`, `tests/e2e/resources.spec.js`.
2. `cheaper resources` in the sandbox: the sentence comes first, both columns cover the same period.
3. Stop the engine and run it again: it says the engine is stopped and shows the last figures with their time.

## US6 - clean-up

1. `cli/test/stores.test.js`, `cli/test/processes.test.js`, `cli/test/maintenance.test.js`.
2. The 90-day simulation: working data at most 200 MB, history totals equal before and after sealing.

## US7 - the profile switch

Pick Speed, off, reload, on: Speed is back. Repeat with `cheaper profile off` and `on`, in the desktop app and on the website admin page.

## US8 - removal

Remove the planted feature through the normal steps. Start with a saved switch for it: one message, no error. Old reports still show it.

## Real Claude traffic (not before 2026-12-27 without paid keys)

1. The owner agrees to connect their own Claude Code, in observe mode.
2. `cheaper connect` and one ordinary terminal session in auto mode.
3. In that session, `/status` shows "Auto mode server" as `Enabled`, before the first answer and again after it. If it does not, or Claude starts to
   refuse actions it allowed before, run `cheaper disconnect` and report it: Cheaper has damaged the safety check (FR-068).
4. `cheaper connect status` counts the session as routed. `cheaper resources` shows its requests. The provider refused nothing.
5. `cheaper disconnect`. The next session goes straight to the provider.
