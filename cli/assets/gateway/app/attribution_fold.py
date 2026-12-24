"""attribution_fold: turns `call_attr` rows into per-feature counts, per stratum. PURE: no database, no gateway state.

THE DENOMINATOR
---------------
For every call the funnel recorded, `layers` names each non-off feature and what it did. This module counts, per
feature and per stratum (mode, harness, served model, reasoning level, local day):

    seen      calls on which the feature was on or shadow (`seen_on`, `seen_shadow`)
    outcomes  A applied, O_est observed with a would-apply marker (an estimate, possibly 0), O_zero an observation that
              claims nothing, N ran and had nothing to change, S stood down (split by reason class: plumbing,
              workload, unclassified), E error, M silent or unmapped (`U` counts the unmapped ones)
    est       the layers' own token ESTIMATES, summed (never a saving), by token class, on successful calls only
    n_ok      calls that succeeded with provider-reported usage, and their billed tokens (the spend denominator)

Identity (published as R9 and asserted by tests): seen = A + O_est + O_zero + N + S_plumb + S_work + S_unclass + E + M.

THE STATISTICAL UNIT IS THE CHAT. Calls inside one chat are correlated and share a cached prefix, so each cell keeps the
set of chats that were eligible (`elig_chats`) and the sets that fired (`fired_chats`, `obs_chats`). A header-less call
is assigned to an INFERRED chat (a burst of calls from one harness with gaps under `CHAT_GAP_S`), so a client that sends
no session header still has a chat unit, marked inferred by every surface.

A call whose `layers` string was truncated, that was served by a fallback after the stage ran, that carries another
codec version, or that does not decode, describes layers that did not run as recorded; it is excluded from EVERY
feature's counts and counted once in the totals. An applied call that failed or lacks provider usage is counted
(`A_not_ok`) but is never expected to have booked a ledger row, so it stays out of `A_est` and `booked_A`.
"""
from __future__ import annotations

import collections
import os

import attribution_codec as codec

PLUMBING, WORKLOAD, UNCLASSIFIED = "plumbing", "workload", "unclassified"
OV_BUCKETS = (0.1, 0.2, 0.5, 1.0, 2.0, 5.0, 10.0, 20.0, 50.0, 100.0, 200.0, 500.0, 1000.0)   # ms upper bounds; +inf last
TOKEN_CLASSES = ("in_tok", "out_tok", "cache_read")
_COUNTS = ("seen_on", "seen_shadow", "A", "A_est", "A_not_ok", "booked_A", "O_est", "O_zero", "N", "S_plumb", "S_work",
           "S_unclass", "E", "M", "U", "booked_save", "booked_loss", "booked_zero", "n_ok", "in_tok", "out_tok",
           "cache_read", "cache_c5", "cache_c1", "ov_n", "ap_n", "ap_cr", "ap_in", "ot_n", "ot_cr", "ot_in")


def chat_gap_s() -> float:
    try:
        return max(30.0, float(os.environ.get("CHEAPER_CHAT_GAP_S", "1800")))
    except ValueError:
        return 1800.0


def _bucket(ms: float) -> int:
    for i, hi in enumerate(OV_BUCKETS):
        if ms <= hi:
            return i
    return len(OV_BUCKETS)


