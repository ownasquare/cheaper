"""Net-negative detection for infrastructure layers (readiness gap G02).

A layer that rewrites bytes inside the provider's cached prefix can show a positive "saved" figure
while the provider bill goes UP: the next call re-writes the prefix as a cache write instead of
reading it back. The ledger books only what a layer says it saved (`layer_events.dollars_avoided`),
never what its change cost, so nothing could notice. This reads what the ledger already holds and
asks the one question that can: do the calls a layer fired on pay more per input token than the
calls no layer touched, on the same model, by more than the layer says it saved?

WHAT IT IS, AND IS NOT. It is OBSERVATIONAL: the two groups are not randomised, so a flag is a
reason to look (and a reason to switch the layer to shadow), not proof of cause. It reads only
the local SQLite file, read-only, and never a prompt or a response: token counts, prices, ids.
Rows it cannot price (an unknown model) or cannot trust (no body-reported usage, a non-2xx status)
are left out and counted, never guessed.

THE ARITHMETIC (per layer and model, "fresh-input-equivalent" tokens):
    units(call)  = in + w_cr*cache_read + w_c5*cache_create_5m + w_c1*cache_create_1h
    rel(group)   = sum(units) / sum(in + cache_read + cache_create_5m + cache_create_1h)
    excess       = max(0, rel(applied) - rel(baseline)) * input_tokens(applied)
    collateral$  = excess * the model's fresh input rate
    net$         = booked dollars_avoided - collateral$
`w_*` are the model's own cache-read / write rates divided by its fresh input rate, read from the
price catalog (or injected), so no multiplier is hard-coded here. A layer is `net_negative_suspect`
when it has enough calls on both sides and `net$ < 0`; fewer calls is `insufficient_data`.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Callable, Optional

MIN_CALLS = 30           # applied calls a layer needs before it can be judged
MIN_BASELINE = 30        # untouched calls (same model) needed to compare against
MIN_MODEL_BASELINE = 5   # a model with fewer untouched calls than this is not compared at all

_OK_ROW = ("d.usage_source = 'body' AND d.status BETWEEN 200 AND 299 "
           "AND d.in_tokens IS NOT NULL")

_APPLIED_SQL = f"""
SELECT e.layer, d.model, COUNT(*) AS n,
       SUM(d.in_tokens), SUM(COALESCE(d.cache_read,0)),
       SUM(COALESCE(d.cache_create_5m,0)), SUM(COALESCE(d.cache_create_1h,0)),
       SUM(COALESCE(e.dollars_avoided,0)), SUM(e.dollars_avoided IS NULL)
FROM layer_events e JOIN decisions d ON d.request_id = e.request_id
WHERE e.tokens_avoided > 0 AND e.request_id IS NOT NULL AND {_OK_ROW} {{since}}
GROUP BY e.layer, d.model
"""

_BASE_SQL = f"""
SELECT d.model, COUNT(*) AS n,
       SUM(d.in_tokens), SUM(COALESCE(d.cache_read,0)),
       SUM(COALESCE(d.cache_create_5m,0)), SUM(COALESCE(d.cache_create_1h,0))
FROM decisions d
WHERE {_OK_ROW} AND d.request_id IS NOT NULL {{since}}
  AND NOT EXISTS (SELECT 1 FROM layer_events e
                  WHERE e.request_id = d.request_id AND e.tokens_avoided > 0)
