# list_expand: boundary doc and measured ceiling (no code)

Written 2026-12-21 on `origin/dev`. Every measurement is pinned to `eb97867`, the commit this branch was brought onto.
Spec: `2026-12-21-list-expand-set-spec.md` section 1. Survey: `2026-12-21-list-expand-set-survey.md` sections 2, 4 and 8.
**observed** means I read or ran it in this session; **inferred** means I did not check it. A grep that matched nothing
is written "my grep did not match", never "there is no X".

## Result

No `list_expand.py` is built. Spec section 1 is not a duplicate the way `ternary_flat` is: no analyzer, on `origin/dev`
or on a sibling branch, expands a list comprehension (section 1). It ends here on the number. In this repo's Python, expanding
a small constant list comprehension saves **0 estimated tokens**: of 31 candidate sites, 6 can be evaluated from literals
and all 6 get longer (+16 to +103 estimated tokens each), and splicing the elements in without evaluating makes the text
2.8 times longer (1,963 to 5,425 characters, 0 sites shorter). The deliverable is this doc, a board row and `LANE DONE`.
Nothing is wired, no `Feature` row or `LAYERS` name is added, no test file is written (there is no code to test) and no
PR is opened (it would show only this doc).

## 1. Boundary (observed)

| Spec 1 item | Closest earlier thing | Verdict |
|---|---|---|
| 1.2 find a `ListComp` over a constant of 6 or fewer, emit a list literal | `loop_unroll` (fragment spec 1.2) unrolls `for` statements. Its module on `wt/loop-unroll` (tip `ca3442b`, unmerged, 611 lines) walks `ast.For` and names `ListComp`, `SetComp`, `DictComp` and `GeneratorExp` at lines 56 and 57 as nodes that BLOCK an unroll. It never expands one | a different node; not covered |
| evaluate the element expression | `partial_eval` (layers-c 1.2; module on `wt/layer-partial-eval`, unmerged) folds maximal pure integer-literal expressions in fenced code. In it `BinOp` matched 2 (control) and `ListComp`, `GeneratorExp` and `comprehension` matched 0 | it could fold an element expression only after something expanded the comprehension, and nothing does |
| the dict form | `dict_expand` (dict-expand set spec 1) is the twin of this lane. No `dict_expand.py` exists in any worktree (a `find` over both worktree roots: 0 files; controls `partial_eval.py` 1, `loop_unroll.py` 1) | spec only; if either is built they share one analyzer |
| 1.3 skip marked content | `x-cheaper-literal`, which `dead_code` proposes and reads | I add no second reader |
| "the original remains in the local cache" | the gateway has no wire form to serve it (survey section 4) | their redefinition stands; moot here |

- **No module on `origin/dev`.** My `git grep` for `ListComp` over `cli/assets/gateway` did not match. A grep for
  `ast.parse` over the same path matched `app/set_norm.py`, `tests/test_set_norm.py` and `tests/test_prefetch.py`
  (positive control for the path and the quoting). `set_norm.py` is the one landed module that parses Python by `ast`;
  I did not read it, and a later list-comprehension case would reuse its exact-span approach, never `ast.unparse`.
- **The sibling branches move.** `wt/loop-unroll` was 0 commits ahead when I first looked and 10 ahead later; read
  again before relying on any line above. I read these files and copied nothing from them.

The survey's rule, "the earlier spec owns the mechanism", gives this lane nothing to fold into, so the reason to stop
is the ceiling in section 2, not the boundary.

## 2. Ceiling (observed; method and script in the appendix)

The question is how many tokens could list expansion remove at best. Stdlib `ast` only, Python only, no transcripts. A
site counts when the comprehension has one generator, no `async`, and iterates a display, a string or a `range()` of 6
or fewer literals (sets are excluded: their order is not source order). "Evaluable" means a restricted evaluator can
compute every element from literals and the loop variable alone (operators, f-strings, dict and tuple displays; tier 2
adds `str`, `int`, `abs`, `len` and a few string methods, and found the same sites). "Shorter" means
`layer_kit.est_tokens` of the emitted literal is below that of the original text. Tokens are `int(chars / 3.5) + 1`.