class Cell:
    """The counts for one feature in one stratum. Everything is an integer or a short set of short ids: no free text."""

    __slots__ = _COUNTS + ("est_on", "est_sh", "ov_sum", "ov_max", "ov_hist", "skip", "first_ts", "last_ts", "chats",
                           "elig_chats", "fired_chats", "obs_chats")

    def __init__(self):
        for n in _COUNTS:
            setattr(self, n, 0)
        self.est_on = {k: 0 for k in TOKEN_CLASSES}
        self.est_sh = {k: 0 for k in TOKEN_CLASSES}
        self.ov_sum = 0.0
        self.ov_max = 0.0
        self.ov_hist = [0] * (len(OV_BUCKETS) + 1)
        self.skip = collections.Counter()
        self.first_ts = self.last_ts = None
        self.chats, self.elig_chats, self.fired_chats, self.obs_chats = set(), set(), set(), set()

    @property
    def seen(self) -> int:
        return self.seen_on + self.seen_shadow

    def merge(self, o: "Cell") -> None:
        for n in _COUNTS:
            setattr(self, n, getattr(self, n) + getattr(o, n))
        for k in TOKEN_CLASSES:
            self.est_on[k] += o.est_on[k]
            self.est_sh[k] += o.est_sh[k]
        self.ov_sum += o.ov_sum
        self.ov_max = max(self.ov_max, o.ov_max)
        self.ov_hist = [a + b for a, b in zip(self.ov_hist, o.ov_hist)]
        self.skip.update(o.skip)
        self.chats |= o.chats
        self.elig_chats |= o.elig_chats
        self.fired_chats |= o.fired_chats
        self.obs_chats |= o.obs_chats
        for ts in (o.first_ts, o.last_ts):
            if ts is not None:
                self.first_ts = ts if self.first_ts is None else min(self.first_ts, ts)
                self.last_ts = ts if self.last_ts is None else max(self.last_ts, ts)


def local_day(ts, tzo) -> str:
    import attribution_writer
    return attribution_writer.local_day(ts, tzo)


def chat_keys(rows) -> list:
    """One chat key per row, parallel to `rows` (which must be oldest first): the header hash, else an inferred burst."""
    gap, burst, n, out = chat_gap_s(), {}, 0, []
    for r in rows:
        if r.get("chat"):
            out.append(r["chat"])
            continue
        h = r.get("harness") or "unknown"
        cur = burst.get(h)
        ts = r.get("ts") or 0.0
        if cur is None or ts - cur[1] > gap:
            n += 1
            cur = ["~%s%d" % (h[:6], n), ts]
        cur[1] = ts
        burst[h] = cur
        out.append(cur[0])
    return out


def _tokens_in(r) -> int:
    return (r.get("in_tok") or 0) + (r.get("cache_read") or 0) + (r.get("cache_c5") or 0) + (r.get("cache_c1") or 0)


