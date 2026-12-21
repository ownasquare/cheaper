"""const_eval: a SAFE pure-constant evaluator over `ast`, shared by the constant-branch layer family.

WHAT IT DECIDES
---------------
`evaluate(node)` returns the Python value of an expression made ONLY of literals, or `UNKNOWN`. It is the proof that a
condition, subject or argument is a pure constant, so a layer may rewrite around it. Allowed: str, int, float, bool and
None literals; unary + - ~ not; the binary operators + - * / // % ** << >> | & ^ (str % is refused: it is formatting);
comparisons including chains, `in` and `not in` against a tuple or str, and `is` only against None or between bools;
`and` / `or` / `not` with Python's exact short-circuit VALUES; the conditional expression; tuples of constants.

WHAT IT NEVER DOES
------------------
No names, no calls, no attribute access, no subscripts, no comprehensions, no f-strings, no bytes, no complex, no
`eval`, no `exec`, no `compile`. The arithmetic is done by Python's own operators on already-validated literals, so the
semantics are exact (`1 == 1.0`, `True + 1 == 2`, `0 or 'x' == 'x'`). Anything that would raise at run time
(`1 / 0`, `'a' < 1`) is UNKNOWN, never folded: a rewrite must not hide an exception the program would raise.

BOUNDS
------
At most MAX_NODES nodes, MAX_DEPTH depth, ints of at most MAX_BITS bits, strings of at most MAX_LEN characters, tuples
of at most MAX_ELTS items; an operation whose RESULT would exceed them is refused before it is computed (so `9 ** 9 ** 9`
and `'a' * 10**9` are UNKNOWN in constant time). Pure and thread-safe: no state, no I/O.
"""

from __future__ import annotations

import ast
import operator
from typing import Any, Optional


class _Unknown:
    __slots__ = ()

    def __repr__(self) -> str:
        return "UNKNOWN"

    def __bool__(self) -> bool:          # never let UNKNOWN be used as a truth value by accident
        raise TypeError("UNKNOWN has no truth value")


UNKNOWN = _Unknown()
MAX_NODES = 200
MAX_DEPTH = 24
MAX_BITS = 4096
MAX_LEN = 4096
MAX_ELTS = 256
_SCALARS = (str, int, float, bool, type(None))


class _Stop(Exception):
    """Internal: the expression is not a provable pure constant."""


def _fits(v: Any) -> bool:
    if v is None or isinstance(v, (bool, float)):
        return True
    if isinstance(v, int):
        return v.bit_length() <= MAX_BITS
    if isinstance(v, str):
        return len(v) <= MAX_LEN
    if isinstance(v, tuple):
        return len(v) <= MAX_ELTS and all(_fits(e) for e in v)
    return False                          # complex, bytes, objects: never a result


def _num(v: Any) -> bool:
    return isinstance(v, (int, float))    # bool is an int: True + 1 is 2


def _bits(v: Any) -> int:
    return v.bit_length() if isinstance(v, int) else 64


_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
        ast.LShift: operator.lshift, ast.RShift: operator.rshift, ast.BitOr: operator.or_,
        ast.BitAnd: operator.and_, ast.BitXor: operator.xor}


def _binary(op: type, a: Any, b: Any) -> Any:
    fn = _BIN.get(op)
    if fn is None:
        raise _Stop()
    if op is ast.Add and isinstance(a, (str, tuple)) and type(a) is type(b):
        pass                                           # str + str, tuple + tuple
    elif op is ast.Mult and isinstance(a, (str, tuple)) and isinstance(b, int):
        if max(b, 0) * len(a) > MAX_LEN:
            raise _Stop()
    elif op is ast.Mult and isinstance(b, (str, tuple)) and isinstance(a, int):
        if max(a, 0) * len(b) > MAX_LEN:
            raise _Stop()
    elif _num(a) and _num(b):
        if op is ast.Mult and _bits(a) + _bits(b) > MAX_BITS:
            raise _Stop()
        if op is ast.LShift and (not isinstance(b, int) or b > MAX_BITS or _bits(a) + max(b, 0) > MAX_BITS):
            raise _Stop()
        if op is ast.Pow and isinstance(a, int) and isinstance(b, int):
            if abs(b) > 64 or _bits(a) * abs(b) > MAX_BITS:
                raise _Stop()
    else:
        raise _Stop()                                  # includes str % x (formatting) and mixed types
    out = fn(a, b)
    if not _fits(out):
        raise _Stop()
    return out


