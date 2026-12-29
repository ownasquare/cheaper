# 014 rule compaction: review pass 2 checklist

- Reviewer: Claude Opus 5.6 (`claude-opus-5-6`), high effort. Did not write the spec.
- Reviewed commit: `c8e132a7` (branch `rule-compaction`)
- Scope: spec.md, research.md, plan.md, tasks.md, checklists/requirements.md. Documents only.
- To resume: start at the first unticked line.

## Read
- [x] R1 spec.md
- [x] R2 research.md
- [x] R3 plan.md
- [x] R4 tasks.md
- [x] R5 checklists/requirements.md

## Attack
- [x] A1 ways the model loses a requirement (missing, stale, excluded original, 013, hand-excluded rule, plugin disabled, crash in install or restore, worktrees, symlinks)
- [x] A2 strength-word and number rules: can a meaning change pass
- [x] A3 scope: what can be cut or deferred; smallest slice order
- [x] A4 "history moves to a linked doc" versus "the original is that doc"
- [x] A5 the 79% / 48% / 36% arithmetic

- [x] N1 owner, mid-review: automatic watching and re-compaction while the switch is on
- [x] N2 owner, mid-review: judged by meaning, anything lost is put back and checked again

## Fit
- [x] F1 every owner requirement maps to a requirement, a task and a test
- [x] F2 required sections present; tasks name files, test, done condition
- [x] F3 claims about existing source checked against the code
- [x] F4 public repository: no private content
- [x] F5 the documents agree with each other after the fixes

## Findings

### Probe run by this review (2026-12-29, 2.1.346 and 2.1.358, same result in both, print mode)
Invented files, throwaway home, dummy key, local stand-in server; the baseline showed all three originals.
Layout tried: copies as ordinary files under `rules/cheaper-compact/`, no loader, no import; originals in the user's `claudeMdExcludes`.

| Case | Seen |
|---|---|
| Copies plus excludes | the three copies, no original |
| One copy missing | that rule is gone, no error |
| Settings hook rewrites a copy / writes a missing one / writes the whole folder | the new text is in the same session |
| Plugin hook (`--plugin-dir`) rewrites a copy | the new text is in the same session |
| Project excludes the original by name pattern `**/tone-notes.md` | original and copy both out |
| Project excludes the original by path | the copy still loads |
| Copy has `paths:` frontmatter | not loaded at start |
| Fallback bytes hold `@./extra.txt` | **the imported text is lost**; from the original's own folder it loads |

### A1 (loss paths found)
1. Cowork may refuse imports in user files: with loader and imports **every** rule would be gone. Fix: no imports.
2. Plugin off or removed while a set is installed: stale copies. Fix: the check is a hook in the same settings file and the same write as the excludes.
3. FR-018 let the loader be replaced although the user's settings could not be edited: every rule gone. Fix: copies stay until the excludes are read back as gone.
4. A source that gains a relative import after install: lost in the fallback. Fix: made absolute.
5. Following a project's exclusions wrote a second list that could disagree with the first, so that a rule was missing for a session. Fix: 014 writes no project file; 013 writes both paths in one entry.
6. A rules folder that is a symlink would put copies in somebody's repository. Fix: refused.
7. A temporary file ending in `.md` in the rules folder could load twice. Fix: other name, other folder.

### A2 (meaning changes that passed the program check)
may to may not (added word never checked); only to except (one class); at least to at most; two numbers swapped; a condition dropped; several prohibitions sharing one "never"; number words; an imperative without a strength word marked as moved; a copy line that no entry claims.

### A5
All rows add up. Two notes: 198,269 is before the eligibility test, so "at most"; the target is in tokens and the table in bytes.

### A3 (scope and order)
Cut: the loader with imports, the search of up to 1,000 projects, every write to a project's settings file and the clean-up between 013 and 014 that came with it, the guard at each prompt, the extra script for the continuation check (now part of `compare`), sending findings back to the writer.
Later (slice 4): one entry for 013 and 014, project and folder files, other harnesses.
First (slice 1): T001, T005, T003, T012. No model call, hook, setting or switch of Cheaper is needed for the owner to measure his own rules. Before, T012 also needed the continuation check and the measuring pair, which stood last or had no task.

### A4
"The original is the linked doc" is sound for a loaded copy: whole, never out of date, named in the first line. It is another way than the owner's words suggest, so the spec now says so. It does not hold for his own set, where the original is replaced: a real document is required there and `check --moved-to` compares it byte for byte.

### N1
D1 is turned round. FR-003, FR-006, FR-013, SC-004 and the "on by default" table rewritten; FR-026 to FR-028, SC-011 and T013 are new. Conflicts: constitution V (must be asked for), constitution IV (evidence first), 007 rule 6 and proof D. The release gate only asks for the exception entry; its proof rule skips `CLIENT_SIDE` rows and cannot see the conflict.

### N2
FR-011 judges every entry with a quote; FR-012 puts whole source blocks back by program, then a new run judges again; the 5 planted losses are now ones that the word check lets through; SC-010 and T005 test it, a change made on purpose included.

### F (fit)
- F1: "any harness" is met by watching only outside Claude Code. Everything else maps.
- F2: `cheaper plan-score` 1.00 after the fixes. It shows that things are written down.
- F3 checked in the code at `origin/dev`: `advisorOn`, `_state_of`, `SYNC`, `ruleFiles`, `writeSettings`, the release gate, `dewireStandaloneHook`, the plugin manifest rule, that the 17 CLI and 9 gateway test files checked by name exist, and that `claude --help` lists the four flags the plan uses. Not checked: the line numbers in plan step 16.
- F4: nothing private found in the five files.

### Left open
1. D1 and D3 for the owner; D2 stands.
2. "Any harness": T015.
3. Unverified: desktop app window, Cowork, `resume`, `clear`, `compact`, subagents, Linux, home folder sessions, cost of a build, tokens against bytes.
4. Two runs of one model can share a blind spot.
5. Hooks switched off while a set is loaded: an edited source goes unnoticed until the next `cheaper` command.
6. The parts this pass wrote have had no other reader (CHK18).
