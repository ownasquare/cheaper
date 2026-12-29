"""attribution_report: the read side of per-feature evidence. READ-ONLY: it only SELECTs; nothing here writes.

Every figure it prints reconciles to what the gateway already shows (design 9.4): savings are read through the SAME
SQL as `GET /api/v1/layers` (`Metrics._LAYER_AGG_SQL`, one expression, so the two cannot drift), exposure comes from
`call_attr`, and nothing is summed across features or added to routing savings (the response has no total key and a
test scans for one).

Window grammar: `all` (default), `7d`, `30d`, `90d` (aligned to local days), or `from`/`to` as YYYY-MM-DD (local
midnight) or epoch seconds. Savings are windowed by the ledger row's own `ts` (booking time) and exposure by the call's
arrival, so reconciliation is asserted on `all` and on day-aligned windows only (R7).
"""
from __future__ import annotations

import datetime
import re
import time
from contextlib import closing

import attribution
import attribution_chats

ATTR_CAP = 2_000_000
CALL_COLS = ("ts", "tzo", "status", "usage_source", "harness", "harness_src", "chat", "model_req", "model_srv",
             "effort", "effort_raw", "effort_applied", "in_tok", "out_tok", "cache_read", "cache_c5", "cache_c1", "layers",
             "nlayers", "fallback", "stream", "t_headers_ms", "t_total_ms", "arm", "request_id", "v")
from attribution_window import parse_bound, window_bounds   # noqa: E402,F401 - shared grammar


def _served_clause(served, args):
    if not served:
        return None
    if served in ("opus", "sonnet", "haiku"):
        args.append("%" + served + "%")
        return "lower(model_srv) LIKE ?"
    if served == "other":
        return "(model_srv IS NOT NULL AND lower(model_srv) NOT LIKE '%opus%' AND lower(model_srv) NOT LIKE '%sonnet%' " \
               "AND lower(model_srv) NOT LIKE '%haiku%')"
    args.append(served)
    return "model_srv = ?"


def load_calls(metrics, f=None, t=None, *, harness=None, served=None, effort=None, effort_raw=None, cap=ATTR_CAP):
    """The call_attr rows in the window as dicts, oldest first, and whether the scan hit its cap."""
    where, args = ["ts >= ?", "ts < ?"], [f if f is not None else 0.0, t if t is not None else 4_102_444_800.0]
    if harness:
        where.append("harness = ?")
        args.append(harness)
    if effort:                                    # the folded vocabulary Reports and /analytics/v1 already use
        where.append("COALESCE(effort,'unknown') = ?")
        args.append(effort)
    if effort_raw:                                # the unfolded level the client sent
        where.append("COALESCE(effort_raw,'unknown') = ?")
        args.append(effort_raw)
    clause = _served_clause(served, args)
    if clause:
        where.append(clause)
    sql = "SELECT %s FROM call_attr WHERE %s ORDER BY ts LIMIT %d" % (",".join(CALL_COLS), " AND ".join(where), cap + 1)
    with closing(metrics._conn()) as c:
        rows = [dict(zip(CALL_COLS, r)) for r in c.execute(sql, args).fetchall()]
    return rows[:cap], len(rows) > cap


def _where(f, t, chats):
    where, args = [], []
    if f is not None:
        where.append("ts >= ?")
        args.append(f)
    if t is not None:
        where.append("ts < ?")
        args.append(t)
    if chats:
        where.append("(gw_req IS NULL OR gw_req NOT IN (SELECT gw_req FROM call_attr WHERE chat IN (%s)))"
                     % ",".join("?" * len(chats)))
        args.extend(sorted(chats))
    return where, args


