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

No real provider was called. The rest of spec 002 T033 (`test_transparency.py`, the line-by-line
FR-011 check, FR-071) is not done. A fault after a request has left still gives an error.
