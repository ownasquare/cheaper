"""attribution_writer: turns finished call contexts into `call_attr` rows, off the request path.

A bounded in-memory queue and ONE daemon thread. The proxied response never waits for this module: a slow
commit can only fill the buffer, and an overflow drops the OLDEST row and counts it (published as
`coverage.writer`). The queue is its own transaction on its own connection, so a fault here can never cost a
financial `decisions` row, and a crash loses at most the buffer plus about three seconds of calls.

A row is held for at least `hold_s` after its request ended, so a late booking callback (`flush_code` ->
`record_layer_event`) can still add its `$`/`-`/`=` flag before the row is encoded.

It also keeps three small things current while it flushes: `cfg_dict` (every configuration hash that was seen),
`feature_state_log` (a feature appearing in, or leaving, the non-off list is an `observed` transition stamped with
the call's own arrival time), and `coverage_daily` (calls the funnel saw but could not or would not record).
"""
from __future__ import annotations

import collections
import datetime
import threading
import time
from contextlib import closing

import attribution_codec as codec
import attribution_schema as schema

STATS = collections.Counter()           # process-local, published in coverage.writer
COLS = schema.CALL_ATTR_COLUMNS
_INSERT = "INSERT OR IGNORE INTO call_attr (%s) VALUES (%s)" % (",".join(COLS), ",".join("?" * len(COLS)))
_COV_KEYS = ("seen", "facts", "bypass", "unparsed", "other_path", "fallback", "truncated", "write_failures", "dropped")


def local_day(ts: float, tzo) -> str:
    """The row's own local calendar day (ts + its frozen offset), like every other ledger row."""
    try:
        t = float(ts) + 60.0 * int(tzo or 0)
        return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return "1970-01-01"


_FIXED_REASONS = frozenset(("error", "unmapped_action", "usage_unreported", "self_disabled", "learning"))


def _gate(reason):
    """WRITE-TIME allowlist for a stand-down reason: only a reason in the closed set (the reasons the layers are known to
    emit, `attribution_classes.known_reasons()`, plus the codec's own fixed tokens) is stored; anything else becomes
    `other` and is counted. A regex clamp alone is not an allowlist: it would let a future layer put a path-shaped or
    vocabulary-shaped string into the database."""
    if reason is None or reason in _FIXED_REASONS:
        return reason
    try:
        import attribution_classes as ac
        known = ac.known_reasons()
    except Exception:                                    # noqa: BLE001 - the closed set is not available yet
        known = None
    if known is None or reason in known:
        return reason
    STATS["reason_gated"] += 1
    return "other"


def encode_row(ctx, code_sha):
    """One finished CallCtx -> (row tuple in COLS order, cfg hash|None, {id: mode}, truncated)."""
    entries, modes_on = [], {}
    unknown = lambda a: STATS.update(["unknown_action"])      # noqa: E731 - counted, never dropped
    for fid in sorted(ctx.modes):
        if not codec.valid_id(fid):
            STATS["bad_id"] += 1
            continue
        mode = ctx.modes[fid]
        evs = list(ctx.events.get(fid) or ())
        if fid in ctx.errors:
            evs.append({"action": "error"})
        outcome, reason, est, ov = codec.collapse(evs, unknown)
        entries.append((fid, mode, outcome, _gate(reason), est, ov, ctx.booked.get(fid)))
        modes_on[fid] = mode
    text, truncated = codec.encode(entries)
    ovs = [e[5] for e in entries if e[5] is not None]
    cfg = codec.cfg_hash(modes_on.items())
    row = (ctx.gw_req, ctx.request_id, ctx.ts, ctx.tzo, ctx.api, ctx.status, 1 if ctx.stream else 0,
           ctx.t_headers_ms, ctx.t_first_ms, ctx.t_total_ms, ctx.t_layers_ms, 1 if ctx.fallback else 0,
           ctx.harness, ctx.harness_src, ctx.chat, ctx.chat_src, ctx.model_req, ctx.model_srv,
           ctx.usage_source, ctx.in_tok, ctx.out_tok, ctx.cache_read, ctx.cache_c5, ctx.cache_c1, ctx.effort,
           ctx.effort_raw, ctx.effort_src, ctx.effort_applied, cfg, text, len(entries),
           round(sum(ovs), 1) if ovs else None, ctx.arm, code_sha, codec.CODEC_V)
    return row, cfg, modes_on, truncated