def _compare(op: type, a: Any, b: Any) -> bool:
    if op is ast.Is or op is ast.IsNot:
        if not (a is None or b is None or (isinstance(a, bool) and isinstance(b, bool))):
            raise _Stop()                              # identity of ints and strs is an implementation detail
        return (a is b) if op is ast.Is else (a is not b)
    if op is ast.In or op is ast.NotIn:
        if not isinstance(b, (tuple, str)) or (isinstance(b, str) and not isinstance(a, str)):
            raise _Stop()
        return (a in b) if op is ast.In else (a not in b)
    fn = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
          ast.Gt: operator.gt, ast.GtE: operator.ge}.get(op)
    if fn is None:
        raise _Stop()
    return fn(a, b)                                    # a mixed-type ordering raises TypeError: caught by the caller


def _ev(node: ast.AST, depth: int, budget: list) -> Any:
    budget[0] += 1
    if budget[0] > MAX_NODES or depth > MAX_DEPTH:
        raise _Stop()
    if isinstance(node, ast.Constant):
        v = node.value
        if type(v) not in _SCALARS or not _fits(v):
            raise _Stop()
        return v
    if isinstance(node, ast.UnaryOp):
        v = _ev(node.operand, depth + 1, budget)
        if isinstance(node.op, ast.Not):
            return not v
        if isinstance(node.op, (ast.USub, ast.UAdd)) and _num(v):
            out = -v if isinstance(node.op, ast.USub) else +v
        elif isinstance(node.op, ast.Invert) and isinstance(v, int):
            out = ~v
        else:
            raise _Stop()
        if not _fits(out):
            raise _Stop()
        return out
    if isinstance(node, ast.BinOp):
        return _binary(type(node.op), _ev(node.left, depth + 1, budget), _ev(node.right, depth + 1, budget))
    if isinstance(node, ast.BoolOp):
        is_and = isinstance(node.op, ast.And)
        last = None
        for i, part in enumerate(node.values):
            v = _ev(part, depth + 1, budget)              # an unknown operand before a decisive one stops the fold
            last = v
            if (not v) if is_and else bool(v):
                return v                                  # short-circuit: the decisive operand IS the value
        return last
    if isinstance(node, ast.IfExp):
        test = _ev(node.test, depth + 1, budget)
        return _ev(node.body if test else node.orelse, depth + 1, budget)
    if isinstance(node, ast.Tuple) and isinstance(node.ctx, ast.Load):
        out = tuple(_ev(e, depth + 1, budget) for e in node.elts)
        if not _fits(out):
            raise _Stop()
        return out
    if isinstance(node, ast.Compare):
        left = _ev(node.left, depth + 1, budget)
        for op, comp in zip(node.ops, node.comparators):
            right = _ev(comp, depth + 1, budget)
            if not _compare(type(op), left, right):
                return False                              # a failed link short-circuits the rest of the chain
            left = right
        return True
    raise _Stop()


def evaluate(node: Any) -> Any:
    """The value of a pure-constant expression, or UNKNOWN. Never raises."""
    try:
        if not isinstance(node, ast.AST):
            return UNKNOWN
        return _ev(node, 0, [0])
    except (_Stop, ArithmeticError, TypeError, ValueError, OverflowError, RecursionError, MemoryError):
        return UNKNOWN
    except Exception:
        return UNKNOWN


def is_known(node: Any) -> bool:
    return evaluate(node) is not UNKNOWN


def truthiness(node: Any) -> Optional[bool]:
    """True / False when the expression is a pure constant, else None."""
    v = evaluate(node)
    return None if v is UNKNOWN else bool(v)
