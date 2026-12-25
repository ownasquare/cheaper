"""attribution: the one capture funnel behind per-feature evidence. NO handler edits (board rule 1).

WHAT IT RECORDS
---------------
ONE compact, content-free `call_attr` row per proxied model call: arrival time, time to response headers, to
first body byte and to the last byte, the harness (a rule id, never the user agent), a salted chat hash,
requested and served model, the reasoning level the client asked for, provider-reported tokens, and a packed
string of what every non-off feature did on that call (applied, would apply, nothing to do, stood down and why,
error, silent) with its estimate, its overhead and whether a ledger row was booked. See attribution_codec.py.

HOW (design: docs/attribution/2026-12-21-feature-evidence.md sections 4 and 6)
-----------------------------------------------------------------------------
* `AttributionMiddleware` (pure ASGI, never reads the request body) mints a `CallCtx`, times the response and
  binds the ctx to a ContextVar. The ctx is ONE mutable object, so a callback running in a copied context
  sees the same object.
* A few hooks inside generic code (`more_layers.apply_more` wrapper and sink, `Metrics.record`,
  `Metrics.record_layer_event`) each call `note_*`. Every hook is wrapped and fail-open: a fault increments a
  counter and never reaches the proxied response or the financial ledger's transaction.
* Late callbacks (a booking after the stream ended, or after the client left) resolve their call by the
  ctx captured at construction, then by the provider request id, and only then by the ContextVar. A ContextVar
  read in a finalised generator can belong to ANOTHER request, so such a ctx is refused when it already holds a
  different request id, or already recorded a decision.
* `CHEAPER_ATTRIBUTION=off|0|false` turns every hook into an immediate return (default on: the data is local
  and content-free; decision D1 of the design is the owner's).

NEVER STORED: user agent, raw session id, prompt or response text, any header value except the sanitised arm
label, tool or parameter names, the router reason, any hash of content.
"""
from __future__ import annotations

import collections
import contextvars
import hashlib
import hmac
import os
import re
import secrets
import threading
import time
import uuid

import attribution_codec as codec
import attribution_writer as writer_mod
from attribution_writer import STATS

try:                                    # a data-driven rule table; a missing module only means "unknown"
    import attribution_harness as _harness
except Exception:                       # noqa: BLE001
    _harness = None

PATHS = {"/v1/messages": "anthropic", "/v1/chat/completions": "openai"}
_EFFORT_LEVELS = frozenset(("none", "minimal", "low", "medium", "high", "xhigh", "max", "adaptive"))
_ARM_BAD = re.compile(r"[^a-z0-9_.-]")
_RID_HEADERS = ("anthropic-request-id", "request-id", "x-request-id")
_RID_MAX, _RID_TTL = 2000, 120.0

_CTX = contextvars.ContextVar("cheaper_attribution_ctx", default=None)
_CLIENT = contextvars.ContextVar("cheaper_attribution_client", default=None)   # who asked for a switch change
_STATE = {"metrics": None, "writer": None, "code_sha": None, "salt": None}
_RID_MAP = collections.OrderedDict()            # provider request id -> (CallCtx, expires)
_LOCK = threading.Lock()


def enabled() -> bool:
    return os.environ.get("CHEAPER_ATTRIBUTION", "").strip().lower() not in ("off", "0", "false", "no")


class CallCtx:
    """The mutable record of one call. Shared by reference; every field is a closed type (enum, int, short id)."""

    __slots__ = ("gw_req", "ts", "tzo", "t0", "api", "status", "stream", "t_headers_ms", "t_first_ms", "t_total_ms",
                 "t_layers_ms", "fallback", "harness", "harness_src", "chat", "chat_src", "model_req", "model_srv",
                 "stage_model", "usage_source", "in_tok", "out_tok", "cache_read", "cache_c5", "cache_c1",
                 "effort", "effort_raw", "effort_src", "effort_applied", "arm", "request_id", "modes", "events", "booked",
                 "errors", "end_ts", "decided", "staged")

    def __init__(self, api: str):
        self.gw_req = uuid.uuid4().hex[:16]
        self.ts = time.time()
        self.t0 = time.perf_counter()
        self.tzo = None
        self.api = api
        self.status = None
        self.stream = False
        self.t_headers_ms = self.t_first_ms = self.t_total_ms = self.t_layers_ms = None
        self.fallback = False
        self.harness, self.harness_src = "unknown", "unknown"
        self.chat = self.chat_src = None
        self.model_req = self.model_srv = self.stage_model = self.usage_source = None
        self.in_tok = self.out_tok = self.cache_read = self.cache_c5 = self.cache_c1 = None
        self.effort = self.effort_raw = self.effort_src = self.effort_applied = self.arm = self.request_id = None
        self.modes, self.events, self.booked, self.errors = {}, {}, {}, set()
        self.end_ts = None
        self.decided = False
        self.staged = False


