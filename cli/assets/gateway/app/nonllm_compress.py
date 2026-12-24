"""Layer: non-LLM tool-result compression (spec section 4). Default off; shadow is the control.

WHAT IT DOES
------------
Shortens a large, text-only tool result (a command's output, a listing, a search) with plain
text rules (`nonllm_text.compress_text`: head, tail and error-looking lines, with a marker that
says how to get the rest). No model, no network.

WHAT THE SPEC ASSUMED, AND WHAT THE WIRE ALLOWS (docs/infra-savings/2026-12-20-layer-nonllm-compress-feasibility.md)
  * "The full result stays in a local cache for the model to ask for": false. The model talks to
    the harness; the gateway runs no tools. The marker tells the model to re-run the call if that
    is safe, or to run a narrower read-only one.
  * "A follow-up request for the full result is a miss": not observable. The inference used is a
    later `tool_use`, in the same conversation, with the same tool name and input digest as one
    whose result was shortened. That call's result is passed through in FULL, counted once against
    the tool, and every later repeat of it in that conversation is passed through whole too; above MISS_LIMIT (with MIN_SAMPLE compressions) the tool is switched off,
    and stays off until the process restarts or `State.reset_tool`. A legitimate re-run counts
    too, so this errs toward switching off.
  * "The request can be rewritten": only once. The client re-sends the whole history every turn
    and the provider matches a byte-identical prefix; on a thinking-checked model it also checks
    the prefix itself, and a changed earlier message fails the request. So:

ONE DECISION PER BLOCK, KEPT. A result is decided only when it appears in the LAST user message.
The decision is kept under a digest of its `tool_use_id` AND its text, with the output shape it
had (a str stays a str), so every later request reproduces it byte for byte (the shortening is a
pure function). A result first seen in the history is never shortened. Decisions are STAGED while
the request is planned and committed only after the new body has been built, so a fault can
never leave a decision on record for a request that went out whole. The store is process memory
(digests, tool names, counts; never text): after a restart, or when the oldest entries are evicted
(counted), the next request sends full text once (a cache rewrite on a model without the check).

STANDS DOWN (each a counted reason, never an error)
  provider not Anthropic; body not a Messages request; a `context_management` edit on the body
  (the provider-native trim owns it); a thinking-checked model unless `thinking` is explicitly
  disabled and no thinking block is in the body (an unrecognised model id counts as checked); more
  than MAX_SCAN_CHARS of tool-result text in the body (a latency valve; it only grows, so it stays
  down for that conversation).

NEVER SHORTENED: an error result; a result with a non-text block, an inner block with any key but
`type` and `text`, or a `cache_control` on an inner block; under nonllm_text.MIN_CHARS; a tool on
the full-fidelity list (Read, Edit, Write ...: the harness's Edit needs exact text) or one the
operator added via CHEAPER_NONLLM_FULL_TOOLS; a tool name over 64 characters or unseen once the
stats table is full.

SAVINGS. A GROSS estimate, labelled: characters removed over four. A result decided now is valued
at the fresh-input rate; one decided earlier and re-sent in the history at 0.1 when the provider
reported a cache read, else 1.0. The cost of a re-run after a miss is NOT netted (misses are in the
row detail and the counters). `shadow` writes no saving row; its numbers go to the counters.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import layer_kit as lk
import nonllm_text as nt

LAYER = "nonllm_compress"
BASIS = "gross_est_chars_div_4"
FULL_FIDELITY = ("Read", "Edit", "MultiEdit", "Write", "NotebookEdit", "TodoWrite")
FULL_TOOLS_ENV = "CHEAPER_NONLLM_FULL_TOOLS"
MISS_LIMIT = 0.10
MIN_SAMPLE = 20
FORGET_AT = 400             # halve a tool's counts past this, so old history cannot pin the rate
LEDGER_MAX = 20000
CALLS_MAX = 20000
STATS_MAX = 256
MAX_SCAN_CHARS = 3_000_000
HIST_CACHED_WEIGHT = 0.1

# Models that do NOT run the provider's thinking prefix check (prefix-checks page, "Which models
# run the prefix check"): Claude 3.x, 4.x (and Haiku 4.5), Opus 5 and Sonnet 5. Everything else,
# including every 5.1+ and 5.5 id, `haiku-5`, and any id this pattern does not know, is treated as
# checked: a wrong answer here can only cost coverage, never a rejected request.
_UNCHECKED = re.compile(
    r"^claude-(?:(?:opus|sonnet)-(?:3(?:-\d)?|4(?:-\d+)?|5)|haiku-(?:3(?:-\d)?|4(?:-\d+)?)"
    r"|3-(?:[5-7]-)?(?:opus|sonnet|haiku))(?:-\d{8}|-latest)?(?:\[1m\])?$")


def prefix_check_applies(model: Any) -> bool:
    return not _UNCHECKED.match(str(model or "").strip().lower())


def has_thinking_blocks(body: dict) -> bool:
    for m in body.get("messages") or []:
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") in
                                       ("thinking", "redacted_thinking") for b in c):
            return True
    return False


def stand_down_reason(body: Any, model: Any) -> Optional[str]:
    if not lk.is_anthropic_messages(body):
        return "shape"
    if "context_management" in body:
        return "context_management"
    if prefix_check_applies(model):
        th = body.get("thinking")
        if not (isinstance(th, dict) and th.get("type") == "disabled") or has_thinking_blocks(body):
            return "thinking_checked_model"
    return None


def _dg(s: str, size: int = 8) -> str:
    return hashlib.blake2b(s.encode("utf-8", "replace"), digest_size=size).hexdigest()


def _key(tid: str, text: str) -> str:
    """The decision's key: the id AND the text, so two conversations that reuse an id with
    different output never share a decision, and an id of any length costs 16 bytes."""
    return _dg(tid + "\x00" + text, 16)


def _scope(session: str, body: dict) -> str:
    """Which conversation a call belongs to: the session header plus the first message, both
    stable across the conversation's turns. A coarse scope, used only to count a repeated call."""
    try:
        first = json.dumps(body["messages"][0], sort_keys=True, separators=(",", ":"), default=str)
    except Exception:
        first = ""
    return _dg(f"{session}|{first}")


