"""clear_collapse: local repeated list-clear collapsing (spec clear set section 1; rstrip set section 4).

The sequence engine is `seq_fold.make_transform("clear", "list", dead=True)`, run by the shared `code_layer.CodeLayer`.
This module adds what the spec asks beyond it, without editing either shared engine:

* SINGLE CONSTRUCTION. `name = <list literal or list()>` followed directly by pure list calls including three or
  more `.clear()` becomes `name = [...]`. Only when the binding is the statement right before: rebinding anywhere
  else would leave an alias (`y = name`) holding the old object, so there the engine's dead-drop stays.
* MARKED. A `# keep` comment anywhere in the block skips the whole block, including one on the binding line.
* COST CAP. The engine re-parses the whole block once per edit, so large blocks with many runs are skipped.
* ORIGINALS. The original of every rewritten block is held in a bounded in-memory cache (never on disk).

Sequences shorter than three clears are never touched. Kill switch: CHEAPER_LAYER_CLEAR_COLLAPSE off | shadow | on
(default off), the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE.
Doc: docs/infra-savings/2026-12-21-clear-collapse.md.
"""
from __future__ import annotations

import ast
import hashlib
import re
import threading
from collections import OrderedDict
from typing import Optional

import code_layer as cl
import seq_fold as sf

LAYER = "clear_collapse"
MIN_BLOCK_CHARS = 0
COST_LIMIT = 50_000           # work units per text (see _cost); keeps the added time under the 200 ms budget
_OP_CALLS = (".append(", ".insert(", ".extend(")
_KEEP = re.compile(r"#\s*keep\b", re.I)
_engine = sf.make_transform("clear", "list", dead=True)
_OPS = frozenset(sf.DEAD["list"])


def _cost(src: str) -> int:
    """Work units for one block: the engine re-parses it once per edit, and rescans a run of additions from
    every statement of it, so both terms grow faster than the block. 0 when the block is never transformed."""
    clears = src.count(".clear(")
    if clears < sf.MIN_RUN:
        return 0
    ops = sum(src.count(op) for op in _OP_CALLS)
    return len(src) * max(1, clears // sf.MIN_RUN) + ops * ops // 3


def _plan_construction(c, lst: list, i: int) -> Optional[tuple]:
    """A plan folding `lst[i] = <fresh list>` and the pure list calls after it into one assignment, else None."""
    first = lst[i]
    name = sf._target(first)
    if name is None or not sf._init_ok(first.value, "list", c.shadowed):
        return None
    j, clears = i + 1, 0
    while j < len(lst):
        g = sf._call_on(lst[j])
        if not g or g[0] != name or g[1] not in _OPS or not sf._args_ok(g[1], g[2]):
            break
        clears += g[1] == "clear"
        j += 1
    if clears < sf.MIN_RUN or clears == j - i - 1:        # pure-clear runs are the engine's own fold
        return None
    if not sf._only_kind_bindings(c.tree, name, "list", c.shadowed):
        return None
    lo, hi, why = sf._region(c.data, c.starts, lst[i:j])
    if why:
        return None                                      # the engine counts the reason
    try:
        value = sf._execute(lst[i:j], name)
        text = sf._render(value)
        if text is None or type(value) is not list or eval(text, {"__builtins__": dict(sf._SAFE)}) != value:
            return None
    except Exception:
        return None
    indent = c.data[c.starts[first.lineno - 1]:sf._off(c.starts, first.lineno, first.col_offset)]
    new = indent + (name + " = " + text).encode("utf-8") + sf._term(c.data[lo:hi])
    if len(new) >= hi - lo:
        return None
    plan = (lo, hi, new, lst, i, j, ast.parse(name + " = " + text).body)
    return (plan, j - i) if sf._verify(c, plan) else None


def _construct(src: str) -> tuple:
    """`(new_src, edits)` for the single-construction folds alone."""
    c = sf._Ctx(src, "clear", "list", _OPS, "clear", True)
    plans = []
    for lst in sf._stmt_lists(c.tree):
        i = 0
        while i < len(lst):
            got = _plan_construction(c, lst, i)
            if got is None:
                i += 1
                continue
            plans.append(got[0])
            i += got[1]
    buf = bytearray(c.data)
    for lo, hi, new, *_ in sorted(plans, key=lambda p: p[0], reverse=True):
        buf[lo:hi] = new
    return bytes(buf).decode("utf-8"), len(plans)


def transform(src: str) -> tuple:
    """`src -> (new_src, edits, skipped)`."""
    clears = src.count(".clear(")
    if clears < sf.MIN_RUN:
        return src, 0, {"short_run": 1} if clears else {}
    if _KEEP.search(src):
        return src, 0, {"keep": 1}
    if _cost(src) > COST_LIMIT:
        return src, 0, {"too_costly": 1}
    built, edits = _construct(src)
    text, more, skipped = _engine(built)
    return text, edits + more, skipped


class _Layer(cl.CodeLayer):
    """CodeLayer plus the original of each rewritten block, in memory only."""

    def __init__(self) -> None:
        super().__init__(LAYER, transform, needles=(".clear(",), min_block_chars=MIN_BLOCK_CHARS, version="2")
        self._originals: "OrderedDict[str, str]" = OrderedDict()
        self._originals_chars = 0
        self._originals_lock = threading.Lock()

    @staticmethod
    def _key(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()

    def process_text(self, text):
        """The cap covers every python fence of one text together, so it stays a pure function of the text."""
        if isinstance(text, str) and ".clear(" in text:
            total = sum(_cost(m.group("code")) for m in cl._FENCE.finditer(text)
                        if m.group("lang").lower() in cl.PY_LANGS)
            if total > COST_LIMIT:
                return cl.Result(text, False, skipped={"too_costly": 1})
        return super().process_text(text)

    def transform_source(self, src):
        res = super().transform_source(src)
        if res.changed:
            key = self._key(res.text)
            with self._originals_lock:
                # two blocks can share one rewrite: the latest original wins
                self._originals_chars += len(src) - len(self._originals.pop(key, ""))
                self._originals[key] = src
                while self._originals and (len(self._originals) > cl.MEMO_MAX
                                           or self._originals_chars > cl.MEMO_CHARS):
                    self._originals_chars -= len(self._originals.popitem(last=False)[1])
        return res

    def original_of(self, rewritten: str) -> Optional[str]:
        """The block that was rewritten into `rewritten`, or None once evicted or never seen."""
        with self._originals_lock:
            return self._originals.get(self._key(rewritten))

    def clear_memo(self) -> None:
        super().clear_memo()
        with self._originals_lock:
            self._originals.clear()
            self._originals_chars = 0


_layer = _Layer()

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
original_of = _layer.original_of
clear_memo = _layer.clear_memo