# ------------------------------------------------------------------------------------------ plumbing
def set_client(label) -> None:
    """The caller of a switch change (an enum-clamped x-cheaper-client), read by the transition listener."""
    _CLIENT.set(label if label in ("dashboard", "desktop", "web_admin", "cli") else None)


def _on_feature_change(feature_id, state, prev, source) -> None:
    note_transition(feature_id, state or "env", prev=prev, source=source, client=_CLIENT.get())


def _install_listener() -> None:
    try:
        import features
        features.add_listener(_on_feature_change)
    except Exception:                                      # noqa: BLE001 - evidence never blocks a switch
        STATS["listener_unavailable"] += 1


def bind(metrics, code_sha=None) -> None:
    """Called by `Metrics` once its tables exist. The last bound store wins (tests build several)."""
    _install_listener()
    with _LOCK:
        _STATE["metrics"] = metrics
        if code_sha:
            _STATE["code_sha"] = str(code_sha)[:8]
        w = writer_mod.AttrWriter(metrics._conn, code_sha=_STATE["code_sha"])
        old, _STATE["writer"], _STATE["salt"] = _STATE["writer"], w, None
    if old is not None:
        try:
            old.flush(force=True)
        except Exception:                                  # noqa: BLE001
            pass


def set_code_sha(sha) -> None:
    _STATE["code_sha"] = str(sha)[:8] if sha else None
    w = _STATE["writer"]
    if w is not None:
        w.code_sha = _STATE["code_sha"]


def get_writer():
    return _STATE["writer"]


def bound_metrics():
    """The ledger the funnel is bound to (the read routes use it); None before the first Metrics exists."""
    return _STATE["metrics"]


def shutdown() -> None:
    w = _STATE["writer"]
    if w is not None:
        try:
            w.flush(force=True)
        except Exception:                                  # noqa: BLE001
            pass


def current():
    """The ctx bound to this context, or None."""
    return _CTX.get()


def _salt():
    s = _STATE["salt"]
    if s is not None:
        return s
    m = _STATE["metrics"]
    if m is None:
        return None
    path = os.environ.get("CHEAPER_ATTR_SALT_FILE") or os.path.join(os.path.dirname(m.db_path), "attr.salt")
    try:
        with open(path, "rb") as f:
            s = f.read()
        if len(s) < 16:
            raise OSError("short salt")
    except OSError:
        s = secrets.token_bytes(16)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(s)
        except OSError:
            STATS["salt_unwritable"] += 1
            s = None
    _STATE["salt"] = s
    return s


def chat_hash(raw_session_id):
    """12 hex of HMAC-SHA256(salt, raw id). Stable per machine, never a pointer to a transcript."""
    salt = _salt()
    if not salt or not raw_session_id:
        return None
    return hmac.new(salt, str(raw_session_id).encode("utf-8", "replace"), hashlib.sha256).hexdigest()[:12]


def session_key(headers, env=None) -> str:
    """The id that session-keyed layers use. Never raises.

    A client's own `x-session-id` is returned unchanged. Otherwise, only with CHEAPER_CLAUDE_SESSION_KEY on
    (default off), a salted hash of Claude Code's session and agent ids. The agent id is in it because whether
    a sub-agent reuses its parent's session id is unverified. It is for layer state only: the ledger and the
    metrics database keep the raw `x-session-id`.
    """
    try:
        own = headers.get("x-session-id") or ""
        if own:
            return own
        if (os.environ if env is None else env).get("CHEAPER_CLAUDE_SESSION_KEY", "").strip().lower() \
                not in ("1", "true", "yes", "on"):
            return ""
        raw = headers.get("x-claude-code-session-id") or ""
        if not raw:
            return ""
        digest = chat_hash(raw + "\0" + (headers.get("x-claude-code-agent-id") or ""))
        return "cc:" + digest if digest else ""
    except Exception:                                      # noqa: BLE001
        return ""


