# Layer 4 of the multi-line set: `path_norm` (spec section 4, phase one)

Written 2026-12-21 on a branch cut from `origin/dev` `81ab040`. **observed** = read or run in this thread, with the
command named; **inferred** = reasoned, not checked; **unverified** = nothing here can check it. Spec:
`2026-12-21-multiline-set-spec.md` section 4. Survey: `2026-12-21-multiline-set-survey.md`. No transcript or harness
history was read; every measurement is on output of commands run over this repository.

## 1. Verdict

**A narrow slice remains, and it is built as a shadow-first library that nothing calls. The ceiling is small, and how
often it applies is unmeasured. Do not wire it `on` until shadow counters on live traffic show the blocks exist.**

* **The slice:** strip a leading `./` from the *path field* of `find` and `grep -n` output, only where the
  `tool_use` that produced the block is known, and never in file content, a `tool_use`, or a `cat`.
* **What it is worth (observed, section 5):** 8.1 to 8.2% of a `find .` block and 5.5% of a `grep -rn .` block at one
  token per strip, 11 to 16% at the absolute upper bound. On every other output measured (`git ls-files`, `git status`,
  diff headers, `git grep`, `find` over an absolute directory) it is **zero**, because those never print `./`.
* **What it does not claim:** a per-request saving. Cache reads are 98.2% of input tokens (step one), so a stripped
  token is mostly a cache-read token, and Claude Code's own `Grep` and `Glob` tools do not print `./` (inferred).
* **Not built, and why:** the session-relative prefix (it is `substring_hoist`), whitespace and punctuation (it is
  `tokenizer_norm`), backslash conversion, `..`, `//` and `/./` (section 3: each fails a check or never fires).

## 2. Boundary check against the siblings

Run 2026-12-21 before my first commit: `git fetch origin`, then for each name a loop over every local and remote ref
with `git ls-tree -r --name-only <ref> -- cli/assets/gateway/app`, with a positive control (`layer_kit` is present on
192 of those refs, so the loop can see a module that exists).

| Name | Refs holding a module of that name | Read |
|---|---|---|
| `path_norm` | 0 | nothing built before me |
| `substring_hoist` | 1: local branch `claude/layer-substring-hoist-850bc5` (2 commits, `4f9f789` doc, `0873d76` 661-line library; not pushed) | owns "a repeated long substring", so the session-relative prefix |
| `tokenizer_norm` | 2: `claude/nostalgic-allen-d94ba9` and its remote, PR #34 (8 commits, unmerged) | owns whitespace and punctuation, **user prose only**, never a `tool_result` |
| `boilerplate_extract`, `ws_norm` | 0 | spec only; the fragment survey calls the first "Strict duplicate of `substring_hoist`'s mechanism" unless step zero finds a form it does not cover |

* **`substring_hoist`** (`2026-12-21-substring-hoist-step-zero.md`, read on its branch): its own measurement is the
  reason I do not build a prefix. A 22-character prefix "costs more than it saves once a pointer is charged 4 tokens";
  a 120-character absolute root saved 36% of a synthetic fixture; and it leaves the quoted zone (`tool_result` text the
  model copies into a tool call) shadow-only because "a pointer copied into a tool call is a broken path". Whatever a
  session prefix is worth, that thread has measured it, and I take its function if it lands.
