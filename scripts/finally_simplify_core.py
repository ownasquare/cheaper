"""finally_simplify_core: find `try` statements whose `finally` does nothing, and rewrite them exactly.

A measurement helper, not a layer. Nothing here is wired to a request path. It backs the boundary
decision in docs/infra-savings/2026-12-21-format-set-finally-simplify.md and the ceiling script
`scripts/finally_simplify_ceiling.py`. Stdlib `ast` for node positions only; every rewrite is an
exact line-span replacement on the original text, and `ast.unparse` is never called.

TIERS of a `finally` body (`classify_final`):
  noop          only `pass` and bare constant expressions (a docstring, `...`, `0`): removing it
                changes nothing, on the normal path and on the exception path. The ONLY eligible tier.
  flow          holds `return`, `break`, `continue` or `raise`: it overrides the in-flight exception
                or the loop, so it is never constant, whatever it returns.
  const_assign  only constant assignments (`self._fp = None`): a side effect that runs on the
                exception path too. NOT eligible; counted so the looser reading of "pure constants"
                has a number.
  other         everything else.

FORMS of a rewrite of a `noop` site:
  drop_clause   the try has a handler: delete the `finally:` clause lines.
  unwrap        the try has no handler: replace the statement by its body, dedented one level.
                Skipped when dedenting could change meaning: the body starts on the `try:` line, a
                line is indented less than the first body line, or a string literal spans lines.
"""

from __future__ import annotations

import ast
import hashlib
import os
import re
import sys
import textwrap
from dataclasses import dataclass
from typing import Optional

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli", "assets", "gateway", "app"))
import layer_kit  # noqa: E402  (est_tokens is the one size estimator in the tree)
import except_extract as ee  # noqa: E402  (its parse guards: MAX_SOURCE_CHARS and the lone-CR rule)

est_tokens = layer_kit.est_tokens
FLOOR_TOKENS = 50  # spec 6.3: "blocks under 50 tokens" are skipped
TRY_TYPES = (ast.Try,) + ((ast.TryStar,) if hasattr(ast, "TryStar") else ())
_FINALLY = re.compile(r"^\s*finally\s*:")
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)


@dataclass(frozen=True)
class Site:
    line: int                # 1-based first line of the `try`
    last: int                # 1-based last line of the statement (the end of the finally body)
    tier: str                # noop | flow | const_assign | other
    handlers: bool
    form: Optional[str]      # drop_clause | unwrap | None (not a noop site, or skipped)
    skip: Optional[str]      # why a noop site has no form
    new: Optional[str]       # the replacement text for lines line..last, when form is set
    stmt_tokens: int         # est_tokens of the whole statement
    clause_tokens: int       # est_tokens of the `finally:` clause alone (0 when it could not be located)
    saved: int               # est_tokens(old) - est_tokens(new) when form is set, else 0
    upper: int               # saved if dedent hazards were ignored (== saved unless skip is a dedent hazard)
    key: str                 # 12 hex of sha1 over the dedented statement text


def _flow(stmts) -> bool:
    for s in stmts:
        if isinstance(s, (ast.Return, ast.Break, ast.Continue, ast.Raise)):
            return True
        if not isinstance(s, _SCOPES) and _flow(c for c in ast.iter_child_nodes(s) if isinstance(c, ast.stmt)):
            return True
    return False


def classify_final(fb) -> str:
    """The tier of a non-empty `finalbody`; see the module docstring."""
    if all(isinstance(s, ast.Pass) or (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)) for s in fb):
        return "noop"
    if _flow(fb):
        return "flow"
    if all(isinstance(s, ast.Pass) or (isinstance(s, (ast.Assign, ast.AnnAssign, ast.AugAssign))
                                       and isinstance(s.value, ast.Constant)) for s in fb):
        return "const_assign"
    return "other"


def _multiline_string(stmts) -> bool:
    """True when a string or f-string literal in `stmts` spans lines (dedenting would change its value)."""
    for s in stmts:
        for n in ast.walk(s):
            if isinstance(n, ast.JoinedStr) or (isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes))):
                if getattr(n, "end_lineno", 0) > getattr(n, "lineno", 0):
                    return True
    return False


