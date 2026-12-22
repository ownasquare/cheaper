# Contract: limits, recorder, back-off, stores and processes

Covers FR-019 to FR-035 and FR-048 to FR-056. Entities: `Limit`, `ResourceSample`, `Hour`, `Store`, `ProcessRecord`, `HookTiming`.

**What** is named above; **where** is the file named in each part; **how** is this file; the **acceptance criteria** are under "Must be tested".
**Who**, **when**, **why**, **current state**, the wording of the **requirements** and the **definition of done**: [spec.md](../spec.md).

## Limits

`limits.py` and `cli/src/limits.js` read the same `limits.json`. `acts(limit)` is true for every status except `proposed`. Tests give both
readers the same broken files: a missing file or an unknown status means "warn only", never a crash. The hooks read the file from the installed
gateway folder; without it they keep today's limits.

A figure moves from `proposed` to `calibrated` only in a commit that also adds the measurement to `docs/machine-cost/` and names the
kind of machine. The rule for choosing it: at least twice the 95th percentile measured with the default profile on the slowest machine measured,
and never looser than the figure in the spec without the owner's word.

What each limit leads to, once it acts:

| Limit | Over `warn` | Over `hard` |
|---|---|---|
| `wait_p95_ms`, `cpu_idle_pct`, `cpu_busy_pct` | The minute is bad | One level up at once |
| `wait_one_ms` | | The request leaves unchanged |
| `mem_total_mb`, `mem_growth_mb_per_1k` | Shown | Three samples in a row: the engine is replaced (`machine.recycle`) |
| `disk_work_mb` | Housekeeping runs now | Shown, with the largest store named |
| `disk_temp_growth_mb_per_1k` | Shown | Shown, with the store named |
| `proc_count` | No new helper or sealing process starts | The reaper runs now |
| `proc_orphans` | | The reaper runs now |
| `hook_p95_ms` | Shown | The hooks leave out the savings line for 24 hours. The address check and the routing text stay |
| `hook_one_ms` | | The hook ends its child process and gives up its optional work |
| `engine_restarts_10m` | Shown | `held` for an hour (`front-door.md`) |
| `wait_s_per_usd` | Shown | Decides only the sentence (FR-033) |

A limit that is `proposed` is shown in all these cases and does nothing else.

## Recorder (`resources.py`)

- Every 60 seconds while the engine runs: engine, front door and helper memory and CPU, requests, waiting (`request_scope.waits()`), level.
- `proc_sample.sample(pid)` reads memory and CPU, and `proc_sample.started(pid)` the start time, without starting a program: `proc_pid_rusage`
  (macOS), `/proc/<pid>` (Linux), `GetProcessMemoryInfo` and `GetProcessTimes` (Windows). An unreadable figure is null, never 0. On Linux it
  opens only `stat`, `statm` and `smaps_rollup`.
- Once an hour: size and file count of each store. Hook timings are added up from the hooks' state files, whose
  folder is in `run/hooks.json` (`HookTiming`).
- Hourly rows are made from samples; raw samples older than 48 hours are removed in the same step.
- Once a day and at a clean stop: `wal_checkpoint(TRUNCATE)` on each SQLite store on the list. Node cannot open SQLite files here, so this
  belongs to the engine.
- A gap between samples of more than 3 minutes counts as sleep. It is left out of every rate.
- A clock that goes back never makes a negative duration: durations use the monotonic clock.
- While two engines run during a replacement, only the one named in `run/runtime.json` samples the front door and the helper and does the hourly
  and daily work.
- Its own cost is one of its rows. Limits: 0.5% of one core, 5 MB.
- It measures the way in. The way back is measured in the lab only: `soak.py` compares the time to the first byte and to the end with a direct run.

## Back-off (`backoff.py`)

`step(sample, level, history) -> (level, event or None)` is a pure function. `level()` gives the present level to `layer_kit`,
`conversation_plan`, `shadow_worker` and the health answer.

| Level | Effect |
|---|---|
| 0 | Normal |
| 1 | Shadow and observe-only features are off, and the helper ends. The optional triage mode (`ROUTER_MODE=triage`) makes no extra model call |
| 2 | Also: new conversations get no byte-changing features. Existing conversations keep their edits |
| 3 | The front door sends everything straight through. The engine stays up for the dashboard |

- Two bad minutes in a row: one level up. One over `hard`: one level up at once. Ten good minutes in a row: one level down. Up again within ten
  minutes of coming down: the good time needed doubles, up to two hours. It goes back to ten minutes after a day without a change.
- Fewer than 10 requests in the last 10 minutes: waiting is not judged, and the minute is good. Without this, level 3 could never end, because
  no request passes through the engine there.
