"""attribution_window: the window grammar shared by the attribution read routes. Pure: stdlib only.

`all` (default), `7d`, `30d`, `90d` (aligned to local days), or explicit `from`/`to` as YYYY-MM-DD (local midnight; `to`
is EXCLUSIVE of the day after) or epoch seconds. The ledger's own days are local days (`ts + tzo`), so a window that
starts at local midnight lines up with `feature_daily`-style day buckets and with `Metrics.logs` pricing days.
"""
from __future__ import annotations

import datetime
import re
import time

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def parse_bound(v, tz=None, now=None, end=False):
    """YYYY-MM-DD (local midnight; `end` = the NEXT midnight, exclusive) or epoch seconds -> epoch seconds, or None."""
    if v in (None, ""):
        return None
    s = str(v)
    if _DATE.match(s):
        d = datetime.datetime.strptime(s, "%Y-%m-%d")
        if end:
            d += datetime.timedelta(days=1)
        return time.mktime(d.timetuple())
    try:
        return float(s)
    except ValueError:
        return None


def window_bounds(window, frm=None, to=None, tz=None, now=None):
    """(from_ts, to_ts) in epoch seconds, either may be None. Relative windows are aligned to the local day."""
    t_now = now or time.time()
    f, t = parse_bound(frm, tz, t_now), parse_bound(to, tz, t_now, end=True)
    if f is None and t is None and window in ("7d", "30d", "90d"):
        days = int(window[:-1])
        today = datetime.datetime.fromtimestamp(t_now).replace(hour=0, minute=0, second=0, microsecond=0)
        f = time.mktime((today - datetime.timedelta(days=days - 1)).timetuple())
    return f, t
