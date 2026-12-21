"""Layer: predictive tool-result field pruning (set-normalization set, spec section 5), PHASE TWO.

THIS IS A SHADOW LIBRARY. It never rewrites a request, `on` is clamped to `shadow`, and nothing calls it.

WHAT THE SPEC ASKED FOR
-----------------------
Track, per tool and per session, which fields of a JSON tool result the model referenced in its
later output; omit the fields nobody referenced from the next result of that tool.

WHAT THE GATEWAY CAN DO ABOUT IT (observed on origin/dev; docs/infra-savings/2026-12-21-setnorm-set-field-prune.md)
  * It sees the model's output only when the client re-sends it as history, so "referenced" is read
    from the NEXT request's assistant blocks (text, `tool_use` input, and thinking text when present).
  * A result is part of the re-sent prefix, so the decision is taken ONCE, the first time a result
    appears in the LAST user message, and is memoized by (session, tool_use_id, content digest). A result
    first seen in history is never decided: deciding late moves the cached prefix.
  * A pruned field cannot be asked for back. The model talks to the harness, not the gateway, and the
    harness holds the original. "The full result remains in the local cache" has no wire path, so
    nothing here keeps a copy of a field name, a value or a text. State is tool names, session and tool-use
    ids, digests, 6-byte path hashes, sizes and counts.
  * "Referenced" is a PROXY (a key name or a value appears in later assistant text). It has false
    negatives (a field used to branch, compare or aggregate is never quoted), so this module also counts
    LATE REFERENCES: a path it would have pruned that a later turn then referenced. That count is the
    only honest lower bound on the loss, and it is why the layer ships in shadow.

WHAT IT REFUSES
---------------
Anything that is not a top-level JSON object in a text-only, non-error `tool_result`; a body above
MAX_RESULT_BYTES; an empty `session` (the header `x-session-id` is absent on the gateway's own ledger,
so per-session state would merge unrelated conversations); a result first seen in history; a path in
the required-field override. It never raises: a fault is counted and the caller's data is untouched.

KILL SWITCHES (same as every layer): CHEAPER_LAYER_FIELD_PRUNE, CHEAPER_LAYERS_DISABLE, header
x-cheaper-layers-off. The name is not in `layer_kit.LAYERS` until the registration commit, so `mode_for`
reads the same variables itself and the module works before and after that commit.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional

import layer_kit as lk
import layers

LAYER = "field_prune"
MAX_RESULT_BYTES = 262_144          # a larger result is a no-op (and is never parsed)
MAX_NODES = 4_000                   # flatten stops, and the result is a no-op, past this
MAX_DEPTH = 8
WINDOW = 5                          # recent results of one tool an access count looks back over
MIN_OBS = 3                         # a path is prunable only after this many earlier results carried it
SCAN_TURNS = 4                      # assistant turns after a result that count as "subsequent output"
MIN_VALUE_LEN = 4                   # a string shorter than this is never matched by value
MIN_NAME_LEN = 3                    # a key shorter than this is never matched by name
MAX_SESSIONS = 200
MAX_TOOLS = 32                      # tools tracked per session
MAX_DECISIONS = 4_000               # memo bound; eviction is counted
MAX_VALUES_PER_PATH = 16
REQUIRED_ENV = "CHEAPER_FIELD_PRUNE_REQUIRED"      # "tool:path,path;other:path" ("*" = any tool)
COUNTERS = layers.Counters()
BASIS = "reserialized_minus_pruned_chars_over_3.5"

_SEP = "\x1f"
Path = tuple                          # ("head", "repo", "id") ; an array level is the element "[]"


def mode_for(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """off | shadow | on for this layer, fail-closed. `on` is accepted and then clamped by `observe`."""
    if LAYER in lk.LAYERS:
        return lk.layer_mode(LAYER, headers, env)
    env = os.environ if env is None else env
    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in ("1", "true", "yes", "on"):
        return "off"
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None:
        names = {p.strip().lower() for p in kill.split(",") if p.strip()}
        if names & {"all", "1", "true", "yes", LAYER}:
            return "off"
    raw = str(env.get(lk.ENV_PREFIX + LAYER.upper(), "off")).strip().lower()
    return raw if raw in lk.MODES else "off"


def phash(path: Path) -> int:
    """A 6-byte hash of a path. State holds these, never the key names."""
    return int.from_bytes(hashlib.blake2b(_SEP.join(path).encode("utf-8", "replace"), digest_size=6).digest(), "big")


def digest(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8", "replace"), digest_size=8).hexdigest()


def parse_result_object(content: Any) -> Optional[tuple]:
    """`(object, text)` when a tool_result's content is ONE JSON object in text, else None.

    Eligible: a str, or a list holding exactly one `text` block. Not eligible: an image, document or
    search_result block, several text blocks (one JSON document is never split across blocks), a JSON
    array or scalar, an empty object, invalid JSON, anything over MAX_RESULT_BYTES. Never raises."""
    try:
        if isinstance(content, str):
            text = content
        elif isinstance(content, list) and len(content) == 1 and isinstance(content[0], dict) \
                and content[0].get("type") == "text" and isinstance(content[0].get("text"), str):
            text = content[0]["text"]
        else:
            return None
        if len(text) > MAX_RESULT_BYTES or len(text.encode("utf-8", "replace")) > MAX_RESULT_BYTES:
            return None
        s = text.strip()
        if not s.startswith("{"):
            return None
        obj = json.loads(s)
        return (obj, text) if isinstance(obj, dict) and obj else None
    except Exception:
        return None


def _dumps(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def _blen(s: str) -> int:
    return len(s.encode("utf-8", "replace"))


@dataclass
class PathInfo:
    leaf: bool
    nbytes: int = 0                                   # compact bytes of every instance of this path, key included
    values: list = field(default_factory=list)        # scalars seen, TRANSIENT: never kept in tracker state


def flatten(obj: dict) -> Optional[dict]:
    """`{path: PathInfo}` for every node of a JSON object, arrays collapsed to one `[]` level.
    None when the object is deeper than MAX_DEPTH or has more than MAX_NODES nodes."""
    out: dict = {}
    count = [0]

    def size(v: Any, path: Path, depth: int) -> Optional[int]:
        count[0] += 1
        if count[0] > MAX_NODES or depth > MAX_DEPTH:
            return None
        if isinstance(v, dict):
            total = 2
            for i, (k, c) in enumerate(v.items()):
                p = path + (str(k),)
                info = out.setdefault(p, PathInfo(leaf=True))
                info.leaf = info.leaf and not isinstance(c, (dict, list))
                n = size(c, p, depth + 1)
                if n is None:
                    return None
                pair = _blen(_dumps(str(k))) + 1 + n
                info.nbytes += pair + (1 if i else 0)
                total += pair + (1 if i else 0)
            return total
        if isinstance(v, list):
            total = 2
            for i, c in enumerate(v):
                p = path + ("[]",)
                info = out.setdefault(p, PathInfo(leaf=True))
                info.leaf = info.leaf and not isinstance(c, (dict, list))
                n = size(c, p, depth + 1)
                if n is None:
                    return None
                info.nbytes += n + (1 if i else 0)
                total += n + (1 if i else 0)
            return total
        s = _dumps(v)
        info = out.get(path)
        if info is not None and info.leaf and len(info.values) < MAX_VALUES_PER_PATH:
            info.values.append(v)
        return _blen(s)

    return out if size(obj, (), 0) is not None else None


MAX_REF_CHARS = 200_000
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_NONALNUM = re.compile(r"[^a-z0-9]+")
_NUM = re.compile(r"\d+(?:\.\d+)?")


def _phrase(text: str) -> str:
    return " ".join(w for w in _NONALNUM.split(_CAMEL.sub(" ", text).lower()) if w)


class RefText:
    """Later assistant text, prepared once. THE PROXY under test: a key NAME (snake, camel and kebab
    forms are the same phrase) or a leaf VALUE appears in it. Booleans and null are never matched by
    value (they appear in any prose), a key under MIN_NAME_LEN is never matched by name, and a long
    string is matched on its first 40 characters. Every one of those choices errs toward 'referenced'
    or toward 'not referenced' in a way the doc names; none is a measurement of model behaviour."""

    __slots__ = ("raw", "words", "nums")

    def __init__(self, raw: str) -> None:
        self.raw = raw[:MAX_REF_CHARS]
        self.words = " " + _phrase(self.raw) + " "
        self.nums = set(_NUM.findall(self.raw))

    def has_name(self, key: str) -> bool:
        if len(key) < MIN_NAME_LEN:
            return False
        ph = _phrase(key)
        return bool(ph) and (" " + ph + " ") in self.words

    def has_value(self, v: Any) -> bool:
        if v is None or isinstance(v, bool):
            return False
        if isinstance(v, str):
            if len(v) < MIN_VALUE_LEN:
                return False
            return (v if len(v) <= 80 else v[:40]) in self.raw
        if isinstance(v, (int, float)):
            return str(v) in self.nums
        return False


def referenced_paths(info: dict, ref: RefText) -> set:
    """Paths of one result that `ref` names or quotes, plus every ancestor of such a path."""
    hit: set = set()
    for p, pi in info.items():
        if p[-1] != "[]" and ref.has_name(p[-1]):
            hit.add(p)
        elif pi.leaf and any(ref.has_value(v) for v in pi.values):
            hit.add(p)
    for p in list(hit):
        for i in range(1, len(p)):
            hit.add(p[:i])
    return hit


def path_str(path: Path) -> str:
    s = ""
    for seg in path:
        s += "[]" if seg == "[]" else (("." if s else "") + seg)
    return s


def parse_required(spec: Optional[str]) -> dict:
    """`tool:path,path;other:path` -> {tool: {path, ...}}. A path with no `.` or `[` is a bare key name
    and protects every key of that name; a dotted path protects that path and everything under it."""
    out: dict = {}
    for part in str(spec or "").split(";"):
        tool, sep, paths = part.partition(":")
        tool = tool.strip()
        if not sep or not tool:
            continue
        out.setdefault(tool, set()).update(p.strip() for p in paths.split(",") if p.strip())
    return out


def is_required(tool: str, path: Path, required: Mapping[str, Iterable[str]]) -> bool:
    specs = set(required.get(tool, ())) | set(required.get("*", ()))
    if not specs:
        return False
    s = path_str(path)
    for spec in specs:
        if "." not in spec and "[" not in spec:
            if path[-1] == spec:
                return True
        elif s == spec or s.startswith(spec + ".") or s.startswith(spec + "[]"):
            return True
    return False


def prune(obj: Any, drop: set) -> Any:
    """A copy of `obj` without the subtrees at `drop`. Pure and deterministic: the same object and
    the same set always serialize to the same bytes, which is what keeps a cached prefix stable."""
    def walk(v: Any, path: Path) -> Any:
        if isinstance(v, dict):
            return {k: walk(c, path + (str(k),)) for k, c in v.items() if (path + (str(k),)) not in drop}
        if isinstance(v, list):
            return [walk(c, path + ("[]",)) for c in v]
        return v
    return walk(obj, ())


def assistant_text(msg: Any) -> tuple:
    """`(text, thinking_empty)`: what an assistant turn can have referenced. Text blocks, the JSON of a
    `tool_use` input (an id carried into the next call is the commonest reference) and thinking text.
    `thinking_empty` is True when a thinking block was sent back with no text (the provider says to
    send those back as they came), because a reference made there is invisible to this proxy."""
    c = msg.get("content") if isinstance(msg, dict) else None
    if isinstance(c, str):
        return c, False
    out: list = []
    empty = False
    for b in c if isinstance(c, list) else []:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "text" and isinstance(b.get("text"), str):
            out.append(b["text"])
        elif t == "tool_use":
            try:
                out.append(_dumps(b.get("input")))
            except Exception:
                pass
        elif t == "thinking":
            th = b.get("thinking")
            if isinstance(th, str) and th.strip():
                out.append(th)
            else:
                empty = True
    return "\n".join(out), empty


def index_body(body: dict) -> tuple:
    """`(messages, tool name by id, [(msg, block)] of tool_result by id)`."""
    msgs = body["messages"]
    names: dict = {}
    ins: dict = {}
    pos: dict = {}
    for mi, m in enumerate(msgs):
        if not isinstance(m, dict) or not isinstance(m.get("content"), list):
            continue
        role = m.get("role")
        for bi, b in enumerate(m["content"]):
            if not isinstance(b, dict):
                continue
            if role == "assistant" and b.get("type") == "tool_use" and isinstance(b.get("id"), str):
                names[b["id"]] = str(b.get("name") or "")
                ins[b["id"]] = call_digest(b)
            elif role == "user" and b.get("type") == "tool_result" and isinstance(b.get("tool_use_id"), str):
                pos.setdefault(b["tool_use_id"], []).append((mi, bi))
    return msgs, names, pos, ins


def call_digest(block: dict) -> str:
    """A digest of one `tool_use`: its name and its input. Two calls with the same digest are the same call."""
    try:
        return digest(str(block.get("name")) + _SEP + json.dumps(block.get("input"), sort_keys=True, ensure_ascii=False))
    except Exception:
        return ""


def _reissues(msg: dict, call: str) -> bool:
    c = msg.get("content")
    return isinstance(c, list) and any(
        isinstance(b, dict) and b.get("type") == "tool_use" and call_digest(b) == call for b in c)


@dataclass
class Decision:
    """What the layer WOULD do to one result. Frozen at first sight; the same bytes on every resend."""
    tool: str
    digest: str
    orig_bytes: int
    reser_bytes: int
    pruned_bytes: int
    n_nodes: int
    pruned: frozenset = frozenset()              # path hashes of the pruned subtree roots
    pruned_nbytes: Mapping = field(default_factory=dict)

    @property
    def saving_bytes(self) -> int:
        return max(0, self.reser_bytes - self.pruned_bytes)


@dataclass
class _Obs:
    tid: str
    digest: str
    tool: str
    present: frozenset
    referenced: set = field(default_factory=set)
    scanned_upto: int = 0
    turns: int = 0
    decision: Optional[Decision] = None
    late_counted: bool = False
    call: str = ""                    # digest of the tool_use that produced this result
    reissued: bool = False            # a later turn made the very same call again


@dataclass
class Report:
    mode: str = "off"
    skipped: str = ""
    decisions: list = field(default_factory=list)       # Decision, newly taken this call
    memo_hits: int = 0
    late_ref_paths: int = 0
    late_hashes: list = field(default_factory=list)      # path hashes only; a caller that knows the shape can name them
    overhead_ms: Optional[float] = None


class FieldPruner:
    """Per-process state: one tracker per (session, tool) and one memo of decisions. Bounded."""

    def __init__(self, *, max_sessions: int = MAX_SESSIONS, max_decisions: int = MAX_DECISIONS,
                 window: int = WINDOW, min_obs: int = MIN_OBS, scan_turns: int = SCAN_TURNS,
                 counters: Optional[layers.Counters] = None) -> None:
        self.max_sessions, self.max_decisions = max_sessions, max_decisions
        self.window, self.min_obs, self.scan_turns = window, min_obs, scan_turns
        self.counters = counters if counters is not None else COUNTERS
        self._sessions: "OrderedDict[str, OrderedDict[str, deque]]" = OrderedDict()
        self._memo: "OrderedDict[tuple, Decision]" = OrderedDict()
        self._ms: deque = deque(maxlen=512)
        self._lock = threading.RLock()

    # ------------------------------------------------------------------ public

    def observe(self, body: Any, *, session: str, headers: Any = None,
                env: Optional[Mapping[str, str]] = None, mode: Optional[str] = None,
                sink: Any = None, required: Optional[Mapping[str, Iterable[str]]] = None) -> Report:
        """Read one request. Learns from earlier results and records what it would do to the new ones.
        Never changes `body`, never raises. `mode` overrides the kill-switch lookup (tests)."""
        rep, c = Report(), self.counters
        try:
            m = mode if mode in lk.MODES else mode_for(headers, env)
            rep.mode = m
            if m == "off":
                return rep
            if m == "on":
                c.bump("on_clamped")
                rep.mode = "shadow"
            if not lk.is_anthropic_messages(body):
                return self._skip(rep, "shape")
            if not session:
                return self._skip(rep, "no_session")
            req = parse_required((os.environ if env is None else env).get(REQUIRED_ENV))
            for k, v in (required or {}).items():
                req.setdefault(k, set()).update(v)
            with lk.timed() as t:
                with self._lock:
                    self._observe_locked(body, session, req, rep, sink)
            rep.overhead_ms = t.ms
            self._ms.append(t.ms)
        except Exception:
            c.bump("error")
        return rep

    def p95_ms(self) -> Optional[float]:
        with self._lock:
            return lk.p95(self._ms)

    def memo_size(self) -> int:
        with self._lock:
            return len(self._memo)

    def lookup(self, session: str, tool_use_id: str, content_digest: str) -> Optional[Decision]:
        with self._lock:
            return self._memo.get((session, tool_use_id, content_digest))

    # ---------------------------------------------------------------- internals

    def _skip(self, rep: Report, why: str) -> Report:
        rep.skipped = why
        self.counters.bump("skip." + why)
        return rep

    def _session(self, session: str) -> "OrderedDict[str, deque]":
        s = self._sessions.get(session)
        if s is None:
            s = self._sessions[session] = OrderedDict()
            while len(self._sessions) > self.max_sessions:
                self._sessions.popitem(last=False)
                self.counters.bump("session.evicted")
        else:
            self._sessions.move_to_end(session)
        return s

    def _observe_locked(self, body: dict, session: str, required: dict, rep: Report, sink: Any) -> None:
        msgs, names, pos, calls = index_body(body)
        sess = self._session(session)
        self._scan(sess, msgs, pos, rep)
        li = lk.last_user_index(body)
        blocks = msgs[li].get("content") if li is not None and isinstance(msgs[li], dict) else None
        if not isinstance(blocks, list):
            return
        for b in blocks:
            if isinstance(b, dict) and b.get("type") == "tool_result" and isinstance(b.get("tool_use_id"), str):
                tid = b["tool_use_id"]
                self._decide(sess, session, li, b, names.get(tid, ""), calls.get(tid, ""), required, rep, sink)

    def _dead(self, sess: "OrderedDict[str, deque]", tool: str) -> tuple:
        """`(dead path hashes, number of observed results the decision rests on)`."""
        dq = sess.get(tool)
        obs = [o for o in dq if o.turns >= 1][-self.window:] if dq else []
        if len(obs) < self.min_obs:
            return set(), len(obs)
        present: dict = {}
        refd: set = set()
        for o in obs:
            for h in o.present:
                present[h] = present.get(h, 0) + 1
            refd |= o.referenced
        return {h for h, n in present.items() if n >= self.min_obs and h not in refd}, len(obs)

    def _remember(self, key: tuple, dec: Decision) -> None:
        self._memo[key] = dec
        while len(self._memo) > self.max_decisions:
            self._memo.popitem(last=False)
            self.counters.bump("memo.evicted")      # in `on` an evicted decision would be a prefix flip

    def _decide(self, sess: "OrderedDict[str, deque]", session: str, li: int, b: dict, tool: str,
                call: str, required: dict, rep: Report, sink: Any) -> None:
        c, tid = self.counters, b["tool_use_id"]
        if not tool:
            c.bump("skip.no_tool_name")
            return
        if b.get("is_error") or b.get("toolset_name") or b.get("status"):
            c.bump("skip.result_kind")
            return
        parsed = parse_result_object(b.get("content"))
        if parsed is None:
            c.bump("skip.not_json_object")
            return
        obj, text = parsed
        dg = digest(text)
        key = (session, tid, dg)
        if key in self._memo:
            self._memo.move_to_end(key)
            c.bump("memo.hit")
            rep.memo_hits += 1
            return
        info = flatten(obj)
        if info is None:
            c.bump("skip.too_complex")
            return
        hashes = {p: phash(p) for p in info}
        dead_h, n_obs = self._dead(sess, tool)
        req_roots = {p for p in info if is_required(tool, p, required)}
        protected = {p for p in info if any(p[:i] in req_roots for i in range(1, len(p) + 1))}
        for p in req_roots:
            protected.update(p[:i] for i in range(1, len(p)))
        children: dict = {}
        for p in info:
            if len(p) > 1:
                children.setdefault(p[:-1], []).append(p)
        seen: dict = {}

        def all_dead(p: Path) -> bool:
            r = seen.get(p)
            if r is None:
                r = seen[p] = hashes[p] in dead_h and p not in protected \
                    and all(all_dead(q) for q in children.get(p, ()))
            return r

        roots: set = set()
        for p in sorted(info, key=len):
            if p[-1] != "[]" and all_dead(p) and not any(p[:i] in roots for i in range(1, len(p))):
                roots.add(p)
        reser = _blen(_dumps(obj))
        dec = Decision(tool=tool, digest=dg, orig_bytes=_blen(text), reser_bytes=reser,
                       pruned_bytes=_blen(_dumps(prune(obj, roots))) if roots else reser,
                       n_nodes=len(info), pruned=frozenset(hashes[p] for p in roots),
                       pruned_nbytes={hashes[p]: info[p].nbytes for p in roots})
        self._remember(key, dec)
        o = _Obs(tid=tid, digest=dg, tool=tool, present=frozenset(hashes.values()),
                 scanned_upto=li + 1, decision=dec, call=call)
        dq = sess.get(tool)
        if dq is None:
            dq = sess[tool] = deque(maxlen=self.window + 2)
            while len(sess) > MAX_TOOLS:
                sess.popitem(last=False)
        else:
            sess.move_to_end(tool)
        dq.append(o)
        rep.decisions.append(dec)
        action = "would_prune" if roots else ("learning" if n_obs < self.min_obs else "no_prune")
        c.bump("decisions")
        c.bump("decisions." + action)
        c.bump("bytes.orig", dec.orig_bytes)
        c.bump("bytes.reserialized", dec.reser_bytes)
        c.bump("bytes.would_prune", dec.saving_bytes)
        c.bump("paths.would_prune", len(roots))
        lk.emit(sink, lk.LayerEvent(
            layer=LAYER, mode="shadow", action=action, applied=False, session=session,
            est_tokens_avoided=lk.est_tokens(dec.saving_bytes) if dec.saving_bytes else None,
            est_basis=BASIS if dec.saving_bytes else None,
            detail={"tool_hash": format(phash((tool,)), "012x"), "orig_bytes": dec.orig_bytes,
                    "reser_bytes": dec.reser_bytes, "pruned_bytes": dec.pruned_bytes,
                    "n_nodes": dec.n_nodes, "n_pruned_roots": len(roots), "obs": n_obs}))

    def _scan(self, sess: "OrderedDict[str, deque]", msgs: list, pos: dict, rep: Report) -> None:
        """Read the assistant turns that followed each tracked result and record what they referenced."""
        c = self.counters
        for dq in sess.values():
            for o in dq:
                if o.turns >= self.scan_turns:
                    continue
                at = pos.get(o.tid)
                if not at:
                    # Another request of the session (a sub-agent with a shorter history) or history the client
                    # compacted. Absence says nothing about this result, so its tracking is left as it was.
                    c.bump("obs.result_absent")
                    continue
                j, texts, empties = max(o.scanned_upto, at[0][0] + 1), [], 0
                while j < len(msgs) and o.turns < self.scan_turns:
                    m = msgs[j]
                    j += 1
                    if isinstance(m, dict) and m.get("role") == "assistant":
                        t, e = assistant_text(m)
                        texts.append(t)
                        empties += 1 if e else 0
                        o.turns += 1
                        if o.call and not o.reissued and _reissues(m, o.call):
                            o.reissued = True
                            c.bump("reissue.total")
                            if o.decision is not None and o.decision.pruned:
                                c.bump("reissue.after_prune")      # the strongest sign of a silent need
                o.scanned_upto = j
                if not texts:
                    continue
                c.bump("obs.turns", len(texts))
                if empties:
                    c.bump("obs.thinking_empty", empties)
                obj = None
                for mi, bi in at:
                    p = parse_result_object(msgs[mi]["content"][bi].get("content"))
                    if p is not None and digest(p[1]) == o.digest:
                        obj = p[0]
                        break
                info = flatten(obj) if obj is not None else None
                if info is None:
                    o.turns = self.scan_turns
                    c.bump("obs.digest_mismatch")
                    continue
                new = {phash(p) for p in referenced_paths(info, RefText("\n".join(texts)))} - o.referenced
                o.referenced |= new
                d = o.decision
                late = (d.pruned & new) if d is not None else frozenset()
                if late:
                    c.bump("late_ref.paths", len(late))
                    c.bump("late_ref.bytes", sum(d.pruned_nbytes.get(h, 0) for h in late))
                    rep.late_ref_paths += len(late)
                    rep.late_hashes.extend(sorted(late))
                    if not o.late_counted:
                        c.bump("late_ref.decisions")
                        o.late_counted = True

    def summary(self) -> dict:
        s = self.counters.snapshot()
        s["memo_size"] = self.memo_size()
        s["p95_ms"] = self.p95_ms()
        return s
