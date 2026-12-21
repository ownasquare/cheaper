# `alias_control` (dict-norm set, layer 6): boundary, premise and measured ceiling

Step zero for spec section 6 (`2026-12-21-dict-norm-set-spec.md`), run against the survey
(`2026-12-21-dict-norm-set-survey.md`, sections 1, 1b, 3 and 4). Measured on `origin/dev` `e5f99e122574`: 111 `.py`
files (36 gateway app, 66 gateway tests, 5 scripts, 4 hook files; 2,099,717 characters), plus all 319 distinct `.py`
blobs in its history. **observed** = I ran or read it; **inferred** = reasoned, no control run; **unverified** = nothing
here can check it. No session transcript or harness history was read, and no real prompt traffic was measured.

## 1. Verdict

**No layer. This lane ends at this doc, a reproducible ceiling script and its known-answer tests.** Five findings,
evidence in the sections named:

1. **The spec's two actions cannot save a token** (observed, section 3). Keeping a unique alias changes nothing.
   Expanding a colliding one adds tokens under every proxy whenever the alias is shorter than the name. There are 0
   collisions inside any one of the 111 files (947 import statements), and 2 of 48 alias names are bound to different
   targets in different files.
2. **The only reading that can save is the converse, and its ceiling is small but not zero.** The survey's "likely
   result: ceiling near zero" holds for the dispatcher's own variant, shortening a dotted name through a NEW alias:
   **0.03%** (17 aliases), and the repo has **0** `import a.b.c` lines. Renaming names that are already imported is
   worth more: whole files, sound rewrites only, **1.06% / 0.49% / 0.20%** of Python source tokens under three
   unvalidated proxies (section 4). Sibling docs call 0.01% to 0.68% near zero, so the verdict does not rest on the
   number.
3. **The ceiling is not what decides it. Every rewrite is visible to the model and not made on disk.** The model would
   read `a.loads` for a file that says `json.loads`. In `tool_result` scope (whole files, the case measured) between 2.1%
   and 12.3% of non-blank lines would differ from the file, so a 5-line exact-match string (an `Edit`) holds a rewritten
   line about 10% to 48% of the time, if lines were independent (section 5.1). If every viewed block led to one such
   edit, the layer would pay only if a failed edit cost under about 2% of the block's own tokens; the allowance grows
   as 1/q for a fraction q of blocks that are edited. Neither q nor the cost of a failed edit is measured (inferred).
   In user-text scope (the default) those line counts do not carry over. The deciding facts there are that the alias
   leaks into the model's own output (5.2) and that the in-scope share is unmeasured (finding 5).
