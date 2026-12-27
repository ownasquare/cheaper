# Plain words in the terminal

Date: 2026-12-26. Spec: `specs/009-ui-clutter-fixes` (FR-036, FR-040 to FR-043, FR-082, FR-089), lane B.
The sentences come from `cli/src/plain_reasons.js`; see `docs/ui/2026-12-26-plain-reasons.md` for how they are
made and checked. Display only: `--json`, CSV and files keep the raw text, byte for byte.

## `cheaper features` and `cheaper features explain <id>` (T013)

Files: `cli/src/attribution_render.js`, `cli/src/attribution_detail.js`. The command `cheaper attribution`
does not exist; these are the commands (`cheaper features`, `cheaper features explain`, `cheaper chats`).

| Was | Is |
|---|---|
| The verdict chip printed the code (`silent_inert`, `blocked_plumbing`, `never_on`) | The chip prints the title of the verdict's family: Contributing, Needs a decision, Fix first, Cannot be measured, Waiting for data, Off or not wired (or "warming up" before a verdict exists). `--verdict <code>` still takes the code. |
| `explain` printed `code (family)`, `action: turn_off`, `confidence: candidate`, `blocked by: min_days` | `Needs a decision [silent_inert] · what to do: turn it off · confidence: confirmed` and `held back by: too few days observed`. The code is printed once, in brackets, because `--verdict` takes it. Action, confidence and blockers are read from tables in `attribution_detail.js`; a value that is not in a table is printed with its underscores turned into spaces. |
| `explain` printed a line with trait, risk class and books, and the 27 limits of the verdict policy | Both are left out of the text and stay in `--json`. |
| `skipped by class: plumbing 143 · workload 0 · unclassified 0` and `top skip reasons: no_session (plumbing) 143` | One line: `stood down on: Cheaper could not use it on this kind of request 143 · Nothing in the request for it to work on 5 · Other reason 2`. The 98 codes of `skip_reasons.json` give four texts (plumbing, workload, error, and everything else); the counts of one class are added. The totals the gateway sends are used; an error stand-down, which the totals do not carry, is added from the top list. |
| `Left out of the ranking: id (overhead unmeasured)` made from the code with spaces | The five ranking codes read: no result to rank yet, its delay is not measured, it adds too much delay, its effect on answers is not measured, not readable. |
| The header named `instrumentation v1`; `ranked by: low_risk` | `(policy v1)`; `ranked by: low risk`. |
| `lab record ... positive control:` | `lab result ... lab check that the feature fires:` |

Feature ids keep their underscores because they are what one types. The test
`cli/test/plain_cli_output.test.js` reads all the output of rows of every shape and requires that no word with an
underscore is left apart from feature ids and that one bracket, and none of the words of spec FR-089.

Tests: `cli/test/attribution_render.test.js`, `attribution_cli.test.js`, `attribution.test.js` (updated to the
new words), `plain_cli_output.test.js` (new). The mutation script `cli/scripts/attribution_cli_mutation_check.js`
anchors on lines of `attribution_render.js` that were kept as they were.

## `cheaper logs` and `cheaper monitor` (T012)

Files: `cli/src/logs.js`, `cli/src/monitor.js`. Sentences: `cli/src/plain_reasons.js`.

