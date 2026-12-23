# Process records and the reaper

## What it is

`cli/src/processes.js` keeps one file per process Cheaper starts, `run/processes/<pid>.json` in the Cheaper folder,
and ends the ones nobody is left to end (spec 002, `contracts/machine.md` "Registries", `data-model.md`
"ProcessRecord").

- `record(role, child)` writes the record. Roles: `front-door`, `engine`, `shadow`, `seal`. `shadow` and `seal` may
  live 3,600 seconds.
- `list()` gives every record with its state: `alive`, `gone`, `reused`, `unknown` or `broken`.
- `reap()` ends each process whose recorded parent is gone or whose time is up.
- `room()` is false while more processes than `proc_count.warn` are alive; then no helper and no sealing process is
  to be started.

The gateway writes the record of its own helper in the same form.

## Why

Cheaper starts processes, and one whose parent has died would stay for good. A record of each is the only thing that
makes it safe to end it.

## Safety rules

- Identity is pid plus the start time the system reports, with 2 seconds allowed. It is checked before SIGTERM and
  again before SIGKILL, 5 seconds later.
- A pid that now belongs to something else: the record is removed and nothing is signalled.
- A start time that cannot be read, now or when the record was made: nothing is signalled, and the record stays.
- No record: the process is never touched. A broken record is removed and nothing is signalled.
- pid 1, and the process running the reaper, are never signalled.
- A `front-door` record has no parent rule, because the command that starts the front door is meant to exit and
  leave it running. This is a reading of the contract, which names no parent for it.

## How the start time is read

No other program's arguments are ever read.

| System | Source |
|---|---|
| macOS | `/bin/ps -o lstart= -p <pid>` with `TZ=UTC` and `LC_ALL=C`: it prints a date and nothing else |
| Linux | `/proc/<pid>/stat` field 22 and `btime` in `/proc/stat`, at 100 ticks a second |
| Windows | `(Get-Process -Id <pid>).StartTime` |

## Tests and effect

`cli/test/processes.test.js`. It reads `limits.json` through `cli/src/limits.js`. Nothing calls it yet: the front
door and the gateway are later tasks. The Linux and Windows paths are tested with made-up system text only; they have
not been run on those systems. The cases that signal real processes are skipped on Windows.