def layer_effect(metrics, f=None, t=None, exclude_chats=None) -> dict:
    """{layer: {events, tokens_avoided, tokens_spent, dollars_avoided, events_unpriced, bases, loss_rows, token_class,
    forgotten_events, forgotten_net_tokens}} through the gateway's own aggregate (R1): the same SQL `layer_summary` runs,
    windowed on ts. Ledger rows that belong to a forgotten chat (their `gw_req` is a call of that chat) are left out and
    counted apart, so the reconciliation can name the difference instead of hiding it."""
    chats = set(exclude_chats or ())
    layers = {}
    with closing(metrics._conn()) as c:
        have_gw = "gw_req" in {r[1] for r in c.execute("PRAGMA table_info(layer_events)")}
        chats = chats if have_gw else set()
        where, args = _where(f, t, chats)
        wsql = (" WHERE " + " AND ".join(where)) if where else ""
        rows = c.execute(metrics._LAYER_AGG_SQL + wsql + " GROUP BY layer ORDER BY layer", args).fetchall()
        metrics._fold_layer_rows(rows, layers)
        loss = dict(c.execute("SELECT layer, COUNT(*) FROM layer_events WHERE tokens_spent > 0 AND tokens_avoided = 0"
                              + (" AND " + " AND ".join(where) if where else "") + " GROUP BY layer", args).fetchall())
        cls = {}
        if "token_class" in {r[1] for r in c.execute("PRAGMA table_info(layer_events)")}:
            for layer, tc, n in c.execute("SELECT layer, token_class, COUNT(*) FROM layer_events WHERE token_class "
                                          "IS NOT NULL" + (" AND " + " AND ".join(where) if where else "") +
                                          " GROUP BY layer, token_class", args).fetchall():
                if n > cls.get(layer, ("", 0))[1]:
                    cls[layer] = (tc, n)
        gone = {}
        if chats:
            w2, a2 = [], []
            if f is not None:
                w2.append("ts >= ?")
                a2.append(f)
            if t is not None:
                w2.append("ts < ?")
                a2.append(t)
            w2.append("gw_req IN (SELECT gw_req FROM call_attr WHERE chat IN (%s))" % ",".join("?" * len(chats)))
            a2.extend(sorted(chats))
            for layer, n, av, sp in c.execute("SELECT layer, COUNT(*), COALESCE(SUM(tokens_avoided),0), "
                                              "COALESCE(SUM(tokens_spent),0) FROM layer_events WHERE "
                                              + " AND ".join(w2) + " GROUP BY layer", a2).fetchall():
                gone[layer] = (int(n), int(av) - int(sp))
    for layer, v in layers.items():
        v["loss_rows"] = int(loss.get(layer, 0))
        v["token_class"] = (cls.get(layer) or ("in_tok", 0))[0]
    for layer, (n, net) in gone.items():
        v = layers.setdefault(layer, {"events": 0, "tokens_avoided": 0, "tokens_spent": 0, "dollars_avoided": None,
                                      "events_unpriced": 0, "bases": [], "loss_rows": 0, "token_class": "in_tok"})
        v["forgotten_events"], v["forgotten_net_tokens"] = n, net
    return layers


def state_history(metrics) -> dict:
    """{feature: [(ts, state, source)]} from the transition log, oldest first."""
    out = {}
    with closing(metrics._conn()) as c:
        for ts, feat, state, src in c.execute("SELECT ts, feature, state, source FROM feature_state_log "
                                              "ORDER BY feature, ts").fetchall():
            out.setdefault(feat, []).append((ts, state, src))
    return out


