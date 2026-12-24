"""The batched pass of `const_branch.make_transform` (match rules): same result as one edit per parse, fewer parses.

The oracle is the one-edit loop itself, reached by wrapping the rule so it carries no `batch_node`."""
from __future__ import annotations

import ast
import random
import sys

import pytest

import const_branch as cb
import const_rules as cr

pytestmark = pytest.mark.skipif(sys.version_info < (3, 10), reason="match statements need Python 3.10")

RULES = (cr.match_rule, cr.match_const_rule)


def one_at_a_time(rule):
    return cb.make_transform(lambda s: rule(s))


def many(n):
    return "".join(f"def m{i}(x):\n    match 2:\n        case 1:\n            return x\n"
                   f"        case 2:\n            return x + {i}\n" for i in range(n))


def parses(monkeypatch, transform, src):
    calls = []
    real = ast.parse

    def counting(*a, **kw):
        calls.append(1)
        return real(*a, **kw)
    with monkeypatch.context() as m:
        m.setattr(ast, "parse", counting)
        out = transform(src)
    return out, len(calls)


@pytest.mark.parametrize("n,edits", [(1, 1), (20, 20), (40, 40), (60, 40)])
def test_independent_matches_are_edited_without_a_parse_per_edit(monkeypatch, n, edits):
    out, calls = parses(monkeypatch, cb.make_transform(cr.match_rule), many(n))
    assert out[1] == edits and calls <= 4, calls      # past the 40-edit cap the last pass proves the 41st hit too
    assert out == one_at_a_time(cr.match_rule)(many(n))


def test_the_oracle_really_parses_per_edit(monkeypatch):
    _, calls = parses(monkeypatch, one_at_a_time(cr.match_rule), many(20))
    assert calls > 20


def test_only_the_match_rules_are_batched():
    assert [getattr(r, "batch_node", None) for r in RULES] == [ast.Match, ast.Match]
    assert getattr(cr.if_rule, "batch_node", None) is None


UNBLOCKED_LATER = (
    "def f(x):\n"
    "    match 1:\n        case 1:\n            x += 1\n        case y:\n            pass\n"
    "    match 2:\n        case 2:\n            x += 2\n        case _:\n            x = y\n"
    "    match 3:\n        case 3:\n            x += 3\n"
    "    return x\n")
NESTED = (
    "def f(x):\n"
    "    match 1:\n        case 1:\n            match 2:\n                case 2:\n                    x += 1\n"
    "        case 2:\n            match 3:\n                case 3:\n                    x += 9\n"
    "    match 2:\n        case 2:\n            x += 2\n"
    "    return x\n")


@pytest.mark.parametrize("src", [UNBLOCKED_LATER, NESTED, "match 9:\n    case 1:\n        a = 1\nmatch 8:\n    case 1:\n        b = 1\n",
                                 "def f():\n    match 9:\n        case 1:\n            pass\n"])
def test_cases_where_order_matters_give_the_same_result(src):
    for rule in RULES:
        assert cb.make_transform(rule)(src) == one_at_a_time(rule)(src)


def test_the_unblocked_later_case_is_really_exercised():
    new, edits, _ = one_at_a_time(cr.match_rule)(UNBLOCKED_LATER)
    assert edits == 3 and "match" not in new


def stmt(rng, depth, pad):
    pick = rng.randrange(8 if depth < 2 else 4)
    name = rng.choice("xyz")
    if pick == 0:
        return f"{pad}{name} = x + {rng.randrange(9)}\n"
    if pick == 1:
        return f"{pad}x += {rng.choice([name, '1'])}\n"
    if pick == 2:
        return f"{pad}pass\n"
    if pick == 3:
        return f"{pad}# note\n{pad}x -= 1\n"
    if pick == 4:
        return f"{pad}if x:\n" + block(rng, depth + 1, pad + "    ")
    subject = rng.choice(["1", "2", "(3)", "x", "'a'"])
    out = f"{pad}match {subject}:\n"
    for _ in range(rng.randrange(1, 4)):
        pattern = rng.choice(["1", "2", "3", "'a'", "1 | 2", "1 if x", "2 if 0", "y"])
        out += f"{pad}    case {pattern}:\n" + block(rng, depth + 1, pad + "        ")
        if pattern == "y":
            break
    if rng.randrange(6) == 0:
        out += f"{pad}    case _: x = 0\n" if pattern != "y" else ""
    return out


def block(rng, depth, pad):
    return "".join(stmt(rng, depth, pad) for _ in range(rng.randrange(1, 4)))


def programs(count):
    for seed in range(count):
        rng = random.Random(seed)
        head = "def f(x):\n" if seed % 3 else ""
        body = block(rng, 0, "    " if head else "")
        body += block(rng, 0, "    " if head else "")
        src = head + body + ("    return x\n" if head else "")
        try:
            ast.parse(src)
        except SyntaxError:
            continue
        yield seed, src


def test_random_programs_give_the_same_result_as_one_edit_per_parse():
    seen = edited = 0
    for seed, src in programs(3000):
        for rule in RULES:
            want = one_at_a_time(rule)(src)
            assert cb.make_transform(rule)(src) == want, (seed, src)
            seen += 1
            edited += want[1] > 1
    assert seen > 4000 and edited > 500, (seen, edited)
