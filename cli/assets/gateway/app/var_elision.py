"""Layer: unchanged-block elision (code-and-text set, spec section 3), as a POINTER to a live earlier block.

Step zero and every decision are in docs/infra-savings/2026-12-21-var-elision.md; the short version:

  * The gateway sees Messages text, not variables, and no provider accepts a hash reference. A "variable" here is a
    STATE BLOCK: one `tool_result` block (a JSON dump or a `name = value` listing) whose exact text already appears,
    in full, earlier in the SAME request. The newest copy is replaced by a short marker that names the earlier
    block's `tool_use_id`. The first copy is never elided; an elided copy is never a reference.
  * `delta_context.py` covers the same block at the same position on the next call (the cached prefix). This covers
    the same content at a different position inside one request, which no prefix can hold.
  * The client re-sends its original history every call, so a decision must be REPLAYED byte for byte or the cached
    prefix moves and the layer costs more than it saves. The decision for a block is therefore a pure function of the
    blocks before it and of a per-session watermark `W` (the newest message on the first call seen): messages before `W`
    are never rewritten, messages from `W` on keep the decision they got when they first appeared.

Off by default (`CHEAPER_LAYER_VAR_ELISION=off|shadow|on`, `CHEAPER_LAYERS_DISABLE=1`, `x-cheaper-layers-off`).
`shadow` runs the same decision and changes nothing; it counts what it would elide and how often the next call
repeats the producing tool call. Never raises: a fault leaves the caller's own body and is counted.
Nothing here is called by app.py or more_layers.py yet (wiring is its own PR). No prompt text is stored: events and
counters hold counts, sizes and digests.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import cache_prefix as cp
import layer_kit as lk
import layers

LAYER = "var_elision"
VOLATILE_HEADER = "x-cheaper-volatile"      # all | <tool name>[,<tool name>]
VOLATILE_TOKEN = "cheaper:volatile"         # in-band: a block containing this is never touched
KINDS_ENV = "CHEAPER_VAR_ELISION_KINDS"     # json,listing (default); `other` is counted, not elided
DEFAULT_KINDS = ("json", "listing")
ALL_KINDS = ("json", "listing", "other")
MIN_BLOCK_TOKENS = 200                      # estimated tokens (layer_kit.est_tokens); under this the marker is not worth it
MAX_ELISIONS_PER_REF = 3                    # then the next copy is sent in full and becomes the reference
MAX_REF_GAP = 40                            # messages; a farther reference is replaced by a full copy
MAX_SESSIONS = 500
DEADLINE_MS = 150.0                         # scan budget; spec section 8 allows 200 ms in total
BASIS = "chars_div_3.5_net_of_marker"
MARKER_STEM = "[cheaper: unchanged output, identical to the result of tool call "

STATS = layers.Counters()      # this module's own tallies; layers.COUNTERS and more_layers.COUNTERS are untouched

_LISTING_LINE = re.compile(r"""^\s*(?:export\s+)?["']?[A-Za-z_][\w.\-\[\]]*["']?\s*(?:=|:)\s*\S""")


def classify(text: str) -> str:
    """`json` (parses as an object or array), `listing` (>= 5 non-empty lines, >= 70 % of them `name = value`
    or `name: value`) or `other`. Called only on a block that already duplicates an earlier one."""
    if text.lstrip()[:1] in ("{", "["):
        try:
            json.loads(text)
            return "json"
        except Exception:
            pass
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) >= 5 and sum(1 for ln in lines if _LISTING_LINE.match(ln)) * 10 >= len(lines) * 7:
        return "listing"
    return "other"


def payload(blk: dict) -> Optional[str]:
    """The text of a `tool_result` block, or None when the block must never be touched: an error, one carrying
    the client's own `cache_control`, or one with any non-text content (an image, a document)."""
    if blk.get("is_error") or "cache_control" in blk:
        return None
    c = blk.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list) and c:
        parts = []
        for b in c:
            if not (isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)) \
                    or "cache_control" in b:
                return None
            parts.append(b["text"])
        return "\n".join(parts)
    return None


