# The line and the places

`cli/assets/gateway/app/room.py` and its calls in `request_scope.py` and `conversation_plan.py` (spec 002, task T091;
`specs/002-feature-evaluation/contracts/request-scope.md`, "Line and connections (`room.py`)").

## Why

The engine hid two queues: its own work, one request at a time, and the shared HTTP client, where a request could wait
up to 600 seconds after it was claimed, that is, after the front door had given up its copy (FR-006, FR-069). Both are
now visible, short and fair, and a request that waits too long is left to the front door instead of being held.

## What it does

| Name | Behaviour |
|---|---|
| `turn(edited, timeout, hold)` | The line in front of the engine's own work. `RequestScopeMiddleware` holds back the last body part until the request has its turn. Edited conversations first, then the others, each in order of arrival. The turn ends at the first provider call, when an answer starts, at the end of the request, and for the time of a `side_call` |
| `slot(edited, timeout)` | One of 400 places among the connections to the provider, the last 40 for edited conversations only. Taken by `on_provider_request` before the claim, one for each request, given back when the answer has ended or the client has left |
| `short()` | True while an edited conversation waits for its turn, fewer than 80 places are free, or the newest in the line would wait more than half the stage deadline (people in line times the mean of the last 50 turns). `conversation_plan.begin` then gives a new conversation no edits (`Plan.short`) |
| `places()` | `{total, free, waiting}`, the data model's `RuntimeState.places` |
| `client_limits()`, `POOL_WAIT_S` | 420 connections (the places and 20 for `GET` and `HEAD`) and 1 second, for patch A8 |
| `counts()` | `{no_turn, no_place, faults}` |

Both waits use up `time_left()`. When it runs out, the request is not claimed: it is answered 503, empty,
`connection: close`, and the front door sends its copy. An edited conversation is then marked broken, `deadline`:
`conversation_plan.gave_up(body, headers)` for a turn (no plan is in the scope yet, so it is found by its key, on
`/v1/messages` and `/v1/chat/completions` only), `conversation_plan.broken("deadline")` for a place.

## When nothing waits and nothing is refused

The line and the places exist only for a request the front door can take back: it has `x-cheaper-rid` and
`CHEAPER_FRONT_URL` is set. Without a front door there is nobody to send a copy, so this module is not used at all.
`gateway.js` sets it for the engine behind a front door (T028, `front-door.md`), so this now acts on a default
gateway; with `CHEAPER_FRONT_DOOR=0` it changes no request.

A body over 64 MB is not refused either, because the front door keeps no copy of it. A fault inside `room.py` is
counted and the request goes on without a turn or a place.

## Choices the contract left open

- A turn still held 800 ms after it was given ends by itself, so a handler that never reaches a provider cannot stop
  the line.
- A `GET` to a provider (model discovery) ends the turn, although it takes no place and no claim.
- A side call gives the turn up and asks for it again afterwards. It is claimed by then, so without a turn in time it
  goes on all the same.
- A tail call takes no place: the answer has started and the 20 spare connections are not counted.
- With fewer than two open files for each place, the places are `files / 2`, and the reserve is at most half of them.
  The engine asks for 2,048 files, at the first use of a place or of `client_limits()`.
- A new conversation counts as not edited, also while its first request waits, and so does one without a session id.

## Not done here, and known limits

- Patch A8 (T092) is applied (below), so a claimed request no longer waits inside the client.
- `/healthz` does not report `places` yet, nor a lowered number of places (patch A6, `app.py`).
- The front door also drops copies when 128 MB of them are held at once. The engine cannot know that, so a request
  refused in that state would get the 503 itself.
- At `time_left()` zero, a request that has its turn still goes through the engine. Skipping its features is the stage
  deadline's work (lane B, `more_layers`), not this module's.
- No real provider, front door or Claude Code session. The added time per request is not measured.

## Patch A8 (T092): the client's connections

`app-seams-a8.patch`, **applied to `app.py` 2026-12-24** on the owner's yes (board, decision log). It changes the
statement that makes the shared client:

| Setting | Before | With A8 |
|---|---|---|
| Connections, and kept alive | 100 (the library's) | `room.places()["total"] + 20`, 420 when the system allows the files |
| Wait for a free connection | 600 s | `room.POOL_WAIT_S`, 1 s |

`room` has no start function. `client_limits()`, called where the client is made, is its start: it raises the number of
files the engine may open (2,048 when allowed) and fits the places. It now runs when `app` is imported.

**What changes without a front door** (today's gateway, where no place is taken): requests in flight can reach 420
instead of 100, and one beyond that fails after 1 second instead of waiting. The client gets the gateway's 504,
`x-cheaper-upstream-error: timeout` (`_upstream_unavailable`). A `GET` with its own `timeout=` (catalog, price lists,
and discovery without patch A3) waits that long for a connection instead of 1 second.

**Tests** (`test_app_seams.py`; they skip on a tree without the patch): a gateway started with 256 open files, the
number a macOS login service gets, holds 150 answers and sends one more at once; the module's own client holds every
place and 20 more and then raises `PoolTimeout`; with every place taken, nothing is claimed and the answer is a 503 in
under 1.1 seconds (this one passes without A8 too: it is `room.py`'s own behaviour). The list of every use of the
client runs on every tree.

## Affects

`request_scope.py` imports `room`. `conversation_plan.py` already read `room.short()` and gains `gave_up`. No change to
`app.py`, `router.py`, the dashboard, or any feature.

## Tests

`cli/assets/gateway/tests/test_room.py`: every case under *Room* in the contract, through the real middleware with a
stand-in claims port and provider, and one over a loopback server with the client's limits. Mutation check, each on a
copy of the module (heavy-run, remote):

| Taken away | Named tests that fail |
|---|---|
| Edited first | `test_the_edited_request_that_arrives_last_gets_the_next_place`, `test_an_edited_request_that_arrives_last_goes_first`, `test_short_when_an_edited_one_waits` |
| The last 40 places (open to everyone) | `test_the_last_40_places_are_for_edited_conversations_only_and_400_are_all` |
| A `GET` ending the turn | `test_a_get_to_the_provider_ends_the_turn` |
| Giving a place back | `test_a_place_comes_back_after_the_client_leaves` and four more |
| The end of an overdue turn | `test_a_turn_held_past_its_deadline_ends_by_itself` |
