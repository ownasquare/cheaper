# dead_code: step zero

Written 2026-12-21 on `origin/dev` `7511b84`, before any code. Spec: `2026-12-21-ast-diff-set-spec.md` section 4.
**observed** = read or run in this session; **inferred** = not checked. Module `cli/assets/gateway/app/dead_code.py`,
layer name `dead_code`, phase one.

## Result: GO, narrow, shadow first

Go for a Python-only library whose `on` mode touches exactly one thing: the `tool_result` of a `Read` of a whole `.py`
file, the first time that path is read in the request. Everything else is counted in `shadow` and never changed.
Whether `on` is ever worth turning on is decided by the measured ceiling in `2026-12-21-dead-code.md`, not here.

## 1. Insertion point (observed)

- `more_layers.py:110` builds `modes` for `hoist`, `delta`, `budget`, `prefetch`; `:117` creates the sink; `:118`
  sets `cur = body`; the cache-layer block starts at `:119`. A `dead_code` stage goes between `:118` and `:119`
  (before hoist and delta, which digest the text we would have changed). Order: `dead_code`, then `ast_diff`, then
  `substring_hoist`, as the dispatcher fixed it. That wiring edit is `more_layers.py`, which is not on the forbidden
  list, but it is a shared line, so it is its own small PR rebased right before.
- `layer_kit.py:43`: `LAYERS` is still one line; `layer_mode()` returns `off` for a name not in it, so the name
  goes in a tiny last commit, one name per line.
- `x-cheaper-literal` is not on `origin/dev` (grep over `cli`, `docs`, `scripts` found it only in the surveys), so I
  propose it and implement the read in `dead_code` only. No sibling has landed it.

## 2. Siblings (observed)

`git -C <worktree> log origin/dev..HEAD --stat` for all 13 `layer-*` and `kimi-upstream` worktrees: zero commits
ahead. Two untracked files only (`scripts/prune_ceiling.py` in `prune`, `scripts/tool_subset_ceiling.py` in
`toolsubset`). `gh pr list --state open` on `ownasquare/cheaper`: `[]`. Overlap, by documents on `dev`: `partial_eval`
(layers-c) touches dead branches. Boundary I take: `dead_code` removes statements after a terminator, `if False`/`if 0`
with no else, and whole unused imports; I do no constant folding and no assignment elimination. `type_strip` and
`docstring_compress` run after me and see my output.

## 3. Premise checks

| Premise | Result |
|---|---|
| The model cannot ask the gateway for the original | **observed** (no gateway route is callable by a model; layers-c survey says the same). The guarantee is redefined, below. |
| Stripping lines is safe in a file the model quotes from | **not provable**. A model that composes an `Edit` `old_string` across a removed line gets a no-match error (harness side, fail closed) and re-reads. So `on` is limited to a case with a recovery path: see section 4. |
| `ast` exists, is fast | **observed** on Python 3.11.0: `ast.parse` plus `ast.walk` on 100 repo files, largest 146 KB, 9.2 ms parse and 5.3 ms walk. A size cap is enough; no time abort (a time abort is not a pure function and would move the cached prefix). |
| Read result format | **observed** in this harness: `N<TAB>text` (cat -n), numbered from 1. The arrow form `N→text` is **inferred** from other versions; I accept both and pass through anything else untouched. |
| `Read` input keys | **observed** (this session's tool schema): `file_path`, `offset`, `limit`. A result with neither `offset` nor `limit` is a whole-file read, up to the harness line cap (**inferred** 2000; I skip a listing of 2000 lines or more). |
| Unused import is provable in one block | Only when the block is the whole module, hence the whole-file condition. A fenced snippet or partial read cannot prove it. |

## 4. What the guarantee honestly is

The spec says the original "remains available if the model later requests it". The gateway cannot serve that. What it
can do, and what v1 does: (a) the file on disk is never touched, only the copy the model sees; (b) the stripped
listing keeps every surviving line's own number, so the gap is visible and line numbers stay true; (c) a one-line
marker states that lines were omitted and says to read the file again; (d) **a second Read of the same path in the
request is never stripped**, which is exactly how a model asks again, and the decision depends only on earlier
messages so it is the same on every later turn. (e) `x-cheaper-literal` turns the layer off for a request.
What it does not guarantee: a first read hides unused imports, so "which imports are unused?" can be answered wrongly
once; the marker is the mitigation. That is why the layer ships off.

## 5. Scope of `on` (restriction, with the reason)

Eligible: `tool_result` whose matching `tool_use` (same request, earlier message) is `Read` of a `*.py` file other than
`__init__.py` with no `offset` and no `limit`, a numbered listing from line 1 of under 2000 lines, the first read of
that path in the request, at least 800 characters. Not eligible, counted in `shadow` by category and never applied:
fenced code in user text (the user pasted it, often to have it reviewed; `rewrite` owns user text), fenced code in
assistant text, any other tool's output, a partial read, a second read, anything that does not parse.

## 6. Purity and prefix stability

Output is a function of the block, the matching `tool_use`'s input and earlier messages only (never position from the
end, never time, never counters). Memoized by sha256 of the source. Size is capped by characters, not time. Turning the
layer on or off, or sending `x-cheaper-literal` on some turns only, changes already-sent blocks and pays one cache
miss; documented, not engineered away.

## 7. Go / no-go

GO for library, tests, mutation check, `Feature` row (`wired=False`), the ceiling measurement and this doc set.
NO-GO for any `on` recommendation until the ceiling is measured: expected small (a handful of lines per file against a
~20-token marker); a near-zero result is a valid result and the layer stays off.