def _hash(data: str, size: int = 16) -> bytes:
    return hashlib.blake2b(data.encode("utf-8", "replace"), digest_size=size).digest()


def _dumps(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def marker(ref_id: str, text: str, omitted: int) -> str:
    """The replacement text. A pure function of the block and its reference, so a replay is byte-identical."""
    return f"{MARKER_STEM}{ref_id} above ({text.count(chr(10)) + 1} lines, about {omitted} tokens omitted). Use that result.]"


# ------------------------------------------------------------------------------------------- scan


def calls_by_id(msgs: list) -> dict:
    """tool_use id -> (tool name, input). The producing call of a tool_result is found by its `tool_use_id`."""
    out: dict = {}
    for m in msgs:
        if isinstance(m, dict) and m.get("role") == "assistant" and isinstance(m.get("content"), list):
            for b in m["content"]:
                if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("id"), str):
                    out[b["id"]] = (str(b.get("name") or ""), b.get("input"))
    return out


def call_key(call: Optional[tuple]) -> Optional[tuple]:
    """(tool name, digest of the input): the 'name' of a state block. Never used for equality of content."""
    if call is None:
        return None
    return (call[0], _hash(_dumps(call[1]), 8).hex())


def volatile_policy(headers: Any) -> tuple:
    """(all_volatile, lowercase tool names). `x-cheaper-volatile: all` skips the request; names skip those tools."""
    raw = lk.header(headers, VOLATILE_HEADER)
    names = {p.strip().lower() for p in (raw or "").split(",") if p.strip()}
    return ("all" in names), frozenset(names - {"all"})


def allowed_kinds(env: Optional[Mapping[str, str]]) -> tuple:
    env = lk._default_env() if env is None else env
    raw = str(env.get(KINDS_ENV, "")).strip().lower()
    picked = tuple(k for k in (p.strip() for p in raw.split(",")) if k in ALL_KINDS)
    return picked or DEFAULT_KINDS


@dataclass(frozen=True)
class Elision:
    msg: int
    blk: int
    ref_id: str
    kind: str
    omitted: int            # estimated tokens of the block
    marker: str
    new: bool               # first call this position is elided (False = replay of an earlier decision)
    call: Optional[tuple]   # call_key of the producing tool call


@dataclass
class _Ref:
    msg: int
    id: str
    text: str
    since: int = 0          # elisions already pointed at this copy


@dataclass
class Scan:
    candidates: int = 0
    volatile: int = 0
    elisions: list = field(default_factory=list)
    dups: dict = field(default_factory=dict)       # kind -> [count, net tokens], for every duplicate, elided or not


class _Deadline(Exception):
    pass


def scan(msgs: list, watermark: int, prev_n: int, kinds: tuple, vtools: frozenset, calls: dict,
         deadline_at: Optional[float] = None) -> Scan:
    """Walk the whole history once. Messages before `watermark` only register full copies (reference targets).
    From `watermark` on, a state block identical to the nearest earlier FULL copy is elided, up to
    MAX_ELISIONS_PER_REF per reference and MAX_REF_GAP messages back; the next copy stays full and becomes the
    reference. A pure function of (msgs, watermark, policy): the same prefix gives the same decisions."""
    sc = Scan()
    refs: dict = {}
    for i, m in enumerate(msgs):
        if not (isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), list)):
            continue
        for j, b in enumerate(m["content"]):
            if not (isinstance(b, dict) and b.get("type") == "tool_result"):
                continue
            tid, text = b.get("tool_use_id"), payload(b)
            if text is None or not isinstance(tid, str) or not tid:
                continue
            omitted = lk.est_tokens(len(text))
            if omitted < MIN_BLOCK_TOKENS:
                continue
            sc.candidates += 1
            if deadline_at is not None and sc.candidates % 32 == 0 and time.perf_counter() > deadline_at:
                raise _Deadline()
            call = calls.get(tid)
            if VOLATILE_TOKEN in text or (vtools and (call is None or call[0].lower() in vtools)):
                sc.volatile += 1
                continue
            fp = _hash(text)
            ref = refs.get(fp)
            if i < watermark or ref is None or ref.text != text:
                refs[fp] = _Ref(i, tid, text)               # a full copy: the newest one is the pointer target
                continue
            if i - ref.msg > MAX_REF_GAP or ref.since >= MAX_ELISIONS_PER_REF:
                refs[fp] = _Ref(i, tid, text)               # reference used up or too far back: send in full
                continue
            kind = classify(text)
            mk = marker(ref.id, text, omitted)
            net = omitted - lk.est_tokens(len(mk))
            if net < 1:
                continue
            d = sc.dups.setdefault(kind, [0, 0])
            d[0] += 1
            d[1] += net
            if kind in kinds:
                sc.elisions.append(Elision(i, j, ref.id, kind, omitted, mk, i >= prev_n, call_key(call)))
                ref.since += 1
    return sc


