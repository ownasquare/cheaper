# Data model

The one place for field names, types and limits. Contracts say how things behave; tasks cite this file as `Entity.field`.
Every file is JSON with `"v": 1`, written by temp file and rename, mode 0600, unless stated. Times are milliseconds since 1970.
No entity may hold prompt text, file content, a credential, a header value or a full session id.

**What** and **how**: this file. **Where**: the path under each entity. **Acceptance criteria**: the rule beside each field, tested by the task that
cites it. **Who**, **when**, **why**, **current state**, **requirements** and **definition of done**: [spec.md](spec.md).

## Connection

File `connect.json` in the Cheaper folder. Written by `connect.js` and `link.js`.

| Field | Type | Rule |
|---|---|---|
| `claude.enabled` | bool | What the user wants. Only `connect`, `disconnect` and `uninstall` change it |
| `claude.wired` | bool | Whether the settings file holds Cheaper's address now |
| `claude.mode` | `observe` or `save` | `observe` at first connection |
| `claude.previous` | `{present: bool, value: string or null}` | The value before the first change. Only the provider's own address or an old Cheaper address can be here, because anything else is refused |
| `claude.settings_file` | string | Path used |
| `claude.changed_at` | time | |
| `claude.last_undo` | `{at, why}` or null | `why`: `user`, `stop`, `uninstall`, `front_door_dead`, `provider_unreachable` |
| `claude.start_tried_at` | time or null | Last time a hook tried to start the gateway. Not again within 10 minutes |

State: not connected → connected (`enabled`, `wired`) → undone by a fault or a stop (`enabled`, not `wired`) → connected again; or →
turned off (not `enabled`, not `wired`). Nothing goes from turned off to connected except `connect`.

## RuntimeState

File `run/runtime.json`. Written by the front door on every change of state, for counts at most every 10 seconds, and at least every 20 seconds as
a sign of life.

| Field | Type | Rule |
|---|---|---|
| `updated_at` | time | Older than 30 s means the front door is not running |
| `front_door` | `{pid, port, started_at, build}` | |
| `engine.state` | `stopped`, `starting`, `up`, `unhealthy`, `held` | |
| `engine` (rest) | `{pid, port, code_sha, restarts_10m, last_exit: {code, signal, at} or null}` | |
| `engine_old` | `{pid, port, since}` or null | An engine that has been replaced and is finishing its last answers |
| `level` | 0 to 3 | Copied from the engine's health answer; 3 when the engine is not `up` |
| `counts` | `{requests, straight, taken_back, unprotected, provider_unreachable}` | Since the front door started |
| `upstreams` | `{anthropic: url, openai: url, providers: {name: url}}` | Copied from the engine's last health answer |
| `provider_ok` | bool | False after three failed connections to a provider in a row, true again after one that works |
| `last_error` | string or null | A code such as `ECONNREFUSED` or `python_missing`, never a message with an address query |

## ProcessRecord

One file per process: `run/processes/<pid>.json`. Written by whoever starts the process: the front door for its engines and for sealing, the engine
for its helper.

| Field | Type | Rule |
|---|---|---|
| `pid`, `started` | number | `started` is the system's start time for that pid, in whole seconds since 1970. Both must match before a signal is sent; 2 seconds of difference are allowed |
| `role` | `front-door`, `engine`, `shadow`, `seal` | |
| `parent` | pid | |
| `max_life_s` | number or null | `shadow` 3,600; `seal` 3,600; others null |

## Limit

File `cli/assets/gateway/app/limits.json`, shipped, read by both languages.

| Field | Type | Rule |
|---|---|---|
| `id` | string | See below |
| `warn`, `hard` | number or null | `warn <= hard` |
| `unit`, `window` | string | |
| `source` | string | Where the figure comes from |
| `status` | `owner`, `policy`, `design`, `calibrated`, `proposed` | Only `proposed` does not act |

