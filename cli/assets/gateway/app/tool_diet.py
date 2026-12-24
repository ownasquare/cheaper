"""Layer: heavy-tool diet, REQUEST SIDE (docs/tool-diet/2026-12-21-tool-diet-design.md).

A harness can send tool definitions for helper servers the task never touches (Chrome DevTools,
Desktop Commander). The registry (`tool_diet_registry.json`, shared with the host command
`cheaper tools`) names those servers by the prefix their tool names carry. Per server FAMILY this
layer asks whether the request gives any reason to keep it, and says which tools it would leave out.

  keep a family when ANY of these holds, anywhere in the request:
    * a `tool_use` or `tool_reference` names one of its tools (history is evidence of need);
    * `tool_choice` forces one of its tools;
    * `x-cheaper-always-tools` names one of its tools or its registry id;
    * a person's own text (user turns, `<system-reminder>` spans removed, tool results not read)
      mentions it by one of the registry's `mentions`.
  never a candidate: a tool the client already defers (`defer_loading`: not in the prefix, nothing
  to save), a tool carrying `cache_control` (the cache breakpoint), an unnamed or non-custom tool.

The decision is a PURE FUNCTION OF THE BODY: no session id (0 of 94 ledger rows carry one), no
memory. The whole history rides in every request, so one conversation gets one answer on every
turn, which keeps the cached prefix stable. The dropped set can only shrink as evidence arrives;
the one request where it shrinks is a cache break, counted as `widened` and charged.

WHY `on` IS AN EXPLICIT OPT-IN. platform.claude.com ("Tool use with prompt caching", read 2026-12-21):
modifying tool definitions invalidates the ENTIRE cache, and on preserved-thinking models editing
tools can turn a request that sends thinking blocks back into a 400. So `on` acts only when nothing
argues against it: never when thinking is requested or present in history, never when it would leave
no tool. `shadow` computes the same decision for every request, counts what it would have dropped and
what blocked it, and changes nothing. There is no sound capability-loss signal for a removed tool (the
model can only call what it was sent), so `mentions` is starting data.

WIRING. The layer is an adopted catalog layer (`layer_catalog.NEW_ROWS` + `ADOPTED_DIRECT`): the
generic stage in `more_layers.apply_more` runs it after resize and BEFORE hoist and delta (it edits
`tools`, the head of the cached prefix, so the cache layers must see the bytes that will be sent), and
calls `post_usage` after a 200 whose usage the provider reported. Default `shadow` (watch only).

Counters and sizes only; no prompt text and no tool name is stored. Event counters ride in
`detail["sums"]`, which the stage's sink folds into `tool_diet.sum.<name>`. A ledger row is written
only for a request this layer really changed, as a NET estimate (`net_cache_estimate`), by this
module's own `post_usage` through `record_event`. It never raises.
Kill switch: CHEAPER_LAYER_TOOL_DIET=off|shadow|on (default shadow), CHEAPER_LAYERS_DISABLE=1,
x-cheaper-layers-off: tool_diet|all. Per request: x-cheaper-always-tools: <name>|<registry id>[,...].
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk

LAYER = "tool_diet"
REGISTRY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tool_diet_registry.json")
ALWAYS_HEADER = "x-cheaper-always-tools"
ENV_MIN_DROP = "CHEAPER_TOOL_DIET_MIN_DROP"

DEFAULT_MIN_DROP_TOKENS = 1000
CHARS_PER_TOKEN = 4.0          # a LOW count on purpose: the saving is understated, never overstated
MAX_BLOCKS = 20000             # blocks read from a history, as a work bound
MAX_TEXT_CHARS = 400_000       # of a person's own text scanned for mentions
MAX_NAME_CHARS = 128
MAX_ALWAYS_NAMES = 64

BASIS = "net_cache_estimate"   # the ledger basis; the same one hoist and delta book (more_layers.BASIS)
EST_BASIS = ("net estimate in fresh-input-token equivalents (cache read 0.1x, 5-minute write 1.25x, "
             "1-hour write 2x), dropped tool tokens at 4 chars each; a request that widens a dropped "
             "family is charged (write - read) x the cached prefix and claims no saving")

_SYSTEM_REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S | re.I)


@dataclass(frozen=True)
class Server:
    id: str
    prefixes: tuple
    mentions: tuple


_reg_cache: dict = {"key": None, "value": ()}


def load_servers(path: Optional[str] = None) -> tuple:
    """The registry's servers as `Server` tuples. Never raises: a missing or broken file is no
    servers (the layer then does nothing). Cached by (path, mtime): one stat per call."""
    path = path or REGISTRY_FILE
    try:
        key = (path, os.stat(path).st_mtime_ns)
    except OSError:
        return ()
    if _reg_cache["key"] == key:
        return _reg_cache["value"]
    out: list = []
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        for s in (doc.get("servers") if isinstance(doc, dict) else None) or []:
            if not isinstance(s, dict) or not isinstance(s.get("id"), str) or not s["id"]:
                continue
            pre = tuple(p for p in (s.get("tool_prefixes") or [])
                        if isinstance(p, str) and 0 < len(p) <= MAX_NAME_CHARS)
            men = tuple(m.strip().lower() for m in (s.get("mentions") or [])
                        if isinstance(m, str) and m.strip())
            if pre:
                out.append(Server(s["id"], pre, men))
    except Exception:
        out = []
    value = tuple(out)
    _reg_cache["key"], _reg_cache["value"] = key, value
    return value


def server_of(name: Any, servers: tuple) -> Optional[str]:
    """The registry id of the family a tool NAME belongs to, by prefix; None when it has none."""
    if not isinstance(name, str) or not name:
        return None
    for s in servers:
        for p in s.prefixes:
            if name.startswith(p):
                return s.id
    return None


# ------------------------------------------------------------------------ body readers


def _name(t: Any) -> Optional[str]:
    if isinstance(t, dict):
        n = t.get("name")
        if isinstance(n, str) and n and len(n) <= MAX_NAME_CHARS:
            return n
    return None


def is_candidate(t: Any) -> bool:
    """A plain custom tool this layer may leave out. Everything else is kept as the client sent it."""
    if _name(t) is None:
        return False
    if t.get("type") not in (None, "custom"):
        return False
    if t.get("defer_loading") or "cache_control" in t:
        return False
    return True


def est_tokens_of(t: Any) -> int:
    try:
        s = json.dumps(t, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    except Exception:
        s = repr(t)[:4000]
    return int(len(s) / CHARS_PER_TOKEN)


def _walk(obj: Any, used: set, refs: set, budget: list, depth: int = 0) -> None:
    # budget = [blocks left, truncated]. Running out is RECORDED: an unread history is "unknown", and
    # unknown must never be read as "no tool was used", or a used tool could be dropped.
    if budget[0] <= 0 or depth > 6:
        budget[1] = True
        return
    if isinstance(obj, list):
        for x in obj:
            _walk(x, used, refs, budget, depth + 1)
    elif isinstance(obj, dict):
        budget[0] -= 1
        ty = obj.get("type")
        if ty == "tool_use" and isinstance(obj.get("name"), str):
            used.add(obj["name"])
        elif ty == "tool_reference" and isinstance(obj.get("tool_name"), str):
            refs.add(obj["tool_name"])
        for key in ("content", "tool_references"):
            v = obj.get(key)
            if isinstance(v, (list, dict)):
                _walk(v, used, refs, budget, depth + 1)


def history_names(messages: Any) -> tuple:
    """(names of every `tool_use`, names of every `tool_reference`, truncated) anywhere in `messages`.
    `truncated` is True when the work bound or the depth bound cut the read short."""
    used: set = set()
    refs: set = set()
    if not isinstance(messages, list):
        return used, refs, False
    budget = [MAX_BLOCKS, False]
    for m in messages:
        if isinstance(m, dict) and isinstance(m.get("content"), list):
            _walk(m["content"], used, refs, budget)
    return used, refs, budget[1]


def human_text(messages: Any) -> tuple:
    """(the text a person typed, truncated). `text` of user turns with every `<system-reminder>` span
    removed. Tool results are not read (a result can quote anything), nor are assistant turns.
    `truncated` is True when the length bound cut the text short: unread text is unknown, not empty."""
    if not isinstance(messages, list):
        return "", False
    parts: list = []
    total = 0
    cut = False
    for m in messages:
        if isinstance(m, dict) and m.get("role") == "user":
            t = _SYSTEM_REMINDER.sub(" ", lk.content_text(m.get("content")))
            if t.strip():
                if total >= MAX_TEXT_CHARS:
                    cut = True
                    break
                parts.append(t)
                total += len(t)
    joined = "\n".join(parts)
    return joined[:MAX_TEXT_CHARS], cut or len(joined) > MAX_TEXT_CHARS


def has_thinking_history(messages: Any) -> bool:
    """True when any assistant turn carries a thinking or redacted_thinking block. Running out of the
    work bound answers True: a history that could not be read is treated as holding thinking."""
    if not isinstance(messages, list):
        return False
    budget = MAX_BLOCKS
    for m in messages:
        if isinstance(m, dict) and m.get("role") == "assistant" and isinstance(m.get("content"), list):
            for b in m["content"]:
                budget -= 1
                if budget <= 0:
                    return True
                if isinstance(b, dict) and b.get("type") in ("thinking", "redacted_thinking"):
                    return True
    return False


def forced_tool(tool_choice: Any) -> Optional[str]:
    if isinstance(tool_choice, dict) and tool_choice.get("type") == "tool":
        n = tool_choice.get("name")
        if isinstance(n, str) and n:
            return n
    return None


def always_header(headers: Any) -> set:
    raw = lk.header(headers, ALWAYS_HEADER)
    if not raw:
        return set()
    names: list = []
    for p in raw.split(","):
        p = p.strip()
        if p and len(p) <= MAX_NAME_CHARS and p not in names:
            names.append(p)
    return set(names[:MAX_ALWAYS_NAMES])


def _prev_messages(messages: Any) -> Optional[list]:
    """The history the PREVIOUS request carried: every message up to the second-to-last user turn.
    None when this is the first request (fewer than two user turns)."""
    if not isinstance(messages, list):
        return None
    idx = [i for i, m in enumerate(messages) if isinstance(m, dict) and m.get("role") == "user"]
    if len(idx) < 2:
        return None
    return messages[: idx[-2] + 1]


def kept_families(servers: tuple, messages: Any, forced: Optional[str], always: set) -> tuple:
    """(registry ids the conversation gives a reason to keep, history was truncated). Pure."""
    used, refs, cut = history_names(messages)
    names = set(used) | set(refs) | set(always)
    if forced:
        names.add(forced)
    keep: set = set()
    for n in names:
        sid = server_of(n, servers)
        if sid:
            keep.add(sid)
    ids = {s.id for s in servers}
    keep |= {a for a in always if a in ids}
    text, cut_text = human_text(messages)
    text = text.lower()
    if text:
        for s in servers:
            if s.id not in keep and any(m in text for m in s.mentions):
                keep.add(s.id)
    return keep, (cut or cut_text)


# ------------------------------------------------------------------------- the decision


@dataclass(frozen=True)
class Decision:
    reason: str                       # "ok" or why nothing is dropped
    n_tools: int = 0
    n_family: int = 0                 # tools that belong to a registry family
    n_candidates: int = 0             # of those, ones this layer may drop
    n_deferred_family: int = 0        # family tools the client already defers
    tools_tokens_est: int = 0         # of the candidates
    drop: tuple = ()                  # names to leave out, in the client's order
    drop_tokens_est: int = 0
    kept: tuple = ()                  # family ids kept because of evidence
    dropped: tuple = ()               # family ids dropped
    widened: bool = False             # a family dropped on the previous request is kept now
    blocked: tuple = ()               # why `on` would not act although drop is non-empty


def applies(body: Any) -> bool:
    """Could this layer touch the request at all: does it carry a tool of a registry family. The stage asks this
    before running a layer that is not off by default, so a request with nothing to diet costs one look."""
    tools = body.get("tools") if isinstance(body, dict) else None
    if not isinstance(tools, list) or not tools:
        return False
    servers = load_servers()
    return any(server_of(_name(t), servers) for t in tools)


def decide(body: Any, headers: Any, env: Mapping, servers: tuple) -> Decision:
    if not lk.is_anthropic_messages(body):
        return Decision("shape")
    tools = body.get("tools")
    if not isinstance(tools, list) or not tools:
        return Decision("no_tools")
    if not servers:
        return Decision("no_registry")
    fam = [(t, server_of(_name(t), servers)) for t in tools]
    fam = [(t, sid) for t, sid in fam if sid]
    if not fam:
        return Decision("no_family_tools", n_tools=len(tools))
    cand = [(t, sid) for t, sid in fam if is_candidate(t)]
    n_def = sum(1 for t, _ in fam if isinstance(t, dict) and t.get("defer_loading"))
    shape = dict(n_tools=len(tools), n_family=len(fam), n_candidates=len(cand),
                 n_deferred_family=n_def, tools_tokens_est=sum(est_tokens_of(t) for t, _ in cand))
    if not cand:
        return Decision("no_candidates", **shape)

    msgs = body.get("messages")
    forced = forced_tool(body.get("tool_choice"))
    always = always_header(headers)
    keep_now, cut_now = kept_families(servers, msgs, forced, always)
    cand_ids = {sid for _t, sid in cand}
    dropped = cand_ids - keep_now
    prev = _prev_messages(msgs)
    widened = False
    if prev is not None:
        dropped_prev = cand_ids - kept_families(servers, prev, forced, always)[0]
        widened = bool(dropped_prev - dropped)
    kept = tuple(sorted(cand_ids & keep_now))
    if not dropped:
        return Decision("needed", kept=kept, widened=widened, **shape)

    drop_tools = [t for t, sid in cand if sid in dropped]
    drop_tok = sum(est_tokens_of(t) for t in drop_tools)
    try:
        min_drop = max(0, int(str(env.get(ENV_MIN_DROP, "")).strip()))
    except (TypeError, ValueError):
        min_drop = DEFAULT_MIN_DROP_TOKENS
    common = dict(shape, drop=tuple(_name(t) for t in drop_tools), drop_tokens_est=drop_tok,
                  kept=kept, dropped=tuple(sorted(dropped)), widened=widened)
    if drop_tok < min_drop:
        return Decision("below_min_drop", **common)

    blocked: list = []
    if lk.has_thinking(body):
        blocked.append("thinking_requested")
    if has_thinking_history(msgs):
        blocked.append("thinking_history")
    if len(drop_tools) >= len(tools):
        blocked.append("would_empty")
    if cut_now:
        blocked.append("history_truncated")     # part of the history was not read: no evidence is not "none"
    return Decision("ok", blocked=tuple(blocked), **common)


def apply_drop(body: dict, drop: tuple) -> dict:
    """A NEW body without the named tools. Only the `tools` list is rebuilt; every other key, and
    every kept tool, is the caller's own object, in the client's own order."""
    gone = set(drop)
    out = dict(body)
    out["tools"] = [t for t in body["tools"] if _name(t) not in gone]
    return out


# ------------------------------------------------------------------------- the accounting


def _usage_ints(usage: Mapping) -> Optional[tuple]:
    def num(k: str) -> Optional[int]:
        v = usage.get(k)
        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None

    cr, inn = num("cache_read"), num("input_tokens")
    if cr is None or inn is None:
        return None
    return cr, num("cache_create_5m") or 0, num("cache_create_1h") or 0, inn


def net_estimate(drop_tokens: int, widened: bool, usage: Mapping) -> Optional[dict]:
    """Net estimate for ONE response in fresh-input-token equivalents, or None when the provider did
    not report the cache split (unknown stays unknown). See EST_BASIS."""
    u = _usage_ints(usage)
    if u is None:
        return None
    cr, c5, c1, inn = u
    w = 2.0 if c1 > c5 else 1.25
    if cr > 0:
        gross = 0.1 * min(drop_tokens, cr)
    elif c5 + c1 > 0:
        gross = w * min(drop_tokens, c5 + c1)
    else:
        gross = 1.0 * min(drop_tokens, inn)
    loss = (w - 0.1) * (cr + c5 + c1) if widened else 0.0
    if widened:
        gross = 0.0
    return {"gross": int(round(gross)), "loss": int(round(loss)),
            "net": int(round(gross - loss)), "input_total": cr + c5 + c1 + inn}


# ------------------------------------------------------------------------------ the seam


@dataclass
class ToolDietCtx:
    mode: str
    decision: Decision
    applied: bool
    session: str


def _nonzero(c: dict) -> dict:
    """The sink folds every integer it is given, a zero included; a zero says nothing, so it is left out."""
    return {k: v for k, v in c.items() if isinstance(v, int) and not isinstance(v, bool) and v}


def _sums(d: Decision, applied: bool) -> dict:
    """Integer sums for `detail["sums"]`; the stage's sink keeps each as `tool_diet.sum.<key>`."""
    c: dict = {"requests": 1, "family_tools": d.n_family, "candidates": d.n_candidates,
               "deferred_family": d.n_deferred_family, "tools_tokens_est": d.tools_tokens_est}
    if d.widened:
        c["widened"] = 1
    for fid in d.kept:
        c[f"kept.{fid}"] = 1
    if d.reason == "ok":
        c["would_drop_tokens_est"] = d.drop_tokens_est
        c["would_drop_tools"] = len(d.drop)
        for fid in d.dropped:
            c[f"would_drop.{fid}"] = 1
        if applied:
            c["applied_tokens_est"] = d.drop_tokens_est
        for r in d.blocked:
            c[f"blocked.{r}"] = 1
            c["blocked_tokens_est"] = d.drop_tokens_est
    return _nonzero(c)


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping] = None) -> tuple:
    """Returns `(body, ctx)`. The body is the caller's own object unless the layer is `on`, the
    decision is `ok` and nothing blocks it. `ctx` is None when the layer is off or has nothing to say.

    A request that cannot be affected at all (no tools, no registry family among them, another
    provider) returns at once with no event and no counter."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off" or provider != "anthropic":
        return body, None
    env = env if env is not None else os.environ
    d = Decision("error")
    applied = False
    out = body
    with lk.timed() as t:
        try:
            d = decide(body, headers, env, load_servers())
            if d.reason in ("shape", "no_tools", "no_registry", "no_family_tools"):
                return body, None
            if mode == "on" and d.reason == "ok" and not d.blocked:
                out = apply_drop(body, d.drop)
                applied = True
        except Exception as exc:                       # a layer fault never reaches the request
            d = Decision("error:" + type(exc).__name__)
            out, applied = body, False
    if d.reason.startswith("error"):
        action = "skip:" + d.reason
    elif applied:
        action = "apply"
    elif d.reason == "ok" and d.blocked:
        action = "skip:blocked"
    elif d.reason == "ok":
        action = "shadow"
    else:
        action = "skip:" + d.reason
    errored = d.reason.startswith("error")
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=d.reason, overhead_ms=t.ms,
        detail={"sums": {"errors": 1} if errored else _sums(d, applied),
                "dropped": list(d.dropped), "kept": list(d.kept), "widened": d.widened,
                "blocked": list(d.blocked), "would_drop_tokens_est": d.drop_tokens_est}))
    return out, ToolDietCtx(mode, d, applied, session)


def post_usage(ctx: Optional[ToolDietCtx], usage: Any, *, sink: Any = None, record_event: Any = None,
               model: str = "", request_id: Optional[str] = None) -> None:
    """Fold the provider-reported usage of a response into the counters, and, for a request this
    layer changed, book ONE ledger row with the net estimate. Shadow never claims a saving.

    The generic stage calls this only after a 200 whose usage the provider reported, with the usage
    normalised to `input_tokens`, `output_tokens`, `cache_read`, `cache_create_5m`, `cache_create_1h`.
    The row is booked here, not by the stage's sink (which books observe rows only for its own cache
    layers): `tokens_avoided` is the net estimate, a net LOSS is `tokens_spent` (never a negative or a
    zero-avoided row), class `in_tok`, basis `net_cache_estimate`. Never raises."""
    if ctx is None or not isinstance(usage, Mapping) or not ctx.decision.n_family:
        return
    d = ctx.decision
    sums: dict = {}
    u = _usage_ints(usage)
    if u is not None:
        # The measured share of input the family schemas are: the same requests on both sides.
        sums["input_tokens_with_usage"] = sum(u)
        sums["tools_tokens_est_with_usage"] = d.tools_tokens_est
        sums["usage_requests"] = 1
    est = net_estimate(d.drop_tokens_est, d.widened, usage) if ctx.applied else None
    booked = False
    if est is not None and callable(record_event):
        net = int(est["net"])
        try:
            record_event(LAYER, tokens_avoided=max(net, 0), tokens_spent=max(-net, 0), model=model,
                         token_class="in_tok", request_id=request_id, session=ctx.session, basis=BASIS,
                         detail={"gross": est["gross"], "loss": est["loss"], "widened": d.widened,
                                 "dropped": list(d.dropped), "drop_tokens_est": d.drop_tokens_est})
            booked = True
            sums["recorded_loss" if net < 0 else "recorded"] = 1
        except Exception:
            sums["record_errors"] = 1
    try:
        lk.emit(sink, lk.LayerEvent(
            LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage",
            est_tokens_avoided=est["net"] if est is not None else None,
            est_basis=EST_BASIS if est is not None else None,
            observed={k: usage.get(k) for k in ("input_tokens", "cache_read", "cache_create_5m",
                                                "cache_create_1h")},
            detail={"sums": _nonzero(sums), "est": est, "booked": booked, "marked": None}))
    except Exception:
        pass
