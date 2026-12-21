#!/usr/bin/env python3
"""Mutation check for loop_unroll: break each rule's line, one mutant at a time, and require the NAMED
test to go red. Stdlib only apart from the pytest it spawns.

For every mutant the script (1) checks the anchor text occurs exactly as many times as declared, so a
mutation can never be a silent no-op, (2) copies the gateway app and the test file to a scratch directory,
(3) applies the edit to the COPY of loop_unroll.py, (4) runs the test file and (5) requires a FAILED line
that contains the expected id. The unmutated copy is run first and must be green (the control). Exit 1 if a
mutant survives or the control is red. Nothing in the repository is modified.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GW = os.path.join(HERE, "..", "cli", "assets", "gateway")
MOD = "loop_unroll.py"
TEST = "test_loop_unroll.py"
RULE = "test_a_loop_the_layer_cannot_copy_safely_is_left_alone"


def run_pytest(root):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    p = subprocess.run([sys.executable, "-m", "pytest", os.path.join(root, "tests", TEST), "-q",
                        "-p", "no:cacheprovider", "-rf", "--no-header"],
                       capture_output=True, text=True, cwd=root, env=env, timeout=600)
    # an id can hold spaces ("[too many range]"): take everything up to the " - reason" tail
    failed = re.findall(r"^FAILED \S*?::(.*?)(?: - .*)?$", p.stdout, re.M)
    return p.returncode, failed, p.stdout.strip().splitlines()[-1:] or [""]


def scratch():
    d = tempfile.mkdtemp(prefix="lu-mut-")
    shutil.copytree(os.path.join(GW, "app"), os.path.join(d, "app"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    os.makedirs(os.path.join(d, "tests"))
    for f in ("conftest.py", TEST):
        shutil.copy(os.path.join(GW, "tests", f), os.path.join(d, "tests", f))
    return d


def main():
    src = open(os.path.join(GW, "app", MOD), encoding="utf-8").read()
    bad = [(m[0], old[:60]) for m in MUTANTS for old, new, n in m[1] if src.count(old) != n]
    if bad:
        print("ANCHOR COUNT WRONG (a mutant would be a no-op):", bad)
        return 2
    d = scratch()
    try:
        rc, failed, tail = run_pytest(d)
        print("control (unmutated): rc=%d failed=%d  %s" % (rc, len(failed), tail[0]))
        if rc != 0:
            print("the control is red; no mutant can be judged:", failed[:5])
            return 1
        survivors = 0
        for name, edits, expect in MUTANTS:
            s = src
            for old, new, n in edits:
                s = s.replace(old, new)
            assert s != src, name
            open(os.path.join(d, "app", MOD), "w", encoding="utf-8").write(s)
            rc, failed, tail = run_pytest(d)
            hit = [f for f in failed if expect in f]
            print("%-34s %s  failed=%d named=%s" % (name, "KILLED" if hit else "SURVIVED", len(failed),
                                                    hit[:1] or expect))
            survivors += 0 if hit else 1
        print("mutants %d  survivors %d" % (len(MUTANTS), survivors))
        return 1 if survivors else 0
    finally:
        shutil.rmtree(d, ignore_errors=True)


MUTANTS = []   # filled below: (name, [(old, new, occurrences)], id that must appear in a FAILED line)


def m(name, old, new, expect, n=1, more=()):
    MUTANTS.append((name, [(old, new, n)] + list(more), expect))


R = RULE + "["
# ---- the estimator and the bound
m("grows gate off", "if why is None and not loop.shrinks:", "if False:", "test_a_loop_that_would_grow")
m("whole-text gate off", "if saved < 1:", "if False:", "test_a_loop_whose_saving_vanishes")
m("threshold (range) off", 'return "range", n, None, "too_many"', "pass", R + "too many range]")
m("threshold (items) off", 'return kind, n, None, "too_many"', "pass", R + "too many items]")
m("zero step allowed", "(len(vals) == 3 and vals[2] == 0)", "False", R + "zero step]")
m("empty allowed", "if n == 0:", "if False:", R + "empty range]", n=2)
m("non-constant items allowed", "if not all(_elem_ok(e) for e in it.elts):", "if False:",
  R + "non-constant item]")
m("long item allowed", "MAX_ELEM_CHARS for t in texts", "10 ** 9 for t in texts", R + "long item]", n=2)
m("multi-line item allowed", 'if any(t is None or "\\n" in t for t in texts):', "if False:",
  R + "multi-line item]")
m("tuple target allowed", '("target_not_name" if not isinstance(node.target, ast.Name)',
  "(None if not isinstance(node.target, ast.Name)", R + "tuple target]")
m("else allowed", 'else "has_else" if node.orelse else None)', "else None)", R + "else]",
  more=[('    if node.orelse:\n        return "has_else"\n', '    if False:\n        return "has_else"\n', 1)])
# ---- the body rules
m("break allowed", "ast.Break, ", "", R + "break]")
m("continue allowed", "ast.Continue, ", "", R + "continue]")
m("return allowed", "ast.Return, ", "", R + "return]")
m("yield allowed", "ast.Yield, ", "", R + "yield]")
m("await allowed", "ast.Await, ", "", R + "await]")
m("call allowed", "ast.Call,", "", R + "call]")
m("lambda allowed", "ast.Lambda, ast.ClassDef", "ast.ClassDef", R + "lambda]")
m("comprehension allowed", "ast.ListComp, ", "", R + "comprehension]")
m("walrus allowed", "ast.NamedExpr, ", "", R + "walrus]")
m("nested for allowed", "ast.For, ast.AsyncFor,", "ast.AsyncFor,", R + "nested loop]")
m("nested while allowed", "ast.While, ", "", R + "nested while]")
m("nested def allowed", "\n    ast.FunctionDef, ", "\n    ", R + "nested def]")
m("nested class allowed", "ast.Lambda, ast.ClassDef, ", "ast.Lambda, ", R + "nested class]")
m("rebinding allowed", "n.id == var and not isinstance(n.ctx, ast.Load):", "n.id == var and False:",
  R + "rebinds]")
m("read after the loop allowed", 'return "var_used_outside"', "pass", R + "read after the loop]")
m("global allowed", 'return "var_declared_outer"', "pass", R + "global]")
m("shadowed range allowed", 'why = "range_shadowed" if shadow else None', "why = None",
  R + "range shadowed]")
m("star import allowed", 'in ("range", "*")', 'in ("range",)', R + "star import]")
# ---- the text edit
m("multi-line expr allowed", 'return "multiline_expr"', "pass", R + "multi-line string]")
m("continuation allowed", 'return "continuation"', "pass", R + "continuation]")
m("inline body allowed", 'return "inline_body"', "pass", R + "inline body]")
m("ragged indent allowed", 'return "ragged_indent"', "pass", R + "ragged comment]", n=2)
m("split header allowed", 'return "multiline_header"', "pass", R + "split header]")
# ---- the gate and the unsafe text
m("ast gate off", "return ast.dump(ast.parse(new_text)) == _expected(tree, plan)", "return True",
  "test_a_negative_item_under_a_power")
m("per-loop fallback off", "if not ok and len(cands) > 1:", "if False:", "test_one_loop_that_fails_the_gate")
m("exotic newlines allowed", "or _EXOTIC.intersection(text):", ":", "test_text_the_layer_cannot_trust")
m("size limit off", "if len(text) > MAX_TEXT_CHARS or", "if", "test_text_the_layer_cannot_trust")
m("parse failure unflagged", "return Result(text, parse_fail=True)", "return Result(text)",
  "test_text_the_layer_cannot_trust")
# ---- the request seam
m("any fence tag", 'if m.group("tag").lower() not in _PY_TAGS:', "if False:", "test_only_python_tagged_fences")
m("class gate off", "gate_ok = task_class.classify_text(lk.content_text(content)).name in _CLASSES",
  "gate_ok = True", "test_a_message_that_asks_for_a_fix")
m("literal marker ignored", "if LITERAL_HEADER in code:", "if False:", "test_the_full_fidelity_marker")
m("literal header ignored", "literal = _literal_header(headers)", "literal = False",
  "test_the_full_fidelity_marker")
m("assistant fences rewritten", 'if not isinstance(m, dict) or m.get("role") != "user":',
  "if not isinstance(m, dict):", "test_only_python_tagged_fences")
m("caller body mutated", 'new_blocks[j], changed, s = {**b, "text": t}, True, s + d',
  'b["text"] = t\n                        new_blocks[j], changed, s = b, True, s + d',
  "test_a_text_block_inside_a_block_list")
m("tool results not counted", 'b.get("tool_use_id") in py_reads', 'b.get("tool_use_id") not in py_reads',
  "test_a_tool_result_is_counted")
m("shadow rewrites", 'apply=(mode == "on" and not literal)', "apply=(not literal)",
  "test_shadow_counts_what_on_would_do")
m("other providers read", 'or provider != "anthropic"', "", "test_another_provider_family")
# ---- the ledger row
m("unreported usage written", 'if usage.get("status") not in (None, 200) or usage.get("usage_source") != "body":',
  "if False:", "test_a_call_with_no_provider_reported_usage")
m("row valued as fresh input", 'token_class="cache_read"', 'token_class="in_tok"', "test_one_row_in_on")
m("row claims spent tokens", "tokens_spent=0,", "tokens_spent=1,", "test_one_row_in_on")
# ---- the memo
m("memo entries unbounded", "len(_MEMO) > _MEMO_MAX_ENTRIES", "False", "test_the_memo_is_bounded")
m("memo chars unbounded", "_memo_chars > _MEMO_MAX_CHARS", "False", "test_the_memo_is_bounded")
m("fault memoized", "if not res.fault:", "if True:", "test_a_fault_is_not_memoized")


if __name__ == "__main__":
    if "--anchors-only" in sys.argv:
        s = open(os.path.join(GW, "app", MOD), encoding="utf-8").read()
        bad = [(x[0], o[:50], s.count(o), n) for x in MUTANTS for o, _, n in x[1] if s.count(o) != n]
        print("mutants %d  bad anchors %s" % (len(MUTANTS), bad))
        sys.exit(1 if bad else 0)
    sys.exit(main())
