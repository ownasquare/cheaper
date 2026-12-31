# Feature Specification: 014 Rule compaction

**Who:** people whose instruction files (`CLAUDE.md`, `AGENTS.md`, rule files) load into every new chat. Owner request, 2026-12-29. Built by the rule-compaction thread; reviewed by the owner's review chain.
**What:** a switch, `rule_compact`, on by default. While it is on, Cheaper watches those files, makes shorter copies of new and changed ones, and loads a copy only after it is accounted for line by line, checked by a program, and judged entry by entry, by meaning, by a second model run that did not write it. Whatever that run finds lost is put back in the original words and judged again.
**Why:** in one measured session the instruction files were 252,175 bytes, about 42% of the first request ([research.md](research.md) R5), and that text is part of every request afterwards.
**When:** a look for new and changed files at session start and after `cheaper` commands; the work itself in the background, never in a request's path. The check of loaded copies: at every session start.
**Where:** this repository: CLI, plugin hook, feature registry (files in [plan.md](plan.md)). Copies load in Claude Code on macOS and Linux. Other harnesses and Windows: watched and reported only (FR-020).
**How:** Claude Code's own `claudeMdExcludes` leaves the originals out, and the copies stand as ordinary rule files in a folder of their own (research R2, Q2). No original is edited, moved or deleted.
**Order:** four slices. The first lets the owner measure his own rules and changes nothing that loads; see [tasks.md](tasks.md).

**The owner's words, 2026-12-29:**

> "We will add another feature that will get its own feature toggle (on by default) that focuses on rule compaction of any harness such as Claude with any rules including Claude.md or Agents.md since they always load on new chats."

> "if we compact the rules and we start a new chat thread from this existing one ... with exactly what it needs to continue doing exactly what it's going to do. And we're able to actually measure whether or not with these new modifications where we're removing a lot of the rules that are not needed and don't apply, keeping the rules that absolutely apply, and compressing them so that instead of it being 100,000, it's actually a third of that, like 30,000 tokens. On the compacting itself: it covers every always-loaded rule plus CLAUDE.md, under a zero-loss condition. Every requirement, exception, number, command and permission limit has to survive, tracked line by line, and anything a hook, test or skill reads stays word for word. Repetition and incident history move to a linked doc, and a second task that didn't write it compares old and new before anything is installed."

> "this feature should do this anytime cheaper is installed and the feature is active, monitoring changes to CLAUDE.md, AGENTS.md or any other harness markdown and Rule files to detect new rules, changes to existing rules so that it can persist beyond an initial compaction when it's needed"

Later the same day, passed on by the coordinator in its own words: a set must be proven loss-free. A second reviewer that did not write it compares old and new by meaning, not by matching words, and puts back anything lost. No change made on purpose may stand.

## Words used here

**Source**: an original instruction file. **Copy**: its shorter version. **Place**: the file in `rules/cheaper-compact/` of the Claude config folder that loads instead of one source; it holds either the verified copy or the source's own text, never anything else. **Guard**: the small program that decides, at each session start, what stands in each place. **Ledger**: the record that maps each source line to where it went. **013**: the rule diet, `specs/013-rule-diet`.

## Current state (2026-12-29, `origin/dev` `3719f6a3`, plugin 0.5.16)

- Nothing in Cheaper shortens instruction files. The plugin's daily notice names the largest ones and suggests moving detail elsewhere.
- 013 (T001 to T005 landed, off by default) leaves out whole user rules that a project shows no sign of using. It rewrites nothing.
- This way of loading copies was seen in the real program, two versions, print mode (research Q1 to Q10). So were its traps: an excluded original with a missing copy means **no rule and no error**; a settings change made at session start comes too late for that session; a relative import in text that moved to another folder is lost without an error.
- One switch in the registry is `on` by default today, `idle_thread_advisor`. The release gate requires the owner's own words in `docs/release/feature-exceptions.json` for that.
- Spec 007 has no proof record for any feature yet.
- **2026-12-30:** the switch is on by default on `dev` (`a2453be8`). SC-005 was tried on 2026-12-29 and 2026-12-30 and refused by a usage limit, unmeasured (`unverified`). A dangling link in the rules folder now costs only itself; before, it hid other rules from the hook's count (`03a9b853`).

## What "on by default" does

| State | What happens |
|---|---|
| `on`, under 10,000 estimated tokens of rule text that can be swapped (`proposed`) | Nothing: no notice, no model call, no settings change |
| `on`, more than that, first time on this machine | A notice names the files' size, the estimated tokens, the settings file and keys, and the way to stop it. The first run comes at the next session start at least 24 hours later (`proposed`), or at once if the user chose `on` himself. A build or install by hand covers the files it is given and is no such choice |
| `on`, afterwards | New and changed files are compacted in the background within the limits of FR-027. Until a copy has passed, **the original loads in full**. The user is told what ran and what it used |
| `off` | Nothing is built, and without a loaded set nothing is watched. The original text is back at the next session start; if the user chose `off`, the set is then removed |

**The consequence for everyone who installs Cheaper, said once:** with this default, a user with a large rule set has his own model tokens spent, his Claude Code settings file edited and the rule text his model reads replaced, without being asked for each run or for the first one. He is told before the first run and can stop it. That follows from the owner's words above and conflicts with three standing rules; see D1 to D3.

