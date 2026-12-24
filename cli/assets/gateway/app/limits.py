"""Reader of limits.json, the one list of limits (spec 002, contracts/machine.md "Limits").

The command line tool reads the same file with cli/src/limits.js; keep the two readers in step. Nothing here
raises. A missing or broken file gives no limits, and anything doubtful about one limit makes it "proposed":
shown, never acted on.
"""

from __future__ import annotations

import json
import math
import os
from typing import Any, Optional

DEFAULT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "limits.json")
STATUSES = ("owner", "policy", "design", "calibrated", "proposed")


def _is_figure(value: Any) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:  # an integer too large for a float; the Node reader calls it infinite
        return False


def _not_json(_name: str):
    raise ValueError("NaN and Infinity are not JSON")


def _normalise(raw: dict) -> dict:
    doubtful = False
    figures = {}
    for key in ("warn", "hard"):
        value = raw.get(key)
        if value is not None and not _is_figure(value):
            doubtful, value = True, None
        figures[key] = value
    warn, hard = figures["warn"], figures["hard"]
    measured = raw.get("measured") if isinstance(raw.get("measured"), dict) else None
    status = raw.get("status") if raw.get("status") in STATUSES else "proposed"
    if (warn is None and hard is None) or (warn is not None and hard is not None and warn > hard):
        doubtful = True
    # Calibration needs both runs: one chat and full load (FR-069).
    if status == "calibrated" and not (
            measured and _is_figure(measured.get("one_chat")) and _is_figure(measured.get("full_load"))):
        doubtful = True
    if doubtful:
        status = "proposed"
    level = raw.get("max_level")
    if isinstance(level, bool) or level not in (0, 1, 2, 3):
        level = 0
    text = {k: raw[k] if isinstance(raw.get(k), str) else "" for k in ("unit", "window", "source")}
    return {"id": raw["id"], "warn": warn, "hard": hard, **text, "status": status, "max_level": level,
            "measured": measured}


def load(path: Optional[str] = None) -> dict:
    """``{"limits": {id: limit}, "error": None | "missing" | "unreadable" | "invalid"}``."""
    out: dict = {"limits": {}, "error": None}
    try:
        with open(path or DEFAULT_FILE, "rb") as fh:
            data = fh.read()
    except FileNotFoundError:
        out["error"] = "missing"
        return out
    except OSError:
        out["error"] = "unreadable"
        return out
    try:
        doc = json.loads(data.decode("utf-8"), parse_constant=_not_json)
    except (ValueError, RecursionError):
        doc = None
    version = doc.get("v") if isinstance(doc, dict) else None
    if version != 1 or isinstance(version, bool) or not isinstance(doc.get("limits"), list):
        out["error"] = "invalid"
        return out
    for raw in doc["limits"]:
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"]:
            continue
        if raw["id"] not in out["limits"]:
            out["limits"][raw["id"]] = _normalise(raw)
    return out


def acts(limit: Optional[dict]) -> bool:
    return bool(limit) and limit.get("status") != "proposed"
