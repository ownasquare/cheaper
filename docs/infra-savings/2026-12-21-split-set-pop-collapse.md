# pop_collapse: boundary doc and measured ceiling (no code)

Written 2026-12-21 on `origin/dev` `d7d9979` (branch `claude/pop-collapse-8d7342`). Spec:
`2026-12-21-split-set-spec.md` section 4. Survey: `2026-12-21-split-set-survey.md` sections 3 (row 4), 4 and 5 (item 4).
**observed** means I ran or read it in this session; **relayed** means a sibling doc or note says it and I did not
re-derive it; **inferred** means I did not check it. A grep that matched nothing is written "my grep did not match".

## Result

No `pop_collapse.py` is built. In four Python corpora there is **no run of three or more `recv.pop(...)` statements**,
adjacent or loose, on any receiver and with any arguments (section 3). The spec's rewrite, one dictionary construction,
is sound only where a literal dict was assigned in the statement just before (section 1), and that shape occurs 0
times. The one rewrite that is sound without knowing the dict, a loop, is not the spec's rewrite and nets about 0 tokens
at the spec's threshold of three (section 4). The deliverable is this doc, a board row and `LANE DONE`. Nothing is wired,
no `LAYERS` name or `features.py` row is added, no script is committed, and no code PR exists. The doc and the board row
travel in one docs-only PR.

## 1. What `pop` does, and when a collapse is sound (observed on CPython 3.11.0, `pm_equiv.py`)

| Fact | Result |
|---|---|
| `{}.pop('a')` | raises `KeyError` |
| `d = {'a': 1}; d.pop('a')` | returns `1` and removes the key |
| `{}.pop('a', None)` | returns `None`, never raises |
| `[10, 20, 30].pop(0)` | the same statement shape pops a **list** by index, so `x.pop(k)` alone does not say "dict" |
| `{1: 'x'}.pop(True)` | returns `'x'`: key equality is Python equality |

A collapse to the spec's "single dictionary construction" is sound only when **all** hold:

1. The pop is a bare statement, so the returned value is unused.
2. Every key is a literal.
3. The dictionary's contents are known in the same block: the statement just before is `d = {literal keys: ...}`, so
   `d` is a fresh object with no alias. Then each popped key must be in the literal (or the pop carries a default), or the
   original raises `KeyError` and the rewrite would delete the exception. Dropped values and defaults must be pure.

Without 3 the result is unknowable, and with it the work is partial evaluation. The only rewrite that needs no knowledge
of the contents is a **loop**, `for _k in (k1, k2, k3): d.pop(_k)`, which runs the same calls in the same order (so the
`KeyError` and the partial state are unchanged) and works for a list too. It is a loop roll, the inverse of loop
unrolling, not "a single dictionary construction". I price both in section 4.

## 2. Boundary with the siblings (observed unless marked)

