# Per-feature evidence: the read side (fold, chats, timeline, bases, features list)

Branch `claude/feature-analytics-78805f`, 2026-12-21. Companion to `2026-12-21-attribution-capture.md` (what is
recorded) and `policy-v1.md` (how a verdict is reached). This file records what READS the recorded rows.

## Modules

| Module | Purpose | Tests |
| --- | --- | --- |
| `app/attribution_fold.py` | PURE. Folds `call_attr` rows into per-feature, per-stratum counts (mode, harness, served model, reasoning level, local day). Identity `seen = A + O_est + O_zero + N + S + E + M` holds for every cell. A truncated, fallback or corrupt row is excluded from every feature and counted once in the totals. An unknown skip reason can only BLOCK a verdict (`unclassified`), never inflate "did nothing". | `tests/test_attribution_fold.py` |
| `app/attribution_window.py` | PURE. The window grammar: `all`, `7d`, `30d`, `90d` (aligned to local days), `from` and `to` as `YYYY-MM-DD` or epoch seconds. | covered by the chats and report tests |
| `app/attribution_chats.py` | Chat spans (kick-off, first response, end, duration, calls, harness, models, efforts, features on and applied), the on/off timeline from the state log, and the basis catalog. No text of any kind. | `tests/test_attribution_chats.py` |

## Why a chat is derived, not stored

A chat is the group of calls that share the salted `chat` hash; a client that sends no session header gets an
INFERRED chat (a burst of calls from one harness with gaps under `CHEAPER_CHAT_GAP_S`, default 1800 s) and every
surface shows it with a tilde and the basis. Storing chat rows would add a second place the same facts could drift;
`call_attr` is the single source and the span is a read-time GROUP BY.

## Timing definitions (so they are not argued later)

`first_headers_ms` is the first call's time from arrival to response headers (what the harness experiences as time
to response start); `first_total_ms` is its time to the last relayed byte; chat end is the last call's arrival plus
its total time. All are gateway-side measurements of the proxied call. "Think time" is not measured by the gateway.

## Basis catalog

`bases_payload` returns the curated labels (gross, net, estimate, with a caveat) as a superset of the dashboard's
four-entry `LS_BASES`, plus every label actually seen in `layer_events` as an estimate with its raw name, so a layer
whose basis nobody described yet is visibly an estimate rather than missing.

## What is verified, what is not

Known-answer tests count each outcome by hand from synthetic rows. NOT verified: the fold over a ledger of real size
(the design measured 0.17 s over 137,749 synthetic rows; this code is not that probe), and any real traffic.
