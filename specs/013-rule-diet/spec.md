# Feature Specification: 013 Rule diet

**Who:** people whose Claude Code rules folder (`~/.claude/rules`) has grown large. Owner request, 2026-12-29. Built by the rule-diet thread; reviewed by the coordinator.
**What:** a switch, `rule_diet`, that finds which global rules a project's own history shows no sign of, reports them (`shadow`), and, once the user chooses `on`, keeps them out of new sessions in that project.
**Why:** every rule file without `paths:` frontmatter is loaded into every new session. Owner: "optimize global rules based on which ones apply to the chat threads and which ones don't so that we don't load rules that never actually get used or applied based on historical context (wait and monitor first approach ...) ... Make sure to add it as a feature toggle too".
**When:** checked at most once a day per project, started at session start. A change reaches sessions that start afterwards.
**Where:** this repository, CLI, plugin hook and feature registry (files in [plan.md](plan.md)). Claude Code on macOS and Linux.
**How:** Claude Code's own `claudeMdExcludes` setting, written to the project's untracked `.claude/settings.local.json`. No rule file is edited or moved.

## Current state (checked 2026-12-29, `165b68f0`, Claude Code 2.1.358)

- Nothing in Cheaper chooses rules. The plugin's daily memory notice counts every rule file and ignores `claudeMdExcludes`, so it overstates; it also misses rule files in subfolders.
- `claudeMdExcludes` works for user rules, though the docs do not say so. In one project the 10 sessions checked before a 14-entry list was written loaded 32 to 37 user rules, all 14 among them; the 4 checked after it loaded 23 and none of the 14. Read from the file paths in the transcripts' `instructions` record, whose shape is undocumented.
- Docs: in a git repository, subfolder and worktree sessions all use `settings.local.json` at the **main checkout's root** (since 2.1.211). Arrays merge across settings layers. Either side of a symlinked rule matches (since 2.1.239).
- Size and speed on the owner's Mac, one busy project: about 700 transcripts and 4 GB for 9 days. Reading them ran at 5 to 7 MB/s, nearly all of it disk time, so one full pass takes about 10 minutes.
- Trial of the rule below on that project, newest 521 MB only: of 25 rules 2 could not be judged, 20 showed a sign of use, 3 had none so far. **Expect few candidates in a busy project, and most of the gain in projects that use a small part of the rules.**

## User stories

### US1 (P1) See which rules this project does not use
**Given** the switch is `shadow` and the history has been read in full, **When** the user runs `cheaper rules status`, **Then** each rule is listed with a verdict and an estimated token size, and no settings file has changed.

### US2 (P1) Leave them out of new sessions
**Given** the switch is `on` and a rule is a candidate, **When** a sync finishes and a new session starts in that project or one of its worktrees, **Then** the rule is not loaded, one short line tells the model which rules are off and where to read them, and other projects still load it.

### US3 (P1) Get everything back
**Given** Cheaper excluded rules in two projects, **When** the user runs `cheaper rules restore`, turns the switch to `off` or `shadow`, or uninstalls Cheaper, **Then** only Cheaper's entries are removed, in both projects, and the user's own entries stay.

### US4 (P2) A rule comes back when it is needed
**Given** an excluded rule, **When** one of its signals appears in a later session, or the user runs `cheaper rules keep <name>`, **Then** the entry is removed, at the next sync or at once.

## Requirements

**Switch**
- **FR-001** Feature `rule_diet`, "Rule diet", states `off`, `shadow`, `on`, default `off`, variable `CHEAPER_RULE_DIET`, in `CLIENT_SIDE`, in no savings profile. Its text says that `on` edits a Claude Code settings file. Order: `CHEAPER_LAYERS_DISABLE` (reads as off), stored choice, variable (`shadow` and `on` only), off. An unreadable store leaves the variable. The Features listing shows the state chosen.
- **FR-002** `off`: nothing is scanned or started, unless an exclusion by Cheaper is on record; then a sync restores. `shadow`: scan and report. `on`: the user's consent to scan and exclude.

