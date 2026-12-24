"""Layer: predictive tool-argument elision (dict-norm set, spec section 5). SHADOW-ONLY, PHASE TWO.

WHAT THE SPEC ASKED FOR, AND WHAT THE WIRE ALLOWS
-------------------------------------------------
The spec asked to track which optional tool arguments the model used on recent calls and to omit
the unused ones from the next call, with "the full argument list available for retry". The gateway
never sees a call being formed: the model writes it, the harness runs it. What a proxy can edit is
the tool DEFINITION (`tools[].input_schema.properties`). Three facts decide the design (read in
docs/infra-savings/2026-12-21-dict-norm-set-arg-elide.md, with the provider pages it cites):

  * `tools` is the FIRST block of the cached prefix. "Modifying tool definitions" invalidates the
    entire cache, and on a model with preserved thinking it can also turn the request into a 400.
  * Every change of the elided set rewrites that prefix once, so a saving of 0.1 x D per call must
    repay (w - 0.1) x C per change. The cost model is `calls_to_repay`.
  * "Available for retry" has no wire path: the model cannot ask a proxy for a parameter it was
    never shown. The honest "full list" is the caller's own `tools`, which this module never edits.

So this module does NOT change a request. It decides, from the request's OWN history, which
optional parameters it WOULD elide, prices that net of the cache break a change of the set causes,
and records the figure as a shadow estimate. Nothing about a session is stored: the client re-sends
its `tool_use` blocks every turn, so usage is read from the one body in hand, and the set the
previous request would have had is recomputed from the same history (no cross-turn store at all).

THE DECISION (a pure function of one body)
------------------------------------------
Candidates are the top-level, non-`required` properties of plain custom tools. A parameter is
proposed for elision only when ALL of these hold:
  * its tool was called at least `min_calls` times in this history (default 8) with dict inputs,
  * no call used it, and no user `text` block names it (the spec's "explicitly requested", read as
    the parameter's name appearing as a word in text the user typed; INFERRED, not a wire fact),
  * the tool is not forced by `tool_choice`, not `strict`, has no schema combinator and no
    `$ref` into `properties`, and the request is not one where tools are deferred.

THE ACCOUNTING (survey rule 2: net of the cache break)
------------------------------------------------------
Gross = estimated tokens of the proposed definitions x the rate the call really paid (0.1 for a
cache read, the write rate for a write, 1.0 uncached). A change of the proposed set versus the one
the PREVIOUS request would have had costs (w - 0.1) x cache_read tokens that turn and claims no
saving. Tokens are estimated at 4 characters each, a deliberately LOW count, so the saving is
understated, never overstated. A figure the gateway did not measure (usage unreported) is unknown.

RECORDING. A shadow row stores `tokens_avoided = 0` AND `tokens_spent = 0`; the hypothetical net
lives in `detail` (the `terminate_shadow` precedent). Metrics.layer_summary sums both columns for
every layer, so a hypothetical loss written to `tokens_spent` would read as real spend.
`record_kwargs(live=True)` is the shape a wired `on` mode would use (a net loss goes in
`tokens_spent`); nothing calls it, because `on` cannot do more than `shadow` on this wire.

NO PROMPT TEXT, NO TOOL NAME, NO PARAMETER NAME IS STORED. Events and counters hold counts, sizes
and 32-bit hashes. A fault leaves the request untouched and is counted.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping, Optional

import layer_kit as lk
import layers

LAYER = "arg_elide"
BASIS = "shadow_estimate"
ENV_MIN_CALLS = "CHEAPER_ARG_ELIDE_MIN_CALLS"
DEFAULT_MIN_CALLS = 8
MIN_CALLS_BOUNDS = (2, 200)
CHARS_PER_TOKEN = 4.0            # a LOW estimate on purpose: the saving is understated
RATE_READ, RATE_WRITE_5M, RATE_WRITE_1H, RATE_FRESH = 0.1, 1.25, 2.0, 1.0
MAX_TOOLS = 512
MAX_PROPS = 256                  # per tool
MAX_MESSAGES = 4000
MAX_BLOCKS = 20000               # blocks read from a history, as a work bound
MAX_USER_CHARS = 2_000_000       # of user text scanned; beyond it the request is skipped, not guessed
MAX_WORDS = 200_000
MAX_REPLAY_STEPS = 600           # user turns evaluated one by one; more are evaluated at the end only
DETAIL_TOP = 6
DETAIL_MAX_CHARS = 1800          # Metrics.record_layer_event cuts `detail` at 2000 characters
COMBINATORS = ("anyOf", "oneOf", "allOf", "not", "if", "then", "else", "dependentRequired",
               "dependentSchemas", "dependencies", "$ref")
COUNTERS = layers.Counters()
_WORD = re.compile(r"[A-Za-z0-9_\-]+")


def _h8(s: str) -> str:
    return hashlib.blake2b(str(s).encode("utf-8", "replace"), digest_size=4).hexdigest()


def _tok(chars: int) -> int:
    return max(1, int(chars / CHARS_PER_TOKEN))


def _min_calls(explicit: Optional[int] = None, env: Optional[Mapping[str, str]] = None) -> int:
    raw = explicit if explicit is not None else (env or {}).get(ENV_MIN_CALLS)
    try:
        v = int(raw) if raw is not None else DEFAULT_MIN_CALLS
    except (TypeError, ValueError):
        v = DEFAULT_MIN_CALLS
    return max(MIN_CALLS_BOUNDS[0], min(MIN_CALLS_BOUNDS[1], v))


def _dumps(x: Any) -> str:
    return json.dumps(x, separators=(",", ":"), ensure_ascii=False, default=str)


@dataclass(frozen=True)
class Tool:
    name: str
    required: frozenset
    props: tuple                 # ((property name, lowercase name, estimated tokens), ...)


@dataclass
class ToolsView:
    tools: list = field(default_factory=list)       # eligible Tool entries
    skip: Optional[str] = None                      # why the whole request is left alone
    n_tools: int = 0                                # entries in the caller's `tools`
    tools_tokens: int = 0                           # estimated tokens of the whole `tools` array
    skipped: dict = field(default_factory=dict)     # reason -> number of tools left alone


def _tool_entry(t: Any, forced: Optional[str], seen: dict) -> "tuple[Optional[Tool], Optional[str]]":
    """(Tool, None) for an eligible custom tool, else (None, reason)."""
    if not isinstance(t, dict):
        return None, "not_dict"
    ty = t.get("type")
    if ty not in (None, "custom"):
        return None, "server_tool"
    name, sch = t.get("name"), t.get("input_schema")
    if not isinstance(name, str) or not name:
        return None, "no_name"
    seen[name] = seen.get(name, 0) + 1
    if t.get("strict"):
        return None, "strict"
    if name == forced:
        return None, "tool_choice"
    if not isinstance(sch, dict) or not isinstance(sch.get("properties"), dict) or not sch["properties"]:
        return None, "no_properties"
    if any(k in sch for k in COMBINATORS):
        return None, "combinators"
    req = sch.get("required", [])
    if not isinstance(req, list) or not all(isinstance(r, str) for r in req):
        return None, "bad_required"
    if len(sch["properties"]) > MAX_PROPS or "#/properties/" in _dumps(sch):
        return None, "unsafe_schema"
    props = tuple((k, k.lower(), _tok(len(_dumps({k: v})) - 1))
                  for k, v in sch["properties"].items() if isinstance(k, str))
    return Tool(name, frozenset(req), props), None


def read_tools(body: dict) -> ToolsView:
    """The eligible custom tools of `body`, or a skip reason for the whole request."""
    tools = body.get("tools")
    if not isinstance(tools, list) or not tools:
        return ToolsView(skip="no_tools")
    if len(tools) > MAX_TOOLS:
        return ToolsView(skip="too_large", n_tools=len(tools))
    view = ToolsView(n_tools=len(tools), tools_tokens=_tok(len(_dumps(tools))))
    tc = body.get("tool_choice")
    forced = tc.get("name") if isinstance(tc, dict) and tc.get("type") == "tool" else None
    seen: dict = {}
    for t in tools:
        if isinstance(t, dict) and (t.get("defer_loading")
                                    or str(t.get("type") or "").startswith("tool_search")):
            return ToolsView(skip="client_defers", n_tools=len(tools))
        ent, why = _tool_entry(t, forced if isinstance(forced, str) else None, seen)
        if ent is not None:
            view.tools.append(ent)
        else:
            view.skipped[why] = view.skipped.get(why, 0) + 1
    dup = {n for n, c in seen.items() if c > 1}
    if dup:
        view.tools = [t for t in view.tools if t.name not in dup]
        view.skipped["dup_name"] = len(dup)
    return view


class _Scan:
    """An incremental read of a history: calls and used keys per tool, user words, thinking.

    It reads only `tool_use` blocks of assistant turns and the `text` the user typed. A
    `tool_result` is never read: it is the harness's output, not a request for anything."""

    __slots__ = ("calls", "used", "bad", "words", "thinking", "blocks", "chars", "too_large")

    def __init__(self) -> None:
        self.calls: dict = {}
        self.used: dict = {}
        self.bad: set = set()
        self.words: set = set()
        self.thinking = False
        self.blocks = 0
        self.chars = 0
        self.too_large = False

    def feed(self, msg: Any) -> None:
        if self.too_large or not isinstance(msg, dict):
            return
        role, content = msg.get("role"), msg.get("content")
        if role == "user":
            text = lk.content_text(content)
            self.chars += len(text)
            if self.chars > MAX_USER_CHARS:
                self.too_large = True
                return
            if text:
                self.words.update(w.lower() for w in _WORD.findall(text))
                if len(self.words) > MAX_WORDS:
                    self.too_large = True
                    return
        if not isinstance(content, list):
            return
        for b in content:
            self.blocks += 1
            if self.blocks > MAX_BLOCKS:
                self.too_large = True
                return
            if not isinstance(b, dict):
                continue
            ty = b.get("type")
            if ty in ("thinking", "redacted_thinking"):
                self.thinking = True
            elif role == "assistant" and ty == "tool_use" and isinstance(b.get("name"), str):
                name, inp = b["name"], b.get("input")
                if not isinstance(inp, dict):
                    self.bad.add(name)
                    continue
                self.calls[name] = self.calls.get(name, 0) + 1
                self.used.setdefault(name, set()).update(k for k in inp if isinstance(k, str))


