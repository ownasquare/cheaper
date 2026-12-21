# Qwen: wiring `decide_qwen` into `app.py`

Follow-up to `2026-12-20-qwen-router.md` (PR #8, merged as `444af53`). One commit on
`origin/dev` `61ae9bd`. Labels: **observed** (a command was run and read), **unverified**.

## Decide-path ownership: this PR needs the owner's review

Alignment board hard rule 1: one owner for the decide function **and its callers**; other
threads submit patches and do not merge them. `app.py`'s `/v1/chat/completions` handler is a
caller of `decide()`. This change does not edit `decide()` or any line of its call path, but
it does add a branch inside that handler, next to the Kimi branch that was approved the same
way. **It is opened as a PR and is not merged by this thread.**

## What changed (`cli/assets/gateway/app/app.py`: +68 lines, 3 existing lines changed)

- `OPENAI_COMPAT_FAMILY=qwen` is accepted. The three changed lines are the `router` import
  (now also imports `decide_qwen`) and the two lines of the accepted-family check, which also
  keeps `moonshot` (observed: a test pins that Kimi's family and URL inference are unchanged).
- Qwen is **never inferred from the upstream URL.** Many hosts serve it; a URL pattern would
  route unrelated traffic.
- One `elif` in the handler, between Kimi's branch and the `decide()` branch (a pure
  insertion): `decide_qwen(body, CFG)`; a refused route returns HTTP 403 and is never
  forwarded; otherwise the decision joins the same tail every family shares (headers, ledger,
  forward).
- `ROUTER_QWEN_MODEL_MAP`: optional JSON `{router id: this host's id}`. Hosts spell the same
  weights differently and the ids in `fingerprints_qwen.MODELS` come from the task spec, so
  without it they go upstream as written. A bad value is ignored with a warning, never fatal;
  keys the router cannot emit are dropped; values are sanitised. It renames only what the
  router **chose**, never a passthrough.
- `OPENAI_MODEL_CHEAP/MID/TOP` are **refused at startup** on this route (as Kimi's are):
  `decide_qwen` picks its own models, so a pin would be silently ignored.
- README: the `OPENAI_COMPAT_FAMILY` row now lists `moonshot` and `qwen`; new
  `ROUTER_QWEN_MODEL_MAP` row. CHANGELOG: one Unreleased entry.

## What is deliberately not wired

| Input to `decide_qwen` | State | Why |
| --- | --- | --- |
| effort | emitted in the decision, **never written into the request** | no evidence yet of the wire field name for any Qwen host |
| provider | advisory only | the gateway forwards to ONE upstream, so it cannot dial the cheaper host |
| `quotes` | bundled spec table | no price feed exists in this repo |
| `plan` (Coding Plan) | none, so the route is always metered and never `refused` today | needs a source for plan usage counters and the harness |
| `attempt` | 0 | needs a retry signal from the client |
| `task_kind` | none, so a no-reasoning request is always treated as non-classification | the router cannot infer it |

The Anthropic `/v1/messages` route is unchanged: Qwen is served on the OpenAI-compatible route only.

## Evidence

- **observed:** same-base full gateway suite. Baseline at `61ae9bd`: `1834 passed, 7 xfailed`.
  With this change: `1860 passed, 7 xfailed` = baseline + 26, 0 failed.
- **observed:** `test_app_qwen_wiring.py` (26 cases) drives the real handler against a mock
  upstream and pins routing, the upgrade ceiling, open-weight keep, passthrough, effort never
  injected and the caller's own effort recorded as theirs, the model map, the 403 on a refused
  route, pin refusal, and that no other family reaches `decide_qwen`.
- **observed:** 12 single-line mutations of `app.py` (branch never taken, map ignored, map
  applied to a passthrough, refusal skipped, effort injected, family not accepted, family
  inferred from a URL, map not sanitised, pins accepted, `moonshot` dropped, foreign keys
  accepted, branch reachable from the OpenAI family): each turned a named test red; files
  restored byte-identical, control and post-restore `26 passed`, tree clean.
- **observed:** `check-policy-parity.js --check`: 234,720 decisions agree, no exclusions. `node --test` on
  `policy_parity`, `freshness`, `gateway`, `install`, `parity_gate_launcher`, `catalog`: 188 of 188.
- **observed:** two earlier instrument faults were found and fixed, not used as evidence: the sparse
  worktree lacked top-level `scripts/` (one test imports `scripts/traffic_analysis.py`), so the first
  baseline failed at collection and ran nothing.
- **observed:** an earlier first version (a separate `_chat_qwen` function) was built, 11/11
  mutation-checked, then replaced by the `elif` once Kimi's wiring landed on `dev`: it is a
  smaller diff and reuses the shared tail instead of duplicating it. Its numbers are not used.
- **unverified:** any real Qwen host accepting the ids; Linux and Windows CI for this PR.
- **not claimed:** savings. Qwen is unpriced in the catalog, so the ledger makes no dollar claim.

## Known behaviours to be aware of

- A passthrough is re-encoded like every other family's (the shared tail does
  `json.dumps(body)`); the semantics are identical, the bytes are not.
- The Meta quota-exhaustion fallback (opt-in, off by default) applies to this route exactly as
  it does to every other family on the shared tail.
- `x-router-reason` can contain "provider X is cheapest of N" text that the gateway cannot act on.
