# The front door

`cli/src/front_door.js` (spec 002, task T027; `specs/002-feature-evaluation/contracts/front-door.md`). It is the
process Claude is meant to talk to. It hands a request to the engine, keeps a copy until the engine claims it, and
sends the copy to the provider itself when the engine fails first.

## Why

A feature can only be proven on a real session if requests reach Cheaper, and they may only reach Cheaper if a
broken Cheaper cannot break Claude. **Nothing starts this module yet**: the gateway command (T028) and the address
check (T030) are separate tasks.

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
`probeHealth`. Only its test imports it yet. It does not touch the gateway engine or Claude's settings.

## Tests

`cli/test/front_door.test.js`, with a made-up keeper and engine and a counting provider, all on `127.0.0.1`.

Not covered here, because the front door is not the one that acts or the piece does not exist yet:

- a stuck front door, with and without an engine: noticed by the engine (T014) and the hook (T030);
- answering again within 15 seconds after a kill: the service manager (T028, T029);
- `runtime.json` written by the running gateway, and the raised limit of open files: T028.

Known limit: a single burst of more connects than the system's accept queue holds (128 on macOS) is reset by the
system before the front door sees it. 150 answers under way are fine when they were not all opened at once.
