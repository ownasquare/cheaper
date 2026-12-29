# Feature Specification: 014 Rule compaction

**Who:** people whose instruction files (`CLAUDE.md`, `AGENTS.md`, rule files) load into every new chat. Owner request, 2026-12-29. Built by the rule-compaction thread; reviewed by the owner's review chain.
**What:** a switch, `rule_compact`, on by default, for shorter copies of those files that keep every requirement. Each copy is accounted for line by line, checked by a program and compared by a second model run that did not write it. Only then may it load in place of the original.
**Why:** in one measured session the instruction files were 252,175 bytes, about 42% of the first request ([research.md](research.md) R5), and that text is part of every request afterwards.
**When:** size report and offer: at session start, at most once a day. Building and installing: when the user runs the command. Checking installed copies: at every session start and prompt.
**Where:** this repository: CLI, plugin hook, feature registry (files in [plan.md](plan.md)). Claude Code on macOS and Linux. Other harnesses and Windows: report only.
**How:** Claude Code's own `claudeMdExcludes` leaves the originals out, and one loader file imports the copies (research R2, P2). No original is edited, moved or deleted.

**The owner's words, 2026-12-29:**

> "We will add another feature that will get its own feature toggle (on by default) that focuses on rule compaction of any harness such as Claude with any rules including Claude.md or Agents.md since they always load on new chats."

> "if we compact the rules and we start a new chat thread from this existing one ... with exactly what it needs to continue doing exactly what it's going to do. And we're able to actually measure whether or not with these new modifications where we're removing a lot of the rules that are not needed and don't apply, keeping the rules that absolutely apply, and compressing them so that instead of it being 100,000, it's actually a third of that, like 30,000 tokens. On the compacting itself: it covers every always-loaded rule plus CLAUDE.md, under a zero-loss condition. Every requirement, exception, number, command and permission limit has to survive, tracked line by line, and anything a hook, test or skill reads stays word for word. Repetition and incident history move to a linked doc, and a second task that didn't write it compares old and new before anything is installed."

## Words used here

**Source**: an original instruction file. **Copy**: its shorter version. **Place**: the file that the loader imports for one source; it holds either the verified copy or the source's own bytes, never anything else. **Loader**: `rules/cheaper-compacted.md` in the Claude config folder. **Ledger**: the record that maps each source line to where it went. **013**: the rule diet, `specs/013-rule-diet`.

## Current state (2026-12-29, `origin/dev` `3719f6a3`, plugin 0.5.16)

- Nothing in Cheaper shortens instruction files. The plugin's daily notice names the largest ones and suggests moving detail elsewhere.
- 013 (T001 to T005 landed, off by default) leaves out whole user rules that a project shows no sign of using. It rewrites nothing.
- The way of loading copies was seen working in the real program, and so were three traps: an excluded original with a missing copy means **no rule and no error**; a settings change made at session start comes too late for that session; excluding `CLAUDE.md` can make `AGENTS.md` load (research P6, P8, P9).
- One switch in the registry is `on` by default today, `idle_thread_advisor`. The release gate requires the owner's own words in `docs/release/feature-exceptions.json` for that.
- Spec 007 has no proof record for any feature yet.

## What "on by default" does

| State | What happens |
|---|---|
| `on`, nothing installed (every new user) | The size of what loads is reported, and once a day at most the user is told that a shorter copy can be made. No model call, no settings change, no rule text touched |
| `on`, a set installed | The copies load. Each session start and prompt checks them against the sources |
| `off` | No report and no offer. If a set is installed, the original text is back at the next session start; if the user chose `off`, the set is then removed |

So the switch is on for everybody, and a rule text changes for nobody until that person has built a set, the set has passed both checks, and that person has said yes to installing it.

## What "zero loss" means here (spec 007's words)