| Corpus | List comps | Small constant | Evaluable | Shorter | Est. tokens saved |
|---|---|---|---|---|---|
| 177 tracked `.py` at `eb97867` (2,956,809 chars; about 844,800 est. tokens) | 524 | 31 (30 under `tests/`) | 6 | **0** | **0** |
| 429 distinct `.py` blobs in history (11,883,539 chars) | 1,375 | 66 (64 under `tests/`) | 6 | 0 | 0 |
| 65,635 added `.py` lines in `git log -p` (55 of 66 matching lines parse alone) | 61 | 23 | 3 | 0 | 0 |
| CPython 3.11 stdlib, test directories excluded (734 files, 12.1 MB) | 471 | 4 | 0 | 0 | 0 |
| the same with test directories (1,734 of 1,741 files parse, 30.7 MB) | 1,592 | 128 | 12 | 6 | 15 (0.0002%) |

- **Ceiling by construction.** All list comprehensions together are 29,484 characters, 0.997% of this repo's Python.
  The 31 small constant ones are 1,963 characters, 0.066%: deleting every one outright would save about 560 estimated
  tokens in a corpus of about 844,800. A comprehension over 6 or fewer items is also short, so a site saves at most a
  handful of tokens. The history row counts a site once per file version, so it overstates distinct sites.
- **Evaluating does not help; it grows the text.** The 6 evaluable sites are a canary fixture
  (`test_field_prune.py:480`, 104 to 462 characters, +103 estimated tokens) and five dict repeaters in
  `test_learning_report.py` (for example `[{"sim_next": 0.0} for _ in range(6)]`, 37 to 114 characters, +22; the others +16,
  +31, +66, +16). I read all six: each writes a display once and the expansion writes it N times. Two more sites iterate
  a named constant (`test_learning_report.py:150` and `:161`, which needs `const_prop`): +14 each.
- **Not evaluating is worse.** The other 25 sites call functions (`ev(i, ts=NOW - DAY + i * 1000)`, `row()`,
  `route(IMPLEMENT, ...)`). Splicing each element into the expression gives 1,963 to 5,425 characters (2.8 times) and
  0 sites shorter. It would also repeat calls, which is wrong for any call with a side effect.
- **Where a saving exists it is tiny.** The only sites with one are in CPython's own language tests: `[i for i in [1, 2, 3]]`
  becomes `[1, 2, 3]` (-4), `[i for i in range(5)]` (-2), `[2 < x for x in [-1, 3, 0]]` (-2). Six sites, 15 estimated tokens in a
  corpus of about 8.77 million, at most 4 per site. No site in this repo has that shape.
- **Controls.** A 9-case fixture (a 7-element iterable is left alone, a call is not evaluable, a set and two generators
  are classed apart) and an accounting control (a known-shorter site must print as shorter) both pass in the script before
  any corpus runs. Five mutations of the script (the second appendix block) each turned a control red: the threshold 6 to 7, sets not classed apart, a loop variable evaluating to 0, a false filter comparison passing, and the shorter gate raised to 6 tokens. I read the printed listing of every site in the first row (31 of 31) and the six evaluable ones in full.

## 3. Survey section 4 checks for `list_expand`

- **Python only, by `ast`.** 177 of 177 tracked files and 429 of 429 historical blobs parse; 1,734 of 1,741 stdlib files
  do (the other 7 are probably deliberate grammar fixtures, inferred). Anything that is not Python is a no-op. Set and dict
  comprehensions and generator expressions are not list comprehensions (the spec names lists), and no site iterates a set
  display.
- **Exact-match edit hazard (inferred, not run).** A harness edits by exact string match on text the model copied from a
  `tool_result`. An expanded literal is not in the file, so an `old_string` copied from it fails to match. At 2 to 4 tokens
  a site, one failed edit costs more than every saving in the corpus. A block the model may quote or edit must stay off, and
  the `tool_result` of a Read of a Python file is exactly that block.
