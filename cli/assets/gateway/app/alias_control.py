"""alias_control: shorten the full name of an imported module in a COMMENT to the alias the same block already imported.

SPEC (owner, dead-branch 6 set): prefer the shortest unambiguous import alias, keep a unique alias short, expand a
colliding one, skip imports marked as needing the full name. HARD LIMIT of this build: it never changes what the code
imports and never touches code. The only text it edits is a COMMENT of the same python block, and only when:
  * `import pkg.mod as alias` (a plain import with an alias; `from x import y as z` is never read);
  * the alias is bound exactly once, the module is imported once, and the module's first name is bound nowhere (so the
    alias is unambiguous and nothing else in the block can be called by the full name);
  * the alias is shorter than the module name and the import line has no marker (`# full name`, `# no alias`, `# keep`,
    `# literal`, `# exact`);
  * the comment is not a directive (`type:`, `noqa`, `pragma`, `pylint`, `fmt:`).
In such a comment, `numpy.linalg` becomes `np.linalg`; a path, a URL or a file name (`numpy/`, `numpy.py`, `-numpy`) is
left alone. Everything is per block: a pure function of the block, memoized by CodeLayer, so earlier bytes never move.
Kill switch CHEAPER_LAYER_ALIAS_CONTROL off | shadow | on (default off). Doc: docs/infra-savings/2026-12-21-alias-control.md.
"""
from __future__ import annotations

import ast
import io
import re
import tokenize

import code_layer as cl
import text_edit as te

LAYER = "alias_control"
MIN_BLOCK_CHARS = 0
_MARK = re.compile(r"#[^\n]*\b(full[ _-]?name|no[ _-]?alias|keep|literal|exact)\b", re.I)
_DIRECTIVE = re.compile(r"^#\s*(type:|noqa|pragma|pylint|pyright|mypy|ruff|fmt:|isort)", re.I)


def _aliases(tree, lines) -> dict:
    bound, out, seen = te.bound_names(tree), {}, {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                seen[a.name] = seen.get(a.name, 0) + 1
    for n in ast.walk(tree):
        if not isinstance(n, ast.Import):
            continue
        line = lines[n.lineno - 1] if n.lineno - 1 < len(lines) else ""
        if _MARK.search(line):
            continue
        for a in n.names:
            if a.asname and len(a.asname) < len(a.name) and bound.get(a.asname, 0) == 1 and seen[a.name] == 1 \
                    and bound.get(a.name.split(".")[0], 0) == 0:
                out[a.name] = a.asname
    return out


def transform(src: str) -> tuple:
    tree = ast.parse(src)
    lines = src.splitlines(keepends=True)
    al = _aliases(tree, lines)
    if not al:
        return src, 0, {}
    pats = [(re.compile(r"(?<![\w./-])" + re.escape(full) + r"(?![\w/-])(?!\.(?:org|com|net|io|dev|py|md|txt|json|html|rst|ya?ml|toml|cfg|ini)\b)"), short)
            for full, short in sorted(al.items(), key=lambda kv: -len(kv[0]))]
    changes = []
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        if t.type != tokenize.COMMENT or _DIRECTIVE.match(t.string):
            continue
        new = t.string
        for rx, short in pats:
            new = rx.sub(short, new)
        if new != t.string:
            changes.append((t.start[0] - 1, t.start[1], t.string, new))
    if not changes:
        return src, 0, {}
    for row, col, old, new in reversed(changes):
        ln = lines[row]
        assert ln[col:col + len(old)] == old
        lines[row] = ln[:col] + new + ln[col + len(old):]
    return "".join(lines), len(changes), {}


_layer = cl.CodeLayer(LAYER, transform, needles=(" as ",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
