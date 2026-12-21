"""Infrastructure token-saving layers: the pure core (phase 0 and the trimming layer).

Why this module exists, and why it looks the way it does.
=========================================================

The gateway is a pass-through proxy. The harness (Claude Code, Codex, ...) assembles the
context and resends the whole transcript every call. A layer that REWRITES earlier messages
is therefore unsafe on the models this product routes to: the provider's preserved-thinking
prefix check fails when `system`, `tools` or an earlier message changes after a thinking
block was produced (a 400 on some models, invalid thinking billed on others). Server-side
context management never counts as such a change. So the trimming layer does not edit the
history. It asks the provider to clear old tool results itself, with a
`context_management` edit on the request, and reads back what the provider says it cleared.
Design record: docs/infra-savings/2026-12-21-six-layer-feasibility.md (sections 4.5, 5, 7).

What is here
------------
* `TrimConfig` / `trim_config_from_env`: flag-gated configuration. EVERYTHING DEFAULTS OFF.
  A bad environment value falls back to the default rather than raising.
* `plan_trim`: decides whether a request gets the edit, and says why not when it does not.
* `apply_trim`: returns a NEW body and a NEW headers dict. The inputs are never mutated.
* `extract_applied_edits`: reads `context_management.applied_edits` from a response body or a
  streamed `message_delta`, clamping every field it keeps.
* `Counters`: in-process counts of how many requests each layer considered, applied or
  skipped, and for what reason. Coverage you cannot see is coverage you cannot trust.

What is NOT here, on purpose
----------------------------
No import of `app`, `router`, `metrics` or `pricing`. Nothing here touches routing: `decide`,
the fingerprints and effort selection are not read or written. The seam that would call
`plan_trim` / `apply_trim` from `messages()` and `chat_completions()` is a separate change
that the owner of the router decide path must land or authorise (alignment board, rule 1).

Savings are GROSS. `cleared_input_tokens` is what the provider removed from the prompt on
that request. Clearing invalidates the cached prefix, so the first request after the cleared
set grows pays a cache write. This module does not claim a net figure; see the feasibility
doc, section 4.5, for the break-even arithmetic and the holdout needed to prove it.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from typing import Mapping, Optional

BETA_CONTEXT_MANAGEMENT = "context-management-2025-06-27"
EDIT_CLEAR_TOOL_USES = "clear_tool_uses_20250919"
LAYER_TRIM = "trim"

_TRUE = ("1", "true", "yes", "on")

# Starting values, NOT measured optima. The provider's own defaults are a 100,000-token
# trigger and keeping 3 tool uses. `clear_at_least` is the guard that stops a small clear
# from breaking the cache for little gain; 20,000 is a first guess to be tuned from the
# layer_events rows once real traffic exists.
DEFAULT_TRIGGER_TOKENS = 100_000
DEFAULT_CLEAR_AT_LEAST_TOKENS = 20_000
KEEP_CONSERVATIVE = 3   # spec 5.2: keep full outputs for the recent ones
KEEP_AGGRESSIVE = 1     # spec 5.2: trim everything older than the latest

_MAX_EXCLUDE_NAMES = 64
_MAX_NAME_LEN = 128
_MAX_EDITS_KEPT = 8
_INT_CAP = 1 << 40      # a token count above this is corruption, not data


def _truthy(value) -> bool:
    return str(value or "").strip().lower() in _TRUE


def _int_env(env: Mapping[str, str], name: str, default: int, lo: int = 0) -> int:
    raw = env.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        v = int(str(raw).strip())
    except ValueError:
        return default
    return v if lo <= v <= _INT_CAP else default


@dataclass(frozen=True)
class TrimConfig:
    enabled: bool = False
    mode: str = "conservative"
    trigger_input_tokens: int = DEFAULT_TRIGGER_TOKENS
    clear_at_least_tokens: int = DEFAULT_CLEAR_AT_LEAST_TOKENS
    exclude_tools: tuple = ()

    @property
    def keep_tool_uses(self) -> int:
        return KEEP_AGGRESSIVE if self.mode == "aggressive" else KEEP_CONSERVATIVE


def trim_config_from_env(env: Optional[Mapping[str, str]] = None) -> TrimConfig:
    """Read the trimming configuration. Off unless CHEAPER_LAYER_TRIM is truthy."""
    env = os.environ if env is None else env
    mode = str(env.get("CHEAPER_LAYER_TRIM_MODE", "conservative")).strip().lower()
    if mode not in ("conservative", "aggressive"):
        mode = "conservative"
    names = []
    for part in str(env.get("CHEAPER_LAYER_TRIM_EXCLUDE", "")).split(","):
        name = part.strip()
        if name and len(name) <= _MAX_NAME_LEN and name not in names:
            names.append(name)
        if len(names) >= _MAX_EXCLUDE_NAMES:
            break
    return TrimConfig(
        enabled=_truthy(env.get("CHEAPER_LAYER_TRIM")),
        mode=mode,
        trigger_input_tokens=_int_env(env, "CHEAPER_LAYER_TRIM_TRIGGER",
                                      DEFAULT_TRIGGER_TOKENS, lo=1),
        clear_at_least_tokens=_int_env(env, "CHEAPER_LAYER_TRIM_AT_LEAST",
                                       DEFAULT_CLEAR_AT_LEAST_TOKENS, lo=0),
        exclude_tools=tuple(names),
    )


class Counters:
    """Thread-safe tallies of what each layer did with the requests it considered."""

    def __init__(self):
        self._lock = threading.Lock()
        self._c: dict[str, int] = {}

    def bump(self, key: str, n: int = 1) -> None:
        with self._lock:
            self._c[key] = self._c.get(key, 0) + n

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._c)

    def reset(self) -> None:
        with self._lock:
            self._c.clear()


COUNTERS = Counters()


@dataclass(frozen=True)
class TrimPlan:
    applied: bool
    reason: str
    edit: Optional[dict] = None


def build_edit(cfg: TrimConfig) -> dict:
    """The provider's `clear_tool_uses` edit, in the shape its docs show."""
    edit: dict = {
        "type": EDIT_CLEAR_TOOL_USES,
        "trigger": {"type": "input_tokens", "value": cfg.trigger_input_tokens},
        "keep": {"type": "tool_uses", "value": cfg.keep_tool_uses},
    }
    if cfg.clear_at_least_tokens > 0:
        edit["clear_at_least"] = {"type": "input_tokens", "value": cfg.clear_at_least_tokens}
    if cfg.exclude_tools:
        edit["exclude_tools"] = list(cfg.exclude_tools)
    return edit