- Class of a copy: `rewritten` for lines that were shortened, `on_request` for background that was moved: the copy names the file, and the model can read it whole. Repeated lines whose meaning stays in the same copy are `rewritten`.
- 007 asks for proof C (equality checked for each change) and proof D (a paired comparison of results). **Proof C here is the ledger check, FR-007 to FR-010, plus the independent comparison, FR-011.** That is the condition the owner set.
- **Proof D is not shown**, and part 3 of proof F (does a model go and read the linked file when it needs it) is not shown either. The switch's text, the install question and the doc say so. The continuation check (FR-023) is a small sample and is never called proof D.
- 007 rule 6 says "not proven means off". This feature meets it in its own way: `on` alone changes no text. Installing is the user's choice, with the missing proof named. This is an exception for the owner to confirm (Clarifications, D2).
- A line that cannot be shortened without doubt stays as it is. **Zero loss wins over the one-third target**: a set may miss the target; it may not miss a requirement.

## How 013 and 014 add up

013 answers "does this rule belong in this project?" and leaves whole rules out. 014 answers "how short can the rules that do load be?". 013 never sees a change: sources keep path and bytes, and copies live outside the folder it reads.

| Step | Bytes in the measured session | Of the total |
|---|---|---|
| Loaded today | 252,175 | 100% |
| Never touched: the memory index (notes, not rules) | 10,191 | 4% |
| 014 can swap: user `CLAUDE.md` and 21 user rules | 198,269 | 79% |
| 014 can only report: two `AGENTS.md` files in one folder (no free place, P12) | 43,715 | 17% |
| **Result if 014 reaches one third of what it can swap** | 66,090 + 53,906 = 119,996 | **48%** |
| Result if the owner also shortens his `AGENTS.md` files to a third at their source (T012) | 90,853 | 36% |
| What 013 then leaves out in one project | comes off the 66,090 | depends on the project |

So 014 as a product cannot bring that session to one third by itself. With T012 it comes to about 36%, and 013 has to supply the rest in projects that use few rules. The target ratio of FR-021 is therefore set on the text that 014 can swap, and the whole-session figure is reported beside it.

## User stories

### US1 (P1) See what loads
**Given** a project with at least one session, **When** the user runs `cheaper rules compact status`, **Then** the files that the latest session really loaded are listed with their sizes, which of them a copy can replace, and why the others cannot.

### US2 (P1) Build a checked copy
**Given** user rules without a copy, **When** the user runs `cheaper rules compact build` and accepts the estimate, **Then** each file ends as `passed` or `rejected` with its reasons, and nothing that loads has changed.

### US3 (P1) Load it, and never an outdated one
**Given** a passed set that the user installed, **When** a source file is edited and a new session starts, **Then** that session holds the edited source in full and not the old copy, while the other copies stay.

### US4 (P1) Get everything back
**Given** an installed set, **When** the user runs `cheaper rules compact restore`, turns the switch off or uninstalls Cheaper, **Then** new sessions load the original files, which were never changed, and only Cheaper's own entries and files are gone.

### US5 (P2) Continue a chat in a new thread
**Given** a long thread that hands over with a short brief (spec 012), **When** the new thread starts with the copies loaded, **Then** it answers the same rule questions and takes the same next step as one that starts with the originals.

### US6 (P3) Project files
**Given** a folder with an `AGENTS.md` or a `CLAUDE.md` and a free sibling place in `.claude/`, **When** the user installs a passed copy of it, **Then** it loads in exactly the sessions in which the original would have.

## Requirements

