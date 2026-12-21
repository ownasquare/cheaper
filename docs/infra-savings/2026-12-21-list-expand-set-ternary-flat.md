# ternary_flat: boundary doc and measured ceiling (no code)

Written 2026-12-20 (Pacific) on `origin/dev`, last read at `b5c1c12`. Spec: `2026-12-21-list-expand-set-spec.md` section 6.
Survey: `2026-12-21-list-expand-set-survey.md` sections 2, 4 and 8. **observed** means I read or ran it in this session;
**inferred** means I did not check it. A grep that matched nothing is written "my grep did not match".

## Result

No `ternary_flat.py` is built. Section 6 is a near-strict duplicate of the constant-condition analyzer that `dead_branch`,
`cf_flatten`, `partial_eval` and `dead_code` each describe, and the one slice they leave, the `IfExp` node, has a measured
ceiling of **0 sites** in this repo and 30 sites in 39.6 MB of CPython stdlib, all of them parser test fixtures. Nothing
is wired, no `Feature` row is added, no name goes into `layer_kit.LAYERS`, no test file is written (there is no code to
test) and no PR is opened. The deliverable is this doc, a board row and `LANE DONE`.

## 1. Boundary (observed)

| Spec 6 item | Earlier spec | Verdict |
|---|---|---|
| 6.1: a constant condition keeps both branches and the syntax | `cf_flatten`, intern spec 5.1: "if-else chains whose conditions are pure constants still include the branch syntax and both arms" | same problem, statement form instead of expression form |
| 6.2: keep the taken branch, drop the other and the syntax | `cf_flatten` 5.2, `dead_branch` section 1 ("constant conditions that resolve to false ... stripped"), `partial_eval` 1.2 ("dead branches ... replaced with their results") | same mechanism |
| 6.3: skip non-constant conditions and under 40 tokens; a constant-true case flattens, a non-constant case stays | `cf_flatten` 5.3 (under 100 tokens), `dead_branch` (under 150), `partial_eval` (under 500) | same test; the ternary's 40-token gate is the loosest of the four, and no site reaches it (section 2) |
| "the original remains in the local cache" | survey section 4: the gateway runs no tool loop, so the model has no wire form to ask for it | their redefinition stands |
| log tokens saved | the shared `layer_events` call | same |

Two checks that no slice is left but the node type:

- **No analyzer has landed (observed at `3edc980`).** `git grep` over `cli/assets/gateway` and `cli/src` for
  `dead_branch|partial_eval|cf_flatten|const_fold|const_prop|loop_unroll|list_expand|ternary` (case-insensitive) did
  not match. The same tree matches `LAYERS` in 10 files (positive control for the path and the quoting). A name-agnostic
  probe, `import ast|ast\.parse|ast\.walk|NodeTransformer` over `cli/assets/gateway`, matched only
  `tests/test_prefetch.py`, a test that parses source (that match is its own positive control: no layer module parses
  Python on `origin/dev`). `IfExp|ast\.If\b|visit_If` matched nothing. The only open PR is #25, a docs draft.
- **The two sibling analyzers that exist as code are unmerged, and neither names `IfExp` (observed, read-only).**
  `layer-dead-code-c6128b` (branch tip `c74af1c`): `dead_code.py`, 546 lines, `IfExp` 0 (control `LITERAL_HEADER` 2).
  It touches `ast.If` once, line 108, to drop an `if` *statement* whose test is false and which has no `else`.
  `partial_eval.py`, 611 lines in the `layer-partial-eval` worktree (branch `wt/layer-partial-eval`): its docstring
  says it replaces "each maximal, pure integer-literal expression"; `IfExp` 0 and `ast.If` 0 (control 2). It was
  untracked when I first listed it and tracked when I checked again, so its state is moving. No file named
  `dead_branch.py`, `cf_flatten.py`, `const_fold.py`, `const_prop.py`, `loop_unroll.py` or `list_expand.py` exists in any
  worktree. I read these files and copied nothing from them.

The survey's rule applies: the earlier spec owns the mechanism, and the intern survey says "build no second
constant-condition analyzer". The `IfExp` node is the whole remainder, so the question is only whether it is worth a
case in whichever analyzer lands first. It is not, on the evidence below.

