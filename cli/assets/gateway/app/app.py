"""Cheaper — an Anthropic-compatible model-routing gateway with built-in monitoring.

Point your client's ANTHROPIC_BASE_URL at this service. Every /v1/messages request
is inspected, routed to the cheapest capable tier (escalating on hard categories),
forwarded to the real Anthropic API, and recorded so you can SEE routing working.

Run:
    uvicorn app.app:app --host 0.0.0.0 --port 8787
Then:
    export ANTHROPIC_BASE_URL=http://localhost:8787
Monitor:
    open http://localhost:8787/dashboard   (or GET /metrics for JSON)
"""

from __future__ import annotations

import asyncio
import contextvars
import hashlib
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import unquote_plus

import httpx
from fastapi import Depends, FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

import admin_cors
import auth
import brand
import conversation_plan
import export_fmt
import features
import fingerprints_deepseek
import fingerprints_gemini
import fingerprints_grok
import fingerprints_kimi
import fingerprints_meta
import fingerprints_qwen
import constrained_decode
import layer_kit
import layers
import learning_store
import meta_gateway
import more_layers
import quota_scheduler
import pricing
import provider_prices
import report_runner
import reporting
import request_scope
import resources_api
import room
import scorecard_api
import store
import success_bias
import analytics
import attribution
import attribution_api
from auth import require_token
from model_discovery import extract_available_ids, select_model_map
from router import (Decision, RouterConfig, decide, decide_meta, decide_qwen, meta_fallback_route,
                    requested_tier, routable_text)
from metrics import Metrics, normalize_effort


# ---- ingest sanitization ---------------------------------------------------
# `x-cheaper-source` and the model ids are raw, client-controlled strings that reach
# storage, the Logs view, and the report payload. A newline in `source` is a JSONL
# line-injection primitive once the per-call event log lands; a control char can
# corrupt a log line or a terminal. Strip control chars, restrict to a safe charset,
# and cap the length at ingest — never let a client header shape a stored line.
_CTRL_RE = re.compile(r"[\x00-\x1f\x7f]")
_SOURCE_RE = re.compile(r"[^A-Za-z0-9._:/()+ -]")


def _sanitize_source(s) -> str:
    return _SOURCE_RE.sub("", _CTRL_RE.sub("", str(s or "")))[:64]


def _sanitize_model(m) -> str:
    return _CTRL_RE.sub("", str(m or ""))[:128]


def _harden_perms() -> None:
    """~/.cheaper holds a complete record of the user's AI usage. It was created 0755
    with world-readable 0644 files, so any other local user or process could read it.
    Tighten the dir to 0700 and the sensitive files to 0600. Best-effort, idempotent."""
    base = Path(os.path.expanduser("~")) / ".cheaper"
    try:
        if base.is_dir():
            os.chmod(base, 0o700)
        for name in ("metrics.db", "lifetime.json", "peek.json", "dash.token", "attr.salt"):
            p = base / name
            if p.exists():
                os.chmod(p, 0o600)
    except Exception:
        pass


def _extract_effort(body: dict) -> str:
    """The reasoning effort the caller REQUESTED (measure-only — never modified).
    Handles OpenAI reasoning_effort / reasoning.effort and Anthropic extended thinking."""
    if not isinstance(body, dict):
        return "none"
    re = body.get("reasoning_effort")
    if re:
        return normalize_effort(re)
    r = body.get("reasoning")
    if isinstance(r, dict) and r.get("effort"):
        return normalize_effort(r.get("effort"))
    th = body.get("thinking")
    if isinstance(th, dict) and (th.get("type") == "enabled" or th.get("budget_tokens")):
        bt = th.get("budget_tokens") or 0
        return "high" if bt >= 8000 else "medium" if bt >= 2000 else "low"
    return "none"

UPSTREAM = os.environ.get("ANTHROPIC_UPSTREAM_URL", "https://api.anthropic.com").rstrip("/")


def _env_model_map(family: str, names: dict[str, str]) -> tuple[dict[str, str], set[str]]:
    defaults = dict(pricing.ROUTE_TARGETS.get(family) or {})
    pinned: set[str] = set()
    for tier, name in names.items():
        if os.environ.get(name):
            defaults[tier] = os.environ[name]
            pinned.add(tier)
    return defaults, pinned


def _config_from_env() -> RouterConfig:
    cfg = RouterConfig()
    cfg.models, _ = _env_model_map("anthropic", {
        "haiku": "ROUTER_MODEL_HAIKU",
        "sonnet": "ROUTER_MODEL_SONNET",
        "opus": "ROUTER_MODEL_OPUS",
    })
    cfg.allow_upgrade_above_requested = os.environ.get(
        "ROUTER_ALLOW_UPGRADE", "false").lower() in ("1", "true", "yes")
    # UNVALIDATED ON PURPOSE, AND SAFE ONLY BECAUSE decide() CLAMPS IT.
    # An unknown tier name used to reach router._rank(), which raises ValueError on
    # anything not in TIERS -- so a single typo in ROUTER_MIN_TIER turned every request
    # into a 500 from inside the routing core, with a traceback pointing at TIERS.index
    # rather than at the operator's environment. `decide()` now clamps an unrecognised
    # value to the cheap default, which is the survivable reading and the one
    # cli/src/peek/classify.js already took (so `peek` was estimating a working router
    # while the gateway returned errors -- a divergence
    # cli/scripts/check-policy-parity.js now drives a config for).
    # Do NOT "fix" this by raising here: that reinstates the crash one layer up.
    cfg.min_tier = os.environ.get("ROUTER_MIN_TIER", cfg.min_tier)
    try:
        cfg.long_request_chars = int(os.environ.get("ROUTER_LONG_CHARS", cfg.long_request_chars))
    except ValueError:
        pass
    return cfg


CFG = _config_from_env()
# Infrastructure token-saving layers (docs/infra-savings). Read once at import; OFF unless
# CHEAPER_LAYER_TRIM is set. Nothing about routing is read from or written to this.
LAYER_TRIM_CFG = layers.trim_config_from_env()
ANTHROPIC_PINNED = {
    tier for tier, name in {
        "haiku": "ROUTER_MODEL_HAIKU",
        "sonnet": "ROUTER_MODEL_SONNET",
        "opus": "ROUTER_MODEL_OPUS",
    }.items() if os.environ.get(name)
}
MODE = os.environ.get("ROUTER_MODE", "heuristic").lower()  # heuristic | triage
METRICS = Metrics()

# --- Live push: one asyncio.Event per connected /ws client, set on each routed
#     request so the dashboard updates in real time (5s heartbeat as a fallback).
_ws_events: set[asyncio.Event] = set()


def _notify_metrics() -> None:
    for ev in list(_ws_events):
        ev.set()


_PEEK_JSON = Path(os.path.expanduser("~")) / ".cheaper" / "peek.json"
_DASH_PATH = Path(__file__).resolve().parent / "dashboard.html"
_CHART_LIB_PATH = Path(__file__).resolve().parent / "chart_primitives.js"


def _chart_lib() -> str:
    """The shared chart vocabulary, inlined into both HTML surfaces at request time.

    ONE source of truth without a build step. dashboard.html and report.html are each a
    single self-contained file the gateway serves over loopback, and they had grown four
    independent hand-rolled chart implementations between them -- along with four
    independent copies of the rule about never drawing an unmeasured figure as a measured
    one, which is precisely how one of them came to ignore it.

    Substitution rather than a <script src>: a second request would be a second thing that
    can fail, would not survive a page saved to disk, and would break the print/PDF path.
    This is the same mechanism /report already uses for __REPORT_DATA__.

    Read per request, not cached at import, so editing the file during development shows up
    on reload -- these pages are already re-read from disk on every request for the same
    reason. A missing file degrades to an empty string: the panels that use the primitives
    render their own empty states, which is strictly better than a 500 on the whole page.
    """
    try:
        return _CHART_LIB_PATH.read_text(encoding="utf-8")
    except Exception:
        return ""


# Every HTML page the gateway serves carries this. A policy naming ONLY img-src restricts nothing
# else (inline script, inline style and the websocket are untouched), and it is defence in depth for
# the brand marks: they are drawn from inlined data, so no page ever needs a remote image, and a
# sanitiser bug could not make one fetch a remote file into the desktop window.
# frame-ancestors: a local request needs no token, and a framed navigation sends no Origin, so without this any web
# page could embed a working dashboard and have the user click its switches.
_PAGE_HEADERS = {"Content-Security-Policy": "img-src 'self' data:; frame-ancestors 'none'",
                 "X-Frame-Options": "DENY"}


def _render_page(html: str, report_data: str | None = None) -> str:
    """Fill every placeholder an HTML page can carry, in ONE place.

    __CHART_LIB__ (the shared chart primitives), __BRAND_LIB__ (the brand runtime) and
    __BRAND_DATA__ (the registry, escaped so it cannot close its <script>) are filled first and
    the report payload LAST, so a payload string that happens to contain a placeholder name is
    never expanded. The standalone /api/v1/report.html used to fill only __REPORT_DATA__ and so
    shipped a literal __CHART_LIB__; all three page routes go through here now.
    """
    out = (html.replace("__CHART_LIB__", _chart_lib())
               .replace("__BRAND_LIB__", brand.core_js())
               .replace("__BRAND_DATA__", brand.data_json()))
    if report_data is not None:
        out = out.replace("__REPORT_DATA__", report_data)
    return out


def _wants_brand(qp) -> bool:
    """`include=brand` (a comma list; unknown tokens are ignored on purpose)."""
    return "brand" in [t.strip().lower() for t in str(qp.get("include") or "").split(",")]

# OpenAI-compatible front-end (OpenAI, xAI, Mistral, or DeepSeek). Defaults come from
# the active runtime catalog and are intersected with the provider's account model list
# at request time. Explicit OPENAI_MODEL_* values remain pins and are never replaced by
# discovery.
OPENAI_UPSTREAM = os.environ.get("OPENAI_UPSTREAM_URL", "https://api.openai.com").rstrip("/")


def _compatible_family() -> str:
    explicit = os.environ.get("OPENAI_COMPAT_FAMILY", "").strip().lower()
    if explicit:
        if explicit not in ("openai", "xai", "mistral", "deepseek", "moonshot", "qwen", "google"):
            raise ValueError(
                "OPENAI_COMPAT_FAMILY must be openai, xai, mistral, deepseek, moonshot, "
                "qwen, or google")
        return explicit
    if "api.x.ai" in OPENAI_UPSTREAM:
        return "xai"
    if "api.mistral.ai" in OPENAI_UPSTREAM:
        return "mistral"
    if "api.deepseek.com" in OPENAI_UPSTREAM:
        return "deepseek"
    # Moonshot's two regional origins (keys are region-locked, so the operator sets the one
    # that matches their account; the gateway never guesses between them).
    if "api.moonshot.ai" in OPENAI_UPSTREAM or "api.moonshot.cn" in OPENAI_UPSTREAM:
        return "moonshot"
    return "openai"


OPENAI_COMPAT_FAMILY = _compatible_family()
# MOONSHOT (Kimi) IS A SEPARATE, NON-TIERED ROUTE, NOT A ROUTE-TARGET FAMILY. It has no
# haiku-class model, so no three-slot map exists for it and none may be invented
# (docs/model-catalog/2026-12-20-kimi-upstream-design.md, option C). `decide_kimi` picks
# between its two models itself and `decide` is never called on this route, which is what
# keeps the empty map below from ever being indexed.
# Opt-in: let the gateway SET a reasoning effort on xai requests whose caller wrote none.
# Default OFF because the only evidence for lowering effort is one benchmark that reports
# token spend for low and high but not medium -- see fingerprints_grok.advise_effort.
GROK_EFFORT_ROUTING = os.environ.get(
    "ROUTER_GROK_EFFORT_ROUTING", "false").lower() in ("1", "true", "yes")
OPENAI_MODELS, OPENAI_PINNED = _env_model_map(OPENAI_COMPAT_FAMILY, {
    "haiku": "OPENAI_MODEL_CHEAP",
    "sonnet": "OPENAI_MODEL_MID",
    "opus": "OPENAI_MODEL_TOP",
})


def _refuse_moonshot_pins(moonshot_route: bool, pinned: set) -> None:
    """A tier pin names a slot, and Moonshot has no tiered slots to pin. Refusing at startup
    is louder and safer than accepting a pin that nothing would ever read."""
    if moonshot_route and pinned:
        raise ValueError(
            "OPENAI_MODEL_CHEAP / OPENAI_MODEL_MID / OPENAI_MODEL_TOP do not apply to the "
            "moonshot route (no tiered route targets); unset them")


_refuse_moonshot_pins(OPENAI_COMPAT_FAMILY == fingerprints_kimi.FAMILY, OPENAI_PINNED)

def _serve_cap(models: dict[str, str]) -> dict[str, str]:
    """The map this route actually serves. On a DeepSeek route every UNPINNED tier that would
    resolve to V4 Pro resolves to Flash instead: Pro is weaker than Flash at agentic coding
    (see fingerprints_deepseek), so escalating a hard request to it is a downgrade that costs
    more. An operator's explicit OPENAI_MODEL_* pin is honoured, Pro or not."""
    if OPENAI_COMPAT_FAMILY != "deepseek":
        return models
    return fingerprints_deepseek.cap_model_map(models, OPENAI_PINNED)




# QWEN IS SELECTED ONLY BY OPENAI_COMPAT_FAMILY=qwen, NEVER INFERRED FROM THE UPSTREAM URL.
# Qwen is served by many hosts (and by Alibaba's own endpoints in more than one region), so a
# URL pattern would route unrelated traffic; the operator names the family. `decide_qwen`
# chooses its own models, so a tier pin names a slot that nothing reads: refuse it loudly.
def _refuse_qwen_pins(qwen_route: bool, pinned: set) -> None:
    if qwen_route and pinned:
        raise ValueError(
            "OPENAI_MODEL_CHEAP / OPENAI_MODEL_MID / OPENAI_MODEL_TOP do not apply to the "
            "qwen route (decide_qwen chooses its own models); unset them, and rename a model "
            "for your host with ROUTER_QWEN_MODEL_MAP")


def _qwen_model_map_from_env(environ) -> tuple[dict, list]:
    """ROUTER_QWEN_MODEL_MAP: a JSON object {routing id: the id THIS upstream spells it as}.

    Qwen hosts name the same weights differently (a `qwen/` prefix, a dated suffix), and
    `decide_qwen` emits the ids in `fingerprints_qwen.MODELS`. Without this map those ids go
    upstream as written. A malformed value is IGNORED with a warning, never fatal: a typo
    here must not stop the gateway, and an unmapped id is the behaviour the operator had
    without setting it. Keys that are not a known Qwen id are dropped, so the map can only
    rename what the router can emit.
    """
    raw = (environ.get("ROUTER_QWEN_MODEL_MAP") or "").strip()
    if not raw:
        return {}, []
    try:
        parsed = json.loads(raw)
    except ValueError:
        return {}, ["ROUTER_QWEN_MODEL_MAP is not valid JSON: ignored"]
    if not isinstance(parsed, dict):
        return {}, ["ROUTER_QWEN_MODEL_MAP must be a JSON object: ignored"]
    out, warnings = {}, []
    for key, val in parsed.items():
        if key in fingerprints_qwen.MODELS and isinstance(val, str) and val.strip():
            out[key] = _sanitize_model(val.strip())
        else:
            warnings.append(f"ROUTER_QWEN_MODEL_MAP entry {key!r} ignored")
    return out, warnings


_refuse_qwen_pins(OPENAI_COMPAT_FAMILY == fingerprints_qwen.VENDOR, OPENAI_PINNED)
QWEN_MODEL_MAP, _QWEN_MAP_WARNINGS = _qwen_model_map_from_env(os.environ)
for _w in _QWEN_MAP_WARNINGS:
    logging.getLogger("cheaper.qwen").warning(_w)


# GEMINI IS SELECTED ONLY BY OPENAI_COMPAT_FAMILY=google, NEVER INFERRED FROM THE UPSTREAM URL
# (Gemini is reachable through more than one host and credential). `decide_gemini` chooses its
# own models, so a tier pin names a slot nothing reads: refuse it loudly. `router.decide()` must
# NEVER see a Gemini request: it would serve a Gemini 4 caller an older model.
def _refuse_gemini_pins(gemini_route: bool, pinned: set) -> None:
    if gemini_route and pinned:
        raise ValueError(
            "OPENAI_MODEL_CHEAP / OPENAI_MODEL_MID / OPENAI_MODEL_TOP do not apply to the "
            "google route (decide_gemini chooses its own models); unset them, and rename a "
            "model for your host with ROUTER_GEMINI_MODEL_MAP")


