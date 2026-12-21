# `method_extract`: step zero, ceiling and boundary (split-collapse set, layer 2, wave 1b)

Written 2026-12-21 on a branch cut from `origin/dev` `db770c1`; every measurement below is pinned to that commit
(`origin/dev` has moved since). **observed** = I read it or ran it in this thread; **relayed** = a sibling doc or the
board says it and I did not re-read the primary source; **inferred** = reasoned, not checked; **unverified** = nothing
here can check it. A grep that matched nothing is written "my grep did not match"; each one ran beside a positive
control. No transcript, harness history or live traffic was read. The only local data I counted is the ledger's
session column (counts only, read-only, section 4c).

Spec: `2026-12-21-split-set-spec.md` section 2. Survey: `2026-12-21-split-set-survey.md` sections 3 and 5 (item 2).
Rules: `2026-12-21-setnorm-set-lane-rules.md`. Reproduce with `scripts/method_extract_ceiling.py` (section 8).

## 1. Verdict

**NO-GO for a `method_extract` layer. The lane ends as this boundary doc, a ceiling script and its known-answer
tests. No layer module, no `LAYERS` name, no `Feature` row, no wiring, no `app.py` change, no second reference table.**

The reopening rule, written before the first number was computed:

> Build `method_extract.py` only if, in a window that could be one request, a group of three or more methods of one
> tier clears break-even under the conservative cost set (`hoist_constants`, section 2), AND those copies sit in a zone
> the layer may rewrite, AND a table and a session key exist to carry the pointer.

1. **This repo's own Python has nothing to extract (observed).** At the spec's three-copy guardrail the net saving is
   **0 tokens in every window kind and tier** under the conservative set. Under the optimistic set it is **19 tokens**
   (tier `names`, and 32 at `struct` over the whole tree): four `@property` forwarders in `router.py`.
2. **The larger numbers are not class-method copy-paste (observed).** The n>=2 sensitivity rows that reach 0.5% of a
   window are the same file at two paths. With those groups removed, the same rows are 0 to 36 tokens.
3. **A class-heavy corpus has a small mean and a real tail (observed).** CPython's standard library: 0.014% of tokens
   for a one-file request at the strict tier; CPython's own test suite: 0.076%, but its best single file saves 20.5%.
   Whether live traffic has that tail is `unverified` and cannot be measured without reading transcripts.
4. **The copies are where the model quotes them back (inferred, section 4d), the table is not mine and not landed
   (observed, section 3), and no session key has reached the gateway (0 of 94 ledger rows, observed, section 4c).**

Points 1 and 2 say there is no ceiling here to build for; points 3 and 4 say that even a real tail could not be
shipped as `on` today. The only honest next step is counters in the pass that already owns the table (section 7).

## 2. Definitions the spec left open (survey 5.2)

**"Class-method pattern", without a model.** The `def` or `async def` directly inside a `class` body, decorators
included, grouped by a key at one of five tiers (`scripts/method_extract_core.py`; `ast` supplies spans and keys only,
and the text measured is the exact source, never `ast.unparse`):

| tier | two methods are the same when | what a later copy must also say |
|---|---|---|
| `exact` | the dedented text is identical | nothing |
| `own_name` | identical except the method's own name | that name |
| `alpha` | parameters and locals are consistently renamed, by first appearance (`a + b` is not `a + a`); attributes, globals, callees, keyword names and constants stay | each renamed name |
| `names` | every identifier is abstracted by first appearance, constants kept: the spec's "names abstracted" | each differing name |
| `struct` | identifiers and constants are abstracted: the loosest "same shape" | each differing name or constant |

**"A short application the model can see in the same request".** The first copy in the request stays literal and
gets a tag (it is the definition, so it is visible by construction and cannot be compacted away while a later copy
survives). A later copy becomes a pointer plus only the pairs that differ from the first: `§n[old>new,...]§`. The
sibling's grammar has `§n§` and `§n=text§` and **no parametrised use**, so the parametrised tiers need a grammar
change in the table owner's file (section 3). Break-even, per group of n copies with full size F tokens, pointer p,
tag t, legend L and binding tokens b:

    net = sum over later copies of max(0, F - p - b)  -  t   (a copy that does not pay stays literal)
    request net = max(0, sum of the groups with net > 0  -  L)         (the legend is paid once)

