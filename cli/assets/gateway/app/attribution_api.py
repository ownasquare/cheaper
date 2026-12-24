"""attribution_api: the read routes under /api/v1/attribution/ (design section 9). Additive; no existing route changes.

Placement rules this module keeps (each is a test):
  * every route is token-gated with `require_token` (the structural guard in test_auth.py reads route.dependencies);
  * declared BEFORE the `/{path:path}` proxy catch-all, and a trailing `/api/v1/attribution/{rest:path}` answers an
    unknown subpath with a gateway 404, so a typo is never proxied upstream with the caller's key;
  * never on the admin CORS list (admin_cors.py handles only `/api/v1/features` by exact path);
  * unknown query parameters are a 400 `bad_param`, not a silent drop (`token` is the auth layer's, not unknown);
  * every answer carries Cache-Control: no-store, X-Cheaper-Attribution-Schema and the coverage header.

READ-ONLY: nothing here writes to the ledger. The work is done by `attribution_report` in a worker thread.
"""
from __future__ import annotations

import asyncio
import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

import attribution
import attribution_report as report
from auth import require_token

router = APIRouter()
SCHEMA = "1"
_HARNESS = re.compile(r"^[a-z0-9-]{1,24}$")
_MODEL = re.compile(r"^[A-Za-z0-9._:/-]{1,80}$")
_ID = re.compile(r"^[a-z0-9_]{1,40}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
EFFORTS = ("none", "low", "medium", "high", "unknown")                 # the folded vocabulary Reports already uses
EFFORTS_RAW = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "adaptive", "other", "unknown")
WINDOWS = ("all", "7d", "30d", "90d")
RANK_BYS = ("value", "speed", "cost", "low_risk")
BY = ("day", "harness", "served", "effort", "mode")
FEATURE_PARAMS = {"window", "from", "to", "tz", "harness", "served", "effort", "effort_raw", "mode", "state", "origin",
                  "rank_by", "include", "limit"}
DETAIL_PARAMS = {"window", "from", "to", "tz", "harness", "served", "effort", "effort_raw", "mode", "by"}
CHAT_PARAMS = {"from", "to", "tz", "harness", "limit", "cursor", "enrich"}
TIMELINE_PARAMS = {"from", "to", "tz"}
# `?token=` is how the dashboard page authenticates every call (auth.presented_with_kind): it belongs to the auth
# layer, which has already checked it, so it is not an unknown ROUTE parameter. It is ignored here and never echoed.
AUTH_PARAMS = {"token"}


class BadParam(Exception):
    def __init__(self, name: str, why: str):
        super().__init__(name)
        self.name, self.why = name, why


def _one(qp, name, test, why):
    v = qp.get(name)
    if v is None or v == "":
        return None
    if not test(v):
        raise BadParam(name, why)
    return v


def parse(qp, allowed) -> dict:
    """Validate a query string against a closed grammar. Raises BadParam; never echoes the offending value."""
    extra = sorted(k for k in qp.keys() if k not in allowed and k not in AUTH_PARAMS)
    if extra:
        raise BadParam(extra[0][:24], "unknown parameter")
    out = {}
    out["window"] = _one(qp, "window", lambda v: v in WINDOWS, "one of all, 7d, 30d, 90d") or "all"
    for k, key in (("from", "frm"), ("to", "to")):          # `from` is a Python keyword: the report takes `frm`
        out[key] = _one(qp, k, lambda x: bool(_DATE.match(x)) or bool(re.match(r"^\d{9,11}(\.\d+)?$", x)),
                        "YYYY-MM-DD or epoch seconds")
    out["tz"] = _one(qp, "tz", lambda v: bool(re.match(r"^[A-Za-z0-9_+\-/]{1,40}$", v)), "an IANA zone name")
    out["harness"] = _one(qp, "harness", lambda v: bool(_HARNESS.match(v)), "a harness id")
    out["served"] = _one(qp, "served", lambda v: bool(_MODEL.match(v)), "a model id or class")
    out["effort"] = _one(qp, "effort", lambda v: v in EFFORTS, "none, low, medium or high")
    out["effort_raw"] = _one(qp, "effort_raw", lambda v: v in EFFORTS_RAW, "the unfolded reasoning level")
    out["mode"] = _one(qp, "mode", lambda v: v in ("on", "shadow", "any"), "on, shadow or any") or "any"
    out["state"] = _one(qp, "state", lambda v: bool(_ID.match(v)), "a verdict code or family")
    out["origin"] = _one(qp, "origin", lambda v: v in ("builtin", "learner", "any"), "builtin, learner or any") or "any"
    out["rank_by"] = _one(qp, "rank_by", lambda v: v in RANK_BYS, "value, speed, cost or low_risk") or "value"
    out["include"] = _one(qp, "include", lambda v: v in ("slices",), "slices")
    out["by"] = _one(qp, "by", lambda v: v in BY, "one of " + ", ".join(BY)) or "day"
    out["enrich"] = _one(qp, "enrich", lambda v: v == "transcript", "transcript")
    out["cursor"] = _one(qp, "cursor", lambda v: bool(re.match(r"^[A-Za-z0-9_\-=]{1,200}$", v)), "an opaque cursor")
    lim = _one(qp, "limit", lambda v: v.isdigit() and 1 <= int(v) <= 1000, "an integer from 1 to 1000")
    out["limit"] = int(lim) if lim else None
    return out