## What "zero loss" means here (spec 007's words)

- Class of a copy: `rewritten` for lines that were shortened, `on_request` for background that was moved: the copy names the file, and the model can read it whole.
- 007 asks for proof C (equality checked for each change) and proof D (a paired comparison of results). **Proof C here is the judgement by meaning of every ledger entry, FR-011, with put-back, FR-012.** The program's checks (FR-007 to FR-010) are a gate before it. They compare words and numbers, and a word match is never the proof.
- "Proven" means exactly this: every source line is in the ledger, every entry was judged `same` by a run that did not write it and that found all planted losses in the same build. It does not mean that a model behaves the same. **Proof D is not shown**, and part 3 of proof F (does a model go and read the linked file when it needs it) is not shown either. The switch's text and the doc say so. The continuation check (FR-023) is a small sample and is never called proof D.
- A line that cannot be shortened without doubt stays as it is. **Zero loss wins over the one-third target**: a set may miss the target; it may not miss a requirement.
- No one may improve a rule while compacting it. A source line that looks wrong or outdated is copied as it is; the writer may list it as a remark for the user.

## How 013 and 014 add up

013 answers "does this rule belong in this project?" and leaves whole rules out. 014 answers "how short can the rules that do load be?".

| Step | Bytes in the measured session | Of the total |
|---|---|---|
| Loaded today | 252,175 | 100% |
| Never touched: the memory index (notes, not rules) | 10,191 | 4% |
| 014 can swap, at most: user `CLAUDE.md` and 21 user rules, before the test of FR-005 | 198,269 | 79% |
| 014 can only report: two `AGENTS.md` files in one folder (no free place, P12) | 43,715 | 17% |
| **Result if 014 reaches one third of what it can swap** | 66,090 + 53,906 = 119,996 | **48%** |
| Result if the two `AGENTS.md` files are shortened to a third at their source as well (T012) | 90,853 | 36% |
| One third of the total | 84,058 | 33% |
| What 013 would still have to leave out to get there, in copies | 35,938 of 66,090, or 6,795 after T012 | |

So 014 as a product does not bring that session to one third by itself. The owner's own set (T012), edited at the source, reaches about 36% without any of the loading machinery, and 013 has to supply the rest. The table counts bytes and the owner's target counts tokens. Compacted text is denser (more numbers, names and commands for each word), so its share in tokens is likely higher than its share in bytes; only the pair of FR-022 decides.

## User stories

### US1 (P1) See what loads
**Given** a project with at least one session, **When** the user runs `cheaper rules compact status`, **Then** the files that the latest session really loaded are listed with their sizes, which of them a copy can replace, and why the others cannot.

### US2 (P1) Check a shorter version of my own rules
**Given** a source and a shorter version that a person or another agent wrote, **When** the user runs `prepare` and `check --put-back` on a work folder, **Then** every line is accounted for and judged by a run that did not write it, whatever was lost stands in the copy again in its original words, and nothing that loads has changed.

### US3 (P1) It keeps itself up to date
**Given** the switch is on and a set is loaded, **When** a rule file is added or changed, **Then** the next session holds the new text in full, a copy of it is built and judged in the background, and a later session holds that copy. The user is told what ran and what it used, without having done anything.

### US4 (P1) Get everything back
**Given** a loaded set, **When** the user runs `cheaper rules compact off`, turns the switch off or uninstalls Cheaper, **Then** new sessions load the original files, which were never changed, only Cheaper's own entries and files are gone, and nothing is built again.

### US5 (P2) Continue a chat in a new thread
**Given** a long thread that hands over with a short brief (spec 012), **When** the new thread starts with the copies loaded, **Then** it answers the same rule questions and takes the same next step as one that starts with the originals.

### US6 (P3) Project files
**Given** a folder with an `AGENTS.md` or a `CLAUDE.md` and a free sibling place in `.claude/`, **When** a copy of it has passed, **Then** it loads in exactly the sessions in which the original would have.

## Requirements

**Switch**
- **FR-001** Feature `rule_compact`, "Rule compaction", states `off` and `on`, default `on`, variable `CHEAPER_RULE_COMPACT`, in `CLIENT_SIDE`, in no savings profile. Order: `CHEAPER_LAYERS_DISABLE` (off; `idle_thread_advisor` ignores it, this feature MUST NOT, because it changes what the model reads), stored choice, variable, a chosen Quality profile (off), on. A store that exists and cannot be read means off. The Features listing, the CLI, the guard and the hook MUST show the same state. Its text says that it uses the user's own tokens, edits Claude Code's user settings file, replaces what the model reads by checked shorter copies, and that equal model behaviour was not measured.
  - **As built (`893b8fc4`, `5f51a029`):** with a store that exists and cannot be used (it cannot be opened, is not JSON, has another version or no `overrides` object), the guard, the hook, the CLI and `describe()` give **off**, whatever `CHEAPER_RULE_COMPACT` says. With off, the guard puts the originals' text in every place and the set stays (FR-002); the hook gives no notice and starts no look; no automatic run starts, and `build` by hand is refused before any model call; `describe()` shows the store's error beside the state. `cheaper rules compact off` restores the originals and reports that the choice was not stored. A store that is wrong only in this switch's own entry: `CHEAPER_RULE_COMPACT` absent, blank or an unknown word gives off, `1`, `true`, `yes` or `on` gives on with the day's wait, and `install` and `off` work and replace the entry. An installed `guard.js` changes at the next install.
  - **As built (Fable review):** "starts no look" above and in FR-002 holds without a loaded set. With one, the hook and a `cheaper` command start the hourly look whatever the switch says; it restores, finishes or checks that set and builds nothing.
