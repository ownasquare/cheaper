# Contract: front door and engine

Covers FR-004 to FR-008, FR-011, FR-013, FR-025, FR-029, FR-069 (its connections) and FR-071. Files: `cli/src/front_door.js`,
`cli/src/engine_keeper.js`, `cli/src/runtime_state.js`, `cli/src/processes.js`, lane C (`gateway.js`, `autostart.js`), and `main.js` in the desktop
app.

**Where** and **what** are named above; **how** is this file; the **acceptance criteria** are under "Must be tested". **Who**, **when**, **why**,
**current state**, the wording of the **requirements** and the **definition of done**: [spec.md](../spec.md).

## Shape

Two modules in one process, so that each can be built and tested alone. Node 16, built-in modules only. Everything outside is passed in, so
tests need no Python and no network.

- `front_door.js`: `createFrontDoor({port, keeper, undo, pluginPresent, clock, log})` returns `{listen(), close(), state()}`. It serves requests,
  holds the copies and answers claims. `undo(why)` is `link.undo` (`connect.md`), the only code that changes Claude's address.
  It listens on `127.0.0.1` only: on the public port for tools, and on a second port, chosen by the system, for claims from its
  own engines.
- `engine_keeper.js`: `createEngineKeeper({startEngine, engineHealth, limits, clock, log, onChange})` returns `{start(), stop(), replace(why),
  target(), touch(), state()}`. It starts, checks, restarts and replaces engines. `target()` is the private port for a new request, or null when
  it must go straight (engine not `up`, or level 3). The front door calls `touch()` for each request and open socket.

**Not used on a shared address.** When `CHEAPER_HOST` is set to anything but this computer, the gateway starts as it does today, with the
engine on that address, and says that going round the engine is off. Reason: behind a front door every connection comes from this
computer. A change that is ready to land (`wt/port-auth`) lets such a connection in without a token if its `Host` header names this computer
too, and a stranger on the network can write that header.

## What happens to each request

| Request | Engine `up`, level 0 to 2 | Otherwise |
|---|---|---|
| `POST` to `/v1/messages`, `/v1/messages/count_tokens`, `/v1/chat/completions`, `/<provider>/v1/...` | To the engine, with take-back | Straight to its provider |
| Any other request for a provider: other `/v1/...`, `/api/hello` | To the engine, with take-back but without the time limit. `GET` and `HEAD` need no claim and may be sent again if the engine fails before the first byte of an answer | Straight to its provider |
| `/dashboard` | To the engine | 503 with a small page: "Cheaper's engine is starting. Claude is not affected." |
| `/ws` upgrade | Joined to the engine | 503 |
| `/healthz` | The last answer of the keeper's own health check plus `front_door`. It never waits for the engine, because it has to show that the front door itself is alive | The same, with `ok: true`. Before any engine ran: see below |
| Everything else | To the engine | 503, JSON, `retry-after: 2` |

`front_door` holds `{pid, build, engine_state, level, provider_ok}`. Before any engine has answered, `/healthz` gives what `isOurGateway` in
`gateway.js` and in the desktop app asks for: `ok: true`, `mode: "starting"`, `auth_required` and `token_private` true, and `code_sha` from
`gatewayCodeHash` of the installed copy.

The header `x-cheaper-direct: 1` sends a request straight through at any time. `connect` uses it to prove the second path.

**Which provider.**

| Path | Address |
|---|---|
| `/v1/messages...`, `/api/hello`, and other `/v1/...` that carry an `anthropic-version` header | `upstreams.anthropic` plus the path |
| `/v1/chat/completions` | `upstreams.openai` plus the path |
| `/<name>/v1/<rest>` | `upstreams.providers[name]` plus `/<rest>`, as `_provider_passthrough` does |
| Anything else, `/v1/responses` included | None. 503 with `retry-after: 2`. It never guesses, because a wrong guess sends a key to the wrong company |

The table comes from the engine's last health answer (patch A6 adds `openai_upstream` to it) and is kept in `RuntimeState.upstreams`. Before any
engine has run it holds only the configured Anthropic address.

## Take-back

1. The front door makes a 32-hex random id, removes any incoming `x-cheaper-rid`, sets its own, and starts sending the body to the engine
   while keeping a copy.
2. The engine calls `POST /claim/<id>` on the claims port before its first provider request that is not `GET` or `HEAD`, and only when it holds a
   free connection for it (`request-scope.md`, "Line and connections"). A request that waits for its turn or for a connection is not claimed, so
   it can still be taken back. The front door answers 200 if the id is `pending`, marks it `claimed` and frees the copy. For `taken` or unknown it
   answers 409.
3. If no claim came 1,000 ms (`wait_one_ms`) after the last body byte was handed over, or the engine's connection failed before a claim,
   the front door marks the id `taken`, drops the engine's side and sends the copy to the provider.
4. If the engine **answers before a claim**, no provider was asked. A status of 500 or more, for a request that can be placed, is an engine
   fault: the id is `taken` and the copy goes to the provider. Any other answer is passed on and the id is closed.
