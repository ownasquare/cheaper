# A feature that failed safety cannot be switched on (spec 002, T056)

## What and why

The scorecard's safety row (dimension 2) fails when the provider refused a later request or earlier text was changed.
Such a feature can break a conversation, so it is locked off until it passes
([spec.md](../../specs/002-feature-evaluation/spec.md), "Decision rule";
[contracts/scorecard.md](../../specs/002-feature-evaluation/contracts/scorecard.md)). T073 builds on this.

The code is in `cli/assets/gateway/app/features.py`. Which rows are locked is decided by `scorecard.is_locked`
([decision-rule.md](../scorecard/decision-rule.md)). A row that is missing is not locked.

**No scorecard data is shipped yet** (`build.py` is T053, the first run T054), so no feature is locked today and
behaviour is unchanged.

## What a lock does

| Where | Locked feature |
|---|---|
| `PUT /api/v1/features/<id>` with `on` (`set_state`) | Refused: `{"error": "failed_safety", "feature": "<id>"}`, nothing written |
| The same with `shadow`, `off` or `null` | Allowed |
| `on` from the environment, the default, or a choice made before the lock | Runs as `off`. The store file is not changed, so an earlier choice comes back when the check passes |
| `shadow` from any of those | Stays `shadow` |
| A savings profile | Left out: not applied, not listed in the option, not counted as waiting or capped, never "ready to apply". A snapshot taken before the lock is not rewritten by it |
| `GET /api/v1/features` | The row gains `lock_reason` (the sentence). Other rows are exactly as before. `editable`, `states` and `locked_by` are unchanged, so `shadow` can still be chosen |

Functions for other code: `features.locked_features()` (ids) and `features.lock_reason(id)` (the sentence or None).

## The data file and the layout assumed

`cli/assets/gateway/app/scorecard_data.json`, beside `features.py`; the npm package already includes `app/*.json`.
Its layout belongs to T053 and was not defined. `features.scorecard_rows` assumes:

```json
{"rows": [{"feature": "hoist", "dimensions": [{"id": 2, "state": "fail"}], "locked": true}]}
```

Each row is a `ScorecardRow` of [data-model.md](../../specs/002-feature-evaluation/data-model.md). Other top-level keys
are ignored. **If T053 writes another layout, no lock applies**: the gateway logs a warning and goes on.

An absent file means no lock. A file that cannot be read or has another shape also means no lock, with a warning in
the log (`cheaper.features`): a bad file never breaks a request. This is fail-open on purpose. The file is looked at
again after one second and read again only when it changed.

## Limits

- **HTTP status and sentence.** The refusal answers 400 with the code only, because `app.py` maps unknown codes to
  400. For 409 and the sentence, the owner of `app.py` adds `"failed_safety": 409` to `_FEATURE_ERRORS` and
  `"message": features.lock_reason(feature_id)` to the refusal body. Handed over with T073 in
  [app-seams-a7.patch](../routing/app-seams-a7.patch); not applied yet.
- **The dashboard** has no words for `failed_safety` yet, so it says "The change was not saved." and still shows the
  `On` button. `dashboard.html` belongs to T058 and T074.
- **Features read at gateway start** (`trim`, `terminate_shadow`, `grok_effort`, `meta_fallback`): the switch could
  not be written before and still cannot, but an `on` in the environment is read by `app.py` itself and is not held.
- **Plugin features** (`features.CLIENT_SIDE`, for example `rule_compact`): `on` is refused and no profile has them,
  but their hooks read the environment and the store themselves, so an `on` already there, or their default, still
  runs. The listing shows that true state beside `lock_reason`.
- **A running conversation** keeps what its plan says (`conversation_plan`, not changed here); the lock changes what a
  new conversation gets. Taking an edit away in the middle of a conversation can itself break it.

## Proof

Tests: the T056 block in `cli/assets/gateway/tests/test_features_api.py`. They were written first and **had not been
run when this was committed** (another thread runs all suites), so seeing them fail first was not observed. Both files
compile, and one-off scripts with made-up data files showed the refusal, shadow, the held environment value, the
kept default `shadow`, a junk file giving no lock, and a profile leaving a locked member out (applied before and after
the lock).

Affects: `layer_kit.layer_mode` and every other reader of `features.effective_env`, `describe` and `apply_profile`
(the features and layers routes, the dashboard and the profile command read these).

Neighbours to run with them: `test_features.py`, `test_profiles.py`, `test_profiles_store.py`, `test_profiles_api.py`,
`test_profile_transitions.py`, `test_layer_kit.py`, `test_more_layers_seam.py`, `test_scorecard.py`.