def _gemini_model_map_from_env(environ) -> tuple[dict, list]:
    """ROUTER_GEMINI_MODEL_MAP: a JSON object {routing id: the id THIS upstream spells it as}.

    Same contract as ROUTER_QWEN_MODEL_MAP: a malformed value is ignored with a warning, never
    fatal; keys the router cannot emit are dropped; values are sanitised."""
    raw = (environ.get("ROUTER_GEMINI_MODEL_MAP") or "").strip()
    if not raw:
        return {}, []
    try:
        parsed = json.loads(raw)
    except ValueError:
        return {}, ["ROUTER_GEMINI_MODEL_MAP is not valid JSON: ignored"]
    if not isinstance(parsed, dict):
        return {}, ["ROUTER_GEMINI_MODEL_MAP must be a JSON object: ignored"]
    emit = set(fingerprints_gemini.MODELS) | {fingerprints_gemini.ORCHESTRATOR}
    out, warnings = {}, []
    for key, val in parsed.items():
        if key in emit and isinstance(val, str) and val.strip():
            out[key] = _sanitize_model(val.strip())
        else:
            warnings.append(f"ROUTER_GEMINI_MODEL_MAP entry {key!r} ignored")
    return out, warnings


def _gemini_context_from_env(environ, state) -> "fingerprints_gemini.GeminiContext":
    """The per-deployment facts `decide_gemini` needs, from the environment.

    ROUTER_GEMINI_CREDENTIAL (api | antigravity, default api), ROUTER_GEMINI_PLAN (free | plus
    | pro | ultra; Antigravity needs one), ROUTER_GEMINI_API_FALLBACK (true when an API key
    exists for requests over Antigravity's 512K context). Nothing is validated here on purpose:
    `decide_gemini` passes a request through, with the reason, on an unknown credential or plan,
    so a typo can never route anything."""
    def _truthy(name):
        return (environ.get(name) or "").strip().lower() in ("1", "true", "yes")
    return fingerprints_gemini.GeminiContext(
        credential=(environ.get("ROUTER_GEMINI_CREDENTIAL") or "api").strip().lower(),
        plan=(environ.get("ROUTER_GEMINI_PLAN") or "").strip().lower() or None,
        api_fallback_available=_truthy("ROUTER_GEMINI_API_FALLBACK"),
        state=state)


_refuse_gemini_pins(OPENAI_COMPAT_FAMILY == fingerprints_gemini.FAMILY, OPENAI_PINNED)
GEMINI_MODEL_MAP, _GEMINI_MAP_WARNINGS = _gemini_model_map_from_env(os.environ)
for _w in _GEMINI_MAP_WARNINGS:
    logging.getLogger("cheaper.gemini").warning(_w)
GEMINI_STATE = fingerprints_gemini.AccountState()
GEMINI_CTX = _gemini_context_from_env(os.environ, GEMINI_STATE)
ANTHROPIC_MSG_URL = f"{UPSTREAM}/v1/messages"
OPENAI_CHAT_URL = f"{OPENAI_UPSTREAM}/v1/chat/completions"

# Meta (Llama / Muse) route. OFF unless ROUTER_META_UPSTREAMS names a usable provider; see
# meta_gateway.py for the config, the credential isolation and the quota-signal heuristic.
# ROUTER_META_FALLBACK additionally lets a vendor's quota-exhausted answer (402, or a 429
# with no short retry-after) be re-sent to the Meta equivalent -- opt-in, logged, and
# visible to the caller as `x-router-meta-fallback`.
META_GW, _META_WARNINGS = meta_gateway.from_env(os.environ)
for _w in _META_WARNINGS:
    logging.getLogger("cheaper.meta").warning(_w)


@asynccontextmanager
async def _lifespan(application: FastAPI):
    task = None
    if _CATALOG_REFRESH_SECONDS > 0 and os.environ.get(
            "CHEAPER_CATALOG_DISABLE_REFRESH", "").lower() not in ("1", "true"):
        task = asyncio.create_task(_catalog_refresh_loop())
        application.state.catalog_refresh_task = task
    watch = request_scope.watch_parent()    # None unless CHEAPER_FRONT_URL is set
    try:
        yield
    finally:
        if watch:
            watch.set()
        attribution.shutdown()          # flush the per-feature evidence buffer; never raises
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


app = FastAPI(title="cheaper-gateway", lifespan=_lifespan)