5. After `claimed`, a failed engine connection closes the client's connection. Nothing is sent again.
6. If the client goes away, both sides are dropped and the id is forgotten.

Claim and take-back run in one JavaScript thread, so an id can only go one way.

The 1,000 ms are the one deadline of FR-022. Waiting in line for the engine, waiting for a connection and an extra model call all count in it.

Copies: at most 64 MB for one request and 128 MB together. Above that the request streams without take-back and
`counts.unprotected` goes up.

The front door does not tell the engine which requests went round it, and it reads no session header. The engine sees it from the number of
answers in the next request (`request-scope.md`, research.md D21).

## Bytes and headers

**To the engine**: everything as received, the `host` and `origin` headers included, because the engine's own checks read them. Added:
`x-cheaper-rid`. Each request gets a new connection. uvicorn closes a kept one after 5 idle seconds, and a request sent at that moment would
look like a dead engine and go round it for nothing.

**Straight to a provider**: the body byte for byte. Request headers only if the engine's allow list lets them out: `_FWD_EXACT` and
`_FWD_PREFIXES` in `app.py`, plus `accept-encoding`, `content-encoding` and `content-length`, which describe bytes the front door does not touch.
The query is kept in order, without the key `token`. Cookies, `referer` and Cheaper's token never leave: the list exists because a
cookie once took the local token to the provider. A test reads both names from `app.py` and fails when the two lists differ.

**Claude's login or key** goes on unchanged, in the header it came in, and only to the provider the table above gives for that path. It is never
written to a file, a log or an error text, and the front door never uses it for a request of its own (FR-071). The two proofs that `connect` asks for
carry no login.

**As many connections as needed.** Neither the listener nor the agent for the providers has an upper limit on connections, so 150 answers under
way never make a request wait here. The gateway command raises the number of files each of the two processes may open to at least 2,048, or to what
the system allows, and says so when it stays under 1,024.

Connections to a provider are kept and used again, because a new TLS connection can take longer than the 50 ms allowed. If a kept one turns out
to be closed, the client's connection is closed too and the client repeats the request. Cheaper does not send it again.

**Coming back**: only hop-by-hop headers are removed. `retry-after`, `x-should-retry`, `anthropic-ratelimit-*` and `request-id` pass. Error
bodies pass unchanged, because Claude Code recognises them by their words. So do `safeguard_results` and tool-use ids, which auto mode's
safety check needs (FR-068).

- A `host` header outside `CHEAPER_ALLOWED_HOSTS` gets 400 from the front door itself, by the engine's own rule.
- Streams are never gathered. No read timeout. Connect timeout 10 seconds.
- Provider unreachable: 502 with `{"type":"error","error":{"type":"api_error","message":"Cheaper could not reach the provider (<code>)"}}`. Three in
  a row set `RuntimeState.provider_ok` to false; one success sets it back. The address check reads it (`connect.md`).
- Logs hold time, method, path without query, status, milliseconds and which way it went. Nothing else.

## Looking after the engine

- Private port: chosen by the system, tried again up to 3 times if taken. Passed to uvicorn, with `CHEAPER_FRONT_URL` (the claims port).
- Health: every 2 seconds while requests came in the last minute, else every 10. Limit 1 second. Three failures make it `unhealthy`, one success
  makes it `up`. `unhealthy` for 30 seconds leads to a restart.
- Engine exit: restart after 1, 2, 5, 10, then 30 seconds. Five restarts in 10 minutes: `held` for 60 minutes, everything straight through.
- The engine cannot be started at all (no Python, a package missing): `held`, with the reason in `last_error`. The front door still runs.
- Stop: SIGTERM, 10 seconds, then SIGKILL. The engine also ends itself when its parent is gone (`request_scope.watch_parent`).
- Front door told to stop (SIGTERM, SIGINT, SIGHUP): take no new connection, let running answers finish for at most 10 seconds, stop the
  engine, exit 0. An unexpected error exits 1, so the service manager restarts it.
- When its engine is `up` for the first time and `Connection.claude.enabled` is true but `wired` is false, it runs `connect --repair --json` once.

- Idle stop (only if FR-029 is built): after 30 minutes without a request or an open dashboard the engine stops. Any new connection, the hook's
  check at a session start included, starts it again.

**The front door looks after itself** (FR-004, FR-007):

| What is wrong | Who notices | What happens |
|---|---|---|
| It crashed | The service manager | Started again after 5 seconds. Without a service manager, the hook starts it (`connect.md`) |
| It is stuck: the port opens and nothing answers | The engine: `watch_parent` asks for `/healthz` every 5 seconds with 1 second of patience | Three misses in a row, counted in time awake: the engine checks the identity of its parent, ends it (SIGKILL, because a stuck process does not react to a request to stop) and ends itself. Then as after a crash |
| It is stuck and no engine runs | The hook | Address back, then `gateway restart --stuck` (`connect.md`) |
| It starts and cannot serve: the port is taken by a stranger, or a request straight to the provider fails through it and works without it | Itself, within 10 seconds of its start | `undo("front_door_cannot_serve")`, then exit 1. If the provider can be reached neither way it is offline: nothing is changed |
| The plugin that makes the address check is gone or switched off | Itself, at its start and once an hour, with the plugin check in `freshness.js` | `undo("plugin_missing")`. It keeps running for other tools. `cheaper connect status` says why |

