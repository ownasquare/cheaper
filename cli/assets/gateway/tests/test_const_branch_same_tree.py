"""`const_branch.same_tree` answers exactly what `ast.dump(a) == ast.dump(b)` answers."""
from __future__ import annotations

import ast
import itertools
from pathlib import Path

import const_branch as cb

SOURCES = ["x = 1", "x = 1.0", "x = True", "x = 0.0", "x = -0.0", "x = 0j", "x = 'a'", "x = b'a'", "x = u'a'",
           "x = None", "x = ...", "y = 1", "x  =  1  # c", "x = (1)", "x: int = 1", "x: int", "f(x)", "f(x, y=1)",
           "f(*x)", "f(**x)", "if a:\n    b\n", "if a:\n    b\nelse:\n    c\n", "return_ = [1, 2]",
           "return_ = (1, 2)", "def f(a, *, b=None): pass", "def f(a, *, b): pass", "import a as b", "import a",
           "from . import a", "raise", "raise E from None", "x = f'{a!r:>4}'", "x = f'{a:>4}'"]


def test_it_agrees_with_dump_on_every_pair():
    pairs = list(itertools.combinations_with_replacement(SOURCES, 2))
    assert len(pairs) > 500
    wrong = [(a, b) for a, b in pairs
             if cb.same_tree(ast.parse(a), ast.parse(b)) != (ast.dump(ast.parse(a)) == ast.dump(ast.parse(b)))]
    assert wrong == []


def test_it_agrees_with_dump_on_the_gateways_own_modules():
    files = sorted(Path(cb.__file__).parent.glob("const_*.py"))
    assert len(files) > 3
    for f in files:
        src = f.read_text(encoding="utf-8")
        a, b = ast.parse(src), ast.parse(src)
        assert cb.same_tree(a, b)
        b.body[-1] = ast.Pass()
        assert cb.same_tree(a, b) == (ast.dump(a) == ast.dump(b)) is False
