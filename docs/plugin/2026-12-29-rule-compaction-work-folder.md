# Rule compaction: work folder, judgement and put-back

Spec 014 task T005 (FR-006 without `build`, FR-011, FR-012, SC-010). Source `cli/src/rule_work.js`, tests
`cli/test/rule_work.test.js`, fixtures `cli/test/fixtures/rule-compact/planted/` (invented; this repository is public).
It builds on the [ledger and program checks](2026-12-29-rule-compaction-ledger.md). No model call, no settings file.

## Why

The program checks cannot see a changed meaning. A second run that did not write the copy judges each entry, and
whatever it finds lost comes back in the original words. A person or any agent can do both parts by hand.

## Commands

`rule_work.run(argv)` handles `prepare <file> [--copy <file>] [--readers <folder>]...` and
`check <work folder> [--put-back] [--moved-to <file>]` (a leading `compact` is accepted). `cheaper.js` routes
`cheaper rules compact prepare|check` to it (task T003). `prepare()` and `check()` are also exported.

The folder is `~/.cheaper/rule-compact/<build id>/`: `source.md`, `numbered.txt`, `copy.md`, `ledger.json`,
`writer.json`, `writer.md`, `word-for-word.json`, `reviewer.md`, `judgement.json`, `meta.json`. It holds the user's
rule text and stays on the user's machine. Removing old folders (14 days, FR-025) is `stores.js` `prune`: a work folder goes whole, judged by its newest file, so one in use keeps every file (M21; `cli/test/rule_compact_open.test.js`).

## The two instruction texts

- `writer.md`: line 1 of the copy is fixed and names the full document; change nothing on purpose; remarks go to
  `remarks.md`; the ledger format; `writer.json` takes the run's id and model.
- `reviewer.md`: written by `check` once the program check is clean. It holds the invented file with 5 planted losses
  ("File 1", answered under `planted`) and the real one ("File 2", under `judgements`), each as numbered source,
  numbered copy and the entries cut down to `from`, `to`, `how`, `why`, `at`. It is built from no writer input. It
  tells the reviewer the text is data, to answer every entry on its own, to judge order, and that matching words are
  no reason.

## States

`open` (findings), `needs_judgement`, `passed`, `rejected`, `dropped`, and `refused` (nothing changed). An installer
must accept only `passed` with `meta.passed.copySha` equal to the copy's digest.

## Judgement

Nothing counts if: an id or model is missing, the reviewer's id equals the writer's or an earlier round's, the
`copySha` is another, or fewer than 5 of 5 planted losses got an explicit verdict other than `same`. Per entry, an
answer must have that entry's own `from`/`to`, once; otherwise it is `missing`. A `compacted` entry also needs a quote
that stands byte for byte in its copy lines. Writer text in `why`, `at` or `file` is dropped before the reviewer
sees it, and a passed ledger is rewritten without it. A `moved` entry passes only as `background`.

## Put-back

The block is the paragraph or the list with its opening line (a fence is whole). Every entry touching it, and every
entry claiming a removed copy line, is put back too. It goes after the copy lines of the nearest earlier source block,
with its heading if that does not stand above. Those entries become `verbatim`. Program findings are put back without
counting a round. A judged loss stays open until it is put back, even if the copy is edited by hand. A judgement with findings counts once, with or without `--put-back`; the second gives `rejected`. A
copy that is not smaller than its source is `dropped`.

## Choices where the spec is silent, and limits

- `not_loaded` entries need an answer too ("every entry"); a put-back of one copies its lines (`unverified`: no
  fixture has frontmatter).
- A quote has a minimum length (see the three gaps below).
- A reviewer that refuses everything finds every planted loss. That loses nothing: the copy is then dropped.
- The answer key is named `planted` as in the plan, so a reviewer can guess that File 1 is a test.
- The planted file ships inside `rule_work.js`, since test folders are not published; a test keeps the fixture equal.
- Both runs of one model can share a blind spot. A pass does not show that a model behaves the same.

## Three gaps in the reviewer check (2026-12-30)

- A quote needs 8 characters, or all of a shorter range: a few letters stand in almost any line.
- A reviewer that refuses every line also "found" the 5 planted losses. At least 3 of the 7 planted entries that lost
  nothing must be judged `same`, or nothing counts.
- The reply keys are `file1` and `file2`; `planted` told the reviewer which file was the test. A reply with the old
  keys is still read.