# Reject requests whose Host header is not a loopback name. Paired with the loopback
# bind (cli/src/gateway.js), this is defence-in-depth against DNS-rebinding: a page
# that resolves its own domain to 127.0.0.1 still cannot read the dashboard/logs
# because the browser sends the attacker's Host and Starlette 400s it. `testserver`
# is the TestClient's host (not routable). Override CHEAPER_ALLOWED_HOSTS only when
# you deliberately expose the gateway with CHEAPER_HOST.
#
# `::1` USED TO BE IN THIS LIST AND WAS DEAD CONFIG — not a hole, just a lie.
# TrustedHostMiddleware compares `host.split(":")[0]`, so the only legal way to write
# an IPv6 literal in a Host header, `Host: [::1]:8787`, normalises to `"["` and can
# never equal `"::1"`. The entry matched nothing, and it could not matter anyway: the
# gateway binds 127.0.0.1 (cli/src/gateway.js), so an IPv6 loopback connection is
# refused by the kernel long before any middleware sees it. IPv6 literal hosts are
# therefore UNSUPPORTED; use localhost or 127.0.0.1. Do not re-add a `::`-bearing
# entry expecting it to work — tests/test_app.py::test_no_allowed_host_entry_is_dead_config
# fails on any entry this middleware's host parsing can never match.
_ALLOWED_HOSTS = [h.strip() for h in os.environ.get(
    "CHEAPER_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",") if h.strip()]
# Opt-in cross-origin access for the two /api/v1/features routes ONLY, for the web admin page (cheaper-web). Default
# off: with CHEAPER_ADMIN_ORIGINS unset nothing is added. See admin_cors.py for the rules. Installed BEFORE the Host
# guard on purpose: the last-added middleware is the outermost, so TrustedHostMiddleware runs first and an untrusted
# Host never gets a CORS answer (tests/test_admin_cors_security.py pins the order).
# Per-feature evidence (docs/attribution): a pure-ASGI funnel for POST /v1/messages and /v1/chat/completions that
# reads no body and edits no handler. Added FIRST, so it is the INNERMOST middleware: a request rejected by the Host
# guard below creates nothing, and the CORS layer still answers a preflight before it. Fail-open; off with
# CHEAPER_ATTRIBUTION=off. tests/test_admin_cors_security.py pins the order of the other two.
app.add_middleware(attribution.AttributionMiddleware)
# One scope per request (spec 002, docs/routing/request-scope.md). Added after attribution and before the CORS and
# host guards, so it stays inside them.
app.add_middleware(request_scope.RequestScopeMiddleware)
admin_cors.install(app)
if "*" not in _ALLOWED_HOSTS:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_ALLOWED_HOSTS)
# auth.origin_is_self() derives one accepted origin from the request's own Host header;
# hand it the same list this middleware enforces so the two can never drift apart.
auth.set_trusted_hostnames(_ALLOWED_HOSTS)

# Mint the same-machine token BEFORE hardening perms, so a first run creates the file
# 0600 and the chmod sweep then confirms it. Doing it at import means the CLI/desktop
# can read the secret the instant /healthz answers, with no start-up race.
auth.ensure_token()
_harden_perms()

# The limits are room.py's, so nothing waits inside the client: its places are taken before the claim (patch A8).
_client = httpx.AsyncClient(timeout=httpx.Timeout(600.0, connect=10.0, pool=room.POOL_WAIT_S),
                            limits=room.client_limits(),
                            event_hooks={"request": [request_scope.on_provider_request]})

_CATALOG_URL = os.environ.get(
    "CHEAPER_CATALOG_URL",
    "https://raw.githubusercontent.com/ownasquare/cheaper/main/cli/assets/gateway/app/model_prices.json",
)
try:
    _CATALOG_REFRESH_SECONDS = max(0, int(os.environ.get("CHEAPER_CATALOG_REFRESH_INTERVAL", "86400")))
except ValueError:
    _CATALOG_REFRESH_SECONDS = 86400


_CATALOG_DOWNLOAD_LIMIT = 2 * 1024 * 1024


async def _refresh_catalog_once() -> None:
    if httpx.URL(_CATALOG_URL).scheme != "https":
        raise ValueError("catalog URL must use HTTPS")
    response = await _client.get(_CATALOG_URL, headers={"accept": "application/json"}, timeout=5.0)
    response.raise_for_status()
    if len(response.content) > _CATALOG_DOWNLOAD_LIMIT:
        raise ValueError("catalog exceeds the download limit")
    pricing.install_catalog_document(response.content)


async def _catalog_refresh_loop() -> None:
    while True:
        try:
            await _refresh_catalog_once()
            app.state.catalog_refresh_error = None
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Status only; no response body, headers, URL query, or credential material.
            app.state.catalog_refresh_error = type(exc).__name__
        await asyncio.sleep(_CATALOG_REFRESH_SECONDS)


# Response headers that must not be copied back from upstream (per-connection, or
# recomputed by Starlette). Still a denylist because a RESPONSE from a known provider
# is not attacker-shaped the way an inbound request is.
_HOP_BY_HOP = {"host", "content-length", "connection", "keep-alive", "transfer-encoding"}

# Request headers forwarded UPSTREAM. This is an ALLOWLIST, and it replaced a denylist
# that stripped only the five hop-by-hop names above.
#
# The denylist leaked: `Cookie` was copied verbatim onto the outbound request, so the
# catch-all proxy relayed the local `cheaper_token` session cookie — the credential that
# unlocks this machine's entire AI-usage record — to api.anthropic.com, along with
# `Referer` (which discloses local URLs) and `x-cheaper-token` itself. The value confers
# nothing off-machine (loopback bind + TrustedHostMiddleware), but a local secret must
# not be handed to a third party at all, and the next header someone's client invents is
# leaked by default under a denylist and dropped by default under this.
#
# Everything a provider actually needs is here; extend it deliberately:
#   authorization / x-api-key / api-key  the caller's own provider credential
#   anthropic-*   version, beta features            openai-*  organization, project, beta
#   x-stainless-* the official SDKs' telemetry (harmless, kept for upstream debugging)
#   content-type / accept / user-agent
# Deliberately absent: cookie, referer, origin, x-cheaper-token, x-cheaper-source,
# x-session-id, x-router-bypass (ours, consumed here), and accept-encoding (httpx sets
# and honours its own).
_FWD_EXACT = {"authorization", "x-api-key", "api-key", "content-type", "accept",
              "user-agent"}
_FWD_PREFIXES = ("anthropic-", "openai-", "x-stainless-")


def _fwd_headers(request: Request) -> dict:
    out = {}
    for k, v in request.headers.items():
        lk = k.lower()
        if lk in _FWD_EXACT or lk.startswith(_FWD_PREFIXES):
            # Joined so that the layers see every value; `_as_sent` splits it back.
            out[k] = f"{out[k]}, {v}" if k in out else v
    return out


def _as_sent(headers: dict, request: Request) -> list[tuple[str, str]]:
    """`headers` as pairs, with a header the client sent twice leaving twice."""
    pairs: list[tuple[str, str]] = []
    getlist = getattr(getattr(request, "headers", None), "getlist", None)
    for k, v in headers.items():
        seen = getlist(k) if getlist else []
        if len(seen) > 1 and v == ", ".join(seen):
            pairs += [(k, one) for one in seen]
        else:
            pairs.append((k, v))
    return pairs


def _with_query(url: str, request: Request) -> str:
    """`url` with the client's query as written, less `token`: that is this machine's own
    dashboard credential (auth.presented reads it) and must not reach a provider."""
    query = getattr(getattr(request, "url", None), "query", "")
    kept = [part for part in query.split("&")
            if part and unquote_plus(part.split("=", 1)[0]) != "token"]
    return f"{url}?{'&'.join(kept)}" if kept else url


_KEY_HEADERS = ("authorization", "x-api-key", "api-key")
_KEY_PARAMS = {"key", "api_key", "api-key", "apikey", "access_token"}


def _is_for_anthropic(request: Request) -> bool:
    """May the catch-all send this request to Anthropic? Yes for Anthropic's own paths, for a request that says
    so (an `anthropic-*` header, Claude Code's name), and for one with no key but Anthropic's (FR-071)."""
    path, headers = request.url.path, request.headers
    if path in ("/v1/messages", "/api/hello") or path.startswith("/v1/messages/"):
        return True
    if (any(name.startswith("anthropic-") for name in headers)
            or headers.get("user-agent", "").startswith(("claude-cli/", "claude-code/"))):
        return True
    keys = [v for name in _KEY_HEADERS for v in headers.getlist(name)]
    keys += [v for name, v in request.query_params.multi_items() if name.lower() in _KEY_PARAMS]
    return all(k.split()[-1].startswith("sk-ant-") for k in keys if k.strip())


def _answer_headers(upstream) -> dict:
    """For an answer handed on unpacked: it must not stay labelled as packed."""
    return {k: v for k, v in upstream.headers.items()
            if k.lower() not in _HOP_BY_HOP and k.lower() != "content-encoding"}


# Set per routed request; a send of the client's request appends to it.
_SENT: contextvars.ContextVar[list | None] = contextvars.ContextVar("cheaper_sent", default=None)


def _mark_sent() -> None:
    box = _SENT.get()
    if box is not None:
        box.append(True)


async def _relay(url: str, request: Request):
    """The client's own request to `url` and the provider's answer back, with nothing of
    Cheaper's in between. An event stream is handed on piece by piece."""
    req = _client.build_request(
        request.method, _with_query(url, request),
        headers=_as_sent(_fwd_headers(request), request), content=await request.body())
    _mark_sent()
    try:
        upstream = await _client.send(req, stream=True)
        if not upstream.headers.get("content-type", "").startswith("text/event-stream"):
            try:
                content = await upstream.aread()
            finally:
                await upstream.aclose()
            kept = _answer_headers(upstream)
            # A HEAD answer has no body: the length is the provider's statement, not ours to make 0.
            if request.method == "HEAD" and "content-length" in upstream.headers:
                kept["content-length"] = upstream.headers["content-length"]
            return Response(content=content, status_code=upstream.status_code, headers=kept)
    except httpx.HTTPError as exc:
        return _upstream_unavailable(exc, {}, lambda: None, None, False)

    async def pieces():
        try:
            async for chunk in upstream.aiter_raw():
                yield chunk
        finally:
            await upstream.aclose()

    return StreamingResponse(
        pieces(), status_code=upstream.status_code,
        headers={k: v for k, v in upstream.headers.items() if k.lower() not in _HOP_BY_HOP})


async def _or_original(url: str, request: Request, routed):
    """Run `routed()`; if Cheaper itself fails before the client's request has left, send that
    request unchanged. After a send it is never repeated: the fault is raised as before."""
    sent: list = []
    token = _SENT.set(sent)
    try:
        return await routed()
    except request_scope.ClaimRefused:
        raise                       # the front door has the request: send nothing and answer nothing
    except Exception:
        if sent:
            raise
        layers.COUNTERS.bump("own_fault")
        logging.getLogger("cheaper").warning("own fault; original request sent", exc_info=True)
        return await _relay(url, request)
    finally:
        _SENT.reset(token)


try:
    _MODEL_DISCOVERY_TTL = max(0, int(os.environ.get("CHEAPER_MODEL_DISCOVERY_TTL", "300")))
except ValueError:
    _MODEL_DISCOVERY_TTL = 300
_MODEL_DISCOVERY_LIMIT = 2 * 1024 * 1024
# A failed discovery (or an empty list, which is not an answer) is remembered for this long. 0 switches that off.
try:
    _MODEL_DISCOVERY_FAIL_TTL = max(0, int(os.environ.get("CHEAPER_MODEL_DISCOVERY_FAIL_TTL", "30")))
except ValueError:
    _MODEL_DISCOVERY_FAIL_TTL = 30
# The most a request waits for a discovery it started. Every other request waits for none (patch A3).
_MODEL_DISCOVERY_WAIT_S = 0.04
_MODEL_AVAILABILITY_MAX = 256
# (good until, the ids of the last successful discovery or None when there is none)
_MODEL_AVAILABILITY: dict[tuple[str, str, bytes], tuple[float, set[str] | None]] = {}
_MODEL_DISCOVERIES: dict[tuple[str, str, bytes], asyncio.Task] = {}


def _credential_fingerprint(headers: dict[str, str]) -> bytes:
    """In-memory cache partition only; credentials are never persisted or logged."""
    lowered = {str(key).lower(): str(value) for key, value in headers.items()}
    digest = hashlib.sha256()
    for key in (
        "authorization", "x-api-key", "api-key", "openai-organization", "openai-project"
    ):
        digest.update(key.encode())
        digest.update(b"\0")
        digest.update(lowered.get(key, "").encode())
        digest.update(b"\0")
    return digest.digest()


def _current_model_defaults(
    family: str, installed: dict[str, str], pinned: set[str]
) -> dict[str, str]:
    pricing.reload_catalog_if_changed()
    current = dict(pricing.ROUTE_TARGETS.get(family) or installed)
    for tier in pinned:
        current[tier] = installed[tier]
    return current


async def _discover_models(
    cache_key: tuple[str, str, bytes], family: str, headers: dict[str, str], models_url: str
) -> set[str] | None:
    """Ask the provider once and remember the answer. Runs off the request path; never raises."""
    discovery_headers = {
        key: value for key, value in headers.items()
        if str(key).lower() in (
            "authorization", "x-api-key", "api-key", "anthropic-version",
            "openai-organization", "openai-project",
        )
    }
    if family == "anthropic" and not any(
            str(key).lower() == "anthropic-version" for key in discovery_headers):
        discovery_headers["anthropic-version"] = "2023-06-01"
    try:
        response = await _client.get(models_url, headers=discovery_headers, timeout=2.0)
        response.raise_for_status()
        if len(response.content) > _MODEL_DISCOVERY_LIMIT:
            raise ValueError("provider model list exceeds the download limit")
        available = extract_available_ids(response.json()) or None
    except Exception:
        available = None
    now = asyncio.get_running_loop().time()
    ttl = _MODEL_DISCOVERY_TTL
    if available is None:
        ttl = _MODEL_DISCOVERY_FAIL_TTL
        available = _MODEL_AVAILABILITY.get(cache_key, (0.0, None))[1]     # keep the last good list
    if ttl > 0:
        if cache_key not in _MODEL_AVAILABILITY and len(_MODEL_AVAILABILITY) >= _MODEL_AVAILABILITY_MAX:
            for stale in [k for k, v in _MODEL_AVAILABILITY.items() if v[0] <= now]:
                del _MODEL_AVAILABILITY[stale]
        if cache_key in _MODEL_AVAILABILITY or len(_MODEL_AVAILABILITY) < _MODEL_AVAILABILITY_MAX:
            _MODEL_AVAILABILITY[cache_key] = (now + ttl, available)
    return available


def _model_discovery(
    cache_key: tuple[str, str, bytes], family: str, headers: dict[str, str], models_url: str
) -> tuple[asyncio.Task, bool]:
    """The discovery under way for this key, or a new one, and whether this call started it."""
    loop = asyncio.get_running_loop()
    task = _MODEL_DISCOVERIES.get(cache_key)
    if task is not None and not task.done() and task.get_loop() is loop:
        return task, False
    # An empty context: it belongs to no request, so it ends no turn and reads no request's scope.
    task = contextvars.Context().run(
        loop.create_task, _discover_models(cache_key, family, headers, models_url))
    _MODEL_DISCOVERIES[cache_key] = task

    def forget(done: asyncio.Task) -> None:
        if _MODEL_DISCOVERIES.get(cache_key) is done:
            del _MODEL_DISCOVERIES[cache_key]

    task.add_done_callback(forget)
    return task, True


async def _account_model_map(
    family: str,
    installed: dict[str, str],
    pinned: set[str],
    headers: dict[str, str],
    models_url: str,
) -> dict[str, str]:
    defaults = _current_model_defaults(family, installed, pinned)
    lowered = {str(key).lower(): value for key, value in headers.items()}
    if not any(lowered.get(name) for name in ("authorization", "x-api-key", "api-key")):
        return defaults
    available = None
    # Discovery is a request of Cheaper's own, so it uses the caller's login only when that is an API key (FR-071).
    if request_scope.login_kind() == "key":
        cache_key = (family, models_url, _credential_fingerprint(headers))
        cached = _MODEL_AVAILABILITY.get(cache_key)
        if cached:
            available = cached[1]       # an old list is used while it is asked for again
        if not cached or cached[0] <= asyncio.get_running_loop().time():
            task, started = _model_discovery(cache_key, family, headers, models_url)
            if started and not cached:
                await asyncio.wait((task,), timeout=min(_MODEL_DISCOVERY_WAIT_S, request_scope.time_left() / 1000))
                if task.done() and not task.cancelled():
                    available = task.result()
    candidates = {
        tier: pricing.route_candidates_for(family, tier)
        for tier in ("haiku", "sonnet", "opus")
    }
    return select_model_map(defaults, candidates, available, pinned)


async def _triage_tier(body: dict, headers: dict, models: dict[str, str] | None = None) -> str | None:
    # routable_text, NOT extract_text — triage is a routing caller and had the same
    # ratchet as the heuristic path. Feeding it the whole conversation plus the system
    # prompt meant the triage model was asked to classify a client's static preamble
    # and every prior turn, so its verdict was pinned by history exactly like the regex
    # cascade was, AND the [:6000] clamp meant that on any long conversation the 6 kB it
    # actually saw was the system prompt and the OLDEST messages — the current request
    # was truncated away entirely. Scoped to the current user turn, the clamp now bites
    # only on genuinely huge single prompts.
    text = routable_text(body)[:6000]
    prompt = ("Classify this request for a model router. Reply with ONE word only: "
              "haiku (simple), sonnet (moderate), or opus (hard/correctness-critical: "
              "concurrency, security, proofs, hard debugging, high-stakes, dense "
              f"synthesis).\n\nREQUEST:\n{text}")
    payload = {"model": (models or CFG.models)["haiku"], "max_tokens": 5,
               "messages": [{"role": "user", "content": prompt}]}
    try:
        r = await _client.post(f"{UPSTREAM}/v1/messages", headers=headers, json=payload)
        r.raise_for_status()
        out = "".join(b.get("text", "") for b in r.json().get("content", [])).lower()
        for tier in ("opus", "sonnet", "haiku"):
            if tier in out:
                return tier
    except Exception:
        return None
    return None


def _code_sha() -> str:
    """Fingerprint of the code this process actually IMPORTED.

    Python holds modules in memory from import time, so a gateway started before an
    upgrade keeps serving the old logic even though every file on disk is correct --
    and `cheaper install` cannot fix it, because the bytes were already right. That
    exact situation shipped wrong dollar figures on the one path that prints them
    with no hedge, and the only clue was a missing key in a JSON payload.

    Serving a digest here makes the mismatch mechanically detectable: the CLI hashes
    the same files on disk and compares. Must stay in lock-step with
    gatewayCodeHash()/GATEWAY_CODE in cli/src/freshness.js -- same file set, same
    ordering, same digest -- or the comparison silently always-differs.
    """
    import hashlib

    here = Path(__file__).resolve().parent
    h = hashlib.sha256()
    # `.html` is included: dashboard.html and report.html are read off disk and served,
    # so an edit to either changes what users see. Leaving them out meant every check
    # reported "current" while both templates were stale in the installed gateway.
    names = sorted(p.name for p in here.iterdir()
                   if p.is_file() and p.suffix in (".py", ".json", ".html"))
    for name in names:
        h.update(f"app/{name}".encode())
        h.update(b"\0")
        try:
            h.update((here / name).read_bytes())
        except Exception:
            h.update(b"UNREADABLE")
        h.update(b"\0")
    return h.hexdigest()[:16]


CODE_SHA = _code_sha()
attribution.set_code_sha(CODE_SHA)


@app.get("/healthz")
async def healthz():
    # Deliberately UNAUTHENTICATED: `cheaper status`, `waitUntilServing`, the desktop's
    # waitForGateway and every freshness check poll this before they could know a token,
    # and it discloses no usage data. `auth_required` lets a client tell "this build
    # wants a token" apart from "this build predates tokens" without guessing.
    anthropic_models = _current_model_defaults("anthropic", CFG.models, ANTHROPIC_PINNED)
    compatible_models = _serve_cap(_current_model_defaults(
        OPENAI_COMPAT_FAMILY, OPENAI_MODELS, OPENAI_PINNED))
    catalog = pricing.catalog_status()
    catalog["refresh_error"] = getattr(app.state, "catalog_refresh_error", None)
    return {"ok": True, "mode": MODE, "upstream": UPSTREAM, "models": anthropic_models,
            "openai_models": compatible_models,
            "openai_compat_family": OPENAI_COMPAT_FAMILY,
            "routable_families": list(dict.fromkeys(["anthropic", OPENAI_COMPAT_FAMILY])),
            # Provider mounts: where each forwards, and which OpenRouter vendors the
            # operator opted into routing. No key material -- the gateway holds none.
            "providers": {
                p: {"mount": f"/{p}/v1", "upstream": PROVIDER_UPSTREAMS.get(p) or None,
                    "routing_vendors": sorted(OPENROUTER_ROUTE_VENDORS)
                    if p == "openrouter" else [],
                    "low_stakes_model": (OPENROUTER_LOW_STAKES_MODEL or None)
                    if p == "openrouter" else None,
                    "cheapest_provider": HF_CHEAPEST_PROVIDER if p == "hf" else False,
                    "price_sheet_days": provider_prices._snapshot_days(p)[-3:]}
                for p in provider_prices.PROVIDERS},
            "catalog": catalog,
            "meta": META_GW.describe(),
            # The build actually running, so `cheaper status` can prove freshness
            # instead of the user having to remember to restart.
            "code_sha": CODE_SHA,
            # auth.enforcing(), not bool(current_token()): a token file that exists but
            # yields no secret hands out no token yet still REFUSES every gated route
            # (auth.check fails closed on it). Reporting False there would tell the CLI
            # the gateway is open while it is in fact shut, and send a user hunting the
            # wrong problem.
            "auth_required": auth.enforcing(),
            # Whether a LOCAL caller (loopback peer + loopback Host + own Origin) may
            # skip the token. auth_required above still describes every other caller.
            "local_no_token": not auth.require_token_everywhere(),
            "token_private": auth.token_is_private(),
            # Capability flag for GET /analytics/v1. The dashboard asks for that route ONLY
            # when this is true, so an older gateway is never probed (a 404 in every user's
            # console) and a newer page degrades to "hidden", not to an error.
            "analytics": True,
            # Capability flag for /api/v1/attribution/*: clients ask for it only when this is true.
            "attribution": attribution.enabled(),
            # Which brand registry this build runs (hashes only, no brand data), so
            # `cheaper status` can tell a gateway running an older registry from the page.
            "brand": brand.healthz_block()}


@app.get("/metrics", dependencies=[Depends(require_token)])
async def metrics(request: Request):
    # ?session=<id> scopes the summary to one chat — what `cheaper peek --tagline`
    # requests so the end-of-chat line reports EXACT per-conversation savings.
    session = request.query_params.get("session")
    return JSONResponse(await asyncio.to_thread(METRICS.summary, session=session))


@app.get("/peek", dependencies=[Depends(require_token)])
async def peek():
    """Serve the historical `peek` report that the CLI / desktop refresh to
    ~/.cheaper/peek.json. Returns {available:false} until one has been generated."""
    try:
        return JSONResponse(json.loads(_PEEK_JSON.read_text()))
    except Exception:
        return JSONResponse({"available": False})


@app.get("/logs", dependencies=[Depends(require_token)])
async def logs(request: Request):
    """Paginated routing-decision log for the dashboard Logs table.

    Query params: limit (default 100, capped 1000), offset (default 0), and an
    optional session to scope to one chat (mirrors /metrics semantics: absent = whole
    ledger; present = that chat, including the empty-session bucket). Returns
    {"rows": [...], "total": N} with rows ordered most-recent-first."""
    qp = request.query_params
    try:
        limit = int(qp.get("limit", 100))
    except (TypeError, ValueError):
        limit = 100
    try:
        offset = int(qp.get("offset", 0))
    except (TypeError, ValueError):
        offset = 0
    session = qp.get("session")  # None when the param is absent -> whole ledger
    if not _wants_brand(qp):
        return JSONResponse(await asyncio.to_thread(
            METRICS.logs, limit=limit, offset=offset, session=session))
    # include=brand: the SAME rows plus exactly one new key, `brand` (derived at read time,
    # nothing stored). The effort the caller asked for is folded into it, so the standalone
    # `requested_effort` key this path asks Metrics for is dropped again.
    out = await asyncio.to_thread(
        METRICS.logs, limit=limit, offset=offset, session=session, include_effort=True)
    for r in out["rows"]:
        eff = r.pop("requested_effort", None)
        r["brand"] = brand.row_brand(
            source=r.get("source"), status=r.get("status"), requested=r.get("original_model"),
            served=r.get("routed_model"), requested_effort=eff)
    return JSONResponse(out)


@app.get("/analytics/v1", dependencies=[Depends(require_token)])
async def analytics_v1():
    """Savings-versus-cost views for the dashboard. READ-ONLY (a SELECT walk of the ledger).

    The body is exactly `{waterfall, effortBreakdown}`; `tierReadiness` is ABSENT because no
    readiness score exists (absent = "not reported", `[]` = "reported, nothing yet"). What
    the body cannot carry (rows refused and why, whether the read hit its cap) rides in the
    `X-Cheaper-Analytics-Coverage` header. See analytics.py.

    Declared BEFORE the `/{path:path}` catch-all, which would otherwise proxy it upstream.
    """
    def work():
        rows, truncated = analytics.collect(METRICS)
        return analytics.build(rows, truncated=truncated)

    payload, stats = await asyncio.to_thread(work)
    return JSONResponse(payload, headers={
        "X-Cheaper-Analytics-Coverage": analytics.coverage_header(stats)})


@app.get("/api/v1/layers", dependencies=[Depends(require_token)])
async def api_layers(request: Request):
    """What the infrastructure layers did, so `shadow` mode can be read. READ-ONLY, token-gated.

    `modes` is each "more" layer's mode as this process reads it now; `counters` are in-process
    tallies since start (they reset on restart, and say so); `events` is `Metrics.layer_summary`,
    which holds rows for trim, delta and hoist only. The delta and hoist rows are NET ESTIMATES
    (basis `net_cache_estimate`), trim's are the provider's own gross figure, so `events` totals
    must not be added across layers (`estimated_layers` names the estimated ones). budget and
    prefetch claim no saving and write no row: read them in `counters`.

    `?session=` scopes the events; `?since=` is epoch seconds. Declared BEFORE the `/{path:path}`
    catch-all, which would otherwise proxy it upstream.
    """
    qp = request.query_params
    since = None
    if qp.get("since") not in (None, ""):
        try:
            since = float(qp["since"])
        except ValueError:
            return JSONResponse({"error": "since must be epoch seconds"}, status_code=400)
    session = qp.get("session")
    events = await asyncio.to_thread(
        lambda: METRICS.layer_summary(session=session, since_ts=since))
    return JSONResponse({
        "modes": {n: layer_kit.layer_mode(n) for n in layer_kit.LAYERS},
        "trim_enabled": bool(getattr(LAYER_TRIM_CFG, "enabled", False)),
        "counters": {"trim": layers.COUNTERS.snapshot(), "more": more_layers.COUNTERS.snapshot()},
        "counters_scope": "this process since start",
        "events": events,
        "estimated_layers": list(more_layers.ESTIMATED_LAYERS),
    })


@app.get("/api/v1/layers/net", dependencies=[Depends(require_token)])
async def api_layers_net(request: Request):
    """Which layers look NET-NEGATIVE (readiness gap G02). READ-ONLY, token-gated, local ledger only.

    Compares the calls each layer fired on with the calls no layer touched, on the same model, by
    cost per input token (cache reads, writes and fresh input at the model's own rates), and sets
    the excess against the dollars the layer booked as saved. OBSERVATIONAL: a `net_negative_suspect`
    verdict is a reason to switch that layer to shadow and look, not proof (see `net_report`).
    `?since=` is epoch seconds. Declared BEFORE the `/{path:path}` catch-all.
    """
    since = None
    raw = request.query_params.get("since")
    if raw not in (None, ""):
        try:
            since = float(raw)
        except ValueError:
            return JSONResponse({"error": "since must be epoch seconds"}, status_code=400)
    import net_report
    report = await asyncio.to_thread(lambda: net_report.net_report(METRICS.db_path, since_ts=since))
    return JSONResponse(report)


@app.get("/api/v1/layers/timing", dependencies=[Depends(require_token)])
async def api_layers_timing():
    """What the layers cost per request, measured (readiness gaps G15 and G22). READ-ONLY, token-gated.

    Per layer: calls, mean, p95 of the last 256, max, how many went over the budget, how often the layer was
    switched off for breaking it, and for how much longer. `(apply_more)` is the whole stage on every request,
    layers on or off. In-process, since start. Declared BEFORE the `/{path:path}` catch-all.
    """
    import layer_timing
    return JSONResponse(layer_timing.TIMING.snapshot())


@app.post("/api/v1/layers/lookup", dependencies=[Depends(require_token)])
async def api_layers_lookup(request: Request):
    """One chat's layer savings, read by the provider request ids its transcript carries.

    READ-ONLY and token-gated like `GET /api/v1/layers`; POST only because a long chat has more
    ids than a URL holds. Body: `{"request_ids": ["req_...", ...]}` (at most 20000 are read; the
    answer says `truncated`). Answer: `Metrics.layer_summary_for_requests` plus
    `estimated_layers`. Layer events carry no session for a client that does not send
    `x-session-id` (Claude Code does not), so the request id is the attribution. Declared BEFORE
    the `/{path:path}` catch-all, which would otherwise proxy it upstream.
    """
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "body must be JSON"}, status_code=400)
    ids = body.get("request_ids") if isinstance(body, dict) else None
    if not isinstance(ids, list):
        return JSONResponse({"error": "request_ids must be a list of strings"}, status_code=400)
    out = await asyncio.to_thread(METRICS.layer_summary_for_requests, ids)
    out["estimated_layers"] = list(more_layers.ESTIMATED_LAYERS)
    return JSONResponse(out)