Exact copies cost no binding, so a group pays only when `(n-1) * (F - p) > t + L`. Two cost sets, both estimates
(`chars_estimate`, no tokenizer is in the tree): **optimistic** 3.5 chars per token (the over-counting
`layer_kit.est_tokens` ratio), p 2, t 2, L 20, an upper bound; **hoist_constants** 4.5 chars per token, p 4, t 5,
L 60, the constants `substring_hoist` uses, repeated by value because its branch is not merged. A 15-token forwarder
(the size of the four in `router.py`) needs seven copies to pay under the conservative set; a 100-token method needs
two.

## 3. Boundary: the one table, and who else wants it

**The table I would share is `substring_hoist`'s inline online dictionary (observed, read-only, not copied).** Branch
`claude/layer-substring-hoist-850bc5`, commits `4f9f789` (step zero) and `0873d76` (library, shadow-first, unwired); no
pull request (`gh pr list` shows #1 to #34 and none is it); nothing of it on `origin/dev` (my `ls-tree` of
`cli/assets/gateway/app/` printed no `substring_hoist.py`, and printed `max_tokens_adapt.py` as its positive control).
Its mechanism: a definition at the first rewritten use (`§n=text§`), later uses `§n§`, a legend once, a rewrite of block
i that depends only on blocks 0 to i (so the prefix stays stable), a session gate keyed on the session id. Its units are
a paragraph (160 characters or more, blank-line bounded, keyed by a digest of the text), a line of 48 or more, and a
path prefix. `method_extract` would add exactly two things to it: **a unit finder** (the method as one unit, found by
AST, which matters only when a method has a blank line inside) and **a parametrised use** for the renamed tiers. Both
belong in that file, behind its kill switch, not in a second module with a second table.

The owner decision of board row 103 (which set owns the one "repeated text becomes a pointer" mechanism; row numbers are
line numbers of the board at `db770c1`) is **still open (observed)**: `fragment_cache` ended at its own NO-GO (relayed), and `boilerplate_extract` is described as owning
"any model-visible label scheme" (fragment survey, section 2). Nothing below depends on which table wins, because the
ceiling in section 5 does not.

| neighbour | unit | state I saw | boundary |
|---|---|---|---|
| `substring_hoist` | paragraph, line, path prefix | library on an unmerged branch, no PR | the table; its paragraph unit already covers an exact method of 160 characters or more with no blank line inside, when nothing adjoins it (an upper bound) |
| `string_intern` (intern 1) | a literal inside a line | PR #31, boundary doc, ceiling 0.013% to 0.084% | a literal is not a method |
| `assert_extract` (dict-expand 2) | an assertion pattern | spec and survey only | same family, same table, same quote-back problem; tests are where the model writes `old_string` |
| `except_extract` (setnorm 2) | an except handler | a thread is running (board row 99) | same family |
| `sig_cache` (array-trunc 2) | a signature | thread running (board row 95) | its survey already says "agree one repeated-text tracker with `substring_hoist`" and that "session-level" fails because the harness resends everything |
| `class_hoist` (class-hoist set) | a class-body attribute | a spec file, uncommitted, in a sibling worktree (`classhoist-dispatch`) | a different node (`Assign` in a class body); a shared walker should be one function, not two |
| magic-method, property and decorator extraction | `__repr__`, `@property`, `@decorator` | named only in the owner's exclusion lists | my search of all 232 refs (`docs` only, 11 spellings) matched three files, all prose lists (the dict-update spec and survey, and this set's spec), and `git ls-tree` found no file on any ref named for them; `method_extract` matched three files on 25 refs as the positive control. **If any is specified later it takes the slice this lane would have had:** the only three-copy group in this repo is four `@property` forwarders |

## 4. Premise checks (survey section 5, item 2, and its preamble)

| premise | verdict | evidence |
|---|---|---|
| (a) "the same class-method definition is repeated across multiple classes" | **fails here, small elsewhere** | section 5: 0 tokens at three copies in this repo; 0.014% to 0.28% in `Lib/` |
| (b) a "short application" the model can see in the same request | **holds only with the first copy as the definition** | section 2. If a client compacts the first copy away, or the provider clears an old `tool_result` that held it (`layers.py` reads `context_management`), later pointers lose their definition (inferred, from `substring_hoist` step zero 4e). Whether the model applies `§n[old>new]§` exactly is `unverified`: nothing here can call a model |
| (c) "session-level" | **no key exists** | below |
| (d) text the model must quote back | **the zone is the problem** | below |
| (e) "the original methods remain in the local cache" | **no recovery path** | the gateway runs no tool loop and the model cannot ask a proxy for anything. The only honest meaning is an in-memory, bounded measurement aid, never on disk. This lane stores nothing: the script reads git and writes only a counts file |
| (f) real duplication is "usually inheritance, not copy-paste" | **not testable from text, but the split is measured** | below |

