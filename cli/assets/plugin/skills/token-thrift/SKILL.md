---
name: token-thrift
description: Spend fewer tokens on a task without losing correctness. Use when planning multi-step work, delegating to subagents, reading large files or logs, or when a session is getting long.
---

# Token thrift

Output costs about 5x input, and every turn re-sends the whole context. Cut both, never correctness.

## Output
- Give the shortest complete answer. Skip preambles, recaps and restating the question.
- Give one answer, not alternatives, unless the user asked for a choice.
- Edit with targeted diffs. Never rewrite a whole file or echo code the user already has.
- Return structured output (JSON, a table, a single label) when a program or a yes/no reads it.
- Write minimal code: no speculative helpers, options or unused branches.

## Input
- Read line ranges or one function, not whole files. Grep first to find the lines.
- Point at `path:line` instead of pasting content that is already on disk.
- Use quiet flags and terse tools. Filter logs to the error lines with head, tail or grep.
- Select tests by blast radius. Never paste full-suite output.
- Prefer one short example to several; often none is needed.
- Skip lockfiles, vendored code, build output and binaries. Describe them by size and type.
- Use a symbol search or file list, not a directory dump.

## Calls
- Run independent tool calls in parallel in one turn, and group related edits.
- Do deterministic work in code (grep, sort, count, format), not in the model.
- When a call fails, fix the cause. Do not re-send the same failing request.
- Never poll whether background work is done. Wait for its completion notice.
- Read before acting: a wrong answer and its fix cost twice.

## Subagents
- Delegate only when the subagent's private reading far outweighs the brief plus its result.
- Size each agent to its subtask: Haiku for mechanical work, Sonnet for ordinary work, Opus only when correctness is critical.
- Brief in a few lines: the goal, the files, what done looks like. Never copy the conversation.
- Ask for conclusions with `path:line` evidence, not file dumps.
- Plan once with the strong model, then have a cheap model carry the plan out.
- Lower the effort or thinking setting for mechanical work.

## Session
- Compact at a natural break before the context gets large. Start a fresh session for a new task.
- Check with a test instead of re-reading the code.
- Use plan mode for large changes, so mistakes are caught before they are coded.
- Keep always-loaded instruction files short, and load detail on demand.