# Per-feature evidence read routes (docs/attribution): token-gated, declared HERE, before the `/{path:path}` proxy
# catch-all, so an unknown subpath is a gateway 404 and is never proxied upstream. Not on the admin CORS list.
app.include_router(attribution_api.router)
# Both are empty until their own tasks fill them; included here, before the catch-all, so that they are not proxied.
app.include_router(resources_api.router)
app.include_router(scorecard_api.router)


# ---------------------------------------------------------------------------
# /api/v1/features: the admin switchboard behind the dashboard's Features tab.
# ---------------------------------------------------------------------------
# Token-gated like every /api/v1 route. The PUT changes state, so it additionally requires the
# custom header `x-cheaper-admin: 1`: a custom header cannot be sent cross-origin without a CORS
# preflight this gateway never grants, so a page on another origin cannot flip a switch with the
# dashboard's session cookie (CSRF). Exception: an origin the operator lists in CHEAPER_ADMIN_ORIGINS
# (admin_cors.py) IS granted that preflight, so for it the barrier is the token alone: the cookie is
# refused from any origin but the gateway's own (auth.origin_is_self) and is never sent cross-site
# (SameSite=Strict, no Allow-Credentials). Free-vs-paid gating is NOT decided here (billing contract is
# cheaper-web's, board rule 3). See features.py for what is live, what needs a restart and why.
_FEATURE_ERRORS = {"unknown_feature": 404, "bad_state": 400, "not_wired": 409,
                   "needs_restart": 409, "store_unwritable": 500, "bad_profile": 400}


@app.get("/api/v1/features", dependencies=[Depends(require_token)])
async def api_features():
    return JSONResponse({**await asyncio.to_thread(features.describe), "code_sha": CODE_SHA})


@app.put("/api/v1/features/{feature_id}", dependencies=[Depends(require_token)])
async def api_feature_set(feature_id: str, request: Request):
    if request.headers.get("x-cheaper-admin") != "1":
        return JSONResponse({"error": "missing_admin_header", "message":
                             "send the header x-cheaper-admin: 1 with a state change"},
                            status_code=403)
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "bad_json"}, status_code=400)
    if feature_id == "profile":
        # The savings profile (features.apply_profile). `profile` can never be a feature id (a registry test pins
        # it), so this branch shadows nothing. It sits BEFORE the `state` check on purpose: a body for a real
        # feature that lacks `state` is still a 400 bad_json, and an older gateway without this branch answers a
        # profile request with that same 400 and writes nothing.
        if not isinstance(payload, dict) or "profile" not in payload:
            return JSONResponse({"error": "bad_json", "message": 'send {"profile": "speed|balanced|quality"} '
                                 'or {"profile": null}'}, status_code=400)
        ok, err, info = await asyncio.to_thread(features.apply_profile, payload["profile"])
        if not ok:
            return JSONResponse({"error": err, "feature": "profile"}, status_code=_FEATURE_ERRORS.get(err, 400))
        logging.getLogger("cheaper.features").info("profile set to %s", payload["profile"])
        return JSONResponse(info)
    if not isinstance(payload, dict) or "state" not in payload:
        return JSONResponse({"error": "bad_json", "message": 'send {"state": "off|shadow|on"} '
                             'or {"state": null} to return to the environment'}, status_code=400)
    state = payload["state"]
    # The per-feature evidence logs every switch change from a listener in features.py; this only says which client asked.
    attribution.set_client(request.headers.get("x-cheaper-client"))
    if state is None:
        ok, err = await asyncio.to_thread(features.clear_state, feature_id)
    else:
        ok, err = await asyncio.to_thread(features.set_state, feature_id, state)
    if not ok:
        return JSONResponse({"error": err, "feature": feature_id},
                            status_code=_FEATURE_ERRORS.get(err, 400))
    logging.getLogger("cheaper.features").info("feature %s set to %s", feature_id, state)
    row = next(f for f in features.describe()["features"] if f["id"] == feature_id)
    return JSONResponse(row)


_REPORT_PATH = Path(__file__).resolve().parent / "report.html"


@app.get("/report", response_class=HTMLResponse, dependencies=[Depends(require_token)])
async def report():
    """A print-ready savings report with its data EMBEDDED, not fetched.

    Embedding matters for the PDF paths. `webContents.printToPDF` and the browser's
    own print dialog both capture whatever is rendered at the moment they fire; a page
    that fetches its data on load can be captured mid-flight and produce a PDF full of
    empty tables. With the JSON inlined there is nothing to race.
    """
    summary = await asyncio.to_thread(METRICS.summary)
    summary["code_sha"] = CODE_SHA
    try:
        html = _REPORT_PATH.read_text(encoding="utf-8")
    except Exception:
        return HTMLResponse("<h1>report.html is missing from this gateway build</h1>",
                            status_code=500)
    # `</script>` anywhere inside the payload would close the host <script> tag early,
    # so escape the characters that can break out. Model ids and tool names are
    # user-influenced, which makes this an injection boundary, not just tidiness.
    payload = (json.dumps(summary, default=str)
               .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))
    return HTMLResponse(_render_page(html, payload), headers=_PAGE_HEADERS)


# The page a browser gets when it reaches /dashboard without the local token.
#
# `Depends(require_token)` is deliberately NOT used on this one route. It raises an
# HTTPException, which FastAPI renders as `{"detail": "..."}` — so a user who bookmarked
# http://localhost:8787/dashboard was met with a wall of raw JSON. The route stays just
# as gated (status 401, no data, and none of the real dashboard's markup is served); it
# simply answers a human in HTML instead of answering a machine in JSON.
_AUTH_WALL_HTML = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="dark light">
<title>Cheaper — this dashboard needs its local token</title>
<style>
/* --muted is 5.3:1 on --card in dark and 5.1:1 in light: this is the product's failure
   screen, so it must not also be its least legible one. */
