# AST-diff set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-20 (Pacific) against `origin/dev` `0b1894e`, before the six sub-threads
started. Spec: `docs/infra-savings/2026-12-21-ast-diff-set-spec.md`. **observed** means read on that commit;
**inferred** means not checked, so verify it in your step zero.

Read first, they apply to you unchanged: `docs/infra-savings/2026-12-20-net-new-layers-survey.md` (sections 1 to 3
and 5: the seam shape, shared lines, prefix stability, net accounting, shadow first, never raise, latency, no prompt
text stored, honest results, definition of done) and `2026-12-21-unique-layers-survey.md` (the sibling set's rules).

## 1. What the code shows (observed)

- `more_layers.apply_more(body, headers, *, req_headers, session, model, record_event, family, env)` returns
  `(body, headers, on_complete)`, acts only for `family == "anthropic"` and a dict body, never raises, and isolates each
  stage's fault. Its order is hoist, delta, budget, prefetch. `layer_kit.py:43` holds `LAYERS` on one line;
  `layer_mode()` returns `off` for a name not in it. Switches: `CHEAPER_LAYER_<NAME>` (off, shadow, on; default off),
  `CHEAPER_LAYERS_DISABLE=1`, per-request `x-cheaper-layers-off`. `LATENCY_BUDGET_MS = 200.0`.
- The ledger keeps tokens and dollars apart already: `layer_events` has `tokens_avoided`, `dollars_avoided`,
  `calls_avoided`, `basis` and `detail` (`metrics.py:578` to `806`). Dollars are valued there, on the served model's
  own rate, and stored NULL when unknown. It is separate from `summary()`, so layer savings are never blended into
  routing savings. Your job is to write rows under your own layer name and pass `tokens_spent` for a net loss.
- No `tree-sitter` anywhere on `origin/dev` under `cli`, `docs` and `scripts` (positive control: `layer_kit` matched
  the same query). No local model runtime and no embedding store, per the earlier surveys.
- The gateway is Python (`cli/assets/gateway/app/*.py`), so Python's stdlib `ast` is available; JS and TS parsing is
  not (inferred: no parser is in the tree).

## 2. Sibling work in flight (observed: worktrees exist at 0 commits; contents unread)

Ten `claude/layer-*` worktrees under `.claude/worktrees/` (`rewrite`, `toolsubset`, `prune`, `race`, `patterns`,
`quota`, `structured-output`, `external-memory`, `incremental-tools`, `template-select`), plus the six sub-threads of
the unique-layers dispatcher (`resize`, `validate`, `elide`, `allocate`, `constrain`, `cluster`). Before step one and
again before your PR run `git -C <worktree> log origin/dev..HEAD --stat` and read what exists. Read-only: never edit,
commit in, or remove another thread's worktree. Overlap map (inferred):

| Layer | Overlaps | What to do |
|---|---|---|
| ast_diff | `incremental-tools`, `prune`, `template-select` | tool results are where re-sent code lives; if `incremental-tools` already diffs them, stop and report |
| relevance_decay | `prune` | decay is a scorer only; it must not drop or edit anything itself |
| multi_probe | `race` (near duplicate), `validate`, `quota` | cost model first; "no-go" or "fold into `race`" is a valid result |
| dead_code | `rewrite` (user text only) | little overlap; the risk is correctness, not collision |
| substring_hoist | shipped `hoist.py`, `cluster`, `external-memory` | `hoist.py` is the system prompt, this is session text; read it |
| pre_inject | `elide` (the same prediction, applied to the result instead of the call), `incremental-tools` | do not build twice: agree one predictor with `elide` or defer to it |

## 3. Collision rules (same as the other surveys, plus these)

| Place | Rule |
|---|---|
| layer names | `ast_diff`, `relevance_decay`, `multi_probe`, `dead_code`, `substring_hoist`, `pre_inject`. Add yours in a tiny last commit rebased on `origin/dev`, one name per line; on a conflict keep both. |
| `apply_more` stages | Body transforms only: `dead_code`, `ast_diff`, `substring_hoist`, in that order, after any stage a sibling landed first and before hoist, delta, budget. Reason: strip first so the diff compares like with like, diff before hashing repeats, and hoist last because it sees the final text. `relevance_decay` is a scorer (no stage). `multi_probe` replaces the upstream call and `pre_inject` needs a tool loop, so neither is a stage. |
| wiring | Library, tests, doc and the `features.py` row first; the wiring as its own small PR, rebased right before. |
| `features.py` | One `Feature(...)` row, `wired=False` until called, `proof=` says what is not measured. |
| `app.py`, `_forward` | Not yours (board rule 1). A `git apply` patch plus a cover note under `docs/infra-savings/`. |
| `tagline.js`, `dashboard.html` | Not edited. One follow-up (the dispatcher) renders tokens and dollars once two layers log cleanly. |
| `router.py`, `fingerprints_*`, effort code | Never edit. |
| the full-fidelity marker | Reuse `x-cheaper-literal` if a sibling already landed it, else propose it and say so. |

## 4. Premise checks (all inferred until you check them)

- **Everywhere.** Prefix stability: the client re-sends its original history each turn, so any edit to an earlier
  turn must be a pure function of that turn's own content (memoize by content hash) or it moves the cached prefix and
  costs more than it saves. Report net tokens, not gross. Bound input size and abort past a time budget (pure-Python
  parsing of a large file can pass 200 ms); an abort is a no-op, never a partial edit.
- **ast_diff.** "The previously sent version" must be a block that is earlier in the SAME request, so the model can
  see it. Anything that lives only in a gateway cache is invisible to the model, and the client may have compacted it
  away. Python only in v1 via `ast`; any other language is a no-op. tree-sitter is a new dependency: phase two, an
  owner decision. Say how the model sees "unchanged" (an anchor naming the earlier block) and test that an edit it
  then writes still matches the file.
- **relevance_decay.** "Referenced" must be defined without a model (identifier or path overlap with later turns).
  Compressing an older item changes the prefix on every turn unless the decision is monotone and memoized, so decay
  at checkpoints or when the cache is cold. With `prune` unmerged it has no consumer: a scorer plus shadow numbers.
- **multi_probe.** Input is billed by every provider you call and each has its own cache, so a probe starts above the
  baseline; a quality check on a full answer needs the answer, so the losers have mostly finished. The gateway holds
  no managed provider key (earlier survey) and the call itself is a handler seam. Build the cost model with the real
  prices first.
- **dead_code.** Unused imports are not provably unused: `__all__`, re-exports, `import x.y` side effects, star
  imports, `TYPE_CHECKING`, `getattr` and `importlib`. "Dead functions" are not provable in one block; do not strip
  them unless the block is a whole module and the name is private and unreferenced. Stripping lines changes line
  numbers and the text a later edit must match; do not apply it inside a file read the model will quote line numbers
  from unless you prove it safe. Python only in v1.
- **substring_hoist.** The model must resolve a pointer, so the table sits in the request, which moves the prefix
  whenever it changes: append-only, or it costs more than it saves. A model that copies a pointer into a tool call
  writes a broken path. Exclude anything credential-shaped. Measure the ceiling first; "ceiling near zero" is a result.
- **pre_inject.** The gateway cannot run a tool, and the client will not hold a turn the gateway invented, so the next
  request drops it and the prefix diverges. The only sound form may be a text note in the last user turn. Define
  "used" and "false injection" so a rate can be measured from the next request alone. Phase two.

## 5. Content, privacy and phases

- **No raw transcripts.** Never read session transcripts or harness history to measure a ceiling (the secret-safe
  rule allows only a tested sanitizer). Build fixtures, and use this repo's own `git log -p` history for realistic
  before and after versions of one block. Live traffic is measured in `shadow` as counts and sizes only.
- A local block cache is in memory, bounded and per process. Anything on disk needs the owner's privacy sign-off.
- **Phases.** Phase one: `ast_diff` and `dead_code`. Phase one-b: `relevance_decay` and `substring_hoist`. Phase two:
  `multi_probe` and `pre_inject`, which end at a feasibility doc and a shadow-only library and wire nothing. All six
  ship off by default and must not change a request in `shadow`.
- **Done.** Step-zero doc, code, tests that fail without the change, a mutation check, kill switches tested (env,
  header), p95 measured with the `layer_kit` timer, a doc in `docs/infra-savings/`, your own board row, a
  Process-deviation row for any skipped lock-step phase. Pytest through heavy-run with `--local --reason`. Do not merge
  your own PR; remove your worktree once it is contained in `origin/dev`.