def _guard(fn):
    """A hook never raises: a fault is counted and the proxied call carries on."""
    def wrapper(*a, **kw):
        if not enabled():
            return None
        try:
            return fn(*a, **kw)
        except Exception:                                  # noqa: BLE001
            STATS["capture_errors"] += 1
            return None
    wrapper.__name__ = fn.__name__
    wrapper.__doc__ = fn.__doc__
    return wrapper


def _register_rid(ctx, rid) -> None:
    if not rid:
        return
    now = time.time()
    with _LOCK:
        _RID_MAP[rid] = (ctx, now + _RID_TTL)
        while len(_RID_MAP) > _RID_MAX:
            _RID_MAP.popitem(last=False)


def _lookup_rid(rid):
    if not rid:
        return None
    with _LOCK:
        hit = _RID_MAP.get(rid)
    if hit and hit[1] >= time.time():
        return hit[0]
    return None


def resolve(request_id=None, explicit=None):
    """Which call does a late callback belong to? explicit ctx, then request id, then (guarded) the ContextVar."""
    if explicit is not None:
        return explicit
    ctx = _lookup_rid(request_id)
    if ctx is not None:
        return ctx
    ctx = _CTX.get()
    if ctx is None:
        return None
    if request_id and ctx.request_id and ctx.request_id != request_id:
        STATS["ctx_refused"] += 1
        return None
    return ctx


# ------------------------------------------------------------------------------------------ the stage hooks
def _effort_of(body):
    """(level, source) of the reasoning effort the client asked for, from the body's own fields. Closed sets only."""
    if not isinstance(body, dict):
        return None, "none"
    oc = body.get("output_config")
    cands = (
        ("reasoning_effort", body.get("reasoning_effort")),
        ("reasoning.effort", (body.get("reasoning") or {}).get("effort") if isinstance(body.get("reasoning"), dict) else None),
        ("output_config.effort", oc.get("effort") if isinstance(oc, dict) else None),
    )
    for src, v in cands:
        if isinstance(v, str) and v.strip():
            lv = v.strip().lower()
            return (lv if lv in _EFFORT_LEVELS else "other"), src
    th = body.get("thinking")
    if isinstance(th, dict):
        kind = th.get("type")
        if kind == "adaptive":
            return "adaptive", "thinking.adaptive"
        if isinstance(th.get("budget_tokens"), int) and not isinstance(th.get("budget_tokens"), bool):
            return "other", "thinking.budget"
    return None, "none"


@_guard
def stage_begin(body, model):
    ctx = _CTX.get()
    if ctx is None:
        return None
    ctx.staged = True
    ctx.stage_model = str(model)[:80] if model else None
    ctx.model_srv = ctx.stage_model
    ctx.effort_raw, ctx.effort_src = _effort_of(body)
    return (ctx, time.perf_counter())


@_guard
def stage_end(token) -> None:
    if token:
        ctx, t0 = token
        ctx.t_layers_ms = int(round((time.perf_counter() - t0) * 1000.0))


@_guard
def note_modes(modes) -> None:
    """modes: {layer id: 'on'|'shadow'|'off'}. Off layers are not written."""
    ctx = _CTX.get()
    if ctx is None or not isinstance(modes, dict):
        return
    for fid, m in modes.items():
        if m in ("on", "shadow") and isinstance(fid, str):
            ctx.modes[fid] = "o" if m == "on" else "s"


@_guard
def note_event(ev, ctx=None) -> None:
    """One LayerEvent from the sink. `ctx` is the one captured when the sink was built."""
    ctx = ctx or _CTX.get()
    if ctx is None:
        return
    est = getattr(ev, "est_tokens_avoided", None) if getattr(ev, "est_basis", None) else None
    ctx.events.setdefault(ev.layer, []).append(
        {"action": ev.action, "applied": bool(ev.applied), "est": est, "ov": getattr(ev, "overhead_ms", None)})
    if ev.layer not in ctx.modes and getattr(ev, "mode", None) in ("on", "shadow"):
        ctx.modes[ev.layer] = "o" if ev.mode == "on" else "s"