| Neighbour | What it is | Verdict for `pop_collapse` |
|---|---|---|
| `dict_update_collapse`, `set_add_collapse` (dict-update set, spec 1 and 4) | Spec only. Its survey (sections 3 and 4) assigns `dict_update_collapse.find_runs` as the one run-finder (same receiver, purity, alias check) that layer 4 imports. Worktrees `layer-dict-update-bf435a`, `-df3bfc`, `layer-set-add-192ccb`, `-5f1f41`: 0 commits ahead of `origin/dev`, `git status --short` empty. | Same family, a run of mutating calls on one container. If this is ever built it **imports that finder and adds a `pop` mapping**; it writes no second one. `d.update(a=1); d.update(b=2)` merges into one call without knowing `d`; **no such merge exists for `pop`**, which is the one real difference. |
| `method_collapse` (dict-expand spec 4) | Common-subexpression elimination: the first of three repeated calls stays, later ones become a binding. Its survey (premise 4) wants an allowlist of pure methods. | Different mechanism. Pops with different keys are not repeated calls, and their result is unused, so a binding saves nothing. Not an overlap, contrary to the survey's family reading (inferred, there). |
| `dict_norm` (dict-norm spec 1) | Sort and deduplicate the keys of a dict **literal**. At my first check its worktree had two untracked files, a ceiling script and its test, and no commit; it is now PR #39 (boundary doc and ceiling script). | Different edit, same parse domain. Neither imports the other. |
| `partial_eval` (layers-c spec 1) | Spec 1.2, which I read: "Expressions that evaluate to constants, dead branches, and redundant assignments are replaced with their results." Branch `wt/layer-partial-eval` tip `49cd6f1` is unmerged, 2 commits ahead, and its worktree has uncommitted edits. | The survey's "with the literal this is `partial_eval`" holds for the spec's wording and **fails for the code**: my grep of its 611-line `partial_eval.py` at that tip (`git show`, not the dirty worktree) for `pop`, `ast.Dict`, `Subscript` found only `stats.update`, `_memo.popitem` and `covered.update`, while the control `ast.BinOp` matched twice. It folds integer-literal arithmetic. No landed or branch analyzer evaluates dict state. |
| Open PRs | `gh pr list -R ownasquare/cheaper --state open`, read twice: 11 at the start, 17 at the end (#25 to #42, without #26). None of the other 16 adds a file whose path contains `pop_collapse`, `dict_update`, `set_add`, `method_collapse` or `partial_eval` (control: the same filter finds `multi_probe` in #38). #39, the `dict_norm` lane, is the only one whose added lines name `pop_collapse`; it says a `pop` merge "removes keys, so it cannot create a repeat; no overlap with a dedupe", which agrees with this table. | Nothing to reuse and nothing to collide with. |
| `x-cheaper-literal` | The marker spec 4.3 needs ("dictionaries marked as needing incremental modification"). | `git grep -c -F 'x-cheaper-literal' origin/dev -- cli` printed nothing, while the control `x-cheaper-layers-off` matched `cascade.py`, `decompose.py` and `delta_context.py`. It is proposed in specs and read by no code. |

## 3. Measurement (observed; `ast`, Python 3.11.0; scripts in the shared notes folder, not in the repo)

Corpora: this repo's tracked `.py` at `origin/dev`; **every distinct `.py` blob reachable from `origin/dev`** (the
`git log -p` view, deduplicated by blob id); the CPython 3.11.0 stdlib without test directories; and the `pip` and
`setuptools` that sit in its `site-packages`. The last two are an outside baseline, not Cheaper traffic. Tokens are
`layer_kit.est_tokens` (`int(chars / 3.5) + 1`, `layer_kit.py:300`) applied to the parsed files' characters.

| Corpus | Files | Est. tokens | Bare `.pop(...)` statements, any receiver | Adjacent runs of 2 | Adjacent runs of 3 or more | Loose: 3 or more on one receiver in one block |
|---|---|---|---|---|---|---|
| repo tree, `d7d9979` | 106 | 574,572 | 11 | 0 | **0** | 0 |
| repo, all history blobs | 306 | 2,928,696 | 29 | 0 | **0** | 0 |
| CPython stdlib | 661 | 3,364,122 | 70 | 1 | **0** | 0 |
| pip and setuptools | 709 | 2,546,187 | 72 | 2 | **0** | 0 |

Call-site census over the same files: the tree has 26 `.pop(` calls (1 with no argument, 14 with one, 11 with two) and
11 of them are bare statements; the stdlib has 280 calls, 110 of them with no argument (list and set pops), 70 bare.
`git log -p origin/dev -- '*.py'`: 45,092 added lines, 27 contain `.pop(`, 7 begin a statement with a name or attribute
receiver, and none is adjacent to another.

Controls on the instrument:

- **Known answers.** A five-fixture self-test: the spec's shape is found and priced, a run of 2 is left alone, three
  pops on an unknown `d` get only the loop, a missing key with no default is refused, and pops split by a `print` are not
  a run.
