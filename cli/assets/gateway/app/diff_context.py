"""Layer: incremental diff context (import-prune set, layer 2), as a same-request line diff.

WHAT THE SPEC ASKED FOR, AND WHY THIS DIFFERS
---------------------------------------------
The spec keeps the last version of every file "in the session", sends a diff plus a reference to
it, and lets the model ask for the full version back. A proxy cannot do the last part: the model
cannot see a gateway cache and no tool loop runs here, so "restore on request" has no wire form.
The one prior version the model CAN see is an earlier block in the SAME request. So this layer
rewrites a later result of the same tool call (default: Claude Code's `Read`) as a unified diff
against the nearest earlier result of that call that was itself sent in full.

THE TRACKER (shared; `ast_diff` should import it, not write a second one)
-------------------------------------------------------------------------
`same_call_results(messages, tool_names)` returns every `tool_result` whose `tool_use_id` resolves
to an earlier `tool_use` with an allowed name, keyed by (name, canonical input). The key needs no
path parsing, and `offset` / `limit` are part of it, so a partial read is never diffed against a
full one.

WHAT MAKES IT SAFE
------------------
  * Prefix stability. The client re-sends its history every turn, so the same two blocks must give
    the same bytes on every later turn. The decision for result k reads only results before k; the
    base is the nearest earlier result with that key sent in full; a diffed block is never a base.
    No clock, no randomness, no wall-clock abort: work is bounded by a line cap and by difflib's
    autojunk (see `_opcodes`), and the worst case is tested. The memo is for speed only.
  * Exact-match edits. The model edits by copying `old_string` from text it was shown. Unchanged
    lines are the earlier result's lines byte for byte, changed lines are the `+` lines byte for
    byte. A Read result is `cat -n` form, where one inserted line renumbers every later line; the
    numbering is detected strictly (one width and delimiter, consecutive numbers), the CONTENT is
    compared, and the hunk headers carry the real numbers. Before a block is replaced the layer
    applies its own diff to the base and requires the content of the real later block back, exactly;
    otherwise the block is sent in full (`self_check`). Lines are split on "\\n" only, so CR, tabs,
    trailing spaces and a missing final newline survive.
  * Stand-downs (each a counted skip reason): not Anthropic Messages; `context_management` on the
    body (the provider can clear the base); thinking requested or any thinking block in history
    (on models with preserved thinking, editing an earlier message invalidates the thinking blocks
    after it and a request that sends them back can get a 400); `is_error`; content that is not one
    plain text block; first occurrence; byte-identical to the base (that is `tool_result_reuse`'s);
    a block that already starts with "[cheaper " (another layer's text); change over 40 %; a diff
    that is not clearly shorter; a block over the size or cost cap.

WHAT IT DOES NOT CLAIM
----------------------
`est_tokens_avoided` is characters removed from THIS request divided by four, gross of cache effects,
and says so in `est_basis`. The first `on` request in a warm session moves the cached prefix from the
first rewritten block; that cost is recorded as `first_rewritten_msg` and NOT netted, and no later-turn
cache saving is claimed. Whether a model copies correctly from the diff is not measured: it needs real
traffic, which is why the layer ships off and `shadow` comes first.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import threading
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional

import layer_kit as lk

LAYER = "diff_context"
MARKER = "[cheaper diff_context v1"
FOREIGN_PREFIX = "[cheaper "
ENV_TOOLS = "CHEAPER_DIFF_CONTEXT_TOOLS"
DEFAULT_TOOLS = ("Read",)

CHANGE_LIMIT = 0.40            # spec 2.3: a change over 40 % of the file falls back to the full block
CONTEXT_LINES = 3
MIN_SAVED_CHARS = 800          # a diff must remove at least this many characters (about 200 tokens)
MAX_RATIO = 0.60               # ... and be at most this share of the block
MAX_LINES = 4000               # per block; larger is sent in full
MAX_CHARS = 400_000
MAX_TOTAL_CHARS = 2_000_000    # per request, counted over diff attempts in message order
MEMO_MAX = 256
CHARS_PER_TOKEN = 4            # savings estimate: deliberately LOW (lk.est_tokens is the high size gate)
EST_BASIS = "chars_div_4_gross_of_cache"

_ID_OK = re.compile(r"^[A-Za-z0-9_\-]{1,100}$")
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@$")
_NUM_PREFIX = re.compile(r"^( *)(\d+)([\t\u2192])")


# ------------------------------------------------------------------------------ switches

def _env(env: Optional[Mapping[str, str]]) -> Mapping[str, str]:
    return lk._default_env() if env is None else env


def resolve_mode(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """'off' | 'shadow' | 'on', the same protocol as `layer_kit.layer_mode`.

    `layer_mode` answers 'off' for a name that is not in `layer_kit.LAYERS`, and this layer's name is
    registered by a separate small change (a patch, see the cover note). Until then this applies the
    identical rules to its own name; once registered it simply delegates, so there is one source of
    truth. A test pins that the two agree."""
    if LAYER in lk.LAYERS:
        return lk.layer_mode(LAYER, headers, env)
    e = _env(env)
    if str(e.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in lk._TRUTHY:
        return "off"
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None:
        names = {p.strip().lower() for p in kill.split(",") if p.strip()}
        if names & {"all", "1", "true", "yes", LAYER}:
            return "off"
    raw = str(e.get(lk.ENV_PREFIX + LAYER.upper(), "off")).strip().lower()
    return raw if raw in lk.MODES else "off"


def tool_names(env: Optional[Mapping[str, str]] = None) -> tuple:
    raw = str(_env(env).get(ENV_TOOLS, "")).strip()
    names = tuple(p.strip() for p in raw.split(",") if p.strip())
    return names or DEFAULT_TOOLS


# ----------------------------------------------------------------------------- the tracker

@dataclass(frozen=True)
class CallResult:
    msg_i: int
    blk_i: int
    tool_use_id: str
    name: str
    key: str                    # digest of (tool name, canonical input)
    text: Optional[str]         # the result text when it is one plain text block, else None
    shape: str                  # "str" (content is a string) or "block" (one text block)
    is_error: bool


def _digest(s: str) -> str:
    return hashlib.blake2b(s.encode("utf-8", "surrogatepass"), digest_size=16).hexdigest()


def _plain(content: Any) -> tuple:
    if isinstance(content, str):
        return content, "str"
    if isinstance(content, list) and len(content) == 1:
        b = content[0]
        if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
            return b["text"], "block"
    return None, ""


def same_call_results(messages: Any, names: Iterable[str]) -> list:
    """Every `tool_result` in `messages`, in order, whose `tool_use_id` names an EARLIER `tool_use`
    whose tool name is in `names`. Pure, never raises, reads nothing but the array.

    Two results with equal `key` are the same call (same tool, same input), so a later one can be
    compared with an earlier one the model can see."""
    allowed = set(names)
    out: list = []
    if not allowed or not isinstance(messages, list):
        return out
    calls: dict = {}
    for mi, m in enumerate(messages):
        if not isinstance(m, dict) or not isinstance(m.get("content"), list):
            continue
        for bi, b in enumerate(m["content"]):
            if not isinstance(b, dict):
                continue
            t = b.get("type")
            if t == "tool_use" and m.get("role") == "assistant":
                nm, tid = b.get("name"), b.get("id")
                if isinstance(nm, str) and nm in allowed and isinstance(tid, str):
                    try:
                        canon = json.dumps(b.get("input"), sort_keys=True, separators=(",", ":"),
                                           ensure_ascii=False)
                    except (TypeError, ValueError):
                        continue
                    calls[tid] = (nm, _digest(nm + "\x00" + canon))
            elif t == "tool_result" and m.get("role") == "user":
                tid = b.get("tool_use_id")
                if not isinstance(tid, str) or tid not in calls:
                    continue
                nm, key = calls[tid]
                text, shape = _plain(b.get("content"))
                out.append(CallResult(mi, bi, tid, nm, key, text, shape, bool(b.get("is_error"))))
    return out


# ------------------------------------------------------------------- numbered-read parsing

@dataclass(frozen=True)
class Parsed:
    lines: tuple               # content lines; the cat -n prefix is removed on the numbered run
    first_no: int              # the line number of lines[0] (1 for a raw block)
    numbered: int              # how many leading lines carried the prefix


def parse_block(text: str) -> Parsed:
    """Split on "\\n" only. If the block starts with one uniform `cat -n` run (same width, same
    delimiter, consecutive numbers) covering at least half of the lines, strip that prefix and keep
    the rest (a trailer) as raw lines. Anything less regular is raw: nothing is stripped."""
    raw = text.split("\n")
    m = _NUM_PREFIX.match(raw[0])
    if m:
        width, delim, n0 = len(m.group(1)) + len(m.group(2)), m.group(3), int(m.group(2))
        run = 0
        while run < len(raw):
            pre = str(n0 + run).rjust(width) + delim
            if not raw[run].startswith(pre):
                break
            run += 1
        body = len(raw) - (1 if raw[-1] == "" and len(raw) > 1 else 0)
        if run and run * 2 >= body:
            stripped = tuple(raw[i][len(str(n0 + i).rjust(width) + delim):] for i in range(run))
            return Parsed(stripped + tuple(raw[run:]), n0, run)
    return Parsed(tuple(raw), 1, 0)


# ------------------------------------------------------------------------ diff and render

class _Fixed(difflib.SequenceMatcher):
    """A SequenceMatcher whose opcodes are supplied, so `get_grouped_opcodes` can group them."""

    def __init__(self, ops: list) -> None:
        super().__init__(None, "", "")
        self._ops = ops

    def get_opcodes(self) -> list:
        return self._ops


def _opcodes(a: tuple, b: tuple) -> list:
    """Opcodes of a -> b after trimming the common head and tail. A pure function of the two tuples.

    Cost is bounded without a clock: with `autojunk` a line that makes up more than 1 % of a block of
    200 or more lines (a blank line, a closing brace) is not an anchor, so no line has more than about
    n / 100 candidate matches and the work is at most about n**2 / 100 steps; `MAX_LINES` caps n. The
    price is a poorer diff when the edit is mostly in such lines, never a wrong one: the self-check
    below applies the diff and compares."""
    n = min(len(a), len(b))
    h = 0
    while h < n and a[h] == b[h]:
        h += 1
    t = 0
    while t < n - h and a[len(a) - 1 - t] == b[len(b) - 1 - t]:
        t += 1
    am, bm = a[h:len(a) - t], b[h:len(b) - t]
    ops: list = []
    if h:
        ops.append(("equal", 0, h, 0, h))
    if am or bm:
        for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, am, bm, autojunk=True).get_opcodes():
            ops.append((tag, i1 + h, i2 + h, j1 + h, j2 + h))
    if t:
        ops.append(("equal", len(a) - t, len(a), len(b) - t, len(b)))
    return ops


def _rng(start: int, length: int) -> str:
    """Unified-diff range: `start` is the 1-based number of the first line."""
    if length == 1:
        return str(start)
    if not length:
        start -= 1
    return f"{start},{length}"


def _notice(base_id: str) -> str:
    return (f"{MARKER}: this result is the same call as tool result {base_id} with the changes below. "
            "Lines not listed are unchanged. Hunk headers give old (that result) and new (this result) "
            "line numbers. Take text for an edit from the + and context lines here, or from that "
            "result for lines not listed.]")


def render_diff(base_id: str, a: Parsed, b: Parsed, ops: list) -> str:
    out = [_notice(base_id)]
    for group in _Fixed(ops).get_grouped_opcodes(CONTEXT_LINES):
        i1, i2, j1, j2 = group[0][1], group[-1][2], group[0][3], group[-1][4]
        out.append(f"@@ -{_rng(i1 + a.first_no, i2 - i1)} +{_rng(j1 + b.first_no, j2 - j1)} @@")
        for tag, x1, x2, y1, y2 in group:
            if tag == "equal":
                out.extend(" " + s for s in a.lines[x1:x2])
                continue
            if tag in ("replace", "delete"):
                out.extend("-" + s for s in a.lines[x1:x2])
            if tag in ("replace", "insert"):
                out.extend("+" + s for s in b.lines[y1:y2])
    return "\n".join(out)


def apply_diff(a: Parsed, b_first_no: int, rendered: str) -> tuple:
    """The content lines a model reconstructs from `a` plus `rendered`. Strict: a context or removed
    line that does not match the base, a wrong count, or a header that disagrees with the lines
    raises ValueError. Used as the layer's own self-check and by the tests."""
    lines = rendered.split("\n")
    if not lines or not lines[0].startswith(MARKER):
        raise ValueError("not a diff_context block")
    out: list = []
    pos = 0
    i = 1
    while i < len(lines):
        m = _HUNK.match(lines[i])
        if not m:
            raise ValueError(f"expected a hunk header, got {lines[i][:40]!r}")
        i += 1
        olen = int(m.group(2)) if m.group(2) is not None else 1
        nlen = int(m.group(4)) if m.group(4) is not None else 1
        start = int(m.group(1)) - a.first_no + (1 if olen == 0 else 0)
        if start < pos or start > len(a.lines):
            raise ValueError("hunk out of order")
        out.extend(a.lines[pos:start])
        pos = start
        n_before = len(out)
        if int(m.group(3)) + (1 if nlen == 0 else 0) != n_before + b_first_no:
            raise ValueError("new-side header disagrees with the lines")
        seen_old = 0
        while i < len(lines) and not lines[i].startswith("@@ "):
            ln = lines[i]
            i += 1
            tag, rest = ln[:1], ln[1:]
            if tag in (" ", "-"):
                if pos >= len(a.lines) or a.lines[pos] != rest:
                    raise ValueError("context or removed line does not match the base")
                pos += 1
                seen_old += 1
                if tag == " ":
                    out.append(rest)
            elif tag == "+":
                out.append(rest)
            else:
                raise ValueError("bad diff line")
        if seen_old != olen or len(out) - n_before != nlen:
            raise ValueError("hunk length disagrees with its header")
    out.extend(a.lines[pos:])
    return tuple(out)


