# Grok sessions use the same alignment-board gate as Claude

Date: 2027-01-01. Repo: cheaper-app.

## What changed

`.claude/hooks/alignment_board_gate.py` accepts Claude's hook payload and Grok's.

Claude sends `tool_name`, `tool_input`, and `session_id`. Grok sends `toolName`, `toolInput`, and `sessionId`. When both session fields are present, `session_id` wins. When neither is present, the hook uses `GROK_SESSION_ID`, then `CLAUDE_SESSION_ID`.

These tools stay allowed before a board read:

| Claude | Grok |
| --- | --- |
| Read | read_file |
| Grep | grep |
| Glob | list_dir |
| TodoWrite | todo_write, todowrite |
| Bash, and only the existing read-only git prefixes | bash, run_terminal_command, run_terminal_cmd |

A read of `docs/alignment/2026-12-20-thread-alignment-board.md` is recorded on pre and on post. The path is taken from `file_path`, then `target_file`, then `path`. Recording on pre means the read unlocks the next tool even when PostToolUse does not run. `.claude/settings.json` runs the post hook for the matcher `Read|read_file`.

`search_replace`, `write`, and every other tool stay blocked until that session's recorded SHA is the board's latest commit on `origin/dev`. A block is still exit 2 with the same first stderr line. The read-only git check is unchanged: the command must equal a listed prefix, or start with that prefix and a space.

## Why

A Grok session in this repo could open the board and still not use any other tool. The gate's allow list and its recorder only understood Claude's names and `file_path`, so a `read_file` of the board never stored a SHA. The script that had to change was the script that blocked the edit.

The tests exist so a Claude-only payload cannot regress, and so a Grok payload records a read and unlocks only that session.

## Procedures

This implements the alignment-board gate: read the board at its current `origin/dev` commit before editing. It follows the rule that a source change ships with its test and its doc.

## What else this affects

Grok loads project `.claude/settings.json` when the folder is trusted, so this is the hook a Grok session in this repo already runs. No second copy was added under `.grok/`. `session_budget.py` is unchanged. Its matcher is the Claude session-start tool, which Grok does not call.

cheaper-desktop `e88a557` and cheaper-web `24b70fa` accept the same Grok payload and still read this board from cheaper-app. The first cheaper-app commit of this change, `0db32d40`, did not include those repos.

## Proof

`python3 .claude/hooks/test_alignment_board_gate.py` runs the real script over stdin. The Claude cases are unchanged. The Grok cases cover a `read_file` of the board on pre, a later `search_replace` and non-git `run_terminal_command` for that `sessionId` only, a blocked `search_replace` before any read, `grep` / `list_dir` / `todo_write` before a read, read-only `run_terminal_command`, a blocked `run_terminal_cmd` commit, a post `read_file` of the board, and a post or pre read of another path that must not write state.