**Switch**
- **FR-001** Feature `rule_compact`, "Rule compaction", states `off` and `on`, default `on`, variable `CHEAPER_RULE_COMPACT`, in `CLIENT_SIDE`, in no savings profile. Order: `CHEAPER_LAYERS_DISABLE` (off; `idle_thread_advisor` ignores it, this feature MUST NOT, because it changes what the model reads), stored choice, variable, a chosen Quality profile (off), on. A store that exists and cannot be read means off. The Features listing, the CLI and the hook MUST show the same state. Its text says that `on` changes no rule text by itself and that equal model behaviour was not measured.
- **FR-002** `on` without an installed set MUST make no model call, start no process at session start and write nothing outside the plugin's own state folder. `off` with an installed set MUST put the original bytes in every place at the next session start. Only a stored `off`, the user's own choice, then also runs the restore of FR-018; an `off` from a variable, the kill switch, a profile or an unreadable store leaves the set installed, so that one shell's setting does not remove it for all sessions.
- **FR-003** At most once a day, in the plugin's existing memory notice, the user (not the model) is told the size of the text that a copy could replace and the command. Shown only from 10,000 estimated tokens (`proposed`) and never while a set covers it.

**What loads**
- **FR-004** Sizes MUST come from the newest session of the project that has an `instructions` record: `path`, `type` and the length of `content`, nothing else. Without one, `status` lists the files on disk and says "on disk, not what loaded".
- **FR-005** A source can get a copy if it is the user `CLAUDE.md` or a user rule without `paths:` (US6 adds project files), is a regular file of the user, at most 256 KB, valid UTF-8, has no `@path` import that resolves to a file, its path has no glob characters, and no entry in the user's settings other than Cheaper's excludes it. Everything else is listed with the reason. The memory index, `CLAUDE.local.md`, a managed `CLAUDE.md` and rules with `paths:` are never touched.

**Building**
- **FR-006** `build` runs only when the user starts it. It prints the files, the models and an estimate of tokens, and waits for a yes (`--yes` for scripts). Every model call goes through the user's own `claude` program with `--safe-mode`, no tools, no saved session and its own system prompt, so that no instruction file is loaded into it (research P16). `prepare`, `check` and `review` are also separate commands on a work folder, so that a person or another agent can write the copy.
- **FR-007** **Coverage.** Every non-blank source line MUST have exactly one entry in the ledger: `verbatim` (the same bytes stand in the copy), `compacted` (line range in the copy), `moved` (background, with one reason: `history`, `repetition`, `rationale` or `example`) or `not_loaded` (frontmatter and block comments, which Claude Code strips). A missing, doubled or out-of-range line fails the file. For `repetition` the entry names the line that says the same.
- **FR-008** **Content, by program.** For each `compacted` line, its range in the copy MUST hold every number, date and unit, every code span, path, URL and flag, and every fenced command byte for byte, and at least one word of each strength class that the line has: forbid, require, allow, except or only, ask first. A `moved` line that has a word of a strength class is not failed by the program but MUST be confirmed one by one in FR-011. The copy MUST NOT hold a number, code span, path or URL that the source does not have.
- **FR-009** **Word for word.** A string of 8 or more characters stays byte for byte if it stands in the source and also, as a quoted string, in a file that reads or names that source. Searched: hook commands from the user's and project's settings and the scripts they start, the `hooks`, `bin`, `skills`, `agents` and `commands` folders of the config folder, and folders given with `--readers`. Each search first MUST find a planted reader with a known string; if it does not, or if a folder cannot be read, the build stops and says so. Marker lines of the form `NAME=v1` are always word for word. The list is written to the ledger with file and line.
- **FR-010** **Nothing points outside the file.** `compacted` and `repetition` targets MUST be in the copy of the same source, because 013 or the user may leave out any other file. At least 3 of a source's 013 signals, or all if it has fewer, stay in the copy, so that 013 can still see that a rule is used. Each copy starts with one line that names its source file as the full text.
- **FR-011** **The independent comparison.** A second model run in its own process compares source, copy and ledger. It MUST NOT get the writer's prompt, notes or conversation, and the ledger records both runs' ids and models; the same id twice is refused. By default both runs use the same model, so they are independent as runs, not as models; the question before a build says so and names the option to choose another. It answers for every entry with `same`, `weaker`, `missing` or `added`, and confirms or refuses each `moved` line of FR-008. A missing answer counts as `missing`. In the same build it also gets one invented file with 5 planted losses (a dropped exception, a changed number, a "must" turned into "should", a lost permission limit, an added claim). If it misses one, no result of that build counts.
- **FR-012** Any finding sends the file back to the writer, at most twice. After that the file is `rejected`, its original goes on loading, and the findings are listed. One rejected file does not hold back the others. A copy that is not smaller than its source is dropped.

