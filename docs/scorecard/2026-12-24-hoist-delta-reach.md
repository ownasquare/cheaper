# Can `hoist` and `delta` act on Claude Code requests? (spec 002, T013)

**Answer: no.** On the lab's Claude Code conversations neither feature acted on any request, with or without a session
id. The reason is not the one `research.md` section 4 expected first. Measured at `3b922edf` plus the probe itself,
2026-12-24, on made-up conversations against the strict stand-in provider. No real provider, key or transcript. Run again
at the landed commit `146c1bfc`: the same totals in every arm, at both sizes.

## How it was measured

`scripts/scorecard/reach_probe.py` sends each shape of `workloads.py` through a sandbox gateway with `hoist` and
`delta` on, and records one outcome per request and feature. A run stops if a request has no outcome, the gateway
reports a fault of its own, the provider refuses a request, or the counts of requests sent, seen and forwarded differ.
None stopped. The product's code is not changed; the probe loads it and watches it.

```
python3 scripts/scorecard/reach_probe.py          # 12 turns, 32k tokens (109 requests per arm)
python3 scripts/scorecard/reach_probe.py --full   # 40 turns, 256k tokens (361 requests per arm)
```

Arms:

- `today`: the requests as the lab makes them, no session id added. `CHEAPER_CLAUDE_SESSION_KEY` off (its default).
- `session`: `CHEAPER_CLAUDE_SESSION_KEY=1`, the product's own way to key on Claude Code's id. `anthropic_plain` and
  `openai_chat` have no id of their own and get a made-up `x-session-id`.
- `today_no_edits`, `session_no_edits`: **lab only**. The same two, with the body's `context_management` removed, to see
  what the features themselves would answer. Claude Code sends that field, so these two arms do not describe it.

`acted` means the request was changed. Every number is requests; `hoist` and `delta` had the same count unless both
are shown.

## Counts, default size

| Shape | Requests | `today` | `session` | `today_no_edits` | `session_no_edits` |
|---|---|---|---|---|---|
| `claude_main` | 12 | trim_active 12 | trim_active 12 | no_session 12 | client_has_breakpoints 11, first_call 1 |
| `claude_agent` | 12 | trim_active 12 | trim_active 12 | no_session 12 | client_has_breakpoints 11, first_call 1 |
| `claude_two_agents` | 24 | trim_active 24 | trim_active 24 | no_session 24 | client_has_breakpoints 22, first_call 2 |
| `claude_compacted` | 12 | trim_active 12 | trim_active 12 | no_session 12 | client_has_breakpoints 11, first_call 1 |
| `claude_late` | 12 | trim_active 12 | trim_active 12 | no_session 12 | client_has_breakpoints 11, first_call 1 |
| `claude_small` | 1 | no_session 1 | first_call 1 | no_session 1 | first_call 1 |
| `claude_check` | 12 | no_session 12 | below_min_cacheable 11, first_call 1 | no_session 12 | below_min_cacheable 11, first_call 1 |
| `anthropic_plain` | 12 | no_session 12 | **acted 11**, first_call 1 | no_session 12 | **acted 11**, first_call 1 |
| `openai_chat` | 12 | not_run_on_route 12 | not_run_on_route 12 | not_run_on_route 12 | not_run_on_route 12 |

Totals per feature, of 109:

| Arm | Outcomes |
|---|---|
| `today` | trim_active 72, no_session 25, not_run_on_route 12, acted 0 |
| `session` | trim_active 72, below_min_cacheable 11, acted 11, first_call 3, not_run_on_route 12 |
| `today_no_edits` | no_session 97, not_run_on_route 12, acted 0 |
| `session_no_edits` | client_has_breakpoints 66, below_min_cacheable 11, acted 11, first_call 9, not_run_on_route 12 |

## Counts, full size

The same pattern at 40 turns and 256k. Totals per feature, of 361:

| Arm | Outcomes |
|---|---|
| `today` | trim_active 240, no_session 81, not_run_on_route 40 |
| `session` | trim_active 240, below_min_cacheable 39, acted 39, first_call 3, not_run_on_route 40 |
| `today_no_edits` | no_session 321, not_run_on_route 40 |
| `session_no_edits`, hoist | client_has_breakpoints 234, below_min_cacheable 39, acted 39, first_call 9, not_run_on_route 40 |
| `session_no_edits`, delta | client_has_breakpoints 233, delta_over_half 1, below_min_cacheable 39, acted 39, first_call 9, not_run_on_route 40 |

The one `delta_over_half` is in `claude_compacted`, at the request where the messages start again.

## What `research.md` section 4 said, and what the counts show

| Section 4 | Result |
|---|---|
| Expected zero applications on Claude Code | **Confirmed**: 0 on all seven `claude_*` shapes in `today` and `session` |
| First reason today is `no_session` | **Corrected.** A request with `context_management` never reaches either feature: the stage stands both down as `trim_active` (`more_layers.py:346`), before any session id is looked at. It fires on the client's own field, although Cheaper's trim is off. Five of the seven Claude shapes carry it, as does the one observed run of Claude Code (`lab-conversations.md`). `no_session` is the answer only for the two without it (`claude_small`, `claude_check`) |
| `app.py` reads `x-session-id` only and does not accept Claude Code's header | **Out of date.** `app.py:1323` calls `attribution.session_key`, which hashes `x-claude-code-session-id` and the agent id when `CHEAPER_CLAUDE_SESSION_KEY` is on. It is off by default |
| With the id fixed, both return `client_has_breakpoints` | **Confirmed only behind the first gate** (lab-only arm: 66 of 66 later requests of the five conversation shapes). A real Claude Code request does not get that far. So fixing the id alone changes nothing for it: there are two gates in front of the features' own rule, and the rule would still say no |
| Agents of one session would overwrite each other's state (inferred) | **Not so with the flag on**: the key includes the agent id, and `claude_two_agents` shows one `first_call` per agent |

So section 4's conclusion holds and is stronger: the profiles should not wait on these two for Claude Code.

## What else the counts show

- **A client with no cache markers of its own can use them**, if it sends `x-session-id` and speaks the Messages
  format: `anthropic_plain` acted on every request after the first, and the stand-in refused none. Whether Copilot,
  OpenCode or Pi send that header is **unverified**.
- **The Chat Completions route never runs them.** `app.py` calls the stage from `/v1/messages` only.
- **Auto mode's permission checks reach them with the id**, and are too short to mark
  (`below_min_cacheable`). This rests on the lab's made-up body for a check.

## Not verified

- What Claude Code sends beyond the one headless run in `lab-conversations.md`: an interactive or auto-mode request
  without `context_management` would reach the features. Sub-agent requests were not observed.
- Real savings, cost or cache reads. The stand-in's cache is simulated.
- `claude_small` and `claude_check` are one short made-up form each.

## Run again after patches A1 and A2 (spec 002 T017)

2026-12-24, on the tree that applies A1 and A2 (`cfeec2ad` plus A2), on `fmp-2022-1`: **no count changed**, in any arm,
at either size, for either feature (109 and 361 requests per arm). `test_reach_probe.py`: 5 passed. So the patches
move neither gate. A2 follows spec 003 R2, so `today` still gives the features no session.

## Test

`scripts/scorecard/tests/test_reach_probe.py`: a planted feature that never acts, in `hoist`'s place inside the gateway,
gives a full count of its one reason; the id reaches the features only in the session arms; a route without the stage
is told apart from a feature that did not act; a request with no outcome or with a gateway fault stops the run.
Turning off the plant and the session arm made three of the five tests fail.

## What else it touches

Nothing in the product imports the probe. It reads `cli/assets/gateway/app` and uses
`scripts/baseline/baseline_sandbox.py`, `strict_provider.py` and `workloads.py` as they are.