def full_tools(env: Optional[Mapping[str, str]] = None) -> frozenset:
    names = set(FULL_FIDELITY)
    raw = str((os.environ if env is None else env).get(FULL_TOOLS_ENV, ""))
    for p in raw.split(",")[:20]:
        p = p.strip()
        if p and len(p) <= 64:
            names.add(p)
    return frozenset(names)


class State:
    """What the layer remembers. Decisions by key (a digest), the calls it shortened, per-tool
    counts. Digests, tool names and counts only; never a result's text or a tool input."""

    def __init__(self, cap: int = LEDGER_MAX, calls_cap: int = CALLS_MAX, stats_cap: int = STATS_MAX) -> None:
        self.cap, self.calls_cap, self.stats_cap = cap, calls_cap, stats_cap
        self._lock = threading.Lock()
        self._ledger: OrderedDict = OrderedDict()   # key -> (compressed, saved chars, shape was a str)
        self._calls: OrderedDict = OrderedDict()    # (scope, tool, input digest) -> True
        self._stats: dict = {}                      # tool -> [compressed, misses]
        self.evictions = 0

    def get(self, key: str):
        with self._lock:
            e = self._ledger.get(key)
            if e is not None:
                self._ledger.move_to_end(key)
            return e

    def admits(self, tool: str) -> bool:
        with self._lock:
            return tool in self._stats or len(self._stats) < self.stats_cap

    def call_state(self, call: tuple) -> int:
        """0 never shortened here; 1 its result was shortened; 2 it was asked for again, so it
        is served whole from now on in this conversation."""
        with self._lock:
            return self._calls.get(call, 0)

    @staticmethod
    def _off(c: int, m: int) -> bool:
        return c >= MIN_SAMPLE and (m / c) > MISS_LIMIT

    def disabled(self, tool: str) -> bool:
        with self._lock:
            c, m = self._stats.get(tool, (0, 0))
        return self._off(c, m)

    def commit(self, plan: "Plan") -> list:
        """Apply a plan's staged decisions in one step; returns the tools that just switched off."""
        with self._lock:
            was = {t for t, (c, m) in self._stats.items() if self._off(c, m)}
            for key, compressed, saved, as_str, tool in plan.puts:
                self._ledger[key] = (compressed, saved, as_str)
                self._ledger.move_to_end(key)
                if compressed:
                    self._stats.setdefault(tool, [0, 0])[0] += 1
            for call in plan.calls_add:
                self._calls[call] = 1
                self._calls.move_to_end(call)
            for call in plan.calls_demand:
                self._calls[call] = 2                   # counted as a miss once; whole from now on
                self._calls.move_to_end(call)
            for tool in plan.miss_tools:
                self._stats.setdefault(tool, [0, 0])[1] += 1
            for st in self._stats.values():
                if st[0] > FORGET_AT:
                    st[0], st[1] = st[0] // 2, st[1] // 2
            for od, cap in ((self._ledger, self.cap), (self._calls, self.calls_cap)):
                while len(od) > cap:
                    od.popitem(last=False)
                    self.evictions += 1
            return sorted(t for t, (c, m) in self._stats.items() if self._off(c, m) and t not in was)

    def reset_tool(self, tool: str) -> None:
        with self._lock:
            self._stats.pop(tool, None)

    def tool_stats(self) -> dict:
        with self._lock:
            return {t: {"compressed": c, "misses": m, "disabled": self._off(c, m)}
                    for t, (c, m) in self._stats.items()}