def _bad(e: BadParam):
    return JSONResponse({"error": "bad_param", "param": e.name, "expected": e.why}, status_code=400,
                        headers={"Cache-Control": "no-store", "X-Cheaper-Attribution-Schema": SCHEMA})


def _reply(payload: dict, status: int = 200):
    cov = payload.get("coverage") or {}
    head = {"Cache-Control": "no-store", "X-Cheaper-Attribution-Schema": SCHEMA}
    if cov:
        head["X-Cheaper-Attribution-Coverage"] = "%s/%s" % (cov.get("calls_with_attr", 0), cov.get("calls_seen", 0))
    return JSONResponse(payload, status_code=status, headers=head)


def _metrics():
    return attribution.bound_metrics()


@router.get("/api/v1/attribution/features", dependencies=[Depends(require_token)])
async def attribution_features(request: Request):
    try:
        p = parse(request.query_params, FEATURE_PARAMS)
    except BadParam as e:
        return _bad(e)
    return _reply(await asyncio.to_thread(report.features_payload, _metrics(), **p))


@router.get("/api/v1/attribution/features/{feature_id}", dependencies=[Depends(require_token)])
async def attribution_feature(feature_id: str, request: Request):
    if not _ID.match(feature_id):
        return JSONResponse({"error": "unknown_feature"}, status_code=404,
                            headers={"Cache-Control": "no-store", "X-Cheaper-Attribution-Schema": SCHEMA})
    try:
        p = parse(request.query_params, DETAIL_PARAMS)
    except BadParam as e:
        return _bad(e)
    out = await asyncio.to_thread(report.feature_detail, _metrics(), feature_id, **p)
    if out is None:
        return JSONResponse({"error": "unknown_feature"}, status_code=404,
                            headers={"Cache-Control": "no-store", "X-Cheaper-Attribution-Schema": SCHEMA})
    return _reply(out)


@router.get("/api/v1/attribution/chats", dependencies=[Depends(require_token)])
async def attribution_chats(request: Request):
    try:
        p = parse(request.query_params, CHAT_PARAMS)
    except BadParam as e:
        return _bad(e)
    return _reply(await asyncio.to_thread(report.chats_payload, _metrics(), **p))


@router.get("/api/v1/attribution/timeline", dependencies=[Depends(require_token)])
async def attribution_timeline(request: Request):
    try:
        p = parse(request.query_params, TIMELINE_PARAMS)
    except BadParam as e:
        return _bad(e)
    return _reply(await asyncio.to_thread(report.timeline_payload, _metrics(), **p))


@router.get("/api/v1/attribution/bases", dependencies=[Depends(require_token)])
async def attribution_bases():
    return _reply(await asyncio.to_thread(report.bases_payload, _metrics()))


@router.api_route("/api/v1/attribution/{rest:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
                  dependencies=[Depends(require_token)])
async def attribution_unknown(rest: str):
    """Never proxied: an unknown subpath is a gateway 404."""
    return JSONResponse({"error": "unknown_route"}, status_code=404,
                        headers={"Cache-Control": "no-store", "X-Cheaper-Attribution-Schema": SCHEMA})
