# Rule compaction: the line ledger and the program checks

Spec 014 task T001 (FR-007 to FR-010, SC-002). Source `cli/src/rule_ledger.js`, tests `cli/test/rule_ledger.test.js`,
fixtures `cli/test/fixtures/rule-compact/` (invented rules only; this repository is public).

## Why

A shortened copy of a rule file must account for every line of the original. A program can check that each line went
somewhere and that literal things survived. It cannot check meaning. It only refuses; **a pass is not a proof**
(FR-011 judges meaning). The five planted losses of FR-011 pass these checks, and a test says so on purpose.

## What it holds

A ledger is numbers and digests, no rule text: `source` and `copy` digests; `entries` (`from`, `to`, `how`:
`verbatim`, `compacted`, `moved` with `why`, or `not_loaded`; `at` = copy lines; a repetition may name `file`);
`wordForWord` (`line`, `at`, `len`, `reader`, `readerLine`). `check()` returns every finding, each with a code and, for
the user only, the line's text.

| Code | Meaning |
|---|---|
| `uncovered`, `covered_twice`, `bad_entry`, `bad_reason`, `range_outside`, `not_loaded_wrong`, `verbatim_changed` | ledger coverage |
| `added` | a copy line (not the first) that no entry claims |
| `number_changed`, `number_lost`, `number_word_lost`, `date_lost`, `command_lost`, `path_lost`, `flag_lost`, `url_lost` | a literal is gone |
| `<class>_lost`, `<class>_added` | strength class: forbid, require, advise, allow, only, except, condition, ask |
| `comparison_flipped`, `comparison_lost`, `comparison_added` | "at least" or "at most" beside a number |
| `number_invented`, `date_invented`, `code_invented`, `url_invented`, `path_invented` | in the copy, not in the source |
| `variable_invented` | a variable name in plain text (`$NAME`, or capitals joined by `_`) that the source does not hold (FR-008; `rule_compact_open.test.js`). A name the source writes after a dot or a hyphen counts as held. A lower-case name, or one word of capitals without `$`, is left to the reviewer |
| `wordforword_changed` | a quoted string or `NAME=v1` marker is not byte for byte |
| `repetition_elsewhere` | a repetition names another file |
| `signal_lost`, `first_line`, `moved_missing`, `linked_loads`, `linked_unreadable` | FR-010 |
| `source_digest`, `copy_digest`, `cannot_check` | stale ledger; a source that is not mostly English |

## Word-for-word search

`findWordForWord()` reads the config folder's `hooks`, `bin`, `skills`, `agents`, `commands`, the given `--readers`
folders, hook commands in the user's and project's settings and the scripts they start. A reader counts if it names the
source (path, file name or folder). Each search first finds a reader it planted itself; if it does not, or a folder or
settings file cannot be read, it returns `{ok: false, reason}` and no list. A file over 1 MB, a binary file and a hook script that cannot be found are listed in `skipped`; a
caller must show that list. `~`, `$HOME` and `$CLAUDE_PROJECT_DIR` are expanded.

## Rules it follows, and what it affects

FR-009, FR-010, FR-024 (no rule text stored), public-repository fixtures. It requires `rule_diet.js` `loadRules` for the
013 signals and changes nothing there. No command, switch or settings file uses it yet; T005 and T003 are the callers.

## Limits

The word table is English and proposed. Numbers need the same unit word family. "Unit" is a short list (%, sizes, time
units, tokens, x). A word-for-word string is found only where the reader quotes it on one line. A marker or quoted
string is compared as written. Nothing here reads meaning.

## Choices beyond the plan's ledger format, and tests not written

A repetition entry carries `at` (copy lines) and may carry `file`; `wordForWord` carries `at` and `len`. T005 and T003
build on this. Written but not exercised by a test: `verbatim_changed`, `cannot_check`, `url_lost`, `number_lost`,
`bad_reason`, `source_digest`, `comparison_lost`, `comparison_added`, the `date_`, `code_` (other than with a lost
command), `url_` and `path_invented` codes, and the `@` import half of `linked_loads`.

## Globs (2026-12-30)

The path reader takes `test.js` out of `*.test.js`. A path is now also held when the same reading of the source (for
invented) or of the copy range (for lost) yields it, so a line that stands unchanged raises no path finding.

## File names with more than one dot (max review M14, 2026-12-30)

A file name is now read whole: `app.config.js`, `shed.toml.backup`, `.env.dev`, and `.ts`, `.tsx`, `.jsx`, `.mjs`,
`.cjs` names. Before, two different names could read as the same last part and a changed one passed. A name cut from a
glob (`*.test.js`) is still neither lost nor invented. Test: `rule_ledger.test.js`.

## A requirement cannot leave as background (max review M12, 2026-12-30)

A line labelled `moved` (history, rationale, example) that holds never, must, always, required, shall, do not, ask
first, only, except, unless, forbidden, a comparison, a flag or a code span is now a finding, `moved_requirement`, and
goes back into the copy. The reviewer's invented file also has one requirement labelled `moved` without any of those,
so a reviewer that accepts it counts for nothing. This puts back more history lines than before; what that does to the
real ratio is `unverified`. Tests: `rule_ledger.test.js`, `rule_work.test.js`.