GROUP BY d.model
"""


def default_rates(model: str) -> Optional[dict]:
    """{'fresh': $/token, 'cr': x, 'c5': x, 'c1': x} for a model from the price catalog, or None."""
    try:
        import pricing
        n = 100000.0
        fresh = pricing.cost_of_model(model, in_tok=n)
        cr = pricing.cost_of_model(model, cache_read=n)
        c5 = pricing.cost_of_model(model, cache_create_5m=n)
        c1 = pricing.cost_of_model(model, cache_create_1h=n)
    except Exception:
        return None
    if not fresh or cr is None or c5 is None or c1 is None:
        return None
    return {"fresh": fresh / n, "cr": cr / fresh, "c5": c5 / fresh, "c1": c1 / fresh}


def _units(in_, cr, c5, c1, w) -> float:
    return in_ + w["cr"] * cr + w["c5"] * c5 + w["c1"] * c1


def net_report(db_path: str, *, rates: Optional[Callable[[str], Optional[dict]]] = None,
               min_calls: int = MIN_CALLS, min_baseline: int = MIN_BASELINE,
               since_ts: Optional[float] = None) -> dict:
    """Per-layer net-negative verdicts from the local ledger. Never raises: a database that
    cannot be read (absent, no layer table) answers `available: false` and says why."""
    rates = rates or default_rates
    since = ""
    params: tuple = ()
    if since_ts is not None:
        since = "AND d.ts >= ?"
        params = (float(since_ts),)
    try:
        uri = Path(db_path).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=5)) as c:
            applied = c.execute(_APPLIED_SQL.format(since=since), params).fetchall()
            base = c.execute(_BASE_SQL.format(since=since), params).fetchall()
    except (sqlite3.Error, OSError, ValueError) as e:
        return {"available": False, "reason": "ledger not readable: " + type(e).__name__, "layers": []}

    base_by_model = {m: (n, i or 0, cr or 0, c5 or 0, c1 or 0) for m, n, i, cr, c5, c1 in base}
    cache: dict = {}

    def rate(model):
        if model not in cache:
            try:
                cache[model] = rates(model) if model else None
            except Exception:
                cache[model] = None
        return cache[model]

    layers: dict = {}
    for layer, model, n, i, cr, c5, c1, booked, unpriced in applied:
        i, cr, c5, c1 = i or 0, cr or 0, c5 or 0, c1 or 0
        L = layers.setdefault(layer, {
            "layer": layer, "calls": 0, "baseline_calls": 0, "booked_dollars": 0.0,
            "booked_unpriced_events": 0, "collateral_dollars": 0.0, "skipped_calls": 0,
            "_units_a": 0.0, "_total_a": 0.0, "_units_b": 0.0, "_total_b": 0.0})
        L["booked_dollars"] += float(booked or 0)
        L["booked_unpriced_events"] += int(unpriced or 0)
        w = rate(model)
        b = base_by_model.get(model)
        if w is None or b is None or b[0] < MIN_MODEL_BASELINE:
            L["skipped_calls"] += n          # no price, or nothing untouched to compare against
            continue
        total_a = i + cr + c5 + c1
        total_b = b[1] + b[2] + b[3] + b[4]
        if total_a <= 0 or total_b <= 0:
            L["skipped_calls"] += n
            continue
        ua, ub = _units(i, cr, c5, c1, w), _units(b[1], b[2], b[3], b[4], w)
        excess = max(0.0, ua / total_a - ub / total_b) * total_a
        L["collateral_dollars"] += excess * w["fresh"]
        L["calls"] += n
        L["baseline_calls"] += b[0]
        L["_units_a"] += ua; L["_total_a"] += total_a
        L["_units_b"] += ub; L["_total_b"] += total_b

    out = []
    for name in sorted(layers):
        L = layers[name]
        L["net_dollars"] = L["booked_dollars"] - L["collateral_dollars"]
        L["relative_input_cost_applied"] = (L["_units_a"] / L["_total_a"]) if L["_total_a"] else None
        L["relative_input_cost_baseline"] = (L["_units_b"] / L["_total_b"]) if L["_total_b"] else None
        for k in ("_units_a", "_total_a", "_units_b", "_total_b"):
            del L[k]
        if L["calls"] < min_calls or L["baseline_calls"] < min_baseline:
            L["verdict"] = "insufficient_data"
        elif L["net_dollars"] < 0:
            L["verdict"] = "net_negative_suspect"
        else:
            L["verdict"] = "ok"
        out.append(L)
    return {
        "available": True,
        "basis": "observational: calls a layer fired on versus calls no layer touched, same model, "
                 "body-reported usage only; a flag is a reason to look, not proof of cause",
        "min_calls": min_calls, "min_baseline": min_baseline,
        "layers": out,
    }