**Loading**
- **FR-013** `install` takes only files that passed against the source's present bytes. It shows the user settings file, every project settings file that it will also write (FR-016) by path, the key, the number of files, the sizes and what is not proven, and waits for one yes. That yes covers projects found later too, and the question says so. Order: verified copies and places, then the loader, then the originals' absolute paths in `claudeMdExcludes` of the user's `settings.json`. So a crash can load a rule twice but never not at all. Other keys, order, indent and mode are kept, a backup is made, the write is atomic, and exactly what was added is recorded. It refuses if the settings file is a symlink, is not valid JSON or has a key that is not a list, if the loader's name is taken, or if the plugin that checks freshness is not installed and enabled.
- **FR-014** **Never outdated.** At every `SessionStart` and prompt the hook MUST compare each source with the digest its copy was checked against (at a prompt only when size or time changed). If they differ, or if the copy, its place or the loader was altered, the hook writes the source's present bytes into that place in the same run, before the session reads it, and tells the model and `status` which file fell back. If the source has its old bytes again, the copy returns. The hook MUST NOT rely on a settings change for the session that is starting (research P8).
- **FR-015** **Never missing.** Copies and places live in `cheaper-rules/` in the Claude config folder. A place or loader that is gone is written again by the hook in the same run. The loader's first lines tell the model to read the original if a listed file has no text. A deleted source gives an empty place, and the next sync drops it. A new rule simply loads.
- **FR-016** **What a project leaves out stays out**, whether 013 excluded the original or the user did it by hand, by path or by pattern. At install, for every project that Claude Code or 013 knows (from Claude Code's own file only the project folders are read), and later for the project of each starting session, 014 MUST exclude the copies of the same rules in that project's `settings.local.json`, under 013's `rule-diet.write.lock`, by 013's own rules for that file (013 FR-010, FR-011, FR-014), recorded in 014's own manifest. It never writes 013's record or entries. It follows 013 in the same command run: after a `rules sync`, and around `restore`, `keep` and `unkeep` so that the copy is allowed again before the original's entry goes. If the two disagree at session start, a sync is started and one line names the rules concerned: to be ignored in this project, or to be read from the original. If the project's file may not be written (013 FR-011), that line comes at every session start and `status` gives the reason. The search at install covers at most 1,000 projects and 5 seconds; a folder that is gone, on a volume that is not mounted or not reached in time is skipped, counted in `status`, and handled when a session starts there.
- **FR-017** **Self-check.** Before the first install, and once for each new Claude Code version, Cheaper MUST run the user's `claude` in a throwaway config folder with invented files against a local stand-in server, and see that the copy is sent and the original is not, with a baseline that shows the original. A third run edits an original and MUST show that **the plugin's own hook** puts the new text into that same session's request. No account and no paid token. Three results: *passed*; *failed* (baseline good, then a wrong text): nothing is installed, or an installed set is restored; *inconclusive* (no baseline, program not found, time over): nothing new is installed, an installed set stays, `status` says so and the next sync tries again.
- **FR-018** `restore`, uninstall and purge MUST first put the original bytes in the places, then remove Cheaper's recorded entries from the user's and every project's settings file, then replace the loader by one line that names the folder of the original rules. A session that was already open with the old settings thus still gets a pointer. The next sync, a day later or more, removes that line; uninstall and purge remove it at once. A user settings file that cannot be edited keeps its record, is reported and stops a purge. A project file that cannot be reached is reported and does not stop it: its entry names a file of Cheaper that no longer exists and does nothing. If 014 created a project file or key that 013 now also uses, it stays until 013's entries are gone, and 014's step after 013's command then removes it.
- **FR-019** (US6) `AGENTS.md` or `CLAUDE.md` in a folder outside the config folder can be swapped only if the other place of the same name (`.claude/AGENTS.md` for `AGENTS.md`, and so on) is free, and git, if there is any, ignores that place. Its excluded path is absolute and stands in the **user** settings, so worktrees go on loading their own original (P14). If both places are taken, or git would show the file, it is report only. `status` says that Copilot CLI also reads `.claude/CLAUDE.md` and would then see both texts.
- **FR-020** For every other harness that Cheaper detects, and on Windows, only sizes are reported, with the reason (research R4). Nothing is written there.

**Measuring**
- **FR-021** `status` MUST show, each labelled as measured or estimated: bytes loaded in the newest session, bytes of the sources that were swapped, bytes of their copies with loader and links, that ratio, the whole-session ratio, and what 013 left out. The target is a ratio of at most 0.34 on the swapped text (`proposed`, the owner's "a third"); above it `status` says "target missed" and nothing is blocked.
- **FR-022** The before-and-after figure is the first request's billed input (`input_tokens` + `cache_creation_input_tokens` + `cache_read_input_tokens`) of two fresh sessions of the same project, model, program version, tools and prompt, one with originals and one with copies. A pair where any of those differ, or where more than the instruction files differ in the `instructions` record, is refused. No saving is written to Cheaper's savings records.
- **FR-023** The continuation check starts two fresh threads from the same brief of under 2 KB, one with originals and one with copies, with 12 questions on the rules (3 each on a number, a command, an exception and a prohibition) and one next step. Answers are scored by program against fixed strings.

**Keeping**
- **FR-024** Stored: copies, ledgers (line numbers, reasons, digests and the word-for-word list) and the manifest, only in the user's own config folder and `~/.cheaper`. Rule text goes to the user's own model provider in a build and nowhere else: not to logs, events, telemetry, test fixtures or this repository. Fixtures use invented rules.
- **FR-025** Limits: the hook's check takes at most 20 ms for 40 sources of 256 KB together and never throws; the project search of FR-016 stays within its limits; a self-check takes at most 90 s in all; a build runs one model call at a time, each at most 10 minutes; work folders are removed after 14 days, backups after 7 days or 20 files.

## Edge cases

- **Two sessions start together**: both write the same bytes, by rename.
- **A source is edited during a build**: the result does not fit its digest and cannot be installed.
- **A source gets `paths:` frontmatter**: its bytes go in the place for that session; the sync ends the swap, so it loads on demand again.
- **The user removes an entry or the loader by hand**: taken as "I do not want this". That session gets the original bytes, the rest of the set is restored, and `status` says so.
- **The plugin is switched off or removed while a set is installed**: nothing checks any more, so an edited source would go unnoticed. `cheaper` commands check too, and the install question says it. This is a remaining risk.
- **`~/.cheaper` is deleted**: the copies still load and are still checked; the manifest is in the config folder.
- **The config folder is synced to a second machine**: absolute paths do not match there; the originals load, and the loader's places are checked against the sources found.
- **The user's rules are kept in another repository and synced into the folder**: an update is a changed source, FR-014.
- **A project where the user excluded rules by hand and that nobody knew at install**: its first session can load the copies of those rules, with the line of FR-016; from the next one on they are out.
- **An `@name` in prose that is not a file**: allowed, and kept inside a code span in the copy only if it was one.
- **Subagents**: whether they get the same files is `unverified` (T009).
- **Lines whose order matters** (steps, precedence): their entries keep their order in the copy; the comparison is told to check order.

## Success criteria (acceptance criteria)

- **SC-001** In a real session with an installed set, the `instructions` record lists 0 swapped sources and 1 copy for each; after `restore`, the next session lists every original and 0 copies. Source files are byte-identical before and after, 100%.
- **SC-002** Of the 14 planted faults in T001 (at least one for each rule of FR-007 to FR-010), the program finds 14, each under its own code.
- **SC-003** A source edited after install shows 0 lines of the old copy and all lines of the new text in the next session's request, in print mode, the interactive terminal and the desktop app.
- **SC-004** With the switch `on` and nothing installed: 0 model calls, 0 processes started by this feature, 0 settings files changed; hook output differs from the version before by the notice of FR-003 at most.
- **SC-005** On the public fixture set (6 invented rule files, 30 KB or more, a realistic mix of requirements, history and repetition) a build gives a ratio of at most 0.34 with 0 open findings, or the result says "target missed" with the figure.
- **SC-006** The before-and-after pair of FR-022 shows a drop in billed first-request input of at least 80% of the drop that the byte sizes predict (characters / 3.5; both numbers `proposed`).
- **SC-007** In the continuation check the copies' arm answers at least as many of the 12 questions as the originals' arm, no question is lost that the other arm got, and it takes the same next step.
- **SC-008** After uninstall, 0 Cheaper entries are left in the user's and in every reachable project's settings, and 0 Cheaper files in the config folder; a file or key that Cheaper created is gone, whichever of 013 and 014 made it; a settings file that nobody else edited is byte-identical to the one before install.
- **SC-009** The hook's check takes at most 20 ms (median of 10) at the size in FR-025.

## Scope

**In:** the above. **Out:** choosing which rules apply (013); path-scoped rules and skills; the memory index; system prompt and tool text; shortening the prompt or history of a running chat; loading copies in other harnesses; the desktop and web repositories; publishing or deploying.
**Must not be touched:** any source file; 013's record, verdicts and entries; `hooks.json`; the output of `switches()`; the router; `cli/src/peek/tagline.js`.

**Separate deliverable, not part of this repository:** the owner's own compacted set and its ledger. They hold his rule text, so they live only in his private rules repository. Task T012 has its own done criteria. No line, rule name or finding from it is copied here, sizes and counts only.

## Clarifications (answered by the author from the repository and the brief, 2026-12-29)

- *Does "on by default" conflict with "not proven means off"?* Not in effect: `on` changes no text. See D2 for the part the owner should confirm.
- *Who is the "second task"?* A separate model run in its own process, FR-011. In a build made by hand it is any other session, whose id is recorded.
- *Why not write the shorter text into the original?* The original must stay recoverable byte for byte, others read it, and 013 would take it for a changed rule.
- *Where is the linked document for history?* The original file itself.
- *Can the same rule in two files be kept once?* No. 013 may leave out the file that kept it (FR-010). This costs some of the saving.

**Open for the owner. Work goes on with the recommended answer.**

- **D1 Token use.** May Cheaper build copies by itself, for example when a source changes? *Recommended and built: no.* A build uses the user's own tokens, so it runs only on command and shows its estimate first. A changed source falls back to the original and is offered for a new build.
- **D2 Missing proof D.** Is the ledger, the second model's comparison and the continuation check enough to let a user install a set, with "equal behaviour not measured" stated? *Recommended: yes, because it is the condition the owner set.* A real paired comparison would need far more than the $5 cap of spec 007.

## Definition of done

FR-001 to FR-025 are built, each named test red without its change and green with it; docs, README, CHANGELOG, the stores registry and the text-for-the-model page are written; everything is on `origin/dev`; the installed CLI and plugin are read back; SC-001 to SC-009 each have a recorded result or `unverified` with the reason; T012 is reported separately. Not verified until seen: the points listed in research R2.

**Review passes run:** none by an independent reader. The author's analysis is in [tasks.md](tasks.md). Next is step 2 of the review chain, then build.
