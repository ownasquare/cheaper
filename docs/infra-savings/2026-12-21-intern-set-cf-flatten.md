# cf_flatten: boundary doc and measured ceiling (no code)

Written 2026-12-21 (Pacific) in the sparse worktree `intern-cf-flatten`, cut from `origin/dev` `81ab040`. Spec:
`2026-12-21-intern-set-spec.md` section 5. Survey: `2026-12-21-intern-set-survey.md` sections 2, 5 (item 5) and 6.
**observed** means I read or ran it in this session; **inferred** means I did not check it. A grep that matched
nothing is written "my grep did not match", and every such zero ran beside a positive control.

The dispatcher's own brief to this session (session `local_3d3c040a`, started by `local_2f2ba86e`) is not in my
context: the first message I hold is the watchdog's. The survey is therefore my brief, and the survey's rule
(section 2: the earlier landed spec owns the mechanism, and a boundary doc with no code is an accepted result) is the
rule I applied. Nothing here relies on a message I cannot show.

## Result

No `cf_flatten.py` is built. Spec section 5 is a near-strict duplicate of the constant-condition analyzer that
`dead_branch`, `partial_eval` and `dead_code` each describe, and the measured ceiling for the statement form it
names (an `if` whose test is a pure constant) is **0 sites in this repo**, and the only site in any corpus that
clears the spec's own size gate is one disabled test block in the CPython stdlib that is already `dead_code`'s form:

| What was parsed | `if` heads | Constant-test heads | Est. tokens saved (no gate / 100-token gate) |
|---|---|---|---|
| this repo, 111 tracked `.py` files at `origin/dev` | 1,390 | **0** | 0 / 0 |
| 319 distinct committed `.py` blobs in `origin/dev` history | 8,371 | **0** | 0 / 0 |
| 607 distinct committed `.py` blobs reachable from any ref (`rev-list --objects --all`) | 13,980 | **0** | 0 / 0 |
| added `.py` lines in `git log -p` (47,123 lines; a lexical probe) | n/a | **0** lines of the form `if` or `elif <literal>:` | n/a |
| site-packages on this machine (709 files) | 11,611 | **0** | 0 / 0 |
| CPython 3.11.0 stdlib (2,443 files parsed of 2,450) | 38,818 | **85** (16 files, all test code) | 1,478 (0.0131%) / **495** (0.0044%, one site) |

Nothing is wired, no `Feature` row is added, no name goes into `layer_kit.LAYERS`, no test file is added to the repo
(there is no layer code to test; the script carries its own controls and a mutation check, Appendix B) and no PR is
opened. The deliverable is this doc, a board row, a process-deviation row and `LANE DONE`.

## 1. Boundary (observed)

| Spec 5 item | Earlier spec | Verdict |
|---|---|---|
| 5.1: a constant condition keeps both arms and the branch syntax | `dead_branch` spec section 1 (read: constant conditions that resolve to false are stripped); `partial_eval` spec 1.2 (as the `ternary_flat` doc quotes it, "dead branches ... replaced with their results"; not re-read here); `dead_code` (its marker names "unreachable code"; read in the code) | same problem |
| 5.2: keep the taken branch, drop the syntax and the untaken arm | the same three; `ternary_flat` (`88ae41a`) is this node's expression form and ended at a measured zero | same mechanism; the only extra clause is that the TRUE arm is kept and dedented, where `dead_branch` strips only false conditions |
| 5.3: skip non-constants and blocks under 100 tokens; log tokens saved | `dead_branch` gates at 150 tokens, `partial_eval` at 500, `ternary_flat` at 40; all log through the shared `layer_events` call | same test, a different gate number |
| "the original construct remains in the local cache" | the gateway runs no tool loop, so the model has no wire form to ask for it (relayed from the `ternary_flat` doc, section 1; not re-read here) | the survey's redefinition stands: v1 keeps nothing on disk |

Checks that no code slice is left but the two the table names:

- **No analyzer has landed (observed on `origin/dev`).** `git ls-tree -r --name-only origin/dev` filtered to
  `cli/assets/gateway/app/` and to the names `dead|branch|partial|const|flatten|fold|layer_kit|more_layers` returned
  `layer_kit.py` and `more_layers.py` only (the control: the pattern is what matched them). Over all 243 local and
  remote refs, a loop that asks each ref's tree for one module name found `layer_kit.py` on 201, `partial_eval.py` on
  2, `dead_code.py` on 1, and `dead_branch.py`, `cf_flatten.py`, `const_fold.py` and `const_prop.py` on **0**. The
  three positive names ran through the same loop, so the zeros are not a broken instrument.
- **`dead_code` (unmerged; branch `claude/layer-dead-code-c6128b`, tip `34dd89e`) takes one narrow form.** Its only
  `ast.If` use is line 108: `drop = [st for st in live if isinstance(st, ast.If) and _is_false(st.test) and not
  st.orelse]`, and `_is_false` is a bare `Constant` that is `False` or an exact `int` equal to 0. It deletes the whole
  statement and never dedents anything. A constant-true `if`, an `if` with an `else` or an `elif`, `None`, `0.0` and
  `''` tests, and every compare or `and`/`or` form are outside it.