@_guard
def note_skip(names, reason, ctx=None) -> None:
    """A stage-level stand-down for layers that are on or shadow on this call (e.g. `trim_active`). Closed tokens only."""
    ctx = ctx or _CTX.get()
    why = codec.clean_reason(reason)
    if ctx is None or not why:
        return
    for n in names:
        if n in ctx.modes:
            ctx.events.setdefault(n, []).append({"action": "skip:" + why, "applied": False, "est": None, "ov": None})


@_guard
def note_error(name, ctx=None) -> None:
    ctx = ctx or _CTX.get()
    if ctx is not None and isinstance(name, str):
        ctx.errors.add(name)


@_guard
def sink_ctx():
    """The ctx a sink should capture at construction (called inside the request)."""
    return _CTX.get()


# ------------------------------------------------------------------------------------------ the ledger hooks
_RANK = {"$": 0, "-": 1, "=": 2}


def book_columns(layer, request_id):
    """(mode, gw_req) for the three new `layer_events` columns. Never raises, never blocks the INSERT."""
    if not enabled():
        return None, None
    try:
        ctx = resolve(request_id)
        if ctx is None:
            return None, None
        m = ctx.modes.get(layer)
        return ({"o": "on", "s": "shadow"}.get(m), ctx.gw_req)
    except Exception:                                       # noqa: BLE001
        STATS["capture_errors"] += 1
        return None, None


@_guard
def note_booked(layer, avoided, spent, request_id) -> None:
    ctx = resolve(request_id)
    if ctx is None:
        STATS["booked_unmatched"] += 1
        return
    flag = "$" if avoided and avoided > 0 else ("-" if spent and spent > 0 else "=")
    cur = ctx.booked.get(layer)
    if cur is None or _RANK[flag] < _RANK[cur]:
        ctx.booked[layer] = flag
    if layer not in ctx.modes:
        STATS["unmodeled_booked"] += 1                      # a layer outside the stage (trim, success_bias)


_ASSIGN = ("in_tokens", "out_tokens", "cache_read", "cache_create_5m", "cache_create_1h")


@_guard
def note_decision(*, model, original_model, in_tokens, out_tokens, cache_read, cache_create_5m,
                  cache_create_1h, status, usage_source, request_id, effort=None) -> None:
    ctx = resolve(request_id)
    if ctx is None:
        STATS["decision_unmatched"] += 1
        return
    if ctx.decided:
        STATS["ctx_refused"] += 1
        return
    ctx.decided = True
    ctx.model_req = str(original_model)[:80] if original_model else None
    served = str(model)[:80] if model else None
    ctx.model_srv = served
    if ctx.stage_model and served and served != ctx.stage_model:
        ctx.fallback = True        # served by something other than the stage's model: its layers describe a body never sent
    ctx.in_tok, ctx.out_tok = in_tokens, out_tokens
    ctx.cache_read, ctx.cache_c5, ctx.cache_c1 = cache_read, cache_create_5m, cache_create_1h
    ctx.usage_source = (usage_source or "")[:8] or None
    ctx.effort = effort if effort in ("none", "low", "medium", "high") else None   # the vocabulary Reports uses
    if request_id and not ctx.request_id:
        ctx.request_id = str(request_id)[:120]
        _register_rid(ctx, ctx.request_id)


# ------------------------------------------------------------------------------------------ the middleware
def _sanitise_arm(v):
    s = _ARM_BAD.sub("", (v or "").strip().lower())[:24]
    return s or None


def _hdr(scope):
    out = {}
    for k, v in scope.get("headers") or ():
        try:
            out[k.decode("latin-1").lower()] = v.decode("latin-1")
        except Exception:                                   # noqa: BLE001
            continue
    return out