**(c) The session key.** `app.py:1034` and `:1507` read `request.headers.get("x-session-id") or ""`, as an optional chat id
that is "absent for clients that don't send it"; the retired `x-cheaper-session` is not to be re-added, and
`test_app.py:377` calls `x-session-id` "the surviving third-party client contract" (observed). The ledger on this Mac
(`~/.cheaper/metrics.db`, last written 2026-12-20 22:59, opened read-only, counts only): `decisions` has **94 rows and
0 with a non-empty `session`**; `layer_events` has **0 rows**. That reproduces the board's relayed 0 of 94. My grep of
`x-session-id` over `cli/` at `origin/dev` printed the two readers, one comment and three test files and no sender
(positive control: `x-router-bypass` printed hits in at least five files); third-party clients are unread, so what they
send is `unverified`, and the ledger's 0 of 94 is the only evidence of what has arrived. **No "conversation anchor" exists in code (observed):** my grep for `anchor` over
`cli/assets/gateway/app` matched only week anchors in `metrics.py`, `periods.py`, `export_fmt.py` and `reporting.py`,
so the survey's "shadow may key on the conversation anchor" names something nobody built. Both shipped
`cache_prefix.py:397` and the unmerged `substring_hoist` stand down with reason `no_session` when the header is
missing, so **on the traffic the ledger shows they do nothing, shadow included** (observed in the code; the traffic
claim is as good as the 0 of 94). A stateless per-request count is a pure function of one body and needs no session;
only `on` needs one, for the activation index that stops a warm cached prefix from moving. The `sig_cache` survey adds
that "session-level" is not needed for correctness at all: the harness resends its whole history, so a repeat is visible
inside one request (relayed).

**(d) Quote-back.** A class method reaches the gateway as file contents in a `tool_result`, or as pasted user text.
The model copies a method into an edit's `old_string`, and an exact-match edit fails if the view differs from the file,
so a rewrite of a `tool_result` method is a bet that no later `tool_use` quotes it. I measured no quote-back rate: it
needs real `tool_use` inputs, which means transcripts, which I did not read. Default scope would be user `text` and
`system` blocks only (Python only), and `shadow` until a rate exists. One thing I did see: this session's own `Read`
results are line-numbered (a number and a tab before each line). If the clients behind the gateway do the same
(inferred), two reads of one method at different lines differ in their prefixes, so an `exact` text key never matches
across them unless the unit finder strips the prefix first. That applies to `substring_hoist`'s paragraph key as well.

**(f) Inheritance.** An inherited method has no second copy, so text duplicates cannot test that claim. What they do
show is where the copies that survive sit, by the groups at the strict tier and three copies (member tokens after the
first, hoist ratio): `Lib/` 67 groups, 9,158 tokens, of which 38 groups and 8,084 tokens (88%) are in classes joined
by a base class defined in the corpus (sibling overrides) and 29 groups and 1,074 tokens in classes with no such link;
`Lib/test` 259 groups, 13,335 tokens: 144 groups and 6,155 tokens (46%) unlinked, 85 and 5,057 linked, 30 and 2,123 in
one class; this repo: no group at all. So the survivors are mostly sibling overrides, not copy-paste, in library code,
and about half unlinked fixture code in a test suite.

## 5. Measurement

**5.1 What was read (observed).** `scripts/method_extract_ceiling.py` reads this repo's `.py` files with `git ls-tree`
and `git show` at `db770c1`, and its history with `git log --name-only` and `git show -U0`. **Denominators:** 106 files,
106 parsed, 0 parse errors; 103 classes, of which 58 have no method; **146 direct methods**; 2,011,000 characters of
Python, of which methods are 6.32%; median method 178.5 characters, 81 methods of 160 or more, the largest 45,478.
History: 535 commits on `origin/dev` at my first fetch, 392 non-merge commits that add or change a file, 84 that touch
a `.py`. Windows (a guess at one request, none a traffic measurement): `file` 106; `commit` 74 (the post-image of every
`.py` a commit touched, two or more; correlated with the tree and with each other); `dir` 4; `repo` 1 (an upper bound,
never one request); `added` 84 (only methods that overlap a line a commit added). Positive and negative controls are
in the tests (section 8): three 450-character copies net 127 tokens (hoist) and 232 (optimistic); three different
methods net 0.

**5.2 This repo, net tokens summed over each kind's windows (tier `names`, the spec's "names abstracted").** H is
`hoist_constants`, O is `optimistic`. "Copies" are the same file at two paths.