It exists once: the port is the lock. A second one sees the port held by a Cheaper front door, checks its identity and exits 0.

**Replacing the engine**: on `machine.recycle` in the health answer, on `gateway restart`, or when the installed engine code has changed. To notice
that, the keeper looks once a minute at the time and size of the installed engine files. Only when they changed does it compare
`gatewayCodeHash` with the running engine's `code_sha`, and it acts when two checks in a row give the same new digest, so a half-finished
installation is never started.

1. Start a second engine on another private port. The first one keeps working.
2. Only when the second is `up`, which means that it has loaded its features and answers, new requests go to it. Until then the first takes them.
   The first finishes its running answers, for at most 10 minutes, and is stopped. Open dashboard sockets are closed, and the page connects again.
3. If the second is not `up` within 30 seconds, it is stopped, the first one stays, and `last_error` says why.

Nothing goes straight through because of a replacement, so no conversation loses its edits. For `machine.recycle`: at most once in 10 minutes.
While two run, only the one named in `run/runtime.json` records shared figures and does daily upkeep.

**Replacing the front door itself**: only by `gateway restart`, when its own files changed, or when the service manager takes over from a
hand-started one. The port is closed for a moment. Claude Code's own retries cover that, and its address is not changed. `doctor` says when a
restart is due, as today.

## Ways to start, stop and restart

| Way | Behaviour |
|---|---|
| `gateway serve` | Front door in the foreground. If a Cheaper gateway holds the port: say so, exit 0 (as today) |
| `gateway serve --service` | Used by the start-up entry. If a Cheaper gateway that the service manager does not run holds the port: check its identity, ask it to stop, wait up to 10 seconds, take the port. A missing Python does not stop it |
| `gateway start` | Existing checks (files, packages, foreign port). Then the service manager's start if the entry is loaded, else `serve` detached. "Started" is printed only when the engine is `up`; otherwise it says that requests go straight through |
| `gateway stop` | Undo Claude's address first (`connect.md`), then SIGTERM to the front door, then confirm the port is free |
| `gateway restart` | Claude's address stays. SIGUSR2 to the front door, which replaces the engine. If the front door's own files changed, or on Windows, stop and start instead |
| Desktop app | Runs its own package check as today, then the bundled `gateway serve` instead of uvicorn, unless a Cheaper gateway is already there. On quit it runs the bundled `gateway stop`, only for a gateway it started. Its adopt-an-existing-gateway logic stays |
| Container image | Engine alone, as today. It has no start-up entry and nothing connects to it by itself |
| `CHEAPER_FRONT_DOOR=0` | Engine directly on the public port, as before this change |

`gateway.pid` holds the front door's pid. The engine's pid is in `RuntimeState`. `identifyPid` accepts a front door when its
`ProcessRecord` matches, and still accepts an old `uvicorn app:app`.

**Start-up entry**: the wait before a restart goes from 30 to 5 seconds (`ThrottleInterval`) and from 30 to 2 (`RestartSec`). The 30 seconds
guarded against a fight for the port, which the front door settles itself. The macOS entry marks the program as `Background`, which allows the
system to slow it down. Measure the added waiting with `Background` and `Standard`, and keep the one that is not slower.

## Must be tested

*Take-back*: engine killed before a claim; after a claim; engine that accepts and never answers; engine slower than 1 second; engine that answers
500 before a claim; engine that answers 400 or 200 without asking a provider; claim that arrives after take-back (409). In all of these a
counting provider sees every request that was not claimed exactly once, and none twice. An engine that closes its connection after every answer
causes no take-back. `POST` to an unusual path is never sent twice. `HEAD`. 32 MB body. Over-cap body. A client that leaves.

*Time*: at most 50 ms more than a direct request while the engine is known to be down, and at most 1.1 seconds more when a request has to be taken
back (FR-005).

*Bytes*: streaming with keep-alives; query kept without `token`; a cookie, a `referer` and `x-cheaper-token` never reach the provider on either path;
`/v1/responses` goes nowhere; error bodies and rate-limit headers byte-equal; web socket; wrong `host`.

*Room*: 150 answers under way and one more request, which leaves at once; an engine that waits for its turn or for a connection and never claims:
taken back once, sent once.

*Login*: a made-up login and a made-up key arrive at their own provider as they came, on both paths; neither is in the log, `runtime.json`, an error
text or any file of the sandbox; a request for another provider never carries them.

*Itself*: stuck with an engine, stuck without one, a port taken by a stranger, offline at the start, the plugin removed while running and at the start.
After a kill it answers again within 15 seconds under the service manager.

*Life*: no Python; five crashes; port held by a stranger; two starts at once; a shared address uses no front door; stop during a stream; a
replacement during a stream loses nothing and sends nothing straight; a replacement whose second engine never comes up; changed engine files lead
to one replacement, half-copied ones to none; no header value or
body text in the log or in `runtime.json`.
