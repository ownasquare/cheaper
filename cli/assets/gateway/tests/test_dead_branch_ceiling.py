"""Known-answer tests for scripts/dead_branch_ceiling.py (the dead_branch step-zero measurement).

The tool counts, over real Python source, the dead branches left for the `dead_branch` layer once `dead_code`
and `partial_eval` are subtracted. Each test names the line it guards; the mutation check in
docs/infra-savings/2026-12-21-dead-branch-set-dead-branch.md breaks those lines and expects the named test red.
`DEAD_BRANCH_CEILING_PATH` points the loader at a mutated copy. Plain unittest, so pytest and a stdlib runner
both collect it.
"""

import contextlib
import importlib.util
import inspect
import io
import json
import os
import sys
import tempfile
import unittest
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.environ.get("DEAD_BRANCH_CEILING_PATH") or os.path.join(HERE, "..", "..", "..", "..", "scripts",
                                                                    "dead_branch_ceiling.py")
_spec = importlib.util.spec_from_file_location("dead_branch_ceiling_under_test", SCRIPT)
mod = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = mod
_spec.loader.exec_module(mod)


def n(src, cat):
    c = mod.classify(src)
    assert c is not None, "fixture must parse"
    return c[cat + ".n"]


class ClassifyTests(unittest.TestCase):
    def test_planted_fixture_counts_every_category(self):
        c = mod.classify(mod.FIXTURE)
        self.assertIsNotNone(c)
        for cat, want in mod.EXPECT.items():
            self.assertEqual(c[cat + ".n"], want, cat)
        self.assertGreater(sum(v for k, v in c.items() if k.endswith(".chars")), 0)

    def test_clean_source_reports_nothing(self):
        c = mod.classify("def f(x):\n    if x:\n        return 1\n    return 2\n")
        self.assertEqual(sum(c.values()), 0)

    def test_if_true_else_removes_only_the_else_arm(self):
        line = "        bbbbbbbbbbbbbbbbbbbb = 2"
        c = mod.classify("def f(x):\n    if True:\n        a = 1\n    else:\n" + line + "\n    return x\n")
        self.assertEqual((c["const_if_else.n"], c["const_if_else.chars"]), (1, len(line) + 1))

    def test_if_false_else_removes_only_the_body(self):
        line = "        aaaaaaaaaaaaaaaaaaaa = 1"
        c = mod.classify("def f(x):\n    if False:\n" + line + "\n    else:\n        b = 2\n    return x\n")
        self.assertEqual((c["const_if_else.n"], c["const_if_else.chars"]), (1, len(line) + 1))

    def test_if_false_without_else_belongs_to_the_sibling(self):
        src = "def f(x):\n    if 0:\n        x = 1\n    return x\n"
        self.assertEqual((n(src, "false_if_no_else"), n(src, "const_if_else")), (1, 0))

    def test_elif_false_with_else_counts_the_dead_arm(self):
        src = "def f(x):\n    if x:\n        a = 1\n    elif False:\n        b = 2\n    else:\n        c = 3\n"
        self.assertEqual(n(src, "const_if_else"), 1)

    def test_not_of_a_literal_is_a_literal(self):
        else_line = "        b = 2"
        c = mod.classify("def f(x):\n    if not False:\n        aaaaaaaaaaaaaaaaaaaa = 1\n    else:\n" + else_line + "\n")
        self.assertEqual((c["const_if_else.n"], c["const_if_else.chars"]), (1, len(else_line) + 1))

    def test_a_name_is_a_flag_only_when_bound_exactly_once(self):
        yes = "DEBUG = False\ndef f():\n    if DEBUG:\n        x = 1\n"
        self.assertEqual(n(yes, "name_bound_once"), 1)
        for no in ("DEBUG = False\nDEBUG = True\nif DEBUG:\n    x = 1\n",
                   "DEBUG = False\ndef f(DEBUG):\n    if DEBUG:\n        x = 1\n",
                   "DEBUG = False\ndef f():\n    global DEBUG\n    DEBUG = True\nif DEBUG:\n    x = 1\n",
                   "DEBUG = False\nDEBUG += 1\nif DEBUG:\n    x = 1\n"):
            self.assertEqual(n(no, "name_bound_once"), 0, no)

    def test_environment_guards_are_never_constants(self):
        cases = {"type_checking": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    a = 1\nelse:\n    b = 2\n",
                 "version_or_platform": "import sys\nif sys.version_info >= (3, 8):\n    a = 1\nelse:\n    a = 2\n",
                 "debug_flag": "if __debug__:\n    a = 1\nelse:\n    a = 2\n"}
        for cat, src in cases.items():
            self.assertEqual(n(src, cat), 1, cat)
            self.assertEqual((n(src, "const_if_else"), n(src, "name_bound_once")), (0, 0), cat)
        for src in ("import sys\nif sys.platform == 'win32':\n    a = 1\n", "import os\nif os.name == 'nt':\n    a = 1\n"):
            self.assertEqual(n(src, "version_or_platform"), 1, src)

    def test_a_dead_region_is_not_searched_again(self):
        src = "def f():\n    return 1\n    if False:\n        x = 1\n    else:\n        y = 2\n"
        self.assertEqual((n(src, "after_terminator"), n(src, "const_if_else")), (1, 0))

    def test_a_constant_inside_a_live_branch_is_found(self):
        src = "def f(x):\n    if x:\n        if 0:\n            a = 1\n        else:\n            b = 2\n"
        self.assertEqual(n(src, "const_if_else"), 1)

    def test_while_false_counts_its_body(self):
        self.assertEqual(n("def f():\n    while False:\n        yield None\n", "while_false"), 1)

    def test_syntax_error_is_none(self):
        self.assertIsNone(mod.classify("def f(:\n"))