# ------------------------------------------------------------------------- per-session memory


@dataclass
class _Sess:
    watermark: int
    n: int = 0                                  # messages on the previous call
    tail: bytes = b""                           # digest of the previous call's last message, as received
    applied: bool = False                       # the layer has rewritten a request in this session
    pending: dict = field(default_factory=dict)  # producing-call keys of blocks elided (or would-be) last call


_SESS: "OrderedDict[str, _Sess]" = OrderedDict()
_LOCK = threading.Lock()


def reset() -> None:
    """Forget every session and zero the counters (tests)."""
    with _LOCK:
        _SESS.clear()
    STATS.reset()


def session_key(session: str, msgs: list) -> str:
    """One conversation, not one header value: the session id plus a digest of the first message, so two
    lineages that share an id (a sub-agent) do not overwrite each other's watermark."""
    return f"{session}|{_hash(_dumps(msgs[0]), 6).hex()}"


def _tail(msg: Any) -> bytes:
    return _hash(_dumps(msg), 8)


def open_session(key: str, msgs: list) -> tuple:
    """(watermark, previous message count, is_extension, session or None). The previous call is an EXTENSION when
    this one has at least as many messages and the previous last message is unchanged at the same index; anything
    else (a compaction, an edit by an earlier stage, a restart) starts a new epoch at W = n - 1."""
    n = len(msgs)
    with _LOCK:
        s = _SESS.get(key)
        snap = (s.watermark, s.n, s.tail) if s is not None else None
    if snap is not None and snap[1] >= 1 and n >= snap[1] and _tail(msgs[snap[1] - 1]) == snap[2]:
        return snap[0], snap[1], True, s
    return n - 1, 0, False, s


def commit_session(key: str, watermark: int, msgs: list, pending: dict, applied_now: bool,
                   extension: bool = True) -> None:
    tail = _tail(msgs[-1])
    with _LOCK:
        s = _SESS.get(key)
        if s is None:
            s = _SESS[key] = _Sess(watermark)
        s.watermark, s.n, s.tail, s.pending = watermark, len(msgs), tail, pending
        s.applied = (s.applied and extension) or applied_now      # a new epoch forgets "already applied"
        _SESS.move_to_end(key)
        while len(_SESS) > MAX_SESSIONS:
            _SESS.popitem(last=False)


def asked_again(msgs: list, prev_n: int, pending: dict) -> int:
    """How many tool calls made since the previous call repeat the producing call of a block that call elided
    (on) or would have elided (shadow). The model's own repeat rate, not a measured cost."""
    if not pending:
        return 0
    n = 0
    for m in msgs[prev_n:]:
        if isinstance(m, dict) and m.get("role") == "assistant" and isinstance(m.get("content"), list):
            for b in m["content"]:
                if isinstance(b, dict) and b.get("type") == "tool_use" \
                        and call_key((str(b.get("name") or ""), b.get("input"))) in pending:
                    n += 1
    return n


# ------------------------------------------------------------------------------------- plan