ON_STATE = State()
SHADOW_STATE = State()


# ------------------------------------------------------------------------------- planning


@dataclass
class Plan:
    reason: str
    changes: dict = field(default_factory=dict)     # (message index, block index) -> new text
    shape: dict = field(default_factory=dict)       # (message index, block index) -> content is a str
    puts: list = field(default_factory=list)        # staged decisions: (key, compressed, saved, str?, tool)
    calls_add: list = field(default_factory=list)   # staged: calls whose result was shortened
    calls_demand: list = field(default_factory=list)  # staged: calls asked for again (miss, then whole)
    miss_tools: list = field(default_factory=list)
    new_saved: int = 0                              # characters removed from blocks decided now
    hist_saved: int = 0                             # ... from blocks decided earlier, re-sent now
    n_new: int = 0
    n_hist: int = 0
    misses: int = 0
    exempt: int = 0
    unstable: int = 0
    disabled_now: list = field(default_factory=list)
    by_tool: dict = field(default_factory=dict)


def _uses(msgs: list) -> dict:
    out: dict = {}
    for m in msgs:
        c = m.get("content") if isinstance(m, dict) and m.get("role") == "assistant" else None
        for b in c if isinstance(c, list) else ():
            if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("id"), str):
                name = b.get("name")
                try:
                    ik = _dg(json.dumps(b.get("input"), sort_keys=True, separators=(",", ":"), default=str))
                except (TypeError, ValueError):
                    ik = None
                out[b["id"]] = (name if isinstance(name, str) and 0 < len(name) <= 64 else "unknown", ik)
    return out


def _result_text(blk: dict) -> Optional[str]:
    """The text of a result made only of plain text, else None. A block with any key but `type`
    and `text` (citations, cache_control) is not plain, and is left alone."""
    c = blk.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list) and c and all(
            isinstance(x, dict) and x.get("type") == "text" and isinstance(x.get("text"), str)
            and set(x) <= {"type", "text"} for x in c):
        return "\n".join(x["text"] for x in c)
    return None


def _scan_chars(msgs: list) -> int:
    n = 0
    for m in msgs:
        c = m.get("content") if isinstance(m, dict) and m.get("role") == "user" else None
        for b in c if isinstance(c, list) else ():
            if isinstance(b, dict) and b.get("type") == "tool_result":
                x = b.get("content")
                if isinstance(x, str):
                    n += len(x)
                elif isinstance(x, list):
                    n += sum(len(y["text"]) for y in x if isinstance(y, dict) and isinstance(y.get("text"), str))
    return n


def plan_request(body: dict, state: State, full: frozenset, scope: str) -> Plan:
    """Decide, without touching `state`: every change it wants is staged on the Plan."""
    msgs = body["messages"]
    if _scan_chars(msgs) > MAX_SCAN_CHARS:
        return Plan("too_large")
    last, uses, plan = lk.last_user_index(body), _uses(msgs), Plan("ok")
    for i, m in enumerate(msgs):
        c = m.get("content") if isinstance(m, dict) and m.get("role") == "user" else None
        if not isinstance(c, list):
            continue
        for j, blk in enumerate(c):
            if not (isinstance(blk, dict) and blk.get("type") == "tool_result"):
                continue
            tid, text = blk.get("tool_use_id"), _result_text(blk)
            if not isinstance(tid, str) or text is None or blk.get("is_error") or len(text) < nt.MIN_CHARS:
                continue
            key, e = _key(tid, text), None
            e = state.get(key)
            if e is not None:
                if not e[0]:
                    continue
                out = nt.compress_text(text)
                if out is None:
                    plan.unstable += 1
                    continue
                plan.changes[(i, j)], plan.shape[(i, j)] = out, e[2]      # the stored shape, not today's
                plan.hist_saved += len(text) - len(out)
                plan.n_hist += 1
                continue
            tool, ik = uses.get(tid, ("unknown", None))
            if i != last or tool == "unknown" or not state.admits(tool):
                continue                         # first seen in the history: never decided
            as_str = isinstance(blk.get("content"), str)
            if tool in full or state.disabled(tool):
                plan.puts.append((key, False, 0, as_str, tool))
                plan.exempt += 1
                continue
            call = (scope, tool, ik)
            cs = state.call_state(call) if ik else 0
            if cs:                               # asked for again: serve it whole, count the first time
                plan.puts.append((key, False, 0, as_str, tool))
                if cs == 1:
                    plan.calls_demand.append(call)
                    plan.miss_tools.append(tool)
                    plan.misses += 1
                else:
                    plan.exempt += 1
                continue
            out = nt.compress_text(text)
            if out is None:
                continue
            plan.puts.append((key, True, len(text) - len(out), as_str, tool))
            if ik:
                plan.calls_add.append(call)
            plan.changes[(i, j)], plan.shape[(i, j)] = out, as_str
            plan.new_saved += len(text) - len(out)
            plan.n_new += 1
            plan.by_tool[tool] = plan.by_tool.get(tool, 0) + 1
    return plan