- **An independent text instrument** (no `ast`, `pm_text_check.py`) agrees: tree 7 statement-start pops (name or
  attribute receivers only; the wide `ast` count of 11 adds 4 on subscript receivers, which I listed: `s["timeseries"].pop("now")`
  and `s["freshness"].pop("age_seconds")` in two test helpers, `test_layer_events.py:125-126` and
  `test_layer_shadow_summary.py:115-116`, adjacent but on different receivers), stdlib 70 = 70. The one
  text-only hit, `multiprocessing/managers.py:943` `kwds.pop('incref', True) and`, starts a continuation line inside an
  expression, so it is not a statement and `ast` rightly leaves it out. This explains the earlier 37-versus-36 gap.
  On adjacent runs of two the stdlib differs, text 2 against `ast` 1, and both are explained. `inspect.py:1034-1035` is a
  real pair of zero-argument `self.stack.pop()` statements (list pops), which the wide finder counts.
  `pickletools.py:2478-2479` straddles a block edge: the first is the last line of a `while` body at 20 spaces and the
  second follows the loop at 16, so `ast` rightly sees two statement lists. Neither pair changes the 0 for runs of three.
- **Corpus size agrees with another lane.** The split-collapse lane's own count of this repo is 106 files and about
  574,683 estimated tokens, and 306 history blobs (relayed from its notes file). Mine: 106, 574,572 and 306.
- **The finder was widened** to any receiver expression, any arguments and zero-argument pops, and a loose count was
  added. The 0 for runs of three holds in all four corpora under both.

## 4. Sign: what the two rewrites would price (observed, `pm_sign_table.txt`; synthetic, because the population is empty)

Fixtures: a function body, 4-space indent, n literal pops, keys of 4, 12 and 24 characters, with and without `, None`.
The construct fixture's dict holds the n popped keys plus 2 kept entries. Each cell is `est_tokens(before) - est_tokens(after)`;
a lexical count (`\w+|[^\w\s]`) is a sensitivity check, shown in brackets where it differs in sign or by much.

| Rewrite | n = 3 | n = 4 | n = 6 | n = 10 |
|---|---|---|---|---|
| spec: `d = {literal}` plus pops becomes `d = {remaining}` | +25 to +64 | +33 to +85 | +49 to +128 | +83 to +214 |
| loop roll, no default | **-1** [lexical +1] | +2 | +7 to +8 | +19 |
| loop roll, with `, None` | +2 to +3 | +7 | +16 | +34 to +35 |

- The spec's rewrite always shrinks when it fires, since it deletes the pop lines and the popped entries. The sign is not
  its problem; the **population** is (section 3).
- The loop's sign at the spec's own threshold of three depends on the estimator (-1 against +1 without a default), so it
  is unverified there. It is clearly positive from four pops or with a default.
- The only two real priced runs (pip, length 2): the loop nets 0 estimated and -2 lexical tokens, and the construct is
  refused (`no-literal-assign`).
- No request was rewritten, so nothing is booked as `tokens_spent` or as tokens avoided. A measured loss would be booked
  as `tokens_spent`, never as 0 avoided.
- **Ceiling: 0 estimated tokens** over about 8.84 M scanned (history 2.93 M, stdlib 3.36 M, pip 2.55 M; the tree is
  inside history), 0.000%. That is "no occurrence in these corpora", not a bound for Python inside real prompts.

## 5. The priced rewrites are sound where section 1 says (observed, `pm_equiv.py`)

Each rewrite and its original were executed and compared on the returned dict, the exception type and the dict state
after an exception.

- **Wild block** (duplicate keys, missing keys, originals that raise; 400 per rewrite): 629 same, 0 different. The
  analyser refused 171 (for example a no-default pop of a missing key). The original raised in 189, and the rewrite
  raised the same exception with the same state.
- **Strong block** (distinct keys, input holds every key; 400 per rewrite): 800 same, 0 different.
- **Mutants through the same comparison:** dropping the last key was caught 48 of 400 (wild) and **400 of 400** (strong);
  dropping the default 205 of 208; adding a stray entry 229 of 229 (wild) and 400 of 400 (strong).
- **Two instrument faults, fixed before these numbers:** my first negative control printed `False` because its fixture's
  last key repeated an earlier one, so dropping it changed nothing; and my first stray-entry mutant was a no-op because its
  pattern never matched the text. The wild block's weak 48 of 400 is the same fixture effect, so I rely on the strong block.

Limit: Python only, these two rewrites only, the fixtures above only.

## 6. Spec premises and survey checks