Product limits: `wait_p95_ms`, `wait_one_ms`, `wait_s_per_usd`, `mem_total_mb`, `mem_growth_mb_per_1k`, `cpu_idle_pct`, `cpu_busy_pct`,
`disk_work_mb`, `disk_temp_growth_mb_per_1k`, `proc_count`, `proc_orphans`, `hook_p95_ms`, `hook_one_ms`, `engine_restarts_10m`. Values and
status: the limit table in spec.md.

Feature limits: `f_wait_p95_ms` 100 (`policy`); `f_cpu_ms` 20, `f_mem_kept_mb` 10, `f_mem_growth_mb_per_1k` 0.5, `light_wait_ms` 20,
`light_cpu_ms` 5, `light_mem_mb` 1 (all `proposed`).

## Store

File `cli/assets/gateway/app/stores.json`, shipped, read by both languages.

| Field | Type | Rule |
|---|---|---|
| `id`, `path` | string | `path` is relative to a named root: `cheaper`, `hook_state` or `claude_config`. A trailing `*` is a pattern |
| `env` | string or null | The variable that moves it in tests, for example `CHEAPER_DB` |
| `owner`, `purpose` | string | The module that writes it |
| `counts_as` | `working`, `history`, `program`, `settings` | Only `working` counts toward `disk_work_mb` |
| `temporary` | bool | Only temporary stores may be pruned without asking |
| `limit` | `{age_days, bytes, rows, files}`, each number or null | At least one is set when `temporary` |
| `clean` | `maintenance`, `self`, `none` | `none` only for `program` and `settings` |
| `uninstall` | `remove` or `keep` | |

## ConversationPlan

SQLite file `plans.db`. At most 20,000 rows and 7 days since last use.

| Field | Type | Rule |
|---|---|---|
| `key` | 32 hex | Hash of session, agent and the first message's digest, `cache_control` left out. Without a session: of the system text and first message |
| `features` | map of feature id to 8 hex | The digest of the module file when the plan was made. Empty means "never edit" |
| `answers` | number or null | Messages with role `assistant` in the last request that left for this conversation. Null until one has left. It shows when turns were missed |
| `updated` | bool | A planned feature's module has changed since. The feature stays in use |
| `mode` | `observe` or `save` | Fixed with the plan |
| `origin` | `first_request` or `late` | `late` always has empty `features` |
| `created_at`, `last_seen` | time | |
| `broken` | null, `straight`, `deadline`, `refused` | Once set, no more edits for this conversation |

## EditZone

File `cli/assets/gateway/app/edit_zones.json`, made by the lab.

`{feature: {"zones": [...], "stateful": bool, "module_sha": "8 hex", "run": "id"}}`. Zones: `system`, `tools`, `history` (any message but the
newest), `newest`, `params`, `cache_marks`. A feature is **byte-changing** when it has any zone other than `params` and `cache_marks`, when it
is missing from the file, or when `module_sha` no longer matches. `stateful` means that its output for a request depends on requests it saw
before; the lab finds this by giving it the same request with and without the earlier ones.

## ResourceSample and Hour

SQLite file `resources.db`, at most 5 MB.

`sample`: `ts`, `role`, `memory_mb`, `cpu_s` (since the process started), `requests`, `wait_p95_ms`, `wait_s`, `level`. Kept 48 hours.
`hour`: `hour`, `role`, `memory_p50_mb`, `memory_p95_mb`, `cpu_s`, `requests`, `wait_s`, `wait_p95_ms`, `samples`. Kept 400 days.
`disk`: `day`, `store`, `bytes`, `files`. Kept 400 days.
`level`: `ts`, `from`, `to`, `limit`, `value`, `by` (`auto`, `user`, `system_pressure`). Kept 400 days.

`memory_mb` is the physical footprint on macOS, resident memory less shared pages on Linux, private bytes on Windows. The API says which.

File `run/resources.json`: `{v, written_at, periods: {today, 7d, 30d}}`, each period in the shape of the API's answer (`contracts/machine.md`).
Written by the engine once a minute. The command line tool reads it when the engine is stopped.

## HookTiming

Added to the state file each hook already writes: `hooks: {<event>: {n, ms_total, ms_max, ms_buckets, cpu_ms_total, mem_max_mb}}`, and per
session `route: {through: "cheaper", "provider", "other" or "unknown", app: string or null}`. Never the address itself.