def apply_changes(body: dict, plan: Plan) -> dict:
    """A copy of `body` with the planned texts in place. Only the path to each changed block is
    copied; every other message, `system` and `tools` stay the same objects."""
    msgs = list(body["messages"])
    for i in sorted({k[0] for k in plan.changes}):
        blocks = list(msgs[i]["content"])
        for (mi, j), out in plan.changes.items():
            if mi == i:
                blocks[j] = {**blocks[j], "content": out if plan.shape[(mi, j)]
                             else [{"type": "text", "text": out}]}
        msgs[i] = {**msgs[i], "content": blocks}
    new = dict(body)
    new["messages"] = msgs
    return new


# ----------------------------------------------------------------------------- the seam


@dataclass
class CompressCtx:
    mode: str
    plan: Plan
    session: str
    applied: bool


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None,
                model: Any = None) -> tuple:
    """Returns `(body, ctx)`. ctx is None when the layer is off: nothing was read or recorded.
    `shadow` runs the whole decision against its own State and never changes the body."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    state = ON_STATE if mode == "on" else SHADOW_STATE
    with lk.timed() as t:
        try:
            reason = "provider" if provider != "anthropic" else stand_down_reason(body, model)
            plan = Plan(reason) if reason else plan_request(body, state, full_tools(env), _scope(session, body))
            new_body = apply_changes(body, plan) if (mode == "on" and plan.changes) else body
            plan.disabled_now = state.commit(plan)     # only now: the body above was built without a fault
        except Exception as exc:                       # a layer fault must never reach the request
            plan, new_body = Plan("error:" + type(exc).__name__), body
    applied = new_body is not body
    would = plan.n_new + plan.n_hist
    why = "nothing_eligible" if plan.reason == "ok" else plan.reason
    action = "apply" if applied else ("shadow" if mode == "shadow" and would else "skip:" + why)
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=why, overhead_ms=t.ms,
        detail={"blocks_new": plan.n_new, "blocks_hist": plan.n_hist, "misses": plan.misses,
                "exempt": plan.exempt, "unstable": plan.unstable, "by_tool": plan.by_tool,
                "disabled_now": plan.disabled_now, "evictions": state.evictions, "version": nt.VERSION,
                "sums": {"misses": plan.misses, "exempt": plan.exempt, "unstable": plan.unstable,
                         "tools_disabled": len(plan.disabled_now)}}))
    return new_body, CompressCtx(mode, plan, session, applied)


def post_usage(ctx: Optional[CompressCtx], usage: Optional[Mapping[str, Any]], *,
               sink: Any = None) -> None:
    """One `observe` event per request that shortened (or, in shadow, would have shortened) a
    result. `on` carries a labelled gross estimate; `shadow` carries none, only counters."""
    if ctx is None or not (ctx.plan.n_new or ctx.plan.n_hist):
        return
    u = usage if isinstance(usage, Mapping) else {}
    cr = u.get("cache_read")
    cached = isinstance(cr, int) and not isinstance(cr, bool) and cr > 0
    p, w = ctx.plan, (HIST_CACHED_WEIGHT if cached else 1.0)
    new_t, hist_t = nt.est_tokens(p.new_saved), nt.est_tokens(p.hist_saved)
    est = new_t + int(hist_t * w)
    sums = {"saved_chars_new": p.new_saved, "saved_chars_hist": p.hist_saved,
            "blocks_new": p.n_new, "blocks_hist": p.n_hist,
            "est_tokens_" + ("avoided" if ctx.mode == "on" else "would_avoid"): est}
    lk.emit(sink, lk.LayerEvent(
        LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage",
        est_tokens_avoided=est if (ctx.mode == "on" and est > 0) else None,
        est_basis=BASIS if (ctx.mode == "on" and est > 0) else None,
        observed={"cache_read": cr, "input_tokens": u.get("input_tokens")},
        detail={"sums": sums,
                "row": {"by_tool": p.by_tool, "weight": w, "version": nt.VERSION, "gross": True,
                        "tokens_new": new_t, "tokens_hist": hist_t, "misses": p.misses}}))