# --------------------------------------------------------------------------- the decision

@dataclass(frozen=True)
class Verdict:
    rendered: Optional[str]    # the replacement text, or None
    reason: str                # "ok" or the skip reason
    changed: float = 0.0       # changed-line share, for the record


_MEMO: "OrderedDict" = OrderedDict()
_MEMO_LOCK = threading.Lock()


def clear_memo() -> None:
    with _MEMO_LOCK:
        _MEMO.clear()


def decide(base_id: str, base_text: str, text: str) -> Verdict:
    """Should `text` (a later result) be sent as a diff against `base_text` (an earlier one)? A pure
    function of its arguments; the memo only saves time."""
    mk = (base_id, _digest(base_text), _digest(text))
    with _MEMO_LOCK:
        hit = _MEMO.get(mk)
        if hit is not None:
            _MEMO.move_to_end(mk)
            return hit
    v = _decide(base_id, base_text, text)
    with _MEMO_LOCK:
        _MEMO[mk] = v
        while len(_MEMO) > MEMO_MAX:
            _MEMO.popitem(last=False)
    return v


def _decide(base_id: str, base_text: str, text: str) -> Verdict:
    if text == base_text:
        return Verdict(None, "identical")
    if max(len(text), len(base_text)) > MAX_CHARS:
        return Verdict(None, "too_large")
    a, b = parse_block(base_text), parse_block(text)
    if max(len(a.lines), len(b.lines)) > MAX_LINES:
        return Verdict(None, "too_large")
    ops = _opcodes(a.lines, b.lines)
    if all(tag == "equal" for tag, *_ in ops):
        return Verdict(None, "identical")              # same content under different numbering
    changed = sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in ops if tag != "equal")
    frac = changed / max(len(a.lines), len(b.lines), 1)
    if frac > CHANGE_LIMIT:
        return Verdict(None, "fallback_change", frac)
    rendered = render_diff(base_id, a, b, ops)
    if len(rendered) > MAX_RATIO * len(text) or len(text) - len(rendered) < MIN_SAVED_CHARS:
        return Verdict(None, "not_shorter", frac)
    try:
        if apply_diff(a, b.first_no, rendered) != b.lines:
            return Verdict(None, "self_check", frac)
    except ValueError:
        return Verdict(None, "self_check", frac)
    return Verdict(rendered, "ok", frac)