def _elide(tools: list, scan: _Scan, min_calls: int) -> dict:
    """tool name -> sorted parameter names the layer would elide, given what `scan` has read."""
    out: dict = {}
    for t in tools:
        if t.name in scan.bad or scan.calls.get(t.name, 0) < min_calls:
            continue
        used = scan.used.get(t.name, ())
        drop = sorted(p for p, low, _ in t.props
                      if p not in t.required and p not in used and low not in scan.words)
        if drop:
            out[t.name] = tuple(drop)
    return out


def _pairs(elided: Mapping) -> frozenset:
    return frozenset((t, p) for t, ps in elided.items() for p in ps)


@dataclass
class Plan:
    skip: Optional[str] = None
    elided: dict = field(default_factory=dict)      # tool name -> sorted parameter names
    est_tokens: int = 0                             # estimated tokens of the proposed definitions
    n_tools: int = 0
    n_eligible: int = 0
    n_candidates: int = 0                           # optional parameters of the eligible tools
    candidate_tokens: int = 0
    tools_tokens: int = 0
    min_calls: int = DEFAULT_MIN_CALLS
    skipped: dict = field(default_factory=dict)
    top: tuple = ()                                 # ((tokens, tool hash, param hash), ...) largest first

    @property
    def n_elided(self) -> int:
        return sum(len(v) for v in self.elided.values())


