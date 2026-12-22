"""Phase A of the retry-rate learning loop: RECORD ONLY. Nothing here changes a routing decision.

Design: docs/learning-loop/2026-12-20-retry-rate-learning-loop-design.md (PR #6). This module is
section 4 (the unit and the label) and section 5 (what is stored). It is phase A of section 10 and
nothing after it: no holdout, no floor, no influence on `decide()`.

WHAT IT RECORDS. One row per HUMAN TURN (all the hops of a tool loop are one turn), keyed by
(conversation hash, turn index, family). Per row: which model and tier served it, the caller's
effort, a coarse task class, how many hops and tool errors the turn had, the final HTTP status, and
a fixed-size MinHash SKETCH of the human turn. When the NEXT human turn of the same conversation
arrives, the previous row gets `sim_next`, the sketch similarity between the two turns.

IT STORES A SIMILARITY, NOT A LABEL. The design's `reasked` / `moved_on` label is a threshold on
`sim_next`, and no threshold has been validated (the design's own gate, section 8, exists to
validate it). Storing the raw similarity lets phase B choose and re-choose the threshold over the
same rows. `report()` applies a default threshold for display only and says so.

SILENCE IS CENSORED. A row with no later turn has `sim_next IS NULL`. It is excluded from every
rate and is never counted as a success.

WHAT IT NEVER STORES. No prompt text, no assistant text, no header, no key, no raw session id. The
conversation key is a 16-hex-character hash of the first human message, a per-install random salt
and the session id when there is one (the salt lives in this same file: see `LearningStore._load_salt`
for what that does and does not protect); the sketch is 16 x 32-bit
minimums over hashed word-shingles of at most the first 2,000 characters of the turn. Both are
DERIVATIVES OF USER CONTENT, so the database gets the same protection as `metrics.db`: mode 0600,
never exported, 30-day retention (`purge`). A sketch reveals overlap between two turns, not their
content, but it is not anonymous in the legal sense and is not described as such.

OFF BY DEFAULT, AND OFF MEANS NO FILE. `ROUTER_LEARNING` is `off` unless it is exactly `record`.
Any other value (a typo included) is `off`: this fails closed. In `off` nothing is opened, created
or written, so the default install is byte-for-byte unchanged. The database is opened lazily on
first use, never at import.

IT MUST NEVER BREAK A REQUEST. Every public function that runs on the request path catches
Exception and degrades to a no-op. A full disk, a locked database or a malformed body costs a
missing row and nothing else.

NOT WIRED. No file in `app/` calls this module. `docs/learning-loop/2026-12-21-learning-seam.patch`
is the proposed call site for the decide-path owner (board hard rule 1: the handlers that call
`decide()` are theirs to edit).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import sys
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Optional

ENV_MODE = "ROUTER_LEARNING"
ENV_DB = "CHEAPER_LEARNING_DB"
MODES = ("off", "record")
RETENTION_DAYS = 30
PURGE_EVERY_S = 6 * 3600

SKETCH_K = 16                 # slots; 16 x 4 bytes = 64 bytes per turn
_TEXT_CAP = 2000              # characters of the human turn that feed the sketch
_SHINGLE = 3                  # words per shingle
# Display-only default; phase B decides the real one (design section 8).
DEFAULT_REASK_SIM = 0.8

_P = (1 << 61) - 1


def _params() -> list:
    out = []
    for i in range(SKETCH_K):
        a = int.from_bytes(hashlib.blake2b(f"a{i}".encode(), digest_size=8).digest(), "big") | 1
        b = int.from_bytes(hashlib.blake2b(f"b{i}".encode(), digest_size=8).digest(), "big")
        out.append((a % _P or 1, b % _P))
    return out


_PARAMS = _params()
_WORD = re.compile(r"\w+", re.UNICODE)


# --- configuration ----------------------------------------------------------------------

def mode(env: Optional[dict] = None) -> str:
    """`record` only for the exact string `record` (any case, trimmed); everything else is `off`."""
    v = (env if env is not None else os.environ).get(ENV_MODE, "")
    return "record" if str(v).strip().lower() == "record" else "off"


def db_path(env: Optional[dict] = None) -> str:
    e = env if env is not None else os.environ
    p = e.get(ENV_DB)
    if p:
        return os.path.expanduser(p)
    return os.path.join(os.path.expanduser("~"), ".cheaper", "learning.db")


# --- turn identity (pure) ----------------------------------------------------------------

def _content_text(content: Any) -> str:
    """Top-level text only. A `tool_result` block is the loop's plumbing, not the user's words."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for b in content:
            if isinstance(b, dict) and b.get("type") in (None, "text", "input_text") \
                    and isinstance(b.get("text"), str):
                parts.append(b["text"])
        return "\n".join(parts)
    return ""


