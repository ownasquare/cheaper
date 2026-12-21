# Gemini: wiring `decide_gemini` into `app.py`

Follow-up to `2026-12-20-gemini-antigravity-router.md`. Labels: **observed** (a command was run and
read), **inferred**, **unverified**.

## Decide-path ownership: this PR needs the owner's review

Alignment board hard rule 1: one owner for the decide function **and its callers**; other threads
submit patches and do not merge them. `app.py`'s `/v1/chat/completions` handler is a caller of
`decide()`. This change does not edit `decide()` or any line of its call path; it adds one branch
inside that handler, next to the Kimi and Qwen branches, exactly as the Qwen PR #16 did. **It is
opened as a PR and is not merged by this thread.**

## What changed

- `cli/assets/gateway/app/app.py` (+77 lines, 2 existing lines changed): `OPENAI_COMPAT_FAMILY=google`
  is accepted (never inferred from the upstream URL); one `elif` in the handler calls
  `fingerprints_gemini.decide_gemini(body, CFG, GEMINI_CTX)`; tier pins are refused at startup on this
  route; `ROUTER_GEMINI_MODEL_MAP` renames what the router **chose** (never a passthrough);
  `ROUTER_GEMINI_CREDENTIAL` (`api` default | `antigravity`), `ROUTER_GEMINI_PLAN` and
  `ROUTER_GEMINI_API_FALLBACK` build the per-deployment context, deliberately unvalidated because
  `decide_gemini` passes an unknown credential or plan through with a reason.
- `cli/assets/gateway/app/fingerprints_gemini.py`: `FAMILY = "google"`, and **a vendor guard**:
  a request that names another vendor's model is passed through, never answered by a Gemini model.
- Tests: `test_app_gemini_wiring.py` (24, drives the real handler against a mock upstream) and 7 new
  cases in `test_router_gemini_parity.py`. README rows and a CHANGELOG entry.

## A defect this found in my own module (observed)

Before the guard, `decide_gemini` priced any catalog id, so a request naming `claude-opus-5` or
`gpt-5.6-sol` passed the spend ceiling and was **served `gemini-4-hydrogen`**. It was latent: the only
caller was `router.decide_for_vendor`, which dispatches only when the requested model is already in the
Google family. A route that calls `decide_gemini` directly (this PR, like Qwen's) would have switched
vendors silently. Probed on 7 ids before and after; the guard turns the Claude, OpenAI and Qwen ids into
passthroughs and leaves Gemini ids, the retired Argon alias and the Orchestrator alone.

## What is deliberately not wired

| Input | State | Why |
| --- | --- | --- |
| effort | emitted in the decision, **never written into the request**; the caller's own effort stands | the wire field and whether `xhigh` exists on the OpenAI-compatible Google endpoint are unverified |
| `THINKING_LEVEL_XHIGH` 400 retry and demotion | not observed | `retry_without_xhigh` exists and is tested; nothing calls it on a live response yet |
| Orchestrator handoff 400 fallback | not observed | same |
| context over Antigravity's 512K | no token estimate reaches it | needs a count of the request |
| Carbon weekly meter, task class | none supplied | no source for either |

The Anthropic `/v1/messages` route is unchanged. Nothing changes unless an operator sets
`OPENAI_COMPAT_FAMILY=google`.

## Evidence

- **observed:** `test_app_gemini_wiring.py` + `test_router_gemini_parity.py`: 79 passed. The 24
  gateway-test files that import `app`, plus the eight router-parity files: **1174 passed, 7 xfailed,
  0 failed** (heavy-run, `--local`).
- **observed:** 11 single-line mutations each turn a named test red: branch never taken, map ignored,
  map applied to a passthrough, family not accepted, family inferred from a URL, pins accepted, effort
  injected, every family reaching `decide_gemini`, context ignored, vendor guard removed, plan not
  normalised. Both files restored from backups and re-run green.
- **unverified:** any real Google host, the model ids and prices (the owner's spec figures), the
  `xhigh` wire name, CI on this PR.