# ------------------------------------------------------------------- planning one request

@dataclass(frozen=True)
class Edit:
    msg_i: int
    blk_i: int
    shape: str
    new_text: str
    base_id: str
    chars_before: int
    chars_after: int


@dataclass
class Plan:
    edits: list = field(default_factory=list)
    skips: Counter = field(default_factory=Counter)
    candidates: int = 0         # results with an earlier result of the same call to compare with

    @property
    def chars_before(self) -> int:
        return sum(e.chars_before for e in self.edits)

    @property
    def chars_after(self) -> int:
        return sum(e.chars_after for e in self.edits)


def _has_thinking_blocks(messages: list) -> bool:
    for m in messages:
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list) and any(
                isinstance(b, dict) and b.get("type") in ("thinking", "redacted_thinking") for b in c):
            return True
    return False


def plan_request(messages: list, names: Iterable[str]) -> Plan:
    """Decide, for every tracked result in message order, whether it becomes a diff. Result k is
    judged on results before k only (the prefix property)."""
    plan = Plan()
    anchors: dict = {}          # key -> the nearest earlier result with that key sent in full
    spent = 0
    for r in same_call_results(messages, names):
        if r.is_error:
            plan.skips["is_error"] += 1
            continue
        if r.text is None:
            plan.skips["non_text"] += 1
            continue
        if r.text.startswith(FOREIGN_PREFIX):
            plan.skips["foreign_marker"] += 1
            continue
        base = anchors.get(r.key)
        if base is None:
            plan.skips["first"] += 1
            anchors[r.key] = r
            continue
        plan.candidates += 1
        if not (_ID_OK.match(base.tool_use_id) and _ID_OK.match(r.tool_use_id)):
            plan.skips["bad_id"] += 1
            anchors[r.key] = r
            continue
        spent += len(r.text)
        if spent > MAX_TOTAL_CHARS:
            plan.skips["request_budget"] += 1
            anchors[r.key] = r
            continue
        v = decide(base.tool_use_id, base.text, r.text)
        if v.rendered is not None:
            plan.edits.append(Edit(r.msg_i, r.blk_i, r.shape, v.rendered, base.tool_use_id,
                                   len(r.text), len(v.rendered)))
            continue                                   # the base stays the anchor
        plan.skips[v.reason] += 1
        if v.reason != "identical":
            anchors[r.key] = r                         # a full block, and the newest one
    return plan