def _is_tool_echo(msg: dict) -> bool:
    """A user message that is only tool results (Anthropic shape) is not a human turn."""
    c = msg.get("content")
    if not isinstance(c, list):
        return False
    if not c:
        return True
    return all(isinstance(b, dict) and b.get("type") == "tool_result" for b in c)


def _norm(text: str) -> str:
    return " ".join(text.lower().split())


def sketch(text: str) -> bytes:
    """MinHash of word shingles: 16 slots x 4 bytes. Deterministic across processes."""
    words = _WORD.findall(_norm(text)[:_TEXT_CAP])
    if not words:
        return b"\x00" * (4 * SKETCH_K)
    if len(words) < _SHINGLE:
        shingles = [" ".join(words)]
    else:
        shingles = [" ".join(words[i:i + _SHINGLE]) for i in range(len(words) - _SHINGLE + 1)]
    hs = [int.from_bytes(hashlib.blake2b(s.encode(), digest_size=8).digest(), "big") % _P
          for s in shingles]
    out = bytearray()
    for a, b in _PARAMS:
        m = min((a * h + b) % _P for h in hs)
        out += (m & 0xFFFFFFFF).to_bytes(4, "big")
    return bytes(out)


def similarity(a: bytes, b: bytes) -> Optional[float]:
    """Fraction of equal slots, or None when either sketch is missing or the wrong size."""
    n = 4 * SKETCH_K
    if not isinstance(a, (bytes, bytearray)) or not isinstance(b, (bytes, bytearray)):
        return None
    if len(a) != n or len(b) != n:
        return None
    same = sum(1 for i in range(0, n, 4) if a[i:i + 4] == b[i:i + 4])
    return same / SKETCH_K


@dataclass(frozen=True)
class TurnFacts:
    conv: str            # 16 hex chars: hash of the FIRST human message
    turn_idx: int        # 0-based index among human turns
    n_msgs: int
    hops: int            # assistant messages after the latest human turn (tool-loop depth)
    tool_errors: int     # tool_result blocks flagged is_error after the latest human turn
    text_len: int
    task_class: str
    sketch: bytes