@dataclass
class Analysis:
    plan: Plan
    changed: bool = False        # the proposed set differs from the previous request's
    breaks: Optional[int] = None  # changes of the proposed set over the history (None: not replayed)
    restores: int = 0            # pairs that left the set because they were used or named later
    regret: int = 0              # pairs proposed at some point and used later
    blocked: tuple = ()          # reasons a LIVE elision would stand down on this request
    steps: int = 0
    ms: float = 0.0


def _plan(view: ToolsView, elided: dict, mc: int) -> Plan:
    tok = {t.name: {p: k for p, _, k in t.props} for t in view.tools}
    opt = [(k, t.name, p) for t in view.tools for p, _, k in t.props if p not in t.required]
    gone = sorted(((tok[t][p], t, p) for t, ps in elided.items() for p in ps), reverse=True)
    return Plan(elided=elided, est_tokens=sum(g[0] for g in gone), n_tools=view.n_tools,
                n_eligible=len(view.tools), n_candidates=len(opt),
                candidate_tokens=sum(o[0] for o in opt), tools_tokens=view.tools_tokens,
                min_calls=mc, skipped=dict(view.skipped),
                top=tuple((k, _h8(t), _h8(p)) for k, t, p in gone[:DETAIL_TOP]))


def analyze(body: Any, *, min_calls: Optional[int] = None,
            env: Optional[Mapping[str, str]] = None) -> Analysis:
    """The whole decision for one body. Pure: no store, no clock, `body` is never modified."""
    mc = _min_calls(min_calls, env)
    if not isinstance(body, dict):
        return Analysis(Plan(skip="not_dict", min_calls=mc))
    view = read_tools(body)
    msgs = body.get("messages")
    if view.skip or not isinstance(msgs, list) or len(msgs) > MAX_MESSAGES:
        why = view.skip or ("no_messages" if not isinstance(msgs, list) else "too_large")
        return Analysis(Plan(skip=why, n_tools=view.n_tools, min_calls=mc))
    user_ends = [i for i, m in enumerate(msgs) if isinstance(m, dict) and m.get("role") == "user"]
    last_asst = max((i for i, m in enumerate(msgs)
                     if isinstance(m, dict) and m.get("role") == "assistant"), default=-1)
    prev_idx = max((i for i in user_ends if i < last_asst), default=None)
    full = len(user_ends) <= MAX_REPLAY_STEPS
    eval_at = set(user_ends) if full else ({prev_idx} - {None})
    scan, seq, at_prev, ever = _Scan(), None, None, set()
    breaks = restores = 0
    for i, m in enumerate(msgs):
        scan.feed(m)
        if scan.too_large:
            return Analysis(Plan(skip="too_large", n_tools=view.n_tools, min_calls=mc))
        if i in eval_at:
            pairs = _pairs(_elide(view.tools, scan, mc))
            if full and seq is not None and pairs != seq:
                breaks += 1
                restores += len(seq - pairs)
            seq = pairs
            ever |= pairs
            if i == prev_idx:
                at_prev = pairs
    cur = _elide(view.tools, scan, mc)
    cur_pairs = _pairs(cur)
    used_any = {(t, k) for t, ks in scan.used.items() for k in ks}
    blocked = tuple(r for r, hit in (("thinking", scan.thinking or lk.has_thinking(body)),
                                     ("context_management",
                                      isinstance(body.get("context_management"), dict))) if hit)
    return Analysis(_plan(view, cur, mc), changed=at_prev is not None and cur_pairs != at_prev,
                    breaks=breaks if full else None, restores=restores,
                    regret=len(ever & used_any), blocked=blocked, steps=len(eval_at))


