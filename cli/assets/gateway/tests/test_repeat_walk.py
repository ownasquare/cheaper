"""`repeat_detect.walk` stands in for `ast.walk`. Doc: docs/infra-savings/2026-12-24-layer-gc-pause.md."""
from __future__ import annotations

import ast
import pathlib

import repeat_detect as rd


def test_walk_yields_the_same_nodes_in_the_same_order_as_ast_walk():
    checked = 0
    for path in sorted(pathlib.Path(rd.__file__).parent.glob("repeat_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        assert [id(n) for n in rd.walk(tree)] == [id(n) for n in ast.walk(tree)], path.name
        checked += 1
    assert checked >= 2
