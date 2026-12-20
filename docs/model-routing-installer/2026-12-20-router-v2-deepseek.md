# Router v2: DeepSeek fingerprints, peak-hour pricing and the effort dial

Branch `wt/deepseek-routing`, stacked on `wt/router-v2-codex` (068831b). Claims are labelled
**observed** (a command was run and read), **inferred**, or **unverified**.

## Why it is stacked, not on `dev`
The spec says "extend the vendor-dispatch layer" and "consistent with fingerprints_claude / codex /
grok / gemini / meta". **Observed:** `origin/dev` (8c9df97) has none of those modules; only
`wt/router-v2-codex` carries `fingerprints_claude.py`, `fingerprints_codex.py` and `decide(vendor=)`
(`git merge-base --is-ancestor 068831b origin/dev` -> not an ancestor). No grok, gemini or meta
fingerprint module exists on any branch or worktree, so DeepSeek is the second vendor after Codex, not
the sixth. This branch merges to `dev` only after `wt/router-v2-codex` does.

## What changed
- `cli/assets/gateway/app/fingerprints_deepseek.py` (new): `MODEL_FINGERPRINTS` for `deepseek-flash`
  and `deepseek-v4-pro`; `is_peak_now`, `next_offpeak`, `effective_price`; the effort dial
  (`EFFORT_PRESETS`, `dial_for`, `retry_plan`); `canonical_model_id` / `fingerprint_for_model`
  (prefix `deepseek-`, legacy aliases resolved); `score_for_harness`; cache-hit floor.
- `router.py` (additive only): builds `_DEEPSEEK_FP`, registers `deepseek` in `_FINGERPRINTS`,
  `VENDOR_TIERS`, `_RUNG_TO_TIER`, `_TIER_TO_RUNG`; adds `model_fingerprint(model_id)`.
- `app.py`: `/v1/chat/completions` passes `vendor="deepseek"` when `OPENAI_COMPAT_FAMILY == "deepseek"`
  (was `None`). xai / mistral are unchanged.
- `tests/test_fingerprints_deepseek.py` (new, 40 cases).

## Evidence
- **observed (vendor docs, fetched 2026-12-20, `api-docs.deepseek.com/quick_start/pricing`):** model names,
  peak windows (01-04 and 06-10 UTC, Mon-Fri, excluding Chinese public holidays), off-peak = half price,
  and every price in the table. They match the spec.
- **observed:** `pytest` over `test_fingerprints_deepseek`, `test_codex_routing`, `test_router`, `test_app`:
  180 passed. `node cli/scripts/check-policy-parity.js`: 153,900 decisions agree across both runtimes.
- **observed (mutations):** Pro score 14.1 -> 54.1 turns the inversion test red; making `retry_plan` return
  Pro turns the "never changes model" test red; both restored, 40 passed.
- **unverified:** the 1-100 reasoning dial (the docs show `reasoning_effort="high"` as a string; no numeric
  dial was seen), the Terminal-Bench scores, cost per task, the 97% cache-hit rate, and
  `CHINESE_HOLIDAYS_2026` (written from memory; `HOLIDAYS_VERIFIED = False`). None of the six is read by
  routing; only `retry_plan` uses the dial.

## Decisions the spec left open
1. **Effort presets.** Spec section 3 gives low 25 / medium 50 / high 75 / xhigh 90 / max 100; section 6 prints
   the test as "low-50-high-75-xhigh-90-max-100". Section 3 and section 5's "+25" agree, so section 3 is used.
2. **DeepSeek has no vocabulary of its own.** Its pattern lists are copies of Claude's (as Codex's are), so tier
   choice for DeepSeek traffic is unchanged; only the rung and emitted effort labels are new.
3. **"Do not modify router.py" read as "do not change existing behaviour".** The edit is additive; the
   tests pin Claude, Codex and xai decisions.

## Open: the Pro inversion is encoded, but the catalog still sends `opus` to Pro
`pricing.ROUTE_TARGETS["deepseek"]` maps haiku/sonnet -> `deepseek-v4-flash` and **opus -> `deepseek-v4-pro`**
(observed). A hard request on a DeepSeek route is therefore still escalated to Pro, which the spec says is
the weaker agentic-coding model. This is existing catalog behaviour, not changed here: the catalog is generated
from `cli/src/peek/models.js`. `fingerprints_deepseek.CODING_UPGRADE_OVER_FLASH = False` and
`preferred_model_for()` record the intent; nothing in `decide()` consults them yet. Needs an owner decision.

## Open: the catalog is stale for DeepSeek
`model_prices.json` (as_of 2026-09-09) prices `deepseek-v4-flash` at $0.14 / $0.28 and Pro at $0.435 / $0.87;
the vendor page now lists Flash $0.30 / $1.20 peak and Pro $1.32 / $3.96 peak. The catalog has no
`deepseek-flash` id: `pricing.is_priceable("deepseek-flash")` is False (observed), so a caller on that id gets
no dollar ceiling. Fix in `models.js` and regenerate (the catalog-refresh work), not by hand.

## Affected
`router.py` importers: `app.py`, `tests/test_router.py`, `tests/test_codex_routing.py`, `tests/test_app.py`,
`cli/scripts/check-policy-parity.js`. A new `.py` under `app/` is part of the gateway code hash and is copied by
`installGateway`.

## Not done
No retry loop exists in the repository, so `retry_plan` is a pure function with nothing calling it. Peak-hour
scheduling (`next_offpeak`) is a helper; nothing defers a request.
