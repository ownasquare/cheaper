# The front door

`cli/src/front_door.js` (spec 002, task T027; `specs/002-feature-evaluation/contracts/front-door.md`). It is the
process Claude is meant to talk to. It hands a request to the engine, keeps a copy until the engine claims it, and
sends the copy to the provider itself when the engine fails first.

## Why

A feature can only be proven on a real session if requests reach Cheaper, and they may only reach Cheaper if a
broken Cheaper cannot break Claude. The gateway command starts it (below, T028). The address check is `link.js`
(T030); nothing connects Claude to it yet (T031).

## Interface

`createFrontDoor({port, keeper, undo, pluginPresent, clock, log})` returns `{listen, close, state, save}`.

| Name | Behaviour |
|---|---|
| `listen()` | Listens on `127.0.0.1`: `port` for tools, and a port chosen by the system for claims. Resolves `{status, port, claimsPort}`. `listening`: serving. `already_running`: a Cheaper gateway holds the port; the caller exits 0. `cannot_serve`: the address was undone; the caller calls `close()` and exits 1 |
| `close()` | No new connection, running answers get at most 10 seconds, then `keeper.stop()`. The caller handles signals and the exit code |
| `state()` | The fields of `RuntimeState` (`data-model.md`) |
| `save()` | Writes `run/runtime.json`. It also runs every 10 seconds and when `provider_ok` changes. The caller calls it from the keeper's `onChange` |

`claimsPort` is what the engine gets in `CHEAPER_FRONT_URL`.

Optional arguments, for tests and the caller: `upstreams`, `allowedHosts`, `codeSha`, `build`, `stateDir`,
`limits`, `caps`, `connectMs`, `drainMs`, `selfCheckMs`. Without `upstreams` the Anthropic address is
`ANTHROPIC_UPSTREAM_URL`, else the public one.

### What it needs from the keeper

`cli/src/engine_keeper.js` (T087, `engine-keeper.md`): `target()`, `touch()`, `stop()` and `state()`, which is
`{engine, engine_old, last_error, health}`. `health` is the last good `/healthz` answer of the engine. From it come
the contents of `/healthz` here, the level (`machine.level`), `places`, and the provider addresses (`upstream`,
`openai_upstream`, `providers.<name>.upstream`). Without it only the configured Anthropic address is known and
`/healthz` answers `mode: "starting"`. The names `places` and `openai_upstream` are not in the engine's answer
yet (patch A6; `room.places()` exists since T091). The front door goes straight when `target()` is null; it does not itself look at the level, which
`engine-keeper.md` leaves to T043.

## Rules it keeps

- A request for a provider is given a random 32-hex id. It goes to the provider once if the engine fails before the
  claim: connection lost, a status of 500 or more, or, for the four message paths, no claim 1,000 ms
  (`wait_one_ms`) after the body arrived. Claimed means never sent again.
- Copies: 64 MB for one request, 128 MB together. Above that the request has no take-back, and an engine that fails
  before its claim gives the client a 503 with `retry-after`, so the client repeats it.
- Straight to a provider goes the body byte for byte and only the headers on the engine's allow list plus
  `accept-encoding`, `content-encoding` and `content-length`. A test compares the list with `app.py`.
- The log has time, method, path without query, status, milliseconds and way. No header value or body text is
  logged, written to disk or put into an error text.
- At the start it asks the provider for `/api/hello` twice, with no login: directly and through itself. Only when
  the direct one answers and the other does not is the address undone. These two are not counted.
- `plugin_missing`: checked at the start and every hour; it keeps running.

## Choices the contract left open

- An engine answer of 200 or 400 without a claim is passed on and nothing is sent (rule 4). The sentence under
  "Must be tested" that reads as if every unclaimed request reaches the provider is about failures.
- `counts.requests` counts every request except `/healthz` and the start check.
- An engine that is up gets `/v1/responses` and other paths without an address, with no id and no take-back.

## Affects

Reads `limits.js`, `runtime_state.js`, `freshness.gatewayCodeHash`, `paths.js` and `gateway.isOurGateway` and
`probeHealth`. `gateway.js` runs it. It does not touch the gateway engine or Claude's settings.

## Tests

`cli/test/front_door.test.js`, with a made-up keeper and engine and a counting provider, all on `127.0.0.1`.

Not covered here, because the front door is not the one that acts or the piece does not exist yet:

- a stuck front door, with and without an engine: noticed by the engine (T014) and the hook (T030);
- answering again within 15 seconds after a kill: the service manager (T029).

Known limit: a single burst of more connects than the system's accept queue holds (128 on macOS) is reset by the
system before the front door sees it. 150 answers under way are fine when they were not all opened at once.