def coverage_block(metrics, f, t, rows, truncated) -> dict:
    """What the funnel saw, and the named gaps against the ledger (R4). Counts, never content."""
    fday = datetime.datetime.fromtimestamp(f).strftime("%Y-%m-%d") if f is not None else "0000-00-00"
    tday = datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d") if t is not None else "9999-99-99"
    with closing(metrics._conn()) as c:
        cov = c.execute("SELECT COALESCE(SUM(seen),0), COALESCE(SUM(facts),0), COALESCE(SUM(bypass),0), "
                        "COALESCE(SUM(unparsed),0), COALESCE(SUM(other_path),0), COALESCE(SUM(fallback),0), "
                        "COALESCE(SUM(truncated),0) FROM coverage_daily WHERE day >= ? AND day < ?",
                        (fday, tday)).fetchone()
        first = c.execute("SELECT MIN(ts) FROM call_attr").fetchone()[0]
        lo, hi = (f if f is not None else 0.0), (t if t is not None else 4_102_444_800.0)
        without = 0
        if first is not None:
            without = c.execute(
                "SELECT COUNT(*) FROM decisions d WHERE d.ts >= ? AND d.ts < ? AND d.ts >= ? AND "
                "(d.request_id IS NULL OR d.request_id NOT IN (SELECT request_id FROM call_attr "
                "WHERE request_id IS NOT NULL))", (lo, hi, first)).fetchone()[0]
    seen, facts, bypass, unparsed, other, fallback, trunc = cov
    w = attribution.get_writer()
    return {"calls_seen": int(facts + bypass + unparsed + other), "calls_with_attr": len(rows), "first_attr_ts": first,
            "bypass": int(bypass), "unparsed": int(unparsed), "other_path": int(other), "fallback": int(fallback),
            "truncated_calls": int(trunc), "decisions_without_attr": int(without),
            "writer": w.stats() if w is not None else {"buffered": 0, "written": 0, "dropped": 0, "failures": 0},
            "cache": {"warm": True, "rows_folded": len(rows)},
            "row_caps": {"attr_scan": ATTR_CAP, "truncated": bool(truncated)}}


# ------------------------------------------------------------------------------------------------ the features list
import attribution_classes as ac            # noqa: E402 - below the helpers they do not need
import attribution_forget as forget         # noqa: E402
import attribution_features as af           # noqa: E402
import features                             # noqa: E402
import attribution_fold as fold             # noqa: E402
import feature_verdict as fv                # noqa: E402

DEFAULT_LIMIT, MAX_LIMIT = 500, 1000
_TOTALISH = re.compile(r"(^|_)(total|sum|grand)(s|_|$)", re.I)


def has_total_key(obj) -> bool:
    """R3: no key anywhere is named like a total. A guard run on every payload and by a test."""
    if isinstance(obj, dict):
        return any(_TOTALISH.search(str(k)) and k not in ("no_total", "rows_folded", "calls_seen")
                   or has_total_key(v) for k, v in obj.items())
    if isinstance(obj, (list, tuple)):
        return any(has_total_key(v) for v in obj)
    return False


def _by_feature(cells, mode):
    out = {}
    for k, c in cells.items():
        if mode == "on" and k[1] != "o" or mode == "shadow" and k[1] != "s":
            continue
        out.setdefault(k[0], {})[k] = c
    return out


def _states():
    import features
    try:
        return {r["id"]: r for r in features.describe()["features"]}
    except Exception:                                       # noqa: BLE001 - a broken store file means no rows, not 500
        return {}


def _row_for(fid, desc, by_fid, eff, hist, now):
    d = desc.get(fid)
    cells = by_fid.get(fid, {})
    if d is not None:
        meta = {"label": d.get("label"), "group": d.get("group"), "state_now": d.get("state"),
                "source": d.get("source")}
    else:
        seen_on = any(k[1] == "o" for k in cells)
        meta = {"label": fid, "group": "Unregistered", "source": "unregistered",
                "state_now": "on" if seen_on else ("shadow" if cells else "off")}
    return af.build_row(fid, meta, cells, eff.get(fid), hist.get(fid, []), now=now)