@dataclass
class Plan:
    apply: bool
    reason: str                       # "ok", "no_duplicates" or the skip / block reason
    blocked_by: Optional[str] = None  # a gate that closed on a request that had duplicates
    key: str = ""
    watermark: int = 0
    prev_n: int = 0
    extension: bool = False
    scan: Scan = field(default_factory=Scan)
    asked: int = 0
    ask_checked: int = 0

    @property
    def new_net_tokens(self) -> int:
        return sum(e.omitted - lk.est_tokens(len(e.marker)) for e in self.scan.elisions if e.new)


def plan_request(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                 env: Optional[Mapping[str, str]] = None) -> Plan:
    """Decide, without changing anything but the session memory's read: nothing is committed here."""
    if provider != "anthropic":
        return Plan(False, "provider")
    if not lk.is_anthropic_messages(body):
        return Plan(False, "shape")
    if not session:
        return Plan(False, "no_session")
    msgs = body["messages"]
    if not msgs:
        return Plan(False, "no_messages")
    vall, vtools = volatile_policy(headers)
    if vall:
        return Plan(False, "volatile_all")
    key = session_key(session, msgs)
    watermark, prev_n, ext, sess = open_session(key, msgs)
    pending = sess.pending if (ext and sess is not None) else {}
    deadline = time.perf_counter() + DEADLINE_MS / 1000.0
    try:
        sc = scan(msgs, watermark, prev_n, allowed_kinds(env), vtools, calls_by_id(msgs), deadline)
    except _Deadline:
        return Plan(False, "deadline", None, key, watermark, prev_n, ext)
    blocked = None
    if body.get("context_management"):
        blocked = "context_management"        # server-side clearing could remove the block a marker points at
    elif (lk.has_thinking(body) or cp.has_thinking_blocks(body)) and not (ext and sess is not None and sess.applied):
        blocked = "thinking"                  # never START in a session that requests or holds thinking
    plan = Plan(False, "ok", None, key, watermark, prev_n, ext, sc,
                asked_again(msgs, prev_n, pending), len(pending))
    if not sc.elisions:
        plan.reason = "no_duplicates"
    elif blocked is not None:
        plan.reason = plan.blocked_by = blocked      # only a request that HAD duplicates is "blocked"
    else:
        plan.apply = True
    return plan


def apply_plan(body: dict, plan: Plan) -> dict:
    """A new body with each elided block's `content` replaced by its marker. Only the path to each touched
    message is copied; every other message, `system` and `tools` are the same objects as before."""
    if not plan.apply:
        return body
    by_msg: dict = {}
    for e in plan.scan.elisions:
        by_msg.setdefault(e.msg, []).append(e)
    msgs = list(body["messages"])
    for i, es in by_msg.items():
        m = msgs[i]
        blocks = list(m["content"])
        for e in es:
            blocks[e.blk] = {**blocks[e.blk], "content": e.marker}
        msgs[i] = {**m, "content": blocks}
    out = dict(body)
    out["messages"] = msgs
    return out


# ------------------------------------------------------------------------------ entry points


@dataclass
class VarCtx:
    mode: str
    plan: Plan
    session: str
    applied: bool