| Was | Is |
|---|---|
| First line `cheaper logs — every routed call, priced at its own day and SKU` | `cheaper logs — Every recorded call, each at the price of its own day` (FR-083, the same words as the dashboard's Logs heading and its note) |
| Under a row: `↳ no figure claimed: served not in catalog`, and no reason at all | Under each row: `↳` and the plain reason (`Kept: the model you asked for was used.`); a row without one reads `No reason was recorded.`; a "no price" code is its sentence (`↳ No price: the price list has none for this model on that day.`, or `No comparison: ...` where the price is known and only the comparison is open) (FR-040). |
| `2 segment(s) could NOT BE READ (permissions or an incomplete copy)...`, `1 sealed segment(s) are CORRUPT (the archive did not inflate)...`, `... end in a partial line (a chat is still writing)...`, `... NEWER Cheaper ... Upgrade: ...` | The sentences of FR-082, made from the counts: `2 files of records could not be opened, so calls are missing here. How many is not known.`, `... are damaged ...`, `5 lines could not be read and were left out.`, `6 records were written by a newer Cheaper and are not counted. Update it: npm i -g cheaper`, `The last line of 7 files was still being written. It is read next time.` When the rows came from the gateway, its own counts are read (`fold.quarantined`, `read.partial_tail`, `read.future_schema`): `7 records are left out: they are not certain enough to count.` A capped count adds `More than 20,000 calls match. The exact number is not counted.` |
| `No READABLE events in this range — see the unaccounted segment(s) above.`, `(of the segments that could be read — see above)` | `No calls could be read in this range — see the notices above.`, `(some calls could not be read — see above)` |
| `cheaper monitor`: `not priced: 2 estimated usage, 1 non 2xx` | `not priced: 2 calls (the provider did not report the tokens), 1 call (the call did not succeed)`; a code nobody has described reads `(no price could be worked out)`. |
| `cheaper monitor`, recent calls: the first 60 characters of the raw reason, and the size `passthrough` | The plain sentence (at most 90 characters) and the size as the register shows it: a kept call reads `kept`, a call with no size `not recorded`; `haiku`, `sonnet` and `opus` stay until spec 008 FR-017 replaces the column. Its line about calls with no all-frontier price stays until 008 T015 removes that comparison. |

`--json`, CSV, files and `/api/v1/*` are the same bytes as before: nothing here changes a row. The local
reader's rows (`logs.localRows`) are not touched, so the size of a call read from a chat file is worked out
only while printing (a kept call is `passthrough`; any other has none, so no sentence names a size for it).

Tests: `cli/test/plain_cli_output.test.js` (new parts: first line, a plain line under each row, the entries of
the list of real reasons through `logs` and `monitor` with none of the words of `cli/test/fixtures/internal_words.json`,
each store notice with its count), `cli/test/raw_reason_kept.test.js` (new: the printing functions change no
row, `monitor --json` is the payload byte for byte, and no module that writes an export reads the plain
sentences), `cli/test/monitor.test.js` and `cli/test/peek.test.js` (the logs test) follow the new words.

## The start messages (T014)

Files: `cli/src/gateway.js`, `cli/src/launch.js`, `cli/src/autostart.js` (messages only), with `failureLines` in
`cli/src/plain_reasons.js` (outside the part the page copies). FR-043: a message about a failure that names a log
file says, in this order, **what happened**, **what to do**, and **where the log is**. No command prints the
content of a log file, and the operating system's own words (an error code, the text of an exception) are not in
the sentence.

| Where | Was | Is |
|---|---|---|
| `gateway start`, the child died | `✗ the gateway exited immediately (pid 4242 is gone)  — see <log>` | `✗ The gateway stopped right after it started (pid 4242 is gone).` then `Next: run cheaper gateway start again. If it stops again, read the log file.` then `The log file is <log>` |
| `gateway start`, alive but silent | `! gateway process is up ... did not answer /healthz within 15s  — could not confirm it is serving; check: ...` | `! The gateway process is running (pid N) on port P, but it has not answered within 15s, so Cheaper could not confirm it is serving.` / `Next: wait a moment, then run cheaper gateway status.` / the log path |
| the engine is down | `the front door is up (pid N) on port P, but the engine is starting: requests go straight to the provider, and no saving feature runs  — see <log>` | `The gateway is running (pid N) on port P, but its engine is starting, so requests go straight to the provider and no saving feature runs.` / `Next: run cheaper gateway restart.` / the log path. The same through the login entry. |
| the login entry could not start it, nothing answered, or an older gateway answers | one line ending `— see <log>` | the same three parts; `launchd could not start the gateway: <what launchctl said>.` keeps the manager's answer, which is not a log file's content. |
| `launch` (the dashboard cannot open) | `Gateway did not become healthy ...` then `Check the log:  <path>` then `Or try: ...` | `The gateway did not answer on port P within 15s, so the dashboard cannot open.` / `Next: run cheaper gateway start, then try again.` / the log path |
| `gateway start`, `gateway.log` cannot be made private | `! could not restrict <path> to 0600 (EPERM)  — other accounts on this machine may be able to read it` | `! The gateway log file could not be made private, so other accounts on this computer may be able to read it.` / `Next: change its permissions by hand so that only you can read it; the gateway works without that.` / the path |
| `autostart enable`, the log cannot be made private | `! could not restrict <path> to 0600 (EPERM)  — other accounts ...` | `! The start-up log file could not be made private, so other accounts on this computer may be able to read it.` / `Next: change its permissions by hand so that only you can read it; the entry works without that.` / the path |
| `autostart enable` and `status`, the oversized log could not be trimmed | `! could not rotate the oversized log (EPERM)` | the same three parts; `rotated:` is now `trimmed:` |
| `autostart enable` and `status`, the `log:` line | `log: <path>  (0600; capped at 5MB ... nothing rotates it in between)` and a bare `log: <path>` | `log: <path>  (readable only by you; trimmed to 5MB each time a cheaper autostart command runs. Read it if the gateway does not start)` and `log: <path>  (read it if the gateway does not start)` |

Tests: `cli/test/gateway.test.js` (the dead child, the silent child and the engine through the login entry check
the three lines in order and that a planted log file's lines are never printed), `cli/test/autostart.test.js` (a
log that cannot be protected, and the status line), `cli/test/plain_cli_output.test.js` (`failureLines`, and that
the three files use it and read no log).

## `cheaper reports` and `cheaper savings` (T064)

Date: 2026-12-26, lane A. Files: `cli/src/reports.js` (`periodLines`, `legacyLines`), `cli/src/savings.js`. The sentences come
from `cli/src/plain_reasons.js`, the same ones the dashboard and the printed report use (FR-038), so the three can never
tell different stories. Display only: `--json`, figures and rows are the same bytes as before.

| Was | Is |
|---|---|
| Under a period: the gateway's note, `↳ 100% of this window's tokens are not in the price catalog, ...` | `↳ Amount withheld`, then the sentence (`More than a fifth of the tokens could not be priced, so no amount is given. ...`), then `Details:` and the gateway's note, unchanged. The first label of the table of FR-084 is the mark; each further label adds its sentence on its own line; a label the table does not know reads `↳ See note` and the gateway's note is the sentence. A period with no label and no note prints nothing. The terminal has no icon, so all of it is printed |
| `(disjoint windows - the COUNTS add up to lifetime; the dollar column does not)` | `(The periods do not overlap and add up to Lifetime.)`, or `(The periods do not overlap. Calls add up to Lifetime; amounts do not, because some are withheld.)` |
| `Legacy (pre-store)  $4.92 · 2 chat-grain rows, dollars frozen, excluded from every period above` (and `... · frozen, excluded from periods` in `savings`) | `$4.92 across 2 older chats, kept apart from every period and total.` and a line under it: one figure for a whole chat, dollars frozen as computed at the time, timestamps imprecise, excluded from every period above and from Lifetime, never added to either basis |
| Composition keys `passthrough`, `(unclassified)`, `(unknown)`, `(none)` | `kept`, `not recorded` (`plainValue`, FR-036). The harness brand cell still reads the stored key |
| `savings`: `windows are half-open [from, to)` | `each period includes its start and stops just before its end` |
| `savings`: `2 segment(s) could NOT BE READ ...`, `... sealed segment(s) are CORRUPT ...`, `... partial line ...`, `... NEWER Cheaper ... Upgrade: ...`, `N lines could not be parsed` | the sentences of FR-082, made from the counts by `plainStoreNotices`, exactly as `cheaper logs` prints them (`2 files of records could not be opened, so calls are missing here. How many is not known.` and so on). The records left out as not certain enough to count, which `savings` never said, are now said too. A count of 0 gives no sentence |
| `savings`: `N events across S segment(s).`, `No readable per-call events across ...`, `No per-call events recorded yet.` | `N records were read.` (`1 record was read.`; the number is the lines of records read before they are folded into calls, so it is not a count of calls), `No calls could be read - see the notices above.`, `No calls recorded yet.` |
| `savings`: `Full audit register + export:` | `Every recorded call and the export:` |

Tests: `cli/test/reports.test.js` and `cli/test/savings.test.js` (new T064 cases: every label, two labels, a tenth, the
gateway's note under "Details", the old chats, group names, no developer word), `cli/test/peek.test.js` (the broken-store
case of `savings` now pins the sentences of FR-082), `cli/test/html.test.js` (it drives both renderers over the same
payloads as the dashboard).

## `cheaper features`: a short view first (T074, FR-097)

Date: 2026-12-26, lane B, writer K. Files: `cli/src/attribution_render.js` (`attentionLines`, `renderReport`'s `all`
option), `cli/src/attribution_args.js` (the new `--all` flag), `cli/src/attribution.js` (passes it on), the help text in
`cli/bin/cheaper.js`. Why: a reader who had never seen Cheaper scored the command 1 of 5 because it printed 718 lines
for 351 features, 329 of them the same pair of lines (`Off. Turn on shadow to learn.`).

| Was | Is |
|---|---|
| Every feature, with the group "Off or not wired" first-class in the list: 718 lines on the demo data | A summary first, then only the features that are on or have something to report. On the demo data it is under 80 lines. |
| No count of what is on | `1 feature is on or has something to report; 350 are off or not connected to the gateway, so they are left out of this list.` "On" is every feature whose family is not "Off or not wired" (the same family as the group title, so the two cannot disagree). |
| Nothing said which features need a look | `2 features need a look: a, b` (a verdict of "Needs a decision" or "Fix first"; the first eight are named), or `No feature needs a decision or fixing.` |
| No way to ask for less | `cheaper features --all` prints the complete list, exactly as before. The short view ends with `Type this in a terminal: cheaper features --all` on its own line, shown only when something was left out. |

Rules kept:

* `--json` is the gateway's payload and does not read `--all`; the test compares its bytes with and without the flag.
* The query sent to the gateway does not depend on `--all` (the short view is made in the renderer, so the numbers and
  the verdicts are the same ones).
* `--verdict <code|family>` prints every row it matched, as if `--all` was given: asking for one verdict is asking for
  those rows, and summarising them away would answer a different question.
* `--sunset`, `--window`, `--harness`, `--model`, `--effort`, `--effort-raw`, `--rank-by` are unchanged.
* Only the "Off or not wired" group is left out of the short view. A feature the gateway has not folded yet ("still
  warming up"), and the "not in the registry" rows, stay.

Tests: `cli/test/attribution_render.test.js` (the short view under 80 lines with 300 features that are off, `--all`
holds every id, nothing needing a look, everything off, one off, `--all` parsed and the query unchanged),
`cli/test/attribution_cli.test.js` (through the real dispatcher: short, `--all`, same requests, `--json` byte for byte
with and without `--all`, `--verdict`, help text). The older tests that read the whole list pass `all: true`.
