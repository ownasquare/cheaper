"""The payload behind ``GET /analytics/v1``: savings-versus-cost views for the dashboard.

PURE and READ-ONLY. ``build`` aggregates rows it is handed; ``collect`` only reads them.
Nothing here writes to the ledger: the route is a GET the dashboard refreshes every minute,
and a read that mutated would inflate the numbers it displays.

WHERE THE DOLLARS COME FROM
---------------------------
Rows come from ``Metrics.logs``, which prices BOTH legs of every call at the row's own
local day: ``original_cost`` is what the REQUESTED model would have cost, ``actual_cost``
is what the SERVED model cost. This module prices nothing itself. A row with ``savings``
None is one ``logs`` already refused to price (provider reported no usage, non-2xx status,
model not in the catalog, undatable, cold-cache switch) and is excluded and COUNTED, never
emitted as $0: zero is a measured result and "no claim" is not.

That is, row for row, the population ``Metrics.summary`` prices into ``dollars``, which is
what the Money card shows (it keys on the same ``row_is_priceable`` /
``cache_state_indeterminate`` rules). So the waterfall's total reconciles with the card
until the ledger passes ``summary``'s 5,000-row window; this route reads up to READ_CAP.

MEASURED vs INFERRED
--------------------
``usage_source == 'estimate'`` rows (the gateway had to guess the tokens) are excluded.
Rows with an UNRECORDED usage source (legacy, ``''``) are priced, exactly as ``summary``
prices them and labels them ``unmeasured`` in ``measurement.dollars_basis``. The contract
has no field that could carry that label, so this route cannot say it; the label lives on
/metrics. The doc records this as an owner decision.

EFFORT
------
The effort here is what the CALLER REQUESTED, as stored (``none|low|medium|high``;
``normalize_effort`` already folded xhigh/max into high at write time). The effort the
router applied is not persisted. ``requested_effort`` NULL (a row written before the
column existed) is "not recorded", which is not "asked for none": such rows stay in the
waterfall and are left out of the effort lists, and counted. ``effortLevel`` is never null
here: null means "this vendor has no effort knob", and the repo has no registry that says
so (that knowledge is per MODEL, spread over six fingerprint modules with different
shapes), so the claim is not made.

WHAT IS NOT HERE
----------------
``tierReadiness`` is omitted: no readiness score exists in the gateway and none is
invented. An absent key means "this gateway does not report it"; ``[]`` means "reported,
nothing yet", and the two are never conflated.
"""

from __future__ import annotations

import math

import pricing

MAX_RECORDS = 500          # per list: the page drops any further
MAX_MODEL_ID = 80          # the page's anStr(modelId) limit
MAX_FAMILY = 40            # the page's anStr(vendorFamily, 40) limit
READ_CAP = 20_000          # newest rows read; matches reporting.COUNT_CAP
PAGE = 1000                # Metrics.logs clamps its page size to this
EFFORT_LEVELS = ("none", "low", "medium", "high")
_RANK = {lvl: i for i, lvl in enumerate(EFFORT_LEVELS)}


def collect(metrics_obj, cap: int = READ_CAP):
    """The newest ``cap`` ledger rows, priced, effort included. Returns (rows, truncated).

    Pages by OFFSET, so a call recorded between two pages shifts every later window by one
    and would be read twice. ``total`` is re-read on every page; if it moved, the whole
    read is retried (three attempts), and the last attempt is returned as is.
    """
    rows, truncated = [], False
    for _ in range(3):
        rows, offset, first_total, stable = [], 0, None, True
        while len(rows) < cap:
            page = metrics_obj.logs(limit=PAGE, offset=offset, session=None,
                                    include_effort=True)
            total = page.get("total") or 0
            first_total = total if first_total is None else first_total
            stable = stable and total == first_total
            got = page.get("rows") or []
            if not got:
                break
            rows.extend(got)
            offset += len(got)
            if offset >= total:
                break
        truncated = (first_total or 0) > len(rows)
        if stable:
            break
    return rows[:cap], truncated