def fold_rows(rows, *, skip_class=None, token_class_of=None, codec_v=codec.CODEC_V) -> dict:
    """Fold `call_attr` row dicts (oldest first). Returns {"cells": {(fid, mode, harness, model, effort, day): Cell},
    "totals": {...}}.

    `skip_class(reason, layer_id) -> plumbing|workload|unclassified`; None means every reason is unclassified (it can only BLOCK a
    verdict, never inflate "did nothing"). `token_class_of(fid) -> in_tok|out_tok|cache_read` says which rate an estimate
    is valued at (default in_tok)."""
    cells = {}
    tot = collections.Counter()
    first = last = None
    keys = chat_keys(rows)
    for r, chat in zip(rows, keys):
        tot["calls"] += 1
        ts = r.get("ts")
        if ts is not None:
            first = ts if first is None else min(first, ts)
            last = ts if last is None else max(last, ts)
        if r.get("fallback"):
            tot["fallback"] += 1
            continue
        if r.get("v") is not None and r.get("v") != codec_v:
            tot["stale_codec"] += 1
            continue
        try:
            entries, short = codec.decode(r.get("layers") or "", r.get("nlayers") or 0)
        except ValueError:
            tot["corrupt"] += 1
            continue
        if short:
            tot["truncated"] += 1
            continue
        tot["considered"] += 1
        ok = r.get("status") == 200 and r.get("usage_source") == "body"
        stratum = (r.get("harness") or "unknown", r.get("model_srv") or "unknown", r.get("effort") or "unknown",
                   local_day(ts, r.get("tzo")))
        tin = _tokens_in(r) if ok else 0
        for fid, mode, outcome, reason, est, ov, booked in entries:
            key = (fid, mode) + stratum
            c = cells.get(key)
            if c is None:
                c = cells[key] = Cell()
            if mode == "o":
                c.seen_on += 1
            else:
                c.seen_shadow += 1
            if ts is not None:
                c.first_ts = ts if c.first_ts is None else min(c.first_ts, ts)
                c.last_ts = ts if c.last_ts is None else max(c.last_ts, ts)
            c.chats.add(chat)
            tc = (token_class_of(fid) if token_class_of else None) or "in_tok"
            if tc not in TOKEN_CLASSES:
                tc = "in_tok"
            eligible = True
            if outcome == "A":
                c.A += 1
                if ok:
                    if est:
                        c.A_est += 1
                        c.est_on[tc] += est
                    if booked:
                        c.booked_A += 1
                else:
                    c.A_not_ok += 1
                c.fired_chats.add(chat)
            elif outcome == "O":
                if est is not None:
                    c.O_est += 1
                    if ok:
                        c.est_sh[tc] += est
                    c.fired_chats.add(chat)
                else:
                    c.O_zero += 1
                    c.obs_chats.add(chat)
            elif outcome == "N":
                c.N += 1
            elif outcome == "S":
                klass = (skip_class(reason, fid) if skip_class else None) or UNCLASSIFIED
                if klass == PLUMBING:
                    c.S_plumb += 1
                    eligible = False
                elif klass == WORKLOAD:
                    c.S_work += 1
                else:
                    klass = UNCLASSIFIED
                    c.S_unclass += 1
                    eligible = False
                c.skip["%s:%s" % (klass, reason or "none")] += 1
            elif outcome == "E":
                c.E += 1
                eligible = False
            else:
                c.M += 1
                eligible = False
                if reason == codec.UNMAPPED:
                    c.U += 1
                    tot["unknown_actions"] += 1
            if eligible:
                c.elig_chats.add(chat)
            if booked == "$":
                c.booked_save += 1
            elif booked == "-":
                c.booked_loss += 1
            elif booked == "=":
                c.booked_zero += 1
            if ov is not None:
                c.ov_n += 1
                c.ov_sum += ov
                c.ov_max = max(c.ov_max, ov)
                c.ov_hist[_bucket(ov)] += 1
            if ok:
                c.n_ok += 1
                c.in_tok += r.get("in_tok") or 0
                c.out_tok += r.get("out_tok") or 0
                c.cache_read += r.get("cache_read") or 0
                c.cache_c5 += r.get("cache_c5") or 0
                c.cache_c1 += r.get("cache_c1") or 0
                if tin > 0:                              # the cache-break guardrail's two groups
                    if outcome == "A":
                        c.ap_n += 1
                        c.ap_cr += r.get("cache_read") or 0
                        c.ap_in += tin
                    else:
                        c.ot_n += 1
                        c.ot_cr += r.get("cache_read") or 0
                        c.ot_in += tin
    tot["first_ts"], tot["last_ts"] = first, last
    return {"cells": cells, "totals": dict(tot)}


def overhead_quantile(hist, q: float):
    """An UPPER-BOUND estimate (the bucket's upper edge, ms) of the q-quantile; None when the histogram is empty."""
    n = sum(hist)
    if n <= 0:
        return None
    target, run = q * n, 0
    for i, c in enumerate(hist):
        run += c
        if run >= target:
            return OV_BUCKETS[i] if i < len(OV_BUCKETS) else OV_BUCKETS[-1]
    return OV_BUCKETS[-1]


def identity_ok(c: Cell) -> bool:
    """R9: seen = A + O_est + O_zero + N + S + E + M."""
    return c.seen == c.A + c.O_est + c.O_zero + c.N + c.S_plumb + c.S_work + c.S_unclass + c.E + c.M


def feature_total(cells, fid, *, mode=None, harness=None, model=None, effort=None, day_from=None) -> Cell:
    """The sum of every cell of one feature that matches the optional filters (None = any)."""
    out = Cell()
    for (f, m, h, mo, ef, day), c in cells.items():
        if f != fid or (mode and m != mode) or (harness and h != harness) or (model and mo != model) \
                or (effort and ef != effort) or (day_from and day < day_from):
            continue
        out.merge(c)
    return out


def days_with_calls(cells, fid, mode=None, min_calls=1) -> int:
    """Local days on which the feature saw at least `min_calls` considered calls (a one-call day is not a day)."""
    per = collections.Counter()
    for k, c in cells.items():
        if k[0] == fid and (mode is None or k[1] == mode):
            per[k[5]] += c.seen
    return sum(1 for n in per.values() if n >= min_calls)