def plan_trim(body, cfg: TrimConfig, *, family: str) -> TrimPlan:
    """Decide whether this request gets the trimming edit. Never raises.

    Skips, with a reason that is counted:
      disabled            the flag is off (the default)
      not_a_dict          the body is not a JSON object
      not_anthropic       the provider-native edit exists only on the Anthropic route; other
                          families are NOT assumed to have a counterpart (unverified)
      caller_owns_context the harness already sent its own `context_management`; the gateway
                          never overrides a choice the caller made
      no_tools            nothing to clear: the request carries no `tools`
    """
    try:
        if not cfg.enabled:
            return TrimPlan(False, "disabled")
        if not isinstance(body, dict):
            return TrimPlan(False, "not_a_dict")
        if family != "anthropic":
            return TrimPlan(False, "not_anthropic")
        if "context_management" in body:
            return TrimPlan(False, "caller_owns_context")
        if not body.get("tools"):
            return TrimPlan(False, "no_tools")
        return TrimPlan(True, "applied", build_edit(cfg))
    except Exception:  # a layer must never be able to break the proxied request
        return TrimPlan(False, "error")


def merge_beta(existing: Optional[str], wanted: str) -> str:
    """Append `wanted` to a comma-separated `anthropic-beta` value without losing the caller's."""
    parts = [p.strip() for p in str(existing or "").split(",") if p.strip()]
    if wanted.lower() not in (p.lower() for p in parts):
        parts.append(wanted)
    return ",".join(parts)


def _header_key(headers: Mapping[str, str], name: str) -> Optional[str]:
    low = name.lower()
    for k in headers:
        if str(k).lower() == low:
            return k
    return None