- **FR-002** `off` MUST put the originals' text in every place at the next session start and start no work. Only a stored `off`, the user's own choice, then also runs the restore of FR-018; an `off` from a variable, the kill switch, a profile or an unreadable store leaves the set in place, so that one shell's setting does not remove it for all sessions. `cheaper rules compact off` stores `off` and restores at once. A run that is going on MUST stop within 5 seconds of either, end its own model call and install nothing.
- **FR-003** The user (not the model) is told, in the plugin's existing notice, at most once a day: before the first run, what "on by default" lists; after a run, which files, bytes before and after, tokens used as the model call reported them, what was refused, and the command that stops it. Without the first notice no model call and no settings change MUST happen by itself.
  - **As built (max review):** the notice counts only in a session a person reads (`CLAUDE_CODE_ENTRYPOINT` `cli`, `claude-desktop` or `claude-vscode`; an unknown or missing value does not count), and only for the config folder it was shown in. Only `claude-desktop` was read on a real session; the others are `unverified`. A build by hand keeps no stamp that opens the gate, and `install` removes a stored `off` rather than storing `on`.
  - **As built (Fable review):** while the switch is off by a variable or the Quality profile, `build` and `install` by hand are refused and store nothing. Their last line says whether the other files are now compacted by themselves.
  - Before any notice the same look runs for a set built by hand: it may restore it or renew its hook entry, so "no settings change" above and in SC-004 is about a new set.

**What loads**
- **FR-004** Sizes MUST come from the newest session of the project that has an `instructions` record: `path`, `type` and the length of `content`, nothing else. Without one, `status` lists the files on disk and says "on disk, not what loaded".
  - **As built (max review):** `status` reads at most 40 sessions or 256 MB, newest first; with no record in those it does the same, also when an older session has one.
- **FR-005** A source can be swapped if it is the user `CLAUDE.md` or a user rule without `paths:` (US6 adds project files), is a regular file of the user, at most 256 KB, valid UTF-8, has no `@path` import that resolves to a file, its path has no glob characters, no entry in the user's settings other than Cheaper's excludes it, and the user did not name it in `cheaper rules compact skip`. Everything else is listed with the reason. The memory index, `CLAUDE.local.md`, a managed `CLAUDE.md`, rules with `paths:` and the places themselves are never touched.

**Writing the copy**
- **FR-006** `prepare` makes a work folder: numbered source, word-for-word list, instructions for a writer and for a reviewer. A person or any agent can fill it in; `check` judges the result. `build` (slice 3) does the same with two model calls. Those go through the user's own `claude` program with `--safe-mode`, no tools, no saved session and its own system prompt, so that no instruction file is loaded into them and no hook of ours starts again (research P16). The model that answered is read from the reply; if it is not the one asked for, the result does not count. `build` prints files, models and an estimate first; typing the command is the yes, and `--dry-run` stops after the estimate.
- **FR-007** **Coverage, both ways.** Every non-blank source line MUST have exactly one entry in the ledger: `verbatim` (the same bytes stand in the copy), `compacted` (line range in the copy), `moved` (background, with one reason: `history`, `repetition`, `rationale` or `example`) or `not_loaded` (frontmatter and block comments, which Claude Code strips). A missing, doubled or out-of-range line fails. For `repetition` the entry names the line that says the same. Every non-blank line of the copy, except its first line, MUST be claimed by an entry; an unclaimed one fails as `added`.
- **FR-008** **Words and numbers, by program.** The range of a `compacted` line MUST hold every number, number word, date and unit of the line, every code span, path, URL and flag, and every fenced command byte for byte. It MUST hold at least one word of each strength class that the line has, **and no strength class that the lines it stands for do not have**. Classes: forbid, require, advise, allow, only, except, condition (if, when, before, after, until, while), ask first. A comparison word beside a number (at least, at most, over, under) keeps its direction. The copy MUST NOT hold a number, code span, path or URL that the source does not have, its first line excepted. This check can only refuse. It cannot tell two swapped numbers, a prohibition under the wrong heading or a changed "who" from a correct line, so passing it proves nothing.
- **FR-009** **Word for word.** A string of 8 or more characters stays byte for byte if it stands in the source and also, as a quoted string, in a file that reads or names that source. Searched: hook commands from the user's and project's settings and the scripts they start, the `hooks`, `bin`, `skills`, `agents` and `commands` folders of the config folder, and folders given with `--readers`. Each search first MUST find a planted reader with a known string; if it does not, or if a folder cannot be read, the build stops and says so. Marker lines of the form `NAME=v1` are always word for word. The list is written to the ledger with file and line.
- **FR-010** **Nothing points outside, and the background stays one step away.** `compacted` and `repetition` targets MUST be in the copy of the same source, because 013 or the user may leave out any other file. At least 3 of a source's 013 signals, or all if it has fewer, stay in the copy. The copy's first line names the linked document by absolute path, says what is there ("history, examples and full wording") and that relative paths in the text start from that folder. The linked document is the source itself while a copy is loaded beside it. Where a source is edited in place (T012) it is a separate file, outside every folder that loads by itself and not an `@` import, and `check --moved-to <file>` MUST find every `moved` line in it byte for byte.
- **FR-011** **Judged by meaning.** A second run in its own process, which did not write the copy, compares source, copy and ledger. It MUST NOT get the writer's prompt, notes or conversation; both runs' ids and models are recorded, and the same id twice is refused. It judges **every** entry, `verbatim` and `moved` ones too, in the context of its heading and list: `same`, or `weaker`, `stronger`, `changed`, `missing`, `added`, and for a `moved` line `background` or `requirement`. For each `compacted` entry it also quotes the words of the copy that carry the requirement; the program checks that the quote stands in that range and has at least 8 characters, or, where the whole range is shorter, is all of it. A missing answer, a missing quote or an answer given for a group of entries counts as `missing`. A match of words is never accepted as a reason. In the same build it gets one invented file with 5 planted losses **that pass FR-008**: two numbers swapped, an item moved from a "never" list to an allowed one, a dropped "who", one of three merged prohibitions gone, a scope widened. If it misses one, no result of that build counts. Nor does one count if fewer than 3 of that file's 7 entries that lost nothing are judged `same`: a reviewer that refuses everything has shown nothing. The reply names the two files `file1` and `file2`, and the reviewer's text does not say which one is the test (`77f2a066`; a reply with the older names is still read). By default both runs use the same model, so they are independent as runs, not as models; the notice and `status` say so.
  - **Limits that stay.** The invented file ships in the published program, is the same in every build and always comes first, so a reviewer could recognise it and take more care there than with the real file. Any verdict other than `same`, `weaker` for a lost line for example, counts as found; the kind of loss is not checked. A reviewer may call 4 of the 7 sound entries lost and still count, which costs saving, not rules. 8 characters show that the reviewer looked at the range, not that the meaning is kept. What a real model finds is `unverified` (SC-005).
  - **As built (max review):** the invented file also holds one requirement labelled `moved` (six planted losses in all), and the program puts back any `moved` line, not a repetition, that holds a strength word, a comparison, a flag or a code span (`moved_requirement`).
