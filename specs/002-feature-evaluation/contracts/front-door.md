# Contract: front door and engine

Covers FR-004 to FR-006, FR-011, FR-013, FR-025, FR-029. Files: `cli/src/front_door.js`, `cli/src/runtime_state.js`,
`cli/src/processes.js`, and lane C (`gateway.js`, `autostart.js`).

## Shape

`createFrontDoor(options)` returns `{ listen(), close(), state() }`. Options: `port`, `host` (default `127.0.0.1`), `startEngine(port)`
(returns a child process), `engineHealth(port)`, `limits`, `clock`, `log`. Everything outside is passed in, so tests need no Python and
no network. Node 16, built-in modules only.

## What happens to each request

| Request | Engine `up`, level 0 to 2 | Otherwise |
|---|---|---|
| `POST` to a generation path: `/v1/messages`, `/v1/messages/count_tokens`, `/v1/chat/completions`, `/v1/responses`, `/<provider>/v1/...` | To the engine, with take-back | Straight to its provider |
| Any other `/v1/...` or `/api/hello`, any method including `HEAD` | To the engine. If the connection fails before the first byte of an answer, straight to the provider | Straight to its provider |
| `/dashboard` | To the engine | 503 with a small page: "Cheaper's engine is starting. Claude is not affected." |
| `/ws` upgrade | Joined to the engine | 503 |
| `/healthz` | The engine's answer plus `front_door` | The last known engine answer plus `front_door`, with `ok: true` |
| `/__cheaper/claim/<id>` | See below. Never passed on | 409 |
| Everything else | To the engine | 503, JSON, `retry-after: 2` |

The header `x-cheaper-direct: 1` sends a request straight through at any time. `connect` uses it to prove the second path.

**Which provider.** `/v1/messages...`, `/v1/models...` with an `anthropic-version` header, and `/api/hello` go to `upstreams.anthropic`.
`/<name>/v1/...` goes to `upstreams.providers[name]`. `/v1/chat/completions` and `/v1/responses` go to `upstreams.providers.openai` when it
is set. Anything the table cannot place gets 503 with `retry-after: 2`. The table comes from the engine's last health answer
and is kept in `RuntimeState.upstreams`; before any engine has run it holds only the configured Anthropic address.

## Take-back

1. The front door makes a 32-hex random id, drops any incoming `x-cheaper-rid`, sets its own, and starts sending the body to the engine
   while keeping a copy.
2. The engine calls `POST /__cheaper/claim/<id>` before its first provider request. The front door answers 200 if the id is `pending` and
   marks it `claimed`; it frees the copy. For `taken` or unknown it answers 409.
3. If no claim came 1,000 ms (`wait_one_ms`) after the last body byte was handed over, or the engine's connection failed before a claim,
   the front door marks the id `taken`, drops the engine's side and sends the copy to the provider.
4. After `claimed`, a failed engine connection closes the client's connection. Nothing is sent again.
5. If the client goes away, both sides are dropped and the id is forgotten.

Claim and take-back run in one JavaScript thread, so an id can only go one way.

Copies: at most 64 MB for one request and 128 MB together. Above that the request streams without take-back and
`counts.unprotected` goes up.

## Bytes and headers

- Straight through: the body, status, answer headers and answer body are piped unchanged. The path and query are kept exactly.
- Removed going out: `host` (set to the provider's), hop-by-hop headers, `x-cheaper-*`, `x-router-bypass`, `x-session-id`.
- Coming back: only hop-by-hop headers are removed. `retry-after`, `x-should-retry`, `anthropic-ratelimit-*` and `request-id` pass.
- Streams are never gathered. No read timeout. Connect timeout 10 seconds.
- Provider unreachable: 502 with `{"type":"error","error":{"type":"api_error","message":"Cheaper could not reach the provider (<code>)"}}`.
- Logs hold time, method, path without query, status, milliseconds and which way it went. Nothing else.

## Looking after the engine

- Private port: chosen by the system, tried again up to 3 times if taken. Passed to uvicorn, with `CHEAPER_FRONT_URL`.
- Health: every 2 seconds, 1 second limit. Three failures make it `unhealthy`, one success makes it `up`. `unhealthy` for 30 seconds
  leads to a restart.
- Engine exit: restart after 1, 2, 5, 10, then 30 seconds. Five restarts in 10 minutes: `held` for 60 minutes, everything straight through.
- Health answer says `machine.recycle: true`: `draining`. New requests go straight through; stop when nothing is in flight or after 10 minutes;
  then start again. At most once in 10 minutes.
- Stop: SIGTERM, 10 seconds, then SIGKILL. The engine also ends itself when its parent is gone: it checks its parent id every 5 seconds.
- Front door told to stop (SIGTERM, SIGINT, SIGHUP): take no new connection, stop the engine, exit 0. An unexpected error exits 1, so the
  service manager restarts it.

## Ways to start

| Command | Behaviour |
|---|---|
| `gateway serve` | Front door in the foreground. If a Cheaper gateway holds the port: say so, exit 0 (as today) |
| `gateway serve --service` | Used by the start-up entry. If a Cheaper gateway that the service manager does not run holds the port: check its identity, ask it to stop, wait up to 10 seconds, take the port |
| `gateway start` | Existing checks (files, packages, foreign port). Then the service manager's start if the entry is loaded, else `serve` detached |
| `gateway stop` | Undo Claude's address first (`connect.md`), then SIGTERM to the front door, then confirm the port is free |
| `CHEAPER_FRONT_DOOR=0` | Engine directly on the public port, as before this change |

`gateway.pid` holds the front door's pid. The engine's pid is in `RuntimeState`. `identifyPid` accepts a front door when its
`ProcessRecord` matches, and still accepts an old `uvicorn app:app`.

## Must be tested

Engine killed before a claim; after a claim; engine that accepts and never answers; engine slower than 1 second; claim that arrives after
take-back (409); provider that counts requests sees each exactly once in all of these; streaming with keep-alives; 32 MB body;
over-cap body; client that leaves; `HEAD`; query kept; error bodies and rate-limit headers byte-equal; web socket; five crashes; stop
during a stream; port held by a stranger; two starts at once; no header value or body text in the log or in `runtime.json`.
