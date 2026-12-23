"""brand.py: the Python twin of brand_core.js.

Server-side code needs to group and label rows by the SAME canonical harness the dashboard,
the CLI and the desktop show, so the resolver exists twice. It is deliberately small, exact and
ASCII-only (no regular expressions in the matching), and one fixture table,
``cli/test/fixtures/brand/resolve.json``, runs through both implementations: a drift between
them fails ``test_brand_parity.py`` and ``brand_parity.test.js``.

Provider (model family) resolution for a model id goes through the PRICE CATALOGUE only
(``pricing.resolve_model``), never ``pricing.detect_family``: the regex answers for ids the
catalogue cannot price (``ollama/mistral:7b`` reads as meta). Anything the catalogue cannot
resolve has no provider chip.

Nothing here edits or imports the router. A missing or unreadable registry file yields
``available() == False`` and every resolver degrades to "unknown", never an exception.
"""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any

_DIR = os.path.dirname(os.path.abspath(__file__))
REGISTRY_FILE = os.path.join(_DIR, "brand_registry.json")

_REG: dict | None = None
_IDX: dict | None = None
_LOADED_FROM: str | None = None
_TRIED = False  # the default file is read lazily ONCE; a failed load never falls back to it


def norm(s: Any) -> str:
    """ASCII lowercase, controls stripped, whitespace collapsed, at most 64 characters."""
    if not isinstance(s, str):
        return ""
    out: list[str] = []
    last_space = True  # leading whitespace is dropped
    for ch in s:
        c = ord(ch)
        if c in (9, 10, 11, 12, 13, 32):
            if not last_space:
                out.append(" ")
                last_space = True
            continue
        if c < 32 or c == 127:
            continue
        if 65 <= c <= 90:
            c += 32
        out.append(chr(c))
        last_space = False
    text = "".join(out)[:64]
    return text.rstrip(" ")


def _is_token_char(c: int) -> bool:  # [a-z0-9._-]
    return 97 <= c <= 122 or 48 <= c <= 57 or c in (46, 95, 45)


def _is_family_char(c: int) -> bool:  # [a-z0-9-]
    return 97 <= c <= 122 or 48 <= c <= 57 or c == 45


def _index_space(items: list[dict]) -> dict[str, dict]:
    by: dict[str, dict] = {}
    for e in items:
        for name in [e.get("key"), e.get("label"), e.get("labelLong")] + list(e.get("aliases") or []):
            n = norm(name)
            if n and n not in by:
                by[n] = e
    return by


def load(path: str | None = None) -> bool:
    """Read the wire registry. Returns False (and clears state) when it is missing or invalid."""
    global _REG, _IDX, _LOADED_FROM, _TRIED
    _TRIED = True
    p = path or REGISTRY_FILE
    try:
        with open(p, "r", encoding="utf-8") as f:
            reg = json.load(f)
        if reg.get("schema") != 1 or not isinstance(reg.get("harnesses"), list) or not isinstance(reg.get("providers"), list):
            raise ValueError("not a brand registry")
        key_aliases: dict[str, dict] = {}
        tokens: dict[str, dict] = {}
        for h in reg["harnesses"]:
            for name in [h.get("key")] + list(h.get("aliases") or []):
                n = norm(name)
                if n and n not in key_aliases:
                    key_aliases[n] = h
            for u in (h.get("match") or {}).get("ua") or []:
                if isinstance(u, dict) and u.get("verified") is True and u.get("token"):
                    tokens[u["token"]] = h
        _REG = reg
        _IDX = {
            "harness": _index_space(reg["harnesses"]),
            "provider": _index_space(reg["providers"]),
            "harness_key": {h["key"]: h for h in reg["harnesses"]},
            "provider_key": {p_["key"]: p_ for p_ in reg["providers"]},
            "key_aliases": key_aliases,
            "tokens": tokens,
        }
        _LOADED_FROM = p
        return True
    except (OSError, ValueError, KeyError, TypeError):
        _REG = None
        _IDX = None
        _LOADED_FROM = None
        return False


def available() -> bool:
    if not _TRIED:
        load()
    return _REG is not None


def registry() -> dict | None:
    available()
    return _REG


def harness(raw: Any) -> dict | None:
    """The registry harness entry for a name, key, label or alias; None when unknown."""
    if not available():
        return None
    n = norm(raw)
    return _IDX["harness"].get(n) if n else None  # type: ignore[index]


def provider(raw: Any) -> dict | None:
    if not available():
        return None
    n = norm(raw)
    return _IDX["provider"].get(n) if n else None  # type: ignore[index]


def _strip_family_suffix(s: str) -> str:
    """Strip ONE trailing ' (<[a-z0-9-]+>)', the OpenAI-compatible route's family suffix."""
    if len(s) < 5 or s[-1] != ")":
        return s
    open_at = s.rfind(" (")
    if open_at < 0:
        return s
    inner = s[open_at + 2:-1]
    if not inner or any(not _is_family_char(ord(ch)) for ch in inner):
        return s
    return s[:open_at]


def classify_source(source: Any) -> dict:
    """{key, basis, sub} for a stored request source. Exact key/alias, or the first token of a
    VERIFIED user-agent entry. No prefix, no substring: ``claude-cli-evil`` matches nothing."""
    out: dict = {"key": None, "basis": None, "sub": False}
    if not available():
        return out
    s = norm(source)
    if not s:
        return out
    out["sub"] = "subagent" in s or "sub-agent" in s or "sidechain" in s
    t = _strip_family_suffix(s)
    h = _IDX["key_aliases"].get(t)  # type: ignore[index]
    if h:
        out["key"], out["basis"] = h["key"], "reported"
        return out
    end = 0
    while end < len(t) and _is_token_char(ord(t[end])):
        end += 1
    tok = t[:end]
    if tok and tok in _IDX["tokens"]:  # type: ignore[index]
        out["key"], out["basis"] = _IDX["tokens"][tok]["key"], "reported"  # type: ignore[index]
    return out


