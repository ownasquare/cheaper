"""Layer 6 (`cluster`): cheap-signal clustering for ultra-short prompt reuse. PHASE TWO: A
SHADOW-ONLY MEASUREMENT LIBRARY. It changes no request, stores no template, offers nothing to a
user, and nothing in `app/` calls it.

WHAT THE SPEC ASKED FOR (docs/infra-savings/2026-12-21-unique-layers-spec.md, section 6)
Cluster past successful interactions on cheap signals (token overlap, structural shape,
task-class tags), extract a ONE-LINE TEMPLATE from a cluster, and offer it as the prompt
skeleton when a new request matches, confirmed by the user or by a high confidence score.

WHY IT CANNOT SHIP AS SPECIFIED (each point is checked in
docs/infra-savings/2026-12-21-cluster-step-zero.md)
  1. A template is a string derived from prompt text. The gateway stores no prompt text (survey
     hard rule 6) and the owner has not answered whether it may (feasibility doc section 8,
     item 4). So this module stores NO template and NO text-derived string of any kind: not a
     hash of a prompt, not a shingle, not a sketch. `learning_store.py` keeps a MinHash sketch of
     word shingles; this layer deliberately does not, because its brief is structure, not words.
  2. "Offered to the user" needs a channel the gateway does not have. It answers one request; it
     cannot ask a question. A "high confidence score" is the only other path and none can be
     calibrated here: no label says which past request was "the same task".
  3. Replacing the user's turn moves the provider's cached prefix on the NEXT call (the client
     resends its original text), which costs more than the replacement saves unless the same
     substitution is repeated byte for byte, and repeating it needs the stored template.

WHAT THIS MODULE DOES
  * `structure_signature(body)`: a text-free vector for the latest human turn: its task-class
    label (a fixed word), a log2 bucket of its estimated size, a bucket of the conversation
    depth, a bucket of the tool calls already in the history, a salted hash of the declared
    tool-name set, and the turn's exact length as a COUNT (the size control needs it). A
    tool-result hop has no new user text, so it is skipped and counted.
  * `ClusterStore`: a 0600 SQLite file holding those signals and a salted hash of the session id
    per observation, for 30 days, created only when the layer is not `off`. Every text column
    holds a label from a fixed list or a hex digest; a test reads the stored bytes.
  * `Clusterer.pre_forward(...)`: the shadow observer, the same shape as `prefetch.pre_forward`.
    It returns the SAME body object it was given in every mode; `on` behaves as `shadow`.
  * `analyze(observations)`: how concentrated recurring clusters are, and what a skeleton could
    have replaced, AGAINST A CHANCE CONTROL. Two controls from docs/infra-savings/
    2026-12-21-step-one-traffic-measurement.md section 3.3 (which found 99% of cross-session
    exact repeats were coincidence): a permutation null that shuffles each signal on its own
    (same marginals, no dependence), and the shifted-size control. A match the control explains
    is NOT reported as reuse.

NUMBERS ARE NEVER BLENDED. `analyze` returns `tokens_avoided` and `dollars_avoided` as two
separate fields, net of the skeleton's own tokens and corrected for chance, and a separate
`rewrite_penalty_dollars` for the cache miss an unmemoised replacement causes. None of it belongs
in routing savings.

NOT WIRED. No file in `app/` imports this module and `more_layers.apply_more` has no stage for
it. The name `cluster` must be in `layer_kit.LAYERS` for `layer_mode` to return anything but `off`.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import queue
import random
import sqlite3
import sys
import threading
import time
from collections import Counter
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Mapping, Optional, Sequence

import layer_kit as lk
import task_class as tc

LAYER = "cluster"
ENV_DB = "CHEAPER_CLUSTER_DB"
SIGNALS = ("task_class", "len_bucket", "depth_bucket", "tool_use_bucket", "toolset")

SKELETON_TOKENS = 24          # an assumed one-line skeleton (about 18 words): a parameter, not a finding
RETENTION_DAYS = 30
PURGE_EVERY_S = 6 * 3600
MAX_ROWS = 200_000            # the file stays small whatever the traffic
QUEUE_MAX = 10_000            # observations waiting for the writer thread; past this they are dropped and counted
BATCH_MAX = 500               # rows the writer commits in one transaction

SHUFFLES = 20
SEED = 20261221
OFFSETS = (-61, -29, -13, -7, 7, 13, 29, 61)     # the step-one shifted-size control, unchanged
Z_MIN = 3.0                   # excess over the control, in spreads of the control, before a match is called reuse
MIN_EXCESS = 30               # and at least this many calls, so a tiny sample cannot report
MIN_CALLS = 200               # below this nothing is reported at all


# --------------------------------------------------------------------------- the signature

def bucket(n: Any) -> int:
    """A log2 bucket: 0 for zero or less, then 1, 2-3, 4-7, 8-15 ... A count, never a value."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return 0
    return 0 if n <= 0 else n.bit_length()