def turn_facts(body: Any, session: str = "", salt: str = "") -> Optional[TurnFacts]:
    """Facts about the latest human turn of a Messages / Chat Completions body, or None when the
    body has no human turn with text (nothing to key a conversation on). Pure; never raises.

    `session` (the client-supplied session id, when there is one) is mixed into the conversation
    HASH so two conversations that open with the same words ("continue") do not collide. It is
    never stored. `salt` is the per-install value from `LearningStore.salt`, also hash-only here.
    A client that sends no session id still collides on identical openers; the design doc lists
    that as a known limitation phase B must quantify."""
    try:
        msgs = body.get("messages") if isinstance(body, dict) else None
        if not isinstance(msgs, list):
            return None
        human = [i for i, m in enumerate(msgs)
                 if isinstance(m, dict) and m.get("role") == "user" and not _is_tool_echo(m)]
        if not human:
            return None
        first = _norm(_content_text(msgs[human[0]].get("content")))
        last_i = human[-1]
        last_text = _content_text(msgs[last_i].get("content"))
        if not first or not last_text.strip():
            return None
        conv = hashlib.sha256(("conv|" + str(salt or "") + "|" + str(session or "") + "|"
                               + first[:_TEXT_CAP]).encode()).hexdigest()[:16]
        tail = msgs[last_i + 1:]
        hops = sum(1 for m in tail if isinstance(m, dict) and m.get("role") == "assistant")
        errs = 0
        for m in tail:
            c = m.get("content") if isinstance(m, dict) else None
            if isinstance(c, list):
                errs += sum(1 for b in c if isinstance(b, dict)
                            and b.get("type") == "tool_result" and b.get("is_error"))
        try:
            import task_class as _tc  # sibling module; optional
            cls = _tc.classify_text(last_text).name
        except Exception:
            cls = "unknown"
        return TurnFacts(conv=conv, turn_idx=len(human) - 1, n_msgs=len(msgs), hops=hops,
                         tool_errors=errs, text_len=len(last_text), task_class=cls,
                         sketch=sketch(last_text))
    except Exception:
        return None