def _reconcile(metrics, f, t, rows, folded, eff=None) -> dict:
    checks = []
    effect_gone = {k: (v.get("forgotten_events", 0), v.get("forgotten_net_tokens", 0)) for k, v in (eff or {}).items()}
    if t is None:
        ref = metrics.layer_summary(since_ts=f)["layers"]
        bad = []
        for r in rows:
            e, want = r.get("effect"), ref.get(r["id"])
            if want is None:
                continue
            got = (e or {}).get("booked_rows"), (e or {}).get("net_tokens")
            gone = effect_gone.get(r["id"], (0, 0))      # ledger rows of forgotten chats, named not hidden
            if (got[0] + gone[0], got[1] + gone[1]) != (want["events"], want["tokens_avoided"] - want["tokens_spent"]):
                bad.append(r["id"])
        checks.append({"id": "R1", "ok": not bad, "detail": bad[:5],
                       "forgotten_events": sum(v[0] for v in effect_gone.values())})
    checks.append({"id": "R9", "ok": all(fold.identity_ok(c) for c in folded["cells"].values())})
    return {"identity_checks": checks}


def features_payload(metrics, *, window="all", frm=None, to=None, tz=None, harness=None, served=None, effort=None,
                     effort_raw=None, mode="any", state=None, origin="any", rank_by="value", include=None,
                     limit=None, now=None, **_) -> dict:
    t_now = now or time.time()
    f, t = window_bounds(window, frm, to, tz, t_now)
    calls, truncated = load_calls(metrics, f, t, harness=harness, served=served, effort=effort,
                                  effort_raw=effort_raw)
    calls, forget_info = forget.apply(calls)
    gone_chats = set(forget.forgotten()["chats"])
    folded = fold.fold_rows(calls, skip_class=ac.skip_class, token_class_of=ac.token_class)
    eff, hist, desc = layer_effect(metrics, f, t, gone_chats), state_history(metrics), _states()
    by_fid = _by_feature(folded["cells"], mode)
    ids = sorted((set(desc) | set(by_fid) | set(eff)) - features.CLIENT_SIDE)
    rows = [_row_for(fid, desc, by_fid, eff, hist, t_now) for fid in ids]
    ranking = fv.rank(rows, RANK_BY.get(rank_by, "balanced"))
    ranking = {"rank_by": rank_by if rank_by in RANK_BY else "value", "ids": ranking["ids"],
               "excluded": ranking["excluded"], "changes_state": False}
    keep = [r for r in rows if (origin == "any" or r["origin"] == origin)
            and (not state or state in (r["verdict"]["code"], r["verdict"]["family"]))]
    keep.sort(key=lambda r: (FAMILY_RANK.get(r["verdict"]["family"], 9), r["id"]))
    n = max(1, min(int(limit or DEFAULT_LIMIT), MAX_LIMIT))
    registered = [r for r in keep if r["id"] in desc][:n]
    out = {"schema": 1, "policy_v": fv.POLICY_V, "instr_v": af.INSTR_V, "generated_at": t_now, "no_total": True,
           "scope": {"window": window, "from": f, "to": t, "tz": tz,
                     "filters": {"harness": harness, "served": served, "effort": effort,
                                 "effort_raw": effort_raw, "mode": mode,
                                 "state": state, "origin": origin}},
           "coverage": {**coverage_block(metrics, f, t, calls, truncated), "effort_vocabulary": _effort_diff(calls),
                        "forget": forget_info},
           "thresholds": fv.effective_policy(), "features": registered,
           "unregistered": [r for r in keep if r["id"] not in desc][:n], "ranking": ranking,
           "reconcile": _reconcile(metrics, f, t, rows, folded, eff)}
    assert not has_total_key(out), "a total key reached the payload"
    return out


FAMILY_RANK = {name: i for i, name in enumerate(af.FAMILY_ORDER)}
# A lens, never a state change: `value` is the old `balanced`, `low_risk` the old `quality` (the word profile belongs to
# the savings-profiles lane, which DOES change what is switched on).
RANK_BY = {"value": "balanced", "speed": "speed", "cost": "cost", "low_risk": "quality"}


