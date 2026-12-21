# type_strip: step zero, ceiling and quote-back analysis (layer 1 of the code-and-text set)

Written 2026-12-21 against `origin/dev` `d708dde`, before any code. Spec section 1 of
`2026-12-21-code-text-set-spec.md`; survey section 4 items 1 to 3 of `2026-12-21-code-text-set-survey.md`.
Module `cli/assets/gateway/app/type_strip.py`, layer name `type_strip`, phase one.
**observed** = read or run in this session, source named. **inferred** = follows from observed facts, no control
run. **unmeasured** = the data cannot answer it. A grep that matched nothing is written "my grep did not match".

## 1. Result

**Ceiling: near zero. v1 ends at this doc plus a shadow library. No wiring, no `on` recommendation.**

| Question | Answer |
|---|---|
| How many annotations can the strict rule remove? | **0 of 40,946 lines** in this repo's own 102 Python files; **16 sites (0.001% of characters)** in 709 vendored pip and setuptools files; **3 sites (0.00005%)** in the 1,730-file standard library (section 3, observed, counted by `scripts/type_strip_ceiling.py`). |
| What if every arguable annotation went (class fields, literal-default parameters, `-> None`, module constants)? | **0.06%, 0.13% and 0.006% of characters** on the same three corpora (section 3, observed). Even the loosest reading is a rounding error, so the result does not hinge on my scope rule. |
| What does a site cost when it is quoted back? | A failed exact-match `Edit` plus a re-read. Break-even is one quote-back per roughly 1,500 to 3,000 sites seen (section 2, arithmetic on an **assumed** cost). |
| Quote-back rate on real traffic? | **Unmeasured, not zero.** The gateway ledger holds 94 rows with no provider-reported usage (`2026-12-21-step-one-traffic-measurement.md` section 2), so shadow mode has no traffic to count yet. |

The exit reason is the ceiling alone. I did not need the quote-back rate to decide, and I do not claim to know it.

## 2. Where code reaches the gateway, and the quote-back risk

**Observed.** `layer_kit.content_text` returns the text of `text` blocks only and skips `tool_result` blocks, so every
text layer that exists today is blind to code that arrived through a tool. `more_layers.apply_more` receives the whole
Messages body and the client re-sends its whole history every turn (traffic doc, section 3.4: resend factor median
112). A `Read` result in this harness is a numbered listing, `N<TAB>text` (read from this session's own Read output);
the arrow form `N→text` is **inferred** from other harness versions.

| Container | Who wrote the code | Eligible for `on` | Why |
|---|---|---|---|
| `tool_result` of a `Read`, numbered listing | the user's file on disk | yes, if it parses | the dominant source in agent traffic (**inferred**: half of all calls are sub-agent calls that read files) and also the one the model quotes back |
| fenced `python` block in user text | the user, pasted | yes | rarely quoted back into an `Edit` |
| other `tool_result` (Bash, Grep, git diff) | command output, often partial | no | fails the numbered-listing and parse checks |
| assistant `text` and `tool_use` input | the model | never | the model's own output; an `old_string` there must match the disk byte for byte |
| `system` | the harness | never | not code the model quotes |

**The risk.** If the model sees `x = 5` where the file says `x: int = 5`, an `Edit` whose `old_string` spans that line
fails (inferred from the harness's exact-match `Edit` contract; the failure is loud, not silent). "The original stays in
a local cache" gives the model nothing: it cannot call the gateway (**observed** in the survey, section 4 item 1). A
recovery path exists only if a second read of the same path is passed through unstripped; that needs request-scoped
state and is **not** built here.

**Break-even.** A site is `: int`, 5 characters: **1 token as the lower bound I use (characters / 5), about 2 as an
upper reading**. A failed `Edit` costs an error result, a re-read of the file and a retry; I **assume** about 3,000
tokens (a mid-sized file; not measured). One site then pays only if it is quoted back less than about 1 time in 1,500
to 3,000. The stripped tokens recur as cache reads on every later turn, and so would the residue of a failed edit, so
to first order the ratio stays put (inferred). That is a very low tolerance for code whose purpose is to be edited.

## 3. The proxy corpus and the ceiling (observed)

Method: for every `.py` file, `ast.parse`, then count `AnnAssign` nodes by scope. **Strict** is the rule the library
implements: the annotation is the bare name `int`, `str`, `float`, `bool` or `bytes` and equals the type of a literal
right-hand side, on a plain local variable or a `self.name` target inside a function. **Permissive** adds every site a
checker could arguably infer, which the library refuses: module constants, class fields (dataclass, pydantic and
NamedTuple fields are not strippable at all), parameters whose default is a literal of the annotated type, and
`-> None` on a function with no value-returning `return` or `yield`. Python files only; no transcript was read.

| Corpus | Files | Lines | Characters | Strict sites | Strict chars | Permissive chars | Permissive share |
|---|---|---|---|---|---|---|---|
| this repo (`git ls-files '*.py'`) | 102 | 40,946 | 1,965,548 | **0** | 0 | 1,194 | 0.061% |
| `site-packages` (pip, setuptools, vendored) | 709 | 264,258 | 8,911,653 | 16 | 91 | 11,619 | 0.130% |
| CPython 3.11 standard library, `site-packages` left out (11 more files did not parse) | 1,730 | 837,323 | 30,667,110 | 3 | 15 | 1,764 | 0.006% |

Positive control: the detector finds 16 sites in `site-packages` and 3 in the standard library, so the zero on this
repo is a property of this repo's style, not of a broken query. (An earlier draft of this table walked the standard
library root with `site-packages` inside it, so its third row repeated the second; the two rows above are disjoint and
their counts add up to that earlier row: 1,730 + 709 files, 3 + 16 sites.) This repo annotates parameters (865) and returns (554) and writes
local variables unannotated or with non-literal values (170 of its 418 `AnnAssign` nodes; 195 are bare declarations that
are never strippable; 53 are class fields).

**Unverified:** the user's own code in other repos and languages, TypeScript and JavaScript in particular (no type
checker is available and v1 is Python only, per the survey); and the share of real `tool_result` tokens that is Python
at all. Neither changes the exit: a codebase that annotates literal locals heavily would have a higher ceiling, and the
shadow counters in section 5 are how an owner would find that out.

