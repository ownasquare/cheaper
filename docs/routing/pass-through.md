# What passes through unchanged, and what happens when Cheaper fails

Spec 007 T043 (FR-015, FR-032, A17, A18) and the pass-through part of spec 002 T033 (plan item A4).
Source: `cli/assets/gateway/app/app.py`. Tests: `cli/assets/gateway/tests/test_loss_answer.py`,
`test_loss_own_fault.py`, with the shared stand-in `loss_wire.py`. Owner directed, 2026-12-24.

## Why

Cheaper must never make things worse. Before this change, against a local stand-in provider:

- an answer the provider had compressed was unpacked by the gateway and still labelled `gzip`, so
  `httpx` and Node's `fetch` could not read it (whether the real providers compress such answers is
  unverified);
- a fault in Cheaper's own code (model choice, model list, a body that is not an object) returned
  500 and sent nothing;
- the address query was dropped on the routed paths, the second of two equal headers was lost, and a
  bypassed or catch-all stream arrived only when it had ended.

## The rules now

- An answer handed on unpacked has no `content-encoding`. A stream relays the provider's raw bytes
  and keeps its label.
- A fault before the send sends the client's own bytes and headers once, records nothing in the
  routing ledger, and counts `own_fault` in the layer counters (`GET /api/v1/layers`). A fault after
  the send is raised as before: a request is never sent twice.
- Bypass, unparsed bodies, Meta-named requests with no route, provider mounts and the catch-all all
  go through `_relay`: nothing of Cheaper's is in between, a stream arrives piece by piece, and an
  unreachable provider is a 502 or 504 in the provider's error shape, not a 500.
- The query goes on as written, without `token`. The Meta route is another provider and gets none.
- A header sent twice leaves twice. Inside the gateway the two values are joined with a comma, so
  layers see both.
- `HEAD` passes through the catch-all. A local route that only answers `GET` (`/healthz`, `/dashboard`)
  has no `HEAD` of its own, so `HEAD` on it now goes to the provider where it used to get 405.
- With the bypass, request headers are still limited to the forwarding allowlist (no cookie, no local
  token), so it is exact for bytes and query, not for every header.

## Not covered

No real provider was called. A fault after a request has left still gives an error. The rest is
listed under "Spec 002 T033" below.

## Spec 002 T033: FR-011 and FR-071, line by line (2026-12-25)

**Why.** A gateway that changes an error, drops a limit header or swallows a `ping` makes Claude Code
behave differently with Cheaper than without it, and one that hands a login to the wrong company or
writes it down is a security fault. Spec 002 FR-011 and FR-071; also FR-068 (tool-use ids and the
safety check's fields). Test: `cli/assets/gateway/tests/test_transparency.py`, two stand-in providers on
real sockets (`loss_wire.py` starts the gateway), made-up logins and keys only.

Most of plan item A4 had landed with spec 007 T043 (above). T033 found two more faults in `app.py`:

1. `HEAD` on a provider mount (`/openrouter/v1/...` and the rest) matched only the catch-all, so it
   went to Anthropic with that provider's key. The mount now takes `HEAD`.
2. A `HEAD` answer left with `content-length: 0` in place of the provider's value.

"Relayed" paths hand on the client's own bytes: bypass, unparsed bodies, `count_tokens`, the
catch-all, the mounts' other routes. "Routed" paths (`/v1/messages`, `/v1/chat/completions`, the
mounts' chat) read the body as JSON and write it again when they change the model; `/v1/messages`
always writes it again.

| FR-011 and FR-071 say | Where in `app.py` | Test in `test_transparency.py` |
|---|---|---|
| Provider errors and status codes | `_relay`, `_forward` | `test_provider_errors_keep_status_body_and_retry_and_limit_headers` |
| Retry and rate-limit headers | `_answer_headers`, `_HOP_BY_HOP` | the same; streamed answers in `test_a_stream_keeps_its_pings_and_hands_them_on_at_once` |
| Streaming keep-alives | `pieces` in `_relay`, `body_iter` in `_forward` | `test_a_stream_keeps_its_pings_and_hands_them_on_at_once` |
| Every `anthropic-*` header | `_FWD_PREFIXES`, `_as_sent` | `test_anthropic_headers_and_the_query_go_on` |
| Unknown body fields, `safeguards`, tool-use ids | `_relay` (bytes), routed handlers (parsed JSON equal) | `test_relayed_bytes_are_exact_both_ways`, `test_a_routed_request_keeps_unknown_fields_safeguards_and_tool_ids` |
| `safeguard_results` and tool-use ids in the answer | `_forward`, `_relay` | the same two (answer bytes equal), and the stream test |
| The address query without `token` | `_with_query` | `test_anthropic_headers_and_the_query_go_on` |
| `HEAD /api/hello` | `passthrough`, `_register_provider_routes` | `test_head_is_answered_by_that_paths_provider_as_it_stands` |
| A provider that hangs up | `_upstream_unavailable`; a cut stream stays cut | `test_a_provider_that_hangs_up_is_a_502_and_nothing_is_sent_twice`, `test_a_stream_cut_off_stays_cut_off` |
| Login and key unchanged, only to their provider, in no file, log or error text | `_fwd_headers`, the routes | `test_a_login_and_a_key_reach_only_their_provider_and_are_written_nowhere` |

Where "unchanged" has a limit:

- On routed paths the body is equal as JSON, not byte for byte, and the model may differ (that is the
  routing). Byte-exact forwarding in observe mode is spec 002 T034.
- An answer the provider compressed is handed on unpacked (see above).
- The opt-in quota fallback to another provider may answer in place of a quota error.

**Results.** At `f0b76275`, `test_transparency.py`, `test_loss_answer.py`, `test_loss_own_fault.py`,
`test_app.py`, `test_app_seams.py`, `test_providers.py`, `test_auth.py` and `test_forward_usage.py`:
302 passed, 1 expected failure (the cell below), on one Mac. Nine changes to a copy of `app.py` each
turned a named test red: no `HEAD` on the mounts, `HEAD` length dropped, `token` kept, `anthropic-`
headers dropped, `retry-after` dropped (buffered and streamed), the login written to a log, and a cut
stream swallowed (in `_relay` and in `_forward`).

**Not met yet, one cell:** a stream cut off by the provider, with the bypass header on `/v1/messages`
or `/v1/chat/completions`. `attribution.AttributionMiddleware` runs the app inside its own `try` on the
bypass, so a fault there is swallowed and the app is run a second time; that second run waits for a body
already read, and the client waits for ever instead of seeing the stream break (seen for the stream on
`/v1/messages`; the chat route and a fault before the first byte are read from the code). The file
belongs to the attribution lane (plan.md, lane I), so the fix is handed over as
`pass-through-attribution.patch`, which also removes the expected-failure mark from the test. Tried on a
copy: `test_transparency.py`, `test_attribution_capture.py`, `test_admin_cors_security.py` and
`test_loss_answer.py`, 154 passed.

Not covered, found here and left for the front door's owner: the engine's catch-all sends **every**
other path to Anthropic, so an OpenAI client that asks this gateway for `/v1/models` or
`/v1/responses` sends its OpenAI key to Anthropic. The front-door contract chooses a provider for
such a path ("Which provider"); the engine does not. Changing it is a routing decision. FR-071 is
therefore met for the paths in the table, not for these. No real provider, login or Claude Code
session was used.