def apply_plan(body: dict, plan: Plan) -> dict:
    """A new body with the planned blocks replaced. Only the path to each changed message is copied;
    earlier messages, `system` and `tools` stay the same objects."""
    if not plan.edits:
        return body
    msgs = list(body["messages"])
    by_msg: dict = {}
    for e in plan.edits:
        by_msg.setdefault(e.msg_i, []).append(e)
    for mi, edits in by_msg.items():
        m = msgs[mi]
        content = list(m["content"])
        for e in edits:
            blk = content[e.blk_i]
            if e.shape == "str":
                content[e.blk_i] = {**blk, "content": e.new_text}
            else:
                content[e.blk_i] = {**blk, "content": [{**blk["content"][0], "text": e.new_text}]}
        msgs[mi] = {**m, "content": content}
    out = dict(body)
    out["messages"] = msgs
    return out


# --------------------------------------------------------------------------- the seam shape

@dataclass
class DiffCtx:
    mode: str
    applied: bool
    session: str
    diffs: int
    chars_saved: int


def gate(body: Any, provider: str) -> Optional[str]:
    """The request-level skip reason, or None when the layer may look at this request."""
    if provider != "anthropic":
        return "provider"
    if not lk.is_anthropic_messages(body):
        return "shape"
    if body.get("context_management"):
        return "context_management"
    if lk.has_thinking(body) or _has_thinking_blocks(body["messages"]):
        return "thinking"
    return None


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None,
                names: Optional[Iterable[str]] = None) -> tuple:
    """Returns (body, ctx). ctx is None when the layer is off: nothing read, nothing recorded.
    Never raises; a fault leaves the caller's own body."""
    mode = resolve_mode(headers, env)
    if mode == "off":
        return body, None
    plan = Plan()
    reason = None
    new_body = body
    with lk.timed() as t:
        try:
            reason = gate(body, provider)
            if reason is None:
                plan = plan_request(body["messages"], names if names is not None else tool_names(env))
                if mode == "on" and plan.edits:
                    new_body = apply_plan(body, plan)
        except Exception as exc:                      # a layer fault must never reach the request
            reason, plan, new_body = "error:" + type(exc).__name__, Plan(), body
    applied = new_body is not body
    saved = plan.chars_before - plan.chars_after
    if reason is None and not plan.edits:
        # The most common skip other than "first" (every file's first read is one), else nothing to compare.
        rest = [k for k, _n in plan.skips.most_common() if k != "first"]
        reason = rest[0] if rest else "no_rereads"
    action = ("apply" if applied else "shadow" if plan.edits else "skip:" + str(reason))
    est = saved // CHARS_PER_TOKEN if plan.edits else None
    first = min((e.msg_i for e in plan.edits), default=None)
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=str(reason or "ok"),
        est_tokens_avoided=est, est_basis=EST_BASIS if est is not None else None, overhead_ms=t.ms,
        detail={"diffs": len(plan.edits), "candidates": plan.candidates,
                "chars_before": plan.chars_before, "chars_after": plan.chars_after,
                "skips": dict(plan.skips), "first_rewritten_msg": first}))
    return new_body, DiffCtx(mode, applied, session, len(plan.edits), saved)


def post_usage(ctx: Optional[DiffCtx], usage: Optional[Mapping[str, Any]], *, sink: Any = None) -> None:
    """Record the provider-reported cache figures for a call this layer rewrote (`on`) or would have
    rewritten (`shadow`), so a reader can compare the two groups. No saving is computed here."""
    if ctx is None or ctx.diffs == 0:
        return
    obs = {}
    if isinstance(usage, Mapping):
        for k in ("input_tokens", "cache_read", "cache_create_5m", "cache_create_1h"):
            v = usage.get(k)
            obs[k] = v if isinstance(v, int) and not isinstance(v, bool) else None
    lk.emit(sink, lk.LayerEvent(
        LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage", observed=obs,
        detail={"diffs": ctx.diffs, "chars_saved": ctx.chars_saved, "rewritten": ctx.applied}))
