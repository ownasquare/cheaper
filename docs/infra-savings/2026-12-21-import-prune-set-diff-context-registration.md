# diff_context: registration and stage patch (cover note)

Patch: `docs/infra-savings/2026-12-21-import-prune-set-diff-context-registration.patch`. Library, tests and design:
`2026-12-21-import-prune-set-diff-context.md`. This patch is NOT applied by the diff_context PR. It registers the
layer name and calls it from `more_layers.apply_more`, which is shared ground (every layer thread edits the same
lines), so it ships the way the earlier seams did: a patch you can `git apply`, and this note.

## What it changes (7 files, +151 -10)

| File | Change |
|---|---|
| `app/layer_kit.py` | `"diff_context"` appended to `LAYERS` (one line). Until then `diff_context.resolve_mode` applies the identical env and header rules to its own name, and a test pins that the two agree. |
| `app/features.py` | One `Feature(...)` row, `live=True`, `wired=True` (the stage below calls it), `proof=` says the token figure is an estimate and the model's edit-from-diff behaviour is not measured. |
| `app/more_layers.py` | A body-transform stage that runs BEFORE the cache stage (strip, then diff, then mark: hoist and delta see the final text). `modes` gains the name; the all-off shortcut covers it. `after_diff` keeps the diff when the cache stage faults, where the old code reset to the caller's own body. `on_complete` calls `diff_context.post_usage`. |
| `tests/test_layer_kit.py` | `test_six_layers_exactly` becomes "the six original names come first and every name is unique", and the `:89` list of layers still on is derived from `LAYERS`. |
| `tests/test_features.py` | `LIVE` gains `diff_context`. |
| `tests/test_layers_endpoint.py` | `len(j["modes"]) == 6` becomes `len(layer_kit.LAYERS)`. |
| `tests/test_more_layers_diff_context.py` | New: off by default is the caller's own objects, `on` rewrites the re-read and counts it, `shadow` and the header leave the request alone, the usage callback records the group, the cache layers still mark with the diff on, a fault in the diff stage and a fault in the cache stage each leave the right body. |

Not touched: `app.py`, `router.py`, `fingerprints_*`, effort code, `tagline.js`, `dashboard.html`, `delta_context.py`.

## Why the three test edits are shaped this way

Appending a name to `LAYERS` turns four assertions in three files red (observed by other threads and checked here
at `origin/dev`: `test_layer_kit.py:29-31`, `:89`, `test_features.py:24` (via `LIVE`) and `test_layers_endpoint.py:61`).
Every sibling layer that registers a name needs the same edits. The versions above are written so the next layer
does not have to touch them again (`LAYERS[:6]`, a derived list, `len(layer_kit.LAYERS)`), except `LIVE`, which is a
set of names and gains one entry per layer. On a conflict with a sibling that landed first, keep both.

## Order of landing

After the diff_context PR: `test_features.py` requires every feature's `docs` path to exist in the tree, and the
new stage test imports `diff_context`.

## Check

`git apply --check` is clean on a pristine export of `origin/dev` taken at `2b8d508` (the patch touches no file my
PR touches). Tests to run after applying (explicit paths, through heavy-run `--local`):

```
cli/assets/gateway/tests/test_diff_context.py
cli/assets/gateway/tests/test_more_layers_diff_context.py
cli/assets/gateway/tests/test_more_layers.py
cli/assets/gateway/tests/test_more_layers_order.py
cli/assets/gateway/tests/test_layer_kit.py
cli/assets/gateway/tests/test_features.py
cli/assets/gateway/tests/test_layers_endpoint.py
```

## Result of that run (2026-12-21, heavy-run `--local`, on temp copies)

With the patch applied to a copy of `origin/dev`: **201 passed** over those seven files, with the features store
pointed at an absent file. With the home store as it is on this Mac, one test fails,
`test_layers_endpoint.py::test_the_body_shape_and_defaults` (`{'hoist': 'on'} != {'hoist': 'off'}`), and it fails
identically on a pristine `origin/dev` with no patch; `~/.cheaper/features.json` holds `{'hoist': 'on'}`, and
redirecting the store turns it green both ways (evidence in the main doc, section 5). The new stage test against the
UNPATCHED tree: 6 failed, 1 passed (the off-by-default test).

## What turning it on changes on the wire, and what it costs

`on` rewrites an earlier `tool_result` in `messages`. The rewrite is a pure function of the client's own blocks, so
the same request gives the same bytes on every later turn. The one exception is the first `on` request in a warm
session: a block that was sent in full on earlier turns is now a diff, so the cached prefix moves from the first
rewritten message (`first_rewritten_msg` in the event). That one-time cost is recorded and not netted, and no
later-turn cache saving is claimed. The layer stands down whenever thinking is requested or present, or
`context_management` is on the body, so a request can flip between rewritten and not when a client turns thinking
on mid-session; that is the only non-monotone path.