def _tally(plan: Plan, mode: str, applied: bool) -> None:
    b, sc = STATS.bump, plan.scan
    b("requests")
    b(f"mode.{mode}")
    if plan.reason.startswith("error"):
        return
    if plan.key and not plan.extension:
        b("new_epoch")
    b("candidates", sc.candidates)
    b("volatile", sc.volatile)
    for kind, (n, tok) in sc.dups.items():
        b(f"dup.{kind}.blocks", n)
        b(f"dup.{kind}.net_tokens", tok)
    net = sum(e.omitted - lk.est_tokens(len(e.marker)) for e in sc.elisions)
    if sc.elisions:
        b("would_elide", len(sc.elisions))
        b("would_elide_net_tokens", net)
        b("would_elide_new_net_tokens", plan.new_net_tokens)
    if plan.blocked_by:
        b(f"blocked.{plan.blocked_by}.requests")
        b(f"blocked.{plan.blocked_by}.would_elide_net_tokens", net)
    elif not plan.apply:
        b(f"skip.{plan.reason}")
    if applied:
        b("elided", len(sc.elisions))
        b("elided_net_tokens", net)
        b("elided_new_net_tokens", plan.new_net_tokens)
        b("replayed", sum(1 for e in sc.elisions if not e.new))
    b("ask_again", plan.asked)
    b("ask_checked", plan.ask_checked)


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None) -> tuple:
    """Returns `(body, ctx)`. `ctx` is None when the layer is off: nothing read, nothing recorded, one env lookup.
    In `shadow` the body is returned as is and the same decision is counted; in `on` a plan with elisions is applied."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    with lk.timed() as t:
        try:
            plan = plan_request(body, provider=provider, headers=headers, session=session, env=env)
            new_body = apply_plan(body, plan) if (mode == "on" and plan.apply) else body
            if plan.key:
                commit_session(plan.key, plan.watermark, body["messages"],
                               {e.call: 1 for e in plan.scan.elisions if e.call is not None},
                               new_body is not body, plan.extension)
        except Exception as exc:                  # a layer fault must never reach the request
            STATS.bump("error")
            plan, new_body = Plan(False, "error:" + type(exc).__name__), body
    applied = new_body is not body
    _tally(plan, mode, applied)
    sc = plan.scan
    action = "apply" if applied else ("shadow" if (mode == "shadow" and plan.apply) else "skip:" + plan.reason)
    new_net = plan.new_net_tokens
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=plan.reason,
        est_tokens_avoided=(new_net or None) if applied else None,
        est_basis=BASIS if (applied and new_net) else None,
        overhead_ms=t.ms,
        detail={"candidates": sc.candidates, "volatile": sc.volatile,
                "dups": {k: {"blocks": v[0], "net_tokens": v[1]} for k, v in sc.dups.items()},
                "elisions": len(sc.elisions), "new": sum(1 for e in sc.elisions if e.new),
                "blocked_by": plan.blocked_by, "watermark": plan.watermark,
                "epoch_reset": bool(plan.key) and not plan.extension,
                "asked_again": plan.asked, "ask_checked": plan.ask_checked}))
    return new_body, VarCtx(mode, plan, session, applied)


_USAGE = ("input_tokens", "output_tokens", "cache_read", "cache_create_5m", "cache_create_1h")


def post_usage(ctx: Optional[VarCtx], usage: Any, *, sink: Any = None) -> None:
    """Fold the provider-reported usage of a call this layer planned for into counters, so the share of fresh plus
    cache-write input that the NEW elisions cover can be read back. Counts only; no saving is computed here."""
    if ctx is None or not isinstance(usage, Mapping):
        return
    obs = {k: usage[k] for k in _USAGE if isinstance(usage.get(k), int) and not isinstance(usage.get(k), bool)}
    dup = bool(ctx.plan.scan.elisions)
    STATS.bump("usage.requests")
    for k, v in obs.items():
        STATS.bump(f"usage.{k}", v)
    if dup:
        STATS.bump("usage.requests_with_duplicates")
        STATS.bump("usage.would_elide_new_net_tokens", ctx.plan.new_net_tokens)
        lk.emit(sink, lk.LayerEvent(
            LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage", observed=obs or None,
            detail={"elisions": len(ctx.plan.scan.elisions), "applied": ctx.applied,
                    "new_net_tokens": ctx.plan.new_net_tokens}))


def snapshot() -> dict:
    """Counters plus the two ratios an operator reads: how often the next call repeated the producing call of a block
    this layer elided (or would have), and the share of fresh plus cache-write input the NEW elisions cover."""
    s = STATS.snapshot()
    checked = s.get("ask_checked", 0)
    tail = s.get("usage.input_tokens", 0) + s.get("usage.cache_create_5m", 0) + s.get("usage.cache_create_1h", 0)
    s["ask_again_rate"] = (s.get("ask_again", 0) / checked) if checked else None
    s["would_elide_share_of_tail"] = (s.get("usage.would_elide_new_net_tokens", 0) / tail) if tail else None
    return s