* **`tokenizer_norm`** (`2026-12-21-tokenizer-norm.md` on PR #34): scope is the user's own prose, rules are whitespace
  (and one observe-only punctuation rule); it names `path_norm` as "other edits of the same blocks; none is a
  whitespace rule". Disjoint from mine: my zone is a `tool_result`, its zone is user text.
* **Same-set siblings** (`git -C <worktree> log origin/dev..HEAD`, `status`): `multiline-collapse-374ab3`,
  `error-template-9db4c5`, `topp-adapt-29ee5b`, `block-merge-3d8328`: 0 commits ahead, clean at read time. No code was
  copied from an unmerged branch; I read only their docs.
* **Other writers of `tool_result` text:** `diff_context` (PR #33) and `tool_compress` (a spec). Both read the same
  blocks. This stage is idempotent and a pure function of one block, so it composes with either in any order; the
  wiring owner still has to pick one order (section 6).

## 3. What is left of the spec, rule by rule

| Spec text | Rule | Disposition | Evidence |
|---|---|---|---|
| "long absolute prefixes", "session-relative prefix" | repeated prefix | **not mine**: `substring_hoist` | section 2 |
| "forward slashes" | backslash to `/` | **dropped** | observed: a file named `a\b` exists on this Mac and `a/b` does not, so the two spell different files; the conversion removes 0 characters; in a JSON body a backslash is one decoded character either way |
| "collapsed segments" | `a/b/..` | **dropped** | observed: with `link -> real/sub`, `link/../x` is `real/x`, not `x` (`os.path.samefile` false), so a textual collapse names another file |
| "collapsed segments" | `//` | **dropped, never fires** | observed 0 of 13 fixtures; `/usr/bin/find cli/.../app/` prints a single slash on 42 of 42 lines (0 double), `//` appears only when typed (42 of 42) |
| "collapsed segments" | `/./`, trailing `/.` | **dropped, never fires** | observed 0 in every fixture; `a/.` also reads differently under lstat-style commands (inferred) |
| "redundant" | leading `./` | **kept, guarded** | the only shape that fires: 100% of `find .` and `grep -rn .` lines |
| "paths shorter than 20 characters are skipped" | floor | **kept, as the spec says** | `MIN_PATH_CHARS = 20`; costs 26 of 422 path lines on the tree-wide `find .` fixture |

The guards on the one rule left (`strip_lead_dot`): a `./` stays when the remainder has no `/` (in Bash, `./run.sh` is
a path and `run.sh` is a PATH lookup: `test_bash_runs_dot_slash_name_but_cannot_find_the_bare_name` runs real `sh`),
starts with `-` (an option), `~` (tilde expansion) or `/` (`.//a` would become absolute).

## 4. Premise checks (survey section 4, `path_norm`)

* **Never rewrite a `tool_use` or anything the harness executes. Held.** The `tool_use` is read (to learn the command)
  and never written: `test_on_rewrites_the_result_and_touches_nothing_else` asserts the same object comes back.
* **A shortened path the model copies into `Edit` or `Read`. Settled for the path field, with two holes closed.**
  (a) Every stripped path resolves to the same file: `os.path.samefile` true on 190, 196 and 775 paths, false on 0 (the
  other 206 on the tree-wide fixture are files outside this sparse checkout, so unresolved, not verified).
  (b) **Content is never rewritten.** An `Edit` `old_string` comes from content, so the check that matters is whether
  content survives. On 330 real `grep -rn` hits whose *content* contains `./` or `//`, an `old_string` taken from the
  rewritten line equals the real file line on 330 of 330, and the naive strawman (strip `./` and collapse `//`
  anywhere) breaks 324 of 330. An earlier version of the check ran only on hits whose content had no `./`, where it
  passes by construction; the fixture above is the one that can fail.
  (c) **A `cat` of a file that is a list of paths** passes any "most lines are paths" gate, and an `old_string` from the
  rewritten text would no longer match the file. The gate is therefore the producer, not the text: only a `Bash`
  `tool_use` whose whole command is `find` or `grep`/`rg -n` (see `producer_kind`) qualifies. On the control fixture
  the block rewrite alone would change 41 lines and the producer gate lets 0 through.
  (d) **Execution.** Copied into Bash, `./cli.sh` runs and `cli.sh` is a PATH lookup (observed with real `sh`). The
  guard keeps the `./` unless the remainder has a `/`.
* **A session prefix needs a legend that costs tokens. Not applicable:** no prefix is introduced and no legend; that is
  `substring_hoist`'s cost to pay.
* **Backslashes, Windows and UNC paths. Held out.** No rule touches a backslash; `//server/share` is left as written
  by the `/`-remainder guard; a path with a space is not a path line, so it is never in a rewritten block's path field.
* **Paths under 20 characters. Held:** `MIN_PATH_CHARS = 20`, exact at the boundary (19 stays, 20 strips).
* **Prefix stability. Held:** a pure function of the block's text and the command; the same history rewrites to the
  same bytes (`test_the_same_history_rewrites_to_the_same_bytes_every_turn`) and the result is memoized by content
  hash. **Not held, and not hidden:** turning the layer `on` mid-session rewrites blocks the provider has already
  cached, a one-time cache write the wiring owner must net into `tokens_spent`.

## 5. Ceiling (observed, `scripts/path_norm_ceiling.py --sha 81ab040`)

Fixtures are the real output of `find`, `grep -rn`, `git grep`, `git ls-files`, `git status`, `git diff --stat` and
`git log --stat` over this repository. The two "derived" rows depend only on the SHA: `./` plus each path from
`git ls-tree -r --name-only` and plus each hit from `git grep -n` at that SHA. **They show what the rule can do on
text shaped like an agent session. They are not a traffic measurement.** Token figures have no tokenizer behind them:
CENTRAL is one token per stripped `./` and UPPER is one per removed character.

| Fixture (producer allowed?) | Lines | Strips | Chars removed | Total tokens (4 chars each) | Central | Upper |
|---|---|---|---|---|---|---|
| derived `find .` over the tree (yes) | 422 | 396 | 792 | 4,829 | 8.2% | 16.4% |
| real `find . -type f` (yes) | 212 | 196 | 392 | 2,412 | 8.1% | 16.2% |
| derived `grep -rn .` hits (yes) | 787 | 787 | 1,574 | 14,183 | 5.5% | 11.1% |
| real `grep -rn .` hits (yes) | 775 | 775 | 1,550 | 13,990 | 5.5% | 11.1% |
| `grep -rn` for lines that contain `./` or `//` (yes) | 460 | 330 | 660 | 14,333 | 2.3% | 4.6% |
| `find <dir>/ -type f`, single trailing slash (yes) | 44 | 0 | 0 | 437 | 0 | 0 |
| `find` over an absolute directory (yes) | 44 | 0 | 0 | 1,163 | 0 | 0 |
| `git ls-files`, `git grep -n`, `git status --short`, `git diff --stat`, `git log --stat` (no) | 4 to 760 | 0 | 0 | 63 to 13,362 | 0 | 0 |
| `cat` of a file of `./` paths (no: provenance) | 50 | 0 (41 if ungated) | 0 | 427 | 0 | 0 |

* **Where the savings are not counted:** the 26 of 422 tree-wide path lines the layer skips are, by the two guards,
  root-level files (`./README.md`, no `/` after the `./`) or paths under 20 characters (the split was not counted).
* **Per request (inferred arithmetic on the step-one mean prompt of 339,466 tokens):** a 14k-token `grep -rn .` block
  in context saves about 775 tokens at the central figure, 0.23% of that prompt, on a turn that holds such a block,
  and the removed tokens are mostly cache reads (98.2% of input tokens). One `find .` block saves about 0.06%.
* **Why the frequency is the open number:** this needs a `Bash` `find` or `grep -n` over `.` in context. This session's
  tool text tells the model to prefer its dedicated search tools, which print no `./` (observed: the instruction is in
  this session's Bash tool description; whether other clients behave alike is unverified). Only shadow counters on
  live traffic can say how many eligible blocks exist; `shadow` records counts and sizes, never text.
* **Recall is not measured.** `producer_kind` rejects `cd x && find .`, any redirect except `2>/dev/null`, `$` and
  backticks, so commands the model writes that way are missed by design.
* **Instrument checks.** Controls print zero, the derived and the real `find` agree (8.2% and 8.1%), the strawman
  breaks 324 of 330 where the library breaks 0, and `find` probes: `/usr/bin/find` printed a single slash for a single
  trailing slash on 42 of 42 lines and `//` on 42 of 42 when typed. The harness shell's own `find` is a function over
  a bundled `bfs` that the script cannot reach; an interactive probe of it also printed a single slash (observed once,
  not reproducible by the script).

## 6. What shipped, and what it touches

* `cli/assets/gateway/app/path_norm.py`: `strip_lead_dot` (R1 and its guards), `path_field`, `rewrite_listing`
  (block gate: 90% of non-empty lines are path lines of the producer's kind, at least 2 lines, 200,000 characters at
  most), `producer_kind` (provenance), `Memo` and `cached_rewrite` (bounded, in memory, never on disk),
  `transform` and `apply(body, mode, session=, sink=, memo=)`. `shadow` returns the caller's own object and emits an
  event with the estimate and `est_basis = one_token_per_stripped_dot_slash`; `on` returns a copy-on-write body.
  Never raises. No schema column is added; the event carries counts and sizes only.
* `layer_kit.LAYERS` gains `path_norm` and `features.py` gains one row, `wired=False`, in the last commit;
  `test_layer_kit.py`, `test_features.py` and `test_layers_endpoint.py` have their exact-set assertions generalised the
  same way PR #34 generalises them (identical hunks merge cleanly; on the one shared line keep both names).
* **Stage order for the wiring owner** (proposal, as the survey does): after `ast_diff` and any other writer of
  `tool_result` text (`diff_context`, `tool_compress`), before `substring_hoist`, so the hoist sees uniform paths.
  Not wired here; `apply_more` and `app.py` are not mine.
* **Nothing else is touched:** no `router.py`, `fingerprints_*`, effort code, `app.py`, tagline, dashboard or store.

## 7. Verification (observed, through heavy-run `--local`, `python3 -m pytest`, explicit paths)

* **Derived test list, from `LAYERS` importers and the exact-set assertions:** `test_path_norm.py` (30 test functions,
  parametrized), `test_layer_kit.py`, `test_features.py`, `test_features_api.py`, `test_layers_endpoint.py`,
  `test_more_layers_seam.py` and `test_max_tokens_adapt.py` (it names a layer mode). Not run: the rest of the gateway
  suite, the Node suite and the Playwright suite; CI runs them.
* **Result:** `test_path_norm.py`, `test_layer_kit.py`, `test_features.py` and `test_layers_endpoint.py`: **190 passed**
  with the Features override store pointed at a missing path (`CHEAPER_FEATURES_FILE`). The wider run of the seven files
  (before the two reject cases were tightened) was 633 passed and 17 failed; the 17 are all in
  `test_max_tokens_adapt.py` (the cap test and 16 `budget` mode-agreement cases).
* **Those 17 are not from this change (baseline, same paths, same flags, same environment).** A detached sparse
  worktree at `origin/dev` `4c1cf87` has no `path_norm.py` and no `path_norm` in `layer_kit.py` (both counted 0), and
  `test_max_tokens_adapt.py` fails there by the **same 17 test ids**: `comm` of the two sorted lists is empty in both
  directions (418 passed in that file's run). The totals differ only because my run covered more files.
* **Two environment effects, neither a defect:** on this Mac the Features override store turns `hoist` on, which fails
  `test_layers_endpoint::test_the_body_shape_and_defaults` unless `CHEAPER_FEATURES_FILE` points at a missing path (the
  `tokenizer_norm` doc records the same); and a sparse worktree fails `test_every_doc_path_in_the_registry_exists` until
  the doc folders the registry names are in its cone.
* **Mutation check (`scripts/path_norm_mutants.py`): 19 of 19 mutants killed by the test named for each**, the original
  restored and read back. The first run killed 17: the two survivors (`-exec` and `$` expansion) lived because another
  rule rejected the test command first (`\;` is an operator, `echo` is not a producer). The reject cases now isolate one
  guard each, and that is the only change between the two runs.
* **Kill switches (tested in `test_path_norm.py`):** off by default, `CHEAPER_LAYER_PATH_NORM` = `shadow` or `on`, a
  typo is off, `CHEAPER_LAYERS_DISABLE=1` and the `x-cheaper-layers-off` header (`path_norm`, `all`; another name leaves
  it on) beat the env. `shadow` returns the caller's own object (asserted with `is`).
* **Latency, measured with `layer_kit.timed`** on distinct blocks (a repeated block would let the memo answer most of
  them), cold memo, on a loaded Mac (load 11 to 19): the committed test shape, 12 blocks and 2.2 MB and 42,000 paths,
  cold p95 **56.5 ms**, warm **1.1 ms**; a 2-block request cold **0.3 ms**; the same shape at 30 blocks, 5.5 MB and
  105,000 paths, cold p95 **145 ms** (inside the 200 ms budget, and a request that size would not fit a context window).
  A steady-state turn sees one new block and answers the rest from the memo.
* **Never raise:** garbage bodies, a non-dict `input`, an unhashable id and a sink that throws all return the caller's
  object or the applied result.

## 8. Unverified, stated now

* **Token counts.** No tokenizer is bundled and none is public for the served models: every token figure is a proxy
  (CENTRAL one per strip, UPPER one per character, totals at 4 characters per token). The savings are real
  characters and unknown tokens.
* **How often an eligible block exists** on live traffic, and how much `producer_kind` misses (`cd x && find .`, other
  redirects, a `Bash` tool under another name). Neither can be measured without wiring `shadow`.
* **Model behaviour.** That the stripped path resolves to the same file is observed on the file system. That a model
  copies it into `Read` or `Edit` correctly is not.
* **`cd` with `CDPATH`.** `cd x/y` searches `CDPATH` and `cd ./x/y` does not, so a path copied into `cd` could resolve
  elsewhere on a machine that sets it. Not tested; this Mac's value was not read. A wiring owner who cares can keep
  the `./` for `cd` or accept the risk.
* **Other `find` and `grep` implementations.** Observed only on this Mac (`/usr/bin/find` and the harness `find`);
  GNU `find` and Linux `grep` were not run.
* **Clients other than the one whose tool is named `Bash`.** Other clients name their shell tool otherwise and get no
  rewrite, which is the safe direction.
* **Turning it on mid-session** moves the cached prefix once (section 4); the size of that write is the wiring owner's
  to measure, and the stage order against `diff_context` and `tool_compress` is theirs to settle.

## 9. Follow-ups proposed (none started)

1. **Wire `shadow` only, behind the owner's seam,** so counters (blocks seen, eligible, strips, producer shapes; never
   text) answer the two open numbers above. If eligible blocks are rare, leave the layer unwired or remove it: the
   ceiling does not justify more code.
2. **Settle the `tool_result` stage order once,** with `diff_context` (PR #33), `tool_compress` and `substring_hoist`,
   in one wiring change, so no two stages parse the same blocks.
3. **A `cd` guard** if the owner wants the CDPATH case closed before `on`.