## 2. Ceiling (observed; method and script in the appendix)

The question is how many tokens flattening could remove at best. "Constant" is deliberately strict: a literal, `not` or a
unary sign on a literal, a comparison of literals that evaluates without error, or `and`/`or` of those. A name is never
constant, so `TYPE_CHECKING`, `__debug__`, `sys.platform`, `sys.version_info` and flag names are out by construction (the
survey's rule). Sites inside f-strings are counted but never rewritten. Only the outermost site of a nest is counted.
Tokens are `layer_kit.est_tokens` (`int(chars / 3.5) + 1`, "deliberately high"), taken as the estimate of the whole
`X if C else Y` span minus the estimate of the taken branch. The corpora are git objects of this repo and public Python
on this machine, never a transcript.

| Corpus | Python size (chars; est. tokens) | `IfExp` nodes | Pure-constant condition | Est. tokens saved, no gate / 40-token gate |
|---|---|---|---|---|
| 102 tracked files at `origin/dev` | 1,965,548; about 561,600 | 402 | **0** | 0 / 0 |
| 297 distinct `.py` blobs in `origin/dev` history | 10,144,884; about 2,898,500 | 1,886 | **0** | 0 / 0 |
| 451 committed `.py` blobs on all refs (every branch; untracked files are not objects, so not seen) | 13,834,619; about 3,952,700 | 2,977 | **0** | 0 / 0 |
| added `.py` lines in `git log -p` (44,084 lines; a lexical probe, since a hunk is a fragment) | n/a | n/a | **0** lines match `if <literal> else`, of 428 lines holding both `if` and `else` | n/a |
| site-packages on this machine (709 files) | 8,911,653; about 2,546,200 | 785 | **0** | 0 / 0 |
| CPython 3.11.0 stdlib (2,443 files parsed of 2,450) | 39,591,326; about 11,311,800 | 1,693 | **30** | 176 (0.00156%) / **0** |

- **Where the 30 are:** two files, `test/test_grammar.py` (15) and `lib2to3/tests/data/py3_test_grammar.py` (15). They sit in
  `test_if_else_expr`, for example `5 if 1 else _checkeval("check 1", 0)`, where `_checkeval` prints when evaluated: the
  test checks that the *untaken* branch is not run. Flattening them would remove the thing the file tests. Real code in
  the stdlib has none, and none of the 30 is long enough to reach the spec's gate.
- **The gate, by construction:** the spec's "under 40 tokens" is `est_tokens(span) < 40`, so a site must span at least 137
  characters to count. No constant-condition ternary in any corpus does.
- **Names that look constant but are not provably so:** this repo has 119 ternaries tested on a bare name (10 ALLCAPS) and
  history has 584 (101 ALLCAPS). I also tried `dead_branch`'s extra rule, a name bound exactly once, to a literal at
  module level: **0** of them qualify in either corpus. Binding analysis is that layer's ground, so I stopped there.
- **Controls:** the script's fixture runs first. It finds the 8 intended constant sites (bool, number, `not`, compare,
  `and`, a nested pair, non-ASCII text) and leaves alone a name, `TYPE_CHECKING`, `sys.platform == ...`, `__debug__`, a
  compare that raises (`'a' < 1`) and an f-string site. The exact-span rewrite is checked on every site found: re-parse,
  then require `ast.dump` of the result to equal `ast.dump` of the original with the same nodes replaced. 0 round-trip
  failures over the 30 stdlib sites. The lexical probe has four positive and four negative lines asserted before it counts.
  **Mutation check:** five deliberate breaks of a scratch copy of the script each turned a named control red with an
  `AssertionError` (a `Constant` no longer constant; `TYPE_CHECKING` and `__debug__` treated as constant; the wrong
  branch kept; f-string sites rewritten; the probe's literal class emptied), and the unmutated script stayed green.
  The tracked, history, stdlib and site-packages numbers were identical in the three full runs I made (at `b30a23e`,
  `2b8d508` and `b5c1c12`); only the all-refs blob count grew (427, 443, 451) as sibling branches committed.

## 3. Survey section 4 checks for `ternary_flat`

- **Python only, by `ast`:** 102 of 102 tracked files and 297 of 297 historical blobs parsed. Other languages are a no-op:
  JS and TS `cond ? a : b` would need a parser, and the tree has none (relayed, AST survey). Not built, not measured.
- **Prevalence first, "expect near zero":** measured, and it is zero in this repo and in site-packages.
- **No second constant-condition analyzer:** none written. Everything above measures; nothing rewrites.
- **Exact-match edit hazard, prefix stability, net accounting:** not applicable, because no block is changed. One note for
  whoever owns the analyzer: a flattened block differs from the file on disk, so an exact-string edit built from it
  fails. At the rate measured here, the saving across the whole stdlib is 176 estimated tokens, which one retried edit
  costs many times over.
- **Under-40-token skip:** the survey said the saving per site is tiny by construction. It is, and the gate removes the
  rest.

## 4. Recommendation (not applied)

Fold into whichever of `dead_branch`, `cf_flatten` or `partial_eval` lands an analyzer first, and do not give `IfExp` a
rewrite on this evidence. If its owner wants the node anyway, a shadow count only (how many constant `IfExp` per
thousand Python blocks in real traffic) would settle what this repo cannot; ship a rewrite only if that count is not
near zero. What I can hand over, from the script in the appendix (not copied from any unmerged branch):

- the strict constant test above (literal, `not`/sign, compare of literals that does not raise, `and`/`or`; never a name);
- exact-span replacement on UTF-8 byte offsets (`col_offset` is a byte offset), counting `\r\n`, `\r` and `\n` as line
  breaks, never `ast.unparse`; skip sites inside f-strings (positions inside them are unreliable before Python 3.12);
- the **fail-closed round trip**: apply the rewrite, re-parse, compare `ast.dump` with the transformed original, and
  leave the block unchanged on any difference. It earns its place. A taken branch that is parenthesized in the source
  loses its parentheses with the span, so `a = x if False else (y := 3)` would become `a = y := 3`, a syntax error; the
  round trip catches that and the same shape on the other arm. A site nested in the *taken* branch survives one pass
  (`(1 if True else 2) if True else 3` becomes `1 if True else 2`), so a real implementation iterates to a fixed point.
  Edge cases run (appendix B), all with the expected result: plain, call arguments, multi-line, comment inside the span
  (dropped), CRLF, tab indent plus non-ASCII, `lambda` and `yield` bodies, chained ternary.

## 5. Not verified

- **Other people's code beyond this machine.** The corpora are this repo, its history, the local CPython 3.11 stdlib and
  site-packages. Code the gateway sees in live traffic (other languages, unlinted projects, generated code) is
  unmeasured. The spec's premise that simple constant ternaries occur is not shown by any corpus except parser fixtures;
  it is not refuted for code I did not see.
- **Live traffic.** Nothing is wired and I read no session transcript, so there is no shadow number.
- **Real tokens and dollars.** Tokens are the 3.5-characters-per-token estimate, and no dollar value was computed.
- **Non-Python ternaries**, and a ternary split across lines in a `git log -p` hunk (the probe is lexical; the whole-file
  corpora cover the multi-line case).
- **Sibling state.** I read `dead_code.py` and `partial_eval.py` in sibling worktrees at one moment; both are unmerged and
  one changed while I looked.

## Appendix A: the measurement script

Stdlib only. Run as `python3 -I ternary_ceiling.py <repo> <ref>`; it prints the table above. It reads git objects and the
local Python install only.

```python
"""Ceiling for ternary flattening: how many `X if C else Y` conditional expressions have a
pure-constant condition C, and what flattening them would save under layer_kit.est_tokens.

Reads git objects of this repo and the local Python stdlib / site-packages only (no
transcripts, no network). Stdlib only. Usage:
    python3 -I ternary_ceiling.py <repo> <ref>
"""
import ast
import os
import re
import subprocess
import sys
import sysconfig
from collections import Counter

REPO, REF = sys.argv[1], sys.argv[2]
MIN_TOK = 40  # spec 6.3: skip expressions under 40 tokens


def est_tokens(chars):  # layer_kit.est_tokens, copied: int(max(0, chars) / 3.5) + 1
    return int(max(0, chars) / 3.5) + 1


_NO = object()


def const_value(n, depth=0):
    """Value of a pure-literal condition, else _NO. No names, calls, attributes or arithmetic, so
    TYPE_CHECKING, __debug__, sys.platform, sys.version_info and flag names are never constant."""
    if depth > 8:
        return _NO
    if isinstance(n, ast.Constant):
        return n.value
    if isinstance(n, ast.UnaryOp):
        v = const_value(n.operand, depth + 1)
        if v is _NO:
            return _NO
        if isinstance(n.op, ast.Not):
            return not v
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            if isinstance(n.op, ast.USub):
                return -v
            if isinstance(n.op, ast.UAdd):
                return +v
            if isinstance(n.op, ast.Invert) and isinstance(v, int):
                return ~v
        return _NO
    if isinstance(n, ast.BoolOp):
        vals = [const_value(x, depth + 1) for x in n.values]
        if any(v is _NO for v in vals):
            return _NO
        r = vals[0]
        for v in vals[1:]:
            r = (r and v) if isinstance(n.op, ast.And) else (r or v)
        return r
    if isinstance(n, ast.Compare):
        left = const_value(n.left, depth + 1)
        if left is _NO:
            return _NO
        ops = {ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b, ast.Lt: lambda a, b: a < b,
               ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b}
        for op, comp in zip(n.ops, n.comparators):
            right = const_value(comp, depth + 1)
            f = ops.get(type(op))
            if right is _NO or f is None:  # `is`, `in` and the rest are not folded
                return _NO
            try:
                if not f(left, right):
                    return False
            except TypeError:
                return _NO
            left = right
        return True
    return _NO


def kind(n):
    if isinstance(n, ast.Constant):
        v = n.value
        return ("bool" if isinstance(v, bool) else "None" if v is None
                else "number" if isinstance(v, (int, float, complex)) else "string/bytes")
    return {ast.UnaryOp: "not/unary", ast.BoolOp: "and/or", ast.Compare: "compare"}.get(type(n), "other")


def line_starts(b):
    # ast counts \r\n, \r and \n as one line break each; col_offset is a UTF-8 BYTE offset in its line
    st = [0]
    for m in re.finditer(rb"\r\n|\r|\n", b):
        st.append(m.end())
    return st


def sites(src):
    """-> (n_ifexp, [outermost constant sites], n_skipped_in_fstring, utf8 bytes), or None on a parse failure."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError):
        return None
    b = src.encode("utf-8")
    ls = line_starts(b)

    def off(l, c):
        return ls[l - 1] + c

    inside_f = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr):
            inside_f.update(id(c) for c in ast.walk(n))
    total = skipped_f = 0
    out, covered = [], []
    for n in ast.walk(tree):  # breadth-first: an outer node is seen before its descendants
        if not isinstance(n, ast.IfExp):
            continue
        total += 1
        v = const_value(n.test)
        if v is _NO:
            continue
        if id(n) in inside_f:
            skipped_f += 1
            continue
        s, e = off(n.lineno, n.col_offset), off(n.end_lineno, n.end_col_offset)
        if any(cs <= s and e <= ce for cs, ce in covered):
            continue  # nested under an outer constant site that is flattened anyway
        taken = n.body if v else n.orelse
        bs, be = off(taken.lineno, taken.col_offset), off(taken.end_lineno, taken.end_col_offset)
        covered.append((s, e))
        out.append(dict(s=s, e=e, bs=bs, be=be, kind=kind(n.test), line=n.lineno,
                        span=len(b[s:e].decode("utf-8", "replace")), br=len(b[bs:be].decode("utf-8", "replace")),
                        text=b[s:e].decode("utf-8", "replace")))
    return total, out, skipped_f, b


class _Flatten(ast.NodeTransformer):
    def visit_JoinedStr(self, n):  # f-string sites are never rewritten in the text, so never in the tree
        return n

    def visit_IfExp(self, n):
        v = const_value(n.test)
        if v is not _NO:  # one pass, outermost only, like the text rewrite: the taken branch is not revisited
            return n.body if v else n.orelse
        self.generic_visit(n)
        return n


def roundtrip_ok(src, out, b):
    """Apply every outermost site by exact byte span, re-parse, and require ast.dump(new) to equal
    ast.dump(original with the same IfExp nodes replaced). Fails closed on any difference."""
    nb = b
    for s in sorted(out, key=lambda r: -r["s"]):
        nb = nb[: s["s"]] + nb[s["bs"]: s["be"]] + nb[s["e"]:]
    try:
        new = ast.parse(nb.decode("utf-8"))
    except Exception:
        return False
    return ast.dump(_Flatten().visit(ast.parse(src))) == ast.dump(new)


def name_tests(src):
    """IfExp whose test is a bare Name: (n_names, n_allcaps, n_bound_once_to_module_literal)."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError):
        return 0, 0, 0
    binds, dynamic, lit = Counter(), set(), {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            binds[n.id] += 1
        elif isinstance(n, ast.arg):
            binds[n.arg] += 1
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            binds[n.name] += 1
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                binds[(a.asname or a.name).split(".")[0]] += 1
        elif isinstance(n, ast.ExceptHandler) and n.name:
            binds[n.name] += 1
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            dynamic.update(n.names)
    for st in tree.body:
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name) \
                and isinstance(st.value, ast.Constant):
            lit[st.targets[0].id] = st.value.value
    nn = caps = once = 0
    for n in ast.walk(tree):
        if isinstance(n, ast.IfExp) and isinstance(n.test, ast.Name):
            nn += 1
            nm = n.test.id
            caps += nm.isupper() and len(nm) > 1
            once += binds[nm] == 1 and nm in lit and nm not in dynamic
    return nn, caps, once


def corpus_stats(label, srcs, show=0, names=False):
    n_files = ok = chars = total_if = const_if = skipped_f = rt_fail = gate_n = 0
    saved_all = saved_gate = 0
    nn = caps = once = 0
    kinds, kinds_gate, per, shown, by_file = Counter(), Counter(), [], [], Counter()
    for path, src in srcs:
        n_files += 1
        r = sites(src)
        if r is None:
            continue
        ok += 1
        chars += len(src)
        t, out, sf, b = r
        total_if += t
        skipped_f += sf
        const_if += len(out)
        if out and not roundtrip_ok(src, out, b):
            rt_fail += 1
        if names:
            a, c, d = name_tests(src)
            nn, caps, once = nn + a, caps + c, once + d
        for s in out:
            by_file[path] += 1
            sv = est_tokens(s["span"]) - est_tokens(s["br"])
            saved_all += max(0, sv)
            kinds[s["kind"]] += 1
            if est_tokens(s["span"]) >= MIN_TOK:
                gate_n += 1
                saved_gate += max(0, sv)
                per.append(sv)
                kinds_gate[s["kind"]] += 1
            if len(shown) < show:
                shown.append((path, s["line"], s["text"].replace("\n", "\\n")[:100], sv))
    toks = est_tokens(chars)
    print(f"== {label}")
    print(f"files parsed {ok} of {n_files}; chars {chars:,} (~{toks:,} est. tokens)")
    print(f"IfExp nodes (all) {total_if:,}; pure-constant condition, outermost, outside f-strings: {const_if}; "
          f"constant ones skipped inside f-strings: {skipped_f}; round-trip failures: {rt_fail}")
    print(f"  by condition kind {dict(kinds)}; by file {dict(by_file) if len(by_file) <= 6 else str(len(by_file)) + ' files'}")
    print(f"est. tokens saved, no size gate: {saved_all} = {100 * saved_all / max(1, toks):.5f}% of corpus tokens")
    print(f"sites passing the spec's 40-token gate: {gate_n}; est. tokens saved: {saved_gate} "
          f"= {100 * saved_gate / max(1, toks):.5f}%")
    if per:
        per.sort(reverse=True)
        print(f"  per gated site, est. tokens: max {per[0]}, median {per[len(per) // 2]}, min {per[-1]}")
    if names:
        print(f"IfExp whose test is a bare name: {nn}; of those ALLCAPS {caps}; bound exactly once, to a literal at "
              f"module level (the dead_branch 'name bound once' rule): {once}")
    for p, ln, tx, sv in shown:
        print(f"  site {p}:{ln}  saves {sv}  | {tx}")


def git(*a, raw=False):
    r = subprocess.run(["git", "-C", REPO, *a], capture_output=True, check=True)
    return r.stdout if raw else r.stdout.decode("utf-8", "replace")


# ---- controls: known positives and negatives, and the round trip -----------------------------------
FIX = (
    "a = 1 if True else 2\n"                      # + bool
    "b = 'x' if 0 else 'y' * 40\n"                # + number (false branch)
    "c = (1 if not False else 2)\n"               # + not, parenthesised
    "d = 'lo' if 3 > 2 else 'hi'\n"               # + compare
    "e = 1 if True and 0 else 2\n"                # + boolop (False)
    "f = 1 if x else 2\n"                         # - name
    "g = 1 if TYPE_CHECKING else 2\n"             # - flag name
    "h = 1 if sys.platform == 'linux' else 2\n"   # - attribute
    "i = 1 if __debug__ else 2\n"                 # - dunder name
    "j = f'{1 if True else 2}'\n"                 # constant but inside an f-string: skipped, never rewritten
    "k = 1 if 'a' < 1 else 2\n"                   # - incompatible compare raises: not constant
    "l = 1 if True else (2 if False else 3)\n"    # nested: outermost site only
    "m = 'é' if True else 'ü'; n = 'ü' if False else 'é'\n"  # non-ASCII: byte offsets
)
tot, out, sf, bb = sites(FIX)
assert sorted(s["line"] for s in out) == [1, 2, 3, 4, 5, 12, 13, 13], out
assert sf == 1 and roundtrip_ok(FIX, out, bb)
neg = sites("f = 1 if x else 2\ng = 1 if flag() else 2\n")
assert neg is not None and neg[1] == [], neg
assert name_tests("FLAG = True\ndef f():\n    return 1 if FLAG else 2\n") == (1, 1, 1)
assert name_tests("FLAG = True\nFLAG = False\nx = 1 if FLAG else 2\n") == (1, 1, 0)
print("controls ok: fixture finds", len(out), "constant sites, leaves the non-constant, flag, sys.* and f-string cases "
      "alone, and the exact-span rewrite re-parses to the same AST")

# ---- corpus 1: tracked .py at REF -----------------------------------------------------------------
paths = [p for p in git("ls-tree", "-r", "--name-only", REF).splitlines() if p.endswith(".py")]
srcs1 = [(p, git("show", f"{REF}:{p}", raw=True).decode("utf-8", "replace")) for p in paths]
corpus_stats(f"{REF}: {len(paths)} tracked .py files", srcs1, show=20, names=True)


# ---- corpus 2/3: every distinct COMMITTED .py blob (untracked files are not objects, so not seen) -----
def blob_corpus(ref_args):
    blobs = {}
    for line in git("rev-list", "--objects", *ref_args).splitlines():
        parts = line.split(" ", 1)
        if len(parts) == 2 and parts[1].endswith(".py"):
            blobs[parts[0]] = parts[1]
    return [(p, git("cat-file", "blob", sha, raw=True).decode("utf-8", "replace")) for sha, p in blobs.items()]


corpus_stats(f"{REF}: distinct committed .py blobs in history", blob_corpus([REF]), names=True)
corpus_stats("all refs (every branch): distinct committed .py blobs", blob_corpus(["--all"]))

# ---- corpus 4: added lines in `git log -p` (a hunk is a fragment, so a lexical probe only) -----------
LIT = r"""(?:True|False|None|\d[\d_.]*|'[^']*'|"[^"]*")"""
lex = re.compile(r"\bif\s+(?:not\s+)?" + LIT + r"(?:\s*(?:==|!=|<=|>=|<|>)\s*" + LIT + r")?\s+else\b")
for pos in ("x = 1 if True else 2", "y = 'a' if 0 else 'b'", "z = 1 if not False else 2", "w = 1 if 3 > 2 else 0"):
    assert lex.search(pos), pos          # positive controls
for neg_line in ("x = 1 if foo else 2", "x = 1 if a == 1 else 2", "if True:", "else 1 if x"):
    assert not lex.search(neg_line), neg_line  # negative controls
log = git("log", "-p", "--format=", REF, "--", "*.py")
added = [l[1:] for l in log.splitlines() if l.startswith("+") and not l.startswith("+++")]
cand = [l for l in added if re.search(r"\bif\b", l) and re.search(r"\belse\b", l)]
hits = [l for l in added if lex.search(l)]
print("== git log -p added .py lines (lexical probe on fragments; a ternary split across lines is not seen)")
print(f"controls ok; added lines {len(added):,}; lines holding both `if` and `else` {len(cand):,}; "
      f"lines matching `if <literal> else` {len(hits)}")
for l in hits[:10]:
    print("   ", l.strip()[:140])


# ---- corpus 5/6: other people's Python on this machine (public code, not transcripts) ----------------
def tree_corpus(root, cap=4000):
    res = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d != "__pycache__"]
        for f in fn:
            if f.endswith(".py") and len(res) < cap:
                p = os.path.join(dp, f)
                try:
                    res.append((os.path.relpath(p, root), open(p, encoding="utf-8", errors="replace").read()))
                except OSError:
                    pass
    return res


std = sysconfig.get_paths()["stdlib"]
corpus_stats(f"CPython {sys.version.split()[0]} stdlib (public code)", tree_corpus(std), show=6)
pure = sysconfig.get_paths()["purelib"]
if os.path.isdir(pure):
    corpus_stats("site-packages (public code)", tree_corpus(pure))
```

## Appendix B: edge cases for the exact-span rewrite

Run as `python3 -I edge_cases.py` with `path` set to the script above. It loads that script's functions, applies the
rewrite and prints each result.

```python
"""Edge cases for the exact-span rewrite: does the fail-closed AST round trip catch the unsafe ones?
Loads only the function section of ternary_ceiling.py (everything before its controls)."""
import sys

path = "ternary_ceiling.py"  # the script in appendix A
text = open(path, encoding="utf-8").read()
head = text.split("# ---- controls:")[0]
sys.argv = ["x", ".", "HEAD"]
ns = {}
exec(compile(head, path, "exec"), ns)

cases = {
    "plain":              "a = 1 if True else 2\n",
    "paren body walrus":  "a = x if False else (y := 3)\n",
    "paren body ok":      "a = x if False else (lambda: 2)\n",
    "in call":            "f(1 if True else 2, k=3 if 0 else 4)\n",
    "multi-line":         "z = foo(\n    1 if True\n    else bar(\n        2),\n)\n",
    "comment inside":     "z = [\n    1 if True  # keep\n    else 2,\n]\n",
    "crlf":               "a = 1 if True else 2\r\nb = 3 if 0 else 4\r\n",
    "tab+unicode":        "def f():\n\tq = 'é' if True else 'ü'  # ü\n\treturn 'ü' if 0 else q\n",
    "walrus in test arm": "a = (y := 1) if True else 2\n",
    "nested in taken":    "a = (1 if True else 2) if True else 3\n",
    "chain":              "a = 1 if False else 2 if True else 3\n",
    "lambda body":        "g = lambda: 1 if True else 2\n",
    "fstring (skipped)":  "s = f'{1 if True else 2}'\n",
    "yield":              "def g():\n    yield 1 if True else 2\n",
}
for name, src in cases.items():
    r = ns["sites"](src)
    if r is None:
        print(f"{name:20} parse failed")
        continue
    tot, out, sf, b = r
    ok = ns["roundtrip_ok"](src, out, b) if out else None
    nb = b
    for s in sorted(out, key=lambda r: -r["s"]):
        nb = nb[: s["s"]] + nb[s["bs"]: s["be"]] + nb[s["e"]:]
    print(f"{name:20} sites={len(out)} fstring_skipped={sf} roundtrip={ok}  -> {nb.decode()!r}")
```
