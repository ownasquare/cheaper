"""Provider-qualified model ids and dated provider price sheets (OpenRouter, HF, TGI).

WHY A SECOND PRICE SOURCE AT ALL. The reviewed catalog (``model_prices.json``) prices
first-party vendor ids. A call that went through an AGGREGATOR is a different SKU:
OpenRouter's ``:free`` / ``:batch`` / ``:tee`` variants, a Hugging Face model served by a
specific inference provider, a self-hosted TGI endpoint billed by the hour. Pricing those
from the vendor catalog would invent a number; leaving them blank forever hides real
spend. So the gateway snapshots each provider's OWN public price list and both runtimes
(this module and ``cli/src/peek/provider_prices.js``) read the snapshot.

THE RULES, every one of which fails CLOSED (an unpriced row, never a guessed price):

  * The row id carries the provider: ``openrouter:<id>``, ``hf:<id>``, ``tgi:<id>``.
    ``split_marker`` is the only parser; ``pricing.resolve_model`` consults it first.
  * Lookup is by EXACT id (lower-cased). A variant suffix is a different SKU, so
    ``x:free`` never borrows ``x``'s price and ``x`` never borrows ``x:free``'s.
  * An entry with a per-request charge, more than one long-context override, or a
    reasoning rate that differs from the completion rate is refused: the token split we
    record cannot price it.
  * HF: ``org/model:provider`` is priced at that provider's row. ``org/model`` (or a
    ``:fastest``/``:cheapest``/``:preferred`` policy) is priced only when EVERY listed
    provider charges the same; otherwise which provider served the call is unknown and
    so is the price.
  * ``tgi:`` is never priced -- endpoints bill per hour, not per token.
  * ``local:`` (Ollama, LM Studio, llama.cpp, vLLM on your own machine) is priced at
    $0 with ``priceSource: "local"``: no provider sends a bill. That is a statement about
    BILLED spend, not about electricity or hardware, and it is labelled as such.
  * A row is priced from the newest snapshot dated ON OR BEFORE the row's day, so a later
    price list can never restate an already-reported figure. No snapshot that old means
    unpriced.

Snapshots hold only public price data -- never a credential, never a request body. They
are fetched WITHOUT the user's key (``refresh_snapshot``).
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from decimal import Decimal, InvalidOperation
from pathlib import Path

PROVIDERS = ("openrouter", "hf", "tgi", "local")
# The only providers with a public, per-token price list.
PRICED_PROVIDERS = ("openrouter", "hf")
_MARKER_RE = re.compile(r"^(openrouter|hf|tgi|local):(.+)$", re.IGNORECASE)
_DAY_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.json$")
_SHEET_MAX_BYTES = 8 * 1024 * 1024
_HF_POLICIES = ("fastest", "cheapest", "preferred")

DEFAULT_LIST_URLS = {
    "openrouter": "https://openrouter.ai/api/v1/models",
    "hf": "https://router.huggingface.co/v1/models",
}


def split_marker(model_id) -> tuple[str | None, str]:
    """``'openrouter:openai/gpt-5'`` -> ``('openrouter', 'openai/gpt-5')``.

    Anything without a recognised marker returns ``(None, model_id)`` unchanged. Vendor
    namespaces never contain ``:`` before their first ``/``, and OpenRouter/HF variant
    suffixes come AFTER the id, so the marker cannot be confused with either.
    """
    s = str(model_id or "")
    m = _MARKER_RE.match(s.strip())
    if not m:
        return None, s
    return m.group(1).lower(), m.group(2)


def mark(provider: str, model_id) -> str:
    """Prefix a provider marker exactly once."""
    s = str(model_id or "")
    prov, _ = split_marker(s)
    if prov or not s:
        return s
    return f"{provider}:{s}"


def prices_dir() -> Path:
    override = os.environ.get("CHEAPER_PROVIDER_PRICES_DIR")
    if override:
        return Path(override)
    return Path(os.path.expanduser("~")) / ".cheaper" / "provider-prices"


# --- normalisation (provider payload -> $/M rate entries) ---------------------

def _per_token_to_per_million(value) -> float | None:
    """OpenRouter publishes USD PER TOKEN as a decimal string. Decimal, not float, so
    ``"0.000002"`` becomes exactly 2.0 and both runtimes read the same number."""
    if value is None:
        return None
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("not a number")
    if d < 0:
        raise ValueError("negative price")
    return float(d * Decimal(1_000_000))


def _nonzero(value) -> bool:
    try:
        return Decimal(str(value)) != 0
    except (InvalidOperation, ValueError):
        return True  # unparseable charge: treat as present (fail closed)


def _openrouter_entry(pricing: dict) -> dict | None:
    if not isinstance(pricing, dict):
        return None
    # A per-request charge applies to EVERY call and is not a token rate.
    if _nonzero(pricing.get("request") or "0"):
        return None
    try:
        rin = _per_token_to_per_million(pricing.get("prompt"))
        rout = _per_token_to_per_million(pricing.get("completion"))
        if rin is None or rout is None:
            return None
        ent = {"in": rin, "out": rout}
        for src, dst in (("input_cache_read", "cacheRead"),
                         ("input_cache_write", "cacheWrite"),
                         ("input_cache_write_1h", "cacheWrite1h")):
            v = _per_token_to_per_million(pricing.get(src))
            if v is not None:
                ent[dst] = v
        reasoning = pricing.get("internal_reasoning")
        if reasoning is not None and _per_token_to_per_million(reasoning) != rout:
            return None  # reasoning billed apart from output: our split cannot price it
        ov = pricing.get("overrides")
        if ov:
            if not isinstance(ov, list) or len(ov) != 1 or not isinstance(ov[0], dict):
                return None
            o = ov[0]
            allowed = {"min_prompt_tokens", "prompt", "completion", "input_cache_read",
                       "input_cache_write", "input_cache_write_1h"}
            if set(o) - allowed or o.get("min_prompt_tokens") is None:
                return None
            lc_in = _per_token_to_per_million(o.get("prompt"))
            lc_out = _per_token_to_per_million(o.get("completion"))
            if lc_in is None or lc_out is None:
                return None
            lc = {"over": int(o["min_prompt_tokens"]) - 1, "in": lc_in, "out": lc_out}
            cr = _per_token_to_per_million(o.get("input_cache_read"))
            if cr is not None:
                lc["cacheRead"] = cr
            ent["longContext"] = lc
        return ent
    except (ValueError, TypeError):
        return None


def normalize_openrouter(payload) -> dict:
    """``/api/v1/models`` -> ``{lower-cased id: rate entry}``. Unpriceable rows omitted."""
    out: dict = {}
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return out
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            continue
        ent = _openrouter_entry(row.get("pricing"))
        if ent is not None:
            out[row["id"].strip().lower()] = ent
    return out


def _hf_entry(pricing: dict) -> dict | None:
    if not isinstance(pricing, dict):
        return None
    try:
        rin, rout = pricing.get("input"), pricing.get("output")
        if not isinstance(rin, (int, float)) or not isinstance(rout, (int, float)):
            return None
        if rin < 0 or rout < 0:
            return None
        ent = {"in": float(rin), "out": float(rout)}
        for src, dst in (("input_cache_read", "cacheRead"),
                         ("input_cache_write", "cacheWrite")):
            v = pricing.get(src)
            if isinstance(v, (int, float)) and v >= 0:
                ent[dst] = float(v)
        return ent
    except (TypeError, ValueError):
        return None


def normalize_hf(payload) -> dict:
    """``router.huggingface.co/v1/models`` -> ``{'org/model:provider': entry, ...}``.

    HF publishes USD PER MILLION as numbers (unlike OpenRouter). ``org/model`` gets an
    entry only when every listed provider's price is identical -- otherwise the served
    provider decides the price and an unpinned id cannot know it.
    """
    out: dict = {}
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        return out
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            continue
        mid = row["id"].strip().lower()
        provs = row.get("providers") if isinstance(row.get("providers"), list) else []
        entries = []
        complete = True
        for p in provs:
            if not isinstance(p, dict) or not isinstance(p.get("provider"), str):
                continue
            if p.get("status") not in (None, "live"):
                continue  # not serving: neither a price to quote nor a provider to pick
            ent = _hf_entry(p.get("pricing"))
            if ent is None:
                complete = False
                continue
            out[f"{mid}:{p['provider'].strip().lower()}"] = ent
            entries.append(ent)
        if entries and complete and all(e == entries[0] for e in entries):
            out[mid] = dict(entries[0])
    return out


NORMALIZERS = {"openrouter": normalize_openrouter, "hf": normalize_hf}


# --- snapshots -----------------------------------------------------------------

def write_snapshot(provider: str, day: str, models: dict, source: str) -> Path:
    """Atomically write one dated snapshot. Public price data only."""
    if provider not in PRICED_PROVIDERS:
        raise ValueError("unknown provider")
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", day or ""):
        raise ValueError("bad day")
    d = prices_dir() / provider
    d.mkdir(parents=True, exist_ok=True)
    doc = {"schema_version": 1, "provider": provider, "as_of": day,
           "source": str(source)[:200], "models": models}
    fd, tmp = tempfile.mkstemp(dir=str(d), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, sort_keys=True, separators=(",", ":"))
        os.replace(tmp, d / f"{day}.json")
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    invalidate()
    return d / f"{day}.json"


_SHEETS: dict = {}


def invalidate() -> None:
    _SHEETS.clear()


def _snapshot_days(provider: str) -> list[str]:
    try:
        names = os.listdir(prices_dir() / provider)
    except OSError:
        return []
    return sorted(m.group(1) for m in (_DAY_FILE_RE.match(n) for n in names) if m)


def load_sheet(provider: str, at: str) -> tuple[str | None, dict]:
    """``(snapshot day, models)`` for the newest snapshot dated on or before ``at``."""
    days = [d for d in _snapshot_days(provider) if d <= at]
    if not days:
        return None, {}
    day = days[-1]
    path = prices_dir() / provider / f"{day}.json"
    try:
        st = path.stat()
    except OSError:
        return None, {}
    key = (str(path), st.st_mtime_ns, st.st_size)
    hit = _SHEETS.get(key)
    if hit is not None:
        return day, hit
    if st.st_size > _SHEET_MAX_BYTES:
        return None, {}
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        models = doc.get("models") if isinstance(doc, dict) else None
        if not isinstance(models, dict):
            return None, {}
    except Exception:
        return None, {}
    if len(_SHEETS) > 64:
        _SHEETS.clear()
    _SHEETS[key] = models
    return day, models


def resolve(provider: str, rest: str, at: str) -> dict | None:
    """Rate entry for a provider-qualified id on ``at``, or None (unpriced)."""
    key = str(rest or "").strip().lower()
    if not key:
        return None
    if provider == "local":
        return {"id": f"local:{key}", "in": 0.0, "out": 0.0, "priceSource": "local",
                "sheetDay": None}
    if provider not in PRICED_PROVIDERS:
        return None
    day, models = load_sheet(provider, at)
    if not models:
        return None
    ent = models.get(key)
    if ent is None and provider == "hf":
        base, _, suffix = key.rpartition(":")
        if base and suffix in _HF_POLICIES:
            ent = models.get(base)  # only present when every provider charges the same
    if not isinstance(ent, dict) or not isinstance(ent.get("in"), (int, float)) \
            or not isinstance(ent.get("out"), (int, float)):
        return None
    out = dict(ent)
    out["id"] = f"{provider}:{key}"
    out["priceSource"] = provider
    out["sheetDay"] = day
    return out


def price_source(model_id, at: str | None = None) -> str:
    """'catalog', 'openrouter', 'hf', or 'unpriced' -- for display and audit."""
    import pricing  # late: pricing imports this module
    ent = pricing.resolve_model(model_id, at)
    if ent is None:
        return "unpriced"
    return ent.get("priceSource") or "catalog"


def cheapest_hf_provider(model: str, at: str,
                         in_tok: float = 1_000_000, out_tok: float = 1_000_000) -> str | None:
    """The live HF provider slug with the lowest price for ``model`` on ``at`` (#15).

    Ranked on a FIXED basket, so the choice does not depend on one request's token mix.
    Ties break on the provider name, so the same sheet always gives the same answer.
    """
    base = str(model or "").strip().lower()
    if not base or ":" in base.rpartition("/")[2]:
        return None
    _, models = load_sheet("hf", at)
    best = None
    for key, ent in models.items():
        head, colon, prov = key.rpartition(":")
        if not colon or head != base or not isinstance(ent, dict):
            continue
        cost = (in_tok / 1e6) * ent["in"] + (out_tok / 1e6) * ent["out"]
        cand = (cost, prov)
        if best is None or cand < best:
            best = cand
    return best[1] if best else None


async def refresh_snapshot(client, provider: str, url: str, day: str,
                           timeout: float = 5.0) -> int:
    """Fetch a public list WITHOUT credentials and snapshot it. Returns rows kept.

    Raises on any failure; callers treat a failed refresh as "no new snapshot", which
    leaves affected rows unpriced rather than guessed.
    """
    if provider not in PRICED_PROVIDERS:
        raise ValueError("unknown provider")
    resp = await client.get(url, headers={"accept": "application/json"}, timeout=timeout)
    resp.raise_for_status()
    if len(resp.content) > _SHEET_MAX_BYTES:
        raise ValueError("price list exceeds the download limit")
    models = NORMALIZERS[provider](resp.json())
    if not models:
        raise ValueError("price list held no priceable rows")
    write_snapshot(provider, day, models, url)
    return len(models)
