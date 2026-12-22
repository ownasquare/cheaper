"""attribution_value: the ONE place that turns estimated token counts into a dollar interval (design 7.1).

WHAT IT DOES
------------
The attribution tables store TOKENS (estimated avoided, by token class, and billed tokens). Dollars are derived at read time,
at the catalog rates in force on the row's own day, exactly as the routing dollars already are. `value_interval` returns
`{"lo", "hi", "status"}` for one stratum (one served model, one day, one token class):

  class in_tok     lo = est x min(cache-read rate, input rate)        the tokens would mostly have been cache reads
                   hi = est x max(input, cache-write 5m, cache-write 1h rate; long-context sheet too if the model has one)
                   `hi` is the most generous plausible rate, not the most likely one.
  class out_tok    lo = hi = est x output rate   (an avoided output token could only have been billed as output)
  class cache_read lo = hi = est x cache-read rate
                   (for a model with a long-context sheet the ledger prices a row on that sheet once the ROW's own tokens
                   pass the threshold, and a stratum is a sum of rows, so those two classes become an interval over the
                   base and long-context sheets for such a model; the catalog-wide test counts both cases)
  a basis that stores its own dollars (`cliff_counterfactual`, the resize layer's net figure) reads that figure:
                   lo = hi = stored_dollars
  a missing rate (an unknown model, a bad day, an unusable token count) makes the stratum `unpriceable`:
                   lo = hi = None. NEVER zero: unknown stays unknown.

Headlines and "keep" use `lo`; sunset decisions use `hi`, so a feature is called useless only when it is useless under the
most generous valuation. Estimates are never summed across features and never added to routing savings.

WHAT `pricing` ACTUALLY HAS (READ, not assumed)
-----------------------------------------------
`pricing.rates_for(entry)` returns dollars per MILLION tokens under the keys `in`, `out`, `cacheRead`, `cacheWrite` (the
5-minute write) and `cacheWrite1h`. A missing cache rate is back-filled from the SAME model's input rate (cache read and 5m
write from `in`, the 1h write from the 5m write), so "missing rate" in practice means `resolve_model(model, day)` is None.
`resolve_model` applies a dated promotional window for the day passed, so the day is part of the answer; a bad or missing
day is NEVER read as today here. The design flagged the cache-write keys UNVERIFIED; they are present and verified by
`pricing.py`'s own self-check (Opus 5: read 0.5, 5m write 6.25, 1h write 10 per million).

PARITY WITH THE LEDGER
----------------------
`Metrics.record_layer_event` values a stored row with `pricing.cost_of_model(model, at=day, <class kwarg>=avoided)`: class
`cache_read` at the cache-read rate, `out_tok` (alias `output`) at the output rate, anything else at the fresh input rate, and
`cost_of_model` picks the long-context sheet from the row's own token count. This module mirrors that mapping and the same
arithmetic order, so `invariant_ok` can assert the design's R8: for class in_tok on a non-stored-dollar basis
`lo <= stored <= hi`; for cache_read, out_tok and stored-dollar bases `lo = hi = stored`. Because a stratum sums many rows,
`hi` also covers the long-context sheet whenever the model has one. Speed SKUs and service tiers are not read (the ledger does
not apply them either).

Pure: stdlib plus `pricing`; no file, database, header or environment is read here.
"""

from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Any, Optional

import pricing

# Bases whose stored dollars ARE the layer's own figure (a repricing, not tokens at one rate). A test ties this tuple to
# `more_layers.BASIS_RESIZE`, because this module cannot import the layer stage.
STORED_DOLLAR_BASES = ("cliff_counterfactual",)
TOKEN_CLASSES = ("in_tok", "out_tok", "cache_read")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_REL_TOL = 1e-9


def _unpriced() -> dict:
    return {"lo": None, "hi": None, "status": "unpriceable"}


def normalize_class(token_class: Any) -> str:
    """The rate class the ledger would use: `cache_read`, `out_tok` (alias `output`), anything else `in_tok`."""
    if token_class == "cache_read":
        return "cache_read"
    if token_class in ("out_tok", "output"):
        return "out_tok"
    return "in_tok"


def _valid_day(day: Any) -> bool:
    if not isinstance(day, str) or not _DAY.fullmatch(day):
        return False
    try:
        return datetime.strptime(day, "%Y-%m-%d").strftime("%Y-%m-%d") == day
    except ValueError:
        return False


