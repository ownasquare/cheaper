# Mistral routing: fingerprints, lifecycle dates, harness cells, and what the brief got wrong

Date: 2026-12-20. Branch: `wt/mistral-routing` (off `origin/dev` 92559ba). Status: implemented
and tested locally; **not deployed, not merged to `dev`, and not wired into the gateway**
(see "Practical reach").

## What changed

| File | Change |
| --- | --- |
| `cli/assets/gateway/app/fingerprints_mistral.py` (new) | Per-model fingerprints (effort levels, default, context, status), the vendor's deprecation calendar with a date-aware `lifecycle()` and `warn_if_deprecated()`, per-(model, harness) score cells, the plan-billing predicate `billing_basis()`, and a **suggested, inactive** tier map. |
| `cli/assets/gateway/tests/test_router_mistral_parity.py` (new) | One test group per scenario in the brief, plus table-shape checks. |

`router.py`, `app.py`, `models.js`, `pricing.{js,py}` and `model_prices.json` are **not touched**.

## Why this shape

The brief asked for a `fingerprints_mistral.py` "consistent with" seven sibling modules and for
`router.py` to gain a vendor-dispatch layer. On `origin/dev` only `fingerprints_grok.py` exists;
the Claude/Codex/DeepSeek modules and a rewritten dispatch live on unmerged branches
(`wt/deepseek-routing`, `wt/router-v2-codex`), and Kimi, Qwen and Gemini have none anywhere. The
Grok module is the one that landed, and it did so with **no change to `router.py`**: `decide()`
is already vendor-neutral (the vendor guard plus a catalogue-driven map), so there was nothing to
dispatch. Mistral follows that precedent. It also avoids a second reason to leave `router.py`
alone: `cli/src/peek/classify.js` is a port of it and `check-policy-parity.js` gates the pair.

The catalogue was deliberately untouched **by this change**. `wt/catalog-refresh` (7 commits,
unmerged, another session) rewrites the same `models.js` region and re-pins the figures the tests
assert. It already adds `mistral-large-4` as a **quarantined** row and records that the deprecated
Mistral targets "stay the targets until `mistral-large-4` is reviewed for routing". Adding Mistral
rows here would have conflicted with it and decided that review on its behalf.
**Superseded the same day:** the owner made that decision, and the re-point is done in a follow-up
change stacked on that branch: see `2026-12-20-mistral-route-targets.md`.

## Where the brief and the vendor docs disagree (docs win)

Read 2026-12-20 on docs.mistral.ai (page names are in the module docstring). Each row is pinned
by a named test.

| Brief | Vendor docs | Handled |
| --- | --- | --- |
| Flash thinking levels "low / high / max" | **Not documented** for Flash or Nano. The reasoning page lists Small 4, Medium 3.5, Large 4 and GLM models. | No effort table for the 5-series. Fingerprint marked `unverified=("efforts","default_effort")`; every rule answers "no claim". |
| "Route max for architecture work" | Large 4 **"does not accept none, minimal, xhigh, or max"**; it takes low/medium/high, default high. | `max` is never recommended for any model (`test_max_is_never_recommended_for_any_fingerprinted_model`). |
| Medium 3.5 is "the recommended replacement for agentic coding" | Medium 3.5 has been **deprecated since 2026-10-31**: "Use Mistral Large 4". Large 3 is deprecated too (retires 2027-04-30). | Recorded as deprecated, replacement Large 4. |
| Devstral 2 "deprecated since May" | Deprecated 2026-05-22 and **retired 2026-07-31**: already gone. | `lifecycle()` returns `retired`. |
| Codestral `codestral-2508` deprecated | Deprecated 2026-11-30, retirement 2026-12-31, **no replacement named**. | `lifecycle()` returns `deprecated` today, `retired` after 2026-12-31. The boundary day is not pinned: the table does not say whether it is the first retired day. |
| Large 4 context 1M, $0.70 / $2.10, cached $0.07 | Matches. Id is `mistral-large-4-0` (reasoning page also uses `mistral-large-4`). | Fingerprint only; prices stay in the catalogue. |
| Flash $0.21 / $0.60 (cached $0.025), Nano $0.105 / $0.30 (cached $0.0125), 1M context, 2026-12-17 | Matches the pricing page and release note. Both are **Public Preview**. | Fingerprint only. Not priced (see below). |
| "Vibe Pro $14.99/month includes Flash and Nano" | **Not found.** Pages name Free / Pro / Teams plans, give no price, and say Medium 3.5 "isn't included in Free or Pro". | `VIBE_PLAN_MODELS` is labelled unverified; the predicate defaults to "API cost applies". |
| Vibe CLI default is Large 4 | "the built-in Mistral Large 4 without the catalog". | Not encoded (nothing here depends on it). |
| Benchmarks: 77% monorepo, Surge AI 68% / 64% win rates, Terminal-Bench 43 vs 28.3 | Not on any Mistral page. Mistral's own eval or third party. | Used only as labelled, `verified=False` harness cells; never to rank models. |
| Medium 3.5 price $1.50 / $7.50 | Not on the pricing page read (the catalogue already holds it). | Left to the catalogue. |
| Batch API 50% off; EU data residency | **Not read.** I did not fetch those pages. | Not implemented. |