| windows | n>=3 H | n>=3 O | n>=2 H, all / no copies | n>=2 O, all / no copies |
|---|---|---|---|---|
| file (106) | 0 | 19 | 0 / 0 | 36 / 36 |
| commit (74) | 0 | 19 | 8,409 / 0 | 11,285 / 36 |
| dir (4) | 0 | 19 | 0 / 0 | 59 / 59 |
| repo (1) | 0 | 19 | 0 / 0 | 69 / 69 |
| added (84) | 0 | 0 | 5,888 / 0 | 7,883 / 0 |

At tier `exact` the n>=3 columns are 0 and 0 everywhere, and n>=2 O is 27 (file), 11,276 (commit; 27 without copies), 43
(dir), 53 (repo), 7,883 (added; 0 without copies). The largest share of any window is 26.8% (a commit window that holds
both copies of a file; 0.08% once those are removed) and 21.4% for an `added` window.

**5.3 What the numbers are made of (observed).** The current tree has five `exact` groups of two: `passthrough` in
`GeminiDecision` and `KimiDecision`, the `@property` forwarders `tier`, `model` and `reason` in `MetaRoute` and
`QwenRoute`, and a test double `Boom.record` in two test files. Each is 11 to 16 hoist tokens. The only group of three
or more is `model` and `reason` across those two route classes (tier `names`, four members of 15 tokens). The commit and
`added` windows with thousands of tokens are one file held at two paths, `cli/assets/gateway/app/metrics.py` and
`gateway/app/metrics.py` (a `Metrics.summary` of up to 1,736 tokens in each): a whole-duplicate block, which
`incremental-tools` and `tool-result-reuse` own (relayed, `substring_hoist` step zero section 3). It is not class-method
copy-paste and no class-method layer should claim it.

**5.4 The same measurement on class-heavy corpora (observed; sensitivity, not this repo).** `--tree` reads a directory
with no history, so only file, dir and tree windows exist. `exact` tier, three copies, conservative set, and the
loosest corner (`struct`, two copies, optimistic), as a share of window tokens:

| corpus | methods | file windows (mean 4.2k tok) | dir windows (mean 62k to 114k tok) | whole tree | best single window |
|---|---|---|---|---|---|
| this repo | 146 | 0.000%; loosest 0.006% | 0.000%; loosest 0.010% | 0.000%; loosest 0.013% | 0.000% (strict) |
| `Lib/` without tests, 580 files | 11,148 | 0.014% (11 of 580 have a group); loosest 0.448% | 0.258%; loosest 0.856% | 0.280%; loosest 0.914% | 1.58% a file; 1.65% a dir |
| `Lib/test`, 769 parsed of 771 | 30,172 | 0.076% (66 of 771); loosest 1.628% | 0.213%; loosest 1.981% | 0.222%; loosest 1.989% | **20.5%** a file; loosest 58.9% |

**5.5 Reading.** The mean is small everywhere: at most 0.28% of the tokens of a directory-sized window under the
conservative set, and a directory of 62k tokens is a generous guess at one request. The tail is real: one CPython test
file would shrink by a fifth at the strict tier, and its whole directory of fixtures by less than one percent. This
repo, which is mostly module-level functions (methods are 6% of its Python), has no tail at all. What a customer's
sessions look like is `unverified` and is the one question this lane cannot close.

## 6. Not measured, and not claimed

- **Live traffic.** No transcript, ledger prompt or request body was read. Whether customers' sessions carry class-heavy
  code, how often three copies share one request, and the quote-back rate are all `unverified`.
- **A tokenizer.** Every token figure is a character count over a ratio (3.5 or 4.5). Token-dense identifiers may cost
  more than the ratio gives; the conservative set credits fewer tokens as saved, the optimistic set more.
- **The model.** Whether it reads `§n[old>new]§` and rewrites the method exactly, or copies a pointer into a tool
  call, is `unverified` (nothing here can call a model). A mistake costs a failed edit and a retry.
- **Dollars.** Tokens only. A saved token here would be valued at the `cache_read` rate (the lowest) in the ledger, and
  I did not price it. Spec section 7's tagline and dashboard categories are not touched (survey section 4).
- **Latency.** No layer exists, so there is no `layer_kit.timed` p95. A smoke run over this repo's 106 files and 40
  commits took 3.0 s wall (0.9 s user), and `Lib/`'s 580 files and 11,148 methods across five tiers took 4.8 s wall on
  one core: an order of magnitude only, to be re-measured under `timed` if an analyser is ever built.