class SummaryTests(unittest.TestCase):
    def write(self, root, rel, text):
        path = os.path.join(root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def test_counts_files_and_syntax_failures_separately(self):
        with tempfile.TemporaryDirectory() as d:
            self.write(d, "ok.py", "x = 1\n")
            self.write(d, "bad.py", "def f(:\n")
            s = mod.summarize(mod.iter_files(d))
        self.assertEqual((s["files"], s["syntax"]), (1, 1))

    def test_the_net_gate_needs_more_than_one_marker_worth(self):
        # 120 dead characters is 30 tokens: a hit if the marker is ignored, a miss once its 20 tokens are paid.
        small = "def f(x):\n    if 0:\n" + "".join("        v%d = 0\n" % i for i in range(8)) + \
                "    else:\n        b = 2\n    return x\n"
        big ="def f(x):\n    if 0:\n" + "".join("        v%d = %d\n" % (i, i) for i in range(40)) + \
              "    else:\n        b = 2\n    return x\n"
        with tempfile.TemporaryDirectory() as d:
            self.write(d, "small.py", small)
            self.write(d, "big.py", big)
            s = mod.summarize(mod.iter_files(d))
        self.assertEqual((s["files"], s["residual_hit_files"]), (2, 1))

    def test_vendored_and_test_dirs_are_skipped_and_limit_stops(self):
        with tempfile.TemporaryDirectory() as d:
            for rel in ("node_modules/a.py", "tests/b.py", "keep/c.py", "keep/d.py"):
                self.write(d, rel, "x = 1\n")
            names = sorted(os.path.basename(p) for p in mod.iter_files(d))
            limited = list(mod.iter_files(d, 1))
        self.assertEqual(names, ["c.py", "d.py"])
        self.assertEqual(len(limited), 1)

    def test_a_flag_guarded_arm_counts_only_in_the_wider_gate(self):
        src = "DEBUG = False\ndef f(x):\n    if DEBUG:\n" + "".join("        v%d = 0\n" % i for i in range(40)) + \
              "    return x\n"
        with tempfile.TemporaryDirectory() as d:
            self.write(d, "flag.py", src)
            s = mod.summarize(mod.iter_files(d))
        self.assertEqual((s["files"], s["residual_hit_files"], s["with_names_hit_files"]), (1, 0, 1))


class CliTests(unittest.TestCase):
    def run_main(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = mod.main(argv)
        return code, out.getvalue()

    def test_selftest_passes_and_fails_on_a_blind_classifier(self):
        self.assertEqual(mod.selftest(), [])
        real = mod.classify
        mod.classify = lambda src: Counter()
        try:
            self.assertTrue(mod.selftest())
        finally:
            mod.classify = real

    def test_an_empty_corpus_is_an_error_not_a_zero(self):
        with tempfile.TemporaryDirectory() as d:
            code, _ = self.run_main(["--corpus", "empty=" + d])
        self.assertEqual(code, 2)

    def test_json_out_holds_counts_and_no_path(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as o:
            with open(os.path.join(d, "m.py"), "w", encoding="utf-8") as fh:
                fh.write("x = 1\n")
            dest = os.path.join(o, "r.json")
            code, _ = self.run_main(["--corpus", "c=" + d, "--json-out", dest])
            with open(dest, encoding="utf-8") as fh:
                text = fh.read()
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(text)["c"]["files"], 1)
        self.assertNotIn(d, text)


class SoundnessTraps(unittest.TestCase):
    """CPython facts the doc relies on: a dead arm is not always inert, so removing it can change behaviour."""

    def ns(self, src):
        scope = {}
        exec(compile(src, "<t>", "exec"), scope)
        return scope

    def test_a_dead_yield_makes_a_generator_and_removing_it_does_not(self):
        kept = self.ns("def g():\n    return\n    yield\n")["g"]
        cut = self.ns("def g():\n    return\n")["g"]
        self.assertTrue(inspect.isgeneratorfunction(kept))
        self.assertEqual(list(kept()), [])
        self.assertIsNone(cut())

    def test_while_false_yield_is_the_stdlib_generator_idiom(self):
        kept = self.ns("def g():\n    while False:\n        yield None\n")["g"]
        self.assertTrue(inspect.isgeneratorfunction(kept))

    def test_a_dead_assignment_makes_the_name_local(self):
        kept = self.ns("x = 5\ndef f():\n    if False:\n        x = 1\n    return x\n")["f"]
        cut = self.ns("x = 5\ndef f():\n    return x\n")["f"]
        with self.assertRaises(UnboundLocalError):
            kept()
        self.assertEqual(cut(), 5)


if __name__ == "__main__":
    unittest.main()
