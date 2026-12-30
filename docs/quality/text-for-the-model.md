# Text Cheaper gives a model

Spec 007 FR-019, tasks T030 to T032. Landed 2026-12-24, plugin 0.5.5.

## Why

The default texts asked for the fewest words, line ranges instead of whole files, lower effort and smaller models. Any of
these can lower the quality of an answer, and nothing had shown that they do not. The owner requires no quality loss, so
a default install asks for none of them, with one named exception since spec 016 (below). They remain available as a
choice.

## What a default install gives a model

| Text | Now |
|---|---|
| Session-start policy (`hooks/context/router-policy.md`) | Risky work goes to a stronger model, parallel calls, no polling, correctness before cost, the savings line. Sent once per session |
| Reminder every 25 prompts (`thrift.js`) | Risky work, correctness, savings line |
| Compaction instructions | Not sent |
| Skill and subagent descriptions | They start only when the person asks, or, for the script runner, when its line is in the session. The Opus solver offers itself only to a session known to run a weaker model (0.5.6, below) |
| Script-runner line (spec 016, the named exception) | Run scripts and read their output through a helper agent on the cheapest model. On by default; switch `script_runner` (below) |
| Rule files of other tools (`stop_trippin.js`) | "Verify first" only, word for word as before |

Skill and subagent bodies are unchanged: a model reads them only when one is started.

## Sent by default: the script runner (spec 016)

This is the one exception to spec 007 FR-019. The owner asked on 2026-12-29 for "a new feature in cheaper and turned on
by default": "if a script is being called or a readback on a script is being done by AI, that is using the cheapest
possible model". The instruction (at most 800 characters, `cli/assets/plugin/hooks/script_rule.js`) asks the session to
hand test, build, gate and other script runs, and the reading of their output, to the agent `cheaper-script-runner`
(`model: haiku`, `effort: low`, tools Bash and Read). Output under about 8 KB stays in the session, and so does the
finding and fixing of a failure. Turning the switch off sends one line at the next prompt that withdraws it.

What can be lost: the helper's report is shorter than the output, so the session's model does not see what the helper
left out; a helper on a cheaper model can report wrongly; it does not see the user's instruction files. The exit code and
counts are always asked for, `UNKNOWN` is allowed, and no saving is claimed. `cli/test/loss_policy_text.test.js` scans the
instruction under both agent names and allows the pattern `smaller_model` for this text only.

## Sent only when chosen: the plan gate (spec 011, plugin 0.5.10)

With the `plan_gate` switch on, a typed speckit-analyze or speckit-implement command gives the model this, built from
finding codes and ids only, at most 25 findings and 3,000 characters:

> [Cheaper plan score] `<directory>` scored `<n>` (minimum `<m>`). Findings (`<count>`): `- <code> <id>` ...
> After the analysis, fix each finding in the spec, plan or tasks, or list it there with the reason it stays.
> The score shows that things are written down, not that they are right.

It asks for more written down, not for less reading or thinking. A default install does not send it.
`cli/test/loss_policy_text.test.js` scans it and checks the default.

## Sent only when chosen: block handover (spec 012, plugin 0.5.12)

With the `block_handover` switch on, the model is given `BLOCK_RULE` from `thrift.js` (under 900 characters): at the end
of a block of long-running work, commit and push, write a brief under 2 KB, continue in a new session with the same
title and tell the user the old one can be archived. What can be lost: anything the brief leaves out. A default install does not send it.

## Sent only when rules were excluded: rule diet (spec 013, plugin 0.5.14)

With the `rule_diet` switch `on` and rules excluded in the project, session start adds one line of at most 600
characters: `[Cheaper rules] Not loaded in this project, no sign of use in its history: <names>. If the task touches
one, read <rules folder>/<name>.md first.` What can be lost: a rule the history shows no sign of is not loaded unless
the model reads it. A default install does not send it.

## Sent only when MCP servers were switched off: MCP diet (spec 015, plugin 0.5.17)

With the `mcp_diet` switch `on` and servers switched off in the project, session start adds one line of at most 400
characters: `[Cheaper mcp] Off in this project, never called in its history: <names>. If the task needs one, run
"cheaper mcp keep <name>" and tell the user; it may need a new session.` What can be lost: the model cannot call those
servers' tools until one is kept. A default install does not send it.

## Sent only with a loaded copy: rule compaction (spec 014)

Two texts reach the model, only once a set is installed (the switch's shipped default is `on` since spec 014 T008).

- The first line of each copy, loaded in place of the original:
  `Full wording, history and examples: <file>. Relative paths here start from <folder>.`, so the model can read the whole
  original. What can be lost: background moved out of the copy is not loaded unless the model reads that file.
- The guard's line at session start, at most 600 characters, only when there is something to say:
  `Cheaper rule compaction: <parts>.` The parts are: a rule could not be written, read this now; cannot be read; a
  settings entry was removed by hand, so the full rules are used; in this project these rules do not apply, although
  they loaded; changed since checked, full text used.

The plugin hook (`thrift.js`, 0.5.24) adds nothing for the model: its first notice and run notices are shown to the user.

## The Opus solver (plugin 0.5.6)

`router-solver-opus` used to say "Use whenever" a task is risky, whatever model the session ran. On a session running a
model stronger than Opus that hands work to a weaker model, against the owner's rule of no quality loss. Its description
now offers it unasked only when the session's model is known to be weaker than Opus (Haiku or Sonnet). Opus, a stronger
model or an unknown one keeps the work. Asking for it by name still works; the name, model and body are unchanged.

`cheaper install` copies the new file over the old one, `cheaper status` calls an old copy `stale`, and the plugin copy
moves with the version. Proof: `cli/test/opus_offer.test.js` checks the description, rejects the old one and checks the
installed bytes. It checks wording; whether a model obeys it is not measured. The session-start policy and the plugin
description already send risky work only to a "stronger-model" subagent and are unchanged.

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
  leftover entry `stale`. Since spec 016 a plain install also wires two script-runner commands, at session start and at
  each prompt.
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
