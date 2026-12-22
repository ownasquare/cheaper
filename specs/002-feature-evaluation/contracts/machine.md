# Contract: limits, recorder, back-off, stores and processes

Covers FR-019 to FR-035 and FR-048 to FR-056. Entities: `Limit`, `ResourceSample`, `Hour`, `Store`, `ProcessRecord`, `HookTiming`.

## Limits

`limits.py` and `cli/src/limits.js` read the same `limits.json`. `acts(limit)` is true for every status except `proposed`. Tests give both
readers the same broken files: a missing file or an unknown status means "warn only", never a crash.

A figure moves from `proposed` to `calibrated` only in a commit that also adds the measurement to `docs/machine-cost/` and names the
machine. The rule for choosing it: at least twice the 95th percentile measured with the default profile on the slowest machine measured,
and never looser than the figure in the spec without the owner's word.

## Recorder (`resources.py`)

- Every 60 seconds while the engine runs: engine, front door and helper memory and CPU, requests, waiting (`request_scope.waits()`), level.
- `proc_sample.sample(pid)` reads memory and CPU without starting a program: `proc_pid_rusage` (macOS), `/proc/<pid>` (Linux),
  `GetProcessMemoryInfo` and `GetProcessTimes` (Windows). An unreadable figure is null, never 0. On Linux it opens only `stat`,
  `statm` and `smaps_rollup`.
- Once an hour: size and file count of each store. Hook timings are added up from the hooks' state files; the supervisor passes their
  folder to the engine.
- Hourly rows are made from samples; raw samples older than 48 hours are removed in the same step.
- A gap between samples of more than 3 minutes counts as sleep. It is left out of every rate.
- A clock that goes back never makes a negative duration: durations use the monotonic clock.
- Its own cost is one of its rows. Limits: 0.5% of one core, 5 MB.

## Back-off (`backoff.py`)

`step(sample, level, history) -> (level, event or None)` is a pure function. `level()` gives the present level to `layer_kit`,
`conversation_plan`, `shadow_worker` and the health answer.

| Level | Effect |
|---|---|
| 0 | Normal |
| 1 | Shadow and observe-only features are off. The helper ends |
| 2 | Also: new conversations get no byte-changing features. Existing ones keep theirs |
| 3 | The front door sends everything straight through. The engine stays up for the dashboard |

- Counted for levels: `wait_p95_ms`, `cpu_idle_pct`, `cpu_busy_pct`, `hook_p95_ms`, when they act.
- A minute is *bad* when one of them is over `warn`. Two bad minutes in a row: one level up. One over `hard`: one level up at once.
  Ten good minutes in a row: one level down.
- Memory pressure reported by the system: at least level 1 while it lasts. macOS `kern.memorystatus_vm_pressure_level` of 2 or more;
  Linux `/proc/pressure/memory` `some avg10` over 10; Windows less than 10% free. Unreadable: ignored and shown as such.
- `mem_total_mb` or `mem_growth_mb_per_1k` over `hard` for three samples: `machine.recycle` in the health answer, not a level.
- `disk_work_mb` over `warn`: housekeeping runs now. Still over: a warning.
- `proc_orphans`: the reaper runs now.
- The user can hold a level: `cheaper resources --level 0|1|2|3|auto`. It lasts until changed or until the engine restarts. It does not
  lift the 1,000 ms deadline.

## API

`GET /api/v1/resources?period=now|today|7d|30d`, token as for the other routes:

```json
{"v": 1,
 "period": {"id": "today", "from": 0, "to": 0, "covered_share": 0.0},
 "sentence": {"id": "not_enough", "rule": 2, "text": "Not enough data yet", "because": "41 of 300 requests"},
 "machine": {"requests": 0, "wait": {"total_s": null, "p95_ms": null},
   "memory": {"now_mb": null, "p95_mb": null, "measure": "footprint", "by_role": {}},
   "cpu": {"seconds": null, "idle_pct": null, "busy_pct": null, "by_role": {}},
   "disk": {"working_mb": null, "history_mb": null, "by_store": []},
   "processes": {"count": null, "orphans": null}},
 "money": {"proven": null, "billed": null, "estimated": null},
 "ratios": {"wait_s_per_usd": null, "cpu_s_per_usd": null, "basis": null},
 "limits": [{"id": "wait_p95_ms", "value": null, "warn": 100, "hard": 200, "status": "policy", "state": "no_data"}],
 "level": {"now": 0, "since": 0, "held_by_user": false, "history": []}}
```

Each money entry is `{usd, tokens, calls}`. `PUT /api/v1/resources/level` with `{"level": 0-3 or "auto"}`, token and `x-cheaper-admin: 1`.

The sentence is chosen by `sentence(data) -> {id, rule, text, because}`, a pure function in `resources.py`, by the six rules of FR-033.

## Command

`cheaper resources [--period today|7d|30d] [--level ...] [--json]`: the sentence first, then two columns, then limits that are over. With the
engine stopped it reads `runtime.json` and the last hourly rows and says when they were taken. It never starts the engine.

## Housekeeping (lane E)

- Started by the front door, so it runs under every way of starting. First pass 2 minutes after start, then hourly; sealing once a day.
- Waits while the level is 1 or higher, at most 24 hours. Low priority. The sealing process gets `--max-old-space-size=512`.
- For each store with `clean: maintenance`, applies `Store.limit`. It touches only stores with `temporary: true`; sealing is the one job that
  works on `history`, and it removes a source only after call count, token totals and row identities agree.
- SQLite stores: `wal_checkpoint(TRUNCATE)` once a day and at a clean stop.
- Writes `maintenance.json`: last run, what was removed, how much, errors.

## Registries

- **Stores**: `stores.js` gives `list()`, `sizes()`, `prune(id, now)`. The gateway has a small reader in `resources.py`.
- **The unlisted-file test**: run the sandbox gateway, the hooks, connect, a seal and a profile change with every root moved to a temporary
  folder. List all files. Each must match one `Store.path`. A planted extra file must make it fail.
- **Processes**: `record(role, child)`, `reap()`, `list()` in `processes.js`. Identity is pid plus start time. The start time comes from
  `/proc/<pid>/stat` on Linux, `ps -o lstart= -p <pid>` on macOS, and the process API or `tasklist` on Windows. Arguments are never read.
- `reap()` runs in the front door's process when it starts and every minute. For a record whose parent is gone or whose `max_life_s` has passed: identity check,
  SIGTERM, 5 seconds, SIGKILL. A record whose pid now belongs to something else is deleted and nothing is signalled.
- `doctor` lists both registries with limit, size, age and state.

## Must be tested

The controller with made-up samples: each limit, both directions, no flapping around a limit, sleep gap, pressure, hold by the user,
`proposed` never acts. The sampler: 100 MB allocated shows at least 90 MB more; one second of work shows at least 0.8 seconds of CPU.
The sentence: one case per rule and one where two rules match. Missing data gives null everywhere, never 0. The reaper: right process
ended, reused pid untouched, foreign process untouched.
