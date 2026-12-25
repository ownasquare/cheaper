"""Observe or save (spec 002 T016, contracts/request-scope.md "route_mode.py").

`current()` reads `claude.mode` from connect.json in the Cheaper folder, at most once a second. No file is `save`,
which is what the gateway does without one. A file that is there but cannot be read or understood is `observe`: the
user may have chosen to be only watched, and watching changes nothing. docs/routing/conversation-plan.md.
"""

from __future__ import annotations

import json
import os
import time
from typing import Optional

import features

PATH: Optional[str] = None      # tests put their own file here
_MODES = ("observe", "save")
_LIMIT = 64 * 1024
_now = time.monotonic
_read: tuple = (None, "")       # (when, mode)


def connect_path() -> str:
    """Beside features.json: that is how the gateway already finds the Cheaper folder."""
    return PATH or os.path.join(os.path.dirname(features.store_path()), "connect.json")


def _load() -> str:
    try:
        with open(connect_path(), "rb") as fh:
            doc = json.loads(fh.read(_LIMIT).decode("utf-8"))
    except FileNotFoundError:
        return "save"
    except (OSError, ValueError, RecursionError):
        return "observe"
    if not isinstance(doc, dict):
        return "observe"
    if "claude" not in doc:
        return "save"
    claude = doc["claude"]
    mode = claude.get("mode") if isinstance(claude, dict) else None
    return mode if mode in _MODES else "observe"


def current() -> str:
    global _read
    when, mode = _read
    now = _now()
    if when is None or now - when >= 1.0:
        mode = _load()
        _read = (now, mode)
    return mode


def reset() -> None:
    """Read the file again at the next call. For tests."""
    global _read
    _read = (None, "")
