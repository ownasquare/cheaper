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
302 passed, 1 expected failure (the last cell below, since met), on one Mac. Nine changes to a copy of `app.py` each
turned a named test red: no `HEAD` on the mounts, `HEAD` length dropped, `token` kept, `anthropic-`
headers dropped, `retry-after` dropped (buffered and streamed), the login written to a log, and a cut
stream swallowed (in `_relay` and in `_forward`).

**The last cell, met 2026-12-25:** a stream cut off by the provider, with the bypass header on `/v1/messages` or
`/v1/chat/completions`. `attribution.AttributionMiddleware` ran the app inside its own `try` on the bypass, so a
fault there was swallowed and the app was run a second time; that run waited for a body already read, and the client
waited for ever. The app is now never run inside that `try`. Test: `test_a_stream_cut_off_stays_cut_off`, whose
expected-failure mark is gone.

## Which requests the catch-all may send to Anthropic (2026-12-25)

**Why.** The catch-all sent every path without a route of its own to Anthropic, with whatever key came with it. An
OpenAI client that asked this gateway for `/v1/models`, `/v1/responses` or `/v1/embeddings` gave its OpenAI key to
Anthropic (FR-071). Source: `_is_for_anthropic` and `passthrough` in `app.py`.

A request goes on to Anthropic, unchanged, when any of these is true:

- its path is `/v1/messages`, below it, or `/api/hello`;
- it has an `anthropic-*` header, or its `user-agent` starts with `claude-cli/` or `claude-code/`;
- it carries no key, or every key it carries starts with `sk-ant-`. Keys are looked for in `authorization`,
  `x-api-key`, `api-key` and the query (`key`, `api_key`, `api-key`, `apikey`, `access_token`).

Anything else gets a 503 `provider_unknown` with `x-should-retry: false`, and nothing is sent. It is not sent to the
OpenAI address instead: OpenAI, DeepSeek and Moonshot keys all start with `sk-`, so that would be a guess, and the
front-door contract says never to guess ("Which provider"). Every request that contract can place, the engine places
the same way. The engine lets more through (the second and third rule on any path), so that nothing of Claude Code's
is stopped. A tool that uses a key Cheaper does not know on such a path with Anthropic in mind must send
`anthropic-version`, which Anthropic's API asks for anyway.

**What Claude Code sends.** Claude Code 2.1.346 was run against a stand-in with a made-up login, API key and
company token, in print and interactive mode, for some 20 seconds each. It sent `POST /v1/messages?beta=true` and, with
model discovery on, `GET /v1/models?limit=1000`; all carried `anthropic-version`. That is a lower bound: other
features, versions and longer sessions may use other paths, which is why the rules above are wide.

Tests in `test_transparency.py`: `test_a_key_that_is_not_known_to_be_anthropics_goes_nowhere` (all 18 cases failed
before the change) and `test_what_claude_code_sends_on_other_paths_still_goes_to_anthropic` (passed before and after).
`test_app.py::test_the_proxy_never_forwards_the_dashboard_token_query_param` now sends `anthropic-version`: it asked
for `/v1/models` with a key and no sign of Anthropic.

**Results.** At `59a458b8`: `test_transparency.py` and eleven more gateway test files (answers, own faults, app, seams,
providers, auth, usage, attribution, session key, CORS), 382 passed, no expected failure, on one Mac. Eight changes to
a copy, one per rule above and the old bypass code, each turned a named test red.

Not covered: an OpenAI-style request without a key still goes to Anthropic, as before (there is no key to leak).
`/v1/chat/completions` goes to the configured OpenAI-style address whatever key it carries. No real provider or login
was used.
