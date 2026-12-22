# Reliability, storage and regression-gate fixes (2026-12-21)

Thread: reliability-gc (branch `claude/reliability-gc-2dc7cb`). Scope and gap ids come from the
readiness audit `gaps.md` (30 gaps, G01 to G30). Each section below says what changed, why,
what else it affects, the tests that prove it and what is still unverified. Evidence tags: **observed**
means I ran or read it at the commit named; **inferred** means not run.

Out of scope here and listed in the final report instead: owner decisions (signing and
notarisation, crash reporting, telemetry consent, hosted resources), the local learning model,
real model calls, spend, hosted deploys and `router.decide`.

## G23 - the gateway suite no longer reaches the real `~/.cheaper`

**What changed.** `cli/assets/gateway/tests/conftest.py` now redirects four more stores to the
scratch directory: `CHEAPER_CLUSTER_DB`, `CHEAPER_MEMORY_DB`, `CHEAPER_FEATURES_FILE` and
`CHEAPER_REWRITE_MEMO`. A new `tests/test_test_isolation.py` fails when a module builds a path under
the real home without being listed with its redirect.

**Why.** Observed at `bde2922`: `conftest.py` redirected five variables while ten modules build a
default path under `~/.cheaper`. A test that reaches the default `rewrite_memo`, `clusters.db` or
`memory.db` path can write the developer's real files (inferred from the code; I did not trace a
specific test). Another lane observed that a real `features.json` with a layer forced on makes
`test_layers_endpoint.py::test_the_body_shape_and_defaults` fail at `origin/dev`, and worked around it
by exporting `CHEAPER_FEATURES_FILE=/nonexistent` by hand.

**Affects.** Every gateway test run (the redirect is `setdefault`, so a caller that pins a variable
keeps its choice). No product code changed.

**Tests.** `tests/test_test_isolation.py`: three guards (every home-path module accounted for; every
listed variable points at scratch; every listed variable is read by its module).

## G01 - the event store is read and sealed in bounded pieces

**What changed.**
- `cli/src/peek/events.js::readSegment` streams a plain segment in chunks (4 MiB by default,
  `CHEAPER_SEGMENT_CHUNK_BYTES` overrides) and cuts it on the 0x0A byte; every line is decoded on its
  own. A gzip member is inflated into a Buffer and walked the same way. A line past 16 MiB is one `bad`
  line and is skipped. A read that fails part-way sets `unreadable` instead of returning a short month.
  The result object (`rows`, `bad`, `partialTail`, `futureSchema`, `bytes`, `unreadable`, `corrupt`) has the
  same meaning as before. `opts.gz` forces the gzip path for a file not named `.gz`.
- `cli/src/forget.js::sealTo` no longer joins the month into one string. `gzipChunks` cuts the rows into
  members of about 8 MiB (`CHEAPER_SEAL_CHUNK_BYTES` overrides) and appends them to the one file; the
  read-back before the unlink goes through `readSegment`. The syscall order the durability test pins
  (write, fsync file, rename, fsync directory, unlink) is unchanged.

**Why.** V8 refuses a string past 536,870,888 characters. The old reader decoded a whole file with
one `toString` outside any try block, and the old sealer built the whole month as one string, so a
segment past that size would fail in every report AND in `cheaper compact`, the tool that shrinks it
(inferred from the code and from the documented V8 cap; I did not build a 537 MB file). Observed on the
audited machine: the largest segment was 224 MB, 41.8% of the cap, with no sealed segments.

**Affects.** Every caller of `events.readAll` (savings, logs, reports, the tagline, import, forget) and
`compact`. Rows, counters and the sealed file format are unchanged for any input the old code could
read; concatenated gzip members inflate as one stream through `gunzipSync`.

**Tests.** `cli/test/segment_stream.test.js` (new): a decode cap stands in for the string ceiling (a
plain file and a `.gz` far past it read fully); chunk sizes 1 to 4 MiB give identical rows and counters
over a file with multi-byte characters, a CRLF row, a torn tail, two bad lines and a newer-schema row; an
over-long line costs one `bad` and the rows after it still read; a failing read is `unreadable`;
`gzipChunks` members inflate to the single-string text; `compact` seals a 120-row month with a cap on
each gzip call. The existing `compact.test.js`, `events.test.js` and `store.test.js` pin the unchanged
behaviour (corrupt seal, unreadable source, durability order, digest gate).

**Not verified.** A real segment past 512 MB (not built); peak heap of `compact` on a month of that size
(it still holds the month's rows in memory).
