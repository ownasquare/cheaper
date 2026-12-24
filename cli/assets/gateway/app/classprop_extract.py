"""classprop_extract: Repeated class property extraction (spec rstrip 2, section 2).

A thin layer on `repeat_hoist.RepeatLayer`, which reads the python blocks of the whole request in order. Threshold: 3
(the first three copies stay in full). Its own detector over the shared one for this kind: a body that reads differently
in another class (own class name, zero-argument `super()`, `self.__x`) is left intact, a setter, getter or deleter
pointer says which accessor it means, and the key and request budget come from inst_extract so the added latency stays
under the spec's 200 ms. The original of a rewritten block is kept in a bounded memory-only cache (`original_of`),
never written to disk or into an event. Kill switch: CHEAPER_LAYER_CLASSPROP_EXTRACT off | shadow | on (default off),
the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-classprop-extract.md.
"""
from __future__ import annotations

import ast
import threading
from collections import OrderedDict
from typing import Optional

import code_layer as cl
import inst_extract as ie
import repeat_detect as rd

LAYER = "classprop_extract"
MIN_BLOCK_CHARS = 0
THRESHOLD = 3
ORIGINALS_MAX = 256                       # rewritten blocks whose original is held
_ACCESSORS = ("setter", "getter", "deleter")

_originals: "OrderedDict[str, Optional[str]]" = OrderedDict()
_held = 0
_lock = threading.Lock()


def _detect(tree, data, starts) -> list:
    out = []
    for cls, fn in rd._class_fns(tree):
        if rd.method_kind(fn) != "property":
            continue
        kind = next((d.attr for d in fn.decorator_list
                     if isinstance(d, ast.Attribute) and d.attr in _ACCESSORS), "")
        label = "%s.%s" % (cls.name, fn.name) + (" " + kind if kind else "")
        c = rd._fn_cand(fn, ("m", ie._key(fn, cls.name, rd._recv(fn))), label, data, starts)
        if c is not None:
            if rd._class_specific(fn, cls.name):
                c.skip = "class_specific"
            out.append(c)
    return out


def _remember(new: str, old: str) -> None:
    global _held
    with _lock:
        if new in _originals:
            prev = _originals.pop(new)
            _held -= len(new) + len(prev or "")
            if prev != old:
                old = None                 # two blocks share this rewrite: answer neither
        _originals[new] = old
        _held += len(new) + len(old or "")
        while _originals and (len(_originals) > ORIGINALS_MAX or _held > cl.MEMO_CHARS):
            k, v = _originals.popitem(last=False)
            _held -= len(k) + len(v or "")


def original_of(rewritten_block: str) -> Optional[str]:
    """The block as the caller sent it, or None when unknown, evicted, or two blocks share that rewrite."""
    with _lock:
        return _originals.get(rewritten_block)


class _Layer(ie._BudgetedLayer):
    def _plan(self, codes: list) -> tuple:
        plan = super()._plan(codes)
        for old, new in zip(codes, plan[0]):
            if new is not None:
                _remember(new, old)
        return plan

    def clear_memo(self) -> None:
        global _held
        super().clear_memo()
        with _lock:
            _originals.clear()
            _held = 0


_layer = _Layer(LAYER, _detect, threshold=THRESHOLD, needles=("property", "setter", "getter", "deleter"))

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
