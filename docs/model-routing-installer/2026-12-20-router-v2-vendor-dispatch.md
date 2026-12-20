# Router v2: vendor dispatch, the (vendor, model, effort) triple, Codex fingerprints

Branch `wt/router-v2-codex` (the requested `fix/router-rubric-parity` is checked out in
another session's worktree and was not touched). Status of each claim below is labelled
**observed** (a command was run and read), **inferred**, or **unverified**.

## Commit 1 - dispatch layer (this section)

### What changed
- `cli/assets/gateway/app/fingerprints_claude.py` (new): the Claude pattern lists, moved
  verbatim out of `router.py` with their block comments. No pattern was edited by the move.
- `cli/assets/gateway/app/fingerprints_codex.py` (new): the OpenAI ladder
  (`mini, low, medium, high, codex`), the rung -> canonical-tier map, the per-task-class effort
  table, and (for now) copies of the Claude lists to be extended in commit 2.
- `router.py`: `Fingerprint` objects built per vendor; `VENDOR_TIERS`, `canonical_tier()`,
  `rung_for()`, `requested_effort()`, `choose_effort()`; `decide(..., vendor=None)`;
  `Decision` gained defaulted `vendor`, `rung`, `effort`. Old private names
  (`_STRONG_PATTERNS`, `_WEAK_GROUPS`, `_SONNET_PATTERNS`, `_MULTISTEP_PATTERNS`,
  `_RISK_CUE_PATTERN`, `_*_RES`) are re-exported because `cli/scripts/check-policy-parity.js`
  introspects them off the imported module.
- `app.py`: the `/v1/chat/completions` route passes `vendor="openai"` only when
  `OPENAI_COMPAT_FAMILY == "openai"`; `/v1/messages` and the xai/mistral/deepseek routes are unchanged.

### Why
The spec asks for capability-matched routing on Codex/OpenAI models with reasoning effort as an
independent axis. The existing router already routes OpenAI traffic through `decide(models=...)`
and refuses cross-vendor substitution (vendor guard); what it lacked was a vendor-specific
vocabulary and an effort value.

### Decisions the spec did not make for us
1. **Five rungs sit on three catalog models.** The price catalog (generated from
   `cli/src/peek/models.js`) holds no codex model; `gpt-5.2-codex` and `gpt-5.1-codex-high|medium|low`
   resolve to no tier and no price (**observed**: `model_tier()` -> `None`, `is_priceable()` -> `False`),
   which would silently disable the dollar ceiling for them. `-high/-medium/-low` are also effort
   levels, not model ids. The owner chose "map onto catalog ids" (2026-12-20): rungs are a label over
   `gpt-5-mini` / `gpt-5.4` / `gpt-5.6-sol`; `low` and `codex` are reserved and never emitted.
2. **`Decision.tier` stays canonical (`haiku|sonnet|opus`).** Metrics, `x-router-tier`, `pricing.model_tier`,
   `classify.js` and `OPENAI_MODELS` all speak that vocabulary; the vendor rung is carried in `Decision.rung`.
3. **Effort is emitted, never applied**, and never above the caller's requested effort (same no-upgrade
   rule as the tier ceiling). `_extract_effort` in `app.py` is documented measure-only; the body is not rewritten.

### Evidence
- **observed**: `pytest test_codex_routing.py test_router.py` -> 116 passed (heavy-run, local).
- **observed**: 100 default-vendor decisions (25 texts x 4 requested models) are identical between
  `origin/dev` `router.py` and this branch (`diffs: 0`).
- **unverified**: `check-policy-parity.js` and the JS test suite (run after commit 2).
- **not claimed**: any ranking improvement. `router.py`'s header records AUC 0.517/0.499 for the cascade
  and that added patterns were measured not to help; no OpenAI traffic corpus exists in this repo.

### Affected
`router.py` importers: `app.py`, `cli/scripts/check-policy-parity.js` (via Python), `tests/test_router.py`.
Every new `.py` in `app/` is automatically part of `_code_sha` / `freshness.js` `GATEWAY_CODE` and is
copied by `installGateway` (directory copy).
