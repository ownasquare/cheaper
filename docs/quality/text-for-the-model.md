# Text Cheaper gives a model

Spec 007 FR-019, tasks T030 to T032. Landed 2026-12-24, plugin 0.5.5.

## Why

The default texts asked for the fewest words, line ranges instead of whole files, lower effort and smaller models. Any of
these can lower the quality of an answer, and nothing had shown that they do not. The owner requires no quality loss, so
a default install now asks for none of them. They remain available as a choice.

## What a default install gives a model

| Text | Now |
|---|---|
| Session-start policy (`hooks/context/router-policy.md`) | Risky work goes to a stronger model, parallel calls, no polling, correctness before cost, the savings line. Sent once per session |
| Reminder every 25 prompts (`thrift.js`) | Risky work, correctness, savings line |
| Compaction instructions | Not sent |
| Skill and subagent descriptions | They start only when the person asks. The top-tier solver is unchanged |
| Rule files of other tools (`stop_trippin.js`) | "Verify first" only, word for word as before |

Skill and subagent bodies are unchanged: a model reads them only when one is started.

## How to choose saving

| What | Choice | What is lost |
|---|---|---|
| "Spend fewer tokens" for Codex, Cursor, Copilot, Gemini, Grok, OpenCode, Pi | `cheaper stop-trippin --thrift` (`--no-thrift` removes it) | Shorter answers, less reading, less effort |
| Compaction instructions | `CHEAPER_COMPACT_GUIDE=1` | File contents and tool output drop out of the summary |
| Claude Code skills | Ask for the `token-thrift` or `adaptive-model-router` skill | Shorter answers, or a smaller model |

The choice of `--thrift` is marked inside Cheaper's own block, so a later install keeps it. A block with that section and no
mark was written before it was a choice, and an install removes it. Text outside the markers is never touched.

## Upgrade (from the published 0.4.2 or a later build)

- `cheaper install` leaves one policy hook, at session start, and removes the old per-prompt entry. `cheaper status` calls a
  leftover entry `stale`.
- Servers that an earlier install switched off without a recorded yes are named, with `cheaper tools restore`. At a
  terminal it also asks (Enter is no, and a no is remembered). Without a terminal no server changes. A yes given between
  the day installs began to ask and this change was not recorded, so it can be named once too.
- Nothing changes until `cheaper install` runs.

## Proof

`cli/test/loss_policy_text.test.js` scans every default text against `cli/test/fixtures/asks_for_less.json`, checks that the
texts shipped before are caught, that a planted sentence fails and that each choice still works. The list is a set of
patterns: it catches these wordings, not every way to ask for less. Whether the remaining texts change answers is not
measured (spec owner question 7). Related tests: `thrift_hooks`, `thrift_budget`, `stop_trippin`, `install`, `compaction`,
`freshness`, `inject_tagline`.