## 4. Overlaps and the boundary (observed 2026-12-21; first at `origin/dev` `d708dde`, re-run at `ea492b1` before the PR)

None of the three is on `origin/dev` at `ea492b1` (my `git cat-file -e` on each `app/<name>.py` found nothing). The states in
the table are the re-run; the first run found `dead_code` at `71657ae` and `ast_diff` at `ebda4fb`.

| Layer | Branch and state | Boundary I keep |
|---|---|---|
| `partial_eval` | `claude/layers-c-partial-eval-355d45` at `f56efb8`: 0 commits ahead of `origin/dev`, no uncommitted paths | I never touch an expression; I match an `AnnAssign` whose right-hand side is already a literal. If `partial_eval` folds `x: int = 2 * 3` to `x: int = 6`, my rule then applies to its output. |
| `dead_code` | `claude/layer-dead-code-c6128b` at `34dd89e`: four commits ahead (step zero `5acfb32`, library `71657ae`, tests with the layer name and a Feature row `c74af1c`, doc `34dd89e`), nothing uncommitted | `dead_code` removes whole lines and imports from whole-file `.py` Read results. I delete tokens inside one line and **never remove or add a line**, so a numbered listing keeps every number. I read its step-zero doc only and copied no code, including its listing parser. I run after it. |
| `ast_diff` | `claude/layer-ast-diff-4c8903` at `f20bca2`: four commits ahead (layer doc `e62bb4c`, `x-cheaper-literal` `828873b`, layer name and Feature row `05e497a`, `f20bca2`); I read its commit subjects only, not its code | If `ast_diff` replaces a block with a diff, the block no longer parses as a listing and I skip it. I run after it. |

Order, from survey section 3: `rewrite`, `partial_eval`, `dead_code`, `ast_diff`, then `type_strip`, then the other
body stages, then toolsubset, prune, branch_prune, hoist, delta, budget. No batch's order has landed on `origin/dev`,
so this records the survey's order and the wiring PR, if there is one, must rebase onto whatever has.

## 5. What the library does

