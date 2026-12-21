# ast_diff, step zero: insertion point, siblings, premises, go/no-go

Thread: layer 1 of the AST-diff set (`claude/layer-ast-diff-4c8903`). Spec section 1 of
`docs/infra-savings/2026-12-21-ast-diff-set-spec.md`; survey `2026-12-21-ast-diff-set-survey.md`.
Written 2026-12-21 against `origin/dev` `416573d`. **observed** = read or run in this thread, with the
command or file named. **inferred** = not checked; it is carried as a risk, never as a fact.

## 1. Verdict

**GO, phase one, narrowed.** Python source only, through the stdlib `ast`. Only `tool_result` text
blocks that carry a file read. The diff base is an earlier `tool_result` in the SAME request that was
itself left in full. No new dependency (tree-sitter is recorded as phase two, section 8). Off by
default; `shadow` never changes a request.

## 2. Insertion point (observed)

| What | Where |
|---|---|
| The seam call | `cli/assets/gateway/app/app.py:1084` `more_layers.apply_more(up_body, headers, req_headers=request.headers, ...)`, after `layers.apply_request` at `app.py:1075`. Not edited (board rule 1). |
| Where a stage goes | `cli/assets/gateway/app/more_layers.py:110` reads one mode per layer; `:119` is the cache stage (hoist, delta), `:134` the budget stage. The spec order puts the body stages (`dead_code`, `ast_diff`, `substring_hoist`) before `:119`. |
| The layer name list | `cli/assets/gateway/app/layer_kit.py:43`, one line: `LAYERS = ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")`. `layer_mode()` returns `off` for a name not in it. |
| The registry | `cli/assets/gateway/app/features.py:80` `FEATURES`. A row with `states=MODES` must have `id in layer_kit.LAYERS`. |
| Session id | `app.py:1034` `session = request.headers.get("x-session-id") or ""`. It is empty when the client sends none, so no state may be keyed on it alone. |
| Ledger | `metrics.py:744` `record_layer_event(layer, tokens_avoided, tokens_spent, ..., token_class, request_id, session, basis, detail)`. Unique on `(request_id, layer)`: one row per request. `token_class="cache_read"` values the tokens at the cache-read rate, anything else at the fresh-input rate (`metrics.py:~780`). A shadow row stores `tokens_avoided = 0` and keeps its hypothetical numbers in `detail` (`metrics.py:857`, `tests/test_layer_shadow_summary.py`). |

Three existing tests hard-code the layer set and will fail the moment the name is added, so the final
small commit edits them: `tests/test_layer_kit.py:29` `test_six_layers_exactly`,
`tests/test_features.py:45` (set equality with `layer_kit.LAYERS`) and `:56` (the not-wired set is
`{"cascade","decompose"}`). Every sibling layer thread touches the same three; on a conflict keep both
names.

## 3. Where re-sent code lives (settled for v1)

- **Observed:** `ast.parse` handles the repo's largest gateway modules in 4 to 7 ms (`router.py` 71 KB
  4.3 ms, `reporting.py` 76 KB 6.1 ms, `app.py` 98 KB 6.5 ms, `metrics.py` 107 KB 5.4 ms, Python 3.11.0).
  Parsing is not the latency risk; a deterministic size cap is enough.
