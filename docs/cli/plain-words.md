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
| Under a period: the gateway's note, `↳ 100% of this window's tokens are not in the price catalog, ...` | `↳ Amount not shown`, then the sentence (`More than a fifth of the tokens could not be priced, so no amount is given. ...`), then `Details:` and the gateway's note, unchanged. The first label of the table of FR-084 is the mark; each further label adds its sentence on its own line; a label the table does not know reads `↳ See note` and the gateway's note is the sentence. A period with no label and no note prints nothing. The terminal has no icon, so all of it is printed |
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

## Time zone, footnotes and plain plurals in the printed reports (T075, FR-098)

Date: 2026-12-26, lane B, writer K. Files: `cli/src/logs.js`, `cli/src/reports.js`, `cli/src/savings.js`,
`cli/src/monitor.js`, and a new `cli/src/term_words.js` (pure helpers: zone phrase, a time in a zone, plurals,
commands out of sentences, a name that fits, a block printed once). Why: a reader who had never seen Cheaper read
`logs --terminal` (3 of 5: no time zone, `none*` with no footnote), `reports --terminal` (2 of 5: "call(s)", a
backticked command) and `savings` (3 of 5: the same block four times).

### Which day is "today"? (read from the code, 2026-12-26)

| Surface | Zone it uses | Where |
|---|---|---|
| The dashboard | the browser's, sent as `?tz=` | `cli/assets/gateway/app/dashboard.html` (`Intl.DateTimeFormat().resolvedOptions().timeZone` appended to the report requests) |
| `cheaper savings` | this computer's | `savings.js` `compute()` passes no zone, so `periods.disjointLadder` and `periods.periodBounds` use `Intl.DateTimeFormat().resolvedOptions().timeZone` |
| `cheaper reports --terminal` | **none was asked for**, so the gateway answered in UTC | `reports.js` `fetchReport` sent `api.qs({ tz: o.tz })` with `o.tz` null; `gateway/app/periods.py` `zone()` resolves an absent zone to `UTC`. Only the fallback `localReport` used this computer's zone. |

So "Today" ended at UTC midnight in `cheaper reports` and at local midnight on the other two. Decision, made from this and
not assumed: **the printed report now asks for this computer's zone** unless `--tz` is given (`terminalZone` in
`reports.js`), which is what the dashboard and `savings` already use, and its header says so:
`time zone America/Los_Angeles (this computer's)`. With `--tz X` the header reads `time zone X`. The zone printed is the one
the gateway echoes (`r.tz`), so if the gateway could not use the zone it asked for, the page says what it really used.
The bounds column used to be cut from an ISO string (UTC whatever the header said); it is now written in that zone.

`reports --json` is **not** changed (the bytes are a contract): it still asks for no zone, so its default day boundary is
UTC unless `--tz` is passed. That means the default of `reports --json` and `reports --terminal` now differ, and this
page says so rather than hiding it.

One difference this does not remove: `cheaper savings` reads the local record files only, while `cheaper reports` reads
through the running gateway, which also counts the measured calls in its own database. On the demo data the Lifetime
measured figure is $0.11 in `savings` and $0.75 in `reports`; Lifetime has no day boundary, so that gap is the
source and not the zone. `savings` now says `source: this computer's record files` in its header, as `reports` already
said `source: gateway`.

| Where | Was | Is |
|---|---|---|
| `logs --terminal` header | `source: gateway` and times cut from an ISO string (UTC, unnamed) | `source: gateway · times are in the time zone America/Los_Angeles (this computer's)`; each time is the same instant read in that zone (the dashboard's Logs tab does the same). |
| `logs --terminal` Reasoning column | `none*` with no footnote | when a `none*` is on screen: `* No reasoning level was asked for, or none was captured.` (the registry's own words for the mark are "none or not captured"). Nothing printed when no mark is. |
| `logs --terminal` last column | `Δ $` | `Saved $`; when a minus sign is on screen: `A minus sign in the Saved column means the call cost more than the baseline.` |
| `logs --terminal` pair and source columns | cut at 35 and 13 characters, mid-name | the columns grow to the longest value (pair up to 70, source up to 30); beyond that an ellipsis marks the cut. |
| `reports --terminal` header | `timezone UTC` | `time zone America/Los_Angeles (this computer's)` |
| `reports --terminal` | `1 window(s) below withhold their dollars`; the gateway's `2 of 6 call(s)`, `1 call(s) are not in the price catalog` and `n call(s) attributed to no day` | `1 period below withholds its dollars`; `2 of 6 calls`, `1 call is not in the price catalog`; `3 calls attributed to no day`. A number in front decides one or many, and the verb after it follows. |
| `reports` and `savings` | the gateway's sentence carried the clause "refresh with cheaper update" with the command between backticks | the clause leaves the sentence and the command stands alone: `Type this in a terminal: cheaper update` |
| `reports` and `savings`, several periods | the same "Partly covered" block printed under every period (four times) | printed once; later periods read `Partly covered (as above)` |
| `reports` composition | model and harness names cut at 33 characters, mid-word | whole; an ellipsis only past 33 |
| `savings` header | `timezone America/Los_Angeles` | `source: this computer's record files · time zone America/Los_Angeles (this computer's)`; `1 est. call` where it said `1 est. calls` |
| `monitor` | no zone; `N priced call(s) have no all-frontier rate` | the header names the zone the times are read in; `7 priced calls have` / `1 priced call has` |

Not changed, on purpose: every dollar figure, `--json`, CSV and the files; the long sentences FR-084 requires word for word (the caveat under "Savings by period" still says "withheld", as the page does); the gateway's own
note text (it still says `call(s)` in the JSON; only the printed copy is made plural-correct).

Tests: `cli/test/terminal_polish.test.js` (new: helpers by known answer; the logs header, times, whole names, footnote
and minus note; the reports header, bounds, plurals, backticks, repeated block, names, undated bucket, and which zone
`run` asks for; the monitor header and plural), `cli/test/savings.test.js` (header, source, singular, command),
`cli/test/monitor.test.js` (the plural in its older test).

## Terminal words after the addendum (spec 009 T069 terminal part, T075 finish)

Date: 2026-12-26, lane B. Files: `cli/src/logs.js`, `cli/src/monitor.js`, `cli/src/reports.js`, `cli/src/savings.js`,
`cli/src/term_words.js` (`sayOnce`). Display only: `--json`, CSV, every dollar figure and every row are the same.

| Was | Is |
|---|---|
| `logs` and `monitor`: the plain reason was asked for without the call's `decision`, so a row whose reason has no sentence of its own printed "No plain reason is available for this call." on every row | `logs` passes the row's `decision`: `Kept the model you asked for.`, `Cheaper chose a smaller model.` (`downgrade` or `routed`) or `Cheaper chose a larger model.` (`escalate`). `monitor` passes it when the feed carries one; the gateway's `recent` feed has none today, so those rows have no outcome to state |
| a reason that says nothing, repeated under every row | printed once, then `—` (the page does the same) |
| a period or chart bar whose dollars are not given: cell `withheld` | cell `not shown`, the word the pages use; the note under it still reads `Amount not shown` |

Where the sentences of FR-084 are required word for word they keep their wording, "withheld" included (the heading
note and the footnote under "Savings by period"). The plurals use `plainPlurals` everywhere a count is printed; no
"call(s)" or "window(s)" is left in a terminal cell.

Tests: `cli/test/terminal_polish.test.js` (the helper by known answer; the outcome sentences on `logs`; the once-then-dash
rule on `logs` and `monitor`; the `not shown` cell on `reports`), `cli/test/html.test.js` (the two assertions that
pinned the old cell word).

## Third reading test (spec 009 T081 to T084, writer K2)

Date: 2026-12-26, lane B. Why: a reader who had never seen Cheaper scored `logs` 3, `reports` 2, `savings` 2, `features` 3
and `gateway status` 2 of 5. The owner's words: there is "slop AI text" and "log files that show like slop that no one's
going to be able to understand". Files: `cli/src/savings.js`, `cli/src/reports.js`, `cli/src/logs.js`,
`cli/src/attribution_render.js`, `cli/src/attribution_detail.js`, `cli/src/term_words.js`, `cli/src/gateway.js` (one message).
Display only: `--json`, CSV, every figure and every row are the same.

| Command | Was | Is |
|---|---|---|
| `savings` | `Type this in a terminal: cheaper update` (it already is a terminal); `Partly covered (as above)`; `1.2M unpriced tokens`; nothing said why its totals differ from `reports` | `Run: cheaper update`; `(explained above)`; `1.2M not priced`; one line under the header: `These figures read only the record files on this computer. Calls that only the gateway recorded are not included, so they can be lower than the totals of cheaper reports.`; three lines under the figures: what `measured` and `est.` are, that tokens include input the provider kept in its cache, and that `Not priced = tokens of calls that could not be given a price`. |
| `reports --terminal` | `(n is shown so a 400% jump on 3 events reads as noise)`; the footer's `bases` and `SEPARATE`; `Type this in a terminal:` | `(n = the calls behind each figure. A big change on a few calls means little.)`; the footer reads `measured = counted by the Cheaper gateway from the usage the provider reported.` and `estimated = worked out afterwards from chat history files on this computer.`; `Run:`. When a period is withheld, one line under the footnote says in plain words what "withheld", "not shown" and "events" mean. |
| `logs --terminal` | `Baseline → Served`, `Decision` and `unknown` unexplained | three lines above the table: Baseline is the model you asked for, Served the one that answered, Baseline $ and Actual $ what each costs for the call; `kept`, `downgrade`, `escalate`, `unknown = the outcome was not recorded`; Tokens are input / output. |
| `features` | `fires 15.4%`, `fires —`; `Value is an estimated range of API-equivalent spend`; `0 of 0 calls have an evidence record.`; `Left out of the ranking: 351` under `350 are off ... left out of this list` | `acted on 15.4%` / `no rate yet`, with one line saying it is the share of the calls a feature could work on where it did something (`explain` reads the same); the legend says API-equivalent is what the same calls would cost at the provider's own prices; `No calls yet.` for zero, else `12 of 40 calls have a record of what each feature did.`; `Not in the ranking: ...` followed by one sentence that the ranking is a separate list, so its count can differ from the list's. `Run: cheaper features --all`. |
| `gateway status` | `gateway: stopped` and nothing else | `gateway: stopped  (Cheaper has no record of a running gateway; the port was not checked)` and `Next: run cheaper gateway start. A gateway that was started another way leaves no record here, so this check does not see it.` The dead-pid case says `its record is out of date: pid N is gone; the port was not checked`. |

### What was read from the code (not assumed)

* Two counts of "left out" on `features`: the list's `350` is the features whose family is "Off or not wired"; the ranking's
  `351` is `payload.ranking.excluded`, every feature that has no result to rank. They are different lists, so they are not
  made to agree; the sentence says so.
* `savings` token figures are `derive.totalTokens`: input + output + cache reads + cache writes (`cli/src/peek/derive.js`).
  A call of 900 in / 1,200 out with a large cached prefix therefore counts as 212.1K. Known answer in `savings.test.js`.
* `savings` reads only the record files on this computer (`savings.js` `compute()` -> `store.readRows`), while `reports` goes
  through the gateway, which also counts its own store. No count of the left-out calls is printed: the data is not at hand
  in `savings`, so the sentence is generic.
* The "withheld" footnote and the heading note under "Savings by period" stay word for word (FR-084; `html.test.js` pins them to
  the page). The plain words are a separate line, so the two surfaces still agree.
* `gateway status` read only `gateway.pid` (`gateway.js` `status()`) when this section was written, so a healthy gateway started
  by a script left no pid file and was reported as `stopped`. That is the defect fixed in "`gateway status` asks the port"
  below; the sentences in the table row above are the ones this section first wrote and are replaced by the ones below.
* "Days start at midnight in <zone>; the printable report uses UTC." was NOT added: the printable report's zone is whatever
  `tz` the page sends to the gateway (`periods.zone()` answers UTC only when none is sent), and `report.html` reads the browser's
  zone, so the claim is not confirmed. The terminal header already names its zone.
* `logs` already prints the `none*` footnote when the mark is on screen (`* No reasoning level was asked for, or none was captured.`),
  at the bottom of the output; the reader missed it. It is unchanged.
* `138 features are not classified yet; profiles leave them alone.` is printed by `cheaper profile` from the gateway's own
  sentence (`profiles.py`, `profile.js` `profile.note`): not a file of this lane, so it is not changed here.

Tests: `cli/test/terminal_polish.test.js` (reports, logs and the internal-words list over every new sentence),
`cli/test/savings.test.js`, `cli/test/attribution_render.test.js`, `cli/test/attribution_cli.test.js`, `cli/test/gateway.test.js`;
older assertions of the old words were updated.

## `gateway status` asks the port (spec 009 lane B)

Date: 2026-12-26. Why: a gateway answering `/healthz` on port 8991 was reported `gateway: stopped`, because `status()`
(`cli/src/gateway.js`) read only the pid file that `cheaper gateway start` writes. A gateway started by a script or a
service manager leaves no pid file, and a status that says "stopped" over a working gateway makes a person restart or kill
something that is fine. Files: `cli/src/gateway.js` (`status`, new `probeHealthSync`), `cli/test/gateway_status_probe.test.js`,
`cli/test/gateway.test.js`.

| State | What is printed |
|---|---|
| A live pid record names the gateway | Unchanged: `gateway: running  (pid N, port P)`. The port is not asked. |
| A live pid record that is not the gateway | Unchanged: `stopped  (stale pid file: ...)`. The port is not asked. |
| No record, or its pid is gone, and the port answers `ok` | `gateway: running  (answering on port P; no pid record, so it was not started by this command)` and `stop and restart need the pid record: stop it the way you started it.` |
| No record, or its pid is gone, and something on the port answers but not as a gateway (a 404, a 500, no JSON, `ok` not true) | `stopped  (...; port P is in use, but what is there did not answer as a gateway)` and a next step: free it or start on another port. |
| No record, and nothing answers | `stopped  (no record of a running gateway; port P was checked and nothing answered)` and `Next: run cheaper gateway start.` |
| The port accepts but does not answer inside the time | `gateway: unknown  (...; port P did not answer within a second)`. |

What the check does: one `GET http://127.0.0.1:P/healthz`, made by a short node child (the command is synchronous), 800 ms at
most, no shell, no header, no token; the only thing read from the answer is whether `ok` is `true`. P is the recorded port when
the record names one, else `CHEAPER_PORT`, else 8787. What it does not do: it does not check that the answer is the Cheaper
gateway (the `/healthz` identity fields are not read, so any program answering `{"ok":true}` there is called running), and it
does not make `stop` or `restart` signal a process that has no pid record; they still act only on the record.

Tests: `cli/test/gateway_status_probe.test.js` (real local servers: 200, 500, `ok:false`, closed port, a server that never
answers, a gone pid with a recorded port, a live pid record) and `cli/test/gateway.test.js` (the injected-probe cases).
