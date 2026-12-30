# Research: Rule compaction

All probes ran on 2026-12-29, macOS. Code was read at `origin/dev` `3719f6a3` (plugin 0.5.16).

## R1 How the probes were made

The real `claude` program ran with a throwaway home folder, invented instruction files that each hold one marker word, and `ANTHROPIC_BASE_URL` set to a local stand-in server that kept the request body. The key was a dummy. No account, no paid token, no real rule file. A case counts only because the baseline showed every marker.

Program versions: 2.1.346 (command line) and 2.1.358 (the one the desktop app starts). First attempt gave no markers at all: Claude Code refuses instruction files inside a session's scratchpad folder. **A test fixture for this feature must not sit under such a path, and must prove its own baseline first.**

## R2 Results: Claude Code

"Original" is the user's file, "copy" the shorter text, "loader" one extra file in the user rules folder that imports the copies with `@/absolute/path`. The spec no longer uses a loader; P1 to P16 stand as evidence for `claudeMdExcludes`, the hook order and the sibling places.

| # | Case | What the request held | 2.1.346 | 2.1.358 |
|---|---|---|---|---|
| P1 | Baseline: user `CLAUDE.md` and two user rules | All three | seen | seen |
| P2 | All three listed in `claudeMdExcludes` of the **user** settings file, loader in place | The three copies, no original | seen | seen |
| P3 | As P2, and one copy's path excluded in the project's `settings.local.json` | That copy is gone, the others stay | seen | seen |
| P4 | As P3 from a linked worktree of that project | Same as P3 | seen | not run |
| P5 | As P2, but the project excludes only the **original** (what spec 013 does) | **The copy still loads** | seen | not run |
| P6 | As P2, with one copy missing on disk | **Neither original nor copy, and no error** | seen | not run |
| P7 | A `SessionStart` hook rewrites a copy | The new text is in the same session's first request | seen | seen, also in the interactive terminal and with streaming input |
| P8 | A `SessionStart` hook empties the user settings file | **Not applied in that session**; it is in later ones | seen (print) | seen (interactive terminal) |
| P9 | Project `CLAUDE.md` excluded, `AGENTS.md` beside it | **`AGENTS.md` starts to load** | seen | not run |
| P10 | `AGENTS.md` excluded, copy in `.claude/AGENTS.md` of the same folder | The copy; and nothing when the project has a `CLAUDE.md`, just as for the original | seen | seen |
| P11 | `CLAUDE.md` excluded, copy in `.claude/CLAUDE.md` of the same folder, `AGENTS.md` present | The copy; `AGENTS.md` stays out | seen | seen |
| P12 | Both `AGENTS.md` and `.claude/AGENTS.md` exist in one folder | Both load, so there is no free place for a copy | seen | seen |
| P13 | Project rules folder with a loader that imports a file outside the project | **The import is not loaded** (it needs an approval) | seen | not run |
| P14 | Project files excluded in the main checkout, session in a worktree | The worktree's own originals load | seen | not run |
| P15 | Session outside the home folder | An `AGENTS.md` in the home folder does not load; user rules do | seen | not run |
| P16 | `claude -p --safe-mode --tools "" --no-session-persistence --system-prompt ...` | No instruction file, no tool, a request body of 2,199 bytes against 54,132 for a normal one | not run | seen |

P10 was run with the home folder, whose `.claude` is also the config folder. For any other folder it is `unverified` until T010.

The streaming case timed out on 2.1.346 and is claimed for 2.1.358 only.

**Second set, run by review pass 2** (same method, both versions, `-p` only, same result in both). Copies stand as ordinary files in `rules/cheaper-compact/`; no loader, no import. The originals are in the user's `claudeMdExcludes`. **This is the layout the spec now uses.**

| # | Case | What the request held |
|---|---|---|
| Q1 | Baseline without any of it | All three originals |
| Q2 | Three copies, three excludes | The three copies, no original |
| Q3 | As Q2, one copy missing | That rule is gone, no error |
| Q4 | A `SessionStart` hook in the user's settings file rewrites a copy | The new text, same session |
| Q5 | The hook writes a missing copy, or the whole missing folder | The new text, same session |
| Q6 | The hook belongs to a plugin (`--plugin-dir`, not an installed one) | The new text, same session |
| Q7 | The project excludes `**/tone-notes.md` | Original and copy both out |
| Q8 | The project excludes the original's absolute path | The copy still loads |
| Q9 | A copy starts with `paths:` frontmatter | Not loaded at start |
| Q10 | A copy holds the source's text with `@./extra.txt` | **The imported text is not there, no error.** In the original's folder it is |

**T009 (2026-12-29), real `claude` 2.1.346 and the app's 2.1.358 binary in print mode, stand-in model:** a hook of the
installed plugin ran and showed its notice; `resume`, `clear` (terminal), `compact` (terminal and `-p`) and a subagent
behaved (a resumed history keeps the old copy); the `instructions` record has `attachment.files` and no other key.
**Still `unverified`:** the desktop app's own window and its streaming input; a rules folder that is a symlink (install
refuses it); Cowork sessions, where the docs say that imports in user files ask for approval; Linux; any real model.

The transcript's `instructions` record holds an `attachment.files` list with `path`, `type` and `content`, and the imported copies are listed there by their own path. So "what loaded" can be read by path and length, without the text.

## R3 What the official docs say

