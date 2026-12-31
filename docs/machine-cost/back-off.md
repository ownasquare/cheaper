# Back-off: how Cheaper does less when the machine suffers

## What it is

`cli/assets/gateway/app/backoff.py` holds one level for the engine (spec 002 T038, `contracts/machine.md` "Limits"
and "Back-off", FR-023 to FR-026).

| Level | Effect |
|---|---|
| 0 | Normal |
| 1 | No shadow or observe-only work, no extra model call |
| 2 | Also no edits for new conversations |
| 3 | Everything goes straight through |

This module decides the level. Acting on it belongs to its readers (`conversation_plan` calls `backoff.level()`
today; `layer_kit`, `shadow_worker`, the health answer and the front door come with their own tasks).

## Why

Each extra step costs more: level 3 breaks every edited conversation once. So going up is quick, coming back is
slow, and each limit has a highest level it can cause.

## Interface

- `step(sample, level, history) -> (level, event or None)`: pure. A sample is one minute:
  `{"ts", "values": {limit id: figure or None}, "requests_10m", "pressure"}`.
- The engine: `restore(rows, now_ms)` at start with the rows of the `level` table; `observe(sample)` once a minute;
  `hold(0..3 or "auto", now_ms)` for the user; `level()`, `recycle()`, `held()`; `memory_pressure()`.
- The module writes no file. The caller stores each event in the `level` table, the ones with `from == to`
  included: they are how a hold and an engine replacement are remembered across a restart.

## Rules

The contract's, plus these choices where it does not say:

- Only `wait_p95_ms`, `cpu_idle_pct` and `cpu_busy_pct` go up on one minute over "hard", as the table's "Over hard"
  column says. Disk, process and hook limits take two bad minutes.
- Memory over "hard" does not count toward "two bad minutes": it follows its own column (replace after three
  samples, then one level up).
- A warning figure alone never goes above level 2. Level 3 needs a hard limit or the user (FR-023). CPU over "hard"
  for three minutes reaches 3.
- The restart limit counts from the hard figure itself (5), which is when the front door holds the engine
  (`front-door.md`). Level 3 then stays for an hour.
- A sleep gap (over 3 minutes) or a clock going back breaks every "in a row".
- Unknown `requests_10m` means waiting is not judged.
- `auto` after a hold goes back to the level from before the hold, and the samples take over from there.
- While a level is held, samples change no level. An engine that grows is still replaced.
- `need_min`, the doubled good time, is not a column of the `level` table. A restart brings it back to 10 minutes.

## A gap in the contract, decided

A minute is bad when any limit that may act is over "warn" (FR-024). Read literally, a limit that could never have
caused the present level would still keep it: disk over its warning figure after the restart hour would leave level 3
in place. Decided: a bad minute keeps the present level only if a limit it is bad by could have caused it (that
limit's highest level is the present level or above). Otherwise the minute counts as good for coming down, under the
usual good-time rules, one level at a time. Going up is unchanged. Tests:
`test_a_limit_that_could_not_have_caused_the_level_does_not_keep_it` and
`test_one_limit_that_could_have_caused_the_level_keeps_it`.

## What it affects

`conversation_plan._level()` now finds this module; it returns 0 until something calls `observe` or `hold`, so
behaviour is unchanged until the recorder and the app patch (T037, T042) are in.

## Tests

`cli/assets/gateway/tests/test_backoff.py`. Their run at `f6915b92` (remote, 2026-12-31) passed: 167 tests, 0 failed; that
was before the two tests of the decided gap, which run on CI.