## What the module does

* `fingerprint_for(id)`: exact id or listed alias, `mistralai/` prefix stripped. **Floating
  aliases (`mistral-large`, `*-latest`) are deliberately unmapped**: they move to a newer model
  without notice. Deprecated ids (`devstral-2`, `codestral`) are absent from the table.
* `advise_effort(id, requested=)`: a **validator**, not an optimiser. It keeps a level the model
  accepts, reports the vendor default, refuses to endorse a level the vendor says is rejected, and
  never raises or lowers one. The brief's rule to pick a cheaper level has no verified evidence
  behind it (the only figures are third-party and for a level set Mistral does not document), and
  the consent rule in `router.py` makes effort a ceiling.
* `lifecycle(id, today)` / `warn_if_deprecated(id, today)`: date-aware; emits `DeprecationWarning`
  for a deprecated or retired id and nothing for a current or unknown one. `unknown` is not
  `current`.
* `harness_score(model, harness)`: a score belongs to a (model, harness) pair and is returned for
  that pair only. A different harness, a sibling model or an unknown pair returns `None`, never a
  neighbour's number. The CLI has no Vibe adapter, so `vibe-cli` is introduced here only.
* `billing_basis(model, surface=, vibe_plan_active=)`: `api_cost_applies=False` only for an active
  plan, on the Vibe surface, for a model on the unverified list. **Not wired to any ledger**:
  changing what counts as a saving belongs to the savings-truth work, not to a fingerprint file.
* `SUGGESTED_ROUTE_MAP` (nano / flash / large-4-0): a reversible default that nothing reads.
  **Removed in the follow-up change**: the owner approved that map, it is now the shipped route
  target, and the module reads it from `pricing.ROUTE_TARGETS` instead of keeping a copy.
  `suggested_route_blockers()` became `route_map_blockers()`.

## Practical reach, stated plainly

Nothing in the gateway imports this module. It changes no routing decision and no reported
number today. What it gives you is a tested, labelled place for the Mistral facts the router and
catalogue do not hold, so that wiring them later is a small step rather than a research project.

*As written when this change landed (the follow-up now prices all three ids and the map is the
shipped one; `route_map_blockers()` is empty):* **the suggested map was not safe to switch on**,
and `suggested_route_blockers()` said why. The
router's dollar ceiling treats an unpriceable model as "no ceiling" (`_unit_cost` is `None`). On
this base `mistral-5-flash`, `mistral-5-nano` and `mistral-large-4-0` are all unpriceable, so a
caller who named a cheaper model could be served a dearer unpriced one with the money invariant
silently off. `test_suggested_map_blockers_are_exactly_the_ids_with_no_dollar_ceiling` pins that
property. Separately, the **current** Mistral route targets in the catalogue are
`ministral-3-8b` / `mistral-medium-3.5` / `mistral-large-3`, two of which Mistral now lists as
deprecated.

## Not implemented

* **Cross-vendor ranking** ("route Flash ahead of Kimi K3.1 Pro and DeepSeek V4.1 Flash").
  `decide()`'s vendor guard refuses cross-vendor substitution by design, and the comparison rests
  on third-party win rates that are not reproducible here. Not a ranking either.
* **"Max when retry history shows low/high failing."** The gateway has no retry store, and `max`
  is a value Large 4 rejects and Flash is not documented to accept. Same gap the Grok doc records.