| Premise | Verdict | Evidence |
|---|---|---|
| 4.1: runs of pops on one dict exist and are sent in full | **fails** in these corpora | section 3: 0 runs of three. Closest real code: two test helpers pop `s["timeseries"].pop("now")` then `s["freshness"].pop("age_seconds")`, adjacent but on different receivers |
| 4.2: the final dict is built "when the popped keys are pure" | **holds only with a literal dict just before** | section 1; 0 occurrences |
| 4.2: the original "remains in the local cache" | **fails as a recovery path** (relayed, survey section 5) | the gateway runs no tool loop; at most an in-memory measurement aid, and nothing derived from a prompt goes to disk |
| 4.3: skip runs under three | holds, and is the threshold used | section 3 |
| 4.3: skip dicts "marked as needing incremental modification" | **no marker exists** | `x-cheaper-literal` is read by no code (section 2) |
| Survey 5.4: return value unused, keys literal, contents known | **holds** | section 1, by execution |
| Survey 5.4: "with the literal this is `partial_eval`" | holds for the spec text, **fails for the code** | section 2 |
| Survey 5.4: "expect a ceiling near zero" | **holds**; it is 0 | section 3 |
| Survey 3 row 4: partial duplicate of four siblings | holds for `dict_update_collapse` and `set_add_collapse` (one finder); **fails for `method_collapse` and `dict_norm`** | section 2 |
| Spec 7: tokens and dollars logged apart from routing savings | not exercised | nothing was rewritten, so `layer_events` was not used |
| Spec 8: p95 under 200 ms, a kill switch | not exercised | no code, so no `layer_kit.timed` run and no `CHEAPER_LAYER_POP_COLLAPSE` switch |

## 7. If someone builds it anyway

- Import `dict_update_collapse.find_runs` once that layer lands; add only a `pop` mapping and the "contents known" check
  of section 1. Write no second finder.
- Relayed from the survey, not re-derived: scope user `text` and `system` blocks and never a `tool_result` (the harness
  copies `old_string` from what the model was shown); Python only; `ast` for positions only, exact-span replacements on the
  original text, never `ast.unparse`; a pure function of the block, so the cached prefix does not move; no change to any
  request in `shadow`.
- Build the construct rewrite only. The loop roll nets about 0 at three and rewrites code the model may quote back.
- Before any code, show a non-zero count of the construct shape. A shadow count over real traffic (counts and hashes, no
  prompt text) is the cheap way, and it is what this lane could not do.

## 8. Not measured, unverified

- **Python inside real prompts.** No transcript was read, by rule. This repo, its history, the stdlib and pip with
  setuptools are not Cheaper traffic.
- **Other languages and forms.** `del d[k]` runs, JavaScript `delete o.a; delete o.b`, and a dict made by `dict(...)`,
  `{**a}` or a comprehension (not recognised as "contents known") are not counted. The spec says dict pop.
- **Real tokens and dollars.** `est_tokens` is a coarse, deliberately high estimator, not a measurement.
- **p95, memory and the cache-prefix effect.** Nothing was built or timed.
- **Whether `dict_update_collapse` finds runs.** Its lane has no code, and I do not know its ceiling.
- **`partial_eval`'s uncommitted edits.** My grep read the branch tip `49cd6f1`, not the dirty worktree.

## 9. Process, and where the scripts are

The dispatcher's survey did the issue, backlog and planning phases. This lane did step zero (this doc), the measurement,
the differential check and two advisor reads of the transcript, one before the doc (it caught the weak equivalence
fixtures, the half-checked sibling state and a mislabelled report key) and one before closing (it caught the stale
open-PR list and the unexplained runs-of-two gap). The implement, review, QA, UAT and audit
phases are N/A because no code exists; the Process-deviation row on the board says so. Scripts and outputs are in
`/Users/fortunevieyra/Library/Application Support/Claude/side-session-notes/local_76047597-43a6-463f-9fb8-881050865d91/pop-collapse-ceiling/`
(`pm_core.py`, `pm_run.py`, `pm_wide.py`, `pm_text_check.py`, `pm_equiv.py`, `pm_report.json`, the sign table and the
saved outputs), not in the repo. They read this repo through `git` and the stdlib through `sysconfig`, never a transcript.
