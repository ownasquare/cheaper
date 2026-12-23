# Limits: one file, two readers

## What it is

`cli/assets/gateway/app/limits.json` is the one list of Cheaper's limits (spec 002, `contracts/machine.md` "Limits",
and `data-model.md` "Limit"). `cli/src/limits.js` reads it for the command line tool and hooks;
`cli/assets/gateway/app/limits.py` reads it for the gateway.

It holds the 14 product limits of the spec's limit table and the 7 feature limits (`f_*`, `light_*`). A feature
limit has one figure, "at most", so it is stored as `hard` with `warn` null and `max_level` 0.

## Why

A recorder, a back-off controller, the command line and the scorecard all judge against the same figures. One file
keeps them from drifting. A figure that nobody has measured must not slow or change anything, so it is `proposed`.

## Rules the readers follow

- `acts(limit)` is true for every status except `proposed`. A missing limit does not act.
- `calibrated` needs both `measured.one_chat` and `measured.full_load`, or it is read as `proposed` (FR-069).
- Nothing throws. A missing, unreadable or invalid file gives no limits and names the error.
- One doubtful limit (unknown or missing status, a figure that is not a finite number, `warn` above `hard`, or no
  figure at all) is read as `proposed`. A `max_level` outside 0 to 3 is read as 0.

## Changing a figure

A figure moves from `proposed` to `calibrated` only in a commit that also adds the measurement to
`docs/machine-cost/` and names the kind of machine. It is never looser than the figure in the spec without the
owner's word. The tests pin every figure, so a change shows in review.

## Tests

`cli/test/limits.test.js` and `cli/assets/gateway/tests/test_limits.py`. Both read the broken files from
`cli/assets/gateway/tests/fixtures/limits_broken.json`.

## What it affects

Nothing reads it yet except `cli/src/processes.js` (`proc_count`). The hooks keep today's limits when the file is
not there.