- **Semantics.** Expanding repeats the element expression. A call repeats its side effects, and `:=` inside a comprehension
  binds in the enclosing scope (CPython's `test_named_expressions.py` has such sites). Any expander must skip an element
  that holds a call, `:=`, `await`, `yield` or a name other than the loop variable, which is what the evaluator here does.
- **Prefix stability.** A pure function of the block text does not move the cached prefix after its first write. Moot at
  zero saving.
- **Estimator.** `est_tokens` is `chars / 3.5`, "deliberately high". A literal of digits, commas and brackets probably
  tokenizes denser than prose, so the estimator flatters the literal and the real result is no better than the one above
  (inferred; there is no tokenizer in the tree).

## 4. Recommendation (not applied)

Close the lane. If the owner wants the node anyway, it is one more case inside whichever analyzer lands first (the same
answer as `ternary_flat`'s `IfExp`): a pure-literal element only, a floor of about 4 estimated tokens saved per site,
and off for any block the model may edit. At the measured ceiling that is not recommended. `dict_expand` is the same
question for dicts; I did not measure it.

## 5. Not verified

- **Other people's code.** This is one repo of tested Python, and 30 of its 31 sites are in `tests/`. The stdlib is a proxy
  and is mostly a language implementation with its tests. The spec's premise that small constant comprehensions are common
  is not shown here, and not refuted for other code.
- **Live traffic, real tokens and dollars.** No shadow numbers: nothing is wired. I read no session transcript. Tokens are
  the 3.5-characters-per-token estimate.
- **Sibling branches.** `loop_unroll` and `partial_eval` are unmerged and moving; the lines quoted in section 1 are as read
  at `ca3442b` and the `layer-partial-eval` worktree on 2026-12-21.
- **The `git log -p` row** sees only statements that fit on one line (55 of 66 matching lines parse alone).

## 6. Lock-step

Issue-reporter, backlog-groomer and sprint-planner ran as the survey and step zero. Dev-implementer, reviewer, qa-runner,
reviewer-qa, uat-releaser and auditor are **N/A**: there is no code to build, test, review or audit beyond this doc and
the measurement script in the appendix, which carries its own controls. Sprint-reporter is the board row (a deviation row
records the same).

## Appendix: the measurement script

Stdlib only. Run as `python3 -I list_ceiling.py <repo> <ref> [--show] [--stdlib] [--shorter]`; it reads git objects of
this repo and, with `--stdlib`, the CPython standard library on the machine. It prints the table above. The run in this doc
was `python3 -I list_ceiling.py <repo> eb978672b3397356f906ddde2c0d7170e4564524 --stdlib --shorter`.

```python
"""Ceiling for list-comprehension expansion: how many list comprehensions iterate a small
constant iterable (6 elements or fewer), how many have an element expression that can be
evaluated from literals alone, and how many estimated tokens the expansion would save.

Reads only git objects of this repo, and (as a control, "other people's code") the CPython
standard library on this machine. No transcripts. Usage:
    python3 -I list_ceiling.py <repo> <ref> [--show] [--stdlib]
Stdlib only. The estimator is layer_kit.est_tokens: int(chars / 3.5) + 1.
"""
import ast
import re
import subprocess
import sys
import sysconfig
from collections import Counter
from pathlib import Path

REPO, REF = sys.argv[1], sys.argv[2]
SHOW = "--show" in sys.argv
STDLIB = "--stdlib" in sys.argv
THRESH = 6


def est(chars):
    return int(max(0, chars) / 3.5) + 1


def git(*a, raw=False):
    r = subprocess.run(["git", "-C", REPO, *a], capture_output=True, check=True)
    return r.stdout if raw else r.stdout.decode("utf-8", "replace")


# ------------------------------------------------------------------ constant iterables
def small_const_iter(it):
    """-> (kind, values) when `it` is a compile-time constant iterable of <= THRESH elements
    whose members are literals; (kind, None) when it is a small display of non-literals;
    (None, None) otherwise. Sets are excluded: their iteration order is not source order."""
    if isinstance(it, (ast.List, ast.Tuple)):
        if len(it.elts) > THRESH or any(isinstance(e, ast.Starred) for e in it.elts):
            return None, None
        try:
            return "display", [ast.literal_eval(e) for e in it.elts]
        except Exception:
            return "display_nonlit", None
    if isinstance(it, ast.Constant) and isinstance(it.value, str) and len(it.value) <= THRESH:
        return "str", list(it.value)
    if (isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "range"
            and 1 <= len(it.args) <= 3 and not it.keywords):
        try:
            args = [ast.literal_eval(a) for a in it.args]
            if all(type(a) is int for a in args) and args[-1:] != [0]:
                r = range(*args)
                if len(r) <= THRESH:
                    return "range", list(r)
        except Exception:
            pass
    if isinstance(it, ast.Set):
        return "set", None
    return None, None


# ------------------------------------------------------------------ restricted evaluator
class NoEval(Exception):
    pass


BIN = {
    ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b, ast.FloorDiv: lambda a, b: a // b, ast.Mod: lambda a, b: a % b,
}
UN = {ast.USub: lambda a: -a, ast.UAdd: lambda a: +a, ast.Not: lambda a: not a, ast.Invert: lambda a: ~a}
CMP = {
    ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b, ast.Lt: lambda a, b: a < b,
    ast.LtE: lambda a, b: a <= b, ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b,
}
PURE_CALLS = {"str": str, "int": int, "float": float, "len": len, "abs": abs, "bool": bool, "repr": repr}
STR_METHODS = {"upper", "lower", "strip", "title", "capitalize", "lstrip", "rstrip"}


def ev(n, env, tier):
    """Evaluate `n` from literals and the loop variable only. tier 1: operators on literals.
    tier 2: plus a few pure builtins and str methods. Anything else raises NoEval."""
    if isinstance(n, ast.Constant):
        return n.value
    if isinstance(n, ast.Name):
        if n.id in env:
            return env[n.id]
        raise NoEval(n.id)
    if isinstance(n, ast.UnaryOp) and type(n.op) in UN:
        return UN[type(n.op)](ev(n.operand, env, tier))
    if isinstance(n, ast.BinOp):
        a, b = ev(n.left, env, tier), ev(n.right, env, tier)
        if isinstance(n.op, ast.Pow):
            if not (isinstance(a, (int, float)) and isinstance(b, int) and abs(b) <= 16 and abs(a) <= 1e6):
                raise NoEval("pow")
            return a ** b
        if isinstance(n.op, ast.Mult) and (isinstance(a, (str, bytes, list, tuple)) or isinstance(b, (str, bytes, list, tuple))):
            seq, k = (a, b) if isinstance(b, int) else (b, a)
            if not isinstance(k, int) or len(seq) * max(k, 0) > 200:
                raise NoEval("mult")
            return a * b
        if isinstance(n.op, ast.Mod) and isinstance(a, str):
            raise NoEval("percent-format")
        if type(n.op) in BIN:
            return BIN[type(n.op)](a, b)
        raise NoEval("binop")
    if isinstance(n, ast.BoolOp):
        vals = [ev(v, env, tier) for v in n.values]
        return all(vals) if isinstance(n.op, ast.And) else any(vals)
    if isinstance(n, ast.Compare):
        left = ev(n.left, env, tier)
        for op, c in zip(n.ops, n.comparators):
            right = ev(c, env, tier)
            if type(op) not in CMP:
                raise NoEval("cmp")
            if not CMP[type(op)](left, right):
                return False
            left = right
        return True
    if isinstance(n, ast.IfExp):
        return ev(n.body, env, tier) if ev(n.test, env, tier) else ev(n.orelse, env, tier)
    if isinstance(n, (ast.Tuple, ast.List)):
        vals = [ev(e, env, tier) for e in n.elts]
        return tuple(vals) if isinstance(n, ast.Tuple) else vals
    if isinstance(n, ast.Dict):
        if any(k is None for k in n.keys):
            raise NoEval('dict-splat')
        return {ev(k, env, tier): ev(v, env, tier) for k, v in zip(n.keys, n.values)}
    if isinstance(n, ast.JoinedStr):
        out = []
        for p in n.values:
            if isinstance(p, ast.Constant):
                out.append(str(p.value))
            elif isinstance(p, ast.FormattedValue) and p.conversion == -1 and p.format_spec is None:
                out.append(str(ev(p.value, env, tier)))
            else:
                raise NoEval("fstring")
        return "".join(out)
    if tier >= 2 and isinstance(n, ast.Call) and not n.keywords:
        if isinstance(n.func, ast.Name) and n.func.id in PURE_CALLS and n.func.id not in env:
            return PURE_CALLS[n.func.id](*[ev(a, env, tier) for a in n.args])
        if (isinstance(n.func, ast.Attribute) and n.func.attr in STR_METHODS and not n.args):
            recv = ev(n.func.value, env, tier)
            if isinstance(recv, str):
                return getattr(recv, n.func.attr)()
    raise NoEval(type(n).__name__)


def literal_text(vals):
    """The text an expansion would emit, or None when a value has no round-tripping repr."""
    try:
        t = repr(vals)
        if ast.literal_eval(t) != vals:
            return None
        return t
    except Exception:
        return None


def bind(target, value):
    if isinstance(target, ast.Name):
        return {target.id: value}
    return None


def expand_unevaluated(lc, src, vals):
    """Length of the text if each element were spliced into the element expression WITHOUT
    evaluating it. A lower bound on the real text (no shadowing or precedence guard)."""
    tgt = lc.generators[0].target
    if not isinstance(tgt, ast.Name):
        return None
    base = ast.get_source_segment(src, lc.elt)
    if base is None or lc.elt.lineno != lc.elt.end_lineno:
        return None
    names = [n for n in ast.walk(lc.elt) if isinstance(n, ast.Name) and n.id == tgt.id]
    off = lc.elt.col_offset
    total = 0
    for v in vals:
        text = base
        for n in sorted(names, key=lambda x: -x.col_offset):
            s, e = n.col_offset - off, n.end_col_offset - off
            text = text[:s] + repr(v) + text[e:]
        total += len(text)
    return total + 2 * len(vals) + 2  # brackets and ", " separators


# ------------------------------------------------------------------ scan one source
def named_consts(tree):
    """module-level NAME = <small literal display>, assigned exactly once in the whole tree."""
    stores = Counter(n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
    out = {}
    for st in tree.body:
        if (isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name)
                and stores[st.targets[0].id] == 1 and isinstance(st.value, (ast.List, ast.Tuple))):
            kind, vals = small_const_iter(st.value)
            if kind == 'display' and vals is not None:
                out[st.targets[0].id] = vals
    return out


def scan(src, path, rows):
    """Append one record per ListComp to `rows`; return True when the source parsed."""
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return False
    named = named_consts(tree)
    for lc in ast.walk(tree):
        if not isinstance(lc, ast.ListComp):
            continue
        _seg = ast.get_source_segment(src, lc)
        rec = {"path": path, "line": lc.lineno, "kind": None, "cls": "other", "lc_chars": len(_seg) if _seg else 0}
        if len(lc.generators) != 1:
            rec["cls"] = "multi_gen"
            rows.append(rec)
            continue
        g = lc.generators[0]
        if g.is_async:
            rec["cls"] = "async"
            rows.append(rec)
            continue
        kind, vals = small_const_iter(g.iter)
        if kind is None and isinstance(g.iter, ast.Name) and g.iter.id in named:
            kind, vals = 'named', named[g.iter.id]
        rec["kind"] = kind
        if kind is None:
            rows.append(rec)
            continue
        if kind == "set":
            rec["cls"] = "set_iter"
            rows.append(rec)
            continue
        if vals is None:
            rec["cls"] = "small_nonliteral"
            rows.append(rec)
            continue
        rec["cls"] = "small_const"
        orig = ast.get_source_segment(src, lc)
        rec["orig_chars"] = len(orig) if orig else None
        rec["has_if"] = bool(g.ifs)
        rec["n"] = len(vals)
        for tier in (1, 2):
            try:
                out = []
                for v in vals:
                    env = bind(g.target, v)
                    if env is None:
                        raise NoEval("target")
                    if all(ev(i, env, tier) for i in g.ifs):
                        out.append(ev(lc.elt, env, tier))
                t = literal_text(out)
                if t is None:
                    raise NoEval("repr")
                rec[f"t{tier}"] = t
            except (NoEval, ArithmeticError, ValueError, TypeError, RecursionError, OverflowError, AttributeError, IndexError):
                rec[f"t{tier}"] = None
        if not g.ifs:
            rec["unev_chars"] = expand_unevaluated(lc, src, vals)
        rec["orig"] = orig
        rows.append(rec)
    return True


def summarise(label, rows, nfiles, nparsed, total_chars):
    c = Counter(r["cls"] for r in rows)
    allsmall = [r for r in rows if r["cls"] == "small_const"]
    small = [r for r in allsmall if r["kind"] != "named"]
    named = [r for r in allsmall if r["kind"] == "named"]
    print(f"== {label}")
    print(f"files parsed {nparsed} of {nfiles}; total chars {total_chars} (~{est(total_chars)} est. tokens)")
    print(f"list comprehensions: {len(rows)}  | multi-generator {c['multi_gen']}  | async {c['async']}")
    lcc = sum(r['lc_chars'] for r in rows)
    print(f"  all list comprehensions together: {lcc} chars = {100 * lcc / max(1, total_chars):.3f}% of the corpus")
    intests = sum(1 for r in rows if r['cls'] == 'small_const' and r['kind'] != 'named' and ('/tests/' in r['path'] or r['path'].startswith('tests/')))
    print(f"  small-constant sites under a tests/ directory: {intests} of {sum(1 for r in rows if r['cls'] == 'small_const' and r['kind'] != 'named')}")
    print(f"  iterate a SET display (order not source order, excluded) {c['set_iter']}")
    print(f"  iterate a small display of NON-literals (names/calls) {c['small_nonliteral']}")
    print(f"  iterate a small CONSTANT iterable (display / str / range, <= {THRESH}): {len(small)}"
          f"   by kind {dict(Counter(r['kind'] for r in small))}")
    print(f"  iterate a NAME bound once at module level to a small literal display (needs const_prop, not counted above): {len(named)};"
          f" evaluable {sum(1 for r in named if r.get('t1') is not None)}")
    for r in named:
        if r.get('t1') is not None and r['orig_chars'] is not None:
            print(f"    named site {r['path']}:{r['line']}: est {est(r['orig_chars'])} -> {est(len(r['t1']))} "
                  f"(delta {est(len(r['t1'])) - est(r['orig_chars']):+d})")
    for tier in (1, 2):
        ev_rows = [r for r in small if r.get(f"t{tier}") is not None]
        short = []
        for r in ev_rows:
            if r["orig_chars"] is None:
                continue
            s = est(r["orig_chars"]) - est(len(r[f"t{tier}"]))
            if s > 0:
                short.append((s, r))
        gross = sum(s for s, _ in short)
        print(f"  tier {tier} evaluable from literals: {len(ev_rows)} sites; shorter by the estimator: {len(short)} sites; "
              f"gross est. tokens saved {gross} = {100 * gross / max(1, est(total_chars)):.4f}% of the corpus")
        if short:
            per_file = Counter()
            for s, r in short:
                per_file[r["path"]] += s
            print(f"    files with a saving: {len(per_file)}; max per site {max(s for s, _ in short)}; "
                  f"max per file {max(per_file.values())}")
    unev = [r for r in small if r.get("unev_chars") is not None and r["orig_chars"] is not None]
    shorter = [r for r in unev if est(r["unev_chars"]) < est(r["orig_chars"])]
    if "--shorter" in sys.argv:
        for r in small:
            if r.get('t1') is not None and r['orig_chars'] and est(r['orig_chars']) - est(len(r['t1'])) > 0:
                print(f"    SHORTER(eval) {r['path']}:{r['line']} {est(r['orig_chars'])}->{est(len(r['t1']))}: {(r['orig'] or '')[:90]!r} => {r['t1'][:60]}")
        for r in shorter:
            print(f"    SHORTER(splice) {r['path']}:{r['line']} {est(r['orig_chars'])}->{est(r['unev_chars'])}: {(r['orig'] or '')[:100]!r}")
    print(f"  expansion WITHOUT evaluating (splice each element into the expression): {len(unev)} measurable sites; "
          f"shorter {len(shorter)}; "
          f"orig chars {sum(r['orig_chars'] for r in unev)} -> expanded chars {sum(r['unev_chars'] for r in unev)}")
    return small


# ------------------------------------------------------------------ controls
def controls():
    rows = []
    fx = (
        "a = [x * 2 for x in (1, 2, 3)]\n"                       # evaluable, but is it shorter?
        "b = [x for x in (10, 20, 30, 40, 50, 60, 70)]\n"        # 7 elements: over the threshold
        "c = [f(x) for x in (1, 2, 3)]\n"                        # not evaluable
        "d = [c for c in 'ab']\n"                                # str iterable
        "e = [i ** 2 for i in range(5)]\n"                       # range, evaluable
        "g = [x for x in {1, 2}]\n"                              # set
        "h = [x + y for x in (1, 2) for y in (3, 4)]\n"          # two generators
        "k = [x * 3 for x in (1, 2, 3) if x > 1]\n"              # evaluable with filter
        "m = [x for x in names]\n"                               # a name
    )
    assert scan(fx, "fx.py", rows)
    by_line = {r["line"]: r for r in rows}
    assert by_line[1]["cls"] == "small_const" and by_line[1]["t1"] == "[2, 4, 6]", by_line[1]
    assert by_line[2]["cls"] == "other", by_line[2]               # 7 elements -> not small
    assert by_line[3]["cls"] == "small_const" and by_line[3]["t1"] is None, by_line[3]
    assert by_line[4]["kind"] == "str" and by_line[4]["t1"] == "['a', 'b']", by_line[4]
    assert by_line[5]["kind"] == "range" and by_line[5]["t1"] == "[0, 1, 4, 9, 16]", by_line[5]
    assert by_line[6]["cls"] == "set_iter", by_line[6]
    assert by_line[7]["cls"] == "multi_gen", by_line[7]
    assert by_line[8]["t1"] == "[6, 9]", by_line[8]
    assert by_line[9]["cls"] == "other", by_line[9]
    print("controls ok (9 classifications checked)")


controls()


def accounting_control():
    import io, contextlib
    rows = []
    src = 'a = [x * 1000 for x in (1, 2, 3)]\nb = [{"k": s} for s in (1, 2, 3, 4)]\nNAMES = (1, 2)\nc = [n + 1 for n in NAMES]\n'
    assert scan(src, 'fx.py', rows)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        summarise('fixture', rows, 1, 1, len(src))
    out = buf.getvalue()
    assert 'tier 1 evaluable from literals: 2 sites; shorter by the estimator: 1 sites' in out, out
    assert 'NAME bound once at module level' in out and 'evaluable 1' in out, out
    print('accounting control ok')


accounting_control()

# ------------------------------------------------------------------ corpus 1: tracked .py at REF
paths = [p for p in git("ls-tree", "-r", "--name-only", REF).splitlines() if p.endswith(".py")]
rows, ok, tot = [], 0, 0
for p in paths:
    src = git("show", f"{REF}:{p}", raw=True).decode("utf-8", "replace")
    tot += len(src)
    ok += bool(scan(src, p, rows))
small = summarise(f"{REF}: {len(paths)} tracked .py files", rows, len(paths), ok, tot)
if SHOW:
    for r in small:
        print("   SITE", r["path"], r["line"], r["kind"], "n=", r["n"], "t1=", r.get("t1"), "t2=", r.get("t2"))
        print("        ", (r.get("orig") or "").replace("\n", " ")[:200])

# ------------------------------------------------------------------ corpus 2: every distinct .py blob
blobs = {}
for line in git("rev-list", "--objects", REF).splitlines():
    parts = line.split(" ", 1)
    if len(parts) == 2 and parts[1].endswith(".py"):
        blobs[parts[0]] = parts[1]
rows2, ok2, tot2 = [], 0, 0
for sha, p in blobs.items():
    src = git("cat-file", "blob", sha, raw=True).decode("utf-8", "replace")
    tot2 += len(src)
    ok2 += bool(scan(src, p, rows2))
small2 = summarise(f"{REF}: {len(blobs)} distinct .py blobs in history", rows2, len(blobs), ok2, tot2)
if SHOW:
    for r in small2:
        print("   SITE", r["path"], r["line"], r["kind"], "n=", r["n"], "t1=", r.get("t1"), "t2=", r.get("t2"))
        print("        ", (r.get("orig") or "").replace("\n", " ")[:200])

# ------------------------------------------------------------------ corpus 3: git log -p added lines
log = git("log", "-p", "--format=", REF, "--", "*.py")
added = [l[1:] for l in log.splitlines() if l.startswith("+") and not l.startswith("+++")]
cand = re.compile(r"\[[^\]]*\bfor\b\s+[\w, ()]+\s+in\s+(?:[\(\[]|range\(\s*\d|['\"])")
cand_lines = [l for l in added if cand.search(l)]
rows3, parsed3 = [], 0
for l in cand_lines:
    if scan(l.strip(), "log", rows3):
        parsed3 += 1
print("== git log -p added .py lines")
print(f"added lines {len(added)}; lines matching a list-comp-over-literal-looking pattern {len(cand_lines)}; "
      f"single-line parses {parsed3}")
c3 = Counter(r["cls"] for r in rows3)
print(f"  list comprehensions found in those lines {len(rows3)}; small constant iterable {c3['small_const']}")
sm3 = [r for r in rows3 if r['cls'] == 'small_const' and r['kind'] != 'named']
ev3 = [r for r in sm3 if r.get('t1') is not None and r['orig_chars']]
sh3 = [r for r in ev3 if est(r['orig_chars']) - est(len(r['t1'])) > 0]
print(f"  small-constant (non-named): {len(sm3)}; evaluable from literals {len(ev3)}; shorter by the estimator {len(sh3)}")
for r in rows3:
    if r["cls"] == "small_const":
        print("   HIT", r["kind"], "t1=", r.get("t1"), "|", (r.get("orig") or "")[:160])

# ------------------------------------------------------------------ corpus 4 (control): CPython stdlib
for with_tests in ((False, True) if STDLIB else ()):
    root = Path(sysconfig.get_paths()["stdlib"])
    skip = ("__pycache__",) if with_tests else ("test", "tests", "idle_test", "__pycache__")
    files = [p for p in root.rglob("*.py")
             if "site-packages" not in p.parts and not any(x in skip for x in p.parts)]
    rows4, ok4, tot4 = [], 0, 0
    for p in files:
        try:
            src = p.read_text("utf-8", "replace")
        except OSError:
            continue
        tot4 += len(src)
        ok4 += bool(scan(src, str(p.relative_to(root)), rows4))
    small4 = summarise(f"CPython stdlib ({root.name}), {len(files)} files, test dirs {'INCLUDED' if with_tests else 'excluded'}", rows4, len(files), ok4, tot4)
    if SHOW:
        for r in small4[:60]:
            print("   SITE", r["path"], r["line"], r["kind"], "n=", r["n"], "t1=", r.get("t1"), "t2=", r.get("t2"))
            print("        ", (r.get("orig") or "").replace("\n", " ")[:200])
```

## Appendix: the mutation check

Run it from a checkout, next to `list_ceiling.py`; it edits a copy of the script, never the script. Each of the five
mutants must exit non-zero with an `AssertionError` before any corpus is read. Observed: all five went red.

```python
"""Five mutations of list_ceiling.py. Each edits one line a control reads; the control must go red (exit != 0 with an
AssertionError before any corpus is read). The unmutated copy is the green leg: it must pass its controls."""
import subprocess
import sys

S = "/Volumes/Harness-Cache/tmp/fortunevieyra/claude-501/s/693736983011/scratchpad"
REPO = "/Users/fortunevieyra/Documents/Github/ownasquare.com/cheaper-app/.claude/worktrees/layer-list-expand-f25c36"
src = open(f"{S}/list_ceiling.py").read()

MUTANTS = [
    ("threshold 6 -> 7 (a 7-item iterable becomes small)", "THRESH = 6", "THRESH = 7", "controls"),
    ("sets no longer classed apart", 'if isinstance(it, ast.Set):\n        return "set", None', 'if isinstance(it, ast.Set):\n        return None, None', "controls"),
    ("a loop variable evaluates to 0", "        if n.id in env:\n            return env[n.id]", "        if n.id in env:\n            return 0", "controls"),
    ("a false filter comparison passes", "            if not CMP[type(op)](left, right):\n                return False", "            if not CMP[type(op)](left, right):\n                return True", "controls"),
    ("the shorter gate demands 6 tokens", "            if s > 0:\n                short.append((s, r))", "            if s > 5:\n                short.append((s, r))", "accounting"),
]
bad = 0
for name, old, new, leg in MUTANTS:
    assert src.count(old) == 1, (name, src.count(old))
    path = f"{S}/_mutant.py"
    open(path, "w").write(src.replace(old, new))
    r = subprocess.run([sys.executable, "-I", path, REPO, "HEAD"], capture_output=True, text=True, timeout=240)
    red = r.returncode != 0 and "AssertionError" in r.stderr
    print(("RED   " if red else "GREEN ") + f"[{leg}] {name} (exit {r.returncode})")
    bad += 0 if red else 1
print("all five mutants went red" if not bad else f"{bad} mutant(s) stayed green")
sys.exit(1 if bad else 0)
```
