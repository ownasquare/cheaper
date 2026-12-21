"""External conversation-state memory (layer 2 of the second-wave six): `external_memory`.

WHAT IT IS
----------
A per-session store of small structured records (fact, decision, open_item, file_summary, plus
the two pinned kinds directive and error) extracted from the conversation, and a compact block
of the records that are RELEVANT to the current turn AND no longer visible to the model, appended
to the end of the last user turn. Pure library: no network, no model call, no import of `app`,
`router`, `metrics` or `store`. Off unless `CHEAPER_LAYER_EXTERNAL_MEMORY` is `shadow` or `on`.

WHAT THE SPEC ASSUMED, AND WHAT THE REPO ACTUALLY ALLOWS (each point has its evidence in
docs/infra-savings/2026-12-21-external-memory.md)
  * "After each turn extract records with a cheap call": the gateway never sees the model's reply
    (`on_complete(usage)` carries counts only), it has no key of its own, its seam is synchronous
    and the product ships no model runtime. So extraction here is DETERMINISTIC and runs on the
    NEXT request's history, which the client re-sends in full. The Haiku extractor is phase two.
  * "So the raw turns can be trimmed harder": nothing in the gateway may rewrite history (the
    preserved-thinking prefix check, layers.py header) and `clear_tool_uses` clears tool results
    only. This layer therefore NEVER removes or edits a message. It restores what the model can
    no longer see: a record is injected only when its source message is gone from the body (a
    client-side compaction) or its tool result has been cleared by the provider. Records whose
    source is still in the prompt would be paid for twice, and are injected only when the
    operator asks (`CHEAPER_MEMORY_INJECT=always`).
  * Its ledger row is `tokens_spent` (the block, an estimate). It never claims
    `cleared_input_tokens`: that saving belongs to the trim layer, and claiming it here would count
    one token twice.

SAFETY
------
  * Fail closed and never raise: a fault leaves the caller's own body untouched and is counted.
  * Stands down (skip) when thinking is requested or any thinking block is in the history: the
    block is not in the client's next resend, which would change an earlier message after a
    thinking block was produced.
  * `on` needs a client-sent session id. Without one the layer may run in `shadow` keyed by a
    conversation anchor (first human + first assistant message), which measures and never changes
    a request. A first-message hash alone collides on identical openers.
  * The block is appended with `layer_kit.append_to_last_user`: only the path to the last user turn
    is copied, so `system`, `tools` and earlier messages (the provider cache prefix) stay the same
    objects. It sits after the client's last cache breakpoint, in the uncached tail.
  * LOCAL ONLY. Records are prompt-derived text. They live in this process (RAM, bounded, TTL).
    Disk is a SECOND switch, `CHEAPER_MEMORY_DISK=1`, default off, mode 0600, opened lazily:
    nothing is ever written until the owner answers the open decision (docs section 8). No record
    text goes into a `LayerEvent`, a log line or a counter.
  * Extraction never drops a user directive or an error: both are pinned. A session that would
    exceed the pinned cap is marked overflowed and the layer stands down for it, rather than
    inject an incomplete set and call it complete.

COMPOSITION (docs section 6)
----------------------------
  * `layers.apply_request` (trim) runs first and may add a `context_management` edit; this layer
    reads `keep` from it and learns from the response's `applied_edits` which tool results the
    provider cleared. It edits nothing the trim layer owns.
  * `delta_context` / `hoist` digest the client's ORIGINAL turns, so this stage runs after them.
    It reads the conversation from the body it is given, never from another layer's edit.
"""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional

import layer_kit as lk

NAME = "external_memory"

ENV_DISK = "CHEAPER_MEMORY_DISK"           # second switch: "1"/"true"/"yes"/"on" opens the 0600 file
ENV_DB = "CHEAPER_MEMORY_DB"
ENV_INJECT = "CHEAPER_MEMORY_INJECT"       # hidden (default) | always
ENV_BLOCK_TOKENS = "CHEAPER_MEMORY_BLOCK_TOKENS"

FACT, DECISION, OPEN_ITEM, FILE_SUMMARY, DIRECTIVE, ERROR = (
    "fact", "decision", "open_item", "file_summary", "directive", "error")
KINDS = (FACT, DECISION, OPEN_ITEM, FILE_SUMMARY, DIRECTIVE, ERROR)
PINNED = frozenset({DIRECTIVE, ERROR})

# Bounds. Every one is a cost or a safety limit, not a tuned optimum.
SCAN_CHARS_PER_REQUEST = 400_000     # extraction budget; a long history is caught up over several requests
TEXT_SCAN_CAP = 60_000               # chars of one text block scanned (head and tail)
TOOL_RESULT_HEAD = 8_000             # chars of a tool result scanned for an error signature
TOOL_RESULT_TAIL = 4_000
TEXT_CAP = 480                       # chars kept per record
DEFAULT_BLOCK_TOKENS = 1_200
MIN_BLOCK_TOKENS = 120               # lower bound of the configurable cap
HEADER_TOKENS = 70                   # the block's fixed wrapper, counted before any record
MAX_SESSIONS = 32
SESSION_TTL_S = 24 * 3600
MAX_RECORDS = 500                    # non-pinned records per session
MAX_PINNED = 1_000                   # directives + errors per session
MAX_TOOL_IDS = 4_000
DEFAULT_KEEP = 3                     # layers.KEEP_CONSERVATIVE, read here without importing layers
DEFAULT_READ_OVER_IN = 0.05          # cache-read price / fresh-input price; the 5.5 catalog rows are 0.05
CLEAR_SHARE = 0.5                    # memory may spend at most this share of what a clear saves per call
MIN_SCORE = 1.5                      # one file hit, one symbol hit, or four shared words
DISK_RETENTION_S = 7 * 24 * 3600