## One arrangement for every way to start (T028)

`cli/src/gateway.js`. `cheaper gateway serve` is now the front door itself, and the engine (uvicorn) is its direct
child on a private port of `127.0.0.1`. `start` runs the same `serve`, detached, with its output in `gateway.log`.

### Why

The front door, the engine keeper and the address check had landed separately and nothing ran them together. A first
real Claude session needs them as one arrangement.

### What each way does now

| Command | Behaviour |
|---|---|
| `serve` | Guards as before. A Cheaper gateway on the port: says so, exit 0. A stranger: Claude's address goes back (only if connected), exit 1. No Python: exit 1, as before. SIGTERM, SIGINT, SIGHUP: running answers get 10 seconds, the engine stops, exit 0 |
| `serve --service` | For the start-up entry (T029 switches to it). Takes the port over from a hand-started gateway after an identity check. Without Python it serves and everything goes straight |
| `start` | The same checks and dependency install, then `serve` detached. "started" only when the engine is up (waits up to 30 s); otherwise says that requests go straight, exit 1. Two at once leave one front door, and `gateway.pid` names it |
| `stop` | Claude's address back first (`link.undo('stop')`; nothing without `connect.json`), SIGTERM, then the port is checked |
| `restart` | Stop (the address stays) and start, until T043 replaces the engine without a gap |
| `restart --stuck` | A gateway that answers is left alone. One that does not is ended with SIGKILL after an identity check, and another is started |
| `status` | Adds the engine's state from `runtime.json` |
| `CHEAPER_FRONT_DOOR=0`, or `CHEAPER_HOST` not this computer | The engine on the public port, as before. A shared address says that going round the engine is off |

`gateway.pid` holds the front door's pid. `run/processes/` holds a `front-door` and an `engine` record.
`identifyPid` accepts a front door when its record has the same pid and start time, and still accepts
`uvicorn app:app`, so `uninstall`, `autostart` and `doctor` need no change to recognise it.

### What the engine is given

`CHEAPER_FRONT_URL` (the claims port) and `CHEAPER_PORT` (the public port, from which it derives its dashboard
origin). With `CHEAPER_FRONT_URL` set, what was dormant now acts: claims, the line and the 400 places
(`line-and-connections.md`), and the parent watch that ends a stuck front door.

### Open files

Node raises its own soft limit to the hard one at start (observed: 256 became 1048575 on Node 20), and the engine
inherits it, so nothing is raised here. `serve` and `start` say when the limit is under 1,024. The limit a login
service starts with is for T029.

### What changes for someone who uses the gateway today

- Two processes: `node ... gateway serve` and uvicorn on a private port.
- A request the engine has not claimed 1,000 ms after its body arrived goes to the provider without Cheaper.
- While the engine starts or is down, Claude requests work and the dashboard answers 503.
- At each start the front door asks the provider for `/api/hello` twice, with no login.
- `gateway.log` gets one line per request: time, method, path, status, milliseconds, way.
- `stop` returns after the port is free.
- A gateway started by hand now does the housekeeping (seals finished months, trims logs) that only the start-up
  entry's did. The comment in `maintenance.js` and one `doctor` line still say a hand-started one does not.
- `CHEAPER_FRONT_DOOR=0` brings the old arrangement back.

### Not here

- `connect --repair` when the engine is first up: `connect` does not exist yet (T031).
- `start` through the service manager when its entry is loaded: T029. `start` detaches `serve` itself.
- The hourly plugin check reads the settings of the gateway's own environment (`CLAUDE_CONFIG_DIR` included).

### Tests and proof

`cli/test/gateway.test.js`, section 13: real `bin/cheaper.js` processes with a HOME each, real Python running the
real parent watch, stand-ins for uvicorn, pip and the provider. The older cases now run with
`CHEAPER_FRONT_DOOR=0`; their assertions are unchanged. One case in `doctor.test.js`. `autostart.test.js` points its
real `serve` at a local provider address. Breaking each of eight protections turned a named case red.

Not covered with real processes: the plugin removed while the front door runs (an hourly timer, covered in
`front_door.test.js` with a made-up clock) and answering again within 15 seconds under a service manager (T029).

A temporary check, not kept in the repository, ran the real engine behind the front door on a remote Mac: engine up
in 2.3 s, dashboard and feature list 200, a feature switch 200 from both `127.0.0.1` and `localhost` origins, two
messages claimed and each sent once, against a stand-in provider.

Not verified: a real provider, login or Claude Code session; launchd, systemd or Task Scheduler; anything on
Windows beyond the launcher test; the added time per request.