class AttrWriter:
    def __init__(self, connect, *, hold_s: float = 2.0, flush_s: float = 1.0, batch: int = 100,
                 cap: int = 5000, code_sha=None):
        self._connect = connect
        self.hold_s, self.flush_s, self.batch, self.cap = hold_s, flush_s, batch, cap
        self.code_sha = code_sha
        self._q = collections.deque()
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._thread = None
        self._known_cfg = None            # set of cfg hashes already interned
        self._last_modes = None           # {id: mode} of the previous interned cfg, None until known
        self._cov = collections.defaultdict(collections.Counter)

    # ---- producer side -------------------------------------------------------------------
    def submit(self, ctx) -> None:
        with self._lock:
            self._q.append(ctx)
            if len(self._q) > self.cap:
                self._q.popleft()
                STATS["dropped"] += 1
                self._cov[local_day(time.time(), 0)]["dropped"] += 1
        self._ensure_thread()

    def count(self, kind: str, ts=None) -> None:
        """A call the funnel saw but did not (or could not) record: bypass, unparsed, other_path."""
        STATS[kind] += 1
        with self._lock:
            self._cov[local_day(ts or time.time(), 0)][kind] += 1
        self._ensure_thread()

    def _ensure_thread(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            with self._lock:
                if self._thread is None or not self._thread.is_alive():
                    self._thread = threading.Thread(target=self._run, name="attr-writer", daemon=True)
                    self._thread.start()

    def _run(self) -> None:
        while True:
            self._wake.wait(self.flush_s)
            self._wake.clear()
            try:
                self.flush()
            except Exception:                          # noqa: BLE001 - the loop must survive anything
                STATS["write_failures"] += 1

    def stats(self) -> dict:
        with self._lock:
            buffered = len(self._q)
        return {"buffered": buffered, "written": STATS["written"], "dropped": STATS["dropped"],
                "failures": STATS["write_failures"]}

    # ---- consumer side -------------------------------------------------------------------
    def flush(self, force: bool = False) -> int:
        """Encode and write every row whose hold has expired (all of them when `force`). Returns rows written."""
        now = time.time()
        with self._lock:
            ready, keep = [], collections.deque()
            for ctx in self._q:
                if force or (ctx.end_ts is not None and now - ctx.end_ts >= self.hold_s):
                    ready.append(ctx)
                else:
                    keep.append(ctx)
            self._q = keep
            cov, self._cov = self._cov, collections.defaultdict(collections.Counter)
        if not ready and not cov:
            return 0
        rows, cfgs, trans = [], {}, []
        for ctx in ready:
            try:
                row, cfg, modes, trunc = encode_row(ctx, self.code_sha)
            except Exception:                          # noqa: BLE001 - one bad context never costs the batch
                STATS["encode_errors"] += 1
                continue
            rows.append(row)
            day = local_day(ctx.ts, ctx.tzo)
            cov[day]["seen"] += 1
            cov[day]["facts"] += 1
            if ctx.fallback:
                cov[day]["fallback"] += 1
            if trunc:
                cov[day]["truncated"] += 1
                STATS["truncated_calls"] += 1
            if cfg and trunc is False:
                cfgs.setdefault(cfg, (modes, ctx.ts))
            trans.append((ctx.ts, ctx.tzo, None if trunc else modes))
        try:
            n = self._write(rows, cfgs, trans, cov)
        except Exception:                              # noqa: BLE001
            STATS["write_failures"] += 1
            with self._lock:                           # keep the rows for the next flush, bounded
                for ctx in reversed(ready):
                    self._q.appendleft(ctx)
                while len(self._q) > self.cap:
                    self._q.popleft()
                    STATS["dropped"] += 1
                for day, c in cov.items():
                    self._cov[day].update(c)
            return 0
        STATS["written"] += n
        return n

    def _write(self, rows, cfgs, trans, cov) -> int:
        with closing(self._connect()) as c:
            if self._known_cfg is None:
                self._known_cfg = {r[0] for r in c.execute("SELECT cfg FROM cfg_dict").fetchall()}
            c.execute("BEGIN")
            before = c.total_changes
            if rows:
                c.executemany(_INSERT, rows)
            wrote = c.total_changes - before
            for cfg, (modes, ts) in cfgs.items():
                if cfg not in self._known_cfg:
                    c.execute("INSERT OR IGNORE INTO cfg_dict (cfg, modes, first_ts, code_sha) VALUES (?,?,?,?)",
                              (cfg, ";".join("%s=%s" % kv for kv in sorted(modes.items()))[:8000], ts, self.code_sha))
                    self._known_cfg.add(cfg)
            self._log_transitions(c, trans)
            for day, k in cov.items():
                vals = [int(k.get(name, 0)) for name in _COV_KEYS]
                if not any(vals):
                    continue
                sets = ",".join("%s=%s+excluded.%s" % (n, n, n) for n in _COV_KEYS)
                c.execute("INSERT INTO coverage_daily (day,%s) VALUES (?,%s) ON CONFLICT(day) DO UPDATE SET %s"
                          % (",".join(_COV_KEYS), ",".join("?" * len(_COV_KEYS)), sets), (day, *vals))
            c.commit()
        return wrote

    def _log_transitions(self, c, trans) -> None:
        """A feature entering or leaving the non-off list is an `observed` transition at the call's own time."""
        for ts, tzo, modes in sorted((t for t in trans if t[2] is not None), key=lambda t: t[0]):
            prev = self._last_modes
            if prev is None:
                if not modes:
                    self._last_modes = {}
                    continue
                prev = {}
            for fid in sorted(set(prev) | set(modes)):
                a, b = prev.get(fid), modes.get(fid)
                if a == b:
                    continue
                c.execute("INSERT INTO feature_state_log (ts,tzo,feature,state,prev,source,client,code_sha) "
                          "VALUES (?,?,?,?,?,?,?,?)",
                          (ts, tzo, fid, _state_word(b), _state_word(a) if a else None, "observed", None,
                           self.code_sha))
            self._last_modes = dict(modes)


def _state_word(letter) -> str:
    return {"o": "on", "s": "shadow"}.get(letter, "off")