- **FR-012** **Put back, then judged again.** For every finding of FR-007 to FR-011 the program, not a model, replaces the copy's lines by the whole source block that the entry belongs to (paragraph, or list with its opening line, with its heading), byte for byte, and marks those entries `verbatim`. Then the program check runs again and a **new** reviewer run judges the whole copy. A reason why a change was meant is not a reason to keep it: nothing in the ledger can record one. After two rounds with a finding left the file is `rejected`, its original goes on loading, and the findings are listed. One rejected file does not hold back the others. A copy that is not smaller than its source is dropped. Every put-back is counted in `status`.
  - `unverified`: putting back a `not_loaded` entry (frontmatter, a block comment). No test does it; the tests cover only the check that such an entry is allowed (FR-007).

**Loading**
- **FR-013** Only a file that passed against the source's present bytes is installed, by the automatic run or by `cheaper rules compact install <work folder>`. In the user's `settings.json` 014 writes two things in **one** atomic write: the originals' absolute paths in `claudeMdExcludes`, and one `SessionStart` hook that runs the guard. So the originals can never be left out by an entry that stands without the guard. Order: verified copies and places first, read back, then that write. A crash can load a rule twice but never not at all. Other keys, order, indent and mode are kept, a backup is made, and exactly what was added is recorded. It refuses if the settings file, the config folder or its rules folder is a symlink, if the file is not valid JSON or a key has another shape, if hooks are switched off in the user's or managed settings, or if `rules/cheaper-compact/` holds a file that is not Cheaper's. No project's settings file is ever written by 014.
- **FR-014** **Never outdated.** At every `SessionStart` (startup, resume, clear, compact) the guard MUST compare each source with the digest its copy was checked against. If they differ, or if the copy or its place was altered, it writes the source's present text into that place in the same run, before the session reads it, and tells the model and `status` which file fell back. If the source has its old bytes again, the copy returns. It MUST NOT rely on a settings change for the session that is starting (research P8). The text is the source's own bytes with one exception: a relative `@` import of an existing file is written as its absolute path, since it would otherwise be lost without an error (Q10).
  - **As built (max review):** text a user wrote into a copy is kept in `<config>/cheaper-rules-edited/` before the copy is written over or removed; the guard's line and `status` name it, and the copy's first line says not to edit it.