The hooks' folder is known only inside a hook process (`CLAUDE_PLUGIN_DATA`). So the session-start hook writes its path to `run/hooks.json` in the
Cheaper folder (`{v, state_dir}`) when it has changed. `stores.js`, the recorder and housekeeping find the root `hook_state` there.

`ms_buckets` holds six counts: up to 25, 50, 100, 250 and 1,000 ms, and more. The 95th percentile is the upper edge of the bucket it falls in,
so the two limits (100 and 250 ms) can be judged without keeping every time.

## LabResult

File `lab/<run>/result.json` in the lab's output folder, outside the repository. Its summary is committed.

| Field | Type | Rule |
|---|---|---|
| `run`, `at`, `commit`, `machine` | | `machine` is chip, memory size and system version only |
| `instrument_ok` | bool | False when any planted fault was missed or the harmless one was flagged. Then nothing may use the run |
| `features.<id>.reach` | `{acted, reasons: {reason: count}, shapes: {shape: acted}}` | |
| `features.<id>.safety` | `{next_turn, restart, switch, profile, trip, backoff, agents}`, each `{refused, changed}` | |
| `features.<id>.wait_ms`, `cpu_ms` | `{mean, p95, n}` | |
| `features.<id>.memory` | `{kept_mb, growth_mb_per_1k, import_mb}` | |
| `features.<id>.disk` | `{unlisted: [...], growth_bytes_per_1k}` | |
| `features.<id>.processes` | `{children_left, threads_left}` | |
| `features.<id>.lifecycle` | `{off_restores_output, off_restores_memory, off_restores_files, survives_restart}` | |
| `features.<id>.tools` | `{shape: acted, stood_down, error or system_moved}` | `system_moved`: the first `system` block no longer arrives first and unchanged |
| `features.<id>.tokens_removed` | `{alone, added_to_family, basis: "lab_tokens"}` | Never shown as savings |

## ScorecardRow

Made by `build.py` and by the API. One per feature, plus `model_router`, `hooks` and `cheaper`.

| Field | Type | Rule |
|---|---|---|
| `feature`, `name`, `family`, `kind` | string | `kind`: `saver` or `observer` |
| `dimensions` | twelve of `{id, state, value, limit, basis, measured_at, build}` | `state`: `pass`, `fail`, `not_measured`, `not_applicable` |
| `decision` | `keep`, `fix`, `remove`, `hold` | |
| `rule` | 1 to 9, `hold_ended` or `observer` | The spec's decision rule |
| `reason` | string | Plain words with the figures |
| `missing` | list | What was not measured |
| `first_decided_at` | date | Kept from the earlier `scorecard_data.json`. A hold counts from it |
| `hold_until` | date or null | Set only for `hold` |
| `repair` | `{tried: bool, dimension, module_sha}` | `module_sha` is the version that failed. `tried` becomes true when a changed module has been measured |
| `locked` | bool | True when safety failed |
| `stale` | bool | The module changed since it was measured |
| `scorecard_v` | number | Starts at 1. Separate from the verdict policy's version |

## Money

| Name in the product | Means | From |
|---|---|---|
| **Proven** | Measured with a control: a held-back group or a paired run, on usage the provider reported | Verdict policy grade `measured` |
| **Billed** | Worked out from the usage the provider billed, against the price of the model the user asked for, less known side costs | Metrics store savings and `net_report` collateral |
| **Estimated** | A feature's own estimate, or a before-and-after comparison | Grades `estimated`, `observational` |

The three are never added.

## FinishedWork

File `docs/local-build/finished-work.json`.

`{id, title, thread, repository, branch, commit, proof: {kind: "text", "route", "command" or "element", where, expect}, surfaces: [...]}`.
`commit` must be an ancestor of the commit being built.

## RemovalMarker

File `cli/assets/gateway/app/tombstones.json`.

`{feature, removed_in, date, reason, evidence, approval: {by, on, list}}`. An entry without `approval` fails the tests.
