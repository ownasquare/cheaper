# The runtime state file

## What it is

`run/runtime.json` in the Cheaper folder says what the front door is doing now (spec 002, `data-model.md`
"RuntimeState"). `cli/src/runtime_state.js` writes and reads it: `write(state, {dir, now})` and
`read({dir, now})`.

## Why

The command line tool and the hooks need the port, the engine's state and the level without asking a process that
may be stuck or gone. A file that is always whole and has an age answers that.

## Rules

- Temp file and rename, mode 0600. A reader sees the old file or the new one, never half of one.
- Only the fields of the data model are written. No header value, body text or session id can get in.
- Every address loses its query, fragment and login. A provider name that is not a plain label is left out.
- `last_error` is a code such as `ECONNREFUSED` or `python_missing`. Anything else is stored as `error`.
- The level is 3 whenever the engine is not `up`.
- `write` returns false instead of throwing.

`read` answers with one of:

| status | meaning |
|---|---|
| `missing` | no file |
| `broken` | unreadable, not JSON, another version, or not this shape |
| `stale` | `updated_at` is more than 30 seconds from now: the front door is not running. The last state is given |
| `ok` | current |

## What the writer of the file must still do

The front door (a later task) decides when to write: on every change of state, for counts at most every 10 seconds,
and at least every 20 seconds as a sign of life.

## Tests and effect

`cli/test/runtime_state.test.js`. Nothing else in the repository reads the file yet.
