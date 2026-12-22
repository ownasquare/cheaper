"""The pinned price catalog for the baseline: the gateway's own `pricing` module, loaded WITHOUT the runtime catalog.

`CHEAPER_CATALOG_DISABLE_RUNTIME=1` is set before the import, so only the repo's bundled `model_prices.json` is read: the
runner never opens ~/.cheaper/catalog. Every dollar figure in the harness is `pricing.cost_of_model` on that file; the file's
sha256 is the manifest's `catalog_sha`. A model id or a price is never typed here: it is read from the catalog.
"""
from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_APP_DIR = Path(os.environ.get("BASELINE_APP_DIR") or HERE.parents[1] / "cli" / "assets" / "gateway" / "app")   # the override is for a copy of this directory (the mutation driver)
_cache: dict = {}


def load_pricing(app_dir=None):
    app_dir = str(app_dir or DEFAULT_APP_DIR)
    if app_dir in _cache:
        return _cache[app_dir]
    old = os.environ.get("CHEAPER_CATALOG_DISABLE_RUNTIME")
    os.environ["CHEAPER_CATALOG_DISABLE_RUNTIME"] = "1"
    try:
        if app_dir not in sys.path:
            sys.path.insert(0, app_dir)
        import pricing
    finally:                                   # the setting must not leak into a shared process (a pytest run)
        if old is None:
            os.environ.pop("CHEAPER_CATALOG_DISABLE_RUNTIME", None)
        else:
            os.environ["CHEAPER_CATALOG_DISABLE_RUNTIME"] = old
    _cache[app_dir] = pricing
    return pricing


def catalog_sha(app_dir=None) -> str:
    """The pinned catalog's own digest (`pricing.catalog_status()["digest"]`, without the sha256: prefix): what the analysis compares with."""
    return str(load_pricing(app_dir).catalog_status()["digest"]).replace("sha256:", "")


def cheapest_claude(pricing) -> dict:
    """The cheapest routing-eligible Claude model in the catalog: lowest cost of a nominal call (20,000 fresh input and 2,000 output tokens, the size of these tasks' calls).
    Whether it can carry the tasks is NOT proven by price; the preflight (one real call) is where that is checked."""
    doc = pricing._BUNDLED_DOC
    best = None
    for m in doc["models"]:
        if m.get("family") == "anthropic" and m.get("routingEligible") and str(m["id"]).startswith("claude-"):
            usd = pricing.cost_of_model(m["id"], in_tok=2e4, out_tok=2e3)
            if usd is not None and (best is None or usd < best[0]):
                best = (usd, m)
    return {"id": best[1]["id"], "tier": best[1]["tier"], "in_per_mtok": best[1]["in"], "out_per_mtok": best[1]["out"],
            "as_of": doc.get("as_of"), "nominal_usd": best[0]}


def call_usd(pricing, model_id: str, tokens: dict):
    """Provider-reported usage priced through the catalog; None when the model is unpriceable."""
    return pricing.cost_of_model(model_id, in_tok=tokens["in"], out_tok=tokens["out"], cache_read=tokens["cache_read"],
                                 cache_create_5m=tokens["cache_c5"], cache_create_1h=tokens["cache_c1"])


def max_known_rates(pricing) -> dict:
    """The highest rate of each class over EVERY model sheet in the pinned catalog (base and long-context). The fail-closed price."""
    best = {"in": 0.0, "out": 0.0, "cacheRead": 0.0, "cacheWrite": 0.0, "cacheWrite1h": 0.0}
    for entry in pricing._BUNDLED_DOC["models"]:
        for big in (0.0, 1e12):
            r = pricing.rates_for(entry, input_tokens=big)
            for k in best:
                best[k] = max(best[k], float(r[k] or 0.0))
    return best


def meter_usd(pricing, requested_model: str, served_model: str, tokens: dict) -> tuple:
    """(usd, rate_unknown). Fails CLOSED: the served model is priced through the catalog; when it has no price the call is priced at
    the MAXIMUM known rate of every class, never at zero and never at the requested model's cheaper rate."""
    usd = call_usd(pricing, served_model or requested_model, tokens)
    if usd is not None:
        return usd, False
    r = max_known_rates(pricing)
    return (tokens["in"] * r["in"] + tokens["out"] * r["out"] + tokens["cache_read"] * r["cacheRead"] + tokens["cache_c5"] * r["cacheWrite"]
            + tokens["cache_c1"] * r["cacheWrite1h"]) / 1e6, True
