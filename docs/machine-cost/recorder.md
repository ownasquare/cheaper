# The recorder

## The process sampler (spec 002, T010)

`cli/assets/gateway/app/proc_sample.py` reads one process's memory, CPU time and start time from the system, without
starting a program and without reading any process's arguments. FR-020 needs these figures once a minute; the recorder
(`resources.py`, T037) and the lab's instruments will call it. Contract: `specs/002-feature-evaluation/contracts/machine.md`,
"Recorder".

| Call | Result |
|---|---|
| `sample(pid)` | `{"memory_mb": float or None, "cpu_s": float or None}`; CPU is user plus system since the process started |
| `started(pid)` | start time in whole seconds since 1970, or None (what `ProcessRecord.started` holds) |
| `MEASURE` | what `memory_mb` is: `footprint`, `resident_less_shared` or `private_bytes` |

A figure that cannot be read is None, never 0. A process that has ended, another user's process and an impossible pid
give None.

| System | Source |
|---|---|
| macOS | `proc_pid_rusage` (physical footprint; CPU in mach units, converted) and `proc_pidinfo` (start time) |
| Linux | `/proc/<pid>/stat`, `statm`; `/proc/stat` for the boot time. `smaps_rollup` is not needed |
| Windows | `GetProcessMemoryInfo` (private bytes), `GetProcessTimes` |

The library is loaded on the first call, not at import.

### Tests, and what they do not cover

`cli/assets/gateway/tests/test_proc_sample.py`: 100 MB allocated by a child shows at least 90 MB more; one second of
work shows at least 0.8 s; the start time of a child is within 2 seconds; unreadable gives None; sampling starts no
program. The Linux reader also runs on made-up `/proc` files and the Windows reader on made-up system calls.

Not verified: a run on a real Linux computer (T010's "passes on Linux"), and anything on Windows: the `ctypes`
declarations of `_WindowsAPI` have never been executed.

### What else it affects

The recorder (below) imports it. The tests that read every file in `app/` now include it
(`test_ast_diff.py`, `test_const_prop.py`, `test_attribution_codec.py`, `test_test_isolation.py`,
`test_context_pack.py`).

## The recorder itself (spec 002, T037)

`cli/assets/gateway/app/resources.py`. It exists because FR-020 to FR-028 need measured figures of what Cheaper uses of
the computer, for the limits (back-off, T038) and for the view of resources beside money (T060). Contract:
`contracts/machine.md`, "Recorder"; fields: `data-model.md`, "ResourceSample, Hour and SessionDay" and "HookTiming";
tests: `cli/assets/gateway/tests/test_resources.py`.

**Nothing starts it yet.** T042 patches `app.py` to do that.

### Calls for the app

| Call | When |
|---|---|
| `resources.start(*, level_of=None, on_sample=None, interval=60.0)` | once, in the app's lifespan. `level_of` defaults to `backoff.level`; without that module the level is 0 |
| `resources.stop()` | once, at a clean stop |
| `resources.note_request()` | once for each request that goes to a provider, **inside its request scope**. Without this call the four figures "paused" and "kind of login" stay null; with calls on only some paths they do not add up to `requests` |
| `resources.note_level(event)` | when the level changes: `{"from", "to", "limit", "value", "by", "ts"}`, the events `backoff` returns. Written at once by the recorder's thread (from `on_sample`: before the round ends) |
| `resources.level_events(since_ms=0)` | after `start`, to give `backoff.restore` the recorded changes |

`on_sample` is not what `backoff.observe` takes (`{ts, values: {limit id: figure}, requests_10m, pressure}`): the
figures per limit are not made by the recorder. Whoever wires the back-off (T042 or a later task) has to build them.

None of them raises. A request only adds to counters: it never waits for the file. `on_sample(sample)` runs on the
recorder's thread once a minute: `{ts, requests, wait_s, wait_p95_ms, level, after_sleep, primary, roles: {role:
{memory_mb, cpu_s, cpu_delta_s}}}`.

### What it does

- **Each minute**: a row for the engine, the recorder and, when this engine is the one named in `run/runtime.json` (or
  no front door is alive), the front door and the helper. A helper is read only when its start time matches its
  process record.
- **Waiting and requests** come from `request_scope.waits()` as the difference since the last minute. The 95th
  percentile is null when no request came in the last 10 minutes.
- **Sleep**: after a gap of more than 3 minutes on either clock, that sample carries no CPU, request or waiting figure.
- **Each hour** (and at the first sample): the hooks' new runs, sessions by day and app, hourly rows, the size of each
  store, the age limits (48 hours raw; the rest up to 400 days, as many as fit in 5 MB) and the 5 MB cap. Making an hourly row again gives the same
  row, and an hour already partly trimmed is not made again.
- The `all` row adds the processes of each minute (not the recorder, which is a thread of the engine) and the hooks'
  CPU. A minute with an unreadable process has no total. `wait_p95_ms` of an hour is the 95th percentile of the
  minutes' figures, not of the single requests.
- **Once a day and at a clean stop**: `wal_checkpoint(TRUNCATE)` on every SQLite store of `stores.json`; only by the
  named engine.
- A fault is counted (`Recorder.errors`) and logged once per kind; the engine runs on.

### Beyond data-model.md

`sample` also has `pid`, `cpu_d` (CPU since the last sample) and the four per-minute counts, which hourly rows are made
from. The data model names no place for hook runs, times and buckets, so there is a table `hook_hour`; `hook_seen`
(last counters per hashed state file) keeps each hook run counted once; `meta` holds the start date and the last
checkpoint day. Session ids are never stored: state file names are hashed.

The hour row with role `hooks` holds their CPU and the peak memory of one hook.

### Open points and what is not verified

- **400 days and 5 MB, decided.** Six roles by the hour and about 85 stores by the day do not fit in 5 MB for 400 days.
  The 5 MB cap (FR-028) wins: history is kept up to 400 days, as many as fit in 5 MB. The oldest long-history rows go
  first, then raw samples.
- "The most hooks at once" is not computed: the hooks' counters do not say it.
- Hook text is kept in bytes, not tokens.
- No hook writes `HookTiming` (`hooks`, `route`, `started_day`) or `run/hooks.json` yet (T089 and later), so those
  tables stay empty until one does.
- CPU a process used before the recorder's first sight of it is not counted.
- `run/resources.json`, the sentence and the routes are T060.
- The test file has been compiled, not run, at the time of writing. A one-off script (made-up clock, 125 minutes, real
  sampling on macOS) finished without an error and used under 0.1 s of CPU. Linux and Windows: not run.