**Evidence**
- **FR-003** The rules considered are `**/*.md` under the rules folder of the Claude config folder. A rule with `paths:` frontmatter is "loads on demand" and left alone. `CLAUDE.md`, `AGENTS.md` and project rules are never considered.
- **FR-004** A rule's signals are identifiers in its code spans and code blocks: at least 5 characters, with an inner `_`, `.`, `-` or lower-to-upper case change, found in at most 2 rule files. Its file name without `.md` always counts as well, on top of the 3 that FR-008 needs.
- **FR-005** Evidence is an allow-list, read by field: in `assistant` records the `text` blocks and every string in `tool_use` inputs; in main-session `user` records typed text only (no `isMeta`, no `isCompactSummary`, no tool result, `origin` absent or `human`), minus `<system-reminder>` blocks. Everything else is skipped, above all attachments and tool results, which hold the rule text. Subagent transcripts count for their `assistant` records.
- **FR-006** History is every transcript changed in the last 30 days whose folder is the project's, one of its worktrees', or starts with the project's encoded path. When in doubt a folder is included as evidence, since extra evidence only keeps rules. Only main sessions from the project and its worktrees count toward FR-008.
- **FR-007** Progress is saved per transcript, so a scan resumes, newest first. **An unread part of the history never makes a candidate; a signal found in a partial scan does bring a rule back.**
- **FR-008** A rule is a candidate only if all hold: at least 3 signals; none of them or its file name seen in the history; all in-window transcripts read since its signals last changed; at least 10 sessions spanning at least 7 days; the rule itself known for at least 7 days. The numbers are `proposed`. Otherwise it is kept, with the reason: used, cannot judge, not enough history, still reading, too new.
- **FR-009** Protected and never a candidate: a name containing `security`, `secret`, `safety`, `privacy`, `permission`, `credential` or `destructive`; frontmatter `cheaper: keep`; a name kept with `cheaper rules keep`.

**Acting**
- **FR-010** `on` adds the absolute path of each candidate to `claudeMdExcludes` in the main checkout's `.claude/settings.local.json` and records exactly what it added. While rule compaction holds a copy of that rule (014 FR-016), the copy's path is added in the same write, under the rule's name, and leaves whenever the rule's own path leaves (FR-012 to FR-014); a rule the user excluded gets no copy's path from Cheaper. Never the user-level or shared project file. Other keys, order, indent and mode are kept; a backup is made first; the write is atomic; an unchanged set writes nothing.
- **FR-011** It writes nothing and says why when: the file is not valid JSON or the key is not an array; the file or its `.claude` folder is a symlink; git tracks the file or does not ignore it (the message names the `.gitignore` line); the project is the home folder; the root is not the user's; a rule's path has glob characters; the system is Windows, where only reporting is offered.
- **FR-012** The user's entries are never changed or recorded. If the user deletes an entry Cheaper added, Cheaper does not add it again until `cheaper rules unkeep <name>`.
- **FR-013** A sync removes Cheaper's entry when the rule is used again, protected, kept, changed, or its file is gone. Under `off` or `shadow`, a sync from any project restores **all** recorded projects and the daily limit does not apply.
- **FR-014** Restore removes only recorded entries that are still there, then the key, file and folder only if Cheaper created them and they are empty. A file it cannot parse keeps its record and is reported. `cheaper uninstall` and `--purge` restore first; while a record is left, a purge is refused and uninstall keeps the `cheaper` command.
- **FR-015** One scan runs at a time; a second one ends at once. Writes take a short lock and re-read the switch, the record and the file just before writing, so a restore made during a scan is not undone.

**Surfaces**
- **FR-016** `cheaper rules status [--json]`, `sync`, `restore [--forget-missing]`, `keep <name>`, `unkeep <name>`, with `--project <dir>`. `status` shows state, history read (sessions, days, share of bytes), a verdict per rule, and token estimates (characters / 3.5, labelled "estimate") for rules loaded, excluded and candidate. It claims and records no saving.
- **FR-017** The hook starts `cheaper rules sync` detached at session startup, at most once a day per project, only under FR-002. That run ends itself after 120 seconds of reading at low priority; one started by hand reads to the end, at most 30 minutes.
- **FR-018** While Cheaper's exclusions apply to the project, session start gives the model one line of at most 600 characters: which rules are not loaded and the folder to read them from when a task touches one.
- **FR-019** The plugin's memory notice leaves out files matched by `claudeMdExcludes` and counts rules in subfolders.
- **FR-020** Stored: rule names, verdicts, counts, digests of signals and of transcript paths, and the root folder of each project checked. Never prompts, matched text or transcript paths. Projects with neither an exclusion nor an entry the user deleted are dropped after 90 days, transcript entries when they leave the window.

