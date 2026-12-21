"""Gateway-side configuration and plumbing for the Meta (Llama / Muse) route.

No FastAPI and no httpx here: this module parses operator config, builds upstream URLs,
headers and bodies, keeps a passive provider-health table and answers "is this response a
quota signal". `app.py` does the I/O. Keeping it pure is what lets it be tested without a
network and keeps the credential handling in one small, readable place.

OFF BY DEFAULT. Nothing happens unless `ROUTER_META_UPSTREAMS` names at least one usable
provider. With it unset the gateway behaves exactly as before.

CONFIG. `ROUTER_META_UPSTREAMS` is a JSON object, provider id -> settings:

    {"openrouter": {"url": "https://openrouter.ai/api",
                    "key_env": "OPENROUTER_API_KEY",
                    "api": "openai-chat",
                    "models": {"meta/llama-4-scout": "meta-llama/llama-4-scout"}}}

* The provider id must be one the fingerprint table prices (`fingerprints_meta`); the
  router can only rank a provider it has a quote for.
* `models` maps a canonical route-target id to the id THAT provider calls it. Providers
  disagree on model names, and sending `meta/llama-4-scout` to a provider that calls it
  something else is a 404. A model with no mapping is simply not served by that provider.
* `api` says what the upstream speaks, and the operator is the authority on it:
  `openai-chat` (default, `/v1/chat/completions`) or `anthropic-messages`
  (`/v1/messages`). There is NO translation between the two, so a request is only ever
  sent to a provider that speaks the wire format it arrived in.
* `key_env` NAMES the environment variable holding the key; the key itself is never in
  the JSON, never logged and never reported by /healthz. A provider whose variable is
  unset is unusable, not an error. `key_env` may be omitted only for a loopback URL.

CREDENTIAL ISOLATION. The caller's own Authorization / x-api-key / org headers are NEVER
forwarded to a Meta provider: they belong to another vendor, and the gateway must not
hand one vendor's key to another company. A Meta request carries only content-type,
accept and the provider's own key.

NO EFFORT PARAMETER. `reasoning_effort`, `reasoning` and `thinking` are stripped from the
body: Llama has no effort dial and the spec says none is emitted. (Wonder is "fixed at
max"; the field name a provider would take for that is unknown, so none is sent.)
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Callable, Mapping, Optional
from urllib.parse import urlparse

import fingerprints_meta as FM

API_OPENAI_CHAT = "openai-chat"
API_ANTHROPIC = "anthropic-messages"
_APIS = (API_OPENAI_CHAT, API_ANTHROPIC)
_PATHS = {API_OPENAI_CHAT: "/v1/chat/completions", API_ANTHROPIC: "/v1/messages"}
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}
_STRIP_FIELDS = ("reasoning_effort", "reasoning", "thinking")

DEFAULT_UNHEALTHY_TTL_S = 300.0
DEFAULT_MIN_RETRY_AFTER_S = 30.0


@dataclass(frozen=True)
class MetaUpstream:
    provider: str
    base_url: str
    api: str
    key_env: Optional[str]
    models: dict          # canonical route-target id -> this provider's model id


def _truthy(v) -> bool:
    return str(v or "").strip().lower() in ("1", "true", "yes")


def known_provider_ids() -> set:
    return {q.provider for fp in FM.MODEL_FINGERPRINTS.values() for q in fp.providers}


def parse_upstreams(raw: Optional[str]) -> tuple:
    """(providers, warnings). Never raises: a bad config disables Meta routing for the
    offending provider (or entirely) and says why, rather than failing gateway start-up
    or, worse, half-applying."""
    warnings: list = []
    out: dict = {}
    if not raw or not str(raw).strip():
        return out, warnings
    try:
        data = json.loads(raw)
    except ValueError:
        return out, ["ROUTER_META_UPSTREAMS is not valid JSON; Meta routing is disabled"]
    if not isinstance(data, dict):
        return out, ["ROUTER_META_UPSTREAMS must be a JSON object; Meta routing is disabled"]
    known = known_provider_ids()
    targets = FM.route_target_ids()
    for pid, cfg in data.items():
        pid = str(pid).strip().lower()
        if pid not in known:
            warnings.append(f"provider '{pid}' has no quote in the fingerprint table; ignored")
            continue
        if not isinstance(cfg, dict):
            warnings.append(f"provider '{pid}': settings must be an object; ignored")
            continue
        url = str(cfg.get("url") or "").strip().rstrip("/")
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if not (parsed.scheme == "https" or (parsed.scheme == "http" and host in _LOOPBACK)):
            warnings.append(f"provider '{pid}': url must be https (http only for loopback); ignored")
            continue
        api = str(cfg.get("api") or API_OPENAI_CHAT).strip().lower()
        if api not in _APIS:
            warnings.append(f"provider '{pid}': api must be one of {', '.join(_APIS)}; ignored")
            continue
        key_env = str(cfg.get("key_env") or "").strip() or None
        if key_env is None and host not in _LOOPBACK:
            warnings.append(f"provider '{pid}': key_env is required for a non-loopback url; ignored")
            continue
        models: dict = {}
        raw_models = cfg.get("models")
        if isinstance(raw_models, dict):
            for mid, pmid in raw_models.items():
                key = FM.resolve_meta_model(mid)
                if key in targets and isinstance(pmid, str) and pmid.strip():
                    models[key] = pmid.strip()
                else:
                    warnings.append(f"provider '{pid}': model '{mid}' is not a Meta route "
                                    f"target or has no provider-side id; ignored")
        if not models:
            warnings.append(f"provider '{pid}': no usable model mapping; ignored")
            continue
        out[pid] = MetaUpstream(pid, url, api, key_env, models)
    return out, warnings


class MetaGateway:
    def __init__(self, upstreams: Optional[Mapping] = None, fallback: bool = False,
                 unhealthy_ttl_s: float = DEFAULT_UNHEALTHY_TTL_S,
                 min_retry_after_s: float = DEFAULT_MIN_RETRY_AFTER_S,
                 environ: Optional[Mapping] = None,
                 clock: Callable[[], float] = time.time):
        self._up = dict(upstreams or {})
        self.fallback = bool(fallback)
        self.unhealthy_ttl_s = float(unhealthy_ttl_s)
        self.min_retry_after_s = float(min_retry_after_s)
        self._env = environ if environ is not None else {}
        self._clock = clock
        self._health: dict = {}       # provider -> (healthy, checked_at)

    # --- what is configured -------------------------------------------------------
    @property
    def enabled(self) -> bool:
        return bool(self._up)

    def provider_ids(self) -> list:
        return sorted(self._up)

    def _key(self, up: MetaUpstream) -> Optional[str]:
        return (self._env.get(up.key_env) or None) if up.key_env else None

    def _has_credentials(self, up: MetaUpstream) -> bool:
        return up.key_env is None or self._key(up) is not None

    def usable(self, api: str) -> Callable[[str, str], bool]:
        """Filter for `select_provider`: configured, speaks `api`, maps this model, and
        has its key present right now."""
        def ok(model_id: str, provider: str) -> bool:
            up = self._up.get(provider)
            return bool(up and up.api == api and model_id in up.models
                        and self._has_credentials(up))
        return ok

    def any_usable(self, api: str) -> bool:
        return any(u.api == api and self._has_credentials(u) for u in self._up.values())

    # --- building the upstream call -----------------------------------------------
    def url(self, provider: str) -> str:
        up = self._up[provider]
        return up.base_url + _PATHS[up.api]

    def prepare_body(self, body: dict, provider: str, model_id: str) -> bytes:
        out = {k: v for k, v in body.items() if k not in _STRIP_FIELDS}
        out["model"] = self._up[provider].models[model_id]
        return json.dumps(out).encode()

    def headers(self, provider: str, accept: Optional[str] = None) -> dict:
        up = self._up[provider]
        h = {"content-type": "application/json"}
        if accept:
            h["accept"] = accept
        key = self._key(up)
        if key:
            if up.api == API_ANTHROPIC:
                h["x-api-key"] = key
                h["anthropic-version"] = "2023-06-01"
            else:
                h["authorization"] = f"Bearer {key}"
        return h

    # --- passive provider health --------------------------------------------------
    def mark(self, provider: str, status: Optional[int]) -> None:
        """Record what a call told us. 5xx, 401 and 403 mean the provider (or our key)
        is not serving us right now; a 429 says nothing about health; anything else is a
        healthy answer."""
        if status is None or status == 429:
            return
        bad = status >= 500 or status in (401, 403)
        self._health[provider] = (not bad, self._clock())

    def mark_failed(self, provider: str) -> None:
        self._health[provider] = (False, self._clock())

    def health_view(self) -> dict:
        """provider -> ProviderHealth for `select_provider`. A passive "unhealthy" reading
        expires after `unhealthy_ttl_s`, because unlike the daily refresh the spec
        describes it is one failed call, not a probe, and must not exile a provider for
        the 26 hours a fresh reading would count."""
        now = self._clock()
        view = {}
        for prov, (healthy, at) in self._health.items():
            if not healthy and (now - at) > self.unhealthy_ttl_s:
                continue
            view[prov] = FM.ProviderHealth(healthy=healthy, checked_at=at)
        return view

    # --- the quota signal ---------------------------------------------------------
    def is_quota_signal(self, status: int, headers: Optional[Mapping] = None) -> bool:
        """Does this upstream response mean "this vendor will not serve you right now"?

        402 always. 429 unless the upstream says to retry shortly (`retry-after` below
        `min_retry_after_s`): Anthropic and OpenAI both use 429 for a per-minute rate
        limit AND for an exhausted allowance, and the status alone cannot tell them
        apart. Treating every 429 as exhaustion would move traffic off a vendor over a
        two-second blip, so a short retry-after is read as the blip. A 429 with no
        retry-after, or a long one, is read as exhaustion -- the conservative reading
        for "do not leave the caller with an error"; it is a heuristic, and it is
        documented as one.
        """
        if status == 402:
            return True
        if status != 429:
            return False
        ra = None
        if headers:
            for k, v in headers.items():
                if str(k).lower() == "retry-after":
                    try:
                        ra = float(v)
                    except (TypeError, ValueError):
                        ra = None
                    break
        return ra is None or ra >= self.min_retry_after_s

    def describe(self) -> dict:
        """Safe for an unauthenticated /healthz: ids and flags only. No URLs, no key
        names, no model mappings."""
        return {"enabled": self.enabled, "providers": self.provider_ids(),
                "fallback": self.fallback}


def from_env(environ: Mapping, clock: Callable[[], float] = time.time) -> tuple:
    """(MetaGateway, warnings) from the process environment."""
    ups, warnings = parse_upstreams(environ.get("ROUTER_META_UPSTREAMS"))

    def num(name, default):
        try:
            return float(environ.get(name, default))
        except (TypeError, ValueError):
            return default

    gw = MetaGateway(
        ups, fallback=_truthy(environ.get("ROUTER_META_FALLBACK")),
        unhealthy_ttl_s=num("ROUTER_META_UNHEALTHY_TTL_S", DEFAULT_UNHEALTHY_TTL_S),
        min_retry_after_s=num("ROUTER_META_FALLBACK_MIN_RETRY_AFTER_S",
                              DEFAULT_MIN_RETRY_AFTER_S),
        environ=environ, clock=clock)
    if gw.fallback and not gw.enabled:
        warnings.append("ROUTER_META_FALLBACK is set but no Meta upstream is usable; "
                        "fallback is inert")
    return gw, warnings
