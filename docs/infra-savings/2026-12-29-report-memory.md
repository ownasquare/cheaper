# Report requests no longer load the event store side by side (2026-12-29)

## What happened

At about 12:58 PT on 2026-12-29 the gateway's engine passed 17 GB resident, stopped answering its
health check and was killed. `/metrics` and `/api/v1/reports/*` answered 503.

## Root cause

`reporting.unified_rows` reads the **whole** event store on every call, and six routes call it. The
work ran in the default thread pool, so calls overlapped and each held its own copy.

Observed in `~/.cheaper/gateway.log`: `/api/v1/reports/periods`, `breakdown` and `trend` all started
at 20:57:26.273Z (the dashboard's Reports tab asks for the three at once) and ended 503 after about
118 s; `/api/v1/logs` started at 20:57:39 and ended 503 after 105 s. The store was 911,000 rows
(637 MB).

Reproduced on synthetic events (100,000 rows, on an FMP Mac):

| overlapping calls | 1 | 3 | 6 |
|---|---|---|---|
| peak resident | 0.96 GB | 2.6 GB | 5.1 GB |

Memory grows in a straight line with the number of calls. An earlier reading of "one call stays
under 200 MB" was wrong. How it was taken is not known.

## What changed

| File | Change |
|---|---|
| `app/report_runner.py` (new) | Report work runs on one dedicated worker thread. Queued requests share one load; it is dropped when the queue is empty, and is reused for at most 60 s. At most 32 requests queue; more get `503 {"error":"reports_busy"}` with `Retry-After: 30`. |
| `app/app.py` | `/api/v1/logs`, `reports/periods`, `reports/breakdown`, `reports/trend`, `export` and `report.html` use it. |
| `app/store.py` | A segment is read line by line, not read, decoded and split whole. A `.gz` is inflated once to check it, then read. Rows share their key strings and repeated values. |
| `app/reporting.py` | The fold lets go of each raw row as it copies it. |

The report worker is separate from the default pool, so `/metrics` and health checks do not wait
behind reports.

## Behaviour to know

- Reports answer one after another. The three requests of the Reports tab now cost one load.
- A request that shared a load can miss calls recorded in the previous 60 s. A request with nothing
  queued ahead of it always loads afresh.
- A segment that fails with a read error part way is still labelled `unreadable`, but the rows read
  before the error are now kept.

## Limits that remain

- One load still holds every row in memory, so its size still grows with the store. Removing that
  needs the reports to be computed as the rows stream past, which is a separate piece of work.
- The CLI's own reader (`cli/src/peek/events.js`) is unchanged.

## Proof

`tests/test_report_runner.py`: overlapping requests to all six routes load once, the queue bound and
its 503, a cancelled request gives its place back, a segment read stays under a quarter of the file
size, rows share strings, and a bytes-per-row ceiling for the unified read. Results are below.

## Measured at full size

911,000 synthetic rows (the size of the real store), one run each on an FMP Mac. "Requests" are
overlapping ladder, trend and row-list computations over the unified read.

| | peak resident | time |
|---|---|---|
| before, 1 request | 8.6 GB | 42 s |
| after, 1 request | 2.1 GB | 34 s |
| after, 3 requests | 3.8 GB | 68 s |

Two requests side by side before the change would already be about 17 GB (inferred from the single
request and the linear growth above; not run). After the change, the extra memory of the third case
is what the row list builds for every matching call before it cuts a page.

## Test run

At `b3c60923`, on an FMP Mac through heavy-run: `test_report_runner.py`, `test_reporting.py`,
`test_store_parity.py`, `test_auth.py`, `test_no_account_in_gateway.py`, `test_test_isolation.py`,
`test_metrics.py` and `test_periods_tzdb.py`, 349 passed. The new tests against the sources from
before the change: 6 of 9 failed. The three that pass there exercise the new runner class alone.
The unified read peaked at 2,968 bytes a row before and 839 after.

Not run: the whole gateway suite, the Node suites, and the fixed build against the real store. The
installed engine under `~/.cheaper/gateway` keeps the old code until the app is updated.

## The health check (the symptom itself)

A real engine (uvicorn) over 911,000 synthetic rows, the four report and logs requests sent
together, `/healthz` probed every 200 ms. The keeper calls a probe over 1 s a failure and three in a
row unhealthy.

| | probes over 1 s | longest run over 1 s | slowest | all four answered in |
|---|---|---|---|---|
| before | 20 of 264 | 4 | 19.0 s | 244 s |
| after | 2 of 356 | 1 | 1.6 s | 116 s |

So the old code fails the keeper's test on its own, without the 17 GB machine pressure; the new one
did not on this run. That the slow probes come from the report threads competing for the
interpreter and from garbage collection over millions of objects is inferred, not measured.

## The same figures on real rows

The 12 MB October segment (a private copy, deleted after): peak memory per row 11,846 bytes before
and 2,427 after. Real rows are larger than the synthetic ones above, so read the gigabyte figures as
the shape of the change, not as the real store's exact size. The "one call under 200 MB" reading from
the first investigation does not fit any of these measurements and stays unexplained.

## Follow-up

A `503 reports_busy` (more than 32 reports queued) makes the dashboard's Reports tab print its "no
reporting API, restart the gateway" message, which is the wrong advice for that case.

Then ten more suites that reach the report routes or the store readers, 239 passed (at `d81ca25e`).

CI on `dev`: the run checked (`214712f7`, which contains these commits) failed one CLI test, `rule_ledger.test.js` (not a file this change touches; not baselined), so CI skipped the gateway pytest step. The gateway proof for this change is the heavy-run results above.
