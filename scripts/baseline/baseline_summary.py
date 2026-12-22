"""Report helpers over a bundle: cache split per arm, the A1/A2 instrument check, intention to treat, and the re-run rule.

Intention to treat (docs/attribution/baseline-protocol.md): every STARTED run counts; a run aborted at the cap or killed stays in the
report as aborted; an incomplete block (an arm missing) is dropped WHOLE, never patched; an infrastructure re-run is allowed only
for a listed code and appends a NEW row (`<run_id>.rN`, `attempt` N+1, the same seed) beside the original, which stays and carries its `infra_code`.
"""
from __future__ import annotations

TOKEN_KEYS = ("in", "out", "cache_read", "cache_c5", "cache_c1")
RERUN_CODES = ("infra_gateway_start", "infra_connection", "infra_provider_5xx")      # the only reasons a run may be repeated
CACHE_SHARE_TOL = 0.05                                                               # assumed default, pre-registered in the manifest


def arm_cache_summary(rows) -> dict:
    """Per arm: provider-reported fresh input, cache read, cache write (5m + 1h), output, and the cache-read share of all input."""
    out: dict = {}
    for r in rows:
        a = out.setdefault(r["arm"], {"runs": 0, "calls": 0, "fresh_in": 0, "cache_read": 0, "cache_write": 0, "out": 0})
        t = r["tokens"]
        a["runs"] += 1
        a["calls"] += r["n_calls"]
        a["fresh_in"] += t["in"]
        a["cache_read"] += t["cache_read"]
        a["cache_write"] += t["cache_c5"] + t["cache_c1"]
        a["out"] += t["out"]
    for a in out.values():
        total = a["fresh_in"] + a["cache_read"] + a["cache_write"]
        a["cache_read_share"] = round(a["cache_read"] / total, 6) if total else 0.0
    return out


def instrument_check(rows, tol: float = CACHE_SHARE_TOL) -> dict:
    """A1 and A2 differ only in a label: their cache-read shares must agree within `tol`, else the instrument is invalid."""
    s = arm_cache_summary(rows)
    if "A1" not in s or "A2" not in s:
        return {"instrument_invalid": True, "why": "A1 or A2 has no runs", "tolerance": tol}
    d = abs(s["A1"]["cache_read_share"] - s["A2"]["cache_read_share"])
    return {"instrument_invalid": d > tol, "a1_share": s["A1"]["cache_read_share"], "a2_share": s["A2"]["cache_read_share"], "diff": round(d, 6), "tolerance": tol}


def complete_blocks(rows, arm_names) -> list:
    """Block ids in which EVERY arm has a finished run (exit_status ok). Any other block is dropped whole."""
    seen: dict = {}
    for r in sorted(rows, key=lambda x: x.get("attempt", 1)):        # the LAST attempt of an arm in a block decides
        seen.setdefault(r["block"], {})[r["arm"]] = r["exit_status"]
    return sorted(b for b, arms in seen.items() if set(arms) == set(arm_names) and all(v == "ok" for v in arms.values()))


def rerun_allowed(row: dict) -> bool:
    """True only for an errored run whose recorded `infra_code` is one of RERUN_CODES. An ok run, an aborted run and any other error never are."""
    return row.get("exit_status") == "error" and row.get("infra_code") in RERUN_CODES


def itt_counts(rows) -> dict:
    """Every started run counts, whatever happened to it."""
    c = {"started": len(rows), "ok": 0, "aborted_cap": 0, "error": 0, "rerun_rows": sum(1 for r in rows if r.get("attempt", 1) > 1)}
    for r in rows:
        c[r["exit_status"]] = c.get(r["exit_status"], 0) + 1
    return c