* **Catalogue rows and route-target changes** for Flash, Nano and Large 4 (see above).
* **`app.py` wiring, `ROUTER_*` env switches, and the three open questions in the brief.** Defaults
  taken so nothing blocks: per-vendor effort enums (not a unified axis), plan detection as an
  explicit argument (not auto-detected from the Vibe environment), and EU residency left as a
  soft preference that is not implemented. Each is a one-line change to revisit.
* **Batch pricing and EU residency**: the pages were not read.

## Validation

Selected by blast radius. Derived list: the new parity file; `test_router.py` (imports the same
`router` and `pricing`); `test_router_grok_parity.py` (nearest sibling, same pattern). No existing
file changed, so no importer of a changed file exists; the JS gates (`sync-prices.js --check`,
`check-policy-parity.js`, `peek.test.js`, `catalog.test.js`) read files this change does not touch
and were **not run**. Explicit paths, through heavy-run, no full suite, no Cypress.

| Check | Result |
| --- | --- |
| `pytest` `test_router_mistral_parity.py` `test_router.py` `test_router_grok_parity.py` | **179 passed, 2 skipped, 0 failed** (`PYTEST_EXIT=0`, read from pytest itself). 52 passed + 1 skipped are in the new file. |
| Retest after `origin/dev` moved (Meta routing landed, +213 lines in `router.py`; merged as `a64fbc8`) | Same three files plus `test_router_meta_parity.py`: **244 passed, 2 skipped, 0 failed** (`PYTEST_EXIT=0`). |
| The two skips | Mine: `mistral-5-flash`, `mistral-5-nano`, `mistral-large-4-0` are not priceable in this catalogue. Grok's: `grok-4.7`, waiting on the same catalogue refresh. Both are named in the skip text. |

**A first run was void and is not counted.** It was sent to a remote machine whose Python has no
pytest (`No module named pytest`, heavy-run exit 1), and a `| tail` on the command hid that
status, so the background task reported exit 0 having run zero tests. The recorded run above was
re-run on this Mac (`--local`, reason logged) with no pipe, and its result is the pytest summary
line, not the task's exit code.

Red-green-red (mutate the line the test reads, confirm the NAMED test goes red, restore, confirm
the module is byte-identical to the commit and green). 11 mutants, 11 caught:

| Mutant | Named test that went red |
| --- | --- |
| `rejects` branch disabled | `test_large_4_does_not_endorse_a_level_the_vendor_says_it_rejects` (all 4 cases) |
| harness lookup falls back to the Claude Code cell | `test_a_harness_with_no_cell_gets_no_score_not_a_neighbours` |
| Vibe cell given the Claude Code score | `test_the_same_model_has_a_different_score_in_each_harness` (+1) |
| `retired` never returned | `test_devstral_2_is_already_retired_not_merely_deprecated` (+2) |
| billing ignores the surface | `test_the_same_call_off_the_vibe_surface_keeps_api_cost` |
| Medium 3.5 added to the plan list | `test_medium_3_5_is_not_on_the_plan_list` |
| fingerprint lookup becomes a prefix match | `test_alias_and_prefix_resolve_but_floating_aliases_do_not` |
| nano tier points at flash | `test_suggested_map_sends_quiet_work_to_nano_moderate_to_flash_hard_to_large_4` (+1) |
| blockers always empty | `test_suggested_map_blockers_are_exactly_the_ids_with_no_dollar_ceiling` |
| deprecation warns as `UserWarning` | `test_referencing_a_deprecated_id_raises_a_deprecation_warning` (all 4 cases) |
| Flash given an invented `low/high/max` table | `test_flash_and_nano_carry_no_invented_effort_table` (+2) |

The first mutation run reported two of these as "not red". That was the script comparing a bare
name against a parametrized id (`name[max]`); the failing ids showed every case of the named
test red. The script was fixed and re-run, and the table above is the second run.

Not run / not established: the rest of `cli/test` and `cli/assets/gateway/tests` (selection, not
a baseline), Playwright, and any live call to Mistral. The `reasoning_effort` field has never
been sent to a Mistral endpoint by this repo.

## Status

Committed on `wt/mistral-routing`. Not deployed; this repo's gateway has no hosted-dev surface
beyond the local package, so hosted proof is N/A. Follow-ups: (1) **done** in
`2026-12-20-mistral-route-targets.md` (rows added, targets re-pointed; pending its own landing
behind `wt/catalog-refresh`); (2) **done**, same document; (3) read the Mistral batch and
data-residency pages before encoding either; (4) send one real call with `reasoning_effort` to
Flash to learn its accepted levels.