def apply_trim(body: dict, headers: Mapping[str, str], plan: TrimPlan):
    """Return `(new_body, new_headers)`. The inputs are never mutated."""
    if not plan.applied or plan.edit is None:
        return body, dict(headers)
    new_body = dict(body)
    new_body["context_management"] = {"edits": [plan.edit]}
    new_headers = dict(headers)
    key = _header_key(new_headers, "anthropic-beta") or "anthropic-beta"
    new_headers[key] = merge_beta(new_headers.get(key), BETA_CONTEXT_MANAGEMENT)
    return new_body, new_headers


def _nonneg_int(v) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return 0
    try:
        n = int(v)
    except (TypeError, ValueError, OverflowError):
        return 0
    return n if 0 <= n <= _INT_CAP else 0


def extract_applied_edits(container) -> list:
    """The provider's `context_management.applied_edits`, normalised, or `[]`.

    `container` is a buffered response body or a streamed `message_delta` object. Only the
    fields this layer prices are kept, each clamped to a non-negative integer; an absent or
    malformed block yields `[]`, never an exception and never a made-up zero entry.
    """
    try:
        cm = container.get("context_management") if isinstance(container, dict) else None
        edits = cm.get("applied_edits") if isinstance(cm, dict) else None
        if not isinstance(edits, list):
            return []
        out = []
        for e in edits[:_MAX_EDITS_KEPT]:
            if not isinstance(e, dict):
                continue
            out.append({
                "type": str(e.get("type") or "")[:64],
                "cleared_tool_uses": _nonneg_int(e.get("cleared_tool_uses")),
                "cleared_thinking_turns": _nonneg_int(e.get("cleared_thinking_turns")),
                "cleared_input_tokens": _nonneg_int(e.get("cleared_input_tokens")),
            })
        return out
    except Exception:
        return []


def trim_tokens_cleared(applied_edits) -> int:
    """Tokens the provider cleared by the tool-result strategy this layer sent."""
    total = 0
    for e in applied_edits or ():
        if isinstance(e, dict) and e.get("type") == EDIT_CLEAR_TOOL_USES:
            total += _nonneg_int(e.get("cleared_input_tokens"))
    return total


def _trim_tool_uses_cleared(applied_edits) -> int:
    total = 0
    for e in applied_edits or ():
        if isinstance(e, dict) and e.get("type") == EDIT_CLEAR_TOOL_USES:
            total += _nonneg_int(e.get("cleared_tool_uses"))
    return total


def _noop(_usage) -> None:
    return None


def apply_request(body, headers, *, cfg: TrimConfig, family: str, session: str,
                  model: str, record_event):
    """The single entry point a handler calls. Returns `(body, headers, on_complete)`.

    * `cfg` is built once at import by the caller (`trim_config_from_env`), so a request pays
      no environment parsing.
    * `record_event` is `Metrics.record_layer_event`, passed in so this module never imports
      the ledger.
    * `on_complete(usage)` takes the `usage` dict `_forward` hands to its completion callback.
      It records ONE `layer_events` row when the provider reports it cleared tokens, and nothing
      when the edit was sent but nothing needed clearing (counted, not recorded).

    Never raises, and every outcome is counted. The returned body and headers are the caller's
    own objects when nothing was applied.
    """
    try:
        plan = plan_trim(body, cfg, family=family)
        COUNTERS.bump("trim." + plan.reason)
        if not plan.applied:
            return body, headers, _noop
        new_body, new_headers = apply_trim(body, headers, plan)
    except Exception:
        COUNTERS.bump("trim.error")
        return body, headers, _noop

    def on_complete(usage) -> None:
        try:
            edits = (usage or {}).get("applied_edits")
            cleared = trim_tokens_cleared(edits)
            if cleared <= 0:
                COUNTERS.bump("trim.sent_nothing_cleared")
                return
            record_event(
                LAYER_TRIM, tokens_avoided=cleared, model=model, token_class="cache_read",
                request_id=(usage or {}).get("request_id"), session=session,
                basis="gross_cache_read",
                detail={"mode": cfg.mode, "keep": cfg.keep_tool_uses,
                        "trigger": cfg.trigger_input_tokens,
                        "at_least": cfg.clear_at_least_tokens,
                        "excluded_tools": len(cfg.exclude_tools),
                        "cleared_tool_uses": _trim_tool_uses_cleared(edits)})
            COUNTERS.bump("trim.recorded")
        except Exception:
            COUNTERS.bump("trim.record_error")

    return new_body, new_headers, on_complete