- **Observed:** no fixture, test or doc in this repo shows a real file-read `tool_result`, and the store
  holds no content (`docs/infra-savings/2026-12-21-step-one-traffic-measurement.md`, Q3 "files re-read
  across steps: unmeasured"). Raw session transcripts are off limits to this thread, so the on-the-wire
  format is **inferred**: the Messages API lets a `tool_result` carry `content` as a string or a list of
  text blocks, and a Claude Code file read puts a line-number prefix on every line. The library accepts the
  two prefix forms I know (`<spaces><n><TAB>` and `<spaces><n><arrow>`) and the unprefixed form, verifies
  that one format reproduces every prefix exactly, and does nothing otherwise. Which of them real traffic
  uses is exactly what `shadow` will report as counts.
- **Where re-sent code lives (inferred, with the reason):** the client re-sends its whole history every turn,
  so code that the model read earlier is already in the request as an earlier `tool_result`. A later re-read of
  the same file after an edit is the second copy of nearly the same text. That is the only place the model
  can see both versions. Text fences are the other shape (code the user pasted, or code the model wrote):
  they are user or model prose, the user-text rewrite layer owns that territory, and a fence has no file
  identity. **v1 does not touch fences.** Counted as out of scope, not as zero.
- The diff base must be in the request. A gateway-side cache of earlier blocks is invisible to the model
  and the client may have compacted the original away, so a base held only by the gateway is not used.

## 4. Siblings and overlap (observed, 2026-12-21)

Commands: `git -C <worktree> log origin/dev..HEAD` and `git status --porcelain` over every
`.claude/worktrees/*`, `git ls-remote origin 'refs/heads/claude/layer-*'`, `gh pr list --state open`,
and a listing of the shared notes folder.

| Sibling | Observed state | Overlap with ast_diff |
|---|---|---|
| `layer-incremental-tools-add073` | 0 commits ahead, clean. Board row: a manifest-then-slice library; "the harness executes tools, so a manifest-then-slice loop needs either a harness tool or a gateway that answers its own `tool_use` ... the loop is phase two". | None in mechanism. It changes how a tool result is fetched; this layer rewrites a result that was already fetched twice. Not a duplicate. |
| `layer-prune-97cba8` | 0 commits, one untracked file, `scripts/prune_ceiling.py` (a ledger-based ceiling over cold-cache calls; no code diffing). | None. It shares one lesson that this layer applies: a change to the middle of a warm history moves the cached prefix, so the output must be repeated identically on every later turn. |
| `layer-template-select-6b9b8b`, `layer-tool-result-reuse-6d8d19`, `layer-toolsubset-b06cee` | 0 commits (toolsubset has one untracked ceiling script). | Semantic tool-result reuse is the nearest neighbour (same result, different call). It reuses a whole result; this layer edits one result against another. Re-check before the PR. |
| `layer-dead-code-c6128b` | 0 commits, clean. | Same input (Python blocks in `tool_result`), run before this layer. It needs the same full-fidelity marker. Order in `apply_more`: dead_code, then ast_diff. |
| every other `layer-*` worktree | 0 commits, clean. | None. |
| remote | `git ls-remote origin 'refs/heads/claude/layer-*'` is empty; `gh pr list --state open` is `[]`. | Nothing pushed anywhere. |
| shared notes folder | listed: empty. | Nothing to read. |

**No sibling diffs re-sent code today, so this is not a "fold into X" case.** The comparison is a snapshot
at 2026-12-21 (all siblings at 0 commits); it is repeated before the PR.

## 5. Premise checks

| Premise (from the survey) | Result | Evidence |
|---|---|---|
| tree-sitter is not in the tree | **Observed true.** `python3 -c "import tree_sitter"` fails with `ModuleNotFoundError`; `cli/assets/gateway/requirements.txt` lists fastapi, uvicorn, httpx and tzdata only. | Adding it would be a new dependency for a local daemon: phase two, the owner's call. Python only here. |
| The base must be earlier in the same request | **Kept.** A base the model cannot see makes "unchanged" unverifiable. | Design rule 3 below. |
| Output must be a pure function so later turns reproduce the same bytes | **Kept and sharpened.** The result for block k depends only on the request content up to k. No clock, no session state, no memo is needed for correctness. | Design rules 1 to 5. |
| Prefix stability / net accounting | **Observed:** cache reads are 98.2% of input tokens and 76% of input spend (step-one measurement, section 1). A change inside a warm prefix is therefore expensive, and a change at the tail is free. | Section 7. |
| Skip under 300 tokens | Kept: a block under 1,200 characters (300 tokens at the conservative 4 characters per token) is left alone. | Design rule 11. |
| Full-fidelity marker | `x-cheaper-literal` has not landed anywhere (`grep -rn "cheaper-literal"` finds only the two survey lines). **Proposed here and implemented in this module** as a per-request header read from `req_headers`; a sibling that lands first wins and this reads the same name. | Rule 9. |

## 6. Design (the decisions that decide correctness)

1. **Pure.** `reduce(base, block)` is a function of two strings. The decision for block k uses only the
   blocks before it in the same request. There is no session memory in the decision.
2. **Identity by tool input, not by content.** A `tool_result` is paired to its `tool_use` by
   `tool_use_id`; the key is the input's file path, and only paths ending `.py` count. A result without a
   matching `tool_use`, with a non-`.py` path, or with `is_error` is left alone.
3. **Base = the latest earlier block with the same path that was itself left in full.** A reduced block is
   never a base, so there are no chains and the model always has a complete copy to look at.
4. **"Unchanged" means a byte-identical source span.** The file is partitioned into segments (a top-level
   statement, a class header, a method), and every byte belongs to exactly one segment: decorators, the
   comments and blank lines above a statement, and the tail of the file all stay with a segment. A segment
   is omitted only when the same key has the same exact text in the base. A comment or whitespace edit is a
   change and is sent.
5. **Lossless by construction, and tested that way.** The reduced view is a structure (sent lines and
   omitted runs, each omitted run naming the base segments it repeats). `reconstruct(base, reduced)` must
   equal the real block byte for byte; this is the core test and the mutation target.
6. **Stand down** when `context_management` is on the body (the provider may clear the base the model is
   meant to read), on `is_error` results, on a non-Python path, on a result that does not parse, on a
   numbering the library cannot reproduce exactly, and when the mode is `off`. `cache_control` on a
   replaced block is kept.
7. **The caller's body is never mutated.** A changed request copies the path to the changed block and shares
   everything else. In `shadow` the very same object comes back (`is`).
8. **Bounds are deterministic.** A block over a character or line cap, or a request with more candidates than
   a cap, is skipped by size, which is a pure rule. The wall-clock budget (`LATENCY_BUDGET_MS`) is only a
   backstop; an abort leaves that block in full AND is remembered by content hash for the life of the
   process, so a block cannot time out on one turn and succeed on the next.
9. **Full fidelity:** `x-cheaper-literal` present with any value except `0`, `false`, `no` or `off` makes
   the request untouched. That is the reading `dead_code` (`dead_code.py` `_literal`, read in its worktree on
   2026-12-21) uses; `substring_hoist` and `relevance_decay` read the same header with slightly different
   rules, and the wiring owner should unify them. The header was first proposed here; no reader had landed on
   `origin/dev` when this was written.
10. **Gain gate.** A block is rewritten only when the reduced text saves at least 100 tokens and at least
    15% of the block, after counting the header and the omitted-run markers. Otherwise it stays in full.
11. **Floor.** A block under 300 tokens (1,200 characters at the conservative 4 per token) is left alone,
    whatever the gain gate would say.

## 7. Accounting

- Tokens are estimated at 4 characters each. The repo's `layer_kit.est_tokens` uses 3.5 and says it is
  "deliberately high" for size gates; for a saving that direction over-claims, so this layer uses the lower
  figure and names the basis (`est_chars_div_4`).
- One ledger row per request (the table is unique on `(request_id, layer)`), valued at the **cache-read**
  rate, not the fresh-input rate: after its first turn a block is re-sent on every later request and is a
  cache read there, so valuing it fresh would overstate dollars by roughly ten times. The split between
  tokens that were new at the tail and tokens re-sent from history goes in `detail`.
- A change to a warm prefix has a real cost. In steady state there is none: a block is first reduced at the
  tail, where nothing is cached yet. Turning the layer on while sessions are mid-flight moves their cached
  prefix once. The module keeps a small per-process record of the last decisions per session and, when it
  can see a block flip from full to reduced within the cache lifetime, reports the estimated rewrite of the
  suffix as `tokens_spent` on that request. When it has no record (first sight of the session in this
  process) it says so in `detail` (`prefix_move_unknown`) instead of guessing. The decision itself never
  reads this record.
- Shadow rows store `tokens_avoided = 0`; the would-be numbers live in `detail`.
- The shrink per re-read (from `git log -p` pairs) and the frequency of re-reads (from shadow counts) are
  different numbers and are reported separately; only the first can be measured here.

## 8. Phase two (recorded, not built)

tree-sitter for JavaScript, TypeScript and other languages is a new dependency and is the owner's decision.
Fences in user or model text, and a base held only in a gateway cache, are not built for the reasons in
section 3.

## 9. Go / no-go and what is unverified

**GO.** Unverified, and carried as risks:

- the exact line-number prefix a real file read uses (two forms handled, anything else is a no-op);
- how often a file is re-read inside one request (needs `shadow` counts on live traffic);
- whether a model that sees an omitted run reads it correctly and still edits the right text: tested on
  the string level (an edit's `old_string` from the visible or the omitted part must occur exactly once in
  the real file) but not against a live model;
- the one-time prefix move when the layer is enabled mid-session (estimated, not measured).
