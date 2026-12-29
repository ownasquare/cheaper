# Release feature gate

`cli/assets/gateway/tests/test_release_feature_gate.py` (spec 005, T011, FR-006 and FR-007). It runs in the ordinary
gateway test suite, so a change that breaks a rule turns CI red.

## Why

No feature has a saving measured on real traffic. A feature that acts by default without one, or that can lose part
of what the model reads, must not reach a user, and a switch that does nothing must not be offered.

## Rules

"Acts" means the state a new user gets, read from `features.describe()` with no stored choice and an empty
environment, is `on`. `shadow` only watches and is allowed (`tool_diet` does so).

| Rule | Excused by |
|---|---|
| On by default, but the record in `layer_class.py` does not say `measured_real_traffic` | an entry in `feature-exceptions.json` |
| On by default, and the record does not say lossless (a missing record counts) | a proof pass from spec 007 only |
| Connected to nothing, but editable or not `off` | nothing |

A feature in `features.CLIENT_SIDE` acts in a harness plugin and rewrites no request, so the lossless rule does not
apply to it; the measured-saving rule still does.

## Proof passes

Spec 007 defines what a valid proof record is. None exist yet, so `PROOF_PASSES` in the test is empty. When 007 lands,
take the list from its records; do not type ids in by hand.

## Exceptions

`feature-exceptions.json` is a list with one entry, the idle-thread advisor (2026-12-29). An entry is exactly
`{"id": "...", "reason": "...", "owner_words": "...", "date": "YYYY-MM-DD"}`, with a real feature id and every value
filled in. It records the owner's decision; an agent does not add one without it.

## What it does not check

Whether a screen shows "not proven yet" beside such a feature (the second half of FR-007), and whether a profile a
user chooses switches features on. Both are choices or screens, not defaults.

## Affects

It reads the registry (`features.py`, `layer_catalog.py`, `layer_class.py`) and changes nothing. A new feature that
is off by default passes without any edit here.
