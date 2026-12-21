# The `CONCURRENT MUTATORS` test asserts the guarantee, not machine speed

2026-12-21. File: `cli/test/store.test.js` (test only; `cli/src/peek/store.js` is unchanged).

## What changed

The test `CONCURRENT MUTATORS: a coverage write can never erase a tombstone` runs two real
processes, each making 40 back-to-back writes to `state.json`, one adding tombstones and one
adding coverage intervals. It used to require that every one of the 80 writes reported
success. It now requires what the store actually guarantees:

1. every write that reported success is on disk, and the coverage writer never erased a
   tombstone (`raw.tombstones.length >= tomb.ok`, `raw.coverage.length >= cov.ok`);
2. both writers landed at least one write, so the interleaving really happened;
3. unchanged: both processes exit 0, and the lock file is gone afterwards.

## Why

The board listed this test as failing on `dev` with the cause unverified, in the sessions that
ran it on this Mac. Reproduced here on 2026-12-20 at 19:49 PT, `origin/dev` at `a13bf19`,
`heavy-run --local`:

- `not ok 54 - CONCURRENT MUTATORS`, `a coverage write reported failure`, `37 !== 40`, in
  20.1 s. The tombstone assertion before it had passed (40 of 40).
- The same test on `fmp-2022-1`: 60 of 60 tests, this one in 1.1 s.

Cause, shown by intervention and not by reading the code. `store.js` gives a coverage write
`LOCK_WAIT_MS = 2000` of patience and `mutateState` answers `false` when the lock is not taken
in time; that is deliberate, so a Stop hook closing a chat is never held up. The lock is an
`O_EXCL` file polled every 12 ms with no queue, so a writer that releases and immediately
re-takes it can starve the other. Two tight loops on a loaded or slow disk therefore make some
2 s writes return `false`. On the idle remote machine, with only the repo's real store code, and
every `fsync` slowed by 30 ms to stand in for a loaded disk (run `20261220T195111-12602`):

| Scenario | coverage writes reported OK | tombstones erased | reported successes on disk |
|---|---|---|---|
| A: no delay | 40 of 40 | 0 | all |
| B: 30 ms per fsync, patience 2 s | 39 of 40 | 0 | all |
| C: 30 ms per fsync, patience 10 s (one constant changed in a copy) | 40 of 40 | 0 | all |

Raising only the patience removes the failure, and in none of the three was any data lost.
The old assertion therefore measured how fast the machine was, not whether the store keeps its
promise: it passed on an idle machine and failed on a loaded one.

## What it affects

- Only the test. Product behaviour is as designed and is not changed. In real use a tombstone
  is one `cheaper forget` call (a single `addTombstone`), not a loop, so the starvation is
  specific to this stress test. A Stop hook coverage write that loses the lock returns `false`
  and records no coverage interval for that delta; it never erases a tombstone.
- Lock fairness (a queue or a short back-off after release) would remove the starvation. It is a
  design change to a data-integrity path and nothing here needs it, so it is not made.

## Tests

Run through heavy-run on `fmp-2022-1` in two matrix runs (`20261220T195516-18253` and
`20261220T195645-19676`), the one test selected with `--test-name-pattern`, TAP reporter.
"slow disk" is the 30 ms per `fsync` emulation; "no lock" is a copy of the store whose
`acquireStateLock` returns without locking. Counts are summed over the two runs.

| Test | Store | Result |
|---|---|---|
| new | normal, idle | green, 4 of 4 |
| old | normal, slow disk | **red 2 of 6** (`a coverage write reported failure`, `39 !== 40`), green 4 of 6 |
| new | normal, slow disk | green, 6 of 6 |
| new | no lock | **red, 6 of 6**, for the intended reason, e.g. `19 tombstone(s) that reported success were erased by the interleaved coverage writer` |
| old | no lock | red, 4 of 4 |

So the new test stays green when writes are slow, still goes red when the lock is removed, and
the old test was flaky under the same slow disk. The whole edited file, all 60 tests, passes on
the same machine (`20261220T195818-23016`).

## Not verified

- Windows and Linux CI have not run the edited test.
- The old test's failure rate under a slow disk is 2 of 6 here, a small sample.
- The edited file was run once on this Mac, where the old test failed (`heavy-run --local`,
  19:58 PT, load 10, exit 0, `CONCURRENT MUTATORS` ok). One green run on the machine where the
  old test failed is not a failure rate; the slow-disk comparison above is the stronger evidence.