# --- storage -----------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conv TEXT NOT NULL,
    turn_idx INTEGER NOT NULL,
    family TEXT NOT NULL,
    model TEXT,
    tier TEXT,
    effort TEXT,
    task_class TEXT,
    n_msgs INTEGER,
    hops INTEGER DEFAULT 0,
    tool_errors INTEGER DEFAULT 0,
    text_len INTEGER,
    status INTEGER,
    sketch BLOB,
    sim_next REAL,
    ts REAL NOT NULL,
    ts_next REAL,
    arm TEXT,
    UNIQUE (conv, turn_idx, family)
);
CREATE INDEX IF NOT EXISTS idx_turns_ts ON turns (ts);
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
"""


class LearningStore:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        self._last_purge = 0.0
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, mode=0o700, exist_ok=True)
        # 0600 BEFORE sqlite writes any content into it.
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        os.close(fd)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        with self._conn() as c:
            c.executescript(_SCHEMA)
            self._migrate(c)
        self.salt = self._load_salt()

    @staticmethod
    def _migrate(c: sqlite3.Connection) -> None:
        """Add a column a database created by an older schema lacks. `CREATE TABLE IF NOT
        EXISTS` never alters an existing table, so a file without `arm` would make every labelled
        INSERT fail (and `observe_request` would then record nothing at all). Additive only; a
        failure here leaves the file as it was and the unlabelled path still works."""
        try:
            cols = {r[1] for r in c.execute("PRAGMA table_info(turns)")}
            if "arm" not in cols:
                c.execute("ALTER TABLE turns ADD COLUMN arm TEXT")
        except sqlite3.Error:
            pass

    def _load_salt(self) -> str:
        """A random per-install value mixed into every conversation key. Created once, kept in
        this same file, and kept across `purge` (a new salt would orphan every open conversation).

        WHAT IT BUYS, STATED PLAINLY: two installs, or two copies of this file, cannot be matched
        against each other, and no precomputed table of first messages applies. WHAT IT DOES NOT:
        someone who holds THIS file also holds its salt and can still test a guessed first message
        against it. The file is therefore protected like `metrics.db` (0600), not treated as
        anonymous."""
        with self._conn() as c:
            row = c.execute("SELECT v FROM meta WHERE k='salt'").fetchone()
            if row:
                return row[0]
            c.execute("INSERT OR IGNORE INTO meta (k, v) VALUES ('salt', ?)", (os.urandom(16).hex(),))
            return c.execute("SELECT v FROM meta WHERE k='salt'").fetchone()[0]

    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=2.0)
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        return c

    def note_turn(self, f: TurnFacts, *, family: str, model: str, tier: Optional[str],
                  effort: Optional[str], now: float, arm: Optional[str] = None) -> None:
        """Record this request's turn, and close the previous turn's `sim_next`.

        `arm` is the experiment label of the caller that randomised this request (success_bias:
        `bias:<cheap>><base>` or `ctrl:<cheap>><base>`), else None. None writes exactly the
        statement it always wrote, so an unlabelled turn is unchanged byte for byte."""
        with self._lock, self._conn() as c:
            row = c.execute(
                "SELECT id FROM turns WHERE conv=? AND turn_idx=? AND family=?",
                (f.conv, f.turn_idx, family)).fetchone()
            if row is None and arm is None:
                c.execute(
                    "INSERT INTO turns (conv, turn_idx, family, model, tier, effort, task_class,"
                    " n_msgs, hops, tool_errors, text_len, sketch, ts)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (f.conv, f.turn_idx, family, model, tier or "passthrough", effort or "",
                     f.task_class, f.n_msgs, f.hops, f.tool_errors, f.text_len, f.sketch, now))
            elif row is None:
                c.execute(
                    "INSERT INTO turns (conv, turn_idx, family, model, tier, effort, task_class,"
                    " n_msgs, hops, tool_errors, text_len, sketch, ts, arm)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (f.conv, f.turn_idx, family, model, tier or "passthrough", effort or "",
                     f.task_class, f.n_msgs, f.hops, f.tool_errors, f.text_len, f.sketch, now,
                     str(arm)))
            else:
                # Another hop of the same turn: the loop got deeper, errors may have accrued.
                c.execute(
                    "UPDATE turns SET hops=MAX(hops,?), tool_errors=MAX(tool_errors,?),"
                    " n_msgs=MAX(n_msgs,?) WHERE id=?",
                    (f.hops, f.tool_errors, f.n_msgs, row[0]))
            if f.turn_idx > 0:
                prev = c.execute(
                    "SELECT id, sketch FROM turns WHERE conv=? AND turn_idx=? AND family=?"
                    " AND sim_next IS NULL", (f.conv, f.turn_idx - 1, family)).fetchone()
                if prev is not None:
                    s = similarity(prev[1], f.sketch)
                    if s is not None:
                        c.execute("UPDATE turns SET sim_next=?, ts_next=? WHERE id=?",
                                  (s, now, prev[0]))
            if now - self._last_purge > PURGE_EVERY_S:
                self._last_purge = now
                c.execute("DELETE FROM turns WHERE ts < ?", (now - RETENTION_DAYS * 86400,))

    def set_status(self, conv: str, turn_idx: int, family: str, status: Any) -> None:
        try:
            st = int(status)
        except (TypeError, ValueError):
            return
        with self._lock, self._conn() as c:
            c.execute("UPDATE turns SET status=? WHERE conv=? AND turn_idx=? AND family=?",
                      (st, conv, turn_idx, family))

    def purge(self, days: int = RETENTION_DAYS, now: Optional[float] = None) -> int:
        cutoff = (now if now is not None else time.time()) - days * 86400
        with self._lock, self._conn() as c:
            return c.execute("DELETE FROM turns WHERE ts < ?", (cutoff,)).rowcount

    def rows(self) -> list:
        with self._conn() as c:
            c.row_factory = sqlite3.Row
            return [dict(r) for r in c.execute("SELECT * FROM turns ORDER BY id")]

    def report(self, tau: float = DEFAULT_REASK_SIM) -> dict:
        """Counts for the phase B gate. `reasked_at_tau` is DISPLAY ONLY: the threshold is not
        validated, and silence (`sim_next IS NULL`) is excluded, never counted as success."""
        with self._conn() as c:
            total = c.execute("SELECT COUNT(*) FROM turns").fetchone()[0]
            lab = c.execute("SELECT COUNT(*) FROM turns WHERE sim_next IS NOT NULL").fetchone()[0]
            bins = [0] * 5
            for (s,) in c.execute("SELECT sim_next FROM turns WHERE sim_next IS NOT NULL"):
                bins[min(4, int(s * 5))] += 1
            cells = []
            for r in c.execute(
                    "SELECT family, tier, task_class, COUNT(*),"
                    " SUM(sim_next IS NOT NULL), SUM(sim_next >= ?), SUM(tool_errors>0)"
                    " FROM turns GROUP BY family, tier, task_class ORDER BY 1,2,3", (tau,)):
                n, nl, re_ = r[3], r[4] or 0, r[5] or 0
                cells.append({"family": r[0], "tier": r[1], "task_class": r[2], "turns": n,
                              "with_next_turn": nl, "reasked_at_tau": re_,
                              "reask_rate": (re_ / nl) if nl else None,
                              "turns_with_tool_errors": r[6] or 0})
        return {
            "turns": total, "with_next_turn": lab,
            "coverage": (lab / total) if total else None,
            "tau_display_only": tau,
            "similarity_histogram_0_to_1_in_fifths": bins,
            "cells": cells,
            "note": ("The re-ask threshold is NOT validated. A turn with no later turn is "
                     "censored, not a success. Cells with fewer than 30 labelled turns must not "
                     "influence anything (design section 8)."),
        }


# --- the request-path entry point --------------------------------------------------------

_store_lock = threading.Lock()
_stores: dict = {}


def get_store(env: Optional[dict] = None) -> Optional[LearningStore]:
    """The store for the configured path, opened lazily; None when off or when opening fails."""
    if mode(env) != "record":
        return None
    path = db_path(env)
    with _store_lock:
        st = _stores.get(path)
        if st is None:
            try:
                st = LearningStore(path)
            except Exception:
                return None
            _stores[path] = st
        return st


def _noop(_usage: Any = None) -> None:
    return None


def observe_request(body: Any, *, family: str, session: str = "", model: str = "",
                    tier: Optional[str] = None, effort: Optional[str] = None,
                    env: Optional[dict] = None, now: Optional[float] = None,
                    arm: Optional[str] = None) -> Callable[[Any], None]:
    """Record this request's turn and return an `on_complete(usage)` callback.

    Off (the default): returns a no-op and touches nothing. Never raises. `session` is accepted so
    the call site mirrors `layers.apply_request`. It is mixed into the conversation HASH (so
    identical openers in different sessions do not collide) and is NEVER stored. `arm` is the
    success_bias experiment label for this request (None when that layer did not randomise it);
    it is written only on the turn's first hop, and every hop of a turn shares one arm.
    """
    try:
        st = get_store(env)
        if st is None:
            return _noop
        f = turn_facts(body, session=session, salt=st.salt)
        if f is None:
            return _noop
        st.note_turn(f, family=str(family), model=str(model or ""), tier=tier,
                     effort=effort, now=now if now is not None else time.time(), arm=arm)
        conv, idx, fam = f.conv, f.turn_idx, str(family)

        def _done(usage: Any = None) -> None:
            try:
                status = usage.get("status") if isinstance(usage, dict) else None
                if status is not None:
                    st.set_status(conv, idx, fam, status)
            except Exception:
                return None
        return _done
    except Exception:
        return _noop


# --- command line ------------------------------------------------------------------------

def _main(argv: Iterable[str]) -> int:
    args = list(argv)
    cmd = args[0] if args else "status"
    if cmd == "status":
        print(json.dumps({"mode": mode(), "db": db_path(), "exists": os.path.exists(db_path())}))
        return 0
    path = db_path()
    if not os.path.exists(path):
        print(json.dumps({"error": "no learning database", "db": path}))
        return 1
    st = LearningStore(path)
    if cmd == "report":
        print(json.dumps(st.report(), indent=2))
        return 0
    if cmd == "purge":
        print(json.dumps({"purged": st.purge(), "retention_days": RETENTION_DAYS}))
        return 0
    print("usage: learning_store.py [status|report|purge]", file=sys.stderr)
    return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(_main(sys.argv[1:]))
