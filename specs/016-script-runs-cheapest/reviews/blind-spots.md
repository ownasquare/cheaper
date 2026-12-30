# Blind-spot questions (2026-12-30)

Answered from the source and the runs of that day. "Open" rows are not fixed yet.

| Question | Answer |
|---|---|
| Two sessions write the standalone state at once? | Each writes a temp file and renames it: one entry can be lost, never a broken file. Effect: one repeated instruction, or no withdrawal for that session. Named in the feature doc. |
| Off switch: can the list and the hook disagree? | Both handle `rule_compact` and `script_runner` as hook-read switches (`_HOOK_READ_SWITCHES` in `features.py`); a table test compares them case by case. A non-truthy variable value reads off in the hook. |
| Plain install, then a different `CLAUDE_CONFIG_DIR`? | Installer and hook both take the variable, else `~/.claude`. A session run with a configuration folder that was never installed into gets neither the commands nor the text. |
| Uninstall after only part of the files remain? | `install.js` looks for the hook file, the state file and its temp files; covered by `script_rule_install.test.js`. |
| The helper does not see the user's instruction files. What breaks? | Rules such as a required launcher reach it only if the session puts them in the hand-over. The instruction asks for that; nothing enforces it. Known risk (spec, risks table). |
| A hook of the user tells the helper to hand the work on again? | Seen once live: a tool hook suggested another agent; the helper ran the command itself. It has no tool to start an agent. |
| Where does the helper put its log? | The agent file does not say. In the three live runs it wrote outside the repository, but a log inside it would change `git status` (SC-002). **Open**: say "outside the repository" in the agent file, with a plugin version and manifest change. |
| What can no test catch? | Whether the session's model chooses to hand off, and whether a resumed session keeps its id. Both need live sessions (not run: weekly limit). |
| Another tool that reads the same Claude settings runs the plain hook? | Unverified; listed in the spec. |
