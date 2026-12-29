# Implementation Plan: Spend notices and the plan score

**Spec**: [spec.md](spec.md) | **Tasks**: [tasks.md](tasks.md) | **Stack**: Node (no dependencies, `node:test`) for the CLI and plugin; Python (pytest) for the registry.

## Approach

1. **Switches in the plugin.** Add `switches()` to `thrift.js`: read the store once, return `{id: boolean}` for the four ids by FR-002. `advisorOn()` keeps its own rule (on by default, held by Quality) and its tests; do not merge the two.
2. **Counting.** `scanTranscript(file, st, onLine)` gets an optional third argument, called for each complete, non-sidechain line. It is passed only when a turn notice is on, so with the switches off the scan is as today. The collector pairs `tool_use` blocks (`id`, `name`, `input`) with `tool_result` blocks (`tool_use_id`, `content` text, `is_error`) by id. It lives in memory only and is never part of what `Object.assign(st, ...)` stores.
3. **Why the transcript and not PostToolUse.** A new tool-call hook would start a process at every call and would need a reinstall to follow the switch. The transcript is already open here.
4. **Parallel sessions.** `recentTranscripts` sorts newest first and stops at `maxBytes`, so one large file can hide all others: call it with `maxBytes` = `Infinity`, `days` = minutes / 1440, and leave its other caller (`unusedNotice`) alone. Drop `<session_id>.jsonl`. It uses `Date.now()`, so tests set file times from the real clock, as the unused-server test does.
5. **Wording** (counts vary):
   - "The last turn ran 9 repo-wide searches, which added ~14k tokens that later turns send again. If you know the folder or file, name it in the prompt; the model then does not see matches elsewhere."
   - "The last turn read 2 files whole (~31k tokens, largest app.py ~18k), and later turns send that text again. Asking for the part you need is smaller; the model then does not see the rest of the file."
   - "4 other Claude Code sessions wrote to their transcript in the last 5 min. Each sends its own context again on every turn. Closing one you no longer need stops that; its context is then gone."
6. **Scorer.** `plan_score.js` exports a pure `score({spec, plan, tasks}, min)` (strings or null) and `run(argv)`. Linear regular expressions; a range expands to at most 200 ids; a file over 2 MB is exit 2. `Math.floor(100 * x + 1e-9) / 100`.
7. **Gate.** `thrift.js` may not `require` CLI code (three installed copies), so it starts `cheaper plan-score <dir> --min N --json` as `inject-tagline-cmd.js` does: `CHEAPER_BIN`, the sibling of node, then PATH; 4 s limit; exit 0 or 1 and the right `schema`, else FR-015's message. The hook builds the text itself from `code` and `id`, checks ids against `^(FR|SC|US|T)-?\d+[a-z]?$`, and removes everything but `[\w.-]` from the directory name. The text follows the policy or reminder when one is due in the same prompt. It reads `ev.prompt` only for the match and stores none of it. Update the file header, which today says nothing about the prompt or starting a process.
8. **Registry.** Four rows after `idle_thread_advisor`; `CLIENT_SIDE` gets the four ids, which already keeps them out of attribution and conformance. Summary at most 400 and proof at most 600 characters (the web page cuts there). Each proof says: advice only, saving not measured, needs plugin 0.5.10.

## Constitution amendment (exact text for T006)

> ### IX. A plan is scored before code
>
> Work that has a spec MUST have its spec, plan and tasks scored with `cheaper plan-score` after speckit-analyze and before implementation. The score MUST be at least 0.80 on a scale of 0 to 1. Each finding MUST be fixed in the spec, plan or tasks as part of the updates after speckit-analyze, or be listed there with the reason it stays. The formula is `proposed` until it has been checked against finished work, so no hook or CI step blocks on it. The score shows that things are written down, not that they are right, and does not replace a review.
>
> *Why*: the owner, 2026-12-29: a rating and coverage check should decide "if a plan is good enough".

Also: version 1.1.0, Last Amended 2026-12-29, and one line under Development Workflow that names the command. Specs written before 1.1.0 are not rescored.

## Constitution check

| Principle | How this plan meets it |
|---|---|
| I Never break the harness | Nothing blocks; any fault gives no notice; nothing is in the path of a request |
| II Machine first | Off costs nothing; no new hook; one short process, only at a gate prompt; SC-006 measures the rest |
| III Honest numbers | No saving claimed; sizes marked `~`; thresholds and weights `proposed` |
| IV Evidence | All default off; nothing uncalibrated blocks. 0.80 is the owner's number and still only reports |
| V User in control | Four switches, live at the next prompt, kept in the store; no other program's settings change |
| VI Bounded | The one process has a 4 s limit; state gains one boolean per session file |
| VII Content stays local | No path, command or prompt text stored (a file's base name is shown once, never saved); findings carry ids only |
| IX A plan is scored (new) | Self-scored 1.00 with a throwaway version; T001 repeats it |
| VIII Test and document | Each task names both, and a planted fault |

## Mandate pillars

Speed: SC-006. Reliability: FR-009, FR-015. Convenience: notices need no action; the gate finds its directory. Consistency: the same switch control as every other feature. Redundancy: N/A, local and read-only.

## Risks and rollback

- **Notices become noise**: off by default, thresholds adjustable, FR-008 shows once per crossing. **Wrong counts from an unknown transcript shape**: silence or too low; T007 checks a live session before anything is called working.
- **A switch before its code**: the registry rows land last (T005), so no released state has a switch that does nothing.
- **Rollback**: switch off; or revert the task's commit, bump the plugin and run `cheaper install plugin`. Unknown ids in the store are ignored by `features.py`.
- **Other owners**: none needed. `app.py` and the router are not touched. **Must not be touched**: `hooks.json`, `advisorOn()` behaviour, `docs/release/feature-exceptions.json`, the desktop and web repositories.