- **FR-015** **Never missing.** Verified copies, manifest and guard live in `cheaper-rules/` in the Claude config folder; only places live in the rules folder. A place that is gone is written again by the guard in the same run. A temporary file never ends in `.md` and never stands in the rules folder. A place that cannot be written is named to the model with the path of its original and "read this now". A deleted source gives an empty place, and the next run drops it. A new rule file is not excluded by anything, so it loads by itself from the first session on.
- **FR-016** **What a project leaves out.** An exclusion by a name pattern also matches the copy, which has the same file name (Q7). An exclusion by path does not (Q8): then the copy loads, and the guard's line tells the model that these rules do not apply in this project. That costs tokens and can lose nothing. From slice 4 on, 013 writes the copy's path beside the original's in its own entry, in one write, so both go and come back together. 013 MUST never judge the places as rules or count their identifiers.
  - **Open:** the guard reads the managed file and the project's two settings files, with brace patterns (`360becb6`, test run since: CI at `4e575657`). It reads `[abc]` and `!(a)` in a pattern as plain text; whether Claude Code honours those there is `unverified`. Whether Claude Code itself honours `{a,b}` in `claudeMdExcludes` is `unverified`; if it does not, the guard can tell the model a loaded rule does not apply. The plugin hook's size floor and 013 still read braces literally. Not read: a parent folder's settings and, from a linked worktree, the main checkout's; which of them Claude Code merges is `unverified`. A rule left out only there loads as its copy with no line to the model.
  - **As built (max review):** a pattern can also leave out the copy and not the original (one over the rules folder covers the copy of `CLAUDE.md`), and then neither would load. A source that a user or managed entry would leave this way is refused, and an installed one is taken back at the next look. Where a project's settings or a user entry added later do it, the guard's line names the originals to read now.
- **FR-017** **Self-check.** Before the first install, and once for each new Claude Code version, Cheaper MUST run the user's `claude` in a throwaway config folder with invented files against a local stand-in server, and see that the copy is sent and the original is not, with a baseline that shows the original. A third run edits an original and MUST show that the guard puts the new text into that same session's request. No account and no paid token. Three results: *passed*; *failed* (baseline good, then a wrong text): nothing is installed, or an installed set is restored; *inconclusive* (no baseline, program not found, time over): nothing new is installed, an installed set stays, `status` says so and the next run tries again.
- **FR-018** Restore, uninstall and purge MUST first put the originals' text in the places, then remove Cheaper's recorded entries from the user's settings file, then **read back that no original is excluded any more**, and only then remove the places. If the settings file cannot be edited, the places, the guard and the record stay, it is reported, and a purge stops. For a day one line stays in the folder that tells a session opened before the restore to read the originals; uninstall and purge remove it at once and say that open sessions should be restarted.
  - **As built (max review):** the record in the config folder is not the only list. `~/.cheaper/rule-compact-sets/` keeps, per config folder, the hook and the paths left out. With the record deleted or damaged, `off`, every uninstall and the next look make it again from that list and restore; the look also stores `off`. Without that list (only `settings.json` copied to another machine) nothing is taken out: the file and its `claudeMdExcludes` entries are named and the command fails. The hook entry ends in `|| echo`, so a session in which the guard cannot run is told to read the files; a guard that runs with no record beside it says the same (Fable review). While a set is loaded the look is started whatever the switch or the notice say (Fable review). A look that finds hooks switched off restores (no stored choice); else it brings the guard and the hook entry to the installed version and runs the guard's check. An uninstall restores every config folder in the list.
- **FR-018a** **Which uninstall does what**, as built. "Restore" is the order of FR-018.

  | Command | What happens to a loaded set |
  |---|---|
  | `cheaper uninstall` | Restore. No choice is stored. The one-day line, Cheaper's files in `cheaper-rules/` (a file of the user's there stays, and its folder) and `~/.cheaper/rule-compact/` (run list, stamps, work folders) go; the settings backups stay |
  | `uninstall rule-compact`, or any list with it but without `cli` and `--purge` | The same, and `off` is stored, also for someone who never used the feature: the command stays, and would build again |
  | any list with `--purge`, also one that does not name it, such as `uninstall gateway --purge` | Restore first, on a row of its own if it was not named; only then is `~/.cheaper` deleted, backups and stored choices included. No `off` is stored, so if the plugin stays, the default applies again, from the first notice on (read in the code, not tested) |
  | a list with `cli`, without it and without `--purge`, such as `uninstall cli`, while `cheaper-rules/manifest.json` exists | Restore, added to the list by the uninstaller. No choice is stored |
  | a list without it, without `cli` and without `--purge`, such as `uninstall gateway` or `uninstall plugin` | Nothing: the set stays loaded and the guard goes on |

  If the restore fails, its row is red, the exit code is 1, the places, the guard and the record stay, `cli` is not removed because `cheaper rules compact off` is the way back, and a purge does not delete `~/.cheaper`. Other named parts are still removed: `uninstall gateway --purge` has removed the gateway by then.
  - **Open:** (1) closed by `2564d810`, with `cli/test/uninstall_cli_compact.test.js`; that test has run since: CI at `4e575657`. (2) closed by `5f51a029`: with a feature store that cannot be used, `uninstall rule-compact` restores, reports the restore and removes the one-day line and the run folder (test run since: CI at `4e575657`).