def propose(body: dict, plan: Plan) -> Optional[list]:
    """The `tools` array the layer WOULD send, or None when nothing would be removed. Untouched
    tools are the caller's own objects; `body` is never modified."""
    if not plan.elided or not isinstance(body, dict) or not isinstance(body.get("tools"), list):
        return None
    out = []
    for t in body["tools"]:
        name = t.get("name") if isinstance(t, dict) else None
        drop = plan.elided.get(name) if isinstance(name, str) else None
        if not drop:
            out.append(t)
            continue
        sch = t["input_schema"]
        keep = {k: v for k, v in sch["properties"].items() if k not in drop}
        out.append({**t, "input_schema": {**sch, "properties": keep}})
    return out


# ------------------------------------------------------------------------------ accounting


@dataclass(frozen=True)
class Estimate:
    klass: str                   # what the call's cached prefix really paid: read | write5m | write1h | fresh
    rate: float
    write_rate: float
    gross: int                   # est tokens x rate, in fresh-input-token equivalents
    brk: int                     # the cache break a change of the set would cost this turn
    net: int
    avoided: int                 # max(net, 0)
    spent: int                   # max(-net, 0)
    repay_calls: Optional[int]   # calls one break takes to repay at this size; None when unknowable
    input_total: int             # provider-reported input tokens of the call