class AttributionMiddleware:
    """Pure ASGI. Acts only on POST /v1/messages and POST /v1/chat/completions; everything else passes through."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (scope.get("type") != "http" or scope.get("method") != "POST" or scope.get("path") not in PATHS
                or not enabled()):
            return await self.app(scope, receive, send)
        ctx, token = None, None
        try:
            hdr = _hdr(scope)
            w = _STATE["writer"]
            if hdr.get("x-router-bypass", "").lower() in ("1", "true", "yes"):
                if w is not None:
                    w.count("bypass")
            else:       # the app is never run inside this `try`: a fault of its own would run it twice
                ctx = CallCtx(PATHS[scope["path"]])
                _begin(ctx, hdr)
                token = _CTX.set(ctx)
        except Exception:                                   # noqa: BLE001
            STATS["capture_errors"] += 1
            ctx = None
        if ctx is None:
            return await self.app(scope, receive, send)

        async def wrapped_send(message):
            try:
                _on_send(ctx, message)
            except Exception:                               # noqa: BLE001
                STATS["capture_errors"] += 1
            await send(message)

        try:
            await self.app(scope, receive, wrapped_send)
        except BaseException:
            if ctx.status is None:
                ctx.status = 500
            raise
        finally:
            if token is not None:
                try:
                    _CTX.reset(token)
                except ValueError:                          # reset from another context: harmless
                    pass
            try:
                _finish(ctx)
            except Exception:                               # noqa: BLE001 - never reaches the proxied response
                STATS["capture_errors"] += 1


def _begin(ctx, hdr) -> None:
    from_src = hdr.get("x-cheaper-source")
    if _harness is not None:
        ctx.harness, ctx.harness_src = _harness.classify_harness(hdr.get("user-agent", ""), from_src)
    sid, src = hdr.get("x-session-id"), "x_session_id"
    if not sid:
        sid, src = hdr.get("x-claude-code-session-id"), "x_claude_code_session_id"
    ctx.chat, ctx.chat_src = (chat_hash(sid), src) if sid else (None, "none")
    ctx.arm = _sanitise_arm(hdr.get("x-cheaper-arm"))
    try:
        import periods
        ctx.tzo = periods.local_offset_minutes(ctx.ts * 1000.0)
    except Exception:                                       # noqa: BLE001
        ctx.tzo = None


def _on_send(ctx, message) -> None:
    kind = message.get("type")
    ms = lambda: int(round((time.perf_counter() - ctx.t0) * 1000.0))     # noqa: E731
    if kind == "http.response.start":
        ctx.t_headers_ms = ms()
        ctx.status = message.get("status")
        for k, v in message.get("headers") or ():
            name = k.decode("latin-1").lower()
            if name == "content-type":
                ctx.stream = v.decode("latin-1").lower().startswith("text/event-stream")
            elif name in _RID_HEADERS and not ctx.request_id:
                ctx.request_id = v.decode("latin-1")[:120] or None
            elif name == "x-router-effort":
                lv = v.decode("latin-1").strip().lower()
                ctx.effort_applied = lv if lv in _EFFORT_LEVELS else "other"
        _register_rid(ctx, ctx.request_id)
    elif kind == "http.response.body":
        if message.get("body") and ctx.t_first_ms is None:
            ctx.t_first_ms = ms()
        if not message.get("more_body"):
            ctx.t_total_ms = ms()


def _finish(ctx) -> None:
    ctx.end_ts = time.time()
    w = _STATE["writer"]
    if w is not None:
        w.submit(ctx)


# ------------------------------------------------------------------------------------------ transitions
@_guard
def note_transition(feature, state, prev=None, source="api", client=None) -> None:
    """A user's switch change (the PUT route). Written at once: it is rare and small."""
    m = _STATE["metrics"]
    if m is None:
        return
    from contextlib import closing
    cl = client if client in ("dashboard", "desktop", "web_admin", "cli") else None
    src = source if source in ("ui", "api", "file", "env_boot", "observed", "kill_switch", "learner", "code",
                               "profile") else "api"
    now = time.time()
    try:
        import periods
        tzo = periods.local_offset_minutes(now * 1000.0)
    except Exception:                                       # noqa: BLE001
        tzo = None
    with closing(m._conn()) as c:
        c.execute("INSERT INTO feature_state_log (ts,tzo,feature,state,prev,source,client,code_sha) "
                  "VALUES (?,?,?,?,?,?,?,?)",
                  (now, tzo, str(feature)[:40], str(state)[:12], (str(prev)[:12] if prev else None), src, cl,
                   _STATE["code_sha"]))
        c.commit()
