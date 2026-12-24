"""cf_flatten: flatten an if / elif / else chain whose conditions are pure constants down to what can still run.

Spec (intern set, section 5): "if-else chains whose conditions are pure constants are flattened to the taken arm; min 100
tokens" (350 characters). It reuses the proved edit machinery of the constant-branch family (const_branch.attempt:
dead-region scope check, exact-span text edit, expected-tree compare) and goes one step past `if_else_simplify`, which
only decides a chain from its FIRST condition:

  * first condition constant        -> the rule of if_else_simplify (taken arm inlined, dead head cut, else kept);
  * first condition NOT constant    -> every constant `elif` is decided: a false arm is deleted, a true arm becomes the
    `else:` (the arms after it can never run and are deleted, their tests are never evaluated). An arm whose test is
    not a pure constant is kept untouched.
`if x: A elif 0: B elif y: C else: D` becomes `if x: A elif y: C else: D`; `if x: A elif 1: B elif y: C` becomes
`if x: A else: B`. A one-line body (`if x: a = 1`) is left alone (`inline_body`), as in the whole family.
Kill switch: CHEAPER_LAYER_CF_FLATTEN off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-cf-flatten.md.
"""
from __future__ import annotations

import ast
import re

import code_layer as cl
import const_branch as cb
import const_eval as ce
import const_rules as cr

LAYER = "cf_flatten"
MIN_BLOCK_CHARS = 350                       # spec: 100 tokens, at 3.5 characters each
_ELSE = re.compile(r"[ \t]*else[ \t]*:")


def _arms(s):
    """The arms of the chain headed by `s.node`, and the plain `else` body (possibly empty)."""
    arms, cur = [s.node], s.node
    while len(cur.orelse) == 1 and s.is_elif(cur.orelse[0]):
        cur = cur.orelse[0]
        arms.append(cur)
    return arms, cur.orelse


def _region(s, arm, header: bool) -> list:
    """The source lines of one arm (header included or not), refusing a one-line body."""
    if arm.body[0].lineno <= arm.test.end_lineno:
        raise cb.Skip("inline_body")
    a = arm.lineno if header else cb._region_start(s.lines, cb.first_line(arm.body[0]))
    return s.lines[a - 1:arm.body[-1].end_lineno]


def _else_lines(s, arms, tail) -> list:
    for ln in range(arms[-1].body[-1].end_lineno + 1, cb.first_line(tail[0]) + 1):
        if _ELSE.match(s.lines[ln - 1]):
            if ln == tail[0].lineno:
                raise cb.Skip("inline_body")
            return s.lines[ln - 1:tail[-1].end_lineno]
    raise cb.Skip("clause_not_found")


def _nest(kept, final) -> ast.If:
    """The expected tree: the kept arms chained as if / elif, ending in `final` as the else body."""
    def build(i: int) -> ast.If:
        a = kept[i]
        return ast.If(test=a.test, body=a.body, orelse=[build(i + 1)] if i + 1 < len(kept) else list(final))
    return build(0)


def flatten_rule(s):
    n = s.node
    if not isinstance(n, ast.If) or s.is_elif(n):
        return None
    arms, tail = _arms(s)
    truth = [ce.truthiness(a.test) for a in arms]
    if all(t is None for t in truth):
        return None
    if truth[0] is not None:
        return cr.if_rule(s)
    kept, dead, final, taken = [], [], list(tail), None
    for a, t in zip(arms, truth):
        if t is None:
            kept.append(a)
        elif t is False:
            dead += [a.test] + a.body
        else:
            taken, final = a, list(a.body)
            dead += [x for b in arms[arms.index(a) + 1:] for x in [b.test] + b.body] + list(tail) + [a.test]
            break
    out = [ln for a in kept for ln in _region(s, a, True)]
    eol = "\r\n" if s.lines[n.lineno - 1].endswith("\r\n") else "\n"
    if taken is not None:
        out += [cb.indent_of(s.lines[taken.lineno - 1]) + "else:" + eol] + _region(s, taken, False)
    elif final:
        out += _else_lines(s, arms, tail)
    return s.plan("text", text=out, taken=[_nest(kept, final)], dead=dead)


_layer = cl.CodeLayer(LAYER, cb.make_transform(flatten_rule), needles=("if ",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