:root{--bg:#0a0a0c;--card:#141418;--line:#212127;--text:#f2f2f5;--muted:#9a9aa4;--green:#34d399}
@media (prefers-color-scheme: light){
  :root{--bg:#f6f6f8;--card:#fff;--line:#e4e4ea;--text:#18181b;--muted:#5b616e;--green:#047857}}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
  padding:24px;background:var(--bg);color:var(--text);
  font:15px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
main{max-width:560px;background:var(--card);border:1px solid var(--line);
  border-radius:14px;padding:26px 28px}
h1{margin:0 0 14px;font-size:1.2rem;letter-spacing:-0.01em}
h1 span{color:var(--green)}
p{margin:0 0 13px;color:var(--muted);font-size:0.9rem}
code{background:var(--bg);border:1px solid var(--line);border-radius:5px;padding:1px 5px;
  font-size:0.85rem;color:var(--text)}
pre{background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:13px 15px;
  margin:0 0 14px;overflow-x:auto}
pre code{border:none;background:none;padding:0;font-size:0.92rem}
</style>
<main>
  <h1>Cheap<span>er</span> — this dashboard needs its local token</h1>
  <p>The gateway keeps a complete, per-call record of your AI usage, so it only answers
     requests that carry the secret in <code>~/.cheaper/dash.token</code>. That stops
     another account or process on this machine from reading it over loopback.</p>
  <p>Reopen it with the token attached:</p>
  <pre><code>cheaper dashboard</code></pre>
  <p>Nothing is sent anywhere — the token never leaves this machine, and neither does
     any of the data behind it.</p>
</main>
"""


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(request: Request):
    # The page itself is gated, not just its data: an unauthenticated /dashboard would
    # hand an attacker the markup, and (worse) any future inlined bootstrap payload.
    if not auth.check(request):
        return HTMLResponse(_AUTH_WALL_HTML, status_code=401,
                            headers={"WWW-Authenticate": 'Bearer realm="cheaper"', **_PAGE_HEADERS})
    try:
        resp = HTMLResponse(_render_page(_DASH_PATH.read_text(encoding="utf-8")),
                            headers=_PAGE_HEADERS)
    except Exception:
        resp = HTMLResponse(_DASHBOARD_HTML, headers=_PAGE_HEADERS)  # inline fallback
    # Issue the session cookie to a caller that ALREADY held the token. The page then
    # scrubs the secret out of its own URL, and a plain browser reload still
    # authenticates — without a cookie, Cmd-R on the dashboard landed on the auth wall,
    # because the server cannot see the sessionStorage copy the page keeps.
    #
    # NOT on a local request. A local request needs no credential (auth.local_request),
    # and a cookie holding the token is the one copy of the secret a browser hands to
    # OTHER servers: cookies ignore the port, so every http://localhost:<any> server the
    # user visits would receive it. Clear a leftover one instead.
    if auth.local_request(request):
        resp.delete_cookie(auth.COOKIE_NAME, path="/")
    else:
        auth.set_session_cookie(resp)
    return resp


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    """Push a fresh metrics summary on connect, on every routed request, and at
    least every 5s. Send-only; the client never sends frames back."""
    # A WebSocket carries exactly the payload /metrics does, so it needs the same gate.
    # Depends() cannot 401 a websocket, so check by hand and close with RFC-6455 1008
    # (policy violation) BEFORE accepting — an accepted-then-closed socket would already
    # have leaked the first frame.
    #
    # ORIGIN FIRST, and explicitly here rather than relying on auth.check alone. This
    # socket is the single worst thing to get wrong in the whole gateway: it is the only
    # route that hands a *cross-origin* caller a live, streaming, complete per-call usage
    # record, because WebSockets are exempt from CORS — a fetch() to /metrics from
    # another origin cannot read the response, this can. And the cookie gate did not
    # stop it: SameSite=Strict computes "site" as eTLD+1 and IGNORES THE PORT, so a page
    # on ANY other http://localhost:<port> was same-site, the browser attached
    # cheaper_token to its ws:// handshake, and auth.check happily accepted it.
    # (Precondition: the cookie must already exist in that browser profile, i.e. the
    # user has opened the dashboard — the normal state for anyone using the product.)
    # auth.check now refuses a cookie from a foreign origin too; this stays as its own
    # statement so the socket remains origin-bound even if the credential rules change.
    if not auth.origin_is_self(websocket) or not auth.check(websocket):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    ev = asyncio.Event()
    _ws_events.add(ev)
    try:
        while True:
            payload = await asyncio.to_thread(METRICS.summary)
            await websocket.send_json({"type": "metrics", **payload})
            try:
                await asyncio.wait_for(ev.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                pass
            ev.clear()
    except (WebSocketDisconnect, RuntimeError):
        pass
    except Exception:
        pass
    finally:
        _ws_events.discard(ev)


async def _forward_meta(request, body, route, api, original_model, source, session,
                        effort, requested_tier, fallback=False):
    """Send `body` to the Meta provider `route` chose and record it.

    The caller's own credentials are not forwarded (meta_gateway.headers builds the
    request from the provider's key alone), the model id is the provider's own, and no
    effort field is sent. The provider id never reaches the caller: only the router's
    tier/model/reason headers do.
    """
    provider = route.provider.provider
    url = META_GW.url(provider)
    raw = META_GW.prepare_body(body, provider, route.model)
    headers = META_GW.headers(provider, request.headers.get("accept"))
    extra = {
        "x-router-tier": route.tier or "passthrough",
        "x-router-model": route.model,
        "x-router-original-model": str(original_model),
        "x-router-reason": route.reason[:300],
    }
    if fallback:
        extra["x-router-meta-fallback"] = "1"

    def _record(u: dict) -> None:
        META_GW.mark(provider, u.get("status"))
        METRICS.record(
            tier=route.tier or "passthrough", model=route.model,
            original_model=str(original_model), requested_tier=requested_tier,
            reason=route.reason, source=f"{source} (meta)",
            in_tokens=u.get("input_tokens"),
            cache_read=u.get("cache_read") or 0,
            cache_create_5m=u.get("cache_create_5m") or 0,
            cache_create_1h=u.get("cache_create_1h") or 0,
            out_tokens=u.get("output_tokens"), status=u.get("status", 0),
            requested_effort=effort, session=session,
            request_id=u.get("request_id"), message_id=u.get("message_id"),
            usage_source=u.get("usage_source"))
        _notify_metrics()

    try:
        # fail_open=False: this caller READS the transport error (it marks the provider failed and
        # re-raises so the quota fallback can decline and the caller keeps the original answer), so
        # `_forward` must not turn it into a typed 502 here.
        return await _forward(url, raw, headers, request, extra_response_headers=extra,
                              stream=bool(body.get("stream")), want_usage=True,
                              on_complete=_record, fail_open=False, query=False)
    except httpx.HTTPError:
        META_GW.mark_failed(provider)
        raise


def _meta_fallback_for(request, body, api, original_model, source, session, effort,
                       requested_tier):
    """The quota-fallback callback for one request, or None when fallback is off or no
    configured provider speaks this request's wire format."""
    if not (META_GW.fallback and META_GW.any_usable(api)):
        return None

    async def _fb():
        route = meta_fallback_route(
            body, CFG, meta_fallback=True, quota_exhausted=True,
            provider_health=META_GW.health_view(), usable=META_GW.usable(api))
        if route.tier is None:
            return None
        return await _forward_meta(request, body, route, api, original_model, source,
                                   session, effort, requested_tier, fallback=True)
    return _fb


def _namespaced(model) -> bool:
    """True for an id that names a provider namespace: ``vendor/model`` (OpenRouter, HF).

    The routing maps on ``/v1/messages`` and ``/v1/chat/completions`` hold BARE
    first-party ids. Rewriting ``z-ai/glm-4.6`` or ``scaledown/toolcall:free`` to
    ``claude-haiku-4-5`` would be a cross-namespace substitution the caller never chose
    (``decide()`` deliberately routes ids it does not recognise), and rewriting
    ``openai/gpt-5.5`` to bare ``gpt-5.4-mini`` sends an id the upstream that understood
    the namespace does not serve. Such calls pass through; the provider mounts
    (``/openrouter/v1``, ``/hf/v1``, ``/tgi/v1``) are where namespaced ids are handled.
    """
    return "/" in str(model or "")


def _namespace_passthrough(model) -> Decision:
    return Decision(tier=None, model=str(model or ""),
                    reason="model id names a provider namespace; this endpoint holds no "
                           "same-namespace route map -- passthrough")


@app.post("/v1/messages")
async def messages(request: Request):
    return await _or_original(ANTHROPIC_MSG_URL, request, lambda: _routed_messages(request))


async def _routed_messages(request: Request):
    raw = await request.body()
    headers = _fwd_headers(request)
    source = _sanitize_source(request.headers.get("x-cheaper-source") or request.headers.get("user-agent", "")[:60])
    # Optional chat id the client forwards so per-chat savings can be attributed
    # exactly (the end-of-chat tagline). Absent for clients that don't send it.
    # x-cheaper-session was retired: session attribution now comes from the
    # provider-request-id join plus the sessionId read from inside the transcript
    # record, not a client-supplied header. Do not re-add it.
    session = request.headers.get("x-session-id") or ""
    # What the layers and the learning store key on. Equal to `session` unless CHEAPER_CLAUDE_SESSION_KEY
    # is on and the client is Claude Code. The ledger, METRICS and the fallback keep `session`.
    layer_session = attribution.session_key(request.headers)
    # What `layers.apply_request` and `more_layers.apply_more` key on (spec 002 patch A2, under spec 003 R2): Claude
    # Code's ids count only with CHEAPER_CLAUDE_SESSION_KEY on (default off), so it is the same key.
    feature_session = layer_session

    def _layer_event(*args, **kwargs):
        # A layer's row is written under the ledger's `session`, so the derived key never reaches disk.
        if kwargs.get("session") == layer_session:
            kwargs["session"] = session
        return METRICS.record_layer_event(*args, **kwargs)

    if request.headers.get("x-router-bypass", "").lower() in ("1", "true", "yes"):
        return await _relay(ANTHROPIC_MSG_URL, request)

    try:
        body = json.loads(raw)
    except Exception:
        return await _relay(ANTHROPIC_MSG_URL, request)
    conversation_plan.begin(body, request.headers)      # before any feature runs

    original_model = _sanitize_model(body.get("model"))
    effort = _extract_effort(body)
    if META_GW.enabled and fingerprints_meta.resolve_meta_model(body.get("model")):
        # A request that NAMES a Meta model is served by the Meta route or passed through
        # untouched. It must never fall into decide(): that would read an unrecognised
        # model as "no ceiling" and answer it with a Claude model.
        mroute = decide_meta(body, CFG, provider_health=META_GW.health_view(),
                             usable=META_GW.usable(meta_gateway.API_ANTHROPIC))
        if mroute.tier is None:
            return await _relay(ANTHROPIC_MSG_URL, request)
        resp, _usage = await _forward_meta(
            request, body, mroute, meta_gateway.API_ANTHROPIC, original_model, source,
            session, effort, "", fallback=False)
        return resp
    if _namespaced(body.get("model")):
        # A namespaced id is served as written: see _namespaced().
        from router import requested_tier as _req_tier
        req_tier, triage_tier = _req_tier(body, CFG), None
        anthropic_models, _sb_plan = CFG.models, None
        decision = _namespace_passthrough(body.get("model"))
    else:
        anthropic_models = await _account_model_map(
            "anthropic", CFG.models, ANTHROPIC_PINNED, headers,
            f"{UPSTREAM}/v1/models?limit=1000",
        )
        from router import requested_tier as _req_tier
        req_tier = _req_tier(body, CFG)
        # A call of Cheaper's own: made only with an API key and only while there is time (FR-071).
        triage_tier = await request_scope.side_call(
            lambda: _triage_tier(body, headers, anthropic_models)) if MODE == "triage" else None
        # The success-bias seam (layer `success_bias`, docs/infra-savings/2026-12-20-success-bias.md).
        # `decide` is still the decision maker: `seam` computes the UNBIASED decision with exactly the
        # call that stood here before, and that is what is served whenever the layer is off (the
        # default), in shadow, ineligible, in the control arm, unarmed (no CHEAPER_SUCCESS_BIAS_TAU or
        # no learning store) or faulty. Only in `on`, armed, eligible and in the bias arm is the result
        # `decide(..., bias_tier=<one step down>)`, which applies before every ceiling and floor and
        # never to an auto-escalate or triage classification. It reads `body` before the model id is
        # rewritten below (the requested-model ceiling needs the caller's own id).
        decision, _sb_plan = success_bias.seam(
            body, decide_fn=lambda **kw: decide(body, CFG, triage_tier=triage_tier,
                                                models=anthropic_models, **kw),
            headers=request.headers, family="anthropic", session=layer_session, models=anthropic_models,
            record_event=_layer_event)
    body["model"] = decision.model
    # THE SEAM for the infrastructure layers: one call AFTER `decide`, never inside it. Flag
    # gated and fail-open: with CHEAPER_LAYER_TRIM unset it returns the very same body and
    # headers and a no-op callback. See layers.apply_request.
    #
    # The edited body gets its OWN name, `up_body`, and `body` is never rebound. The Meta quota
    # fallback below is handed `body`, and the layer's edit (`context_management`) is an
    # Anthropic-only field that must never travel to another provider. `headers` may be rebound:
    # it is used only for the Anthropic call, and the fallback builds its own.
    up_body, headers, _layers_done = layers.apply_request(
        body, headers, cfg=conversation_plan.trim_config(LAYER_TRIM_CFG), family="anthropic", session=feature_session,
        model=decision.model, record_event=_layer_event)
    # The same shape, chained: the "more" layers that transform the request (hoist, delta,
    # budget) plus the prefetch observer. Off unless CHEAPER_LAYER_<NAME> is set. It takes the
    # ORIGINAL `request.headers` because `headers` above had every `x-cheaper-*` stripped by
    # `_fwd_headers`, and the per-request kill and opt-in headers live there. It reads and
    # replaces `up_body` only: `body` is still never rebound, so the Meta quota fallback below
    # keeps the caller's own body and never sees a hint or a `cache_control`.
    up_body, headers, _more_done = more_layers.apply_more(
        up_body, headers, req_headers=request.headers, family="anthropic", session=feature_session,
        model=decision.model, record_event=_layer_event)
    # The grammar-completion detector (layer `constrain`): SHADOW ONLY, off unless CHEAPER_LAYER_CONSTRAIN is
    # shadow, and then it watches only a streamed request that declares a grammar (the `x-cheaper-grammar`
    # header or `output_config.format`). It reads the caller's own `body` and the ORIGINAL headers, changes
    # nothing, and returns an observer for `_forward` plus a completion hook. Never raises.
    try:
        _cd_obs, _cd_done = constrained_decode.plan(
            body, request.headers, stream=bool(body.get("stream")), session=layer_session,
            model=decision.model, record_event=_layer_event)
    except Exception:
        _cd_obs, _cd_done = None, (lambda _u: None)
    new_raw = json.dumps(up_body).encode()
    # Phase A learning loop (docs/learning-loop): RECORD ONLY, off unless ROUTER_LEARNING=record,
    # never raises, never changes the body, headers or decision. Reads `body` (the conversation),
    # not `up_body`: a layer's edit must not change what counts as the human turn. Pinned by
    # test_the_store_reads_the_conversation_not_the_layer_edited_body.
    _learn_done = learning_store.observe_request(
        body, family="anthropic", session=layer_session, model=decision.model,
        tier=decision.tier, effort=effort, arm=getattr(_sb_plan, "arm", None))

    extra = {
        "x-router-tier": decision.tier or "passthrough",
        "x-router-model": decision.model,
        "x-router-original-model": str(original_model),
        "x-router-reason": decision.reason[:300],
    }

    def _record(u: dict) -> None:
        # First, and it cannot raise: a failing routing write below must not skip the layer
        # row, and a failing layer write must never reach the routing write.
        _layers_done(u)
        _more_done(u)
        try:
            _cd_done(u)
        except Exception:
            pass
        _learn_done(u)
        try:
            success_bias.post_usage(_sb_plan, u, record_event=_layer_event,
                                    session=layer_session)
        except Exception:
            pass
        METRICS.record(
            tier=decision.tier or "passthrough", model=decision.model,
            original_model=str(original_model),
            requested_tier=str(req_tier), reason=decision.reason, source=source,
            # NULL, not a character-count guess. `len(extract_text(body)) // 4`
            # substituted the whole conversation's size for the FRESH input count --
            # measured wrong by ~34,000x against real traffic -- and it printed with no
            # hedge. A row with unknown usage is now stored as unknown and excluded from
            # every dollar figure by row_is_priceable().
            in_tokens=u.get("input_tokens"),
            cache_read=u.get("cache_read") or 0,
            cache_create_5m=u.get("cache_create_5m") or 0,
            cache_create_1h=u.get("cache_create_1h") or 0,
            out_tokens=u.get("output_tokens"),
            status=u.get("status", 0), requested_effort=effort,
            session=session,
            request_id=u.get("request_id"), message_id=u.get("message_id"),
            usage_source=u.get("usage_source"))
        _notify_metrics()

    resp, usage = await _forward(
        ANTHROPIC_MSG_URL, new_raw, headers, request, extra_response_headers=extra,
        stream=bool(body.get("stream")), want_usage=True, on_complete=_record,
        fallback=_meta_fallback_for(request, body, meta_gateway.API_ANTHROPIC,
                                    original_model, source, session, effort,
                                    str(req_tier)),
        observer=_cd_obs)
    return resp


# The provider's own idempotency key, from the upstream response headers. It is 1:1
# with the API call (measured: 0 of 5,127 request ids mapped to more than one message
# id across 12,741 rows) and it SURVIVES a resume, a fork and a transcript rotation --
# which is exactly why the event store keys on it rather than on a positional index or
# a content hash. `_HOP_BY_HOP` does not strip any of these, so they are in scope in
# BOTH branches of _forward.
_RID_HEADERS = ("anthropic-request-id", "request-id", "x-request-id")


def _request_id(upstream) -> str | None:
    for h in _RID_HEADERS:
        v = upstream.headers.get(h)
        if v:
            return _sanitize_model(v)  # same charset/length clamp: it reaches storage
    return None


def _is_count(v) -> bool:
    """A real token count: an int that is not a bool (True == 1 in Python)."""
    return isinstance(v, int) and not isinstance(v, bool)


def _reasoning_outside_completion(u: dict) -> int:
    """Reasoning tokens the provider BILLS as output but did NOT put in completion_tokens.

    xAI reports `completion_tokens_details.reasoning_tokens` beside `completion_tokens`
    rather than inside it. Measured live 2026-12-20 (grok-4.7, reasoning_effort=low, on
    both api.grok.com and api.x.ai): prompt 1258, completion 1, reasoning 119, total 1378,
    and xAI's own cost_in_usd_ticks equals completion + reasoning at the $6/M output rate
    to the tick. Reading completion_tokens alone booked 1 output token for a call that
    was billed for 120.

    OpenAI is the opposite: its reasoning tokens are INSIDE completion_tokens, so adding
    them would double-count every o-series call. The two shapes carry the same field
    names; the only thing that separates them is the arithmetic of `total_tokens`:

        total == prompt + completion + reasoning   -> excluded, so add it
        total == prompt + completion               -> included, add nothing

    So this returns the reasoning count ONLY when that equality holds exactly. A missing
    total, a total that fits neither reading, a zero or malformed count (a string, a bool,
    a float, a negative) all return 0: an under-count is the safe side of a guess, and a
    row is never made larger by something this function cannot prove.
    """
    prompt, comp, total = u.get("prompt_tokens"), u.get("completion_tokens"), u.get("total_tokens")
    det = u.get("completion_tokens_details")
    reasoning = det.get("reasoning_tokens") if isinstance(det, dict) else None
    if not (_is_count(prompt) and _is_count(comp) and _is_count(total) and _is_count(reasoning)):
        return 0
    if reasoning > 0 and total == prompt + comp + reasoning:
        return reasoning
    return 0


_PROVIDER_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


def _inference_provider(upstream) -> str | None:
    """Which inference provider served the call, when the upstream says (HF router).

    Only ever used to pick that provider's row in a public price sheet, so it is
    clamped to a slug charset and dropped otherwise -- it reaches stored model ids.
    """
    v = str(upstream.headers.get("x-inference-provider") or "").strip().lower()
    return v if _PROVIDER_SLUG_RE.match(v) else None


def _usage_from_body(u: dict) -> dict:
    """Normalise one provider usage block into the six-way token split we price on.

    Returns ONLY the fields this block actually reported. That is load-bearing for the
    streaming path: Anthropic splits usage across `message_start` (the input side,
    including the cache split) and `message_delta` (the running output count). A
    `message_delta` says nothing about cache reads, so defaulting its cache fields to 0
    and merging would ERASE the 45,702 cache-read tokens `message_start` reported --
    re-pricing the whole call as fresh input at 10x the real rate. Absent means absent.
    """
    out: dict = {}
    # Anthropic: input/output_tokens ; OpenAI: prompt/completion_tokens.
    # `is None` rather than `or`: a genuine 0 is a measured value, and `or` would
    # silently promote it to the next fallback.
    it = u.get("input_tokens")
    if it is None:
        it = u.get("prompt_tokens")
    if it is not None:
        out["input_tokens"] = it
    ot = u.get("output_tokens")
    if ot is None:
        ot = u.get("completion_tokens")
        extra = _reasoning_outside_completion(u)
        if extra:  # only ever > 0 when completion_tokens is a real int
            ot += extra
    if ot is not None:
        out["output_tokens"] = ot
    # Prompt-cache split. Without it every input token is billed as FRESH, and a cache
    # read costs a tenth of fresh input -- so on a Claude Code session, where most input
    # is cache reads, the gateway was computing its (unhedged) dollar figures from a
    # small minority of the real billing shape. Anthropic reports the 5m/1h write
    # breakdown under `cache_creation`; OpenAI reports cached input under
    # prompt_tokens_details.cached_tokens.
    cc = u.get("cache_creation") or {}
    det = u.get("prompt_tokens_details") or {}
    cr = u.get("cache_read_input_tokens")
    if cr is None:
        cr = det.get("cached_tokens")
    if cr is not None:
        out["cache_read"] = cr
    if "ephemeral_1h_input_tokens" in cc:
        out["cache_create_1h"] = cc.get("ephemeral_1h_input_tokens") or 0
    if "ephemeral_5m_input_tokens" in cc:
        out["cache_create_5m"] = cc.get("ephemeral_5m_input_tokens") or 0
    elif u.get("cache_creation_input_tokens") is not None:
        # Older payloads report only the total; treat the remainder as 5m, the cheaper
        # of the two write rates, so an unknown split never OVER-states the bill.
        out["cache_create_5m"] = max(
            0, (u.get("cache_creation_input_tokens") or 0)
            - (cc.get("ephemeral_1h_input_tokens") or 0))
    return out


_SSE_MAX_LINE = 1 << 20   # 1 MB: no legitimate SSE data line approaches this


class _SseUsageSniffer:
    """Reads provider usage out of a Server-Sent-Events stream WITHOUT altering it.

    This is not an optimisation -- it is the difference between the gateway measuring
    anything at all and measuring nothing. Claude Code always streams, and the streaming
    branch previously parsed no usage whatsoever, so every streamed call was stored with
    a character-count guess for `input_tokens` and a hard 0 for output. On the live DB
    that left 76 rows with 4 non-zero outputs and 0 cache reads.

    Anthropic splits usage across two events: `message_start` carries the input side
    (and the message id), `message_delta` carries the running output count -- the LAST
    one wins, because it is cumulative. OpenAI sends a single terminal chunk with a
    top-level `usage` object when `stream_options.include_usage` is set.

    Bytes are forwarded untouched; this only observes. A malformed or truncated stream
    leaves `usage_source` at 'estimate', which excludes the row from every dollar
    figure rather than contributing a half-parsed number.
    """

    __slots__ = ("_buf", "usage", "message_id", "saw_body", "overflowed", "applied_edits",
                 "sentinel", "constrain", "quota")

    def __init__(self, constrain=None, request_headers=None):
        self._buf = b""
        self.usage: dict = {}
        self.message_id = None
        self.saw_body = False
        self.overflowed = False
        # The provider's `context_management.applied_edits`, which rides on the final
        # `message_delta` (not inside `usage`). Observation only, same as the usage reads.
        self.applied_edits: list = []
        # Layer 3's shadow sentinel, or None while it is off (the default). It only READS the
        # text the stream already carries; it has no way to cancel or alter the stream.
        self.sentinel = layers.new_sentinel()
        # The `constrain` layer's shadow grammar observer for THIS request, or None (off, or no grammar
        # declared). Same contract as the sentinel: it only reads text the stream already carries.
        self.constrain = constrain
        # The quota layer's stream watcher, or None while it is off for this request. Observation only.
        self.quota = quota_scheduler.new_waste_watch(request_headers)

    def _watch(self, method: str, *args) -> None:
        """Call one method of the `constrain` observer. A fault is dropped here, so it can never reach the
        usage parsing or the relayed stream (`feed` below resets its buffer on any exception)."""
        try:
            getattr(self.constrain, method)(*args)
        except Exception:
            pass

    def feed(self, chunk: bytes) -> None:
        try:
            self._buf += chunk
            while True:
                nl = self._buf.find(b"\n")
                if nl < 0:
                    # Guard against a pathological single line growing without bound.
                    if len(self._buf) > _SSE_MAX_LINE:
                        self._buf = b""
                        self.overflowed = True
                    return
                line = self._buf[:nl]
                self._buf = self._buf[nl + 1:]
                self._line(line)
        except Exception:
            # Observation must never be able to break the proxied response.
            self._buf = b""

    def _line(self, line: bytes) -> None:
        line = line.strip()
        if not line.startswith(b"data:"):
            return
        payload = line[5:].strip()
        if not payload or payload == b"[DONE]":
            return
        try:
            obj = json.loads(payload.decode("utf-8", "replace"))
        except Exception:
            return
        if not isinstance(obj, dict):
            return
        typ = obj.get("type")
        quota_scheduler.watch_event(self.quota, obj)
        if typ == "message_start":
            msg = obj.get("message") or {}
            if isinstance(msg, dict):
                if msg.get("id"):
                    self.message_id = _sanitize_model(msg.get("id"))
                u = msg.get("usage")
                if isinstance(u, dict):
                    self._merge(_usage_from_body(u))
        elif typ == "message_delta":
            u = obj.get("usage")
            if isinstance(u, dict):
                # message_delta.usage.output_tokens is CUMULATIVE, so the last one wins.
                self._merge(_usage_from_body(u))
            edits = layers.extract_applied_edits(obj)
            if edits:
                self.applied_edits = edits
        elif typ == "content_block_start":
            # Only plain text and thinking are analysable. Any other block (tool_use above
            # all) means the response is not safe to reason about cutting.
            if self.sentinel is not None:
                cb = obj.get("content_block")
                if not (isinstance(cb, dict)
                        and cb.get("type") in ("text", "thinking", "redacted_thinking")):
                    self.sentinel.note_unsafe_block()
            if self.constrain is not None:
                cb = obj.get("content_block")
                if not (isinstance(cb, dict)
                        and cb.get("type") in ("text", "thinking", "redacted_thinking")):
                    self._watch("note_unsafe_block")
        elif typ == "content_block_delta":
            if self.sentinel is not None or self.constrain is not None:
                d = obj.get("delta")
                if isinstance(d, dict) and d.get("type") == "text_delta" \
                        and isinstance(d.get("text"), str):
                    if self.sentinel is not None:
                        self.sentinel.feed(d["text"])
                    if self.constrain is not None:
                        self._watch("feed", d["text"])
        elif typ == "message_stop":
            if self.sentinel is not None:
                self.sentinel.mark_complete()
            if self.constrain is not None:
                self._watch("mark_complete")
        else:
            # OpenAI terminal chunk: {..., "usage": {...}} with no Anthropic `type`.
            u = obj.get("usage")
            if isinstance(u, dict):
                self._merge(_usage_from_body(u))
            if obj.get("id") and not self.message_id:
                self.message_id = _sanitize_model(obj.get("id"))

    def _merge(self, u: dict) -> None:
        # `u` carries only the fields this event actually reported (see
        # _usage_from_body), so a later event can never blank an earlier one's counts.
        for k, v in u.items():
            if v is None:
                continue
            if k == "output_tokens":
                # message_delta.usage.output_tokens is CUMULATIVE. max() is both
                # correct and immune to events arriving out of order.
                self.usage[k] = max(int(v or 0), int(self.usage.get(k) or 0))
            else:
                self.usage[k] = v
            self.saw_body = True


async def _try_fallback(fallback):
    """Run a quota-fallback callback. It returns a forwarded response or None; a callback
    that raises must not cost the caller the answer they already have, so it is treated
    as "declined" and logged."""
    try:
        return await fallback()
    except Exception:
        logging.getLogger("cheaper.meta").warning("meta fallback failed", exc_info=True)
        return None


def _upstream_unavailable(exc, usage, fire, extra_response_headers, want_usage):
    """The provider never answered: connection refused, DNS, TLS, a timeout, or a connection
    dropped before the first response byte (readiness gap G04).

    Without this the exception left `_forward` with nobody to catch it, so the harness saw a bare
    500 from the gateway (no JSON, nothing a client retries on sensibly) and the failed call left
    no ledger row. Now the caller gets a provider-shaped error it already knows how to handle:
    502 for "could not connect", 504 for a timeout, both 5xx so the SDKs retry them, with an
    `x-cheaper-upstream-error` header saying which. The same shape serves the Anthropic and the
    OpenAI-compatible routes (`error.type`/`error.message` are read by both).

    The failure is written to the ledger as a non-2xx row, which is COUNTED, NEVER PRICED
    (`row_is_priceable`). The message names only the kind of failure: the exception text can carry
    a URL or a host, and nothing from the caller's request is echoed back."""
    timeout = isinstance(exc, httpx.TimeoutException)
    status = 504 if timeout else 502
    kind = "timeout" if timeout else "connect"
    logging.getLogger("cheaper.upstream").warning("upstream %s failure (%s)", kind, type(exc).__name__)
    usage["status"] = status
    usage["usage_source"] = "estimate"
    fire()
    out_headers = dict(extra_response_headers or {})
    out_headers["x-cheaper-upstream-error"] = kind
    resp = JSONResponse(
        {"type": "error",
         "error": {"type": "api_error",
                   "message": ("Cheaper's gateway is running, but the upstream provider did not answer "
                               + ("in time" if timeout else "(the connection failed)")
                               + ". Nothing was lost on your side: retry, or unset ANTHROPIC_BASE_URL / "
                               "your OpenAI base URL to bypass the gateway.")}},
        status_code=status, headers=out_headers)
    return (resp, usage) if want_usage else resp


async def _forward(url, raw, headers, request, extra_response_headers=None,
                   stream=False, want_usage=False, on_complete=None, fallback=None,
                   observer=None, fail_open=True, query=True):
    """Proxy one call upstream.

    `on_complete(usage)` is invoked EXACTLY ONCE with the final usage dict. For a
    buffered response that is before returning; for a streamed one it is after the last
    byte has been relayed -- which is the only moment the token counts exist. The
    callers used to record immediately, so every streamed call was written with an
    empty usage dict no matter what the provider reported.

    `fallback` (optional async callable returning a forwarded response or None) is tried
    ONCE, before a single byte is relayed, when the upstream status is a quota signal.
    The original call is then neither recorded nor returned.
    """
    usage: dict = {}
    fired = False

    def _fire():
        nonlocal fired
        if fired or on_complete is None:
            return
        fired = True
        try:
            on_complete(usage)
        except Exception:
            pass  # metrics must never break the proxied response

    # Built before the send is marked: a request that cannot be built was never sent.
    req = _client.build_request("POST", _with_query(url, request) if query else url,
                                headers=_as_sent(headers, request), content=raw)
    _mark_sent()
    if stream:
        try:
            upstream = await _client.send(req, stream=True)
        except httpx.HTTPError as exc:
            if not fail_open:
                raise
            return _upstream_unavailable(exc, usage, _fire, extra_response_headers, want_usage)
        if fallback is not None and META_GW.is_quota_signal(upstream.status_code,
                                                            upstream.headers):
            alt = await _try_fallback(fallback)
            if alt is not None:
                await upstream.aclose()
                return alt
        usage["status"] = upstream.status_code
        usage["request_id"] = _request_id(upstream)
        quota_scheduler.note_response(usage, upstream.headers, request.headers)
        usage["inference_provider"] = _inference_provider(upstream)
        usage["usage_source"] = "estimate"
        resp_headers = {k: v for k, v in upstream.headers.items()
                        if k.lower() not in _HOP_BY_HOP}
        if extra_response_headers:
            resp_headers.update(extra_response_headers)

        sniffer = _SseUsageSniffer(constrain=observer, request_headers=request.headers)

        async def body_iter():
            try:
                async for chunk in upstream.aiter_raw():
                    sniffer.feed(chunk)
                    yield chunk
            finally:
                # Runs on normal completion AND on client disconnect (GeneratorExit),
                # so a cancelled request still books whatever the provider had already
                # reported instead of vanishing from the ledger.
                try:
                    await upstream.aclose()
                except Exception:
                    pass
                if sniffer.saw_body:
                    usage.update(sniffer.usage)
                    usage["usage_source"] = "body"
                if sniffer.message_id:
                    usage["message_id"] = sniffer.message_id
                if sniffer.applied_edits:
                    usage["applied_edits"] = sniffer.applied_edits
                if sniffer.sentinel is not None:
                    usage["shadow_terminate"] = sniffer.sentinel.result(usage.get("output_tokens"))
                if sniffer.constrain is not None:
                    try:
                        usage["constrain_shadow"] = sniffer.constrain.result(usage.get("output_tokens"))
                    except Exception:
                        pass
                quota_scheduler.finish_waste_watch(usage, sniffer.quota)
                _fire()

        resp = StreamingResponse(body_iter(), status_code=upstream.status_code,
                                 headers=resp_headers,
                                 media_type=upstream.headers.get("content-type"))
        return (resp, usage) if want_usage else resp

    try:
        upstream = await _client.send(req)
    except httpx.HTTPError as exc:
        if not fail_open:
            raise
        return _upstream_unavailable(exc, usage, _fire, extra_response_headers, want_usage)
    if fallback is not None and META_GW.is_quota_signal(upstream.status_code,
                                                        upstream.headers):
        alt = await _try_fallback(fallback)
        if alt is not None:
            return alt
    usage["status"] = upstream.status_code
    usage["request_id"] = _request_id(upstream)
    quota_scheduler.note_response(usage, upstream.headers, request.headers)
    usage["inference_provider"] = _inference_provider(upstream)
    usage["usage_source"] = "estimate"
    if want_usage:
        try:
            parsed = json.loads(upstream.content)
            u = (parsed.get("usage") or {}) if isinstance(parsed, dict) else {}
            if isinstance(parsed, dict) and parsed.get("id"):
                usage["message_id"] = _sanitize_model(parsed.get("id"))
            edits = layers.extract_applied_edits(parsed)
            if edits:
                usage["applied_edits"] = edits
            if u:
                usage.update(_usage_from_body(u))
                # 'body' only when the provider actually reported a token count. A
                # present-but-empty usage object is not a measurement.
                if u.get("input_tokens") is not None or u.get("output_tokens") is not None \
                        or u.get("prompt_tokens") is not None or u.get("completion_tokens") is not None:
                    usage["usage_source"] = "body"
        except Exception:
            pass
    resp_headers = _answer_headers(upstream)
    if extra_response_headers:
        resp_headers.update(extra_response_headers)
    resp = Response(content=upstream.content, status_code=upstream.status_code,
                    headers=resp_headers,
                    media_type=upstream.headers.get("content-type"))
    _fire()
    return (resp, usage) if want_usage else resp


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    return await _or_original(OPENAI_CHAT_URL, request, lambda: _routed_chat(request))


async def _routed_chat(request: Request):
    """OpenAI-compatible front-end. Same routing logic, but resolves the chosen tier
    to an OpenAI model id and forwards to the OpenAI upstream — so any tool that lets
    you set an OpenAI base URL (Codex, Cursor, Copilot, OpenCode, …) routes too."""
    raw = await request.body()
    headers = _fwd_headers(request)
    source = _sanitize_source((request.headers.get("x-cheaper-source")
              or request.headers.get("user-agent", "")[:52])) + f" ({OPENAI_COMPAT_FAMILY})"
    # x-cheaper-session was retired: session attribution now comes from the
    # provider-request-id join plus the sessionId read from inside the transcript
    # record, not a client-supplied header. Do not re-add it.
    session = request.headers.get("x-session-id") or ""

    if request.headers.get("x-router-bypass", "").lower() in ("1", "true", "yes"):
        return await _relay(OPENAI_CHAT_URL, request)
    try:
        body = json.loads(raw)
    except Exception:
        return await _relay(OPENAI_CHAT_URL, request)
    conversation_plan.begin(body, request.headers)

    original_model = _sanitize_model(body.get("model"))
    if META_GW.enabled and fingerprints_meta.resolve_meta_model(body.get("model")):
        # See the same block in messages(): a Meta-named request never enters decide().
        mroute = decide_meta(body, CFG, provider_health=META_GW.health_view(),
                             usable=META_GW.usable(meta_gateway.API_OPENAI_CHAT))
        if mroute.tier is None:
            return await _relay(OPENAI_CHAT_URL, request)
        resp, _usage = await _forward_meta(
            request, body, mroute, meta_gateway.API_OPENAI_CHAT, original_model,
            source.rsplit(" (", 1)[0], session, _extract_effort(body), "",
            fallback=False)
        return resp
    if OPENAI_COMPAT_FAMILY == fingerprints_kimi.FAMILY:
        # Kimi: no tiered map, so neither `_account_model_map` (its discovery intersection
        # assumes one) nor `decide` (it indexes `model_map[tier]`). `decide_kimi` raises
        # DeprecationError for any K2-series id: answer it with its own clean 410 and do
        # not forward or fall back (the series is closed to new accounts and retiring).
        # The caller's own key goes upstream untouched, as on every route here.
        try:
            decision = fingerprints_kimi.decide_kimi(body, CFG)
        except fingerprints_kimi.DeprecationError as err:
            # COUNTED, NEVER PRICED (owner, 2026-12-20: "Count 410s"). Status 410 is outside
            # 2xx, so metrics.row_is_priceable() excludes the row from every dollar figure
            # ("non_2xx"); the tokens are NULL because no upstream was called, and no model
            # was served, so the model column carries the id the caller asked for. A
            # metrics failure must never turn the refusal into a 500.
            try:
                METRICS.record(
                    tier="passthrough", model=str(original_model),
                    original_model=str(original_model), requested_tier="",
                    reason=str(err), source=source, in_tokens=None, out_tokens=None,
                    status=err.http_status, requested_effort=_extract_effort(body),
                    session=session)
                _notify_metrics()
            except Exception:
                pass
            return JSONResponse(err.to_error_body(), status_code=err.http_status)
    elif OPENAI_COMPAT_FAMILY == fingerprints_qwen.VENDOR:
        # Qwen: `decide_qwen` picks the model; what else it computes is NOT acted on here.
        #   * effort is EMITTED in the decision and never written into the request;
        #   * the provider it names is advisory: this gateway forwards to ONE upstream
        #     (OPENAI_UPSTREAM_URL), so the price comparison cannot dial a different host;
        #   * no Coding Plan context, live quotes or retry number reach it yet, so it prices
        #     from the bundled spec table on the metered route at attempt 0 -- which also
        #     means it cannot return `refused` today; the branch is for the day it can.
        # A refused route is never forwarded. A passthrough keeps the caller's own model.
        qroute = decide_qwen(body, CFG)
        if qroute.refused:
            return JSONResponse(status_code=403, content={"error": {
                "type": "cheaper_route_refused", "message": qroute.reason[:300]}})
        decision = qroute.decision
        if decision.tier is not None:
            decision.model = QWEN_MODEL_MAP.get(decision.model, decision.model)
    elif OPENAI_COMPAT_FAMILY == fingerprints_gemini.FAMILY:
        # Gemini: `decide_gemini` picks the model; what else it computes is NOT acted on here.
        #   * effort is EMITTED in the decision and never written into the request (the wire
        #     field and its top level, `xhigh`, are unverified for the OpenAI-compatible host),
        #     so the caller's own effort stands;
        #   * a 400 naming THINKING_LEVEL_XHIGH, the Orchestrator handoff 400 and the
        #     over-512K context move are not observed: no retry runs and GEMINI_STATE only
        #     changes if a caller of `retry_without_xhigh` records one;
        #   * no task class, token estimate or Carbon weekly meter reaches it.
        # A passthrough (tier None) keeps the caller's own model and is never renamed.
        decision = fingerprints_gemini.decide_gemini(body, CFG, GEMINI_CTX)
        if decision.tier is not None:
            decision.model = GEMINI_MODEL_MAP.get(decision.model, decision.model)
    else:
        openai_models = await _account_model_map(
            OPENAI_COMPAT_FAMILY, OPENAI_MODELS, OPENAI_PINNED, headers,
            f"{OPENAI_UPSTREAM}/v1/models",
        )
        openai_models = _serve_cap(openai_models)
        # The OpenAI / DeepSeek fingerprints classify only when this route really serves that
        # vendor; xai / mistral keep the Claude vocabulary they were always routed on. (DeepSeek's
        # patterns are copies of Claude's, so its tier choice is unchanged; the rung and effort
        # labels are what it adds.)
        decision = (_namespace_passthrough(body.get("model")) if _namespaced(body.get("model"))
                    else decide(body, CFG, models=openai_models,
                                vendor=(OPENAI_COMPAT_FAMILY
                                        if OPENAI_COMPAT_FAMILY in ("openai", "deepseek") else None)))
    body["model"] = decision.model
    # MEASURED BEFORE ANY INJECTION. `requested_effort` is what the CALLER asked for; if the
    # gateway's own advice were folded in first, the ledger would report Cheaper's choice as
    # the user's request and the effort columns would stop measuring anything.
    effort = _extract_effort(body)
    extra = {
        "x-router-tier": decision.tier or "passthrough",
        "x-router-model": decision.model,
        "x-router-original-model": str(original_model),
        "x-router-reason": decision.reason[:300],
    }
    # Reasoning-effort advice for the xai route only. Off unless ROUTER_GROK_EFFORT_ROUTING is
    # set, never overwrites an effort the caller wrote, and never touches a passthrough. See
    # fingerprints_grok.inject_effort for every guard.
    if OPENAI_COMPAT_FAMILY == fingerprints_grok.FAMILY:
        body, advice, applied = fingerprints_grok.inject_effort(
            body, served_model=decision.model, tier=decision.tier, cfg=CFG,
            enabled=GROK_EFFORT_ROUTING, allow_upgrade=CFG.allow_upgrade_above_requested)
        if applied:
            extra["x-router-effort"] = str(advice.effort)
    new_raw = json.dumps(body).encode()
    # Phase A learning loop (see messages()): record-only, off by default, never raises.
    _learn_done = learning_store.observe_request(
        body, family=OPENAI_COMPAT_FAMILY, session=attribution.session_key(request.headers),
        model=decision.model,
        tier=decision.tier, effort=effort)

    def _record(u: dict) -> None:
        _learn_done(u)
        METRICS.record(
            tier=decision.tier or "passthrough", model=decision.model,
            original_model=str(original_model),
            requested_tier="", reason=decision.reason, source=source,
            in_tokens=u.get("input_tokens"),
            cache_read=u.get("cache_read") or 0,
            cache_create_5m=u.get("cache_create_5m") or 0,
            cache_create_1h=u.get("cache_create_1h") or 0,
            out_tokens=u.get("output_tokens"), status=u.get("status", 0),
            requested_effort=effort, session=session,
            request_id=u.get("request_id"), message_id=u.get("message_id"),
            usage_source=u.get("usage_source"))
        _notify_metrics()

    resp, usage = await _forward(
        OPENAI_CHAT_URL, new_raw, headers, request, extra_response_headers=extra,
        stream=bool(body.get("stream")), want_usage=True, on_complete=_record,
        fallback=_meta_fallback_for(request, body, meta_gateway.API_OPENAI_CHAT,
                                    original_model, source.rsplit(" (", 1)[0], session,
                                    effort, ""))
    return resp


# ===========================================================================
# Provider mounts -- OpenRouter, Hugging Face (Inference Providers router), TGI
# ===========================================================================
#
# One mount per provider, each with its OWN catch-all, so a credential only ever goes
# to the upstream its client named. The global `/{path}` catch-all always targets the
# Anthropic upstream; an OpenRouter or HF client pointed at it would have sent its key
# to api.anthropic.com on its first `GET /v1/models`.
#
# Point an OpenAI-compatible client at:
#     http://localhost:8787/openrouter/v1     (OpenRouter, `vendor/model` ids)
#     http://localhost:8787/hf/v1             (router.huggingface.co, `org/model[:provider]`)
#     http://localhost:8787/tgi/v1            (CHEAPER_TGI_URL, e.g. http://host:8080/v1)
#
# KEYS: the client's own `Authorization` header is forwarded, exactly as on the other
# routes. The gateway does NOT inject a key from its own environment: `/v1/*`-style
# routes are unauthenticated on loopback, so a web page could POST here, and a
# server-side key would let it spend the user's money.
#
# ROUTING: passthrough by default -- a call Cheaper did not route claims no savings.
# OpenRouter routing is opt-in per vendor (CHEAPER_OPENROUTER_ROUTE_VENDORS, e.g.
# `anthropic,openai`), and even then only lands on a target that is (a) a real slug in
# OpenRouter's own list, (b) priced from the same reviewed catalog as the requested
# model, and (c) no more expensive than it. HF and TGI are never routed.
#
# ROWS: stored as `openrouter:<id>` / `hf:<id>` / `tgi:<id>`, so provider and model stay
# separable in every reader, and pricing goes through provider_prices.py.

PROVIDER_UPSTREAMS = {
    "openrouter": os.environ.get("CHEAPER_OPENROUTER_URL",
                                 "https://openrouter.ai/api/v1").rstrip("/"),
    "hf": os.environ.get("CHEAPER_HF_URL", "https://router.huggingface.co/v1").rstrip("/"),
    "tgi": os.environ.get("CHEAPER_TGI_URL", "").rstrip("/"),
    # Your own machine (Ollama http://localhost:11434/v1, LM Studio, llama.cpp, vLLM).
    # Unset -> the mount answers 503; it never guesses a port.
    "local": os.environ.get("CHEAPER_LOCAL_URL", "").rstrip("/"),
}
PROVIDER_LIST_URLS = {
    "openrouter": os.environ.get("CHEAPER_OPENROUTER_MODELS_URL",
                                 provider_prices.DEFAULT_LIST_URLS["openrouter"]),
    "hf": os.environ.get("CHEAPER_HF_MODELS_URL", provider_prices.DEFAULT_LIST_URLS["hf"]),
}
OPENROUTER_ROUTE_VENDORS = frozenset(
    v.strip().lower() for v in os.environ.get("CHEAPER_OPENROUTER_ROUTE_VENDORS", "").split(",")
    if v.strip())
# #5/#6: an OPERATOR-CHOSEN OpenRouter model (often a `:free` SKU) for requests the
# classifier finds no escalation or moderate signal in. Cross-vendor by design, which is
# why it is a separate, explicit opt-in and never on by default -- the vendor guard's
# position ("a request naming vendor X is never answered by vendor Y") still holds for
# everyone who has not named a low-stakes model themselves.
OPENROUTER_LOW_STAKES_MODEL = os.environ.get("CHEAPER_OPENROUTER_LOW_STAKES_MODEL", "").strip()
# #15: pin an unpinned HF model to the cheapest live provider in today's price sheet.
HF_CHEAPEST_PROVIDER = os.environ.get("CHEAPER_HF_CHEAPEST_PROVIDER", "").lower() in (
    "1", "true", "yes")
_PRICE_REFRESH_RETRY_S = 900.0
_price_refresh_state: dict[str, float] = {}


def _provider_refresh_disabled() -> bool:
    return os.environ.get("CHEAPER_PROVIDER_PRICES_DISABLE_REFRESH", "").lower() in (
        "1", "true", "yes")


def _ensure_provider_sheet(provider: str) -> None:
    """Snapshot today's public price list in the background, at most once per window.

    Never awaited on the request path: a call that arrives before the snapshot exists
    is recorded now and priced at read time from the snapshot for its own day, or
    stays unpriced if no snapshot that old ever lands. Never a guess.
    """
    if provider not in provider_prices.PRICED_PROVIDERS or _provider_refresh_disabled():
        return
    day = pricing.today_utc()
    if day in provider_prices._snapshot_days(provider):
        return
    loop = asyncio.get_running_loop()
    now = loop.time()
    if now - _price_refresh_state.get(provider, -1e18) < _PRICE_REFRESH_RETRY_S:
        return
    _price_refresh_state[provider] = now

    async def run():
        try:
            await provider_prices.refresh_snapshot(
                _client, provider, PROVIDER_LIST_URLS[provider], day)
        except Exception:
            pass  # stays unpriced; retried after _PRICE_REFRESH_RETRY_S

    loop.create_task(run())


def _openrouter_slug(vendor: str, target: str) -> str | None:
    """The EXACT OpenRouter id for a bare catalog target, from OpenRouter's own list.

    OpenRouter spells Anthropic versions with dots (`anthropic/claude-haiku-4.5`) where
    the catalog uses dashes, so the id is looked up, never constructed. Variant SKUs
    (`:batch`, `:free`) are never a routing target.
    """
    want = pricing.canonical(target)
    _, models = provider_prices.load_sheet("openrouter", pricing.today_utc())
    for oid in sorted(models):
        v, slash, rest = oid.partition("/")
        if not slash or v != vendor or ":" in rest:
            continue
        if pricing.canonical(rest) == want:
            return oid
    return None


def _provider_decision(provider: str, body: dict) -> Decision:
    model = str(body.get("model") or "")

    def through(why: str) -> Decision:
        return Decision(tier=None, model=model, reason=f"{provider}: {why} -- passthrough")

    if provider == "hf" and HF_CHEAPEST_PROVIDER:
        head, slash_, last = model.rpartition("/")
        name, colon, suffix = last.partition(":")
        if not colon or suffix.lower() == "cheapest":
            prov = provider_prices.cheapest_hf_provider(f"{head}{slash_}{name}",
                                                        pricing.today_utc())
            if prov:
                # The model is unchanged; only WHO serves it is pinned. The unpinned
                # request has no single price (providers differ), so there is no
                # counterfactual to subtract: recorded as a passthrough, no saving
                # claimed, even though the bill is genuinely the lowest listed.
                return Decision(tier=None, model=f"{head}{slash_}{name}:{prov}",
                                reason=f"hf: pinned to the cheapest live provider "
                                       f"'{prov}' in today's price sheet -- no saving claimed")
    if provider != "openrouter":
        return through("Cheaper does not route on this provider")
    low = _low_stakes_decision(body)
    if low is not None:
        return low
    vendor, slash, rest = model.lower().partition("/")
    if not slash or vendor not in OPENROUTER_ROUTE_VENDORS:
        return through(f"routing not enabled for vendor '{vendor or '?'}' "
                       "(CHEAPER_OPENROUTER_ROUTE_VENDORS)")
    if ":" in rest:
        return through("variant SKU is never substituted")
    if vendor not in pricing.ROUTE_TARGETS:
        return through(f"no reviewed route map for vendor '{vendor}'")
    req_entry = pricing.resolve_model(model)
    if req_entry is None or req_entry.get("priceSource"):
        return through("requested model is not in the reviewed catalog")
    models = _current_model_defaults(vendor, dict(pricing.ROUTE_TARGETS[vendor]), set())
    d = decide(body, CFG, models=models)
    if d.tier is None:
        return Decision(tier=None, model=model, reason=f"openrouter: {d.reason}")
    if pricing.same_model(d.model, model):
        return Decision(tier=d.tier, model=model, reason=d.reason)
    slug = _openrouter_slug(vendor, d.model)
    if not slug:
        return through(f"target '{d.model}' has no OpenRouter slug in today's price sheet")
    req_cost = pricing.cost_of_model(model, in_tok=1_000_000, out_tok=1_000_000)
    tgt_entry = pricing.resolve_model(f"openrouter:{slug}")
    tgt_cost = pricing.cost_of_model(f"openrouter:{slug}", in_tok=1_000_000,
                                     out_tok=1_000_000)
    if (tgt_entry is None or tgt_entry.get("priceSource") or req_cost is None
            or tgt_cost is None or tgt_cost > req_cost):
        return through(f"target '{slug}' is not provably cheaper on the reviewed catalog")
    return Decision(tier=d.tier, model=slug, reason=f"{d.reason}; openrouter slug {slug}")


def _low_stakes_decision(body: dict) -> Decision | None:
    """Send an evidently simple OpenRouter request to the operator's low-stakes model.

    Every condition must hold, or this returns None and ordinary handling continues:
      * CHEAPER_OPENROUTER_LOW_STAKES_MODEL is set and is listed in today's sheet;
      * the classifier found NO hard signal and too few moderate ones (haiku band);
      * the requested model has a published price (catalog or sheet) -- otherwise there
        is no counterfactual and no saving could be claimed honestly;
      * the target is no more expensive than the requested model on a fixed basket.
    """
    target = OPENROUTER_LOW_STAKES_MODEL
    model = str(body.get("model") or "")
    if not target or not model or model.lower() == target.lower():
        return None
    from router import _content_tier  # the same classifier decide() uses
    tier, _reason, hard = _content_tier(routable_text(body), CFG)
    if hard or tier != "haiku":
        return None
    _, sheet = provider_prices.load_sheet("openrouter", pricing.today_utc())
    if target.lower() not in sheet:
        return None
    basket = dict(in_tok=1_000_000, out_tok=1_000_000)
    req_cost = pricing.cost_of_model(f"openrouter:{model}", **basket)
    tgt_cost = pricing.cost_of_model(f"openrouter:{target}", **basket)
    if req_cost is None or tgt_cost is None or tgt_cost > req_cost:
        return None
    return Decision(tier="haiku", model=target,
                    reason=f"low-stakes request (no escalation or moderate signal); "
                           f"operator-chosen low-stakes model {target}")


def _served_marked(provider: str, model: str, usage: dict) -> str:
    """The stored id: provider-qualified, and for HF the serving provider when known."""
    m = str(model or "")
    served_by = usage.get("inference_provider")
    if provider == "hf" and served_by:
        head, slash, last = m.rpartition("/")
        name, colon, suffix = last.partition(":")
        # Unpinned, or pinned only to a selection POLICY: HF chose the provider, and
        # its header names which one -- the only thing that decides the price.
        if not colon or suffix.lower() in ("fastest", "cheapest", "preferred"):
            m = f"{head}{slash}{name}:{served_by}"
    return provider_prices.mark(provider, _sanitize_model(m))


async def _provider_call(provider: str, request: Request, kind: str):
    url = f"{PROVIDER_UPSTREAMS.get(provider)}/{kind}"
    return await _or_original(url, request, lambda: _routed_provider(provider, request, kind))


async def _routed_provider(provider: str, request: Request, kind: str):
    base = PROVIDER_UPSTREAMS.get(provider) or ""
    if not base:
        return JSONResponse(
            {"error": {"type": "provider_not_configured",
                       "message": f"set CHEAPER_{provider.upper()}_URL to use /{provider}/v1"}},
            status_code=503)
    url = f"{base}/{kind}"
    raw = await request.body()
    headers = _fwd_headers(request)
    source = _sanitize_source((request.headers.get("x-cheaper-source")
                               or request.headers.get("user-agent", "")[:48])) + f" ({provider})"
    session = request.headers.get("x-session-id") or ""
    _ensure_provider_sheet(provider)

    if request.headers.get("x-router-bypass", "").lower() in ("1", "true", "yes"):
        return await _relay(url, request)
    try:
        body = json.loads(raw)
        if not isinstance(body, dict):
            raise ValueError
    except Exception:
        return await _relay(url, request)

    original_model = _sanitize_model(body.get("model"))
    req_tier = requested_tier(body, CFG)
    decision = _provider_decision(provider, body)
    if decision.model != body.get("model"):
        body["model"] = decision.model
        new_raw = json.dumps(body).encode()
    else:
        new_raw = raw  # untouched bytes: a passthrough must not reserialise the body
    extra = {
        "x-router-tier": decision.tier or "passthrough",
        "x-router-model": decision.model,
        "x-router-original-model": str(original_model),
        "x-router-reason": decision.reason[:300],
        "x-router-provider": provider,
    }
    effort = _extract_effort(body)

    def _record(u: dict) -> None:
        served = _served_marked(provider, decision.model, u)
        # A passthrough records the SAME id on both sides: Cheaper changed nothing, so
        # there is no counterfactual and no saving to claim -- even when HF picked the
        # serving provider.
        original = served if decision.tier is None or decision.model == original_model \
            else provider_prices.mark(provider, original_model)
        METRICS.record(
            tier=decision.tier or "passthrough", model=served,
            original_model=original, requested_tier=str(req_tier),
            reason=decision.reason, source=source,
            in_tokens=u.get("input_tokens"),
            cache_read=u.get("cache_read") or 0,
            cache_create_5m=u.get("cache_create_5m") or 0,
            cache_create_1h=u.get("cache_create_1h") or 0,
            out_tokens=u.get("output_tokens"), status=u.get("status", 0),
            requested_effort=effort, session=session,
            request_id=u.get("request_id"), message_id=u.get("message_id"),
            usage_source=u.get("usage_source"))
        _notify_metrics()

    resp, _usage = await _forward(url, new_raw, headers, request,
                                  extra_response_headers=extra,
                                  stream=bool(body.get("stream")), want_usage=True,
                                  on_complete=_record)
    return resp


async def _provider_passthrough(provider: str, path: str, request: Request):
    base = PROVIDER_UPSTREAMS.get(provider) or ""
    if not base:
        return JSONResponse(
            {"error": {"type": "provider_not_configured",
                       "message": f"set CHEAPER_{provider.upper()}_URL to use /{provider}/v1"}},
            status_code=503)
    return await _relay(f"{base}/{path}", request)


def _register_provider_routes(provider: str) -> None:
    async def chat(request: Request):
        return await _provider_call(provider, request, "chat/completions")

    app.add_api_route(f"/{provider}/v1/chat/completions", chat, methods=["POST"],
                      name=f"{provider}_chat_completions")
    if provider == "openrouter":
        # OpenRouter's Anthropic-compatible Messages endpoint, for Claude Code in
        # bring-your-own-model mode. Not verified against the live API in this change.
        async def msgs(request: Request):
            return await _provider_call(provider, request, "messages")

        app.add_api_route("/openrouter/v1/messages", msgs, methods=["POST"],
                          name="openrouter_messages")

    async def rest(path: str, request: Request):
        return await _provider_passthrough(provider, path, request)

    # HEAD is named: without it the catch-all takes it, and this provider's key goes to Anthropic (FR-071).
    app.add_api_route(f"/{provider}/v1/{{path:path}}", rest,
                      methods=["GET", "HEAD", "POST", "DELETE", "PUT", "PATCH"],
                      name=f"{provider}_passthrough")


for _prov in provider_prices.PROVIDERS:
    _register_provider_routes(_prov)


# ===========================================================================
# /api/v1 — the reporting + export namespace
# ===========================================================================
#
# DECLARED BEFORE the `/{path:path}` catch-all below, because route order decides:
# FastAPI matches in registration order, and the catch-all would otherwise proxy every
# one of these to api.anthropic.com.
#
# EVERY route here takes `dependencies=[Depends(require_token)]`. These serve the
# user's complete per-call AI-usage record — the most sensitive file the product owns —
# and `tests/test_auth.py::test_every_data_route_declares_the_dependency` asserts it
# structurally, so a new route that forgets the gate fails the suite the moment it is
# written rather than the moment it is exploited.
#
# All the numbers come from reporting.py, which prices every row exactly once through
# store.derive_row. These endpoints therefore cannot disagree with each other, and none
# of them ever adds a `measured` figure to an `estimated` one.

def _api_envelope(f: dict, unified: dict) -> dict:
    """What every /api/v1 response carries so it is reproducible from itself."""
    return {
        "filters": reporting.echo_filters(f),
        "catalog": {"as_of": pricing_as_of(), "digest": store.catalog_digest()},
        "read": unified["read_stats"],
        "fold": unified["fold_stats"],
        "gateway": {"rows": unified["gateway_total"],
                    "truncated": unified["gateway_truncated"],
                    "excluded": unified["gateway_excluded"]},
        "code_sha": CODE_SHA,
    }


# Every report reads the whole event store, so they run one at a time and share one load.
REPORTS = report_runner.ReportRunner()


def _report_rows() -> dict:
    """``reporting.unified_rows`` through the runner. Call only from inside ``REPORTS.run``."""
    return REPORTS.rows(lambda: reporting.unified_rows(METRICS))


@app.exception_handler(report_runner.ReportsBusy)
async def _reports_busy(_request: Request, _exc: report_runner.ReportsBusy):
    return JSONResponse({"error": "reports_busy"}, status_code=503, headers={"Retry-After": "30"})


def pricing_as_of():
    try:
        from pricing import CATALOG_AS_OF
        return CATALOG_AS_OF
    except Exception:
        return None


@app.get("/api/v1/logs", dependencies=[Depends(require_token)])
async def api_logs(request: Request):
    """Keyset-paged fold rows.

    Keyset, not offset: offset degrades linearly AND skips or duplicates rows when new
    traffic lands mid-scroll. The count is capped at 20,000 and reported as "20000+" —
    an honest cap beats a wrong exact number.

    `basis` (measured/estimated) and `grain` (call/chat) are NON-HIDEABLE on every row,
    together with `unpriced_reason`, so a row that makes no dollar claim says so instead
    of rendering as $0.00.
    """
    qp = request.query_params

    def work():
        f = reporting.parse_filters(qp)
        u = _report_rows()
        views = reporting.matching_views(u["rows"], f)
        page = reporting.keyset_page(views, f["cursor"], f["limit"], f["sort"])
        rows = page["rows"]
        if _wants_brand(qp):
            # include=brand: the same rows plus exactly one new key, derived at read time.
            side = u.get("gateway_side") or {}
            rows = [dict(v, brand=brand.row_brand(
                harness_field=v.get("harness"), source=v.get("source"), status=v.get("status"),
                requested=v.get("requested") or v.get("base"), served=v.get("served"),
                requested_effort=(side.get(v.get("id")) or {}).get("effort"),
                gateway=(v.get("prov") == "gateway"))) for v in rows]
        out = {
            "rows": rows,
            "next_cursor": page["next_cursor"],
            "has_more": page["has_more"],
            "count": reporting.honest_count(len(views)),
            "count_capped": len(views) > reporting.COUNT_CAP,
            "grain": "call",
        }
        out.update(_api_envelope(f, u))
        return out

    return JSONResponse(await REPORTS.run(work))


@app.get("/api/v1/reports/periods", dependencies=[Depends(require_token)])
async def api_report_periods(request: Request):
    """The DISJOINT ladder — Today · Earlier this week · … · Before this year.

    These PARTITION history, so they sum to lifetime. The old nested "since" ladder did
    not, which is why six rows with a Saved column could be added to six times today.
    Each row carries `measured` and `estimated` SEPARATELY, its `labels`, its `notes`
    and the literal printed local bounds.
    """
    qp = request.query_params

    def work():
        f = reporting.parse_filters(qp)
        u = _report_rows()
        rows = reporting.filtered_rows(u["rows"], f, apply_window=False)
        st = store.load_state()
        out = {"tz": str(periods_zone(f["tz"])),
               "periods": reporting.report_periods(rows, f["tz"], state=st),
               # Computed as ONE window over the whole range, NOT as a sum of the ladder
               # rows, so a bug in the ladder shows up as a disagreement with the total
               # instead of being reproduced inside it.
               "lifetime": reporting.lifetime_window(rows, f["tz"], state=st),
               # The frozen chat-grain store: a THIRD visual state, never an addend to
               # either basis. Chat grain and call grain are not commensurable.
               "legacy": reporting.legacy_block(),
               # Period-over-period, with `events` on both sides so a 400% jump on three
               # events reads as noise.
               "comparisons": reporting.report_comparisons(rows, f["tz"], state=st),
               "coverage": reporting.coverage_label(st),
               "grain": "call"}
        out.update(_api_envelope(f, u))
        return out

    return JSONResponse(await REPORTS.run(work))


def periods_zone(tz):
    import periods as _p
    return _p.zone(tz)


@app.get("/api/v1/reports/breakdown", dependencies=[Depends(require_token)])
async def api_report_breakdown(request: Request):
    qp = request.query_params

    def work():
        f = reporting.parse_filters(qp)
        dim = qp.get("dim") or "served"
        u = _report_rows()
        rows = reporting.filtered_rows(u["rows"], f, apply_window=False)
        out = {"dim": dim if dim in ("served", "base", "tier", "harness", "decision")
               else "served",
               "groups": reporting.report_breakdown(rows, dim, f["from"], f["to"]),
               "grain": "call"}
        out.update(_api_envelope(f, u))
        return out

    return JSONResponse(await REPORTS.run(work))


@app.get("/api/v1/reports/trend", dependencies=[Depends(require_token)])
async def api_report_trend(request: Request):
    qp = request.query_params

    def work():
        f = reporting.parse_filters(qp)
        bucket = qp.get("bucket") or "day"
        u = _report_rows()
        rows = reporting.filtered_rows(u["rows"], f, apply_window=False)
        out = {"bucket": bucket if bucket in ("day", "week", "month") else "day",
               "points": reporting.report_trend(rows, bucket, f["from"], f["to"]),
               "grain": "call"}
        out.update(_api_envelope(f, u))
        return out

    return JSONResponse(await REPORTS.run(work))


def _export_payload(qp):
    """Build the audit header and the ordered export rows.

    The row SET is in memory because the reconciliation fold is inherently whole-set,
    and the integrity digest has to be taken over the exact rows in the exact order
    they are emitted. The export BYTES are never materialised: the writers below are
    generators and StreamingResponse consumes them one row at a time.
    """
    f = reporting.parse_filters(qp)
    fmt = (qp.get("format") or "csv").lower()
    if fmt not in ("csv", "tsv", "json", "ndjson"):
        fmt = "csv"
    guard = "raw" if (qp.get("guard") or "").lower() == "raw" else "safe"
    preamble = (qp.get("preamble") or "1") != "0"

    u = _report_rows()
    views = reporting.matching_views(u["rows"], f)
    # `limit` defaults to 100 for the paged Logs view; an EXPORT that silently stopped
    # at 100 rows would be the worst possible artefact, so the cap only applies when the
    # caller asked for one.
    cap = f["limit"] if qp.get("limit") else reporting.COUNT_CAP
    exported = views[:cap]
    rows = [export_fmt.export_row(v) for v in exported]
    digest = export_fmt.row_digest(rows)
    meta = reporting.audit_meta(
        period_label=qp.get("period") or "custom range",
        from_ms=f["from"], to_ms=f["to"], tz=f["tz"], filters=f,
        rows_exported=len(rows), rows_matching=len(views),
        truncated=len(views) > len(rows), guard_mode=guard, digest=digest,
        build=CODE_SHA, fmt=fmt)
    meta["read"] = u["read_stats"]
    meta["fold"] = u["fold_stats"]
    meta["gateway_excluded"] = u["gateway_excluded"]
    return f, fmt, guard, preamble, meta, rows


@app.get("/api/v1/export", dependencies=[Depends(require_token)])
async def api_export(request: Request):
    """Streamed download. CSV/TSV carry a UTF-8 BOM and the ~45-line audit header
    (`preamble=0` suppresses it); `guard=raw` gives the lossless copy."""
    qp = request.query_params
    f, fmt, guard, preamble, meta, rows = await REPORTS.run(lambda: _export_payload(qp))
    filename = reporting.export_filename(qp.get("period") or "range", fmt)
    return StreamingResponse(
        export_fmt.stream(fmt, meta, rows, mode=guard, preamble=preamble),
        media_type=export_fmt.MEDIA_TYPES[fmt],
        headers={
            # `filename` is built through export_fmt.safe_filename, which reduces the
            # value to [A-Za-z0-9._-]: a quote or a newline here is a response-header
            # injection, and the period label is caller-supplied.
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Cheaper-Row-Digest": meta["integrity"]["row_digest"],
            "Cache-Control": "no-store",
        })


@app.get("/api/v1/report.html", response_class=HTMLResponse,
         dependencies=[Depends(require_token)])
async def api_report_html(request: Request):
    """The standalone print-optimised report — the PDF source.

    Its data is EMBEDDED in a `<script type="application/json">` block, never fetched.
    `webContents.printToPDF` and the browser's own print dialog both capture whatever is
    rendered at the instant they fire, so a page that fetches on load can be captured
    mid-flight and produce a PDF full of empty tables. With the JSON inlined there is
    nothing to race.

    SCOPE, and why every aggregate on this page is built the same way.

    `filtered_rows(..., apply_window=False)` deliberately drops ONLY the time-window test;
    every other filter still applies. The disjoint ladder PARTITIONS history, and a
    partition of a time-filtered slice partitions nothing, so the ladder -- and the hero
    figures summed from it -- are whole-history.

    Composition and Trend used to be built the other way: `report_breakdown(rows, d,
    f["from"], f["to"])` and `report_trend(rows, "day", f["from"], f["to"])`, both of which
    skip rows via `in_window`. That put a WINDOWED Composition table on the same page as a
    WHOLE-HISTORY ladder, under a lede that told the reader only the row export honoured
    the requested filter -- so a reader reconciling the two found a gap the page had
    affirmatively said could not exist, and the excluded rows were counted nowhere.

    They are now built over the SAME whole-history row set, with no window passed, so the
    entire document has ONE scope and the lede is true. The requested window still governs
    exactly one thing, and it is named as such on the page: the row export / `rows_matching`
    figure in the audit meta, which comes from `matching_views` (window applied).
    """
    qp = request.query_params

    def work():
        f = reporting.parse_filters(qp)
        u = _report_rows()
        rows = reporting.filtered_rows(u["rows"], f, apply_window=False)
        st = store.load_state()
        views = reporting.matching_views(u["rows"], f)
        export_rows = [export_fmt.export_row(v) for v in views[:reporting.COUNT_CAP]]
        payload = METRICS.summary()
        payload["code_sha"] = CODE_SHA
        payload["report"] = {
            "meta": reporting.audit_meta(
                period_label=qp.get("period") or "custom range",
                from_ms=f["from"], to_ms=f["to"], tz=f["tz"], filters=f,
                rows_exported=len(export_rows), rows_matching=len(views),
                truncated=len(views) > len(export_rows),
                guard_mode="raw", digest=export_fmt.row_digest(export_rows),
                build=CODE_SHA, fmt="html", state=st),
            "periods": reporting.report_periods(rows, f["tz"], state=st),
            # NO window here, on purpose -- see the SCOPE note in the docstring. Passing
            # f["from"] / f["to"] narrows these two sections and NOTHING else on the page,
            # which is the exact divergence the report's own lede denies. report.html also
            # reconciles their event totals against the ladder's and prints any shortfall,
            # so re-adding a window here surfaces as a printed "Scope divergence" block
            # rather than as a silent gap.
            "breakdown": {d: reporting.report_breakdown(rows, d)
                          for d in ("served", "base", "tier", "harness", "decision")},
            "trend": reporting.report_trend(rows, "day"),
            "grain": "call",
        }
        return payload

    payload = await REPORTS.run(work)
    try:
        html = _REPORT_PATH.read_text(encoding="utf-8")
    except Exception:
        return HTMLResponse("<h1>report.html is missing from this gateway build</h1>",
                            status_code=500)
    # `</script>` anywhere inside the payload would close the host <script> tag early.
    # Model ids, harness names and routing reasons are user-influenced strings that
    # reach this payload, so this is an INJECTION BOUNDARY, not tidiness.
    body = (json.dumps(payload, default=str)
            .replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026"))
    return HTMLResponse(_render_page(html, body), headers=_PAGE_HEADERS)


@app.get("/api/v1/brand", dependencies=[Depends(require_token)])
async def api_brand(request: Request):
    """The brand registry (harness and provider names, hues, monograms, logo marks as data, the
    display words). The registry holds no secret; the token gate is for consistency with the other
    /api/v1 routes. `ETag` is the registry's own etag, so a client revalidates with If-None-Match.
    Declared BEFORE the catch-all proxy below, which would otherwise swallow it."""
    reg = brand.registry()
    if reg is None:
        return JSONResponse({"schema": 0, "available": False})
    etag = '"%s"' % reg.get("etag")
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    return JSONResponse({"schema": 1, "etag": reg.get("etag"), "registrySha256": brand.registry_sha256(),
                         "registry": reg},
                        headers={"ETag": etag, "Cache-Control": "private, max-age=300"})


@app.get("/api/v1/brand/sources", dependencies=[Depends(require_token)])
async def api_brand_sources():
    """What the gateway's own stored client strings and model ids resolve to: sanitised strings and
    counts only, never a prompt. It is the capture tool for user-agent tokens (a token is marked
    verified only after a real string is seen here) and the measure of how many models fall to the
    neutral tile. READ-ONLY; walks at most the 5,000 most recent rows."""
    def work():
        src, mod, seen, total, offset = {}, {}, 0, 0, 0
        while seen < 5000:
            page = METRICS.logs(limit=1000, offset=offset)
            rows = page.get("rows") or []
            total = page.get("total") or 0
            if not rows:
                break
            for r in rows:
                s = r.get("source") or ""
                src[s] = src.get(s, 0) + 1
                m = r.get("routed_model") or ""
                if m:
                    mod[m] = mod.get(m, 0) + 1
            seen += len(rows)
            offset += len(rows)
            if offset >= total:
                break
        return brand.audit_sources(src, mod, seen)
    return JSONResponse(await asyncio.to_thread(work))


@app.api_route("/{path:path}", methods=["GET", "HEAD", "POST", "DELETE", "PUT", "PATCH"])
async def passthrough(path: str, request: Request):
    if not _is_for_anthropic(request):
        # Refused, not guessed: many providers' keys look alike, and a wrong guess gives one company another's key.
        return JSONResponse(
            {"type": "error",
             "error": {"type": "provider_unknown",
                       "message": ("Cheaper cannot tell which provider this request is for, so it sent it nowhere. "
                                   "It serves /v1/chat/completions here for OpenAI-style tools; send other paths "
                                   "straight to your provider. For Anthropic, add an anthropic-version header.")}},
            status_code=503, headers={"x-should-retry": "false"})
    return await _relay(f"{UPSTREAM}/{path}", request)


_DASHBOARD_HTML = """<!doctype html><html><head><meta charset=utf-8>
<title>Cheaper - monitor</title><meta name=viewport content="width=device-width,initial-scale=1">
<style>
:root{--bg:#0b0b0d;--card:#141417;--fg:#ececf0;--mut:#8a8a94;--amber:#ff8a34;--line:#26262c}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 -apple-system,Segoe UI,Roboto,sans-serif;padding:28px}
h1{font-size:20px;margin:0 0 4px}.sub{color:var(--mut);margin-bottom:22px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px;margin-bottom:22px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px}
.k{color:var(--mut);font-size:12px;text-transform:uppercase;letter-spacing:.05em}
.v{font-size:26px;font-weight:650;margin-top:6px}.amber{color:var(--amber)}
table{width:100%;border-collapse:collapse;font-size:13px}
td,th{text-align:left;padding:8px 10px;border-bottom:1px solid var(--line)}
th{color:var(--mut);font-weight:600}.pill{padding:2px 8px;border-radius:999px;font-size:12px}
.haiku{background:#0e3b2e;color:#5eead4}.sonnet{background:#0e2a4d;color:#7cc0ff}.opus{background:#3b1020;color:#ff9db0}
.bar{height:8px;border-radius:6px;background:#26262c;overflow:hidden;margin-top:8px}
.bar>i{display:block;height:100%;background:var(--amber)}
</style></head><body>
<h1>Cheaper <span style=color:var(--amber)>monitor</span></h1>
<div class=sub>Live routing decisions flowing through the gateway. Refreshes every 3s.</div>
<div class=grid id=cards></div>
<div class=card><div class=k>Recent decisions</div>
<table id=recent><thead><tr><th>time</th><th>tier</th><th>requested</th><th>why</th><th>source</th></tr></thead><tbody></tbody></table></div>
<script>
async function tick(){
 const m=await (await fetch('/metrics')).json();
 const t=m.by_tier||{};
 const c=document.getElementById('cards');
 c.innerHTML=`
  <div class=card><div class=k>Total routed</div><div class=v>${m.total}</div></div>
  <div class=card><div class=k>Downgrade rate</div><div class="v amber">${m.downgrade_rate}%</div>
   <div class=bar><i style="width:${m.downgrade_rate}%"></i></div></div>
  <div class=card><div class=k>Est. savings</div><div class="v amber">${m.est_savings_pct}%</div>
   <div class=k style=margin-top:4px>${m.est_savings_units} units vs all-top-tier</div></div>
  <div class=card><div class=k>Haiku / Sonnet / Opus</div><div class=v>${(t.haiku||{}).count||0} / ${(t.sonnet||{}).count||0} / ${(t.opus||{}).count||0}</div></div>`;
 const tb=document.querySelector('#recent tbody');
 tb.innerHTML=(m.recent||[]).map(r=>`<tr>
   <td>${new Date(r.ts*1000).toLocaleTimeString()}</td>
   <td><span class="pill ${r.tier}">${r.tier}</span></td>
   <td>${r.original_model||''}</td><td>${r.reason||''}</td><td>${r.source||''}</td></tr>`).join('');
}
tick();setInterval(tick,3000);
</script></body></html>"""