def _effort_diff(calls) -> dict:
    """Reconciliation row for the two effort vocabularies: `effort` is what Reports and /analytics/v1 show (xhigh and max
    fold to high; `output_config.effort` is not read by the router); `effort_raw` is the level the client actually sent."""
    from metrics import normalize_effort
    both = [c for c in calls if c.get("effort_raw") is not None and c.get("effort") is not None]
    differ = sum(1 for c in both if normalize_effort(c["effort_raw"]) != c["effort"])
    return {"calls_with_both": len(both), "differ": differ, "share": round(differ / len(both), 4) if both else None}


def feature_detail(metrics, fid, *, window="all", frm=None, to=None, tz=None, harness=None, served=None, effort=None,
                   effort_raw=None, mode="any", by="day", now=None, **_):
    """One feature: its row plus slices by `by`, every slice row and the unattributed remainder (R2), the state
    history and the full skip table. None when the id is nowhere (not registered, never seen, no ledger rows)."""
    t_now = now or time.time()
    f, t = window_bounds(window, frm, to, tz, t_now)
    calls, truncated = load_calls(metrics, f, t, harness=harness, served=served, effort=effort,
                                  effort_raw=effort_raw)
    calls, forget_info = forget.apply(calls)
    gone_chats = set(forget.forgotten()["chats"])
    folded = fold.fold_rows(calls, skip_class=ac.skip_class, token_class_of=ac.token_class)
    eff, hist, desc = layer_effect(metrics, f, t, gone_chats), state_history(metrics), _states()
    by_fid = _by_feature(folded["cells"], mode)
    if fid not in desc and fid not in by_fid and fid not in eff and fid not in hist:
        return None
    row = _row_for(fid, desc, by_fid, eff, hist, t_now)
    idx = {"day": 5, "harness": 2, "served": 3, "effort": 4, "mode": 1}[by]
    groups = {}
    for k, c in by_fid.get(fid, {}).items():
        groups.setdefault(k[idx], fold.Cell()).merge(c)
    slices = [{"key": ("on" if key == "o" else "shadow") if by == "mode" else key, "seen": c.seen, "applied": c.A,
               "would_apply": c.O_est, "observed": c.O_zero, "no_change": c.N,
               "skipped": c.S_plumb + c.S_work + c.S_unclass, "errors": c.E, "silent": c.M,
               "est_applied_tokens": sum(c.est_on.values()), "est_would_tokens": sum(c.est_sh.values()),
               "n_ok": c.n_ok} for key, c in sorted(groups.items())]
    booked = (row.get("effect") or {}).get("booked_rows", 0)
    full = fold.Cell()
    for c in by_fid.get(fid, {}).values():
        full.merge(c)
    out = {"schema": 1, "policy_v": fv.POLICY_V, "instr_v": af.INSTR_V, "generated_at": t_now, "no_total": True,
           "scope": {"window": window, "from": f, "to": t, "by": by, "mode": mode},
           "coverage": {**coverage_block(metrics, f, t, calls, truncated), "forget": forget_info}, "feature": row,
           "slices": {"by": by, "rows": slices,
                      "unattributed": {"ledger_rows_without_call": max(0, int(booked) - full.booked_A)}},
           "history": [{"ts": ts, "state": st, "source": src} for ts, st, src in hist.get(fid, [])][-200:],
           "skip_reasons": [{"reason": k.split(":", 1)[1], "class": k.split(":", 1)[0], "n": n}
                            for k, n in sorted(full.skip.items(), key=lambda kv: (-kv[1], kv[0]))],
           "overhead_hist": {"edges_ms": list(fold.OV_BUCKETS), "counts": list(full.ov_hist)},
           "calibration": None}
    assert not has_total_key(out), "a total key reached the payload"
    return out


import attribution_chats as _chats          # noqa: E402

chats_payload, timeline_payload, bases_payload = _chats.chats_payload, _chats.timeline_payload, _chats.bases_payload