4. **The mechanism is owned by earlier specs.** Replacing a repeated name by a short alias is `entity_coref`'s, whose own
   step zero (PR #50) ends at no layer and folds it into `substring_hoist`. Import lines are `import_prune`'s and
   `dead_code`'s. What is left is Python binding awareness (shadowing, string references, guards), measured here as
   exclusions and not as a layer (section 2).
5. **The share of traffic in scope is unmeasured.** The default scope is user text and system, never a `tool_result`
   (survey section 4, point 1). Python with imports and several use sites there is probably rare (inferred: code mostly
   arrives as a `tool_result`), and the event store holds no content, so no number exists. The ceilings are for Python
   blocks that are in scope, not for traffic.

Nothing was registered: no `layer_kit.LAYERS` name, no `features.py` row (a switch for a layer nothing calls is refused
there), no `apply_more` stage, no `app.py` patch. There is no cover note. Delivered: this doc,
`scripts/alias_ceiling.py`, `cli/assets/gateway/tests/test_alias_ceiling.py` and
`scripts/alias_ceiling_mutation_check.py`.

## 2. Boundary (read-only; nothing of a sibling was edited or copied)

| Neighbour | State seen (observed) | How `alias_control` differs | Decision |
|---|---|---|---|
| `import_prune` (import-prune set, spec 1) | Boundary doc `ff1d65c` on `origin/dev`, no code: strict duplicate of `dead_code`'s import half; unused imports are 0.007% of characters. | It deletes import lines. This one would rewrite use sites and add or change import lines. | Different edit; nothing shared. |
| `dead_code` (AST set, spec 4) | Spec only on `origin/dev`; no module (`git ls-tree` at `e5f99e1`, positive control matched `layer_kit`). | Both need "which names does this file bind, and where are they used". | Whoever builds the first Python analyzer owns the binding table. The exclusions in `analyse` (shadowed, guarded, string reference) are a ready test list for it. No code to import. |
| `entity_coref` (dead-branch set, spec 3) | Open PR #50 (`claude/layer-entity-coref-abe8fa`): feasibility doc, ceiling script and tests, no layer; no module on `origin/dev`. Verdict: folds into `substring_hoist`; no sound v1; an alias is copied into the next `Read`, `Edit` or `Bash` input. | `Q_any` below (`a = os.path.x`) is its alias for a qualified name, and the `R_*` classes are its alias for an imported name. | **It owns the mechanism.** Its verdict and hazard apply here unchanged. I build no second alias scheme. |
| `substring_hoist` (AST set, spec 5), `string_intern` (intern set, PR #31) | `substring_hoist` is a library on a branch, not on `origin/dev`; PR #31 is a boundary doc (relayed from PR #31 and #50; I did not read the library). | The same pointer idea over a unit that is a name. | One pointer scheme. Fold. |
| `env_collapse` (setnorm 4), `method_collapse` (dict-expand 4), `path_norm` (multiline 4) | Specs only. | All three bind once and reuse a short name. `Q_any` is that shape for an attribute prefix. | Same family, and `Q_any` is unsound, so it is never in a "sound" figure. |

Rule applied (import-prune survey, section 1): the earlier landed spec owns the mechanism. Nothing is left to build.
**What I read:** spec sections 0, 6, 7, 8; the dict-norm survey in full; the `import_prune` boundary doc in full; the
dead-branch survey (sections 1 to 5) and spec section 3; setnorm 4, multiline 4 and dict-expand 4; the `string_intern`
doc (verdict, boundary, break-even); the `entity_coref` doc (sections 1 to 3); the headings of 17 of the 18 spec files
on `origin/dev` (all but layers-c, whose six layers I know from its survey); a grep of every spec for import-alias
wording (only this spec matched); and a grep for "alias" in the three newest surveys (split-set, dict-update,
dict-expand: only an unrelated aliasing check in the dict-update survey). **Not read:** the `substring_hoist` library, the diffs of PRs #29 and #33, any
provider documentation (the argument here is about the wire, not about a provider's tokenizer).

## 3. The spec's two actions, as code (observed; `spec_decision`, tested)

| Reading | What it does | Known answer (worked by hand in the tests) | Corpus (whole tree) |
|---|---|---|---|
| A. keep a unique alias | nothing | adds 0 characters and 0 tokens | n/a |
| B. expand a colliding alias | `G` -> `fingerprints_gemini`, 3 uses | **adds** 54 characters (3 x (19 - 1)); 15 tokens by `pieces`, 6 by `words` | 0 collisions in one file; 2 of 48 alias names differ across files |
| B'. expand an alias longer than its name | `longer_alias` -> `name` | saves 8 characters a use | 10 aliases, 248 characters in all (0.012% of characters) |

So the spec's two actions are a no-op and a cost. The one place expansion pays is an alias longer than the name it
stands for, which is not the spec's case and is worth 248 characters in this repo.

## 4. Measured ceiling (observed; `scripts/alias_ceiling.py`, counts only)

**Method.** Stdlib `ast` over this repo's own Python at the pinned commit. For each file the script builds the
rewrites a layer could make and picks them greedily, one fresh single-letter alias at a time, an alias that no
identifier in the file uses. Classes: `R_plain` (`import json` -> `import json as a`), `R_from`, `R_realias` (shorten an
author's alias), `Q_module` (`os.path.join` -> a new line `import os.path as a`; the prefix must be a stdlib module by
`find_spec`), and `Q_any` (`a = <prefix>` for any prefix, **not sound**: a binding made once can go stale, so it is only in
an "upper" plan). A rename is skipped, and counted, when the name is bound to two targets, sits in an `__init__.py`,
is imported under `try`/`if`, is shadowed (a parameter, def, class, `except ... as`, global or store), or is named in
a short reference-like string (`getattr`, `patch("a.b")`, `__all__`). Every figure is **net** of the added import line
or binding.

**Proxies.** The tree has no tokenizer (my import of `anthropic`, `tokenizers`, `tiktoken`, `transformers` and
`sentencepiece` failed on the interpreter used). So three proxies are a bracket and none is validated: `chars` is
`len / 3.5` (the gateway's own `est_tokens` ratio, optimistic), `pieces` counts a 5-letter run as one token and each
punctuation mark as one, and `words` counts an identifier word as one token, so `json` -> `a` saves nothing. Each proxy
gets its own best plan, so none is ever negative.

**4a. Whole files, sound plan (111 files).**

| Proxy | Net tokens | Share of Python source tokens | Files with a positive plan | Lines changed |
|---|---|---|---|---|
| `chars` | 6,362 | **1.060%** of 599,919 | 109 | 4,466 = 12.3% |
| `pieces` | 3,755 | **0.490%** of 766,628 | 97 | 2,585 = 7.1% |
| `words` | 1,353 | **0.202%** of 668,870 | 53 | 750 = 2.1% |

Adding `Q_any` (not sound) gives 1.101% / 0.531% / 0.241%.

**4b. Which classes make it (net tokens of the sound plan).**

| Class | Rewrites | `chars` | `pieces` | `words` |
|---|---|---|---|---|
| `Q_module` | a dotted prefix through a NEW alias (the dispatcher's reading) | 201 (17 aliases, 174 uses) = 0.034% | 212 = 0.028% | 229 = 0.034% |
| `R_from` | a `from m import n` name | 2,785 | 1,629 | 466 |
| `R_plain` | an `import m` name | 2,602 | 1,371 | 272 |
| `R_realias` | an author's own alias | 774 | 543 | 386 |

97% of the `chars` figure renames a name the author already imported, turning a readable identifier into a letter.
Under `pieces` and `words` a short common name (`json`, `os`) saves no token, so those proxies keep only the long names.

**4c. Best-case fragments** (the file cut after the last whole top-level statement that ends within N lines, so it still
carries its imports; 107 of 111 files have such a prefix at 50 lines).

| Window | `chars` | `pieces` | `words` | Lines changed (`chars` plan) |
|---|---|---|---|---|
| first 50 lines | 0.459% | 0.202% | 0.146% | 9.0% |
| first 100 lines | 0.873% | 0.375% | 0.238% | 14.5% |
| first 200 lines | 1.026% | 0.408% | 0.210% | 15.0% |
| whole file | 1.060% | 0.490% | 0.202% | 12.3% |

A fragment without its import lines (a `Read` with an offset, a diff hunk) cannot be renamed at all and is not
measured here. So the figures do not fall as blocks shrink, as long as the import header travels with them.

**4d. Skipped as unsafe to rename (whole tree, by imported name):** 19 under `try`/`if`, 9 shadowed, 55 named in a short
string: 83 names. **History corpus (319 blobs, 10,478,546 characters):** sound 1.157% / 0.597% / 0.225%, lines changed
10.9% / 7.9% / 2.3%, 0 collisions in a file, 0 dotted-name imports, 106 aliases longer than their name (2,535
characters), 234 / 50 / 236 names skipped. It agrees with the tree, and the blobs are versions of the same files, so use
the tree for rates.

**Counts the survey asked for first.** Import statements 947 and bound names 1,100: `import m` 556, `import m as n`
181, `from m import n` 359, `from m import n as z` 4. **Dotted-name imports (`import a.b.c`, with or without `as`): 0.**
Qualified-name uses (an attribute chain rooted at an imported name): 4,884, which is 74,562 characters = 3.55% of all
characters.

## 5. Why a number does not rescue it

**5.1 The model sees text the file does not contain** (inferred from the survey's exact-match rule; no harness was
observed). The figures below are for whole files, the `tool_result` case that the default scope excludes. For code a
user pastes, the same hazard exists wherever the pasted text is later edited on disk; how often that happens is
unmeasured. A harness edits by exact string match on text the model copied from what it was shown, and the gateway runs
no tool loop, so the spec's "the original remains in the local cache" has no wire path (survey section 4, point 1). The
script measures how much text would differ (observed) and the chance an exact-match string holds a changed line if
lines were independent (an inference: real edits cluster where the imports are used). Figures from the script's own
`p_edit_touched`, whole tree, sound plans:

| Proxy plan | Lines that change | 1-line string | 3 lines | 5 lines | A failed edit may cost at most this share of the block (1 / 3 / 5 lines) |
|---|---|---|---|---|---|
| `chars` | 12.3% | 12.3% | 32.5% | 48.1% | 8.6% / 3.3% / 2.2% |
| `pieces` | 7.1% | 7.1% | 19.8% | 30.8% | 6.9% / 2.5% / 1.6% |
| `words` | 2.1% | 2.1% | 6.1% | 9.9% | 9.8% / 3.3% / 2.0% |

The last column is the saving (4a) divided by the chance of a hit. It assumes every viewed block is followed by one
edit built from it; if only a fraction q of views are, the allowance is 1/q times larger. **q and the cost of a failed
edit are unmeasured** (the store holds no tool names or inputs), so this is the size of the hazard, not a break-even.

**5.2 The alias leaks into the model's own output.** The model reads `a(x)` where the file says
`fingerprints_codex(x)`, and may write the alias into code the file never defined. This is `entity_coref`'s finding
(PR #50: an alias is copied into the next `Read`, `Edit` or `Bash` input) and the reason the survey bars rewriting a
`tool_result`. It holds equally for code a user pastes from a file. (inferred)

**5.3 Prefix stability and the cache.** The client resends its history every turn, so a changed block must be a pure
function of its own content, and a block that was already cached and is then rewritten moves the prefix. Cache reads are
98.2% of input tokens and 76.3% of input spend (step-one doc, relayed). A saving of 0.2% to 1.1% of one block cannot
pay for a cache write over everything after it (inferred; not computed, since no rewrite is proposed).

**5.4 Scope and language.** The default scope is user text and system. How many tokens of a request are Python blocks
with imports and several uses, in that scope, is **unmeasured**. No JavaScript or TypeScript import parser exists in
this repo (relayed from the AST survey), so non-Python code is outside every number here.

## 6. Survey section 4 checks

| Check | Result |
|---|---|
| Exact-match edit hazard | 5.1. A `tool_result` is never in scope. |
| Prefix stability | 5.3. Nothing built, so no memo was needed. |
| Net accounting | Nothing recorded: no `layer_events` row and no dollars-avoided figure. Every figure above is net of the added import or binding. |
| Shadow first, never raise, kill switches, latency | N/A: no layer exists. The script runs offline, reads git objects only and never touches the gateway. |
| No prompt text stored | The script prints counts only. A test feeds it a fixture with a unique identifier and file name and requires neither in the text or JSON output. |
| Honest results | This doc. The survey's "ceiling near zero" holds for the dispatcher's dotted-name variant (0.03%, and 0 such imports). Renaming already-imported names is small but not zero: 0.2% to 1.1% of whole-file Python, by unvalidated proxies. |
| The survey's first counts | `import a.b.c` or `import a.b as c`: **0**. `from x import y as z`: 4 statements. Qualified-name uses: 4,884. What shortening saves: section 4. |

## 7. Not verified

- **Any real token count.** There is no tokenizer here; the three proxies are a bracket, not a measurement.
- **Real traffic:** the share of requests with rewritable Python in user text or system, and whether a harness edit tool
  matches exact strings for these models (relayed from the survey).
- **q, the cost of a failed edit and the independence assumption** behind the hit chance (5.1).
- **Model behavior** on aliased code, including the aliases it may write back (5.2).
- **Dollars and cache effects** (5.3).
- **Non-Python code**, and **code other than this repo's**: 66 of the 111 files are gateway tests, so import habits may
  differ elsewhere.
- **`substring_hoist`'s library and `dead_code`'s eventual analyzer**, which I did not read or which do not exist yet.

## 8. What ships, and what does not

- Added: this doc; `scripts/alias_ceiling.py` (read-only; `--ref`, `--history`, `--windows`, `--json`; counts only);
  `cli/assets/gateway/tests/test_alias_ceiling.py` (known-answer tests, every expected value worked by hand in the file);
  `scripts/alias_ceiling_mutation_check.py` (breaks 19 lines of the script one at a time in a temp copy).
- Not added, on purpose: no `layer_kit.LAYERS` name (the survey says an append breaks `test_layer_kit.py:30-31`,
  `test_features.py:53` and `test_layers_endpoint.py:61`; relayed, not re-run), no `features.py` row, no `apply_more`
  stage, no `app.py` patch or cover note, nothing in `tagline.js` or `dashboard.html`. Nothing touches `router.py`,
  `decide`, `fingerprints_*` or effort code. No gateway module imports the new files, so the gateway behaves as before.

## 9. Follow-ups (none needs the owner)

1. If `substring_hoist` ever adds a whole-name unit, take `analyse`'s exclusions (shadowed, string reference, guarded,
   `__init__.py`) as its Python safety filter and the three-proxy bracket as its ceiling check.
2. The one number that could change this verdict is the share of request tokens that are rewritable Python in user text
   or system. A shadow counter inside `substring_hoist` would produce it; it is not this lane's.
3. Reading B' (an alias longer than its name) is worth 248 characters in this repo: not worth a layer.

## 10. Reproduce, and the proof

Counts only. The second command reads every distinct `.py` blob in the ref's history.

```bash
python3 scripts/alias_ceiling.py --repo . --ref e5f99e122574
python3 scripts/alias_ceiling.py --repo . --ref e5f99e122574 --history --windows 0
```

| Proof (observed) | Result |
|---|---|
| The 22 fixture-free tests called by hand, before any pytest run (an early signal, not the proof of record) | 22 ok |
| pytest through heavy-run `--local`, an earlier round with 25 tests | 25 passed |
| Mutation check on that round: 19 lines broken one at a time | 18 killed, **1 survived**: `prefix_starts_at_one` (the loop that starts a prefix at two parts). No fixture had a bare root that would net a gain on its own |
| The fix: `test_a_bare_root_is_never_a_qualified_prefix` (`import os.path` with 20 uses of `os.getcwd()`: a bare root would net 5 characters) | added at `a7d43e4` |
| pytest through heavy-run `--local` at `a7d43e4`, clean tree, pushed | **26 passed** in 2.74 s |
| Mutation check at `a7d43e4` (`scripts/alias_ceiling_mutation_check.py`, in a temp copy) | **19 of 19 killed**, baseline 26 passed; the named test for each mutant is in the run output |

The mutants: the `Q_module` import line without its newline; accepting a negative gain; the shadow, string-reference,
guard and `__init__.py` exclusions switched off; the window boundary; the sign of an expansion; the 5-letter divisor of
`pieces`; touched lines without the import line; `Q_any` allowed in the sound plan; the hit-chance formula; the
`--history` switch ignored; the unguarded-collision count; the expansion saving; the bonus for shortening an author's
alias; `Q_any` never detected; a prefix starting at one part; the cap on a reference-like string. The driver committed
here is the one that ran, with only its docstring corrected afterwards (its file name and a sentence on temp copies).

## 11. Lock-step status

Run: step zero (the dispatcher's survey and spec did the issue, backlog and plan work in substance; the premise checks
here are mine), `dev-implementer` (script and tests), `qa-runner` (pytest and the mutation check through heavy-run),
documentation. **Not run (N/A, not done):** the two AI plan sub-agents, the team MANIFESTO reads, an independent
`reviewer` and `reviewer-qa` (two advisor reads of the transcript stood in: one before building, one before closing),
UAT, the auditor, and the Beladed post-chat handoff `.mdc`. Reason: a read-only measurement script, tests and a doc; no
product behavior changes and nothing is registered.