def _num(v):
    """A finite, non-negative float, or None."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) and f >= 0 else None


def _level(v):
    s = v.strip().lower() if isinstance(v, str) else ""
    return s if s in _RANK else None


def _r6(x: float) -> float:
    return round(x, 6)


def build(rows, truncated: bool = False):
    """``(payload, stats)`` for ``rows`` shaped like ``Metrics.logs`` rows.

    ``payload`` is exactly the contract: ``waterfall`` and ``effortBreakdown``, no other
    key, no other record field. ``stats`` is what the payload cannot carry.
    """
    excluded: dict = {}
    effort_not_recorded = 0
    priced = 0
    by_model: dict = {}

    def refuse(why):
        excluded[why] = excluded.get(why, 0) + 1

    for r in rows:
        if r.get("savings") is None:
            refuse(r.get("unpriced_reason") or "unpriced")
            continue
        actual, cf = _num(r.get("actual_cost")), _num(r.get("original_cost"))
        if actual is None or cf is None:
            refuse("invalid_cost")
            continue
        served = (r.get("routed_model") or "").strip()
        if not served or len(served) > MAX_MODEL_ID:
            refuse("unrepresentable_model_id")
            continue
        family = pricing.detect_family(served)
        if not family or len(family) > MAX_FAMILY:
            refuse("no_vendor_family")
            continue
        priced += 1
        lvl = _level(r.get("requested_effort"))
        if lvl is None:
            effort_not_recorded += 1
        m = by_model.setdefault(served, {"family": family, "act": [], "cf": [], "lv": {}})
        m["act"].append(actual)
        m["cf"].append(cf)
        if lvl is not None:
            m["lv"].setdefault(lvl, []).append((actual, cf))

    waterfall, effort_acc = [], {}
    for model, m in by_model.items():
        act, cfs = _r6(math.fsum(m["act"])), _r6(math.fsum(m["cf"]))
        top_lvl = top_sav = None
        if m["lv"]:
            sav = {lv: math.fsum(c - a for a, c in pairs) for lv, pairs in m["lv"].items()}
            top_lvl = max(sav, key=lambda lv: (_r6(sav[lv]), _RANK[lv]))
            top_sav = _r6(sav[top_lvl])
        waterfall.append({"modelId": model, "vendorFamily": m["family"],
                          "actualCost": act, "counterfactualCost": cfs,
                          "savings": _r6(cfs - act),
                          "topEffortLevel": top_lvl, "topSaving": top_sav})
        for lv, pairs in m["lv"].items():
            e = effort_acc.setdefault((m["family"], lv), {"sp": [], "sv": [], "n": 0})
            e["sp"].extend(a for a, _ in pairs)
            e["sv"].extend(c - a for a, c in pairs)
            e["n"] += len(pairs)

    waterfall.sort(key=lambda w: (-w["savings"], w["modelId"]))
    effort = [{"vendorFamily": fam, "effortLevel": lv, "spend": _r6(math.fsum(e["sp"])),
               "savings": _r6(math.fsum(e["sv"])), "callCount": e["n"]}
              for (fam, lv), e in sorted(effort_acc.items(),
                                         key=lambda kv: (kv[0][0], _RANK[kv[0][1]]))]
    dropped = {"waterfall": max(0, len(waterfall) - MAX_RECORDS),
               "effortBreakdown": max(0, len(effort) - MAX_RECORDS)}
    payload = {"waterfall": waterfall[:MAX_RECORDS], "effortBreakdown": effort[:MAX_RECORDS]}
    return payload, {"rows_read": len(rows), "priced": priced, "excluded": excluded,
                     "effort_not_recorded": effort_not_recorded, "truncated": bool(truncated),
                     "records_dropped_by_cap": dropped}


def coverage_header(stats: dict) -> str:
    """The one non-contract thing the route says, in a response HEADER so the JSON body is
    exactly the contract: how many rows were priced, which were refused and why, and
    whether the read stopped at READ_CAP."""
    ex = ",".join("%s:%d" % (k, n) for k, n in sorted(stats["excluded"].items())) or "none"
    return "priced=%d; excluded=%s; truncated=%d" % (
        stats["priced"], ex, 1 if stats["truncated"] else 0)
