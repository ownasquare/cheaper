"""attribution_chats: chat spans, the on/off timeline and the basis catalog, read from the attribution tables.

A CHAT is a group of calls. Its key is, in order: the salted `call_attr.chat` hash when the client sent a session
header (`key_kind=header`); otherwise a burst of calls of the same harness with gaps shorter than
`CHEAPER_CHAT_GAP_S` (default 1800 s) (`key_kind=inferred`, shown with a tilde by every surface). Fields are numbers,
enums and short ids only: NO text of any kind, no raw session id. Resume and fork can put one provider call under
several chats upstream; the gateway sees one call once, so `resumed` is not claimed here.

Timing, as the harness experiences it: kick-off is the first call's arrival; `first_headers_ms` is the first call's
time to response headers, `first_total_ms` its time to the last byte; end is the last call's arrival plus its total
time. All three are gateway-side measurements of the proxied call, never the provider's own.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from contextlib import closing

import attribution_codec as codec
from attribution_window import parse_bound

DEFAULT_LIMIT, MAX_LIMIT, ROW_CAP = 100, 1000, 200_000
_COLS = ("ts", "tzo", "status", "harness", "harness_src", "chat", "model_srv", "effort", "t_headers_ms",
         "t_total_ms", "layers", "nlayers", "fallback")
GROSS, NET, ESTIMATE = "gross", "net", "estimate"
BASES = {                                     # curated; any other observed label is an estimate with its raw name
    "gross_cache_read": {"label": "provider-reported, gross", "kind": GROSS, "unit": "cache_read_tokens",
                         "caveat": "The provider's own figure; clearing invalidates the cached prefix, so it is not net."},
    "net_cache_estimate": {"label": "net estimate", "kind": NET, "unit": "in_tok",
                           "caveat": "Reads at the cache rate minus the write premium; an estimate."},
    "est_chars_div4_cache_read": {"label": "characters/4 estimate, cache-read rate", "kind": ESTIMATE,
                                  "unit": "cache_read_tokens", "caveat": "Characters divided by four."},
    "est_chars_div4_fresh": {"label": "characters/4 estimate, fresh input rate", "kind": ESTIMATE, "unit": "in_tok",
                             "caveat": "Characters divided by four, valued at the fresh-input rate."},
    "cliff_counterfactual": {"label": "long-context cliff, counterfactual", "kind": NET, "unit": "usd",
                             "caveat": "The layer's own net dollars for staying under the long-context tier."},
}


def _gap_s() -> float:
    try:
        return max(30.0, float(os.environ.get("CHEAPER_CHAT_GAP_S", "1800")))
    except ValueError:
        return 1800.0


def _model_class(m):
    s = (m or "").lower()
    for k in ("opus", "sonnet", "haiku"):
        if k in s:
            return k
    return "other" if s else "unknown"


def _fetch(metrics, frm, to, harness):
    where, args = ["ts >= ?", "ts < ?"], [frm or 0.0, to or 4_102_444_800.0]
    if harness:
        where.append("harness = ?")
        args.append(harness)
    sql = "SELECT %s FROM call_attr WHERE %s ORDER BY ts LIMIT %d" % (",".join(_COLS), " AND ".join(where), ROW_CAP + 1)
    with closing(metrics._conn()) as c:
        rows = [dict(zip(_COLS, r)) for r in c.execute(sql, args).fetchall()]
    return rows[:ROW_CAP], len(rows) > ROW_CAP


def _group(rows):
    """[(chat_ref, key_kind, [rows])] keyed by header hash, else by harness bursts."""
    by_hdr, burst, out = {}, {}, []
    gap = _gap_s()
    for r in rows:
        if r["chat"]:
            by_hdr.setdefault(r["chat"], []).append(r)
            continue
        cur = burst.get(r["harness"])
        if cur is not None and r["ts"] - cur[-1]["ts"] <= gap:
            cur.append(r)
        else:
            if cur is not None:
                out.append(("~", "inferred", cur))
            burst[r["harness"]] = [r]
    out.extend(("~", "inferred", v) for v in burst.values())
    out.extend((k, "header", v) for k, v in by_hdr.items())
    return out


def _span(ref, kind, rows):
    first, last = rows[0], rows[-1]
    end = last["ts"] + (last["t_total_ms"] or 0) / 1000.0
    if kind == "inferred":
        ref = "~" + hashlib.blake2b(("%s|%.0f" % (first["harness"], first["ts"])).encode(), digest_size=4).hexdigest()
    on, applied, est = set(), set(), 0
    for r in rows:
        if r["fallback"]:
            continue
        try:
            entries, short = codec.decode(r["layers"] or "", r["nlayers"] or 0)
        except ValueError:
            continue
        if short:
            continue
        for fid, _m, outcome, _why, e, _ov, _bk in entries:
            on.add(fid)
            if outcome == "A":
                applied.add(fid)
                est += e or 0
    return {"chat_ref": ref, "key_kind": kind, "start_ts": first["ts"], "end_ts": round(end, 3),
            "duration_s": round(max(0.0, end - first["ts"]), 1), "calls": len(rows),
            "first_headers_ms": first["t_headers_ms"], "first_total_ms": first["t_total_ms"],
            "harness": first["harness"], "harness_basis": first["harness_src"] if first["harness_src"] in
            ("x_cheaper_source", "unknown") else "inferred",
            "served_classes": sorted({_model_class(r["model_srv"]) for r in rows}),
            "efforts": sorted({r["effort"] or "unknown" for r in rows}),
            "features_on": len(on), "features_applied": len(applied), "est_layer_tokens": est,
            "est_basis": "layers' own estimates; tokens only, never dollars"}


def _enc(ts, ref):
    return base64.urlsafe_b64encode(json.dumps([ts, ref]).encode()).decode().rstrip("=")


def _dec(c):
    try:
        v = json.loads(base64.urlsafe_b64decode(c + "=" * (-len(c) % 4)))
        return float(v[0]), str(v[1])
    except Exception:                                      # noqa: BLE001 - a bad cursor is the start
        return None


def chats_payload(metrics, *, frm=None, to=None, tz=None, harness=None, limit=None, cursor=None, enrich=None,
                  now=None, **_):
    f, t = parse_bound(frm, tz, now), parse_bound(to, tz, now, end=True)
    rows, truncated = _fetch(metrics, f, t, harness)
    import attribution_forget as forget      # a forgotten chat is not listed (and the drop is stated)
    rows, forget_info = forget.apply(rows)
    spans = sorted((_span(*g) for g in _group(rows)), key=lambda s: (-s["start_ts"], s["chat_ref"]))
    cur = _dec(cursor) if cursor else None
    if cur:
        spans = [s for s in spans if (-s["start_ts"], s["chat_ref"]) > (-cur[0], cur[1])]
    n = max(1, min(int(limit or DEFAULT_LIMIT), MAX_LIMIT))
    page = spans[:n]
    nxt = _enc(page[-1]["start_ts"], page[-1]["chat_ref"]) if len(spans) > n and page else None
    return {"schema": 1, "generated_at": now or time.time(), "no_total": True, "chats": page, "next_cursor": nxt,
            "scope": {"from": f, "to": t, "harness": harness, "enrich": None},
            "coverage": {"row_cap": ROW_CAP, "truncated": truncated, "calls_seen": len(rows),
                         "calls_with_attr": len(rows), "forget": forget_info},
            "note": "Chats marked inferred are bursts of calls from one harness with no session header; "
                    "their boundaries are a guess. No chat text is ever stored or shown."}


def timeline_payload(metrics, *, frm=None, to=None, tz=None, now=None, **_):
    """Per feature, the intervals it was in each mode, from the state log: 'which features were on, and when'."""
    t_now = now or time.time()
    f, t = parse_bound(frm, tz, now) or 0.0, parse_bound(to, tz, now, end=True) or t_now
    with closing(metrics._conn()) as c:
        log = c.execute("SELECT ts, feature, state, source FROM feature_state_log ORDER BY feature, ts").fetchall()
    out, cur = [], None
    for ts, feat, state, src in log + [(None, None, None, None)]:
        if cur and (feat != cur["id"]):
            _close(cur, f, t, t_now)
            if cur["intervals"]:
                out.append({"id": cur["id"], "intervals": cur["intervals"]})
            cur = None
        if feat is None:
            break
        if cur is None:
            cur = {"id": feat, "intervals": [], "open": None}
        if cur["open"] is not None:
            _emit(cur, cur["open"][0], ts, cur["open"][1], cur["open"][2], f, t)
        cur["open"] = (ts, state, src)
    return {"schema": 1, "generated_at": t_now, "no_total": True, "scope": {"from": f, "to": t}, "features": out,
            "note": "Intervals come from observed switch changes and the first call that showed a different set of "
                    "features on; the per-call record is the ground truth for what ran."}


def _emit(cur, a, b, state, src, f, t):
    lo, hi = max(a, f), min(b, t)
    if state != "off" and hi > lo:
        cur["intervals"].append({"mode": state, "from": lo, "to": hi, "source": src})


def _close(cur, f, t, t_now):
    if cur["open"] is not None:
        _emit(cur, cur["open"][0], t_now, cur["open"][1], cur["open"][2], f, t)
        cur["open"] = None


def bases_payload(metrics=None, **_):
    """The basis-label catalog: curated entries plus every label actually seen in `layer_events` (as an estimate)."""
    seen = []
    if metrics is not None:
        with closing(metrics._conn()) as c:
            seen = [r[0] for r in c.execute("SELECT DISTINCT basis FROM layer_events WHERE basis IS NOT NULL "
                                            "AND basis != '' LIMIT 500").fetchall()]
    out = dict(BASES)
    for b in seen:
        if b not in out and len(b) <= 40:
            out[b] = {"label": b.replace("_", " "), "kind": ESTIMATE, "unit": "in_tok",
                      "caveat": "No curated description yet: treated as an estimate."}
    return {"schema": 1, "bases": out, "no_total": True}