- **Languages.** Python only (the spec's constraint); `cli/src` JavaScript classes are not read. **Commit windows** are
  post-images and overlap each other and the tree, so their sums are not independent samples. **`Lib/`** is not this
  product's traffic: it shows what a class-heavy corpus gives, nothing more.
- **Other layers' code.** I read `substring_hoist` from its branch (read-only, copied nothing) and no other sibling's
  code; every other neighbour is judged from a spec, a survey or the board.

## 7. What would reopen it, and the follow-ups (none built here)

1. **Counters in the table owner's shadow pass.** The one thing that answers the tail question is counts, not text:
   per request, how many method units form a group of three or more at each tier, and the net under the conservative
   set. It is a small addition to the pass that already walks the blocks, so it belongs to whoever lands the table.
   A stateless per-request count needs no session id; only `on` needs one (4c).
2. **The open owner decision** (board row 103): which set owns the one pointer mechanism. This lane has no second
   table to retire whichever way it goes.
3. **If magic-method, property or decorator extraction is ever specified**, the `@property` forwarders in `router.py`
   are its slice and not this lane's; if none is, the slice is below break-even anyway (7 copies of 15 tokens).
4. **The unit finder.** If the owner wants the method as one unit, the walker is `extract_methods` in
   `scripts/method_extract_core.py`; a table owner may import its approach, not its file (it is a measurement script).

I propose no new session: item 1 changes another lane's unmerged file, and I may not edit it or message that lane.

## 8. Files, tests, mutation check

- `scripts/method_extract_core.py` (tiers, normalisation, binding cost, break-even), `scripts/method_extract_ceiling.py`
  (git corpus, windows, `--tree`), `cli/assets/gateway/tests/test_method_extract_core.py` and
  `test_method_extract_ceiling.py`. They import nothing from `cli/assets/gateway/app`, touch no handler, `router.py`,
  `decide`, `fingerprints_*`, effort code, `tagline.js` or `dashboard.html`, add no `LAYERS` name and no `Feature` row.
- **Tests:** 21 passed in 2.34 s through `heavy-run --local` on the two files above (exit 0). Every expected number is
  worked out by hand in the test file's docstring, not copied from the script: three 450-character copies net 187
  before the legend and 127 after (hoist), 252 and 232 (optimistic); a copy of 18 characters ties its pointer and
  stays literal, one of 19 pays 1; `a + b` is not `a + a`; an attribute spelled like a parameter stays an attribute.
- **Mutation check:** 25 mutants, each on a copy of the four files (never the worktree), after a control of 21 passes.
  **All 25 were killed by the test named for them**; none survived and none was an equivalent mutant. They break:
  the three-copy floor (`>=` to `>`), the strict `saved > 0`, the tag, the legend, the losing-group filter, the bracket
  characters, the binding cost, the token floor, the first copy being replaced, the alpha rule (any string, not only
  bindings), own-name abstraction, parameter collection, the bool-is-structure rule, the decorator start line, the
  file-copy basename and same-path rules, the shared-base-must-be-defined rule, the 160-character paragraph floor, the
  pure-deletion range, the overlap `and`, the no-copy filter, the two-file commit window, the stats counter, the
  `__pycache__` skip and the one-corpus check. The mutation script is scratch and not committed.
- **Reproduce** (the first two are the numbers in section 5; `<OUT-JSON>` and `<STDLIB>` are yours to choose):

```bash
python3 scripts/method_extract_ceiling.py --repo . --ref db770c14518c84657b49749a4f0aac4f53e055c5 --max-commits 5000 --json <OUT-JSON>
python3 scripts/method_extract_ceiling.py --tree <STDLIB>/test --skip-dir site-packages --json <OUT-JSON>
```

## 9. Lock-step status of this lane

Ran, in substance: issue-reporter, backlog-groomer and sprint-planner (the survey and section 1's rule; the overlap and
premise reads of sections 3 and 4), dev-implementer (the script, the `--tree` mode and the tests), qa-runner (21
tests, the mutation check, the corpus runs), reviewer (one advisor review before the script, and one after the doc),
auditor (documentation-audit by self-check: every number here is from a run in section 8 or labelled), sprint-reporter
(the board row). **Not run, so N/A or skipped:** the team MANIFESTO reads and the requirement-template reads (no product
surface; the doc is the artefact), both AI plan sub-agents, and an independent `reviewer-qa`; `uat-releaser` and the
release-readiness lane (nothing ships, nothing is hosted). Each is a Process-deviation row on the board.
