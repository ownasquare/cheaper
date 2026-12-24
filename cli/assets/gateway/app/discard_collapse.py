"""discard_collapse: local repeated set-discard collapsing (spec discard set, section 1; join set, section 4).

The fold itself is `seq_fold.make_transform("discard", "set")`, run by the shared engine `code_layer.CodeLayer`.
This module adds three refusals the engine does not make, all for the whole block:

* `shadowed_set`: the fold would write a new `set()` call in a block that rebinds the name `set` (or has a star
  import), so the rewritten line could call something other than the builtin.
* `keep`: a `# keep` comment on the line(s) directly above the set's binding marks it as needing incremental
  modification. (A `# keep` inside the sequence's own lines is already refused by the engine.)
* `too_costly`: the engine re-parses the whole block once per sequence, so its time grows with block size times
  sequence count. A block with `len * (8 + discard calls) > MAX_COST` is left alone, to stay under the spec's
  200 ms of added latency.

Sequences shorter than three statements are never touched. Kill switch: CHEAPER_LAYER_DISCARD_COLLAPSE
off | shadow | on (default off), the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE.
Doc: docs/infra-savings/2026-12-21-discard-collapse.md.
"""
from __future__ import annotations

import ast
import re

import code_layer as cl
import seq_fold as sf

LAYER = "discard_collapse"
MIN_BLOCK_CHARS = 0
MAX_COST = 300_000          # characters * (8 + `.discard(` calls); measured in the layer doc
_KEEP = re.compile(r"#\s*keep\b", re.I)
_fold = sf.make_transform("discard", "set")


def _rebinds_set(tree: ast.AST) -> bool:
    """True when the block can make the name `set` mean something other than the builtin."""
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id == "set" and not isinstance(n.ctx, ast.Load):
            return True
        if isinstance(n, ast.alias) and (n.name == "*" or (n.asname or n.name) == "set"):
            return True
        if any(getattr(n, a, None) == "set" for a in ("name", "arg", "rest")) and not isinstance(n, ast.alias):
            return True
    return False


def _marked_above(tree: ast.AST, src: str) -> bool:
    """True when a comment block directly above a discarded set's binding says `keep`."""
    discarded = {n.func.value.id for n in ast.walk(tree)
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "discard"
                 and isinstance(n.func.value, ast.Name)}
    lines = re.split(r"\r\n|\r|\n", src)          # the line breaks `ast` counts, no others
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in discarded for t in n.targets)):
            continue
        i = n.lineno - 2
        while i >= 0 and lines[i].lstrip().startswith("#"):
            if _KEEP.search(lines[i]):
                return True
            i -= 1
    return False


def _transform(src: str) -> tuple:
    if len(src) * (8 + src.count(".discard(")) > MAX_COST:
        return src, 0, {"too_costly": 1}
    new, edits, skipped = _fold(src)
    if not edits:
        return new, edits, skipped
    why = ""
    if new.count("set()") > src.count("set()") and _rebinds_set(ast.parse(src)):
        why = "shadowed_set"
    elif _KEEP.search(src) and _marked_above(ast.parse(src), src):
        why = "keep"
    if why:
        return src, 0, {**skipped, why: skipped.get(why, 0) + 1}
    return new, edits, skipped


_layer = cl.CodeLayer(LAYER, _transform, needles=(".discard(",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