def _tokens(x: Any) -> Optional[float]:
    """A finite non-negative token count, or None. Booleans and strings are not counts."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    try:
        v = float(x)
    except (OverflowError, ValueError):
        return None
    return v if math.isfinite(v) and v >= 0.0 else None


def _money(x: Any) -> Optional[float]:
    """A stored dollar figure: finite and at least 0 (the same test the ledger applies), else None."""
    v = _tokens(x)
    return v


def rate_sheets(model: Any, day: Any) -> Optional[list]:
    """The rate sheets that can apply to `model` on `day`: the base sheet, plus the long-context sheet when the model has
    one. None when the model has no published price on that day. Never raises."""
    if not isinstance(model, str) or not model or not _valid_day(day):
        return None
    try:
        entry = pricing.resolve_model(model, day)
        if not entry:
            return None
        sheets = [pricing.rates_for(entry, input_tokens=0.0)]
        lc = entry.get("longContext")
        if isinstance(lc, dict) and isinstance(lc.get("over"), int) and not isinstance(lc.get("over"), bool):
            sheets.append(pricing.rates_for(entry, input_tokens=float(lc["over"]) + 1.0))
        return [s for s in sheets if s] or None
    except Exception:
        return None


def value_interval(model: Any, day: Any, token_class: Any, est_tokens: Any, stored_dollars: Any = None,
                   basis: Any = None) -> dict:
    """Dollar interval for `est_tokens` of `token_class` on the served `model` on `day` (YYYY-MM-DD).

    Returns `{"lo": float|None, "hi": float|None, "status": "ok"|"unpriceable"}`; never raises. A basis that stores its own
    dollars (`STORED_DOLLAR_BASES`) reads `stored_dollars` as `lo = hi`; with no usable stored figure it is unpriceable."""
    try:
        if isinstance(basis, str) and basis in STORED_DOLLAR_BASES:
            usd = _money(stored_dollars)
            return _unpriced() if usd is None else {"lo": usd, "hi": usd, "status": "ok"}
        est = _tokens(est_tokens)
        sheets = rate_sheets(model, day)
        if est is None or sheets is None:
            return _unpriced()
        cls = normalize_class(token_class)
        if cls == "cache_read":
            rates = [s["cacheRead"] for s in sheets]
            lo_rate, hi_rate = min(rates), max(rates)
        elif cls == "out_tok":
            rates = [s["out"] for s in sheets]
            lo_rate, hi_rate = min(rates), max(rates)
        else:
            lo_rate = min(min(s["cacheRead"], s["in"]) for s in sheets)
            hi_rate = max(max(s["in"], s["cacheWrite"], s["cacheWrite1h"]) for s in sheets)
        return {"lo": (est / 1e6) * lo_rate, "hi": (est / 1e6) * hi_rate, "status": "ok"}
    except Exception:
        return _unpriced()


def invariant_ok(model: Any, day: Any, token_class: Any, est_tokens: Any, stored_dollars: Any, basis: Any = None) -> bool:
    """Design R8 for one stored row: class in_tok on a non-stored-dollar basis needs `lo <= stored <= hi`; cache_read,
    out_tok and stored-dollar bases need `lo = hi = stored`. A row the ledger could not price (stored is None) agrees only
    with an unpriceable interval; exactly one of the two missing is a violation."""
    iv = value_interval(model, day, token_class, est_tokens, stored_dollars, basis)
    stored = None if stored_dollars is None else _money(stored_dollars)
    if iv["status"] != "ok" or stored is None:
        return iv["status"] != "ok" and stored is None
    tol = _REL_TOL * max(1.0, abs(stored))
    stored_basis = isinstance(basis, str) and basis in STORED_DOLLAR_BASES
    sheets = None if stored_basis else rate_sheets(model, day)
    exact = stored_basis or (normalize_class(token_class) != "in_tok" and sheets is not None and len(sheets) == 1)
    if exact:
        return abs(iv["lo"] - stored) <= tol and abs(iv["hi"] - stored) <= tol
    return iv["lo"] - tol <= stored <= iv["hi"] + tol


def sum_intervals(intervals: Any) -> dict:
    """Add the intervals of several strata of ONE feature in ONE window: `{"lo", "hi", "unpriced"}`. An unpriceable stratum
    adds nothing and is counted in `unpriced`, so a total is never a silent under-count; a total of no priceable stratum is
    None, not zero. Never sum the result across features."""
    lo = hi = 0.0
    priced = unpriced = 0
    for iv in (intervals if isinstance(intervals, (list, tuple)) else []):
        ok = isinstance(iv, dict) and iv.get("status") == "ok" and _tokens(iv.get("lo")) is not None \
            and _tokens(iv.get("hi")) is not None
        if ok:
            lo += iv["lo"]
            hi += iv["hi"]
            priced += 1
        else:
            unpriced += 1
    return {"lo": lo if priced else None, "hi": hi if priced else None, "unpriced": unpriced}


def spend_fraction(lo_hi_total: Any, billed_dollars: Any) -> dict:
    """`{"lo", "hi"}` as shares of the billed spend of the same successful calls (design 7.1). `lo_hi_total` is a mapping with
    `lo` and `hi` or a (lo, hi) pair. Unknown stays unknown: no total, no billed spend, or a billed spend of zero gives None,
    never 0 and never a division error. A share can exceed 1 (value avoided is judged against what was still billed)."""
    out = {"lo": None, "hi": None}
    try:
        if isinstance(lo_hi_total, dict):
            pair = (lo_hi_total.get("lo"), lo_hi_total.get("hi"))
        elif isinstance(lo_hi_total, (list, tuple)) and len(lo_hi_total) == 2:
            pair = (lo_hi_total[0], lo_hi_total[1])
        else:
            return out
        billed = _tokens(billed_dollars)
        if billed is None or billed <= 0.0:
            return out
        for key, raw in zip(("lo", "hi"), pair):
            v = _tokens(raw)
            if v is not None:
                out[key] = v / billed
        return out
    except Exception:
        return {"lo": None, "hi": None}
