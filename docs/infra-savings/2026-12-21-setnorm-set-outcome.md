# Set-normalization set: outcome (2026-12-21)

The dispatcher's record, written after all six lanes reported. Spec, survey and lane rules sit beside it
(`2026-12-21-setnorm-set-spec.md`, `-survey.md`, `-lane-rules.md`). **Observed** means I read it with `gh` or `git`;
**lane-reported** means a lane said it and I did not re-run it.

## Result

Every layer ended at a feasibility doc and, where it made sense, a shadow-only library. No layer is switched on.
No `layer_kit.LAYERS` name, no `Feature` row, no `app.py` change and no `apply_more` stage was added by any lane.

| # | Layer | PR | Verdict (lane-reported) | State (observed) |
|---|---|---|---|---|
| 1 | `set_norm` | #57 | Sorting saves no token. 0 of 62 distinct set literals of 5 or more elements hold a duplicate. | merged 10:40Z |
| 2 | `except_extract` | #87 | No handler of 80+ characters repeats three times. It overlaps `substring_hoist` (#54). | merged 10:50Z |
| 3 | `presence_adapt` | #71, #89 | The field is absent from the Anthropic Messages schema, the documented sign is the opposite of the spec, and no off-topic label exists. An inert planner and an unapplied patch ship. | #71 merged 11:08Z, #89 (docs) open |
| 4 | `env_collapse` | #84 | The premise fails and the ceiling is zero. Stays off and unregistered; a library, a ceiling script and tests ship. | merged 10:56Z |
| 5 | `field_prune` | #35 | Not possible as specified: a pruned field has no way back. A shadow-only library ships. | merged 10:38Z |
| 6 | `slice_simplify` | #80, #91 | The ceiling is near zero. Measurement scripts only, no app module. | #80 merged 11:10Z, #91 (docs) open |

## What I checked myself

- All six PRs are MERGED and #89 and #91 are OPEN (`gh pr view`). None of the six lane worktrees remains (`git worktree list`: 0 matches; control `request-collapse`: 1).
- On `origin/dev` five of the six `app/<module>.py` files exist; `slice_simplify.py` does not (by design, see row 6).
- CI at #80's merged head `929038d`: both Linux runs read `17 failed, 4414 passed`, all 17 in `test_max_tokens_adapt.py`, identical by id between the push and pull_request runs. At the earlier head `33f239c` an 18th id failed, `test_features_api.py::test_the_listing_shape_and_defaults`; it is gone after merging `dev`, which carries the pin fix `e1ab48e`. That cause is inferred.
- The lanes for #35, #84, #71 and #87 each reported the same 17 ids by name (lane-reported).

## Not verified

Why the 17 `test_max_tokens_adapt` ids fail, and whether they are still red on `dev` today (no completed `dev` run was available). Live traffic, real tokenizer counts, and every lane's own measurements. The thread that owns `max_tokens_adapt` is on the board (the constant-propagation set, layer 2).

## Spec premises that did not hold

Sorting a set saves no tokens; the under-30-token slice guardrail skips nearly every slice; a presence penalty is a quality lever and the gateway has no off-topic label; and "the original remains in the local cache" has no wire path, so v1 keeps memos in memory only.

## Open owner decisions

1. Whether prompts or originals may ever be written to disk.
2. Who owns the shared sampling-field writer (`presence_adapt` and the fragment set's `temp_adapt` need the same one).
3. The shared `LAYERS` tuple and its pinned tests (`test_layer_kit.py:30-31`, `test_features.py:53,58`, `test_layers_endpoint.py:61`), and whether to register any of these layers anyway (lanes 1 and 2 recommend not).
4. Whether lane 2 or lane 3 should get an `app.py` call-site patch for a live shadow measurement.
5. The remote `wt/*` branches of the merged lanes are still on `origin`; deleting them was not asked.

## Process deviation (mine)

A piped `tail` hid that `git worktree add` had failed on an existing path, and I ran `git sparse-checkout set --cone docs/alignment docs/infra-savings` inside the array-truncation dispatcher's worktree (`layers-d-dispatch`). Its two untracked files and its status were intact afterwards, but its previous sparse list is unknown. Its owner should confirm nothing else needed to stay checked out.
