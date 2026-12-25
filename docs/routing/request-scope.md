# Request scope

`cli/assets/gateway/app/request_scope.py` (spec 002, task T014;
`specs/002-feature-evaluation/contracts/request-scope.md`). One scope per request in the engine: who sent it (by the
kind of login), how long it has waited, and whether the front door still holds a copy of it.

## Why

A real session may only reach Cheaper if a broken Cheaper cannot break it. The front door sends its copy when the
engine does not claim the request in time, so the engine has to claim before it asks a provider, or the provider is
asked twice. The same place keeps a subscription login from being used for Cheaper's own requests (FR-071) and holds
the one deadline for all work before a request leaves (FR-022). **Nothing uses this module yet**: `app.py` is patched
by another owner (patches A1 and A3).

## The form of the login header

No real login was read. Pages read 2026-12-24:
[Claude Code authentication](https://code.claude.com/docs/en/authentication),
[Developer API keys](https://platform.claude.com/docs/en/manage-claude/api-keys),
[WIF reference](https://platform.claude.com/docs/en/manage-claude/wif-reference).

| What the client uses | Header | Kind here |
|---|---|---|
| Console API key (`ANTHROPIC_API_KEY`), prefix `sk-ant-api` | `x-api-key`, or `Authorization: Bearer` | `key` |
| `ANTHROPIC_AUTH_TOKEN` | `Authorization: Bearer`, any form | by its prefix, as here |
| OAuth access token, prefix `sk-ant-oat` | `Authorization: Bearer` | `subscription` |
| A key of the form `sk-...` without `ant-` (OpenAI style, on the chat completions path) | `Authorization: Bearer` | `key` |
| Anything else: a signed-in token of another form, `api-key`, an admin key, a gateway's own key, none | | `unknown` |

- From those pages: an API key goes as `Authorization: Bearer` or `x-api-key`; `ANTHROPIC_API_KEY` in Claude Code goes
  as `X-Api-Key` and `ANTHROPIC_AUTH_TOKEN` as a bearer; a Workload Identity Federation access token is prefixed
  `sk-ant-oat01-` and goes as a bearer.
- **Unverified:** that an API key starts with `sk-ant-api` (the pages show only `sk-ant-...`), and that the login of
  a Claude subscription (`/login`, `claude setup-token`) is sent as a bearer with the `sk-ant-oat` prefix. A key of
  another form, or a login sent another way, reads as `unknown`, which makes no call of Cheaper's own. The `sk-...`
  form of other providers is from common knowledge, not from a page read for this task.
- Any OAuth token among the headers makes it `subscription`. `key` needs every login header to have a known key form.
- The kind is worked out when the scope is made. The scope keeps the kind only, never a header.
- An OAuth token from Workload Identity Federation is billed to an organisation, not a subscription, and still reads
  as `subscription`: no side call.

## Interface

| Name | Behaviour |
|---|---|
| `RequestScopeMiddleware(app)` | Reads and removes `x-cheaper-rid`, notes when the last body part arrived, leaves web sockets and start-up events alone |
| `on_provider_request(request)` | Request hook of the shared `httpx` client. Claims before the first call that is not `GET` or `HEAD`; the first such call that is not Cheaper's own ends the waiting clock |
| `login_kind()` | `key`, `subscription` or `unknown` |
| `side_call(make)` | Calls `await make()` only for a key and only while time is left; gives `None` otherwise, on failure and on time out. In a tail it has 5 seconds |
| `time_left()` | Milliseconds left of 80% of `wait_one_ms` (`limits.json`), from the last body byte |
| `on_tail(fn)` | `fn` runs once, after the first part of the answer was sent, in a task of its own |
| `waits()` | `{count, total_s, p50_ms, p95_ms}` |
| `counts()` | `{claim_refused, tail_errors}` |
| `watch_parent()` | Starts a thread when `CHEAPER_FRONT_URL` is set |
| `ClaimRefused` | 409, 404, any other status but 200, no answer within 500 ms, or an id that is not 32 hex |

## Choices the contract left open

- **A refused request is answered 503, empty, `connection: close`.** An ASGI app cannot close without an answer and
  leave no log line. The front door passes any status under 500 on to the client while the id is unclaimed, so an
  empty 200 would reach Claude; 500 and up makes it send its copy. After a 409 it has already sent the copy and
  dropped this connection.
- The refusal stays with the request: a handler that catches it gets it again at the next call, and what it then
  sends is dropped. A refusal inside a tail, after the answer began, does not cut the answer off.
- `CHEAPER_FRONT_URL` is read as `http://127.0.0.1:<claims port>`. `gateway.js` sets it for the engine behind a front door (T028).
- **The health question goes to that claims port**, which is the only address the engine has. The claims port answers
  404 to it. Any answer counts as alive; only silence, or no connection, is a miss.
- The parent's identity is its process id while it is still our parent: the system moves a child away the moment its
  parent ends, so the id cannot belong to a stranger. No start time is read. On Windows children are not moved, so
  nothing is signalled there; the engine only ends itself after three misses.
- A look that comes much later than one round is taken for sleep: the count of misses starts again.
- The engine ends itself with `SIGTERM`, and leaves anyway after 10 seconds.
- `waits()`: `count` and `total_s` run since the start; the percentiles (nearest rank) cover the last 100 requests of
  the last 10 minutes. A request with no call of the caller's own is not counted.
- The deadline applies without a front door too.
- A 400 is searched in its first 8 KB, unpacked when it is `gzip` or `deflate`. A `br` or `zstd` body is not read.

## Not here yet

- Done since (T091): a request the front door can take back waits for its turn (the last body part is held back) and
  then for a place before the claim; one that runs out of time is answered 503 unclaimed (`RoomFull`, a
  `ClaimRefused`, not counted in `claim_refused`). See [line-and-connections.md](line-and-connections.md).
- `conversation_plan.refused()`: T016. Until it exists a refusal is seen and nothing is marked.
- The list of every use of the shared client (contract rule 6): it needs patches A1 and A3 and is not in T014's tests.
- Registration in `app.py` and the call to `watch_parent()`: patch A1.

## Affects

Reads `limits.py`. Nothing imports it yet. It claims at the claims port of `cli/src/front_door.js`.

## Tests

`cli/assets/gateway/tests/test_request_scope.py`: a small ASGI app, stand-ins for the provider and the claims port,
made-up logins, and for the parent watch two real processes on `127.0.0.1` (not on Windows). It has not been run
against the real front door.