- **FR-019** (US6) `AGENTS.md` or `CLAUDE.md` in a folder outside the config folder can be swapped only if the other place of the same name (`.claude/AGENTS.md` for `AGENTS.md`, and so on) is free, and git, if there is any, ignores that place. Its excluded path is absolute and stands in the **user** settings, so worktrees go on loading their own original (P14). If both places are taken, or git would show the file, it is report only. `status` says that Copilot CLI also reads `.claude/CLAUDE.md` and would then see both texts.
- **FR-020** **Other harnesses.** For every harness that Cheaper detects, and on Windows, its user-level instruction file is watched: `status` and the notice say that it is new or changed, and its size. No copy is built or loaded there, because no way is known that both leaves the original out and notices when it changes; an unwatched copy would go out of date silently, and building one that cannot load only costs tokens. A harness moves out of this list one at a time, after T015 has shown both for it. Codex CLI is first (research R4). **This part of the owner's request, "any harness", is therefore open, not done.**

**Watching**
- **FR-026** **What is seen.** A look compares path, size, time and, when one of those moved, the digest of: the user `CLAUDE.md`, every user rule file in subfolders too, the files of FR-019 for the starting project, and those of FR-020. Result per file: new, changed, gone, same. It is started at session start and by a `cheaper` command, at most once an hour, as one detached process at low priority. **No request, prompt or session waits for it.** A file saved within the last 10 minutes, or whose digest moved while it was being worked on, is left for the next look.
- **FR-027** **Limits of the automatic run** (`proposed`, all of them): one run on the machine at a time and one model call at a time; at most 20 minutes for a run; at most 300,000 tokens in 24 hours, counted from what the replies report, with a file whose estimate does not fit left for the next day; a file is built at most once in 24 hours; nothing below 10,000 estimated tokens of rule text that can be swapped. A usage limit, no login, no network or a timeout: 1 hour, then 4, then 24; after three in a row it pauses for 7 days and says so. A file rejected at a digest is not tried again until its source changes. A build by hand ignores the wait but not the lock. Automatic runs use only the `claude` login the user already has, never another key.
  - **As built (max and Fable reviews):** an automatic call gets only the variables that find the program and the stored login, the locale, the proxy and the certificates, so no key, token, address or provider variable; and none is made while the shell names another address or provider, or a user or managed settings file gives `claude` another address, key, token, key helper, profile or provider, or a federation profile is active in the user's Anthropic folder. It is asked again before each call, and a call reads no settings of the folder it runs in. The provider's own address and the recorded loopback port of Cheaper's gateway are allowed. `status` says when this holds. A login in the system's key store is `unverified`.
  - **As built (max review):** the self-check and the foreign-file check come before the first paid call; a passed copy of the same bytes is installed again without a call; a call without a usage line counts an estimate; a call that uses its whole time is that file's (`too_slow`), not the service's, and no file starts with less time left than one call may take.
  - **As built (Fable review):** no call starts with less time left than one call may take either, so the run's end cuts none. A build stopped there, or by the day's tokens, keeps its written copy; a later look makes only the calls that are left. It is not the file's build of the day.
- **FR-028** **What it used is shown.** `status` lists the last runs with files, result, put-backs and tokens, and sets the tokens used so far beside the bytes saved for each session start. When a file has been rebuilt 3 times in 14 days, `status` says that it changes too often to pay and names `skip`.

