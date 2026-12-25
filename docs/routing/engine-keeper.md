# The engine keeper

## What it is

`cli/src/engine_keeper.js` starts, checks, restarts and stops the engine for the front door (spec 002,
`contracts/front-door.md` "Looking after the engine", task T087). Replacing a running engine (T043) and the idle stop
(T046) are not built.

## Why

A front door is safe only if it knows whether the engine behind it can take a request. The keeper answers that with
`target()`: a port, or null, and null means the request goes straight to the provider.

## Rules

- Health is checked when the engine starts, then every 2 seconds while a request came in the last minute, else every
  10. A check has 1 second. It passes only when the answer has `ok: true`.
- Three failed checks in a row make the engine `unhealthy`; one success makes it `up`. `unhealthy` for 30 seconds
  restarts it.
- An exit, or that restart, is followed by a wait of 1, 2, 5, 10, then 30 seconds.
- Five restarts in 10 minutes hold the engine for 60 minutes (see the first choice below for the exact exit). The
  figure is `hard` of `engine_restarts_10m` in `limits.json`.
- Stop: SIGTERM, 10 seconds, SIGKILL.

## The states

| `engine.state` | meaning | `target()` |
|---|---|---|
| `stopped` | not started, stopped, or waiting before a restart | null |
| `starting` | being started, or started and not yet answered | null |
| `up` | the last checks allow requests | the port |
| `unhealthy` | three checks in a row failed | null |
| `held` | left alone for 60 minutes; `last_error` says why | null |

`last_error` is a code: `engine_exited`, `engine_unhealthy`, `engine_restarts`, `EADDRINUSE`, `start_failed`, or the
code `startEngine` failed with, such as `python_missing`. Each survives `runtime_state.js`.

## What the caller passes in

`createEngineKeeper({startEngine, engineHealth, limits, clock, log, onChange})`

| name | shape |
|---|---|
| `startEngine()` | resolves to `{pid, port, exited, kill(signal)}`; `exited` is a promise of `{code, signal}`. It chooses the private port, passes `CHEAPER_FRONT_URL`, and writes the process record (`processes.record`). It fails with an error whose `code` is `EADDRINUSE` for a taken port, or a reason such as `python_missing` |
| `engineHealth(port)` | resolves to the body of `/healthz`, or null. A rejection counts as a failed check |
| `limits` | `limits.load().limits` |
| `clock` | `{now(), setTimeout(fn, ms), clearTimeout(handle)}`; the system clock when left out |
| `log(message)` | gets short lines with codes only, never a health answer or an error message |
| `onChange(state)` | called when the engine, `last_error`, the level or an upstream address changes. A new `places` count alone is not a change |

`startEngine` should settle soon: the keeper stays `starting` until it does.

## What it gives back

`start()`, `stop()`, `target()`, `touch()`, `state()` and `replace()`. `replace()` rejects until T043.

`state()` is `{engine, engine_old, last_error, health}`. `engine` has the fields of `RuntimeState.engine`, with
`restarts_10m` and `last_exit`. `engine_old` is null until T043. `health` is the last good answer, kept after the
engine is gone, from which the front door reads `level`, `places` and `upstreams` and answers `/healthz`.

`touch()` is for every request and open socket.

## Choices where the contract is silent or can be read two ways

- The hold begins at the sixth exit within 10 minutes: all five restarts happen, with all five waits, and the next
  exit holds. The contract and the task also say "five crashes"; holding at the fifth exit would leave the 30 second
  wait unused. `machine.md` says the hold is for a count over `hard`.
- A missing or `proposed` `engine_restarts_10m` leaves the figure at 5.
- A `starting` engine follows the same rule as a running one: three failed checks make it `unhealthy`, and 30 seconds
  of that restart it. So a start has about 34 seconds with requests coming and 50 without. With requests coming, a
  start slower than about 4 seconds shows as `unhealthy`, with `engine_unhealthy`, until it answers.
- Without requests, a new engine is noticed at most 10 seconds after it can answer. A request brings the check forward.
- A hold for an engine that could not be started also ends after 60 minutes, and it is tried again.
- A port that is still taken after three more tries holds the engine.
- `start()` while running does nothing, also while held. `stop()` then `start()` begins with a clean count.
- `target()` does not look at the back-off level. Going straight at level 3 belongs to T043.

## Tests and effect

`cli/test/engine_keeper.test.js`, with a made-up engine and clock: no process, socket or real wait. Nothing else in
the repository calls the keeper yet; T027 (front door) and T028 (`gateway.js`) will.