[Memory](https://code.claude.com/docs/en/memory), read 2026-12-29:
- `claudeMdExcludes` skips "specific files by path or glob pattern"; patterns match absolute paths; it works at user, project, local and managed level and the lists merge. Only a managed `CLAUDE.md` cannot be excluded. Since 2.1.239 either side of a symlink matches.
- `@path` imports are expanded at launch, relative to the file that holds them, at most four hops deep, never inside code spans or fences. Imports in user files load without a question, "except in Cowork sessions".
- Splitting a file with imports "doesn't reduce its context cost". Only shorter text does.
- By default `AGENTS.md` loads only when no `CLAUDE.md` or `CLAUDE.local.md` exists in the working folder or above. The user's own `CLAUDE.md` and rules do not count for that.
- Block HTML comments and frontmatter are removed before loading, so they cost nothing today.
- "Longer files consume more context and reduce adherence": shorter rules may be followed better. Nobody has measured that for a compacted set here.

[Hooks](https://code.claude.com/docs/en/hooks): text that a hook adds is capped at 10,000 characters; the rest goes to a file that the model is not asked to read. So a hook cannot carry a rule set. The page does not say whether `SessionStart` hooks run before instruction files are read; P7 shows it, the docs do not promise it.

## R4 Other harnesses

| Harness | Way to load other text and keep the original | Evidence | Offered in this spec |
|---|---|---|---|
| Codex CLI 0.147.0 | `AGENTS.override.md` beside `AGENTS.md` wins, one file per folder ([docs](https://learn.chatgpt.com/docs/agent-configuration/agents-md)) | Docs, and seen: `codex debug prompt-input` showed the override and not the original, at home and project level | Watched, not loaded. Nothing known would notice a changed original (FR-014). Codex is said to accept a `SessionStart` hook; whether it runs before `AGENTS.md` is read is `unverified`. T015 finds out, and this is then the first harness to add |
| Gemini CLI | `context.fileName` renames the file for every folder at once ([docs](https://geminicli.com/docs/cli/gemini-md/)) | Docs only | Report only, `unverified` |
| OpenCode | `instructions` adds files; no way to leave out one `AGENTS.md` ([docs](https://opencode.ai/docs/rules/)) | Docs only | Report only |
| Copilot CLI | `/instructions` switches files per session, by hand ([docs](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-custom-instructions)) | Docs only | Report only. It also reads `.claude/CLAUDE.md`, see FR-019 |
| Grok, Pi, Cursor | Not researched for this spec | none | Report only, `unverified` |

## R5 What a session really loads (the baseline)

Measured by the coordinator in one real session of this repository; the total and the parts are quoted, not re-measured. File sizes on disk were read again on 2026-12-29 and have moved since.

| Part | Bytes | Share |
|---|---|---|
| User `CLAUDE.md` | 32,536 | 13% |
| 21 user rule files (the total less the other parts) | 165,733 | 66% |
| Two `AGENTS.md` files (home folder and its `.claude`) | 43,715 | 17% |
| Memory index | 10,191 | 4% |
| **25 files** | **252,175** | 100% |

The rules folder held 25 files then and 28 now, and 21 loaded. Why 21 and not 25 is `unverified`; this project's local settings hold 14 `claudeMdExcludes` entries today, which does not explain the figure by itself. The record of another recent session was read by path and length only: 41 files, and a first request of 270,529 input tokens. Sessions differ that much. So sizes must come from what loaded, never from the folder. The session's folder was a worktree outside the home folder, yet both `AGENTS.md` files loaded, which P15 would not predict; the reason is `unverified` and is one more ground for reading the record instead of modelling the paths.

At 3.5 characters per token the 252,175 bytes are about 72,000 tokens, an estimate, 42% of that session's first request (170,896 tokens). The owner's "100,000 to 30,000" is a ratio to aim for; the text measured here is nearer 72,000. A third of the bytes is not a third of the tokens: shortened text has more numbers, paths and commands for each word, and these take more tokens for each character. How much more is `unverified`; FR-022 measures it.

**What a build costs against what it saves** (`unverified`, from the estimate factor 4 in the plan): the first build of 198,269 bytes would use about 230,000 tokens once, and each session start then carries about 38,000 tokens less. A file that changes daily and is rebuilt daily can cost more than it saves; hence FR-027 and FR-028.

## R6 Decisions

| Decision | Why | Not chosen |
|---|---|---|
| Copies are ordinary rule files, one for each source | Q2, Q9. The docs say that imports in user files ask for approval in Cowork; a refusal would take away **every** rule at once. There is also no single file whose loss does that, `paths:` keeps its meaning, and a name pattern in a project leaves the copy out too (Q7). Price: 013 must skip this folder, one line in `ruleFiles` | A loader with imports (P2), the author's first choice |
| The guard is a hook in the user's settings file, written in the same write as the excludes | Q4, Q5. Excludes and guard come and go together, so switching off the plugin cannot leave unchecked copies | A plugin hook (Q6 shows that it would work) |
| The program puts lost text back, from the source, whole blocks | It cannot invent anything and it ends: at worst the copy is the source again | Sending findings back to the writer, who may argue or lose something else |
| Exclude the originals at user level | P2, Q2. The originals keep their path and bytes, so hooks, tests, other tools and spec 013 go on reading them | Overwriting the files: loses the source, breaks readers, and 013 would see changed rules. A hook that prints the rules: 10,000 characters. One merged file: 013 could no longer leave out a single rule |
| Verified copies and manifest live in the Claude config folder, not in `~/.cheaper` | P6: if they vanish, the rules vanish silently, and people do delete `~/.cheaper` | `~/.cheaper/...` |
| When a source changes, put the current original's **bytes** into the copy's place | P7 against P8: file contents reach the same session, settings do not | Editing the settings from the hook |
| Moved background points to the original file | It is already whole, on disk, at a known path. A second document could go stale | A separate history document (used only where the owner edits his source in place, T012) |
| Ledger, program check, then a separate model call with planted faults | The owner's condition. A reviewer that cannot find a planted loss has shown nothing | Model judgement alone; program check alone |