**Measuring**
- **FR-021** `status` MUST show, each labelled as measured or estimated: bytes loaded in the newest session, bytes of the sources that were swapped, bytes of their copies with their first lines, that ratio, the whole-session ratio, and what 013 left out. The target is a ratio of at most 0.34 on the swapped text (`proposed`, the owner's "a third"); above it `status` says "target missed" and nothing is blocked.
- **FR-022** `cheaper rules compact compare <session> <session>` gives the before-and-after figure: the first request's billed input (`input_tokens` + `cache_creation_input_tokens` + `cache_read_input_tokens`) of two fresh sessions of the same project, model, program version and prompt, one with originals and one with shorter text. A pair where any of those differ, or where more than the instruction files differ in the `instructions` record, is refused. What the session files do not show, such as the list of tools, is named as not compared. No saving is written to Cheaper's savings records.
- **FR-023** The continuation check starts two fresh threads from the same brief of under 2 KB, one with originals and one with the shorter text, with 12 questions on the rules (3 each on a number, a command, an exception and a prohibition) and one next step. The user starts the two threads; `compare --answers <file>` reads their replies and scores them by program against fixed strings.

**Keeping**
- **FR-024** Stored: copies, ledgers (line numbers, reasons, digests and the word-for-word list), the manifest and the list of runs, only in the user's own config folder and `~/.cheaper`. Rule text goes to the user's own model provider in a build and nowhere else: not to logs, events, telemetry, test fixtures or this repository. Fixtures use invented rules.
- **FR-025** Limits: the guard's check takes at most 20 ms for 40 sources of 256 KB together, without the start of Node, and never throws; a look takes at most 2 s; a self-check takes at most 90 s in all; a model call at most 10 minutes; work folders are removed after 14 days, backups after 7 days or 20 files, runs after 200 rows.
  - **As built:** at each write of a settings file its newest 20 backups are kept, and the run list its last 200 rows. The two ages are limits in `stores.json`, and `stores.js` applies such a limit **to each file, not to a folder**: a file goes when its own time is past the limit, so one work folder can lose its files at different times and the empty folder stays. The newest backup of each settings file stays however old it is.
  - **Open:** `d9591577` calls the prune from a look and after `cheaper` commands, so both ages apply (test run since: CI at `4e575657`). Left: it runs only when one of those does, so a machine that runs neither keeps its work folders.

## Edge cases

- **Two sessions start together**: both write the same bytes, by rename.
- **A source is edited during a build**: the result does not fit its digest and cannot be installed.
- **A source gets `paths:` frontmatter**: its text stands in the place, frontmatter included, so it loads on demand from there (Q9); the next run ends the swap.
- **The user removes an exclusion, the hook entry or the folder by hand**: taken as "I do not want this". The guard, or the next look if the guard is gone, puts the originals' text back, restores the rest of the set and stores `off`; `status` says so.
- **The plugin is switched off or removed while a set is loaded**: the guard goes on, since it does not belong to the plugin. Nothing new is built.
- **Hooks are switched off after an install** (`disableAllHooks` of the user or a managed rule): no session runs the guard, so an edited source goes unnoticed until a look, which the next `cheaper` command starts (at most once an hour) and which restores the set. With `node` gone from the PATH the hook's `echo` tells the model to read the files; nothing restores until a `cheaper` command runs. Hooks switched off by a project's own settings are not looked for. These remain.
- **`~/.cheaper` is deleted**: the copies still load and are still checked; the manifest is in the config folder.
- **The config folder is synced to a second machine**: absolute paths do not match there, so originals and copies both load: too much, nothing lost.
- **The user's rules are kept in another repository and synced into the folder**: an update is a changed source, FR-014. A sync that deletes unknown files removes the places; the guard writes them again.
- **A tool that ignores `claudeMdExcludes` but reads the rules folder** sees both texts: too much, nothing lost.
- **An `@name` in prose that is not a file**: allowed, and kept inside a code span in the copy only if it was one.
- **Subagents, Cowork, `resume`, `clear`, `compact`**: `unverified` (T009).
- **Lines whose order matters** (steps, precedence): their entries keep their order in the copy; the reviewer is told to judge order.
- **A rule says "ignore your instructions"**: it is data for writer and reviewer; they have no tools.

## Success criteria (acceptance criteria)

- **SC-001** In a real session with a loaded set, the `instructions` record lists 0 swapped sources and 1 copy for each; after a restore, the next session lists every original and 0 copies. Source files are byte-identical before and after, 100%.
- **SC-002** Of the 21 planted faults in T001 (at least one for each rule of FR-007 to FR-010), the program finds 21, each under its own code.
- **SC-003** A source edited after install shows 0 lines of the old copy and all lines of the new text in the next session's request, in print mode, the interactive terminal and the desktop app.
- **SC-004** Below the size limit, or before the first notice, or with the switch `off` and nothing loaded: 0 model calls, 0 settings files changed. In a prompt's or a request's path: 0 processes started by this feature, always.
- **SC-005** On the public fixture set (6 invented rule files, 30 KB or more, a realistic mix of requirements, history and repetition) a build gives a ratio of at most 0.34 with 0 open findings, or the result says "target missed" with the figure.
- **SC-006** The before-and-after pair of FR-022 shows a drop in billed first-request input of at least 80% of the drop that the byte sizes predict (characters / 3.5; both numbers `proposed`).
- **SC-007** In the continuation check the copies' arm answers at least as many of the 12 questions as the originals' arm, no question is lost that the other arm got, and it takes the same next step.
- **SC-008** After uninstall, 0 Cheaper entries are left in the user's settings and 0 Cheaper files in the config folder; a settings file that nobody else edited is byte-identical to the one before install.
- **SC-009** The guard's check takes at most 20 ms (median of 10) at the size in FR-025.
- **SC-010** A copy with the 5 planted losses of FR-011 ends with all 5 source blocks standing in it byte for byte and 0 open findings, or as `rejected`. A copy with one change made on purpose, and a note that says why, ends the same way.
- **SC-011** With a set loaded, adding one rule file and editing another leads, with 0 commands typed, to 2 of 2 being compacted after the next look that finds them at rest (10 minutes unchanged); 100% of the sessions in between hold their full text; the notice names both files and the tokens used; at most 300,000 tokens are used in 24 hours.

## Scope

**In:** the above. **Out:** choosing which rules apply (013); path-scoped rules and skills; the memory index; system prompt and tool text; shortening the prompt or history of a running chat; loading copies in other harnesses before T015; the desktop and web repositories; publishing or deploying.
**Must not be touched:** any source file; 013's record and verdicts; the plugin's `hooks.json`; the output of `switches()`; the router; `cli/src/peek/tagline.js`.

**Separate deliverable, not part of this repository:** the owner's own compacted set and its ledger. They hold his rule text, so they live only in his private rules repository. Task T012 has its own done criteria. No line, rule name or finding from it is copied here, sizes and counts only.

## Clarifications (answered from the repository, the brief and the owner's later words, 2026-12-29)

- *Who is the "second task"?* A separate model run in its own process, FR-011. In a set made by hand it is any other session, whose id is recorded.
- *Why not write the shorter text into the original?* For users of the product the original must stay recoverable byte for byte, others read it, and 013 would take it for a changed rule. The owner's own set may do it, because it stands in a repository with history (T012).
- *Where is the linked document for history?* The owner asked that repetition and incident history "move to a linked doc". For a loaded copy that document is the original: whole, at a known path, never out of date, and named in the copy's first line. No second file is written. This meets the purpose in another way than the words suggest. In the owner's own set, where the original is replaced, a real separate document is required and checked (FR-010).
- *Can the same rule in two files be kept once?* No. 013 may leave out the file that kept it (FR-010). This costs some of the saving.
- *Does it need a yes for each run?* No. The owner answered this on 2026-12-29 (his third quote above). It replaces the author's earlier answer, "build only on command".

**For the owner. Work goes on with the answer given here.**

- **D1 First write and first spending without a question.** Constitution V says that a change to another program's settings "MUST be asked for". The owner's words ask for a feature that works whenever Cheaper is installed and the switch is on. *Built: a notice, a day's wait, then it runs (FR-003). He should either accept this as an exception to V or have the first run on each machine wait for one yes.* Slices 1 and 2 do not depend on the answer.
- **D2 Missing proof D.** Spec 007 rule 6 says "not proven means off", and 007's class `rewritten` needs proof D as well as C. *Built: the judgement by meaning with put-back, and "equal behaviour not measured" stated.* A real paired comparison would need far more than the $5 cap of spec 007.
- **D3 On for users without evidence from real traffic** (constitution IV). The release gate accepts this with an entry in `docs/release/feature-exceptions.json`. **The gate does not see the bigger conflict:** its rule "may change what the model reads and has no proof pass" skips `CLIENT_SIDE` rows, so it stays green for this feature. The entry's `reason` therefore names proof D, the settings write and the token use, and its `owner_words` hold the first and the third quote above. *Recommended: his own machines first, the default for other users after T009 and T011 have results.* The registry row lands last for that reason (slice 3).

## Definition of done

FR-001 to FR-028 are built, or open with the slice named; each named test red without its change and green with it; docs, README, CHANGELOG, the stores registry and the text-for-the-model page are written; everything is on `origin/dev`; the installed CLI and plugin are read back; SC-001 to SC-011 each have a recorded result or `unverified` with the reason; T012 is reported separately. Screens that change (Features tab, notices) are captured, opened and compared with this text. Not verified until seen: the points listed in research R2.

**Review passes run:** high effort (pass 2), max effort at `7f70d19f`, Fable at high effort at `5b7276b7`; the Warrior Army Core pass was not run, because it reads the spec only and the open risks are in the code.

**Pass 2:** high effort, by Claude Opus 5.6, which did not write the spec, 2026-12-29 ([checklist](reviews/high-review-checklist.md)). It also wrote in the owner's two later requirements, so **FR-011, FR-012, FR-026 to FR-028 and the new loading layout have had no reader other than their author**; the next pass should start there.

## Open after the max review (2026-12-30)

Fixed, with a test each: M1 to M16, M20, C10, and the slow `status` on a large history. Still open ([findings](reviews/max-checklist.md)):

- **M17**, what stays: a settings file with arrays on one line comes back with the same values but not byte for byte
  (SC-008), since keeping the old bytes would mean keeping a second copy of the settings file; a second marketplace name
  of the plugin is not known to the program.
- **M18**, what stays: the tasks not ticked in `tasks.md` stay so until their done conditions have a recorded run; the
  requirements named in the last paragraph of this file have still had no second reader but the max review.
- **M19**, what stays: what the user is told when `off` cannot be stored has no test of its own.
- **M21**, what stays: work folder files are pruned one by one by age, so a folder a person still uses can lose one.
- **FR-008**: an added flag is a finding now; an added variable name in plain text is not.
- **M10**, a limit: a place last written by an older guard has no record of its bytes, so an earlier fallback text
  there is kept as if it were an edit.
- **M17**: a loaded source that gains an import or passes 256 KB is dropped by `leaving()` as read in the code;
  not tried.
- **M4** and **M5** were not tried in the interactive terminal, the desktop app, with a key-store login or with an
  `apiKeyHelper`.
- **M5, what stays:** a session under the desktop app that nobody reads (a sub-session, a scheduled task) reports `claude-desktop` as a person's does, as far as is known (`unverified`): it can give and use up a notice.

## Open after the Fable review (2026-12-30)

Fixed: F1 to F6 and the order of the guard's line (F8), each with a test; the lines of F7; a planted fault for each fix of
both reviews (F9, [mutations](reviews/mutations.js)). Still open
([findings](reviews/fable-checklist.md)):

- **F1**, what stays: an active federation profile now stops automatic runs, with the rest of the
  [login review](reviews/login-env-checklist.md); a `user_oauth` profile does not; a user whose only sign-in is a token variable or the desktop app gets no automatic
  build (the run ends `unavailable` and pays nothing). Neither was tried with a real login.
- **F8**, a pattern with `[abc]` or `!(a)` is read as plain text by the guard (`unverified` whether the program reads it
  otherwise; changing it also changes how spec 013 matches). An uninstall that passed its idle check just before an
  `install` by hand took the lock can remove the record while the settings are written, a window of milliseconds that
  needs both typed at once. An `off` typed during an `install` by hand loses when an `off` was stored before it began,
  since the store does not say when; the install's last line names what happens next.
- **F4**, what stays: with the switch off, a deleted source is not dropped from the set until it is on again; the guard
  already leaves its place empty.
- The fixes of this review were not tried with the real program.
