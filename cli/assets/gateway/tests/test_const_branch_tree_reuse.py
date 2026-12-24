"""A transform handed the caller's parse gives the same answer as one that parses for itself, and parses less."""
from __future__ import annotations

import ast

import pytest

import const_branch as cb
import const_rules as cr

SRC = {"if": "if True:\n    a = 1\nelse:\n    a = 2\nif 0:\n    b = 1\nif 1:\n    c = 3\n",
       "while": "while False:\n    a = 1\nelse:\n    a = 2\n"}


@pytest.mark.parametrize("rule,src", [(cr.if_rule, SRC["if"]), (cr.while_rule, SRC["while"])])
def test_same_result_with_one_parse_fewer(monkeypatch, rule, src):
    transform = cb.make_transform(rule)
    seen, parse = [], ast.parse
    monkeypatch.setattr(cb.ast, "parse", lambda s, *a, **k: (seen.append(s), parse(s, *a, **k))[1])
    plain = transform(src)
    alone = len(seen)
    tree = parse(src)
    seen.clear()
    assert transform(src, tree) == plain and plain[1] > 0
    assert len(seen) == alone - 1 and src not in seen
    assert len(seen) == plain[1], "one parse per edit, the proof's, reused by the next pass"