MARKER_OPEN = '<cheaper-memory v="1">'
MARKER_CLOSE = "</cheaper-memory>"
_MARKER_STEM = "<cheaper-memory"

_TRUE = ("1", "true", "yes", "on")

# ----------------------------------------------------------------------------- patterns

_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9`\"'(\[])|\n+")
_WS = re.compile(r"\s+")

_EXT = (r"(?:py|js|jsx|mjs|cjs|ts|tsx|json|md|mdx|toml|ya?ml|html?|css|scss|sh|bash|zsh|rs|go|java|kt|"
        r"swift|c|h|hpp|cpp|cc|rb|php|sql|txt|cfg|ini|lock|env|mdc)")
_PATH = re.compile(r"(?<![\w/.\-])((?:[\w.\-]+/)+[\w.\-]*\w|[\w\-]+(?:\.[\w\-]+)*\." + _EXT + r")\b")
_SYM_TICK = re.compile(r"`([A-Za-z_][\w.]{2,60})`")
_SYM_SNAKE = re.compile(r"\b[a-z][a-z0-9]*(?:_[a-z0-9]+)+\b")
_SYM_CAMEL = re.compile(r"\b[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+\b")
_SYM_CALL = re.compile(r"\b([A-Za-z_]\w{3,40})\(")
_WORD = re.compile(r"[a-z0-9]{4,}")

_DIRECTIVE_CUE = re.compile(
    r"\b(always|never|must(?: not)?|do not|don'?t|do n'?t|make sure|be sure to|ensure|from now on|"
    r"remember (?:to|that)|stop (?:doing|using)|no more|should not|shouldn'?t|not allowed|"
    r"only (?:use|touch|change|edit|modify)|without (?:changing|touching|editing|modifying|breaking)|"
    r"under no circumstances)\b", re.I)
_DECISION_CUE = re.compile(
    r"\b(decided|we(?:'ll| will) (?:use|go with|keep|switch)|i(?:'ll| will) (?:use|go with)|"
    r"going with|settled on|chose|chosen|the plan is|the approach is|will use|let'?s use)\b", re.I)
_OPEN_CUE = re.compile(
    r"\b(todo|to-do|still need(?:s)? to|remaining|next step|follow[- ]up|left to do|not yet|"
    r"still (?:fails|failing|broken)|pending|unresolved|blocked)\b", re.I)
_FACT_CUE = re.compile(
    r"\b(is defined in|are defined in|lives in|is located in|depends on|listens on|is stored in|"
    r"reads from|writes to)\b", re.I)
# A bare "Traceback (most recent call last):" header says nothing; the exception line that ends the
# traceback matches `\w*(?:Error|Exception):` and is the record.
_ERROR_SIG = re.compile(
    r"(\b\w*(?:Error|Exception)\b:|\berror(?: TS\d+| E\d+)?:|"
    r"\bFAILED\b|\bpanic:|\bfatal:|\bcommand not found\b|npm ERR!|\bsegmentation fault\b)")

_READ_TOOL = re.compile(r"^(read|view|cat|open|read_?file|grep|glob|ls|search|find)", re.I)
_WRITE_TOOL = re.compile(r"(edit|write|multi_?edit|str_?replace|replace|apply_?patch|create|insert|patch)", re.I)
_PATH_KEYS = ("file_path", "path", "filepath", "notebook_path", "file")

_STOP = frozenset((
    "this that with from have will would should could there their about which what when where "
    "then than them they your into also just like make made does done here some more most only "
    "need want please file code line lines using used uses test tests").split())

# per-kind weight on top of the match score, then a mild recency lift
_KIND_W = {DECISION: 1.2, OPEN_ITEM: 1.0, FILE_SUMMARY: 0.9, FACT: 0.8, ERROR: 1.0, DIRECTIVE: 1.0}
_ORDER = (DIRECTIVE, DECISION, OPEN_ITEM, FILE_SUMMARY, ERROR, FACT)
_TITLE = {DIRECTIVE: "Directives", DECISION: "Decisions", OPEN_ITEM: "Open items",
          FILE_SUMMARY: "Files", ERROR: "Errors", FACT: "Facts"}


# ------------------------------------------------------------------------------- records


@dataclass(frozen=True)
class Record:
    id: str
    kind: str
    text: str
    refs: tuple = ()          # lowercased file paths, basenames and symbols this record is about
    src_idx: int = 0          # index of the message it arose from
    src_fp: str = ""          # fingerprint of that message when it was read
    tool_id: str = ""         # tool_use id when it arose from a tool call or result
    src: str = "user"         # user | assistant | tool
    conf: float = 0.5
    truncated: bool = False


def _hid(kind: str, text: str) -> str:
    return hashlib.blake2b((kind + "|" + _WS.sub(" ", text).strip().lower()).encode("utf-8", "replace"),
                           digest_size=8).hexdigest()


def _clamp(text: str, cap: int = TEXT_CAP) -> tuple:
    t = _WS.sub(" ", text).strip()
    if len(t) <= cap:
        return t, False
    return t[: cap - 1] + "\u2026", True


def msg_fp(msg: Any) -> str:
    """A cheap identity for a message: role, shape and the first few characters. Used only to ask
    'is the message this record came from still at the same place in the body?'"""
    try:
        role = str(msg.get("role", ""))
        c = msg.get("content")
        # The same message must hash the same whether its content is a string or the one-block list a
        # cache layer converts it to, and whether or not a `cache_control` marker was added.
        if isinstance(c, str):
            n, head, ids = len(c), c[:120], ""
        elif isinstance(c, list):
            texts = [b["text"] for b in c if isinstance(b, dict) and b.get("type") == "text"
                     and isinstance(b.get("text"), str)]
            n, head = sum(len(x) for x in texts), (texts[0][:120] if texts else "")
            ids = "|".join(str(b.get("id") or b.get("tool_use_id") or "") for b in c[:6]
                           if isinstance(b, dict) and b.get("type") in ("tool_use", "tool_result"))
        else:
            n, head, ids = -1, "?", ""
        return hashlib.blake2b(f"{role}|{n}|{head}|{ids}".encode("utf-8", "replace"), digest_size=6).hexdigest()
    except Exception:
        return ""


def refs_of(text: str) -> tuple:
    """File paths (full and basename) and symbols named in `text`, lowercased, de-duplicated."""
    out: dict = {}
    for m in _PATH.finditer(text):
        p = m.group(1).lower().strip("./")
        if p:
            out[p] = None
            base = p.rsplit("/", 1)[-1]
            if base:
                out[base] = None
    for rx in (_SYM_TICK, _SYM_CALL):
        for m in rx.finditer(text):
            out[m.group(1).lower()] = None
    for rx in (_SYM_SNAKE, _SYM_CAMEL):
        for m in rx.finditer(text):
            out[m.group(0).lower()] = None
    return tuple(list(out)[:24])


def words_of(text: str) -> frozenset:
    return frozenset(w for w in _WORD.findall(text.lower()) if w not in _STOP)


# ------------------------------------------------------------------------------ extraction


def _cap_text(t: str) -> str:
    if len(t) <= TEXT_SCAN_CAP:
        return t
    return t[: TEXT_SCAN_CAP * 2 // 3] + "\n" + t[-(TEXT_SCAN_CAP // 3):]


def _block_text(content: Any) -> str:
    """Text blocks of a user or assistant `content`, harness reminders and our own block removed."""
    if isinstance(content, str):
        t = content
    elif isinstance(content, list):
        t = "\n".join(b["text"] for b in content
                      if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))
    else:
        return ""
    if _MARKER_STEM in t:
        t = t.split(_MARKER_STEM, 1)[0]
    return _cap_text(_REMINDER.sub(" ", t))


def _tool_result_text(block: dict) -> str:
    c = block.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(b["text"] for b in c
                         if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))
    return ""


def _sentences(text: str) -> Iterable:
    for s in _SENT_SPLIT.split(text):
        s = s.strip()
        if len(s) >= 12:
            yield s


def _mk(kind, text, *, idx, fp, tool_id="", src, conf, extra_refs=(), cut=False) -> Record:
    t, trunc = _clamp(text)
    trunc = trunc or cut
    refs = tuple(dict.fromkeys(list(refs_of(text)) + list(extra_refs)))[:24]
    return Record(_hid(kind, t), kind, t, refs, idx, fp, tool_id, src, conf, trunc)


def _file_path_of(inp: Any) -> str:
    if isinstance(inp, dict):
        for k in _PATH_KEYS:
            v = inp.get(k)
            if isinstance(v, str) and 0 < len(v) <= 300:
                return v
    return ""


class _Files:
    """Per-session tally that turns tool calls into one file_summary record per path. Each tool call
    is counted once, however many times the history is re-read."""

    def __init__(self) -> None:
        self.by_path: dict = {}
        self.seen: set = set()

    def note(self, path: str, op: str, idx: int, fp: str, tool_id: str) -> Optional[Record]:
        if tool_id in self.seen:
            return None
        if len(self.seen) < MAX_TOOL_IDS:
            self.seen.add(tool_id)
        d = self.by_path.setdefault(path, {"read": 0, "edit": 0})
        d[op] += 1
        bits = []
        if d["edit"]:
            bits.append(f"edited {d['edit']}x")
        if d["read"]:
            bits.append(f"read {d['read']}x")
        text = f"{path}: " + ", ".join(bits) + f" (last at message {idx})"
        refs = tuple(dict.fromkeys((path.lower().strip("./"), path.lower().rsplit("/", 1)[-1])))
        return Record(_hid(FILE_SUMMARY, path), FILE_SUMMARY, text[:TEXT_CAP], refs, idx, fp,
                      "", "tool", 0.9, False)      # the call stays visible when its result is cleared


def extract_message(i: int, msg: Any, state: "SessionState", first_human: bool) -> list:
    """Records from one message. Deterministic, bounded, never raises."""
    out: list = []
    try:
        role = msg.get("role")
        content = msg.get("content")
        fp = msg_fp(msg)
        if role == "user":
            text = _block_text(content)
            if text.strip():
                covered = False
                if first_human:
                    first = _mk(DIRECTIVE, text, idx=i, fp=fp, src="user", conf=1.0)
                    out.append(first)
                    covered = not first.truncated
                for s in dict.fromkeys(_sentences(text)):         # an identical sentence is one record
                    if _DIRECTIVE_CUE.search(s):
                        if not covered:
                            m = _DIRECTIVE_CUE.search(s)
                            w, cut = (s, False) if len(s) <= TEXT_CAP else (s[max(0, m.start() - 160):][:TEXT_CAP], True)
                            out.append(_mk(DIRECTIVE, w, idx=i, fp=fp, src="user", conf=0.8, cut=cut))
                    elif _OPEN_CUE.search(s):
                        out.append(_mk(OPEN_ITEM, s, idx=i, fp=fp, src="user", conf=0.5))
            if isinstance(content, list):
                for b in content:
                    if not (isinstance(b, dict) and b.get("type") == "tool_result"):
                        continue
                    tid = str(b.get("tool_use_id") or "")
                    raw = _tool_result_text(b)
                    head = raw[:TOOL_RESULT_HEAD]
                    tail = raw[-TOOL_RESULT_TAIL:] if len(raw) > TOOL_RESULT_HEAD else ""
                    paths = state.tool_paths.get(tid, ())
                    if b.get("is_error") is True:
                        out.append(_mk(ERROR, head, idx=i, fp=fp, tool_id=tid, src="tool", conf=1.0,
                                       extra_refs=paths))
                        continue
                    n = 0
                    for chunk in (head, tail):
                        for ln in chunk.split("\n"):
                            if _ERROR_SIG.search(ln):
                                out.append(_mk(ERROR, ln, idx=i, fp=fp, tool_id=tid, src="tool",
                                               conf=0.7, extra_refs=paths))
                                n += 1
                                if n >= 2:
                                    break
                        if n >= 2:
                            break
        elif role == "assistant":
            text = _block_text(content)
            d = o = f = 0
            for s in _sentences(text):
                if d < 4 and _DECISION_CUE.search(s):
                    out.append(_mk(DECISION, s, idx=i, fp=fp, src="assistant", conf=0.6))
                    d += 1
                elif o < 3 and _OPEN_CUE.search(s):
                    out.append(_mk(OPEN_ITEM, s, idx=i, fp=fp, src="assistant", conf=0.5))
                    o += 1
                elif f < 3 and _FACT_CUE.search(s) and refs_of(s):
                    out.append(_mk(FACT, s, idx=i, fp=fp, src="assistant", conf=0.4))
                    f += 1
            if isinstance(content, list):
                for b in content:
                    if not (isinstance(b, dict) and b.get("type") == "tool_use"):
                        continue
                    tid = str(b.get("id") or "")
                    path = _file_path_of(b.get("input"))
                    if tid and path:
                        if len(state.tool_paths) < MAX_TOOL_IDS:
                            state.tool_paths[tid] = (path.lower().strip("./"), path.lower().rsplit("/", 1)[-1])
                        name = str(b.get("name") or "")
                        op = "edit" if _WRITE_TOOL.search(name) else ("read" if _READ_TOOL.search(name) else "")
                        if op:
                            rec = state.files.note(path, op, i, fp, tid)
                            if rec is not None:
                                out.append(rec)
    except Exception:
        state.errors += 1
    return out


def _msg_cost(msg: Any) -> int:
    """Characters the extractor will actually scan in `msg`, for the per-request budget."""
    try:
        c = msg.get("content")
        if isinstance(c, str):
            return min(len(c), TEXT_SCAN_CAP)
        n = 0
        for b in c or ():
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_result":
                n += min(len(_tool_result_text(b)), TOOL_RESULT_HEAD + TOOL_RESULT_TAIL)
            elif isinstance(b.get("text"), str):
                n += min(len(b["text"]), TEXT_SCAN_CAP)
            else:
                n += 64
        return n
    except Exception:
        return 0


# ----------------------------------------------------------------------------------- stores


class SessionState:
    __slots__ = ("records", "wm", "wm_fp", "files", "tool_paths", "clearing_active", "cleared_tokens",
                 "pinned_overflow", "errors", "last_seen", "loaded", "scanned_chars", "partial")

    def __init__(self) -> None:
        self.records: dict = {}
        self.wm = 0
        self.wm_fp = ""
        self.files = _Files()
        self.tool_paths: dict = {}
        self.clearing_active = False
        self.cleared_tokens = 0
        self.pinned_overflow = 0
        self.errors = 0
        self.last_seen = time.time()
        self.loaded = False
        self.scanned_chars = 0
        self.partial = False

    def add(self, rec: Record) -> bool:
        """Upsert by id. A pinned record is never evicted; a session past the pinned cap is flagged."""
        if rec.kind in PINNED and rec.id not in self.records:
            if sum(1 for r in self.records.values() if r.kind in PINNED) >= MAX_PINNED:
                self.pinned_overflow += 1
                return False
        self.records[rec.id] = rec
        if rec.kind not in PINNED:
            over = [r for r in self.records.values() if r.kind not in PINNED]
            if len(over) > MAX_RECORDS:
                over.sort(key=lambda r: r.src_idx)
                for r in over[: len(over) - MAX_RECORDS]:
                    self.records.pop(r.id, None)
        return True


class RamStore:
    """The working set: process memory only, bounded by session count and TTL."""

    def __init__(self, mirror: Optional["DiskMirror"] = None) -> None:
        self._s: "OrderedDict[str, SessionState]" = OrderedDict()
        self.lock = threading.RLock()
        self.mirror = mirror

    def state(self, key: str, now: Optional[float] = None) -> SessionState:
        now = time.time() if now is None else now
        with self.lock:
            st = self._s.get(key)
            if st is not None and now - st.last_seen > SESSION_TTL_S:
                self._s.pop(key, None)
                st = None
            if st is None:
                st = SessionState()
                self._s[key] = st
                while len(self._s) > MAX_SESSIONS:
                    self._s.popitem(last=False)
            self._s.move_to_end(key)
            st.last_seen = now
            if self.mirror is not None and not st.loaded:
                st.loaded = True
                for r in self.mirror.load(key):
                    st.add(r)
            return st

    def flush(self, key: str, recs: list) -> None:
        if self.mirror is not None and recs:
            self.mirror.save(key, recs)

    def sessions(self) -> int:
        with self.lock:
            return len(self._s)

    def forget(self, key: str) -> None:
        with self.lock:
            self._s.pop(key, None)
        if self.mirror is not None:
            self.mirror.forget(key)


class DiskMirror:
    """Optional write-through copy of the records, in a SQLite file of mode 0600.

    Opened lazily and only when the second switch is set, so with the switch unset nothing is
    created, opened or written. Holds derivatives of user content, so it gets the protection
    `metrics.db` gets: owner-only, never exported, seven-day retention."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._db: Optional[sqlite3.Connection] = None
        self._lock = threading.Lock()
        self.errors = 0

    def _open(self) -> sqlite3.Connection:
        if self._db is None:
            d = os.path.dirname(self.path) or "."
            os.makedirs(d, mode=0o700, exist_ok=True)
            fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
            os.close(fd)
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass
            for attempt in (1, 2):
                db = sqlite3.connect(self.path, timeout=2.0, check_same_thread=False)
                try:
                    # A MEMORY journal and no fsync: opening and writing stay in the low milliseconds even on
                    # a slow volume (a journal file created and deleted per commit was 100 to 300 ms there).
                    # A crash can damage this copy, which is only derived data: a damaged file is replaced
                    # once and the next requests refill it.
                    db.execute("PRAGMA journal_mode=MEMORY")
                    db.execute("PRAGMA synchronous=OFF")
                    db.execute("CREATE TABLE IF NOT EXISTS mem (sess TEXT, id TEXT, kind TEXT, text TEXT, refs TEXT,"
                               " src_idx INTEGER, src_fp TEXT, tool_id TEXT, src TEXT, conf REAL, trunc INTEGER,"
                               " ts REAL, PRIMARY KEY (sess, id))")
                    db.execute("DELETE FROM mem WHERE ts < ?", (time.time() - DISK_RETENTION_S,))
                    db.commit()
                    break
                except sqlite3.DatabaseError:
                    db.close()
                    if attempt == 2:
                        raise
                    os.remove(self.path)
                    os.close(os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600))
            self._db = db
        return self._db

    def save(self, key: str, recs: list) -> None:
        try:
            with self._lock:
                db = self._open()
                now = time.time()
                db.executemany(
                    "INSERT OR REPLACE INTO mem VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    [(key, r.id, r.kind, r.text, "\x1f".join(r.refs), r.src_idx, r.src_fp, r.tool_id,
                      r.src, r.conf, int(r.truncated), now) for r in recs])
                db.commit()
        except Exception:
            self.errors += 1

    def load(self, key: str) -> list:
        try:
            with self._lock:
                db = self._open()
                rows = db.execute("SELECT id,kind,text,refs,src_idx,src_fp,tool_id,src,conf,trunc FROM mem"
                                  " WHERE sess=?", (key,)).fetchall()
            return [Record(r[0], r[1], r[2], tuple(x for x in r[3].split("\x1f") if x), r[4], r[5], r[6],
                           r[7], r[8], bool(r[9])) for r in rows]
        except Exception:
            self.errors += 1
            return []

    def forget(self, key: str) -> None:
        try:
            with self._lock:
                db = self._open()
                db.execute("DELETE FROM mem WHERE sess=?", (key,))
                db.commit()
        except Exception:
            self.errors += 1


def disk_enabled(env: Optional[Mapping[str, str]] = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(ENV_DISK, "")).strip().lower() in _TRUE


def db_path(env: Optional[Mapping[str, str]] = None) -> str:
    e = os.environ if env is None else env
    p = e.get(ENV_DB)
    return os.path.expanduser(p) if p else os.path.join(os.path.expanduser("~"), ".cheaper", "memory.db")


_STORE: Optional[RamStore] = None
_STORE_LOCK = threading.Lock()


def default_store(env: Optional[Mapping[str, str]] = None) -> RamStore:
    """The process-wide store. The disk mirror is attached only when the second switch is set."""
    global _STORE
    with _STORE_LOCK:
        want_disk = disk_enabled(env)
        if _STORE is None or (want_disk and _STORE.mirror is None):
            _STORE = RamStore(DiskMirror(db_path(env)) if want_disk else None)
        return _STORE


def reset_default_store() -> None:
    global _STORE
    with _STORE_LOCK:
        _STORE = None


# ----------------------------------------------------------------------------- session key


def session_key(session: str, body: Any, *, allow_anchor: bool) -> tuple:
    """(key, kind) or (None, reason). A client-sent id is hashed; the anchor is hashed too.

    The anchor is the first human message plus the first assistant message. It is used only when
    `allow_anchor` (shadow): two conversations with the same opener but a different first reply do
    not share it, but a harness that replays an identical prefix would, and an injection must never
    cross conversations."""
    if session:
        return "s:" + hashlib.sha256(session.encode("utf-8", "replace")).hexdigest()[:16], "header"
    if not allow_anchor:
        return None, "no_session"
    try:
        msgs = body.get("messages")
        if not isinstance(msgs, list) or len(msgs) < 2:
            return None, "no_anchor"
        a, b = msgs[0], msgs[1]
        if not (isinstance(a, dict) and a.get("role") == "user" and isinstance(b, dict)
                and b.get("role") == "assistant"):
            return None, "no_anchor"
        ta, tb = _block_text(a.get("content")).strip(), _block_text(b.get("content")).strip()
        if not ta or not tb:
            return None, "no_anchor"
        h = hashlib.sha256(("anchor|" + _WS.sub(" ", ta)[:2000] + "|" + _WS.sub(" ", tb)[:2000])
                           .encode("utf-8", "replace")).hexdigest()[:16]
        return "a:" + h, "anchor"
    except Exception:
        return None, "no_anchor"


def history_has_thinking(body: Any) -> bool:
    for m in body.get("messages") or ():
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") in ("thinking", "redacted_thinking")
                                       for b in c):
            return True
    return False


# ------------------------------------------------------------------------------- ingestion


def ingest(body: dict, state: SessionState, *, budget: int = SCAN_CHARS_PER_REQUEST) -> list:
    """Extract from the messages not yet seen, oldest first, within `budget` characters.

    The client resends the whole transcript, so the watermark is only an optimisation: a changed
    history (a compaction replaced the early turns) is detected by the fingerprint of the last
    message already read, and the scan restarts from the top. Records are keyed by content hash,
    so re-reading is harmless, and records from turns the client dropped are KEPT: that is the
    case this layer exists for. Returns the records added or changed."""
    msgs = body.get("messages") or []
    n = len(msgs)
    wm = state.wm
    if wm > n or (wm > 0 and msg_fp(msgs[wm - 1]) != state.wm_fp):
        wm = 0
    spent = 0
    changed: list = []
    first_human_idx = next((i for i, m in enumerate(msgs) if isinstance(m, dict) and m.get("role") == "user"
                            and _block_text(m.get("content")).strip()), -1)
    i = wm
    while i < n:
        m = msgs[i]
        cost = _msg_cost(m)
        if spent and spent + cost > budget:
            break
        spent += cost
        for r in extract_message(i, m, state, first_human=(i == first_human_idx)):
            before = state.records.get(r.id)
            if state.add(r) and before != r:
                changed.append(r)
        i += 1
    state.wm = i
    state.wm_fp = msg_fp(msgs[i - 1]) if i > 0 else ""
    state.scanned_chars = spent
    state.partial = i < n
    return changed


# ---------------------------------------------------------------------------------- selection


def cleared_tool_ids(msgs: list, keep: int) -> set:
    """Tool-use ids the provider's `clear_tool_uses` would have removed: all but the last `keep`."""
    ids: list = []
    for m in msgs:
        c = m.get("content") if isinstance(m, dict) and m.get("role") == "assistant" else None
        if isinstance(c, list):
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("id"):
                    ids.append(str(b["id"]))
    if keep <= 0:
        return set(ids)
    return set(ids[:-keep]) if len(ids) > keep else set()


def trim_keep(body: dict) -> int:
    """`keep` of the request's own `clear_tool_uses` edit, or the conservative default."""
    try:
        for e in (body.get("context_management") or {}).get("edits") or ():
            if isinstance(e, dict) and str(e.get("type", "")).startswith("clear_tool_uses"):
                v = (e.get("keep") or {}).get("value")
                if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
                    return v
    except Exception:
        pass
    return DEFAULT_KEEP


def hidden_reason(rec: Record, msgs: list, cleared: set, clearing_active: bool, fps: dict) -> Optional[str]:
    """None when the model can still see the source of `rec`; else 'absent' or 'cleared'."""
    i = rec.src_idx
    if i >= len(msgs):
        return "absent"
    fp = fps.get(i)
    if fp is None:
        fp = fps[i] = msg_fp(msgs[i])
    if fp != rec.src_fp:
        return "absent"
    if clearing_active and rec.tool_id and rec.tool_id in cleared:
        return "cleared"
    return None


def current_turn(body: dict) -> tuple:
    """(words, refs) of what the model is working on now: the last human text and the paths in the
    last assistant turn's tool calls."""
    msgs = body.get("messages") or []
    text = ""
    for m in reversed(msgs):
        if isinstance(m, dict) and m.get("role") == "user":
            t = _block_text(m.get("content")).strip()
            if t:
                text = t[:6000]
                break
    extra = ""
    for m in reversed(msgs):
        if isinstance(m, dict) and m.get("role") == "assistant" and isinstance(m.get("content"), list):
            for b in m["content"]:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    p = _file_path_of(b.get("input"))
                    if p:
                        extra += " " + p
            break
    return words_of(text), set(refs_of(text + " " + extra))


def score(rec: Record, qwords: frozenset, qrefs: set, now_idx: int) -> float:
    hits_f = hits_s = 0
    for r in rec.refs:
        if r in qrefs:
            if "." in r or "/" in r:
                hits_f += 1
            else:
                hits_s += 1
    wh = len(words_of(rec.text) & qwords)
    s = 3.0 * min(hits_f, 2) + 2.0 * min(hits_s, 3) + 0.4 * min(wh, 5)
    if s <= 0.0:
        return 0.0
    age = max(0, now_idx - rec.src_idx)
    return s * _KIND_W.get(rec.kind, 1.0) * (1.0 + 0.5 / (1.0 + age / 40.0))


def affordable_block_tokens(cleared_tokens: int, read_over_in: float, *, share: float = CLEAR_SHARE) -> int:
    """Largest block, in tokens, whose per-call cost at the fresh-input rate stays under `share`
    of what the provider's clear saves per call at the cache-read rate.

        block * r_in  <=  share * cleared * r_read   ->   block <= share * cleared * (r_read / r_in)

    This is the per-call margin only. The one-time cache rewrite a clear causes is not in it
    (`net_saving` has it), so passing this gate does not make a clear profitable."""
    if cleared_tokens <= 0 or read_over_in <= 0:
        return 0
    return int(share * cleared_tokens * read_over_in)


def read_over_in_for(model: str) -> tuple:
    """(ratio, basis). The served model's cache-read over fresh-input price from the catalog, or
    the default when the model is not priced or the catalog cannot be read."""
    try:
        import pricing
        entry = pricing.resolve_model(model)
        if entry:
            rt = pricing.rates_for(entry, input_tokens=100_000)
            if rt and rt.get("in") and rt.get("cacheRead") is not None:
                return float(rt["cacheRead"]) / float(rt["in"]), "catalog"
    except Exception:
        pass
    return DEFAULT_READ_OVER_IN, "default"


def net_saving(*, cleared_tokens: int, tail_tokens: int, block_tokens: int, calls: int,
               rates: Mapping[str, Any], write: str = "cacheWrite") -> dict:
    """Dollar effect of: provider clears `cleared_tokens`, `block_tokens` of memory ride in every
    later call, over `calls` later calls. `tail_tokens` is the prompt after the cleared region, which
    the first call after a clear must WRITE to the cache instead of reading.

    Rates are dollars per million tokens (catalog shape: in, cacheRead, cacheWrite, cacheWrite1h).
    Returns the per-call margin, the one-time rewrite, the net over `calls`, the memory cost per
    call, and the break-even call count (None when the per-call margin is not positive)."""
    r_in, r_read, r_w = float(rates["in"]), float(rates["cacheRead"]), float(rates[write])
    per_call = (cleared_tokens * r_read - block_tokens * r_in) / 1e6
    once = tail_tokens * (r_w - r_read) / 1e6
    return {"per_call": per_call, "one_time": once, "net": calls * per_call - once,
            "break_even_calls": (once / per_call) if per_call > 0 else None,
            "memory_cost_per_call": block_tokens * r_in / 1e6}


# --------------------------------------------------------------------------------- the block


@dataclass
class Plan:
    apply: bool = False
    reason: str = "ok"
    block: Optional[str] = None
    block_tokens: int = 0
    selected: int = 0
    hidden: int = 0
    total: int = 0
    by_kind: dict = field(default_factory=dict)
    by_reason: dict = field(default_factory=dict)
    pinned_complete: bool = True


def render(recs: list) -> str:
    by: dict = {}
    for r in recs:
        by.setdefault(r.kind, []).append(r)
    out = [MARKER_OPEN,
           "Derived by the gateway from earlier turns of this session. The transcript is authoritative; "
           "this only restores details the visible history no longer holds."]
    for k in _ORDER:
        if k in by:
            out.append(_TITLE[k] + ":")
            out.extend(f"- {r.text}" for r in sorted(by[k], key=lambda r: r.src_idx))
    out.append(MARKER_CLOSE)
    return "\n".join(out)


def plan_memory(body: dict, state: SessionState, *, inject: str = "hidden", block_cap: int = DEFAULT_BLOCK_TOKENS,
                read_over_in: float = DEFAULT_READ_OVER_IN) -> Plan:
    msgs = body.get("messages") or []
    p = Plan(total=len(state.records))
    if state.pinned_overflow:
        p.reason, p.pinned_complete = "pinned_overflow", False
        return p
    cleared = cleared_tool_ids(msgs, trim_keep(body)) if state.clearing_active else set()
    fps: dict = {}
    cand: list = []
    for r in state.records.values():
        why = hidden_reason(r, msgs, cleared, state.clearing_active, fps)
        if why is None:
            if inject != "always":
                continue
            why = "visible"
        cand.append((r, why))
    p.hidden = len(cand)
    if not cand:
        p.reason = "nothing_hidden"
        return p
    qwords, qrefs = current_turn(body)
    allow_clear = affordable_block_tokens(state.cleared_tokens, read_over_in) if state.clearing_active else 0
    chosen: list = []
    used = {"spent": HEADER_TOKENS, "clear": 0, "refused_economics": False}

    def take(r: Record, why: str) -> bool:
        t = lk.est_tokens(len(r.text) + 3)
        if used["spent"] + t > block_cap:
            return False
        if why == "cleared" and used["clear"] + t > allow_clear:
            used["refused_economics"] = True
            return False
        chosen.append(r)
        used["spent"] += t
        if why == "cleared":
            used["clear"] += t
        return True

    for r, why in cand:                                     # directives: all or nothing
        if r.kind == DIRECTIVE and not take(r, why):
            p.reason, p.pinned_complete = "pinned_over_budget", False
            return p
    scored = []
    for r, why in cand:
        if r.kind != DIRECTIVE:
            s = score(r, qwords, qrefs, len(msgs))
            if s >= MIN_SCORE:
                scored.append((s, r, why))
    taken = {id(x[1]) for x in scored}
    for r, why in sorted((c for c in cand if c[0].kind == ERROR), key=lambda c: -c[0].src_idx)[:2]:
        if id(r) not in taken:                              # the latest two errors ride regardless of match
            scored.append((MIN_SCORE, r, why))
    scored.sort(key=lambda x: -x[0])
    for s, r, why in scored:
        take(r, why)
    if not chosen:
        p.reason = "uneconomic" if used["refused_economics"] else "nothing_relevant"
        return p
    block = render(chosen)
    p.block, p.block_tokens, p.selected = block, lk.est_tokens(len(block)), len(chosen)
    for r in chosen:
        p.by_kind[r.kind] = p.by_kind.get(r.kind, 0) + 1
    for _, why in cand:
        p.by_reason[why] = p.by_reason.get(why, 0) + 1
    p.apply = True
    return p


# -------------------------------------------------------------------------------- the layer


@dataclass
class MemoryCtx:
    mode: str
    key: Optional[str]
    session: str
    applied: bool
    block_tokens: int
    store: Any = None


def _block_cap(env: Optional[Mapping[str, str]]) -> int:
    e = os.environ if env is None else env
    try:
        v = int(str(e.get(ENV_BLOCK_TOKENS, "")).strip())
        return v if MIN_BLOCK_TOKENS <= v <= 20_000 else DEFAULT_BLOCK_TOKENS
    except ValueError:
        return DEFAULT_BLOCK_TOKENS


def _decide(body, provider, headers, session, env, store, mode, model, read_over_in) -> tuple:
    """(plan, key, key_kind, store). Extraction happens here, in `shadow` and `on` alike."""
    if provider != "anthropic":
        return Plan(reason="provider"), None, "", store
    if not lk.is_anthropic_messages(body):
        return Plan(reason="shape"), None, "", store
    if lk.has_thinking(body) or history_has_thinking(body):
        return Plan(reason="thinking"), None, "", store
    if lk.last_user_index(body) is None:
        return Plan(reason="no_user_turn"), None, "", store
    key, kind = session_key(session, body, allow_anchor=(mode == "shadow"))
    if key is None:
        return Plan(reason=kind), None, "", store
    st_store = store if store is not None else default_store(env)
    e = os.environ if env is None else env
    inject = "always" if str(e.get(ENV_INJECT, "")).strip().lower() == "always" else "hidden"
    if read_over_in is None:
        read_over_in = read_over_in_for(model)[0] if model else DEFAULT_READ_OVER_IN
    with st_store.lock:
        state = st_store.state(key)
        changed = ingest(body, state)
        plan = plan_memory(body, state, inject=inject, block_cap=_block_cap(env), read_over_in=read_over_in)
    st_store.flush(key, changed)
    return plan, key, kind, st_store


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None, store: Optional[RamStore] = None,
                model: str = "", read_over_in: Optional[float] = None, apply_to: Any = None) -> tuple:
    """Returns `(body, ctx)`. `ctx` is None when the layer is off: nothing was read, stored or
    recorded, no cost beyond one environment read. In `shadow` the whole decision is made and
    recorded and the caller's own body is returned. Never raises."""
    mode = lk.layer_mode(NAME, headers, env)
    if mode == "off":
        return (body if apply_to is None else apply_to), None
    key, kind, used_store, applied = None, "", store, False
    new_body = body if apply_to is None else apply_to
    with lk.timed() as t:
        try:
            plan, key, kind, used_store = _decide(body, provider, headers, session, env, store, mode,
                                                  model, read_over_in)
            if mode == "on" and plan.apply and plan.block:
                nb = lk.append_to_last_user(new_body, plan.block)
                if nb is not None:
                    new_body, applied = nb, True
                else:
                    plan.reason, plan.apply = "last_turn_unusable", False
        except Exception as exc:            # a layer fault must never reach the request
            plan = Plan(reason="error:" + type(exc).__name__)
            new_body = body if apply_to is None else apply_to
    action = "apply" if applied else ("shadow" if (mode == "shadow" and plan.apply) else "skip:" + plan.reason)
    lk.emit(sink, lk.LayerEvent(
        NAME, mode, action, applied, session=session, reason=plan.reason, overhead_ms=t.ms,
        est_tokens_avoided=None,
        detail={"key_kind": kind, "records": plan.total, "hidden": plan.hidden, "selected": plan.selected,
                "by_kind": dict(plan.by_kind), "by_reason": dict(plan.by_reason),
                "tokens_spent_est": plan.block_tokens if applied else 0,
                "would_spend_est": plan.block_tokens if plan.apply else 0,
                "spent_basis": "chars_over_3.5", "pinned_complete": plan.pinned_complete}))
    return new_body, MemoryCtx(mode, key, session, applied, plan.block_tokens if applied else 0, used_store)


def post_usage(ctx: Optional[MemoryCtx], usage: Optional[Mapping[str, Any]], *, sink: Any = None) -> None:
    """Learn from the response which tool results the provider cleared, and record the outcome.
    Never raises. `usage` is the gateway's raw usage dict (it carries `applied_edits`)."""
    if ctx is None or ctx.key is None:
        return
    try:
        u = usage if isinstance(usage, Mapping) else {}
        store = ctx.store if ctx.store is not None else default_store()
        with store.lock:
            st = store.state(ctx.key)
            if u.get("usage_source") == "body" and u.get("status") in (None, 200):
                total = 0
                for e in u.get("applied_edits") or ():
                    if isinstance(e, Mapping) and str(e.get("type", "")).startswith("clear_tool_uses"):
                        v = e.get("cleared_input_tokens")
                        if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < (1 << 40):
                            total += v
                st.clearing_active, st.cleared_tokens = total > 0, total
            cleared, active = st.cleared_tokens, st.clearing_active
        observed = {k: u.get(k) for k in ("input_tokens", "output_tokens", "cache_read", "cache_create_5m",
                                          "cache_create_1h") if u.get(k) is not None} or None
        lk.emit(sink, lk.LayerEvent(
            NAME, ctx.mode, "observe", ctx.applied, session=ctx.session, observed=observed,
            est_tokens_avoided=None,
            detail={"cleared_input_tokens": cleared, "clearing_active": active,
                    "tokens_spent_est": ctx.block_tokens, "spent_basis": "chars_over_3.5"}))
    except Exception:
        pass
