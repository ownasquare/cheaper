# format_collapse: step zero, definitions and the build threshold (count written after)

Written 2026-12-21 on `origin/dev` `850833c` plus later merges. Spec: `2026-12-21-format-set-spec.md` section 1. Survey:
`2026-12-21-format-set-survey.md` sections 3 (row 1) and 5. **observed** means I read it or ran it here; **inferred**
means I did not check it; a grep that matched nothing is written "my grep did not match".

**This part was committed before any chain was counted.** The count, the verdict and the premise table follow it in the
same file (part 2), so the threshold below cannot be fitted to the answer.

## 1. What `fmt_simplify` did not count (observed, read from `scripts/fmt_simplify_ceiling.py`)

Its `.format` branch needs `node.func.value` to be a `Constant` str (lines 264 to 266) and its `%` branch needs
`node.left` to be a `Constant` str (lines 286 to 287). In `"a{}".format(x).format(y)` the outer call's receiver is a
`Call`, not a `Constant`, so the outer link is never matched and only the innermost link is counted, as a one-link
site. So its zero says nothing about chains of three or more; that is the slice this lane measures.

## 2. Definitions (fixed before the count)

- **Call chain.** Nested `X.format(...)` calls where each receiver is the previous call: `s.format(a).format(b).format(c)`
  is length 3. Counted as one maximal chain, never as three sites.
- **Percent chain.** `BinOp(Mod)` whose left operand is a `BinOp(Mod)`: `s % a % b % c` is length 3, whatever `s` is.
- **Reassignment run.** Three or more statements in one statement list, directly consecutive, each of the form
  `n = n.format(...)`, `n = n % ...` or `n %= ...` on the same name. A run with gaps is reported apart as an upper bound.
- **Foldable (tier L).** The base is a str literal and every argument of every link is a literal scalar. The result is
  computed link by link with Python's own `str.format` or `%`, so `{{` and `%%` unescape between stages, and a result
  over 10,000 characters is not a candidate.
- **Name arguments (tier N).** `"{}".format(a).format(b)` depends on any brace inside the VALUE of `a`, because link
  one's output is link two's template. A name that is not rebound is therefore not pure for a chain, which fails the
  survey's definition of "pure". Tier N is counted, credited zero tokens, and cannot be rewritten without the value.
- **Saving.** Old text is the exact source span of the whole chain; new text is `repr(result)`. The site counts only
  when `layer_kit.est_tokens(old) - est_tokens(new) > 0`. A longer fold is reported as a loss in `tokens_spent`.
  Chains of length 2 and 1 are counted as context and never credited (spec 1.3: shorter than three is skipped).

## 3. Build threshold (written before the count)

Build `cli/assets/gateway/app/format_collapse.py` only if the net-positive tier-L chains of length three or more reach
**10 sites in this repo's tracked Python at the pinned commit**, or **0.01% of est. tokens in any one of the stdlib,
site-packages or the repo-history corpus**. Below both, the lane ends as this doc, a ceiling script and its
known-answer tests. A count above the threshold still leaves the exact-match edit hazard and the wire-form question
open (survey section 5), so it licenses a design check, not a build by itself.

## 4. Corpora (fixed before the count)

The three of `scripts/fmt_simplify_ceiling.py`: this repo's tracked `.py` files, the running interpreter's stdlib
(minus `test`, `tests`, `idlelib`) and its `site-packages`; plus a repo-history corpus. `git log -p` prints diff hunks,
which are not parseable Python, so the history corpus is every distinct `.py` blob ever committed (listed by
`git rev-list --objects --all`, deduplicated by blob id, read with `git cat-file`), and chains are deduplicated by
source text, because successive versions of a file repeat their chains. No transcripts.
