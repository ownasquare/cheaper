# `cheaper report` — the printable terminal report

**Status:** implemented on branch `wt/terminal-report` (2026-12-15). Not published to npm.

## What it shows

```
cheaper report                    # today, coloured on a terminal
cheaper report -p 7d              # last 7 local days, including today
cheaper report -p 30d | lpr       # piped: plain ASCII, no escape codes
cheaper report --from 2026-12-01 --to 2026-12-10 --plain > dec.txt
cheaper report -p month --json    # the whole model, for scripts
```

| Section | Contents |
|---|---|
| Totals, per basis | Spent · Without Cheaper (= spent + saved) · Saved, in $ and % · tokens in / out / cache read / cache write |
| By model | calls, spent (80+ columns), saved, share of tokens, with a share bar |
| By tier | the same, grouped by the frozen content tier |
| By harness | the same, grouped by harness |
| By project | **not recorded**: the store keeps no path or project name (privacy allowlist in `cli/src/peek/emit.js`) |
| Saved by day | one ASCII sparkline (`[_ *?=@-]`) plus one bar per day; at most the last 31 days |

### Options

| Flag | Meaning |
|---|---|
| `-p, --period today\|7d\|30d\|month\|all` | Named period. `7d` and `30d` are the last N local calendar days including today. Default `today`. |
| `--from / --to YYYY-MM-DD` | Custom inclusive day range in the report time zone. |
| `--plain` / `--no-color` | No colour. Output is strictly 7-bit ASCII. This is also chosen automatically when stdout is not a terminal or `NO_COLOR` is set. |
| `--color` | Force colour, for example through `less -R`. |
| `--json` | The full model as JSON (`schema: "cheaper.report/1"`). |
| `--width N` | Layout width. Clamped to 60–160; defaults to the terminal width, or 80. |
| `--tz IANA` | Time zone for the period bounds and day list. |

## Insights (backlog B6, B9)

Below the breakdowns, `cli/src/insights.js` adds sections computed from the same stored rows and the same window
predicate (`store.windowDisposition`). Each call's dollars come from `derive.deriveRow`.

| Section | What it shows | Rule |
|---|---|---|
| Costliest calls (#116) | Top 5 calls by spend: day, model, session prefix, tokens, spend, basis | The store keeps no prompt text, so calls are identified, not quoted. Unpriceable calls are counted, not ranked. |
| Harnesses compared (#122) | Per harness and basis: calls, spend per priced call, saved, cache hit rate | Spend per call is the store's `spent ÷ calls` for that basis. Bases are never mixed. |
| Prompt-cache hit rate (#28, terminal half of #120) | `cache_read ÷ (cache_read + cache_write + fresh input)` per harness | Prints `-` when a harness sent no input, never 0%. |
| Prefix churn | Sessions with 5 or more calls where over 60% of calls wrote more cache than they read | Usually a prompt prefix that changes every turn. |
| Cost jumps (#121) | Sessions with a call at least 3x the session's median priced call and at least $0.05 | A session needs 4 or more priced calls. |
| Tips (#118) | Rule-based, each naming the fact that triggered it | Shows "Nothing stands out" when no rule fires. `--weekly` gives the last-7-days report. |

Not covered by insights: largest context parts (#57) and a project breakdown (#114). Both need data the store deliberately
does not keep (prompt content, paths).

## Where every number comes from

`cli/src/report.js` renders figures; it does not compute them:

- Totals, coverage, suppression, events and unpriced counts come from `store.reportWindow`.
- Model, tier and harness groups come from `store.reportBreakdown` (`served`, `tier`, `harness`).
- Days come from `store.reportTrend(…, 'day', …)`. Days with no calls are filled in as `-` (absent), never `$0.00`.
- Value, withheld, not-covered and absent are decided by `reports.claimState`, the predicate shared with the dashboard. A withheld figure prints `withheld` and never `$0.00` or a bar.
- The input/output/cache split is summed with `derive.tokensOf` over the rows that `store.windowDisposition` places in the window. A test pins that the split adds back up to the store's own token totals.

**"Without Cheaper" is spent + saved, not the store's `baseline`.** `foldRows` adds every
priced row's baseline, but `saved` counts only eligible (routed) rows. So `baseline − spent` is
not equal to `saved` whenever a user-chosen top-level turn ran below the session ceiling. Using
spent + saved keeps the three lines consistent when a reader subtracts them. The percentage is
saved ÷ (spent + saved). The tagline's own percentage uses a different denominator (eligible
rows' baseline), so the two percentages are not expected to match. The dollar figures are.

**Measured and estimated are never added together.** Gateway-measured calls and
transcript-estimated calls are shown as separate blocks and separate tables.

## Tests

`cli/test/report.test.js`:

- golden output at 60, 80 and 120 columns, over a hand-authored model, so no catalog price appears;
- every line fits its width, and plain output matches `^[\x20-\x7e\n]*$`;
- colour output with the ANSI codes stripped is byte-identical to plain;
- states: empty store, a period with no calls, a not-covered period, and a withheld day;
- end to end in an isolated HOME: a fixture chat is run through `peek --tagline --json`, then
  `report --json` is checked for each of `today`, `7d`, `30d`, `month` and `all`. `saved` and
  `spent` must equal the tagline's `dollarsSaved` and `totalSpent`, and the token split must equal
  both the store's tokens and the tagline's `totalTokens`. The `--json` schema keys are checked too.

To update the goldens, read the diff first, then run
`CHEAPER_UPDATE_GOLDEN=1 node --test test/report.test.js` from `cli/`.

## Known limits

- **No by-project view.** Adding one would need a privacy-safe project key in the event schema. That belongs to the event-store/emit lane, not this renderer.
- The day buckets use each call's own local day (`pday`). The day list is generated in the report time zone, so if the two zones differ near midnight a call can appear one day off on the chart. This is the same convention `cheaper reports --terminal` uses.
- Only the last 31 days are charted. Longer periods show a "showing the last N of M days" line.
- `cheaper reports --terminal` (the dashboard-parity ladder view) is unchanged.