Pure library, Python only, standard `ast` plus `tokenize`, no import from `router.py`, `app.py`, `store.py` or any
fingerprint file. `pre_forward(body, *, provider, headers, session, sink, env)` returns `(body, ctx)` like
`output_budget.pre_forward`; `ctx` is `None` when the layer is off.

**The rule (strict).** Remove `: T` from `name: T = <literal>` and `self.name: T = <literal>` when all of these hold:
`T` is the bare name `int`, `str`, `float`, `bool` or `bytes`; the right-hand side is a `Constant`, an f-string (str) or
a signed number whose type is exactly `T` (so `x: float = 0`, `x: int = True` and `x: bool = 0` are **kept**); the
statement is inside a function and not directly in a class body; it is first on its physical line; the text between
target, annotation and value is only whitespace, a colon and an equals sign on that line (a parenthesised target, a
split annotation or a semicolon neighbour is **kept**); and the module does not rebind `int`, `str`, `float`, `bool`
or `bytes`. A bare declaration `x: int` is always kept. Every other annotation is kept.

**How it edits.** `ast` finds candidate statements; `tokenize` on that one physical line gives the exact character
columns of `:` and the type name. That also removes the offset trap: `ast` columns are UTF-8 bytes, `tokenize` columns
are characters. The edit deletes `: T` and nothing else; `ast.unparse` is never used because it drops comments and
layout. **Fail-closed check:** the output is re-parsed and its tree must equal the original with exactly those
`AnnAssign` nodes turned into `Assign`; any mismatch returns the input object.

**Guards.** A block under 1,000 characters is skipped. That is the spec's 200-token floor, using characters / 5 as a
deliberate under-estimate: `layer_kit.est_tokens` over-counts on purpose (3.5 characters per token), and over-counting
is the unsafe direction for a minimum-size gate. A block carrying the comment `# cheaper: keep-types` is skipped. A block
over 400,000 characters is skipped by size, never by a time abort (a time abort is not a pure function and would move the
cached prefix). Anything that does not parse is skipped. A block with no line that could be a site (a regex for
`target : T =` at a line start, which every accepted site matches) is never parsed, and a block with more than 500
such lines is skipped, so the work per block is bounded by a pure function of its text.

**Latency (measured on this Mac, 150 `Read` listings of about 4 KB each, 300 messages, `on` mode).** Cold memo, no
site anywhere: **19.5 ms**. Cold memo, 15 of 150 files carrying 25 sites each: **77 ms**. Cold memo, every file carrying
25 sites: **596 ms**, over the 200 ms budget; this is the first request after a gateway restart in a very long session
with dense annotations, and each later request is warm. Warm memo, any of the three: **11 to 13 ms**, which is hashing
the history. The budget test asserts the second case (77 ms against 200 ms) and the warm case; the third is reported, not
asserted, and it is the reason a layer that is ever turned `on` should be warmed or limited. Shadow mode has the same cost.

**Prefix stability.** The output is a pure function of the block text and the rule set, memoized by SHA-256, so a client
that re-sends the same history gets the same bytes every turn. In `on` mode every eligible block in the history is
rewritten on every request, not only the newest, or the cached prefix would move. The memo is process memory only;
nothing is written to disk (survey rule 6).

**Shadow counters, stateless.** The history repeats every turn, so counting is tied to position: a candidate counts only
when its block is in the **newest user message**, and a quote-back only when the `tool_use` is in the **newest assistant
message**; otherwise one event would be counted once per later turn. A quote-back is a string leaf of that `tool_use`
input containing the trimmed original line of a site. `quote_old` counts keys that must match the disk (`old_string` and
its aliases); `quote_other` counts the rest (`Write` content, `new_string`), which is the model reproducing what it saw
and is not harm. The event holds counts only, never text. `est_tokens_avoided` is removed characters / 5, first send
only (later resends at cache-read price are not counted), with its basis named.

## 6. What is not done, and the owner decision

- **Wiring is not built.** `apply_more` has no `type_strip` stage and `app.py` is untouched. A shadow stage there would
  measure the real ceiling on the owner's own traffic, but the corpus ceiling is under 0.002% of characters, so I
  recommend it **stays unwired**. The owner decides whether a shadow-only stage is worth its own small PR.