- Memory pressure reported by the system: at least level 1 while it lasts. macOS `kern.memorystatus_vm_pressure_level` of 2 or more;
  Linux `/proc/pressure/memory` `some avg10` over 10; Windows less than 10% free. Unreadable: ignored and shown as such.
- The user can hold a level: `cheaper resources --level 0|1|2|3|auto`. It lasts until the user changes it, across restarts, and the view says so. It
  does not lift the 1,000 ms deadline. Level 3 is the way to stop every edit at once, in running conversations too; the screen says that
  each edited conversation may then have one request refused and repeated (spec, "Edge Cases").
- A new engine starts at the last recorded level if that is under 10 minutes old, or at the level the user holds.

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
   "processes": {"count": null, "orphans": null},
   "hooks": {"runs": null, "p95_ms": null}},
 "money": {"proven": null, "billed": null, "estimated": null},
 "ratios": {"wait_s_per_usd": null, "cpu_s_per_usd": null, "basis": null},
 "limits": [{"id": "wait_p95_ms", "value": null, "warn": 100, "hard": 200, "status": "policy", "state": "no_data"}],
 "level": {"now": 0, "since": 0, "held_by_user": false, "history": []},
 "conversations": {"active": 0, "late": 0, "broken": {}, "refused": 0},
 "route": {"connected": null, "mode": null, "sessions": null, "through_cheaper": null}}
```

Each money entry is `{usd, tokens, calls}`. `PUT /api/v1/resources/level` with `{"level": 0-3 or "auto"}`, token and `x-cheaper-admin: 1`.

The sentence is chosen by `sentence(data) -> {id, rule, text, because}`, a pure function in `resources.py`, by the six rules of FR-033.

**The last answer on disk**: once a minute the engine writes the answers for today, 7 days and 30 days to `run/resources.json`, by temp file and
rename. The command reads it when the engine is stopped, because the command line tool cannot open SQLite files.

**From the website**: `admin_cors.py` lets a page the user listed reach only the two features routes. `GET /api/v1/resources` is added to that
list, for reading only and with the token. The level route is not.

## Command

`cheaper resources [--period today|7d|30d] [--level ...] [--json]`: the sentence first, then two columns, then limits that are over. With the
engine stopped it reads `run/runtime.json` and `run/resources.json` and says when they were written. It never starts the engine.

## Housekeeping (lane E)

- Started by the front door, so it runs under every way of starting. First pass 2 minutes after start, then hourly; sealing once a day.
- Waits while the level is 1 or higher, at most 24 hours. Low priority. The sealing process gets `--max-old-space-size=512`.
- For each store with `clean: maintenance`, applies `Store.limit`. It touches only plain files with `temporary: true`; sealing is the one job that
  works on `history`, and it removes a source only after call count, token totals and row identities agree.
- Stores with `clean: self` keep their own limit in the module that writes them. All SQLite stores are of this kind.
- Writes `maintenance.json`: last run, what was removed, how much, errors.

## Registries

- **Stores**: `stores.js` gives `list()`, `sizes()`, `prune(id, now)`. The gateway has a small reader in `resources.py`.
- **The unlisted-file test**: run the sandbox gateway, the hooks, connect, a seal and a profile change with every root moved to a temporary
  folder. List all files. Each must match one `Store.path`. A planted extra file must make it fail.
- **Processes**: `record(role, child)`, `reap()`, `list()`, `room()` in `processes.js`. Identity is pid plus start time. The start time comes
  from `/proc/<pid>/stat` on Linux, `ps -o lstart= -p <pid>` with `TZ=UTC` and `LC_ALL=C` on macOS, and `(Get-Process -Id <pid>).StartTime` on
  Windows. That is the one use of `ps` in new code: it prints a date and nothing else. Arguments are never read. The engine writes the record of
  its helper itself, in the same form.
- `room()` is false while more records than `proc_count.warn` are alive. Then no helper and no sealing process is started. The engine counts the
  record files for its helper.
- `reap()` runs in the front door's process when it starts and every 30 seconds. For a record whose parent is gone or whose `max_life_s` has
  passed: identity check, SIGTERM, 5 seconds, SIGKILL. A record whose pid now belongs to something else is deleted and nothing is signalled.
- `doctor` lists both registries with limit, size, age and state.

## Must be tested

The controller with made-up samples: each limit, both directions, no flapping around a limit, a cause that comes back each time, sleep gap,
pressure, hold by the user across a restart, level 3 without traffic comes down, `proposed` never acts. The sampler: 100 MB allocated shows at
least 90 MB more; one second of work shows at least 0.8 seconds of CPU. The sentence: one case per rule and one where two rules match. Missing
data gives null everywhere, never 0. The reaper: right process ended, reused pid untouched, foreign process untouched. The website reads the
figures and cannot change the level.