def _located(lines, n) -> Optional[int]:
    """1-based line of the `finally` keyword of try `n` (it always starts its own line), or None."""
    ends = [n.body[-1].end_lineno] + [h.end_lineno for h in n.handlers] + ([n.orelse[-1].end_lineno] if n.orelse else [])
    for ln in range(max(ends) + 1, n.finalbody[0].lineno + 1):
        if _FINALLY.match(lines[ln - 1]):
            return ln
    return None


def _indent(s: str) -> str:
    return s[:len(s) - len(s.lstrip())]


def _rewrite(lines, n, fin):
    """(form, skip, new text, upper-bound text) for the noop try `n` whose `finally` keyword is on line `fin`."""
    head = lines[n.lineno - 1:fin - 1]
    if n.handlers:
        return "drop_clause", None, "\n".join(head), "\n".join(head)
    body = lines[n.lineno:fin - 1]
    bare = "\n".join(body)  # the body left at its own indent: what unwrapping saves if dedent were free
    first = n.body[0].lineno
    t, b = _indent(lines[n.lineno - 1]), _indent(lines[first - 1])
    if first == n.lineno:
        return None, "inline_body", None, bare
    if not b.startswith(t) or len(b) <= len(t):
        return None, "odd_indent", None, bare
    if any(x.strip() and not x.startswith(b) for x in body):
        return None, "irregular_indent", None, bare
    if _multiline_string(n.body):
        return None, "multiline_string", None, bare
    return "unwrap", None, "\n".join(t + x[len(b):] if x.strip() else x for x in body), bare


def _site(lines, n) -> Site:
    old = "\n".join(lines[n.lineno - 1:n.end_lineno])
    tier, st = classify_final(n.finalbody), est_tokens(len(old))
    key = hashlib.sha1(textwrap.dedent(old).encode("utf-8")).hexdigest()[:12]
    fin = _located(lines, n) if tier == "noop" else None
    clause = est_tokens(len("\n".join(lines[fin - 1:n.end_lineno]))) if fin else 0
    form = skip = new = None
    saved = upper = 0
    if tier == "noop":
        if fin is None:
            skip = "unlocated"
        else:
            form, skip, new, bare = _rewrite(lines, n, fin)
            upper = st - est_tokens(len(bare))
            saved = st - est_tokens(len(new)) if new is not None else 0
    return Site(n.lineno, n.end_lineno, tier, bool(n.handlers), form, skip, new, st, clause, saved, upper, key)


def find_sites(text, max_chars: Optional[int] = None):
    """`(tries, sites)` for one block of Python, or None when it is not parseable, is over the size cap
    (`except_extract.MAX_SOURCE_CHARS` unless given) or mixes lone CR line ends. `sites` are the `try`
    statements that have a `finally`, in source order. Never raises."""
    try:
        cap = ee.MAX_SOURCE_CHARS if max_chars is None else max_chars
        if not isinstance(text, str) or len(text) > cap or re.search(r"\r(?!\n)", text):
            return None
        tree, lines = ast.parse(text), text.split("\n")
        tries, sites = 0, []
        for n in ast.walk(tree):
            if isinstance(n, TRY_TYPES):
                tries += 1
                if n.finalbody:
                    sites.append(_site(lines, n))
        sites.sort(key=lambda s: s.line)
        return tries, sites
    except Exception:
        return None


def chosen(sites):
    """The sites that would be rewritten: those with a form, outermost first (one inside another is dropped)."""
    out = []
    for s in sorted((s for s in sites if s.form), key=lambda s: (s.line, -s.last)):
        if not out or s.line > out[-1].last:
            out.append(s)
    return out


def rewrite_text(text: str, sites) -> str:
    """`text` with every chosen site replaced by its `new` text, bottom up so line numbers stay valid."""
    lines = text.split("\n")
    for s in reversed(chosen(sites)):
        lines[s.line - 1:s.last] = s.new.split("\n")
    return "\n".join(lines)