- `layer_kit.LAYERS` and a `features.py` row (`wired=False`) are the tiny last commit, so the switchboard lists the
  layer and refuses to flip it.
- Other languages: not attempted. No type checker exists in the gateway (my grep over the requirements and manifests did
  not match `mypy`, `pyright`, `tiktoken`, `tokenizers` or `typescript`, per the survey).

## 7. Unverified

The quote-back rate; the Python share of real tool results; TypeScript and other languages; a real tokenizer's count for
`: int` (1 to 2 tokens is an estimate, no tokenizer ran); the 3,000-token failed-edit cost; any interaction with
provider prompt caching beyond the stability argument (no provider call was made).

## 8. Task-support lock-step status

This thread ran issue-report, groom, plan, implement, review, QA and report as one session with no separate sub-agents.
The independent reviewer, UAT and auditor phases are **not run**; the board row carries a Process-deviation entry. The
`partial_eval`, `dead_code` and `ast_diff` overlaps are by documents and branch state only, not by running their code.

## 8b. Verification (observed 2026-12-21 on this Mac)

- **Tests.** `test_type_strip.py` (55 collected) and `test_type_strip_ceiling.py` (4), run through `heavy-run --local`. The unit file pins the
  kept cases, the pure-deletion property with non-ASCII lines, the fail-closed check, the gates and their exact boundary,
  both containers, prefix stability (cold and warm memo give the same bytes), the stateless counters and the latency
  budget. The ceiling file is a known-answer test with every count worked out by hand.
- **Mutation check, 24 of 24 caught, each by the test named for it.** Twenty-four one-line changes to `type_strip.py`
  (type check, bool-as-int, verify skipped, class bodies as function scope, size floor, prefilter, consecutive numbers,
  newest-message counting, quote keys, mutating the caller's list, shadow applying the rewrite, memo, same-line guards, rebound
  builtins, keep marker, listing trailer, block keys, error results, assistant messages, fault containment, the estimate
  divisor, the arrow form, the candidate cap, the fence language). A first run caught 19 of 20 and **missed** one: removing
  the type-name check alone, because it is enforced twice (the AST comparison and the token match), so either guard alone is
  enough. The mutation now removes both and is caught; the size-floor test was also too loose (it stayed green with the floor at
  100) and was sharpened with a block between 100 and 1,000 characters and an exact boundary test.
- **Fail-closed control on real code.** `analyze_code(gates=False)` over 2,561 Python files (the standard library,
  `site-packages` and this repo): 2,552 had no candidate line, 8 were rewritten, 1 was left alone because it rebinds a builtin
  type name, **0 failed the re-parse check, 0 errored**. The 19 sites stripped match the ceiling script's strict count (3 + 16 + 0),
  and every output had the input's line count and length minus the removed characters.
- **Blast radius.** Importers of `layer_kit`, `features` and `more_layers` in the test directory, 17 files, plus the two new
  ones, run on this tree and on the `origin/dev` parent of the merge (`ea492b1`, archived, with `cli/package.json`), same
  paths, same flags, `CHEAPER_FEATURES_FILE` pointing at a missing file so the developer's real store is not read. Compared by
  test id, not count. The first run showed three failures that exist only on this tree: two tests that pinned the old tuple of
  six (`test_layer_kit` and `test_layers_endpoint`, fixed in the registration commit) and a typo in my own registration test
  (I asserted `type_strip` where the doc path has a hyphen). **Final run at `443b9c9`:** this tree 17 failed and 840 passed,
  the control 17 failed and 777 passed; failing only on this tree: none; failing only on the control: none; failing on both:
  the same 17 ids. The comparison is by test id and is what establishes "same on both sides"; the driver printed the count
  and not the ids, so I do not name them here or say which file they are in. The 63 extra passes are 59 collected in the two
  new files (55 + 4) and, presumably, 4 from existing tests parametrized over `LAYERS` (not checked one by one).

## 9. Reproduce

```bash
python3 scripts/type_strip_ceiling.py . /Library/Frameworks/Python.framework/Versions/3.11/lib/python3.11/site-packages
python3 scripts/type_strip_ceiling.py --skip-dir site-packages /Library/Frameworks/Python.framework/Versions/3.11/lib/python3.11
```