def harness_of_row(harness_field: Any, source: Any) -> dict:
    """{key, basis, sub} for one stored row: the transcript's own harness field when it has
    one (the empty string and the literal 'unknown' count as empty), else the request source."""
    th = norm(harness_field)
    if th and th != "unknown":
        h = harness(harness_field)
        return {"key": h["key"] if h else None, "basis": "transcript", "sub": False}
    return classify_source(source)


def family_of(model_id: Any) -> str | None:
    """Provider key of a model id through the price catalogue only; None when it cannot say."""
    if not available() or not isinstance(model_id, str) or not model_id:
        return None
    try:
        import pricing  # flat module in this folder
        entry = pricing.resolve_model(model_id)
    except Exception:  # a pricing fault must never break a page or a row
        return None
    fam = entry.get("family") if isinstance(entry, dict) else None
    return fam if fam and fam in _IDX["provider_key"] else None  # type: ignore[index]


def level(raw: Any) -> str | None:
    """The reasoning level key for a raw value, folding xhigh and max as the gateway does."""
    if not available():
        return None
    n = norm(raw)
    # The fold describes the four-bucket data the gateway stores today; it is off once the
    # registry says the raw level is recorded (capabilities.effortRaw).
    if not ((_REG.get("capabilities") or {}).get("effortRaw") is True):  # type: ignore[union-attr]
        n = (_REG.get("effortFold") or {}).get(n, n)  # type: ignore[union-attr]
    for e in _REG["efforts"]:  # type: ignore[index]
        if e["key"] == n:
            return e["key"]
    return None


# ---- what the gateway serves and inlines -----------------------------------------------------

_CORE_FILE = os.path.join(_DIR, "brand_core.js")


def core_js() -> str:
    """The shared runtime's text, read per request like chart_primitives.js. A missing file is
    an empty string: the page keeps its built-in labels, which is better than a 500."""
    try:
        with open(_CORE_FILE, "r", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def registry_sha256() -> str | None:
    try:
        with open(REGISTRY_FILE, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def data_json() -> str:
    """The registry as one compact JSON text that cannot close its host <script> tag: the same
    escaping /report applies to its payload (<, >, & and the two JavaScript line separators).
    "null" when there is no registry, so the page's JSON.parse yields null and it falls back.

    ``coreSha256`` is left out: no page reads it (it is a build check; /healthz and /api/v1/brand carry it), and a
    64-hex literal in a served page is what a leaked dash.token looks like, which security.spec.js refuses outright."""
    if not available():
        return "null"
    page_reg = {k: v for k, v in _REG.items() if k != "coreSha256"}  # type: ignore[union-attr]
    text = json.dumps(page_reg, separators=(",", ":"), ensure_ascii=False)
    return (text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def healthz_block() -> dict:
    """Hashes only, no brand data: the unauthenticated /healthz shows which registry runs."""
    if not available():
        return {"error": "brand registry unavailable"}
    return {"schema": 1, "sha256": (registry_sha256() or "")[:16], "core": str((_REG or {}).get("coreSha256", ""))[:16],
            "etag": (_REG or {}).get("etag")}


def row_brand(*, harness_field: Any = None, source: Any = None, status: Any = 0, requested: Any = None,
              served: Any = None, requested_effort: Any = None, gateway: bool = True) -> dict | None:
    """The one `brand` object a row carries when a caller asks `include=brand`.

    Derived at read time from fields the row already has; nothing is stored. Honest by
    construction: an unrecognised client has key None (the page draws a neutral tile and the
    raw source), `served` is the model the gateway SENT upstream (never claimed as what the
    provider ran), and reasoning is only ever what the caller asked for ("applied" needs the
    router owner's capture and is always None here). None when there is no registry.
    """
    if not available():
        return None
    h = harness_of_row(harness_field, source)
    try:
        st = int(status or 0)
    except (TypeError, ValueError):
        st = 0
    lv = level(requested_effort) if requested_effort not in (None, "") else None
    if st and not (200 <= st < 300):
        served_basis = "not-served"
    else:
        served_basis = "gateway-sent" if gateway else "transcript-reported"
    return {
        "v": 1,
        "harness": {"key": h["key"], "basis": h["basis"], "sub": bool(h["sub"])},
        "model": {"servedBasis": served_basis, "status": st,
                  "requestedFamily": family_of(requested), "servedFamily": family_of(served)},
        "effort": {"scale": "4-level", "requested": lv, "served": None,
                   "basis": "requested-only" if lv else "unknown"},
        "layers": None,
    }


def audit_sources(source_counts: dict, model_counts: dict, total: int, top: int = 200) -> dict:
    """What the gateway's own stored strings resolve to: sanitised strings and counts only,
    never a prompt. This is how a real user-agent string is captured before it is marked
    verified, and how many models fall to the neutral tile is measured."""
    srcs, unresolved_src = [], 0
    for src, n in sorted(source_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:top]:
        c = classify_source(src)
        srcs.append({"source": src, "calls": n, "resolved": c["key"], "basis": c["basis"]})
        if not c["key"]:
            unresolved_src += n
    mods, unresolved_mod = [], 0
    for mid, n in sorted(model_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:top]:
        fam = family_of(mid)
        mods.append({"model": mid, "calls": n, "family": fam})
        if not fam:
            unresolved_mod += n
    return {"sources": srcs, "models": mods, "unresolvedSourceCalls": unresolved_src,
            "unresolvedModelCalls": unresolved_mod, "totalCalls": total}