def _int(v: Any) -> Optional[int]:
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def calls_to_repay(est_tokens: int, cache_tokens: int, write_rate: float = RATE_WRITE_5M) -> Optional[int]:
    """Calls a saving of est_tokens per call (read at 0.1) needs to repay ONE rewrite of a cached
    prefix of cache_tokens: ceil((w - 0.1) * C / (0.1 * D)). None when either is not positive."""
    if est_tokens <= 0 or cache_tokens <= 0:
        return None
    return int(math.ceil((write_rate - RATE_READ) * cache_tokens / (RATE_READ * est_tokens)))


def estimate(est_tokens: int, changed: bool, usage: Any) -> Optional[Estimate]:
    """Net saving of the proposed elision for ONE call, from provider-reported usage. None when
    the usage did not report `cache_read`: an unmeasured figure is stored as unknown."""
    if not isinstance(usage, Mapping):
        return None
    rd, fr = _int(usage.get("cache_read")), _int(usage.get("input_tokens"))
    w5, w1 = _int(usage.get("cache_create_5m")) or 0, _int(usage.get("cache_create_1h")) or 0
    if rd is None:
        return None
    klass, rate = (("read", RATE_READ) if rd > 0 else ("write1h", RATE_WRITE_1H) if w1 > 0
                   else ("write5m", RATE_WRITE_5M) if w5 > 0 else ("fresh", RATE_FRESH))
    wr = RATE_WRITE_1H if w1 > 0 else RATE_WRITE_5M
    gross = int(round(est_tokens * rate))
    brk = int(round((wr - RATE_READ) * rd)) if changed else 0      # a cold cache (rd == 0) has nothing to lose
    net = gross - brk
    return Estimate(klass, rate, wr, gross, brk, net, max(net, 0), max(-net, 0),
                    calls_to_repay(est_tokens, rd, wr) if rd > 0 else None, (fr or 0) + rd + w5 + w1)


def make_detail(a: Analysis, est: Optional[Estimate], mode: str) -> dict:
    """The row's `detail`: counts, sizes and 32-bit hashes only, under DETAIL_MAX_CHARS."""
    p = a.plan
    d = {"v": 1, "mode": mode, "n_tools": p.n_tools, "n_elig": p.n_eligible, "n_cand": p.n_candidates,
         "cand_tok": p.candidate_tokens, "tools_tok": p.tools_tokens, "n_el": p.n_elided,
         "el_tok": p.est_tokens, "min_calls": p.min_calls, "changed": a.changed, "breaks": a.breaks,
         "restores": a.restores, "regret": a.regret, "blocked": list(a.blocked),
         "ms": round(a.ms, 2), "top": [list(x) for x in p.top]}
    if est is not None:
        d.update(klass=est.klass, gross=est.gross, brk=est.brk, net=est.net, repay=est.repay_calls,
                 inp=est.input_total)
    return d


def record_kwargs(est: Estimate, *, live: bool, model: Optional[str], request_id: Optional[str],
                  session: str, detail: dict) -> dict:
    """Keyword arguments for `Metrics.record_layer_event`. `live=False` is the shadow shape: both
    columns 0, the hypothetical net in `detail`. `live=True` is the shape a wired `on` mode would
    write (net of the break; a net loss goes in `tokens_spent`); nothing calls it today."""
    kw = {"model": model, "token_class": "in_tok", "request_id": request_id, "session": session,
          "detail": detail, "basis": "net_cache_estimate" if live else BASIS}
    kw["tokens_avoided"], kw["tokens_spent"] = (est.avoided, est.spent) if live else (0, 0)
    return kw