- **`partial_eval` (PR #47, branch `wt/layer-partial-eval`, tip `cee3621`) takes none.** `ast.If` 0 and `IfExp` 0 in its
  611 lines (my grep; the control on `dead_code.py` matched once, line 108).
- **`dead_branch`: no code anywhere.** Its worktree `layer-dead-branch-0a22cd` was at `a22fd08` with an empty
  `git log origin/dev..HEAD`, and the 243-ref loop above found no `dead_branch.py`.

So the uncovered slice is real and small: constant-true heads (header dropped, body dedented), constant-false heads
with an `else` or `elif`, and the non-bare forms. Section 2 measures exactly that slice.

## 2. Ceiling (observed; method and script in Appendix A)

**Unit.** An `if` statement that heads its chain (an `elif` arm is the same AST as `else:` plus `if`, so the source
text decides: a node whose text starts with `elif` is an arm). A head is a site when its test is a pure constant by
`ternary_flat`'s own `const_value`, copied so the two numbers compare: a literal, `not` or a unary sign on a
literal, a comparison of literals that evaluates without raising, or `and`/`or` of those. A name is never constant,
so `TYPE_CHECKING`, `__debug__`, `sys.platform`, `sys.version_info`, `if __name__` and flag names are out by
construction (the survey's rule). `while` is not an `if` and is not counted. Two tiers are reported: **strict**
(the survey's "a literal or its negation") and **wide** (compares and `and`/`or`).

**Rewrite and arithmetic.** The taken arm replaces the whole construct: the true body, or the `else` body, or the next
`elif` arm renamed to `if`, or nothing; a suite that would be left empty gets `pass`. The taken statements are
dedented by the indent difference, never with `ast.unparse`. Tokens are `layer_kit.est_tokens` (`int(chars / 3.5) +
1`, "deliberately high") of the whole construct minus the same of the replacement, so a site's saving is the header
line, the dropped arms and the dedent whitespace. **The gate** (spec 5.3, "blocks under 100 tokens") is read as the
construct itself, so a site counts only if `est_tokens(construct) >= 100`, about 347 characters. The other reading
(the whole code block the construct sits in) is the "no gate" column, which is an upper bound.

**Hazards, found and counted, never silently rewritten.** `oneliner` (the taken statements share the header's line,
`if 1: pass`; 29 of the 85 stdlib sites), `multiline_string` (a string literal spans lines inside the taken region,
so a dedent would change its value), `dedent_unsafe` (a continuation line sits left of the block's indent) and
`tokenize_failed`. A site with a hazard still counts in the arithmetic, but the layer would leave it alone. Every
hazard-free site is applied to the text at once and the result is re-parsed and compared with `ast.dump` against the
original AST with the same statements replaced: **0 round-trip failures** (15 stdlib files carried clean sites; the
other corpora had none).

| Corpus | files parsed | est. tokens | `if` heads | `elif` arms | constant heads (strict / wide) | est. tokens saved, no gate | passing the 100-token gate | outside `dead_code`'s form: sites / saved / gated |
|---|---|---|---|---|---|---|---|---|
| 111 tracked `.py` at `origin/dev` | 111 of 111 | 599,920 | 1,390 | 67 | 0 / 0 | 0 | 0 | 0 / 0 / 0 |
| 319 history blobs | 319 of 319 | 2,993,871 | 8,371 | 368 | 0 / 0 | 0 | 0 | 0 / 0 / 0 |
| 607 blobs, all refs | 607 of 607 | 4,602,542 | 13,980 | 737 | 0 / 0 | 0 | 0 | 0 / 0 / 0 |
| site-packages | 709 of 709 | 2,546,187 | 11,611 | 1,087 | 0 / 0 | 0 | 0 | 0 / 0 / 0 |
| CPython 3.11.0 stdlib | 2,443 of 2,450 | 11,311,808 | 38,818 | 3,659 | 51 / 34 | 1,478 (0.01307%) | **1**, saving 495 (0.00438%) | 72 / 764 / **0** |

- **By form in the stdlib (85 sites):** true 39, false with an `else` 6, `dead_code`'s form (bare `False` or `0`, no
  `else`) 13, false with no `else` in some other form 27.
- **Constant `elif` arms under a live head:** 0 in every corpus, stdlib included (3,659 arms); none was rewritten.
- **The name pattern `dead_branch` adds ("a name bound exactly once, to a literal at module level"):** this repo has
  101 `if` nodes tested on a bare name (3 ALLCAPS) and history has 855 (47 ALLCAPS); **0** of them qualify in either.
  Binding analysis is that layer's ground, so I stopped there.
- **Lexical probe over `git log -p`:** 47,123 added `.py` lines, 0 of the form `if|elif <literal>:`; its controls (five
  positive and five negative lines, asserted before the count) ran first.
- **Controls first, then a mutation check.** The fixture finds the intended constant heads (true, false with `else`,
  `if 0:`, `not`, compare, `and`), rewrites them to the exact expected text, and leaves alone `TYPE_CHECKING`,
  `sys.platform`, `__debug__`, a call, a compare that raises (`'a' < 1`), `if __name__` and `while True`; it flags the
  one-liner, the multi-line string and the continuation line; it covers CRLF, tabs with non-ASCII, a decorator and a
  comment left of the block; and it breaks the rewrite on purpose to prove the round trip can fail.
  **Mutation check:** 15 one-line breaks of a scratch copy of the script (a literal that is no longer constant, a bare name counted as constant, inverted truthiness, the wrong arm kept, an `elif` read as a head, no `elif` rename, no dedent, each hazard dropped, no `pass` on the text side and on the AST side, nested sites counted as outermost, `dead_code`'s form not recognised, a unary sign not strict) each went through the controls: **15 of 15 were killed** by a named `AssertionError`, and the unmutated script stayed green (Appendix B).

## 3. What the 85 stdlib sites are (hand-read)

All 85 are in 16 files, every one of them test code or a test fixture:

- **43 are the two copies of the grammar test** (`test/test_grammar.py` 22, `lib2to3/tests/data/py3_test_grammar.py`
  21): `if 1: pass`, `if not not not 1: pass`, `if 1 < 1 > 1 == 1 >= 1 <= 1 != 1 in 1 ...: pass`. They exist to prove the
  parser accepts those conditions. The same two files held all 30 of `ternary_flat`'s sites.
- **18 are `test/test_types.py`** (`if 0: self.fail('0 is true instead of false')`): the test checks how Python
  evaluates a literal condition, so flattening it removes the assertion.
- **8 are `test/test_sys_settrace.py`** and **4 are `test/test_traceback.py`** (`if True: raise ValueError("basic caret
  tests")`): from the file names and message text (inferred), the line trace and the traceback caret text are the
  things under test, and a flattened construct changes both.
- **The other 12 are in 11 files.** Nine are `dead_code`'s form: `if False:` or `if 0:` bodies, such as
  `test/test_urllib2net.py:128` (`if 0:  # for debugging`) and `test/test_unicode.py:583`. Three are not:
  `test/inspect_fodder2.py:237` (`if True:` over a class block, with an `else:` that holds another definition of the
  same class; the file name suggests a fixture for `inspect`, inferred), `test/test_compile.py:762` (`if 1:` inside a
  function named `unused_block_if_else`) and `test/test_peepholer.py:485` (`if True or False:`). None of the three
  reaches the gate.
- **The one site that clears the gate** is `test/test_unicode.py:583` to 631: `if 0:` over 49 lines of disabled tests
  (the first comment line reads "Move these tests to a Unicode collation module test"). It is `dead_code`'s form, so
  `dead_code` would already remove it in a whole-file read, and flattening it would save an estimated 495 tokens in a
  39.6 MB corpus.

Real application code in the stdlib that a user would paste into a prompt has no constant `if` in this sample: the
sites are what a test of the language needs.

## 4. Survey section 5 item 5, check by check

- **Python only, by `ast`:** 111 of 111 tracked files and 319 of 319 historical blobs parsed. Other languages are a
  no-op; `if (true)` in JS or `if 0` in shell would need a parser the tree does not have (relayed, AST survey).
- **"Pure constant" is a literal or its negation, never `TYPE_CHECKING`, `__debug__`, `sys.platform`, `if __name__` or
  a flag name:** the strict tier is exactly that; the wide tier adds literal compares and `and`/`or`; both are 0 here.
- **Removing a guard dedents the body and shifts line numbers:** shown, not assumed. A flattened block differs from the
  file on disk, so an exact-string edit (`old_string`) built from what the model saw fails against the real file. At
  the rates above this plausibly costs more than it saves (an estimate, not measured): the whole stdlib saving is 1,478
  estimated tokens, which one retried edit can exceed.
- **Measure how many constant guards the repo has, expect near zero:** measured, zero.
- **Import the analyzer that lands first (`dead_branch`, else `partial_eval`):** neither has landed (section 1); I wrote
  no second analyzer. The script above only measures; it rewrites in memory to prove the arithmetic and the round trip.
- **Hazards a real implementation would need:** a suite that is emptied needs `pass`; two removed statements in one
  suite need one `pass`, not two (a control covers it); the next `elif` becomes the head; a one-liner needs its
  statement moved to its own line; a multi-line string or a left-of-block continuation line makes the site unsafe to
  dedent; nested sites need a second pass (none found).

## 5. Recommendation (not applied)

Fold into whichever of `dead_branch` or `partial_eval` lands an analyzer first, and give constant-true heads and
heads with an `else` no rewrite on this evidence. If the owner of that analyzer wants them anyway, a shadow count
only (constant `if` heads per thousand Python blocks in real traffic) would settle what this repo cannot; ship a
rewrite only if that count is not near zero. What I can hand over, from Appendix A (not copied from any unmerged
branch):

- the strict constant test and the two tiers above;
- the line rewrite for a head, with its four hazards, the `elif` to `if` rename, and the `pass` rule for an emptied
  suite, each with a control;
- the fail-closed round trip: apply, re-parse, compare `ast.dump` with the transformed original, and leave the block
  unchanged on any difference.

For `dead_code`'s owner: its `_is_false` already covers the one form that mattered here; the ceiling for its own go/no-go
on this node is the 13 `dead_code`-form stdlib sites and the single gated one.

## 6. Not verified

- **Other people's code beyond this machine.** The corpora are this repo, its history, the local CPython 3.11 stdlib
  and site-packages. Code the gateway sees in live traffic (other languages, generated code, old `if 0:` debug blocks
  in files people paste) is unmeasured. The spec's premise that simple constant `if`s occur is shown only by test
  fixtures here; it is not refuted for code I did not see.
- **Live traffic.** Nothing is wired and I read no session transcript, so there is no shadow number.
- **Real tokens and dollars.** Tokens are the 3.5-characters-per-token estimate; no tokenizer ran and no dollar value
  was computed.
- **Which reading of the 100-token gate the spec means.** Both are reported; neither changes the verdict.
- **Sibling state.** I read `dead_code.py` (tip `34dd89e`) and `partial_eval.py` (PR #47, `cee3621`) at one moment; both
  are unmerged and move.
- **The `origin/dev` ref of the run.** The run of 01:25 PT resolved `origin/dev` in a clone that other sessions also
  fetch into; the 111-file count is the pin, not a commit id.

## Appendix A: the measurement script

Stdlib only, Python 3.9 or later (run on 3.11.0). `python3 -I cf_flatten_ceiling.py --controls` runs the fixtures
alone; `python3 -I cf_flatten_ceiling.py <repo> <ref>` runs them and then every corpus. It reads git objects and the
local Python install only. SHA-256 of the file as run: `fd8dd7088b801ca015f48a0c55a227893a857f1fb718eb819d4da69a96aafb41`.

```python
"""Ceiling for control-flow flattening (intern batch, layer 5, `cf_flatten`): how many `if` STATEMENTS have a
pure-constant condition, what flattening them would save under layer_kit.est_tokens, and whether the exact line
rewrite (keep the taken arm, dedent it, drop the rest) round-trips through the AST.

Reads git objects of one repo and the local Python stdlib and site-packages only (no transcripts, no network).
Stdlib only. Usage:
    python3 -I cf_flatten_ceiling.py --controls          # the fixture controls only
    python3 -I cf_flatten_ceiling.py <repo> <ref>        # controls, then every corpus
"""
import ast
import io
import os
import re
import subprocess
import sys
import sysconfig
import tokenize
from collections import Counter

MIN_TOK = 100  # spec 5.3: skip blocks under 100 tokens (read here as: the whole if-construct)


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


def is_strict(n):
    """The survey's definition: a literal or its negation."""
    return isinstance(n, ast.Constant) or (isinstance(n, ast.UnaryOp) and is_strict(n.operand))


_NL = re.compile(rb"\r\n|\r|\n")


def split_lines(b):
    """Byte lines with their terminators. ast counts \\r\\n, \\r and \\n as one line break each."""
    out, pos = [], 0
    for m in _NL.finditer(b):
        out.append(b[pos:m.end()])
        pos = m.end()
    if pos < len(b):
        out.append(b[pos:])
    return out


def multiline_string_lines(b):
    """1-based line numbers covered by a multi-line string token (continuation lines are content, not
    indentation, so a dedent would corrupt them). None when the file cannot be tokenized."""
    covered, stack = set(), []
    fstart, fend = getattr(tokenize, "FSTRING_START", None), getattr(tokenize, "FSTRING_END", None)
    try:
        for t in tokenize.tokenize(io.BytesIO(b).readline):
            if t.type == tokenize.STRING and t.end[0] > t.start[0]:
                covered.update(range(t.start[0], t.end[0] + 1))
            elif fstart is not None and t.type == fstart:
                stack.append(t.start[0])
            elif fend is not None and t.type == fend:
                s0 = stack.pop()
                if t.end[0] > s0:
                    covered.update(range(s0, t.end[0] + 1))
    except (tokenize.TokenError, SyntaxError, IndexError):
        return None
    return covered


def start_line(st):
    return min([st.lineno] + [d.lineno for d in getattr(st, "decorator_list", ())])


class Src:
    def __init__(self, src):
        self.b = src.encode("utf-8")
        self._lines = self._ml = None
        self._ml_done = False

    @property
    def lines(self):
        if self._lines is None:
            self._lines = split_lines(self.b)
        return self._lines

    @property
    def ml(self):
        if not self._ml_done:
            self._ml, self._ml_done = multiline_string_lines(self.b), True
        return self._ml

    def is_elif(self, node):
        """An `elif` arm and `else:` + `if` are the same AST; the source text tells them apart."""
        ln = self.lines[node.lineno - 1]
        return ln[node.col_offset:node.col_offset + 4] == b"elif"

    def plan(self, N, parent, fname, lst):
        """Plan for one if-HEAD with a pure-constant test, else None."""
        v = const_value(N.test)
        if v is _NO:
            return None
        tv = bool(v)
        L = self.lines
        first = L[N.lineno - 1]
        nl = first[len(first.rstrip(b"\r\n")):] or b"\n"
        indent = first[:N.col_offset]
        Sb = b"".join(L[N.lineno - 1:N.end_lineno])
        T = N.body if tv else N.orelse
        hazards = []
        if not T:
            R = b""
        elif not tv and len(T) == 1 and isinstance(T[0], ast.If) and self.is_elif(T[0]):
            region = L[T[0].lineno - 1:N.end_lineno]
            region[0] = region[0].replace(b"elif", b"if", 1)  # the next arm becomes the head
            R = b"".join(region)
        else:
            a, z = start_line(T[0]), T[-1].end_lineno
            one = bool(L[a - 1][:T[0].col_offset].strip())
            if one:
                hazards.append("oneliner")  # the taken statements share the header's line
            delta = 0 if one else T[0].col_offset - N.col_offset
            if delta <= 0 and not one:
                hazards.append("indent")
            ml = self.ml
            if ml is None:
                hazards.append("tokenize_failed")
            elif any(k in ml for k in range(a, z + 1)):
                hazards.append("multiline_string")
            out = []
            for i, ln in enumerate(L[a - 1:z]):
                if one and i == 0:  # best effort for the arithmetic only: the statement, at the head's indent
                    out.append(indent + ln[T[0].col_offset:])
                    continue
                if ml and (a + i) in ml:  # string content: the site is already flagged, keep the line as it is
                    out.append(ln)
                    continue
                body = ln.rstrip(b"\r\n")
                if not body.strip():
                    out.append(ln)
                    continue
                lead = len(body) - len(body.lstrip(b" \t\f"))
                if lead >= delta:
                    cut = max(delta, 0)
                elif body.lstrip().startswith(b"#"):
                    cut = lead  # a comment may sit left of the block; it is not code
                else:
                    hazards.append("dedent_unsafe")
                    cut = lead
                out.append(ln[cut:])
            R = b"".join(out)
        dc = (not N.orelse and isinstance(N.test, ast.Constant)
              and (N.test.value is False or (type(N.test.value) is int and N.test.value == 0)))
        return dict(node=N, parent=parent, fname=fname, lst=lst, tv=tv, T=T, a=N.lineno, z=N.end_lineno,
                    Sb=Sb, R=R, indent=indent, nl=nl, hazards=hazards, strict=is_strict(N.test), dc=dc,
                    has_else=bool(N.orelse), line=N.lineno)


def form(p):
    if p["tv"]:
        return "true"
    if p["has_else"]:
        return "false+else"
    return "false, dead_code form" if p["dc"] else "false, no else, other"


class _Flat:
    """The same rewrite on the AST: replace each chosen if-head by its taken statements."""

    def __init__(self, chosen):
        self.chosen = chosen

    def run(self, tree):
        for parent in list(ast.walk(tree)):
            for fname in ("body", "orelse", "finalbody"):
                lst = getattr(parent, fname, None)
                if not isinstance(lst, list) or not any(id(s) in self.chosen for s in lst):
                    continue
                new = []
                for s in lst:
                    if id(s) in self.chosen:
                        new.extend(self.chosen[id(s)])
                    else:
                        new.append(s)
                if not new and not isinstance(parent, ast.Module):
                    new = [ast.Pass()]
                setattr(parent, fname, new)
        return tree


def analyze(src):
    """-> dict, or None on a parse failure. `sites` are the OUTERMOST constant heads; `nested` ones sit inside
    another site's span (a second pass would see them). `new` is the text with every hazard-free site applied."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError):
        return None
    S = Src(src)
    heads = arms = 0
    plans, arm_found = [], []
    for parent in list(ast.walk(tree)):
        for fname in ("body", "orelse", "finalbody"):
            lst = getattr(parent, fname, None)
            if not isinstance(lst, list):
                continue
            for st in lst:
                if not isinstance(st, ast.If):
                    continue
                if isinstance(parent, ast.If) and fname == "orelse" and len(lst) == 1 and S.is_elif(st):
                    arms += 1
                    continue
                heads += 1
                p = S.plan(st, parent, fname, lst)
                if p is not None:
                    plans.append(p)
                    continue
                arm = st
                while len(arm.orelse) == 1 and isinstance(arm.orelse[0], ast.If) and S.is_elif(arm.orelse[0]):
                    arm = arm.orelse[0]
                    v = const_value(arm.test)
                    if v is not _NO:
                        arm_found.append((st, arm, bool(v)))
    plans.sort(key=lambda p: (p["a"], -p["z"]))
    sites, nested = [], []
    for p in plans:
        (nested if any(o["a"] <= p["a"] and p["z"] <= o["z"] for o in sites) else sites).append(p)
    arm_sites = [(h, a, tv) for h, a, tv in arm_found
                 if not any(o["a"] <= a.lineno and a.end_lineno <= o["z"] for o in sites)]
    rewrite = [p for p in sites if not p["hazards"]]
    groups = {}
    for p in rewrite:
        if not p["T"]:
            groups.setdefault((id(p["parent"]), p["fname"]), []).append(p)
    for ps in groups.values():  # a suite whose every statement is removed needs a `pass`
        if not isinstance(ps[0]["parent"], ast.Module) and len(ps) == len(ps[0]["lst"]):
            last = max(ps, key=lambda q: q["a"])
            last["R"] = last["indent"] + b"pass" + last["nl"]
    new, ok = S.b, None
    if rewrite:
        L = list(S.lines)
        for p in sorted(rewrite, key=lambda q: -q["a"]):
            L[p["a"] - 1:p["z"]] = [p["R"]] if p["R"] else []
        new = b"".join(L)
        try:
            ok = (ast.dump(_Flat({id(p["node"]): p["T"] for p in rewrite}).run(tree))
                  == ast.dump(ast.parse(new.decode("utf-8"))))
        except (SyntaxError, ValueError, RecursionError, UnicodeDecodeError):
            ok = False
    return dict(heads=heads, arms=arms, sites=sites, nested=nested, arm_sites=arm_sites, new=new, ok=ok, S=S)


def arm_saving(S, head, arm, tv):
    """Arithmetic only (no rewrite, no round trip): an elif arm with a constant test.
    True: `elif C:` becomes `else:` and the later arms go. False: the arm's header and body go."""
    L = S.lines
    if tv:
        tail = b"".join(L[arm.body[-1].end_lineno:head.end_lineno])
        hdr = b"".join(L[arm.lineno - 1:arm.body[0].lineno - 1]) if arm.body[0].lineno > arm.lineno else \
            L[arm.lineno - 1][:arm.body[0].col_offset]
        return len(tail.decode("utf-8", "replace")) + max(0, len(hdr.decode("utf-8", "replace")) - 6)
    gone = b"".join(L[arm.lineno - 1:arm.body[-1].end_lineno])
    return len(gone.decode("utf-8", "replace"))


def name_tests(src):
    """If nodes whose test is a bare Name: (n_names, n_allcaps, n_bound_once_to_module_literal)."""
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
        if isinstance(n, ast.If) and isinstance(n.test, ast.Name):
            nn += 1
            nm = n.test.id
            caps += nm.isupper() and len(nm) > 1
            once += binds[nm] == 1 and nm in lit and nm not in dynamic
    return nn, caps, once


def corpus_stats(label, srcs, show=0, names=False):
    n_files = ok_files = chars = heads = arms = 0
    sites_n = nested_n = rt_fail = rt_ok = 0
    by_tier, by_form, by_haz = Counter(), Counter(), Counter()
    saved_all = gate_n = saved_gate = unc_n = unc_saved = unc_gate_n = unc_gate_saved = 0
    arm_n = arm_gate_n = arm_saved_gate = 0
    nn = caps = once = 0
    per, shown, files_with = [], [], Counter()
    for path, src in srcs:
        n_files += 1
        r = analyze(src)
        if r is None:
            continue
        ok_files += 1
        chars += len(src)
        heads += r["heads"]
        arms += r["arms"]
        sites_n += len(r["sites"])
        nested_n += len(r["nested"])
        if r["ok"] is True:
            rt_ok += 1
        elif r["ok"] is False:
            rt_fail += 1
        if names:
            a, c, d = name_tests(src)
            nn, caps, once = nn + a, caps + c, once + d
        for p in r["sites"]:
            files_with[path] += 1
            Sc, Rc = len(p["Sb"].decode("utf-8", "replace")), len(p["R"].decode("utf-8", "replace"))
            sv = max(0, est_tokens(Sc) - est_tokens(Rc))
            by_tier["strict" if p["strict"] else "wide"] += 1
            by_form[form(p)] += 1
            for h in set(p["hazards"]):
                by_haz[h] += 1
            saved_all += sv
            if not p["dc"]:
                unc_n += 1
                unc_saved += sv
            if est_tokens(Sc) >= MIN_TOK:
                gate_n += 1
                saved_gate += sv
                per.append(sv)
                if not p["dc"]:
                    unc_gate_n += 1
                    unc_gate_saved += sv
                if len(shown) < show:
                    txt = p["Sb"].decode("utf-8", "replace").split("\n")
                    shown.append((path, p["line"], form(p), "strict" if p["strict"] else "wide", sv,
                                  " / ".join(t.strip() for t in txt[:2])[:110], ",".join(p["hazards"]) or "-"))
        for h, a, tv in r["arm_sites"]:
            arm_n += 1
            span = b"".join(r["S"].lines[a.lineno - 1:a.end_lineno]).decode("utf-8", "replace")
            if est_tokens(len(span)) >= MIN_TOK:
                arm_gate_n += 1
                arm_saved_gate += max(0, est_tokens(arm_saving(r["S"], h, a, tv)) - 1)
    toks = est_tokens(chars)
    pct = lambda x: f"{100 * x / max(1, toks):.5f}%"
    print(f"== {label}")
    print(f"files parsed {ok_files} of {n_files}; chars {chars:,} (~{toks:,} est. tokens)")
    print(f"if heads {heads:,}; elif arms {arms:,}; constant HEAD sites (outermost) {sites_n}; "
          f"nested inside another site {nested_n}; files with a site {len(files_with)}")
    print(f"  by tier {dict(by_tier)}; by form {dict(by_form)}; hazards {dict(by_haz)}")
    print(f"  rewrite verified: files whose clean sites re-parse to the same AST {rt_ok}; round-trip FAILURES {rt_fail}")
    print(f"est. tokens saved, no size gate: {saved_all} = {pct(saved_all)} of corpus tokens")
    print(f"sites passing the 100-token gate: {gate_n}; est. tokens saved {saved_gate} = {pct(saved_gate)}"
          + (f"; per site max {max(per)}, median {sorted(per)[len(per) // 2]}, min {min(per)}" if per else ""))
    print(f"NOT dead_code's form (true, or false with an else, or other): sites {unc_n} (saved {unc_saved}); "
          f"passing the gate {unc_gate_n} (saved {unc_gate_saved})")
    print(f"constant `elif` arms under a non-constant head (arithmetic only, never rewritten): {arm_n}; "
          f"passing the 100-token gate {arm_gate_n}; est. tokens saved there {arm_saved_gate}")
    if names:
        print(f"if nodes whose test is a bare name: {nn}; ALLCAPS {caps}; bound exactly once, to a literal at "
              f"module level (the dead_branch 'name bound once' rule): {once}")
    for t in shown:
        print("  gated site {}:{} [{} / {}] saves {} hazards {} | {}".format(t[0], t[1], t[2], t[3], t[4], t[6], t[5]))


# ---- controls: known positives and negatives, exact rewrites, and the round trip ------------------------
def _one(src, n_sites, new=None, hazards=None, tier=None, frm=None, ok=True):
    r = analyze(src)
    assert r is not None, ("parse failed", src)
    assert len(r["sites"]) == n_sites, (n_sites, [(p["line"], form(p)) for p in r["sites"]], src)
    if new is not None:
        assert r["new"].decode("utf-8") == new, (r["new"].decode("utf-8"), new)
    if hazards is not None:
        assert [p["hazards"] for p in r["sites"]] == hazards, ([p["hazards"] for p in r["sites"]], hazards)
    if tier is not None:
        assert ["strict" if p["strict"] else "wide" for p in r["sites"]] == tier, tier
    if frm is not None:
        assert [form(p) for p in r["sites"]] == frm, ([form(p) for p in r["sites"]], frm)
    assert r["ok"] is (ok if n_sites and (hazards is None or not any(hazards)) else r["ok"]), (r["ok"], src)
    return r


def controls():
    # true arm kept and dedented, the rest gone
    _one("def a():\n    if True:\n        x = 1\n        y = 2\n    return x\n", 1,
         "def a():\n    x = 1\n    y = 2\n    return x\n", [[]], ["strict"], ["true"])
    # false with an else: the else body is kept
    _one("def b(p):\n    if False:\n        x = 1\n    else:\n        x = 2\n    return x\n", 1,
         "def b(p):\n    x = 2\n    return x\n", [[]], ["strict"], ["false+else"])
    # false, no else: dead_code's own form (bare False or 0)
    _one("def d(p):\n    if 0:\n        x = 1\n    return p\n", 1, "def d(p):\n    return p\n", [[]], ["strict"],
         ["false, dead_code form"])
    # a suite emptied entirely needs `pass`, also when two removed statements share it
    _one("def d():\n    if 0:\n        x = 1\n", 1, "def d():\n    pass\n")
    _one("def d():\n    if 0:\n        x = 1\n    if False:\n        y = 2\n", 2, "def d():\n    pass\n")
    # an elif arm with a constant test under a live head is counted, not rewritten
    r = _one("def c(p):\n    if p:\n        a = 0\n    elif 0:\n        q = 1\n    elif 1:\n        r = 2\n"
             "    else:\n        s = 3\n    return a\n", 0)
    assert r["heads"] == 1 and r["arms"] == 2 and len(r["arm_sites"]) == 2, (r["heads"], r["arms"])
    # a false head whose else is an elif: the next arm becomes the head
    _one("def f(c):\n    if False:\n        a = 1\n    elif c:\n        b = 2\n    else:\n        d = 3\n"
         "    return c\n", 1, "def f(c):\n    if c:\n        b = 2\n    else:\n        d = 3\n    return c\n")
    # `else:` + `if` is a head, not an elif arm
    r = _one("if x:\n    a = 1\nelse:\n    if True:\n        b = 2\n", 1, "if x:\n    a = 1\nelse:\n    b = 2\n")
    assert r["heads"] == 2 and r["arms"] == 0
    # negatives: names, flags, attributes, calls, a compare that raises, __name__
    r = _one("import sys\nx = 1\nif TYPE_CHECKING:\n    x = 2\nif sys.platform == 'linux':\n    x = 3\n"
             "if __debug__:\n    x = 4\nif flag():\n    x = 5\nif 'a' < 1:\n    x = 6\n"
             "if __name__ == '__main__':\n    x = 7\n", 0)
    assert r["heads"] == 6
    # tiers: a literal or its negation is strict; compare and and/or are wider
    _one("if not True:\n    a = 1\nelse:\n    b = 2\nif 3 > 2 and 'a':\n    c = 1\n", 2, "b = 2\nc = 1\n",
         None, ["strict", "wide"], ["false+else", "true"])
    # hazards: one-liner, multi-line string, a continuation line left of the block
    _one("if True: x = 9\ny = 1\n", 1, "if True: x = 9\ny = 1\n", [["oneliner"]])
    _one("def g():\n    if True:\n        s = '''\n  text\n'''\n        t = 1\n", 1, None, [["multiline_string"]])
    _one("def f():\n    if True:\n        a = (1,\n2)\n", 1, None, [["dedent_unsafe"]])
    # nested: one pass, outermost only; the inner site is reported as nested
    r = _one("if True:\n    if False:\n        a = 1\n    b = 2\n", 1, "if False:\n    a = 1\nb = 2\n")
    assert len(r["nested"]) == 1
    # CRLF, tabs plus non-ASCII, a decorator in the taken arm, a comment left of the block
    _one("if True:\r\n    a = 1\r\nelse:\r\n    b = 2\r\nz = 3\r\n", 1, "a = 1\r\nz = 3\r\n")
    _one("def f():\n\tif 1:\n\t\tq = 'é'  # ü\n\treturn q\n", 1, "def f():\n\tq = 'é'  # ü\n\treturn q\n")
    _one("if True:\n    @dec\n    def f():\n        pass\n", 1, "@dec\ndef f():\n    pass\n")
    _one("def f():\n    if True:\n        a = 1\n# c\n        b = 2\n", 1,
         "def f():\n    a = 1\n# c\n    b = 2\n")
    # while is not an if; a syntax error is not analysed; no site leaves the text unchanged
    _one("while True:\n    break\n", 0, "while True:\n    break\n")
    assert analyze("def (") is None
    # the round-trip check can fail: break the rewrite on purpose and it must say so
    tree = ast.parse("def d():\n    if 0:\n        x = 1\n")
    flat = _Flat({id(tree.body[0].body[0]): []}).run(tree)
    assert ast.dump(flat) == ast.dump(ast.parse("def d():\n    pass\n"))
    assert ast.dump(flat) != ast.dump(ast.parse("def d():\n    return 1\n"))
    # lexical probe controls (used for the git-log lines)
    for pos in ("    if True:", "if 0:", "elif not False:", "if 3 > 2:", "if 'a' == 'a':"):
        assert LEX.search(pos), pos
    for neg in ("if foo:", "if a == 1:", "x = 1 if True else 2", "while True:", "if TYPE_CHECKING:"):
        assert not LEX.search(neg), neg
    print("controls ok: the fixtures find the constant heads and leave names, flags, sys.*, calls, a raising compare "
          "and while alone, the exact line rewrite re-parses to the same AST, and the hazards are flagged")


LIT = r"""(?:True|False|None|\d[\d_.]*|'[^']*'|"[^"]*")"""
LEX = re.compile(r"^\s*(?:el)?if\s+(?:not\s+)?" + LIT + r"(?:\s*(?:==|!=|<=|>=|<|>)\s*" + LIT + r")?\s*:")


def git(repo, *a, raw=False):
    r = subprocess.run(["git", "-C", repo, *a], capture_output=True, check=True)
    return r.stdout if raw else r.stdout.decode("utf-8", "replace")


def blob_corpus(repo, ref_args):
    blobs = {}
    for line in git(repo, "rev-list", "--objects", *ref_args).splitlines():
        parts = line.split(" ", 1)
        if len(parts) == 2 and parts[1].endswith(".py"):
            blobs[parts[0]] = parts[1]
    return [(p, git(repo, "cat-file", "blob", sha, raw=True).decode("utf-8", "replace")) for sha, p in blobs.items()]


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


def main():
    controls()
    if sys.argv[1:] == ["--controls"]:
        return
    repo, ref = sys.argv[1], sys.argv[2]
    paths = [p for p in git(repo, "ls-tree", "-r", "--name-only", ref).splitlines() if p.endswith(".py")]
    srcs1 = [(p, git(repo, "show", f"{ref}:{p}", raw=True).decode("utf-8", "replace")) for p in paths]
    corpus_stats(f"{ref}: {len(paths)} tracked .py files", srcs1, show=20, names=True)
    corpus_stats(f"{ref}: distinct committed .py blobs in history", blob_corpus(repo, [ref]), show=10, names=True)
    corpus_stats("all refs (every branch): distinct committed .py blobs", blob_corpus(repo, ["--all"]))
    log = git(repo, "log", "-p", "--format=", ref, "--", "*.py")
    added = [l[1:] for l in log.splitlines() if l.startswith("+") and not l.startswith("+++")]
    hits = [l for l in added if LEX.search(l)]
    print("== git log -p added .py lines (lexical probe on fragments)")
    print(f"controls ok; added lines {len(added):,}; lines of the form `if|elif <literal>:` {len(hits)}")
    for l in hits[:10]:
        print("   ", l.strip()[:140])
    std = sysconfig.get_paths()["stdlib"]
    corpus_stats(f"CPython {sys.version.split()[0]} stdlib (public code)", tree_corpus(std), show=40)
    pure = sysconfig.get_paths()["purelib"]
    if os.path.isdir(pure):
        corpus_stats("site-packages (public code)", tree_corpus(pure), show=10)


if __name__ == "__main__":
    main()
```

## Appendix B: the mutation check and its result

`python3 -I cf_flatten_mutants.py cf_flatten_ceiling.py <scratch dir>`. It copies the script, breaks one line per
mutant (each anchor must occur exactly once, and the written file must equal the mutant), runs `--controls`, and
requires a non-zero exit. SHA-256 of the driver as run: `6454f5aa8e99164a40a92254916532d7cdd884e6e29fe426b24350054a9c2d89`. Result of the run, through
`heavy-run --remote-only` on FMP-2022-1 under Python 3.9.6 (run record `20261221T013720-43615`, 3 s). A first request
through `heavy-run --local` sat in the line for ten minutes, because a command the runner does not recognise runs
alone, and I stopped it; the unmutated controls also pass here on 3.11.0 and on 3.9.6. The corpus numbers above ran on
3.11.0 on this Mac.

```text
[heavy-run 01:37:25] staged 80 files at 81ab040c06 with 1 local changes in 5s
[heavy-run 01:37:26] running on FMP-2022-1.local
unmutated: exit 0
01 KILLED   a literal is no longer constant | AssertionError: (1, [], 'def a():\n    if True:\n        x = 1\n        y = 2\n    return x\n')
02 KILLED   a bare name counts as constant | AssertionError: (0, [(2, 'true')], 'def c(p):\n    if p:\n        a = 0\n    elif 0:\n        q = 1\n    elif 
03 KILLED   truthiness inverted (the wrong arm is kept) | AssertionError: ('def a():\n    return x\n', 'def a():\n    x = 1\n    y = 2\n    return x\n')
04 KILLED   the false arm is never the taken one | AssertionError: ('def b(p):\n    x = 1\n    return x\n', 'def b(p):\n    x = 2\n    return x\n')
05 KILLED   an elif arm is read as a head | AssertionError: (0, [(4, 'false+else')], 'def c(p):\n    if p:\n        a = 0\n    elif 0:\n        q = 1\n   
06 KILLED   the elif keyword is not renamed | AssertionError: ('def f(c):\n    elif c:\n        b = 2\n    else:\n        d = 3\n    return c\n', 'def f(c):
07 KILLED   no dedent | AssertionError: ('def a():\n        x = 1\n        y = 2\n    return x\n', 'def a():\n    x = 1\n    y = 2\n  
08 KILLED   the multi-line string hazard is dropped | AssertionError: ([[]], [['multiline_string']])
09 KILLED   the one-liner hazard is dropped | AssertionError: ('x = 9\ny = 1\n', 'if True: x = 9\ny = 1\n')
10 KILLED   the unsafe-dedent hazard is dropped | AssertionError: ([[]], [['dedent_unsafe']])
11 KILLED   an emptied suite gets no pass (text) | AssertionError: ('def d():\n', 'def d():\n    pass\n')
12 KILLED   an emptied suite gets no pass (AST side) | AssertionError: (False, 'def d():\n    if 0:\n        x = 1\n')
13 KILLED   nested sites are counted as outermost | AssertionError: (1, [(1, 'true'), (2, 'false, dead_code form')], 'if True:\n    if False:\n        a = 1\n    
14 KILLED   dead_code's form is not recognised | AssertionError: (['false, no else, other'], ['false, dead_code form'])
15 KILLED   a unary sign is not strict | AssertionError: ['strict', 'wide']
15 of 15 mutants killed
[heavy-run 01:37:29] brought back 16 files: cf-scratch/mut_work/mutant_01.py, cf-scratch/mut_work/mutant_02.py, cf-scratch/mut_work/mutant_03.py, cf-scratch/mut_work/mutant_04.py, cf-scratch/mut_work/mutant_05.py, cf-scratch/mut_work/mutant_06.py, cf-scratch/mut_work/mutant_07.py, cf-scratch/mut_work/mutant_08.py ...
[heavy-run 01:37:31] exit 0. fmp-2022-1 lowest free 69%, peak pressure 1, peak swap 0.0 GB. Staged 5s, ran 3s, finished 3s. Record: /Volumes/Harness-Cache/harness/heavy-run/runs/20261221T013720-43615
```

```python
"""Mutation check for cf_flatten_ceiling.py: break the line each control reads, run the controls, and require
the run to fail. The unmutated script must pass first. Stdlib only.
    python3 -I cf_flatten_mutants.py <path to cf_flatten_ceiling.py> <scratch dir>
"""
import os
import subprocess
import sys

SCRIPT, WORK = sys.argv[1], sys.argv[2]
SRC = open(SCRIPT, encoding="utf-8").read()

MUTANTS = [
    ("a literal is no longer constant", "        return n.value\n    if isinstance(n, ast.UnaryOp):",
     "        return _NO\n    if isinstance(n, ast.UnaryOp):"),
    ("a bare name counts as constant", "    if depth > 8:\n        return _NO\n",
     "    if isinstance(n, ast.Name):\n        return True\n    if depth > 8:\n        return _NO\n"),
    ("truthiness inverted (the wrong arm is kept)", "        tv = bool(v)\n", "        tv = not bool(v)\n"),
    ("the false arm is never the taken one", "T = N.body if tv else N.orelse", "T = N.body if tv else N.body"),
    ("an elif arm is read as a head", 'return ln[node.col_offset:node.col_offset + 4] == b"elif"', "return False"),
    ("the elif keyword is not renamed", 'region[0] = region[0].replace(b"elif", b"if", 1)', "region[0] = region[0]"),
    ("no dedent", "cut = max(delta, 0)", "cut = 0"),
    ("the multi-line string hazard is dropped", "elif any(k in ml for k in range(a, z + 1)):", "elif False:"),
    ("the one-liner hazard is dropped", 'hazards.append("oneliner")  # the taken', "pass  # the taken"),
    ("the unsafe-dedent hazard is dropped", 'hazards.append("dedent_unsafe")', "pass"),
    ("an emptied suite gets no pass (text)",
     'if not isinstance(ps[0]["parent"], ast.Module) and len(ps) == len(ps[0]["lst"]):', "if False:"),
    ("an emptied suite gets no pass (AST side)", "new = [ast.Pass()]", "new = []"),
    ("nested sites are counted as outermost",
     '(nested if any(o["a"] <= p["a"] and p["z"] <= o["z"] for o in sites) else sites).append(p)',
     "sites.append(p)"),
    ("dead_code's form is not recognised",
     "(N.test.value is False or (type(N.test.value) is int and N.test.value == 0))", "(N.test.value is False)"),
    ("a unary sign is not strict", "(isinstance(n, ast.UnaryOp) and is_strict(n.operand))", "False"),
]


def run(path):
    p = subprocess.run([sys.executable, "-I", path, "--controls"], capture_output=True, text=True, timeout=120)
    last = (p.stderr.strip().splitlines() or [""])[-1][:110]
    return p.returncode, last


os.makedirs(WORK, exist_ok=True)
base = os.path.join(WORK, "unmutated.py")
open(base, "w", encoding="utf-8").write(SRC)
rc, msg = run(base)
assert rc == 0, ("the unmutated script must pass its controls", rc, msg)
print(f"unmutated: exit {rc}")
killed = 0
for i, (name, old, new) in enumerate(MUTANTS, 1):
    assert SRC.count(old) == 1, ("anchor must occur exactly once", name, SRC.count(old))
    mut = SRC.replace(old, new)
    assert mut != SRC, name
    path = os.path.join(WORK, f"mutant_{i:02d}.py")
    open(path, "w", encoding="utf-8").write(mut)
    assert open(path, encoding="utf-8").read() == mut, ("the mutant file is not the mutant", name)
    rc, msg = run(path)
    status = "KILLED" if rc != 0 else "SURVIVED"
    killed += rc != 0
    print(f"{i:02d} {status:8} {name} | {msg}")
print(f"{killed} of {len(MUTANTS)} mutants killed")
sys.exit(0 if killed == len(MUTANTS) else 1)
```

## Appendix C: raw output of the corpus run

`heavy-run --local`, one run, 2026-12-21 01:25 PT. The runner's first and last lines are its own.

```text
[heavy-run 01:25:26] running here because: constant-if ceiling: parse git blobs and stdlib, read-only. free 76%, pressure 1, swap 0.4 GB, load 12.9
controls ok: the fixtures find the constant heads and leave names, flags, sys.*, calls, a raising compare and while alone, the exact line rewrite re-parses to the same AST, and the hazards are flagged
== origin/dev: 111 tracked .py files
files parsed 111 of 111; chars 2,099,717 (~599,920 est. tokens)
if heads 1,390; elif arms 67; constant HEAD sites (outermost) 0; nested inside another site 0; files with a site 0
  by tier {}; by form {}; hazards {}
  rewrite verified: files whose clean sites re-parse to the same AST 0; round-trip FAILURES 0
est. tokens saved, no size gate: 0 = 0.00000% of corpus tokens
sites passing the 100-token gate: 0; est. tokens saved 0 = 0.00000%
NOT dead_code's form (true, or false with an else, or other): sites 0 (saved 0); passing the gate 0 (saved 0)
constant `elif` arms under a non-constant head (arithmetic only, never rewritten): 0; passing the 100-token gate 0; est. tokens saved there 0
if nodes whose test is a bare name: 101; ALLCAPS 3; bound exactly once, to a literal at module level (the dead_branch 'name bound once' rule): 0
== origin/dev: distinct committed .py blobs in history
files parsed 319 of 319; chars 10,478,546 (~2,993,871 est. tokens)
if heads 8,371; elif arms 368; constant HEAD sites (outermost) 0; nested inside another site 0; files with a site 0
  by tier {}; by form {}; hazards {}
  rewrite verified: files whose clean sites re-parse to the same AST 0; round-trip FAILURES 0
est. tokens saved, no size gate: 0 = 0.00000% of corpus tokens
sites passing the 100-token gate: 0; est. tokens saved 0 = 0.00000%
NOT dead_code's form (true, or false with an else, or other): sites 0 (saved 0); passing the gate 0 (saved 0)
constant `elif` arms under a non-constant head (arithmetic only, never rewritten): 0; passing the 100-token gate 0; est. tokens saved there 0
if nodes whose test is a bare name: 855; ALLCAPS 47; bound exactly once, to a literal at module level (the dead_branch 'name bound once' rule): 0
== all refs (every branch): distinct committed .py blobs
files parsed 607 of 607; chars 16,108,895 (~4,602,542 est. tokens)
if heads 13,980; elif arms 737; constant HEAD sites (outermost) 0; nested inside another site 0; files with a site 0
  by tier {}; by form {}; hazards {}
  rewrite verified: files whose clean sites re-parse to the same AST 0; round-trip FAILURES 0
est. tokens saved, no size gate: 0 = 0.00000% of corpus tokens
sites passing the 100-token gate: 0; est. tokens saved 0 = 0.00000%
NOT dead_code's form (true, or false with an else, or other): sites 0 (saved 0); passing the gate 0 (saved 0)
constant `elif` arms under a non-constant head (arithmetic only, never rewritten): 0; passing the 100-token gate 0; est. tokens saved there 0
== git log -p added .py lines (lexical probe on fragments)
controls ok; added lines 47,123; lines of the form `if|elif <literal>:` 0
== CPython 3.11.0 stdlib (public code)
files parsed 2443 of 2450; chars 39,591,326 (~11,311,808 est. tokens)
if heads 38,818; elif arms 3,659; constant HEAD sites (outermost) 85; nested inside another site 0; files with a site 16
  by tier {'strict': 51, 'wide': 34}; by form {'false, dead_code form': 13, 'true': 39, 'false+else': 6, 'false, no else, other': 27}; hazards {'oneliner': 29}
  rewrite verified: files whose clean sites re-parse to the same AST 15; round-trip FAILURES 0
est. tokens saved, no size gate: 1478 = 0.01307% of corpus tokens
sites passing the 100-token gate: 1; est. tokens saved 495 = 0.00438%; per site max 495, median 495, min 495
NOT dead_code's form (true, or false with an else, or other): sites 72 (saved 764); passing the gate 0 (saved 0)
constant `elif` arms under a non-constant head (arithmetic only, never rewritten): 0; passing the 100-token gate 0; est. tokens saved there 0
  gated site test/test_unicode.py:583 [false, dead_code form / strict] saves 495 hazards - | if 0: / # Move these tests to a Unicode collation module test...
== site-packages (public code)
files parsed 709 of 709; chars 8,911,653 (~2,546,187 est. tokens)
if heads 11,611; elif arms 1,087; constant HEAD sites (outermost) 0; nested inside another site 0; files with a site 0
  by tier {}; by form {}; hazards {}
  rewrite verified: files whose clean sites re-parse to the same AST 0; round-trip FAILURES 0
est. tokens saved, no size gate: 0 = 0.00000% of corpus tokens
sites passing the 100-token gate: 0; est. tokens saved 0 = 0.00000%
NOT dead_code's form (true, or false with an else, or other): sites 0 (saved 0); passing the gate 0 (saved 0)
constant `elif` arms under a non-constant head (arithmetic only, never rewritten): 0; passing the 100-token gate 0; est. tokens saved there 0
[heavy-run 01:25:54] exit 0. Lowest free 76%, peak pressure 1, peak swap 0.4 GB, peak memory 211.2 MB on local-1
```

## Appendix D: every stdlib site (the evidence for section 3)

Same script, listing each outermost constant head in the CPython 3.11.0 stdlib (`list_sites.py`, which loads the
script above by path and prints `analyze()`'s sites). Columns: file and line, form, tier, estimated tokens in the
whole construct, estimated tokens saved, hazards, the header line.

```text
[heavy-run 01:26:19] waiting for room here: free 78%, pressure 1, swap 0.4 GB, load 14.1: another heavy run holds the slot here (bash verify4.sh is going here and runs alone) or going to the 2 ahead in line, or the limits have not held long enough
[heavy-run 01:27:13] running here because: list constant-if sites in the stdlib, read-only. free 78%, pressure 1, swap 0.4 GB, load 12.8
85 sites in 16 files
   22 test/test_grammar.py
   21 lib2to3/tests/data/py3_test_grammar.py
   18 test/test_types.py
    8 test/test_sys_settrace.py
    4 test/test_traceback.py
    2 test/test_compile.py
    1 test/test_unicode.py
    1 test/test_buffer.py
    1 test/inspect_fodder2.py
    1 test/test_scope.py
    1 test/test_contextlib_async.py
    1 test/test_peepholer.py
    1 test/test_urllib2net.py
    1 test/test_signal.py
    1 test/test_asyncgen.py
    1 test/dtracedata/call_stack.py
--- every site: file:line | form | tier | est tokens in construct | saved | hazards | first line
lib2to3/tests/data/py3_test_grammar.py:551 | true | strict | span 6 | saves 2 | oneliner | if 1: pass
lib2to3/tests/data/py3_test_grammar.py:552 | true | strict | span 11 | saves 7 | oneliner | if 1: pass
lib2to3/tests/data/py3_test_grammar.py:554 | false+else | strict | span 12 | saves 6 | - | if 0: pass
lib2to3/tests/data/py3_test_grammar.py:556 | false+else | strict | span 29 | saves 6 | - | if 0: pass
lib2to3/tests/data/py3_test_grammar.py:629 | true | strict | span 6 | saves 2 | oneliner | if 1: pass
lib2to3/tests/data/py3_test_grammar.py:630 | true | strict | span 9 | saves 5 | - | if 1:
lib2to3/tests/data/py3_test_grammar.py:632 | true | strict | span 35 | saves 20 | - | if 1:
lib2to3/tests/data/py3_test_grammar.py:646 | false, no else, other | strict | span 7 | saves 6 | - | if not 1: pass
lib2to3/tests/data/py3_test_grammar.py:647 | true | wide | span 8 | saves 4 | oneliner | if 1 and 1: pass
lib2to3/tests/data/py3_test_grammar.py:648 | true | wide | span 7 | saves 3 | oneliner | if 1 or 1: pass
lib2to3/tests/data/py3_test_grammar.py:649 | false, no else, other | strict | span 9 | saves 8 | - | if not not not 1: pass
lib2to3/tests/data/py3_test_grammar.py:650 | false, no else, other | wide | span 11 | saves 10 | - | if not 1 and 1 and 1: pass
lib2to3/tests/data/py3_test_grammar.py:651 | true | wide | span 17 | saves 13 | oneliner | if 1 and 1 or 1 and 1 and 1 or not 1 and 1: pass
lib2to3/tests/data/py3_test_grammar.py:656 | true | strict | span 6 | saves 2 | oneliner | if 1: pass
lib2to3/tests/data/py3_test_grammar.py:658 | true | wide | span 7 | saves 3 | oneliner | if 1 == 1: pass
lib2to3/tests/data/py3_test_grammar.py:659 | false, no else, other | wide | span 7 | saves 6 | - | if 1 != 1: pass
lib2to3/tests/data/py3_test_grammar.py:660 | false, no else, other | wide | span 7 | saves 6 | - | if 1 < 1: pass
lib2to3/tests/data/py3_test_grammar.py:661 | false, no else, other | wide | span 7 | saves 6 | - | if 1 > 1: pass
lib2to3/tests/data/py3_test_grammar.py:662 | true | wide | span 7 | saves 3 | oneliner | if 1 <= 1: pass
lib2to3/tests/data/py3_test_grammar.py:663 | true | wide | span 7 | saves 3 | oneliner | if 1 >= 1: pass
lib2to3/tests/data/py3_test_grammar.py:668 | false, no else, other | wide | span 22 | saves 21 | - | if 1 < 1 > 1 == 1 >= 1 <= 1 != 1 in 1 not in 1 is 1 is not 1: pass
test/dtracedata/call_stack.py:19 | false, dead_code form | strict | span 9 | saves 8 | - | if False:
test/inspect_fodder2.py:237 | true | strict | span 52 | saves 33 | - | if True:
test/test_asyncgen.py:501 | false, dead_code form | strict | span 26 | saves 25 | - | if False:
test/test_buffer.py:1942 | false, dead_code form | strict | span 36 | saves 35 | - | if 0: # http://projects.scipy.org/numpy/ticket/1910
test/test_compile.py:754 | false, dead_code form | strict | span 13 | saves 8 | - | if 0:
test/test_compile.py:762 | true | strict | span 26 | saves 19 | - | if 1:
test/test_contextlib_async.py:155 | false, dead_code form | strict | span 13 | saves 8 | - | if False:
test/test_grammar.py:1298 | true | strict | span 6 | saves 2 | oneliner | if 1: pass
test/test_grammar.py:1299 | true | strict | span 11 | saves 7 | oneliner | if 1: pass
test/test_grammar.py:1301 | false+else | strict | span 12 | saves 6 | - | if 0: pass
test/test_grammar.py:1303 | false+else | strict | span 29 | saves 6 | - | if 0: pass
test/test_grammar.py:1408 | true | strict | span 6 | saves 2 | oneliner | if 1: pass
test/test_grammar.py:1409 | true | strict | span 9 | saves 5 | - | if 1:
test/test_grammar.py:1411 | true | strict | span 35 | saves 20 | - | if 1:
test/test_grammar.py:1425 | false, no else, other | strict | span 7 | saves 6 | - | if not 1: pass
test/test_grammar.py:1426 | true | wide | span 8 | saves 4 | oneliner | if 1 and 1: pass
test/test_grammar.py:1427 | true | wide | span 7 | saves 3 | oneliner | if 1 or 1: pass
test/test_grammar.py:1428 | false, no else, other | strict | span 9 | saves 8 | - | if not not not 1: pass
test/test_grammar.py:1429 | false, no else, other | wide | span 11 | saves 10 | - | if not 1 and 1 and 1: pass
test/test_grammar.py:1430 | true | wide | span 17 | saves 13 | oneliner | if 1 and 1 or 1 and 1 and 1 or not 1 and 1: pass
test/test_grammar.py:1435 | true | strict | span 6 | saves 2 | oneliner | if 1: pass
test/test_grammar.py:1437 | true | wide | span 7 | saves 3 | oneliner | if 1 == 1: pass
test/test_grammar.py:1438 | false, no else, other | wide | span 7 | saves 6 | - | if 1 != 1: pass
test/test_grammar.py:1439 | false, no else, other | wide | span 7 | saves 6 | - | if 1 < 1: pass
test/test_grammar.py:1440 | false, no else, other | wide | span 7 | saves 6 | - | if 1 > 1: pass
test/test_grammar.py:1441 | true | wide | span 7 | saves 3 | oneliner | if 1 <= 1: pass
test/test_grammar.py:1442 | true | wide | span 7 | saves 3 | oneliner | if 1 >= 1: pass
test/test_grammar.py:1447 | false, no else, other | wide | span 22 | saves 21 | - | if 1 < 1 > 1 == 1 >= 1 <= 1 != 1 in 1 not in x is x is not x: pass
test/test_grammar.py:1922 | true | strict | span 15 | saves 6 | - | if 1:
test/test_peepholer.py:485 | true | wide | span 16 | saves 9 | - | if True or False:
test/test_scope.py:799 | false, dead_code form | strict | span 16 | saves 15 | - | if 0:
test/test_signal.py:797 | false, dead_code form | strict | span 39 | saves 38 | - | if 0:
test/test_sys_settrace.py:78 | false, dead_code form | strict | span 7 | saves 6 | - | if 0:
test/test_sys_settrace.py:92 | true | strict | span 14 | saves 11 | - | if 1:
test/test_sys_settrace.py:433 | true | strict | span 16 | saves 10 | oneliner | if True: x=False
test/test_sys_settrace.py:702 | false+else | strict | span 27 | saves 21 | - | if False:
test/test_sys_settrace.py:1051 | false, dead_code form | strict | span 15 | saves 8 | - | if False:
test/test_sys_settrace.py:1071 | false, dead_code form | strict | span 15 | saves 8 | - | if False:
test/test_sys_settrace.py:1086 | true | wide | span 29 | saves 22 | - | if 3 < 9:
test/test_sys_settrace.py:1321 | false+else | strict | span 27 | saves 21 | - | if False:
test/test_traceback.py:393 | true | strict | span 17 | saves 2 | oneliner | if True: raise ValueError("basic caret tests")
test/test_traceback.py:411 | true | strict | span 16 | saves 3 | oneliner | if True: raise ValueError("Ĥellö Wörld")
test/test_traceback.py:446 | true | strict | span 28 | saves 2 | oneliner | if True: raise ValueError(
test/test_traceback.py:637 | true | strict | span 23 | saves 2 | oneliner | if True: raise ExceptionGroup("eg", [ValueError(1), TypeError(2)])
test/test_types.py:33 | false, no else, other | strict | span 18 | saves 17 | - | if None: self.fail('None is true instead of false')
test/test_types.py:34 | false, dead_code form | strict | span 16 | saves 15 | - | if 0: self.fail('0 is true instead of false')
test/test_types.py:35 | false, no else, other | strict | span 17 | saves 16 | - | if 0.0: self.fail('0.0 is true instead of false')
test/test_types.py:36 | false, no else, other | strict | span 17 | saves 16 | - | if '': self.fail('\'\' is true instead of false')
test/test_types.py:37 | false, no else, other | strict | span 17 | saves 16 | - | if not 1: self.fail('1 is false instead of true')
test/test_types.py:38 | false, no else, other | strict | span 18 | saves 17 | - | if not 1.0: self.fail('1.0 is false instead of true')
test/test_types.py:39 | false, no else, other | strict | span 19 | saves 18 | - | if not 'x': self.fail('\'x\' is false instead of true')
test/test_types.py:50 | false, no else, other | wide | span 19 | saves 18 | - | if 0 or 0: self.fail('0 or 0 is true instead of false')
test/test_types.py:51 | true | wide | span 25 | saves 21 | oneliner | if 1 and 1: pass
test/test_types.py:53 | false, no else, other | strict | span 18 | saves 17 | - | if not 1: self.fail('not 1 is true instead of false')
test/test_types.py:56 | true | wide | span 28 | saves 24 | oneliner | if 0 < 1 <= 1 == 1 >= 1 > 0 != 1: pass
test/test_types.py:58 | true | wide | span 33 | saves 29 | oneliner | if 0.0 < 1.0 <= 1.0 == 1.0 >= 1.0 > 0.0 != 1.0: pass
test/test_types.py:60 | true | wide | span 33 | saves 29 | oneliner | if '' < 'a' <= 'a' == 'a' < 'abc' < 'abd' < 'b': pass
test/test_types.py:96 | false, no else, other | wide | span 29 | saves 28 | - | if 0 != 0.0 or 1 != 1.0 or -1 != -1.0:
test/test_types.py:141 | false, no else, other | wide | span 13 | saves 12 | - | if not 12 < 24: self.fail('int op')
test/test_types.py:142 | false, no else, other | wide | span 14 | saves 13 | - | if not -24 < -12: self.fail('int op')
test/test_types.py:194 | false, no else, other | wide | span 15 | saves 14 | - | if not 12.0 < 24.0: self.fail('float op')
test/test_types.py:195 | false, no else, other | wide | span 15 | saves 14 | - | if not -24.0 < -12.0: self.fail('float op')
test/test_unicode.py:583 | false, dead_code form | strict | span 496 | saves 495 | - | if 0:
test/test_urllib2net.py:128 | false, dead_code form | strict | span 49 | saves 45 | - | if 0:  # for debugging
[heavy-run 01:27:20] exit 0. Lowest free 78%, peak pressure 1, peak swap 0.4 GB, peak memory 196.5 MB on local
```
