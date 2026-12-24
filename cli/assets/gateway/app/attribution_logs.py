"""attribution_logs: the gateway data gaps the branding survey found, as OPT-IN fields on the log rows.

`Metrics.logs(include_attr=True)` adds, per row, what the per-call record knows and `decisions` does not:

  harness          the normalized harness id (claude-code, codex, ...), '' when the call has no per-call record. Today only a
                   free-text `source` column exists and `reporting.gateway_row_to_event` hard-codes harness ''.
  harness_basis    how it was decided: `x_cheaper_source` | `ua_rule:<rule id>` | `unknown` (never the raw user agent)
  effort_raw       the reasoning level the client SENT (xhigh and max are kept; `requested_effort` folds them into high and the
                   router ignores `output_config.effort`)
  effort_applied   the level the GATEWAY applied, only where it applies one (the xAI route sets `x-router-effort`); None otherwise,
                   never 0. The gateway does not rewrite the reasoning parameters of any other route.
  model_pick       always "unknown": whether the model was the harness default or an explicit user pick is not recorded
                   anywhere. Surfaces show requested -> served and say "unknown".
  provider / requested_provider   the vendor derived from the SERVED / REQUESTED model id (`provider_of`)
  t_headers_ms / t_total_ms       the gateway-side timing of the call

Default off, so `/logs`, `/api/v1/logs` and every export are byte-for-byte unchanged unless a caller asks.
"""
from __future__ import annotations

from contextlib import closing

# Prefix rules for ids `pricing.detect_family` does not resolve (it knows the catalog families, not every alias).
# Conservative on purpose: an id no rule recognises is None, never guessed.
_PREFIX = (
    ("claude", "anthropic"), ("gpt-", "openai"), ("chatgpt", "openai"), ("codex", "openai"), ("o1", "openai"),
    ("o3", "openai"), ("o4", "openai"), ("gemini", "google"), ("gemma", "google"), ("grok", "xai"),
    ("deepseek", "deepseek"), ("qwen", "qwen"), ("qwq", "qwen"), ("kimi", "moonshot"), ("moonshot", "moonshot"),
    ("mistral", "mistral"), ("ministral", "mistral"), ("codestral", "mistral"), ("pixtral", "mistral"),
    ("magistral", "mistral"), ("devstral", "mistral"), ("llama", "meta"), ("meta-llama", "meta"), ("phi-", "microsoft"),
    ("glm", "zhipu"), ("command", "cohere"),
)


def provider_of(model_id) -> str | None:
    """The vendor of a model id: the catalog's own family when it knows one, else a prefix rule, else None."""
    if not isinstance(model_id, str) or not model_id.strip():
        return None
    m = model_id.strip().lower().split("/")[-1]
    try:
        import pricing
        fam = pricing.detect_family(model_id)
    except Exception:                                      # noqa: BLE001
        fam = None
    if fam:
        return fam
    for prefix, vendor in _PREFIX:
        if m.startswith(prefix):
            return vendor
    return None


def attach(metrics, rows) -> list:
    """Add the per-call fields to `Metrics.logs` rows, joined on the provider request id. Never raises."""
    rids = sorted({r.get("request_id") for r in rows if r.get("request_id")})
    found = {}
    try:
        with closing(metrics._conn()) as c:
            for i in range(0, len(rids), 500):
                part = rids[i:i + 500]
                for rid, h, hs, er, ea, th, tt in c.execute(
                        "SELECT request_id, harness, harness_src, effort_raw, effort_applied, t_headers_ms, t_total_ms "
                        "FROM call_attr WHERE request_id IN (%s)" % ",".join("?" * len(part)), part).fetchall():
                    found[rid] = (h, hs, er, ea, th, tt)
    except Exception:                                      # noqa: BLE001 - the table may be absent on a very old ledger
        found = {}
    for r in rows:
        h, hs, er, ea, th, tt = found.get(r.get("request_id"), (None, None, None, None, None, None))
        r["harness"] = h if h and h != "unknown" else ""
        r["harness_basis"] = hs or "unknown"
        r["effort_raw"], r["effort_applied"] = er, ea
        r["model_pick"] = "unknown"
        r["provider"] = provider_of(r.get("model") or r.get("routed_model"))
        r["requested_provider"] = provider_of(r.get("original_model"))
        r["t_headers_ms"], r["t_total_ms"] = th, tt
    return rows
