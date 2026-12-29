# 010 Idle-thread advisor

**Who:** Cheaper users running Claude Code with the plugin. Owner request, 2026-12-29.
**Why:** an idle thread re-reads its whole conversation once its prompt cache expires. Owner: add "a feature in cheaper that we can use to lower token spend especially around starting new threads versus reloading an existing one when it has sat idle past the cache lifetime. Make sure to add the toggle for the feature and set it on by default".
**Where:** `cli/assets/plugin/hooks/thrift.js`, `cli/assets/gateway/app/features.py`.

## Requirements
1. A switch `idle_thread_advisor` in the Features tab, default on (env `CHEAPER_IDLE_ADVISOR`). The hook reads the same store with the same precedence; an unreadable store is off; Quality holds it off like every default-on feature.
2. Idle threshold is the session's own cache lifetime from the transcript (5 or 60 min), else 60. `CHEAPER_STALE_MINUTES` overrides; 0 disables.
3. The notice appears on resume (before a prompt is typed) or at the next prompt, once per idle gap, only above 40k context. It is a `systemMessage` (no model tokens) and blocks nothing.
4. One line at session start tells the model the cheapest order: background command, subagent or fork, new thread; prefer fresh over reloading an expired one unless its context is needed.
5. No saving is claimed or recorded.

Out of scope: blocking a prompt, other harnesses, detecting a target thread's idle time before a message is sent to it, `cli/scripts/thread-watchdog.js` (it resumes unfinished work, which needs its context).

## Acceptance and done
`cli/test/thrift_hooks.test.js` and `cli/assets/gateway/tests/test_features*.py` pass; the doc is written; landed on `origin/dev`.

## Process note
A small change: one spec file, not the full Spec Kit set.