def _h(salt: str, kind: str, parts: Iterable[str], n: int) -> str:
    raw = (str(salt) + "|" + kind + "|" + "\x1f".join(parts)).encode("utf-8", "replace")
    return hashlib.blake2b(raw, digest_size=max(1, n // 2)).hexdigest()[:n]


@dataclass(frozen=True)
class Signature:
    task_class: str          # one of the fixed labels in task_class.py, never a word of the prompt
    len_bucket: int          # log2 bucket of the estimated token size of the latest human turn
    depth_bucket: int        # log2 bucket of the number of messages in the request
    tool_use_bucket: int     # log2 bucket of the tool calls already in the history
    toolset: str             # 8 hex: salted hash of the declared tool-name set, or "-"
    chars: int               # exact character count of the turn: a size, used only by the size control

    @property
    def signals(self) -> tuple:
        return (self.task_class, self.len_bucket, self.depth_bucket, self.tool_use_bucket, self.toolset)


def structure_signature(body: Any, salt: str = "") -> tuple:
    """`(Signature, "ok")` for a request whose latest message is a human turn with text, else
    `(None, reason)`. Pure; never raises. It reads the turn's text only to take its LENGTH and to
    run the keyword classifier of task_class.py (whose result is a fixed label); nothing it
    returns is derived from the words themselves."""
    try:
        if not lk.is_anthropic_messages(body):
            return None, "not_messages"
        if lk.last_user_has_tool_result(body):
            return None, "tool_hop"             # no new user text to replace
        text = lk.last_user_text(body)
        if not text.strip():
            return None, "no_text"
        msgs = body["messages"]
        uses = 0
        for m in msgs:
            c = m.get("content") if isinstance(m, dict) else None
            if isinstance(c, list):
                uses += sum(1 for b in c if isinstance(b, dict) and b.get("type") == "tool_use")
        names = sorted({str(t.get("name")) for t in (body.get("tools") or [])
                        if isinstance(t, dict) and isinstance(t.get("name"), str)})
        return Signature(
            task_class=tc.classify(body).name,
            len_bucket=bucket(lk.est_tokens(len(text))),
            depth_bucket=bucket(len(msgs)),
            tool_use_bucket=bucket(uses),
            toolset=_h(salt, "tools", names, 8) if names else "-",
            chars=len(text)), "ok"
    except Exception:
        return None, "error"


# --------------------------------------------------------------------------- the store

_SCHEMA = """
CREATE TABLE IF NOT EXISTS obs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    day INTEGER NOT NULL,
    sh TEXT NOT NULL,
    tc TEXT NOT NULL,
    lenb INTEGER NOT NULL,
    ctxb INTEGER NOT NULL,
    toolb INTEGER NOT NULL,
    tsh TEXT NOT NULL,
    chars INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_obs_sig ON obs (tc, lenb, ctxb, toolb, tsh);
CREATE INDEX IF NOT EXISTS idx_obs_day ON obs (day);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""


def db_path(env: Optional[Mapping[str, str]] = None) -> str:
    e = os.environ if env is None else env
    p = e.get(ENV_DB)
    if p:
        return os.path.expanduser(p)
    return os.path.join(os.path.expanduser("~"), ".cheaper", "clusters.db")


class ClusterStore:
    """Signals and salted hashes only. The file is mode 0600 BEFORE sqlite writes into it, in a
    0700 directory; the salt is per install, so two installs' files cannot be matched. Like
    `metrics.db` and `learning.db` it is derived from user traffic, so it is protected, not
    called anonymous.

    THE REQUEST PATH NEVER TOUCHES THE DISK. `submit` hashes the session, puts one tuple on a
    bounded queue and returns; a daemon thread owns the connection, commits in batches and lets
    SQLite checkpoint on its own terms. Three synchronous designs were measured on this machine
    over 60,000 calls with signatures that vary (docs/infra-savings/2026-12-21-cluster.md, section
    6) and each moved the stall instead of removing it: a connection per call (p95 237 ms on a
    loaded external volume), one kept connection with the default checkpoint (p99.9 2,360 ms, worst
    4,784 ms: the commit that crosses 1000 pages pays the flush) and one kept connection with the
    checkpoint moved to a thread (p99 249 ms, and a 1 GB write-ahead log, because a log that a
    writer keeps appending to is never reset). Any synchronous write has a tail on a loaded disk.

    If the writer falls behind, the queue fills and `submit` DROPS and counts (`dropped`): a gap
    in a shadow measurement, never a stalled request. Observations still queued when the process
    exits are lost, which is acceptable for a measurement."""

    def __init__(self, path: str, queue_max: int = QUEUE_MAX) -> None:
        self.path = path
        self._lock = threading.Lock()              # guards the connection
        self._start_lock = threading.Lock()        # guards starting the writer
        self._last_purge = 0.0
        self._c: Optional[sqlite3.Connection] = None
        self._q: "queue.Queue" = queue.Queue(maxsize=queue_max)
        self._writer: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self.dropped = 0
        self.write_errors = 0
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, mode=0o700, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        os.close(fd)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        with self._lock:
            c = self._conn()
            c.executescript(_SCHEMA)
            c.execute("INSERT OR IGNORE INTO meta (k, v) VALUES ('salt', ?)", (os.urandom(16).hex(),))
            c.commit()
            self.salt = c.execute("SELECT v FROM meta WHERE k='salt'").fetchone()[0]

    def _conn(self) -> sqlite3.Connection:
        """ONE connection for the life of the store. The caller holds `self._lock`. Only the writer
        thread and the offline readers use it; the request path never does."""
        conn = self._c
        if conn is None:
            conn = sqlite3.connect(self.path, timeout=2.0, check_same_thread=False)
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            self._c = conn
        return conn

    def session_hash(self, session: str) -> str:
        return _h(self.salt, "sess", [session], 16)

    def _row(self, sig: Signature, session: str, now: float) -> tuple:
        return (int(now // 86400), self.session_hash(session)) + sig.signals + (sig.chars,)

    # ---- the request path -------------------------------------------------------------
    def submit(self, sig: Signature, session: str, now: float) -> bool:
        """Queue one observation. O(1), never blocks, never touches the disk. False when the
        queue is full (the observation is dropped and counted)."""
        try:
            self._q.put_nowait(self._row(sig, session, now))
        except queue.Full:
            self.dropped += 1
            return False
        self._start_writer()
        return True

    # ---- the writer thread ------------------------------------------------------------
    def _start_writer(self) -> None:
        t = self._writer
        if t is not None and t.is_alive() and not self._stop.is_set():
            return
        with self._start_lock:
            t = self._writer
            if t is not None and t.is_alive() and not self._stop.is_set():
                return
            stop = self._stop = threading.Event()
            self._writer = threading.Thread(target=self._write_loop, args=(stop,),
                                            name="cluster-writer", daemon=True)
            self._writer.start()

    def _write_loop(self, stop: threading.Event) -> None:
        while True:
            try:
                batch = [self._q.get(timeout=0.25)]
            except queue.Empty:
                if stop.is_set():
                    return                      # drained, and asked to stop
                continue
            while len(batch) < BATCH_MAX:
                try:
                    batch.append(self._q.get_nowait())
                except queue.Empty:
                    break
            try:
                self._insert(batch, time.time())
            except Exception:
                self.write_errors += len(batch)
            finally:
                for _ in batch:
                    self._q.task_done()

    def _insert(self, rows: list, now: float) -> None:
        with self._lock:
            c = self._conn()
            try:
                c.executemany("INSERT INTO obs (day, sh, tc, lenb, ctxb, toolb, tsh, chars) "
                              "VALUES (?,?,?,?,?,?,?,?)", rows)
                if now - self._last_purge > PURGE_EVERY_S:
                    self._last_purge = now
                    c.execute("DELETE FROM obs WHERE day < ?", (int(now // 86400) - RETENTION_DAYS,))
                    c.execute("DELETE FROM obs WHERE id <= (SELECT MAX(id) FROM obs) - ?", (MAX_ROWS,))
                c.commit()
            except Exception:
                # A kept connection must not stay inside a half-finished transaction: it would hold
                # the write lock for every later call.
                try:
                    c.rollback()
                except Exception:
                    pass
                raise

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait until everything queued so far is written (tests, shutdown, the report command)."""
        deadline = time.monotonic() + timeout
        while self._q.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.002)
        return not self._q.unfinished_tasks

    def close(self) -> None:
        """Drain, stop the writer and release the connection. A later `submit` starts a new writer."""
        self.flush(5.0)
        self._stop.set()
        t = self._writer
        if t is not None:
            t.join(5.0)
        with self._lock:
            c, self._c = self._c, None
        if c is not None:
            try:
                c.close()
            except Exception:
                pass

    # ---- offline readers --------------------------------------------------------------
    def observations(self) -> list:
        with self._lock:
            rows = self._conn().execute(
                "SELECT id, sh, tc, lenb, ctxb, toolb, tsh, chars FROM obs ORDER BY id").fetchall()
        return [Observation(sess=r[1], order=float(r[0]), signals=(r[2], r[3], r[4], r[5], r[6]),
                            size=r[7], new_tokens=lk.est_tokens(r[7])) for r in rows]

    def purge(self, days: int = RETENTION_DAYS, now: Optional[float] = None) -> int:
        today = int((now if now is not None else time.time()) // 86400)
        with self._lock:
            c = self._conn()
            n = c.execute("DELETE FROM obs WHERE day < ?", (today - days,)).rowcount
            c.commit()
            return n


_stores: dict = {}
_stores_lock = threading.Lock()


def get_store(env: Optional[Mapping[str, str]] = None) -> Optional[ClusterStore]:
    """The store for the configured path, opened lazily; None when it cannot be opened."""
    path = db_path(env)
    with _stores_lock:
        st = _stores.get(path)
        if st is None:
            try:
                st = ClusterStore(path)
            except Exception:
                return None
            _stores[path] = st
        return st


# --------------------------------------------------------------------------- the analysis

@dataclass(frozen=True)
class Observation:
    sess: str
    order: float
    signals: tuple
    size: int                            # exact size, for the shifted-size control
    new_tokens: int                      # what a skeleton could at most replace
    new_usd: Optional[float] = None      # the price of those tokens, or None: unknown stays unknown
    rewrite_usd: Optional[float] = None  # extra cost of writing those tokens into the cache, or None


def _cross_flags(sigs: Sequence, sessions: Sequence) -> list:
    """Flag each observation whose signature was seen EARLIER in a DIFFERENT session."""
    seen: dict = {}
    out = []
    for s, sess in zip(sigs, sessions):
        e = seen.get(s)
        out.append(bool(e is not None and (e[1] or e[0] != sess)))
        if e is None:
            seen[s] = [sess, False]
        elif e[0] != sess:
            e[1] = True
    return out


def _within_count(sigs: Sequence, sessions: Sequence) -> int:
    seen = set()
    n = 0
    for s, sess in zip(sigs, sessions):
        k = (sess, s)
        if k in seen:
            n += 1
        seen.add(k)
    return n


def _sd(vals: Sequence[float]) -> float:
    if len(vals) < 2:
        return 0.0
    m = sum(vals) / len(vals)
    return math.sqrt(sum((v - m) ** 2 for v in vals) / (len(vals) - 1))


def permutation_null(sigs: Sequence, sessions: Sequence, shuffles: int = SHUFFLES,
                     seed: int = SEED) -> list:
    """Cross-session recurrence counts when every signal is shuffled on its own across the
    observations: each signal keeps its distribution and loses its dependence on the others.
    That is what chance alone produces, given the signals' marginals."""
    width = len(sigs[0]) if sigs else 0
    cols = [[s[j] for s in sigs] for j in range(width)]
    counts = []
    for i in range(shuffles):
        rng = random.Random(seed * 1000 + i)
        sh = []
        for col in cols:
            col = list(col)
            rng.shuffle(col)
            sh.append(col)
        counts.append(sum(_cross_flags(list(zip(*sh)), sessions)))
    return counts


def size_control(sigs: Sequence, sessions: Sequence, sizes: Sequence,
                 offsets: Sequence = OFFSETS) -> dict:
    """The step-one control with a structural signature in place of the model name: for each
    observation, an earlier one in a DIFFERENT session with the same signature and a size equal
    to this one's plus an offset. Offset 0 is the repeat test; the other offsets are copies of it
    that a real repeat cannot satisfy, so they measure coincidence."""
    seen: dict = {}
    hits: Counter = Counter()
    for s, sess, z in zip(sigs, sessions, sizes):
        for d in (0,) + tuple(offsets):
            e = seen.get((s, z + d))
            if e is not None and (e[1] or e[0] != sess):
                hits[d] += 1
        e = seen.get((s, z))
        if e is None:
            seen[(s, z)] = [sess, False]
        elif e[0] != sess:
            e[1] = True
    base_vals = [hits[d] for d in offsets]
    base = sum(base_vals) / float(len(base_vals)) if base_vals else 0.0
    sd = _sd(base_vals)
    n0 = hits[0]
    return {"matches_at_zero": n0, "baseline_mean_at_nonzero_offsets": round(base, 2),
            "baseline_sd": round(sd, 2), "excess": round(n0 - base, 2),
            "z": round((n0 - base) / max(sd, 1.0), 2)}


def _concentration(sigs: Sequence, sessions: Sequence) -> dict:
    n = len(sigs)
    by = Counter(sigs)
    sess_of: dict = {}
    for s, sess in zip(sigs, sessions):
        sess_of.setdefault(s, set()).add(sess)
    top = [c for _, c in by.most_common(10)]
    ent = -sum((c / n) * math.log2(c / n) for c in by.values()) if n else 0.0
    return {
        "distinct_signatures": len(by),
        "calls_per_signature_median": sorted(by.values())[len(by) // 2] if by else None,
        "top1_share": round(top[0] / n, 4) if n and top else None,
        "top10_share": round(sum(top) / n, 4) if n else None,
        "entropy_bits": round(ent, 3),
        "share_in_signatures_spanning_3_or_more_sessions":
            round(sum(c for s, c in by.items() if len(sess_of[s]) >= 3) / n, 4) if n else None,
    }


def analyze(observations: Iterable[Observation], *, skeleton_tokens: int = SKELETON_TOKENS,
            shuffles: int = SHUFFLES, seed: int = SEED, z_min: float = Z_MIN,
            min_calls: int = MIN_CALLS, min_excess: int = MIN_EXCESS) -> dict:
    """Measure, against chance, how often a request's structural signature recurred in an earlier
    session and what a one-line skeleton could have replaced. Deterministic: the same input gives
    the same output. A recurrence the control explains is reported as `reuse_reported: false` and
    contributes nothing to `tokens_avoided` or `dollars_avoided`."""
    obs = sorted(observations, key=lambda o: (o.order, o.sess, o.size))
    n = len(obs)
    out: dict = {"calls": n, "sessions": len({o.sess for o in obs}),
                 "assumptions": {"skeleton_tokens": skeleton_tokens, "shuffles": shuffles, "seed": seed,
                                 "z_min": z_min, "min_excess": min_excess, "min_calls": min_calls,
                                 "replaceable": "every token of the call that was not read from the "
                                                "cache: an upper bound, since tool results and "
                                                "generated text are included"}}
    if n < min_calls:
        out.update(reuse_reported=False, tokens_avoided=0, dollars_avoided=None,
                   verdict="insufficient: fewer than %d observations; nothing is reported" % min_calls)
        return out
    sigs = [o.signals for o in obs]
    sessions = [o.sess for o in obs]
    flags = _cross_flags(sigs, sessions)
    observed = sum(flags)
    null = permutation_null(sigs, sessions, shuffles, seed)
    null_mean = sum(null) / float(len(null)) if null else 0.0
    null_sd = _sd(null)
    excess = observed - null_mean
    z = excess / max(null_sd, 1.0)
    reported = bool(observed and excess >= min_excess and z >= z_min)
    share = (excess / observed) if reported else 0.0
    flagged = [o for o, f in zip(obs, flags) if f]
    gross_tokens = sum(max(0, o.new_tokens - skeleton_tokens) for o in flagged)
    priced = [o for o in flagged if o.new_usd is not None and o.new_tokens > 0]
    gross_usd = sum(o.new_usd / o.new_tokens * max(0, o.new_tokens - skeleton_tokens) for o in priced)
    rewrite = [o.rewrite_usd for o in flagged if o.rewrite_usd is not None]
    # The same flagged calls, priced both ways, over only those that carry BOTH figures so the
    # two populations are never mixed: what the skeleton saves on the turn it is used, and what the
    # unmemoised replacement costs one turn later when the client resends the original text.
    both = [o for o in priced if o.rewrite_usd is not None]
    both_saved = sum(o.new_usd / o.new_tokens * max(0, o.new_tokens - skeleton_tokens) for o in both)
    both_penalty = sum(o.rewrite_usd for o in both)
    out.update(
        concentration=_concentration(sigs, sessions),
        recurrence={
            "cross_session_observed": observed, "within_session_observed": _within_count(sigs, sessions),
            "null_mean": round(null_mean, 2), "null_sd": round(null_sd, 2),
            "excess": round(excess, 2), "z": round(z, 2),
            "excess_rate": round(excess / n, 4),
            "share_explained_by_chance": round(min(1.0, null_mean / observed), 4) if observed else None},
        size_control=size_control(sigs, sessions, [o.size for o in obs]),
        reuse_reported=reported,
        gross={"flagged_calls": observed, "tokens_net_of_skeleton": gross_tokens,
               "dollars_net_of_skeleton": round(gross_usd, 4) if priced else None,
               "priced_flagged_calls": len(priced),
               "if_every_recurrence_were_real": {
                   "calls_with_both_figures": len(both),
                   "dollars_saved_on_the_turn": round(both_saved, 4) if both else None,
                   "rewrite_penalty_dollars": round(both_penalty, 4) if both else None,
                   "net_dollars": round(both_saved - both_penalty, 4) if both else None},
               "tokens_by_skeleton_size": {str(k): sum(max(0, o.new_tokens - k) for o in flagged)
                                           for k in sorted({12, skeleton_tokens, 48})}},
        tokens_avoided=int(round(gross_tokens * share)),
        dollars_avoided=round(gross_usd * share, 4) if priced else None,
        rewrite_penalty_dollars=round(sum(rewrite) * share, 4) if rewrite else None,
        verdict=("above chance on structure: a CEILING for an unconfirmed premise (equal structure is "
                 "not equal intent), not a forecast" if reported else
                 "chance-level: the structural recurrence is not distinguishable from what independent "
                 "signals produce; NOT reported as reuse"))
    return out


# --------------------------------------------------------------------------- the shadow observer

_COUNTS: Counter = Counter()
_COUNTS_LOCK = threading.Lock()


def stats() -> dict:
    with _COUNTS_LOCK:
        return dict(_COUNTS)


def _bump(k: str) -> None:
    with _COUNTS_LOCK:
        _COUNTS[k] += 1


@dataclass(frozen=True)
class ClusterCtx:
    mode: str
    action: str
    reason: str


class Clusterer:
    def __init__(self, store_for: Optional[Callable] = None) -> None:
        self._store_for = store_for or get_store

    def pre_forward(self, body: Any, *, provider: str = "anthropic", headers: Any = None,
                    session: str = "", sink: Any = None, env: Optional[Mapping[str, str]] = None,
                    now: Optional[float] = None) -> tuple:
        """Never changes the body, in any mode: the SAME object comes back. `on` is `shadow`, because
        nothing here is allowed to apply. Returns `(body, ctx)`; ctx is None when the layer is off,
        and then nothing is opened, created or written."""
        mode = lk.layer_mode(LAYER, headers, env)
        if mode == "off":
            return body, None
        action, reason, detail = "skip", "", {}
        with lk.timed() as t:
            try:
                if provider != "anthropic":
                    reason = "ineligible_provider"
                elif not session:
                    reason = "no_session"
                else:
                    st = self._store_for(env)
                    if st is None:
                        reason = "store_unavailable"
                    else:
                        sig, why = structure_signature(body, st.salt)
                        if sig is None:
                            reason = why
                        else:
                            queued = st.submit(sig, session, now if now is not None else time.time())
                            if queued:
                                action, reason = "observe", "on_is_shadow" if mode == "on" else "shadow"
                            else:
                                reason = "queue_full"
                            detail = {"task_class": sig.task_class, "len_bucket": sig.len_bucket,
                                      "depth_bucket": sig.depth_bucket,
                                      "tool_use_bucket": sig.tool_use_bucket, "queued": queued}
            except Exception as exc:        # a layer fault must never reach the request
                action, reason, detail = "skip", "error:" + type(exc).__name__, {}
        _bump("cluster.%s.%s" % (action, reason.split(":")[0]))
        lk.emit(sink, lk.LayerEvent(LAYER, mode, action, False, session=session, reason=reason,
                                    overhead_ms=t.ms, detail=detail))
        return body, ClusterCtx(mode, action, reason)


_DEFAULT: Optional[Clusterer] = None


def default() -> Clusterer:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = Clusterer()
    return _DEFAULT


def pre_forward(body: Any, **kw: Any) -> tuple:
    return default().pre_forward(body, **kw)


# --------------------------------------------------------------------------- command line

def _main(argv: Sequence[str]) -> int:
    cmd = argv[0] if argv else "status"
    path = db_path()
    if cmd == "status":
        print(json.dumps({"db": path, "exists": os.path.exists(path), "layer_mode": lk.layer_mode(LAYER)}))
        return 0
    if not os.path.exists(path):
        print(json.dumps({"error": "no cluster database", "db": path}))
        return 1
    st = ClusterStore(path)
    if cmd == "report":
        print(json.dumps(analyze(st.observations()), indent=2, sort_keys=True))
        return 0
    if cmd == "purge":
        print(json.dumps({"purged": st.purge(), "retention_days": RETENTION_DAYS}))
        return 0
    print("usage: cluster_reuse.py [status|report|purge]", file=sys.stderr)
    return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(_main(sys.argv[1:]))