def summarise_details(details: Iterable[Any]) -> dict:
    """Read shadow rows back: sums of the hypothetical figures. Nothing here is a saving."""
    out = {"rows": 0, "unreadable": 0, "gross": 0, "brk": 0, "net": 0, "net_loss_rows": 0,
           "changed_rows": 0, "regret_rows": 0, "el_tok": 0, "input_tokens": 0,
           "share_of_input_in_rows": None}
    for d in details:
        try:
            d = json.loads(d) if isinstance(d, (str, bytes)) else d
        except ValueError:
            d = None
        if not isinstance(d, dict) or d.get("v") != 1 or "net" not in d:
            out["unreadable"] += 1
            continue
        out["rows"] += 1
        for k in ("gross", "brk", "net", "el_tok"):
            out[k] += int(d.get(k) or 0)
        out["input_tokens"] += int(d.get("inp") or 0)
        out["net_loss_rows"] += 1 if (d.get("net") or 0) < 0 else 0
        out["changed_rows"] += 1 if d.get("changed") else 0
        out["regret_rows"] += 1 if (d.get("regret") or 0) > 0 else 0
    if out["input_tokens"] > 0:
        out["share_of_input_in_rows"] = round(out["net"] / out["input_tokens"], 6)
    return out


# ------------------------------------------------------------------------------ the seam shape


def _noop(_usage: Any) -> None:
    return None


def _count_request(a: Analysis, mode: str) -> None:
    c, p = COUNTERS.bump, a.plan
    c("requests")
    c("mode." + mode)
    if p.skip:
        c("skip." + p.skip)
        return
    for r in a.blocked:
        c("blocked." + r)
    for why, n in p.skipped.items():
        c("tool_skip." + why, n)
    c("plan.proposed" if p.n_elided else "plan.empty")
    if p.n_elided:
        c("params_proposed", p.n_elided)
        if a.changed:
            c("changed")
        if a.regret:
            c("regret_requests")


def _count_usage(a: Analysis, est: Estimate) -> None:
    """The sums a reader needs to size the opportunity: both sides of every ratio come from the
    same calls (provider-reported usage), so `elidable / input` is a real share, not a mix."""
    c, p = COUNTERS.bump, a.plan
    c("usage_calls")
    c("class." + est.klass)           # a write or fresh call is a cold cache: a change costs nothing then
    c("input_tokens_sum", est.input_total)
    c("tools_tokens_est_sum", p.tools_tokens)
    c("cand_tokens_est_sum", p.candidate_tokens)
    if a.blocked:
        c("elidable_blocked_tokens_est_sum", p.est_tokens)
        return
    c("elidable_tokens_est_sum", p.est_tokens)
    c("gross_sum", est.gross)
    c("break_sum", est.brk)
    c("net_sum", est.net)


def shadow(body: Any, headers: Any, *, req_headers: Any = None, session: str = "", model: str = "",
           record_event: Optional[Callable] = None, family: str = "anthropic",
           env: Optional[Mapping[str, str]] = None, min_calls: Optional[int] = None) -> tuple:
    """Same shape as `more_layers.apply_more`: returns `(body, headers, on_complete)`.

    It returns the caller's OWN `body` and `headers` objects in every case: this layer never edits
    a request, in `shadow` or in `on` (`on` is read as `shadow`, and counted). `req_headers` are
    the client's original headers: `_fwd_headers` strips every `x-cheaper-*` from `headers`, and
    the per-request kill switch lives there. Never raises."""
    try:
        if family != "anthropic" or not isinstance(body, dict):
            return body, headers, _noop
        mode = lk.layer_mode(LAYER, req_headers, env)
        if mode == "off":
            return body, headers, _noop
    except Exception:
        COUNTERS.bump("error")
        return body, headers, _noop
    try:
        with lk.timed() as t:
            a = analyze(body, min_calls=min_calls, env=env)
        a.ms = t.ms
        _count_request(a, mode)
    except Exception:
        COUNTERS.bump("error")
        return body, headers, _noop
    if a.plan.skip:
        return body, headers, _noop

    def on_complete(usage: Any) -> None:
        try:
            u = usage if isinstance(usage, Mapping) else {}
            if u.get("status") not in (None, 200) or u.get("usage_source") != "body":
                COUNTERS.bump("usage_unreported")
                return
            est = estimate(a.plan.est_tokens, a.changed, u)
            if est is None:
                COUNTERS.bump("usage_unreported")
                return
            _count_usage(a, est)
            if a.blocked or not a.plan.n_elided or record_event is None:
                return
            record_event(LAYER, **record_kwargs(
                est, live=False, model=model or None, request_id=u.get("request_id"),
                session=session, detail=make_detail(a, est, mode)))
            COUNTERS.bump("recorded")
        except Exception:
            COUNTERS.bump("record_error")

    return body, headers, on_complete
