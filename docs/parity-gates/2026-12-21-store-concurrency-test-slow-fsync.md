# `store.test.js` CONCURRENT MUTATORS: a test of integrity that was really a test of disk speed

Four board rows recorded this test as failing on a clean `dev` with "cause unverified" and no owner. Labels: **observed**
(a command was run and read), **unverified**.

## Cause (observed, with a control that changes one variable)

- **Symptom:** `cli/test/store.test.js` "CONCURRENT MUTATORS: a coverage write can never erase a tombstone" failed
  10 of 10 runs under heavy-run on clean `dev` (`88bfe42`). Every failure read "a tombstone write reported failure" or
  "a coverage write reported failure". **None ever read "a tombstone was erased"**, so no data was ever lost.
- **Mechanism:** the test asks two processes for 40 serialised locked writes each and demands that no write ever reports
  failure. `acquireStateLock` gives up after its patience (2 s for coverage, 10 s for tombstones) and the mutator then
  returns `false` by design. Under heavy-run `os.tmpdir()` is on an external volume: one locked write (an `fsync`ed
  read-modify-write) took a **median 341 ms there against 8 ms on the internal disk (43x)**. Eighty serialised writes then
  need about 27 s of lock time, and a writer that waits behind the other process's run starves past its patience.
  The lock is also unfair (a waiter polls every 12 ms; a releasing writer can retake it at once), which is why the failure
  hits whichever worker is unlucky.
- **Control:** same command, only `TMPDIR` changed. Internal disk: **6 of 6 pass**. heavy-run's external temp: **6 of 6
  fail** (earlier: 10 of 10). A green `dev` CI run (Linux, fast disk; run 50719694837) contains an `ok` line for the test.

## Fix (test only; `src/peek/store.js` is not touched)

- The worker script **retries** a write that reports failure, against a 120 s deadline, and returns `{ok, retries}`.
  The test asserts what it exists to assert: every write eventually lands, no tombstone is erased, no coverage interval is
  lost, the lock file does not leak. Lock *patience* is no longer the thing under test; a `false` under contention is the
  documented behaviour of `mutateState`.
- The number of interleaved writes now scales with this machine's measured locked-write latency (`N` = 40 at 8 ms, 10 at
  340 ms, never below 10) so contention is still real but the test stays short on a slow volume.

## Proof the test can still fail for the real defect

- **Mutant:** `acquireStateLock` returns at once (no lock at all). The new test is **red 3 of 3**, for the integrity reasons:
  "21 tombstone(s) were erased by the interleaved coverage writer" and "no coverage interval was lost either". File restored
  byte-identical to `HEAD`.
- **Result:** under heavy-run's external temp the test passes 6 of 6 (7-17 s); on the internal disk 6 of 6 (about 1 s). The
  whole `store.test.js`: 60 of 60 (it was 59 of 60).

## What this does not claim

- That the lock is fair, or that a real `cheaper forget` cannot be starved: it waits 10 s per attempt and the unfairness
  is real. In practice the Stop hook writes coverage rarely, so nothing hammers the lock; this change does not alter the
  product's behaviour. A fair (queued) lock would be a separate, product-level decision.
- Anything about Windows or a network home directory, which are slower still. Not run.
