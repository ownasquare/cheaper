"""expr_fmt: constant evaluation of `str.format`, `%` formatting and f-string pieces for fmt_simplify, format_collapse
and fstring_simplify. Python's OWN formatting runs on already-validated literal values, so the semantics are exact; what
this module adds is REFUSAL: nothing runs unless it is provably pure, bounded and machine independent.

Refused: field names with attribute or index access (`{0.x}`, `{a[0]}`), `%(name)s` mappings and `*` widths, any digit
run of five or more (a huge width would allocate before a length check), the `n` presentation type (it reads the
locale), format strings over 512 characters, and a result over const_eval.MAX_LEN. Any exception means "not folded".
"""

from __future__ import annotations

import ast
import re
import string
from typing import Any, Optional

import const_eval as ce

_DIGITS = re.compile(r"\d{5,}")
_PCT_BAD = re.compile(r"%\(|\*")
_CONV = {-1: None, 115: str, 114: repr, 97: ascii}


def _ok_format(s: Any) -> bool:
    if type(s) is not str or len(s) > 512 or _DIGITS.search(s):
        return False
    try:
        for _lit, name, spec, _conv in string.Formatter().parse(s):
            if name is not None and name != "" and not name.isdigit() and not name.isidentifier():
                return False
            if spec is not None and ("n" in spec or (spec and not _ok_format(spec))):
                return False
    except ValueError:
        return False
    return True


def _values(nodes) -> Optional[list]:
    out = [ce.evaluate(a) for a in nodes]
    return None if any(v is ce.UNKNOWN for v in out) else out


def fold_format(s: str, call: ast.Call) -> Optional[str]:
    """`s.format(*args, **kw)` for a pure call, else None."""
    if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
        return None
    args, kw = _values(call.args), _values([k.value for k in call.keywords])
    if args is None or kw is None or not _ok_format(s):
        return None
    try:
        out = s.format(*args, **{k.arg: v for k, v in zip(call.keywords, kw)})
    except Exception:
        return None
    return out if len(out) <= ce.MAX_LEN else None


def fold_percent(s: str, right: ast.AST) -> Optional[str]:
    """`s % right` for a pure right operand (a scalar or a tuple of scalars), else None."""
    if type(s) is not str or len(s) > 512 or _DIGITS.search(s) or _PCT_BAD.search(s):
        return None
    v = ce.evaluate(right)
    if v is ce.UNKNOWN:
        return None
    try:
        out = s % v
    except Exception:
        return None
    return out if isinstance(out, str) and len(out) <= ce.MAX_LEN else None


def _spec_text(spec: Optional[ast.AST]) -> Optional[str]:
    if spec is None:
        return ""
    parts = getattr(spec, "values", None)
    if not parts or not all(isinstance(p, ast.Constant) and type(p.value) is str for p in parts):
        return None
    s = "".join(p.value for p in parts)
    return None if "n" in s or _DIGITS.search(s) else s


def fold_fstring(node: ast.JoinedStr) -> Optional[str]:
    """The value of an f-string whose every interpolation is a pure constant, else None."""
    out = []
    for part in node.values:
        if isinstance(part, ast.Constant) and type(part.value) is str:
            out.append(part.value)
            continue
        if not isinstance(part, ast.FormattedValue) or part.conversion not in _CONV:
            return None
        v, spec = ce.evaluate(part.value), _spec_text(part.format_spec)
        if v is ce.UNKNOWN or spec is None:
            return None
        try:
            conv = _CONV[part.conversion]
            out.append(format(conv(v) if conv else v, spec))
        except Exception:
            return None
    s = "".join(out)
    return s if len(s) <= ce.MAX_LEN else None
