# OpenAI fingerprints: effort axis, lifecycle status, Chat Completions blockers (2026-12-20)

Branch `feat/fingerprints-codex`, cut from `dev` at `06e1343`. New files:
`cli/assets/gateway/app/fingerprints_openai.py`, `cli/assets/gateway/tests/test_fingerprints_openai.py`.
Nothing existing was edited. (First written as `fingerprints_codex.py`; renamed because `origin/dev` gained a different module of that name, the router's vocabulary and rung ladder.) **The module is not wired into `app.py`** (same stance as
`fingerprints_mistral`), so this change cannot alter any routing decision or any request body.

## Why it exists

`router.decide()` rewrites `body["model"]` and nothing else. A caller's `reasoning_effort` therefore
rides along to whatever model the router picked, and the OpenAI effort axis is not uniform:

* `none` is a real level, the **default** on gpt-5.4 / gpt-5.4-mini / gpt-5.2 / gpt-5.1, and a
  **400** on gpt-6-astra (reasoning guide).
* `minimal` exists on gpt-5 only; `max` only on the gpt-5.6 and gpt-6 families; gpt-5-pro accepts
  `high` and nothing else; gpt-5.5-pro accepts medium/high/xhigh.
* The default differs per model (none / medium / high), and the guide says so in terms.

So a downgrade from gpt-5.6-sol to gpt-5.4-mini under `reasoning_effort: "max"` produces a
request the served model does not accept. `advise_effort` validates; `adapt_effort` can rewrite
one field, only when it is a documented rejection, only downward, only on a copy.

## What it deliberately does not do

* **No "quiet request, cheaper effort" rule.** No OpenAI benchmark was read, and the classifier that
  would trigger it is the regex cascade `router.py` documents as a measured coin flip. (The Grok
  module has such a rule only because it cites a measured benchmark.)
* **Never raises a level, never adds one.** When nothing accepted sits at or below the caller's
  level (`none` on gpt-6-astra, `low` on gpt-5.5-pro) the advice is `unsupported` and the body is
  left for the vendor to answer.
* No env flag, no `app.py` call site, no change to `ROUTE_TARGETS`.

## Findings worth acting on (not acted on here)

1. **The router's cheap OpenAI route target is labelled "Shut down" by the vendor.**
   `pricing.ROUTE_TARGETS["openai"]["haiku"] == "gpt-5-mini"`; its model page carries Status: Shut
   down. Twelve ids the router can serve on the openai map are Deprecated or Shut down:
   gpt-5-mini, gpt-5-nano, gpt-5, gpt-5-pro, o3, o4-mini, o3-mini (shut down); gpt-5.4-nano,
   gpt-5.1, gpt-4.1, gpt-4.1-mini, gpt-4o (deprecated). `route_target_lifecycle()` lists them. Only
   the status label was read, not a date, and what the API actually returns for a shut-down id
   was not tested. Whether to change the route map is a product decision; it is not made here.
   **Update 2026-12-21:** `dev` has since re-pointed the openai map to `gpt-5.6-luna` /
   `gpt-5.4` / `gpt-5.6-sol` (read from `pricing.ROUTE_TARGETS` after merging `origin/dev` into
   this branch), so the finding about the shipped cheap target is resolved. The test that pinned it
   is now a guard (no shipped openai target may be Shut down) plus a positive control that puts
   `gpt-5-mini` back and requires `route_target_lifecycle()` to name it. The other ids listed above
   are still labelled by the helper; whether any is still reachable through `ROUTE_CANDIDATES` was
   not re-checked here.
2. **Every Codex id's Chat Completions row says "Not supported"**, and the guide says Chat
   Completions does not support function calling on GPT-6 Astra. `chat_blockers()` reports both.
   Neither is a current route target (the catalogue holds no Codex id).
3. **Seven catalogue ids were not read**: gpt-5.4-pro, gpt-5.2-pro, gpt-4.1-nano, gpt-4o-mini, o1,
   o1-pro, o3-pro. `uncovered()` lists them; there is no fingerprint for them, so every rule answers
   "no claim".

## Provenance

Read 2026-12-20 on developers.openai.com (platform.openai.com 301-redirects there), by a delegated
reader whose report was folded into the table: every model page for the 28 ids in
`FINGERPRINTS`, `/api/docs/models/all` for status labels, and `/api/docs/guides/reasoning` for the
field names. Not found, hence `unverified` and never asserted: the effort list and default of
gpt-5-mini, gpt-5-nano, o3, o4-mini, o3-mini and five Codex ids; the default of gpt-5, gpt-6-astra,
gpt-5.3-codex, gpt-5.2-codex; whether gpt-4o is a reasoning model; any deprecation date. The
ordering `none < minimal < low < medium < high < xhigh < max` is inferred from the names.

## Validation

* `tests/test_fingerprints_openai.py`: 50 passed (table facts, validator rules, guards, blockers,
  catalogue cross-checks; every emptiness check has a non-empty companion).
* Mutation check on a scratch copy, five deliberate breaks, all caught by a named test: lower picks
  the lowest level; validator allowed to raise; `enabled` guard removed; gpt-5-mini relabelled
  active; a Codex id allowed on Chat Completions.
* A first draft of `uncovered()` read a nonexistent catalogue attribute, returned `[]`, and would
  have passed an `== []` assertion over seven uncovered ids; found by comparing against the catalogue
  and fixed (no blanket `except` remains in the catalogue readers).

## Next in the cycle (not here)

The retry-rate learning loop: record, per task signature, which model-plus-effort closed it in one
shot. The gateway cannot observe "closed in one shot" directly (it sees an HTTP status and usage, not
whether the user was satisfied), so it needs a stated proxy before any code, and wiring this module
into `app.py` (an opt-in flag, as `ROUTER_GROK_EFFORT_ROUTING` does) is a separate decision.