## Edge cases

Empty or missing rules folder: "no rules". No transcripts: everything kept. A transcript that grew is read again; one that shrank or vanished loses its entry; a broken line is skipped. Rule renamed: a new rule. Deleted, moved or unmounted project with exclusions on record: the record is kept and reported; it follows the folder, also when another folder takes the old path; `cheaper rules restore --forget-missing` drops it and names the entries. Deleted project without exclusions: dropped after 90 days. Older Claude Code (before 2.1.211) does not apply the file in worktrees: said in the doc.

## Success criteria (acceptance criteria)

- **SC-001** In a live project with the switch `on`, the next session's `instructions` record lists 0 excluded rules and all the others; after `restore` and one more session, all are back. Paths only are read.
- **SC-002** After restore, the settings file is byte-identical to the original when nobody else edited it, for 100% of the fixtures (absent, empty key, user entries, tabs).
- **SC-003** Switch `off` and no record: 0 processes started and 0 files written, and hook output equal to 0.5.12.
- **SC-004** The rule text planted in an attachment, tool result, reminder and compact summary gives 0 signs of use; planted in a tool input it gives 1.
- **SC-005** `status` on the owner's Mac reports loaded and excluded tokens within 5% of the rule files' characters / 3.5.
- **SC-006** Peak memory of a sync stays under 250 MB, and session start grows by less than 50 ms (median of 10).

## Out of scope

Other harnesses: none was checked for a real exclude setting, so none is offered (`unverified`). Rewriting, merging or shortening rules. Skills and MCP servers. The desktop and web repositories. **Must not be touched:** `hooks.json`, `switches()` output, `advisorOn()`, the router.

## Clarifications (answered by the author, 2026-12-29)

- *Does `on` wait again after `shadow`?* No. The history is the wait: 7 days and 10 sessions already on disk.
- *Can a rule about style be judged?* Only by its identifiers. A rule with 3 rare identifiers that also guides prose may be excluded wrongly. That is why `shadow` comes first, `keep` exists, and FR-018 names what is off.
- *Does an excluded rule stop showing signs because it is excluded?* Partly. User text, commands and reading the file still count.
- *Is a session already running affected?* `unverified`; the text promises new sessions only.

## Definition of done

FR-001 to FR-020 built with the named tests red without the change and green with it; docs, README, CHANGELOG and stores registry written; landed on `origin/dev`; installed copy read back; SC-001 to SC-006 each recorded with a result or `unverified`.

**Review passes run:** step 2, 2026-12-29, Opus at high effort, code at `337c89ea` ([checklist](reviews/step2-checklist.md)): 14 findings; the fixes and what was left are in [the doc](../../docs/plugin/2026-12-29-rule-diet.md). Step 4, 2026-12-29, Opus at max effort, code at `e574c902` and its test results ([checklist](reviews/step4-checklist.md)): 21 findings for both diets (G1 to G18, and M1 to M3 in 015). Six were P1: entries could stay in a project with no way to take them back. 19 are fixed (`840d8709`, `7ccd4dab`, `4c235c66`, `e6af37c8`); G14 waits for the next plugin version (spec 014 fixed it in `03a9b853`, plugin 0.5.27) and M2 is documented. Step 5, 2026-12-30, Fable at high effort, code at `d544b8a4` ([checklist](reviews/step5-checklist.md)): what changed since step 4, above all 014 T014 (a rule compaction copy leaves and returns with its rule). No way found to lose a setting or to report a restore that did not happen; two P3 findings fixed in `8fafedc6` (S1, S2), four tests and eight mutation rows added. T014's own tests ran green at `d544b8a4` (290 of 290 in 16 files, 100 of 100 changes noticed, as 014's `tasks.md` records); the tests and rows of `8fafedc6` have no run with a result yet: `unverified`. Step 6 is open. Step 6 (Warrior Army Core) was not run: what changed since step 4 is small and steps 4 and 5 found nothing above P3 in it. The step 5 reviewer advised a narrow pass over 014 FR-016 with 013 FR-010 to FR-014; that contract belongs to both 013 and 014 and can go into 014's later passes.
