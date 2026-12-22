"""Faithful Python port of the peek CLI's classify.js + pricing.js.

Mirrors, regex-for-regex:
  - cli/src/peek/classify.js  (TIERS, rank, CHEAP_SIGNALS, TOP_SIGNALS, model_tier)
  - cli/src/peek/pricing.js   (BUCKET, detect_family, rate, cost_of, estimate_call)

so the live gateway can compute the same real-dollar savings estimate that the
`peek` CLI reports.

PRICES ARE NOT DUPLICATED HERE. They are loaded from ``model_prices.json``, which
is generated from ``cli/src/peek/models.js`` by ``cli/scripts/sync-prices.js``.
Two hand-maintained copies of a price table is precisely how this file drifted a
full model generation behind the CLI — pricing Opus 5 traffic at retired Opus 4
rates and overstating every session threefold. The gateway's figures are shown to
the user without a "~" (they are the exact path), so a divergence here is an
authoritative-looking wrong number.

To change a price: edit the JS catalog, run ``node cli/scripts/sync-prices.js``.
Never edit the JSON or hardcode a rate in this file.

Pure stdlib (``json``, ``re``), no external dependencies.
"""

from __future__ import annotations

import json
import hashlib
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone

import provider_prices

# --- classify.js -----------------------------------------------------------

# Tier ordering: index is the rank (higher = more capable).
TIERS = ["haiku", "sonnet", "opus"]


def rank(tier: str | None) -> int:
    """Mirror JS Array.prototype.indexOf: -1 if not present."""
    try:
        return TIERS.index(tier)  # type: ignore[arg-type]
    except ValueError:
        return -1


# Word-boundaried so "mini" doesn't fire inside "geMINI", etc.
CHEAP_SIGNALS = re.compile(
    r"(\bhaiku|\bmini\b|\bnano\b|\bflash\b|\blite\b|\bsmall\b|\binstant\b|"
    r"\b8b\b|\b7b\b|\b3b\b|\btiny\b|\bmicro\b|\bembed)",
    re.IGNORECASE,
)
TOP_SIGNALS = re.compile(
    r"(\bopus|\bultra\b|[-\s]pro\b|\breasoner\b|\bthinking\b|\bo1\b|\bo3\b|"
    r"\bo4\b|\b405b\b|\b72b\b|\blarge\b|grok-4|grok-3\b|deepseek-r1|\bqwq\b)",
    re.IGNORECASE,
)


def model_tier(model_id: str | None) -> str | None:
    """Map an arbitrary model id to a coarse capability tier (haiku|sonnet|opus).

    CATALOG FIRST, then name signals, then FAIL CLOSED -- mirroring
    ``classify.js::modelTier`` step for step. Both halves of that order matter and both
    were wrong here:

      * **Catalog first.** A tier reviewed alongside the price beats a guess from the
        name, and in this catalog the two DISAGREE for 16 of the entries -- capability
        rank and price rank genuinely diverge (see the note on CATALOG in models.js).
        ``claude-fable-5`` and ``claude-mythos-5`` are catalogued ``opus`` and read as
        ``sonnet`` from their names; every ``*-flash`` Gemini is catalogued ``sonnet``
        and read as ``haiku``; ``grok-4.3`` is catalogued ``sonnet`` and read as
        ``opus``. ``estimate_call`` derives BOTH the ceiling and the downgrade target
        from this answer, so a name-only tier priced the counterfactual against the
        wrong bucket in either direction -- inventing a downgrade that never existed, or
        erasing one that did -- while the CLI, asking the same question of the same
        catalog, answered differently.
      * **Fail closed.** The old fallback returned ``"sonnet"`` for anything the two
        regexes missed, which silently ASSERTS mid capability for every unrecognized
        model, including every model released after ``CATALOG_AS_OF``. ``None`` means
        "we cannot show a cheaper model would do", and the caller then declines to claim
        anything rather than routing on an invented capability claim.

    Cheap signals still win over top signals for an UNCATALOGUED id (e.g. "o3-mini").
    """
    m = str(model_id or "").lower()
    if not m:
        return None
    entry = resolve_model(model_id)
    if entry and entry.get("tier"):
        return entry["tier"]
    # Name signals are a fallback for models we hold no catalog entry for.
    if CHEAP_SIGNALS.search(m):
        return "haiku"
    if TOP_SIGNALS.search(m):
        return "opus"
    return None


# --- price catalog (generated; see module docstring) --------------------------

_PRICES_PATH = os.path.join(os.path.dirname(__file__), "model_prices.json")
_CATALOG_MAX_BYTES = 2 * 1024 * 1024
_MODEL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._:@/-]{0,127}$")
_FAMILY_RE = re.compile(r"^[a-z0-9_-]{1,32}$")
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

with open(_PRICES_PATH, encoding="utf-8") as _fh:
    _BUNDLED_DOC = json.load(_fh)


def runtime_catalog_path() -> str:
    override = os.environ.get("CHEAPER_CATALOG_FILE")
    if override:
        return os.path.abspath(os.path.expanduser(override))
    return os.path.join(os.path.expanduser("~"), ".cheaper", "catalog", "current.json")


def _valid_day(value: object) -> bool:
    if not isinstance(value, str) or not _DAY_RE.fullmatch(value):
        return False
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%Y-%m-%d") == value
    except ValueError:
        return False


def _catalog_canonical(value: object) -> str:
    """Validation-time canonicalization, byte-equivalent to models.js::canonical."""
    model_id = str(value or "").lower().strip()
    model_id = re.sub(r"^[a-z0-9_-]+/", "", model_id)
    model_id = re.sub(r"^(?:[a-z]{2}\.|global\.)?anthropic\.", "", model_id)
    model_id = re.sub(r"@\d{8}$", "", model_id)
    model_id = re.sub(r"-\d{8}$", "", model_id)
    model_id = re.sub(r"-(?:latest|preview|exp)$", "", model_id)
    return model_id.replace(".", "-")


def _validate_rate_sheet(sheet: object, label: str, errors: list[str], require_base: bool) -> None:
    if not isinstance(sheet, dict):
        errors.append(label + " must be an object")
        return
    for key in (("in", "out") if require_base else ()):
        value = sheet.get(key)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
            errors.append(label + "." + key + " is required and positive")
    for key in ("in", "out", "cacheRead", "cacheWrite", "cacheWrite1h"):
        if key not in sheet:
            continue
        value = sheet[key]
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not 0 <= value <= 1000:
            errors.append(label + "." + key + " is outside 0-1000")


def validate_catalog_document(doc: object) -> list[str]:
    """Return every structural error; an empty list means the document is safe."""
    errors: list[str] = []
    if not isinstance(doc, dict):
        return ["document must be an object"]
    if doc.get("schema_version") != 1:
        errors.append("schema_version must be 1")
    if not _valid_day(doc.get("as_of")):
        errors.append("as_of must be a real YYYY-MM-DD date")
    models = doc.get("models")
    if not isinstance(models, list) or not 1 <= len(models) <= 2000:
        errors.append("models must contain 1-2000 entries")
        models = []
    names: dict[str, dict] = {}
    for index, entry in enumerate(models):
        label = f"models[{index}]"
        if not isinstance(entry, dict):
            errors.append(label + " must be an object")
            continue
        if not _MODEL_ID_RE.fullmatch(str(entry.get("id", ""))):
            errors.append(label + ".id is invalid")
        if not _FAMILY_RE.fullmatch(str(entry.get("family", ""))):
            errors.append(label + ".family is invalid")
        if entry.get("tier") not in TIERS:
            errors.append(label + ".tier is invalid")
        _validate_rate_sheet(entry, label, errors, True)
        aliases = entry.get("aliases", [])
        if not isinstance(aliases, list):
            errors.append(label + ".aliases must be an array")
            aliases = []
        for name in [entry.get("id"), *aliases]:
            if not _MODEL_ID_RE.fullmatch(str(name or "")):
                errors.append(label + " has an invalid alias")
                continue
            key = _catalog_canonical(name)
            if key in names and names[key] is not entry:
                errors.append("duplicate canonical model id or alias: " + key)
            else:
                names[key] = entry
        long_context = entry.get("longContext")
        if long_context is not None:
            _validate_rate_sheet(long_context, label + ".longContext", errors, True)
            if not isinstance(long_context, dict) or not isinstance(long_context.get("over"), int) \
                    or isinstance(long_context.get("over"), bool) or long_context.get("over", 0) < 1:
                errors.append(label + ".longContext.over must be a positive integer")
        window = entry.get("window")
        if window is not None:
            _validate_rate_sheet(window, label + ".window", errors, True)
            if isinstance(window, dict):
                if window.get("from") is not None and not _valid_day(window.get("from")):
                    errors.append(label + ".window.from is invalid")
                if window.get("until") is not None and not _valid_day(window.get("until")):
                    errors.append(label + ".window.until is invalid")
                if _valid_day(window.get("from")) and _valid_day(window.get("until")) \
                        and window["from"] > window["until"]:
                    errors.append(label + ".window.from must not be after .until")
        speed = entry.get("speed")
        if speed is not None:
            if not isinstance(speed, dict) or "fast" not in speed:
                errors.append(label + ".speed.fast is required")
            else:
                _validate_rate_sheet(speed["fast"], label + ".speed.fast", errors, True)
        if not isinstance(entry.get("routingEligible"), bool):
            errors.append(label + ".routingEligible must be boolean")
    targets = doc.get("route_targets")
    if not isinstance(targets, dict):
        errors.append("route_targets must be an object")
    else:
        for family, tiers in targets.items():
            if not _FAMILY_RE.fullmatch(str(family)) or not isinstance(tiers, dict):
                errors.append("route_targets." + str(family) + " must be an object")
                continue
            for tier in TIERS:
                model_id = tiers.get(tier)
                key = _catalog_canonical(model_id)
                entry = names.get(key)
                if not _MODEL_ID_RE.fullmatch(str(model_id or "")):
                    errors.append(f"route_targets.{family}.{tier} is invalid")
                elif entry is None:
                    errors.append(f"route_targets.{family}.{tier} is not catalogued")
                elif entry.get("family") != family:
                    errors.append(f"route_targets.{family}.{tier} crosses families")
                elif entry.get("tier") != tier:
                    published_tier = any(
                        model.get("family") == family and model.get("tier") == tier
                        for model in models
                    )
                    reviewed_missing_tier_fallback = (
                        TIERS.index(entry.get("tier")) < TIERS.index(tier)
                        and not published_tier
                    )
                    if not reviewed_missing_tier_fallback:
                        errors.append(f"route_targets.{family}.{tier} is an unsafe tier substitution")
                if entry is not None and entry.get("family") == family \
                        and entry.get("routingEligible") is False:
                    errors.append(f"route_targets.{family}.{tier} is not approved for routing")
    expected_representative = _tier_targets_to_buckets(targets) if isinstance(targets, dict) \
        and all(isinstance(row, dict) and all(tier in row for tier in TIERS)
                for row in targets.values()) else None
    if doc.get("representative") != expected_representative:
        errors.append("representative must exactly project route_targets")
    return errors


def _tier_targets_to_buckets(targets: dict) -> dict:
    return {
        family: {"cheap": tiers["haiku"], "mid": tiers["sonnet"], "top": tiers["opus"]}
        for family, tiers in targets.items()
    }


def _derive_candidates(doc: dict) -> dict:
    result: dict[str, dict[str, list[str]]] = {}
    for family, targets in doc["route_targets"].items():
        result[family] = {}
        for tier in TIERS:
            ordered = [targets[tier]]
            for entry in doc["models"]:
                if entry["family"] != family or entry["tier"] != tier \
                        or entry.get("routingEligible") is not True:
                    continue
                ordered.append(entry["id"])
                ordered.extend(entry.get("aliases") or [])
            result[family][tier] = list(dict.fromkeys(ordered))
    return result


_CATALOG_META: dict = {}
_RUNTIME_STAMP: tuple | None = None


def _activate_catalog(doc: dict, source: str, path: str | None, error: str | None = None) -> None:
    global CATALOG, CATALOG_AS_OF, REPRESENTATIVE, ROUTE_TARGETS, ROUTE_CANDIDATES, _CATALOG_META
    CATALOG = doc["models"]
    CATALOG_AS_OF = doc["as_of"]
    ROUTE_TARGETS = doc["route_targets"]
    REPRESENTATIVE = _tier_targets_to_buckets(ROUTE_TARGETS)
    # Derive from the validated models/targets. A redundant remote candidate list is
    # informative for other consumers but must not smuggle an unvalidated model id into
    # an upstream request.
    ROUTE_CANDIDATES = _derive_candidates(doc)
    canonical_bytes = json.dumps(
        doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    _CATALOG_META = {
        "source": source,
        "path": path,
        "as_of": CATALOG_AS_OF,
        "digest": "sha256:" + hashlib.sha256(canonical_bytes).hexdigest(),
        "error": error,
    }


def _read_runtime_document(path: str) -> tuple[dict, tuple]:
    stat = os.stat(path)
    if not 0 < stat.st_size <= _CATALOG_MAX_BYTES:
        raise ValueError("catalog file size is invalid")
    with open(path, encoding="utf-8") as fh:
        doc = json.load(fh)
    errors = validate_catalog_document(doc)
    if errors:
        raise ValueError("; ".join(errors))
    if doc["as_of"] < _BUNDLED_DOC["as_of"]:
        raise ValueError("catalog is older than the bundled floor")
    return doc, (stat.st_mtime_ns, stat.st_size)


def reload_catalog_if_changed() -> bool:
    """Reload a changed local catalog; retain the active last-good data on failure."""
    global _RUNTIME_STAMP
    path = runtime_catalog_path()
    disabled = os.environ.get("CHEAPER_CATALOG_DISABLE_RUNTIME", "").lower() in ("1", "true")
    if disabled:
        return False
    try:
        stat = os.stat(path)
        stamp = (stat.st_mtime_ns, stat.st_size)
        if stamp == _RUNTIME_STAMP:
            return False
        doc, stamp = _read_runtime_document(path)
        _activate_catalog(doc, "operator-file" if os.environ.get("CHEAPER_CATALOG_FILE") else "official-repository", path)
        _RUNTIME_STAMP = stamp
        invalidate_catalog_cache()
        return True
    except FileNotFoundError:
        if _CATALOG_META.get("source") != "bundled":
            _activate_catalog(_BUNDLED_DOC, "bundled", None)
            _RUNTIME_STAMP = None
            invalidate_catalog_cache()
            return True
        return False
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        try:
            stat = os.stat(path)
            _RUNTIME_STAMP = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            pass
        _CATALOG_META["error"] = str(exc)
        return False


def catalog_status() -> dict:
    status = dict(_CATALOG_META)
    approved = sum(entry.get("routingEligible") is True for entry in CATALOG)
    status.update({
        "model_count": len(CATALOG),
        "routing_eligible_count": approved,
        "quarantined_count": len(CATALOG) - approved,
        "quarantined_models": [
            entry["id"] for entry in CATALOG if entry.get("routingEligible") is False
        ],
    })
    return status


def route_candidates_for(family: str, tier: str) -> list[str]:
    return list((ROUTE_CANDIDATES.get(family) or {}).get(tier) or [])


def install_catalog_document(raw: bytes | str) -> dict:
    """Validate and atomically install a downloaded catalog without exposing secrets."""
    payload = raw.encode("utf-8") if isinstance(raw, str) else raw
    if not 0 < len(payload) <= _CATALOG_MAX_BYTES:
        raise ValueError("catalog file size is invalid")
    doc = json.loads(payload.decode("utf-8"))
    errors = validate_catalog_document(doc)
    if errors:
        raise ValueError("; ".join(errors))
    if doc["as_of"] < max(_BUNDLED_DOC["as_of"], CATALOG_AS_OF):
        raise ValueError("catalog would roll back the active catalog")
    target = runtime_catalog_path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if os.path.isfile(target):
        try:
            _read_runtime_document(target)
            shutil.copyfile(target, os.path.join(os.path.dirname(target), "last-good.json"))
        except (OSError, ValueError, json.JSONDecodeError):
            pass
    fd, temporary = tempfile.mkstemp(prefix="catalog-", suffix=".json", dir=os.path.dirname(target))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload.rstrip(b"\n") + b"\n")
        os.chmod(temporary, 0o600)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    reload_catalog_if_changed()
    return catalog_status()


_activate_catalog(_BUNDLED_DOC, "bundled", None)
if os.environ.get("CHEAPER_CATALOG_DISABLE_RUNTIME", "").lower() not in ("1", "true"):
    try:
        _doc, _RUNTIME_STAMP = _read_runtime_document(runtime_catalog_path())
        _activate_catalog(
            _doc,
            "operator-file" if os.environ.get("CHEAPER_CATALOG_FILE") else "official-repository",
            runtime_catalog_path(),
        )
    except FileNotFoundError:
        pass
    except (OSError, ValueError, json.JSONDecodeError) as _catalog_error:
        _CATALOG_META["error"] = str(_catalog_error)

# tier name (haiku|sonnet|opus) -> pricing bucket (cheap|mid|top)
BUCKET = {"haiku": "cheap", "sonnet": "mid", "opus": "top"}


def normalize_id(model_id: str | None) -> str:
    """Strip provider prefixes, dated snapshots and version suffixes.

    Mirrors normalizeId() in models.js so ``us.anthropic.claude-opus-5``,
    ``claude-opus-5-20260101`` and ``claude-opus-5`` all resolve alike.
    """
    m = str(model_id or "").lower().strip()
    if not m:
        return ""
    m = re.sub(r"^[a-z0-9_-]+/", "", m)
    m = re.sub(r"^(?:[a-z]{2}\.|global\.)?anthropic\.", "", m)
    m = re.sub(r"@\d{8}$", "", m)
    m = re.sub(r"-\d{8}$", "", m)
    m = re.sub(r"-(?:latest|preview|exp)$", "", m)
    return m


def canonical(model_id: str | None) -> str:
    """Canonical comparison form. Providers mix `.` and `-`; both collapse to `-`."""
    return normalize_id(model_id).replace(".", "-")


def _entry_matches(candidate_canonical: str, entry: dict) -> bool:
    """EXACT match (after normalization), never prefix. Mirrors entryMatches() in models.js.

    Prefix matching fails OPEN: an id the catalog has never seen inherits a sibling's
    rate. `claude-opus-4-9` used to resolve to `claude-opus-4` and price at the retired
    $15/$75 -- a 3x overstatement, and the exact shape of the incident this catalog was
    built to prevent. It also made the "unknown => unpriceable" rule unreachable, and
    left no catalog diff for review or alarms to catch.

    Exact matching fails CLOSED. Legitimate spelling variants are handled by
    normalize_id() (provider prefixes, dated snapshots) or by an explicit `aliases`
    list on the entry -- never implicitly.

    THIS FUNCTION IS NOW THE SPECIFICATION, not the hot path. ``resolve_model`` looks the
    candidate up in ``_catalog_index()`` (an O(1) dict) instead of scanning; the index is
    built to satisfy exactly this predicate, and
    ``test_metrics.py::test_the_resolution_index_matches_a_brute_force_scan_id_for_id``
    proves the two agree for every id and alias in the catalog plus the fail-closed
    near-misses above. Change the predicate and you MUST change the index build with it.
    """
    if canonical(entry["id"]) == candidate_canonical:
        return True
    for alias in entry.get("aliases") or []:
        if canonical(alias) == candidate_canonical:
            return True
    return False


# --- resolution index + date-scoped memo --------------------------------------
#
# WHY THIS EXISTS (performance), and WHY THE KEY CARRIES A DATE (correctness).
#
# resolve_model() used to LINEAR-SCAN the whole catalog and re-canonicalise every entry
# id -- five regex substitutions each -- on every single call. Metrics.summary() with no
# session filter walks up to max_rows=5000 rows and resolves ~7 models per row, and the
# gateway's /ws pushes that summary on EVERY routed request plus a 5s heartbeat, per
# connected dashboard client. Measured on this machine over 5,000 synthetic rows:
# 35,000 resolve_model() calls, 677,266 per-entry comparisons, 1.185s of wall clock
# inside ONE summary().
#
# The obvious cache -- "model_id -> entry" -- would be a PRICING BUG dressed as an
# optimisation. An entry's rates are DATE-SCOPED (`window`), so the same id legitimately
# resolves to different rates on either side of a promo boundary. A date-blind cache
# warmed during Gemini 3.8 Flash's introductory window would keep serving that rate
# after the window closes, with no code change and no data change to point at. That is
# the very failure
# the `at` parameter was introduced to close. So the memo below is keyed on
# (canonical id, day) and NOTHING may collapse it to a single key.
#
# Two further properties this cache must keep, because tests and future catalog edits
# depend on them:
#   * CATALOG is mutable at runtime (the suite transcribes a promotional window onto an
#     entry for the length of a test). The index is stamped with the catalog's identity
#     and length, and every memo entry carries a COPY of the window it was computed
#     from, so an in-place edit invalidates itself on the next lookup instead of serving
#     a stale price. `invalidate_catalog_cache()` is the explicit belt-and-braces hook.
#   * Entries with NO window are date-independent by construction, so they are returned
#     straight from the index and never memoised per day -- there is no date for a cache
#     to get wrong, and no per-day garbage to accumulate.
_CACHE_EPOCH = 0
# ONE global holding (stamp, index), so the pair is published in a single assignment.
# The gateway serves /metrics and /ws from multiple threads; storing the stamp and the
# dict in two globals lets a racing reader pair a NEW stamp with an OLD index and skip
# the rebuild it needed. A single tuple cannot be torn.
_INDEX: tuple | None = None
# raw model id -> canonical form. Pure function of the id and of the module-level
# regexes, so it needs no invalidation -- only a bound, because model ids arrive from
# request traffic and the key space must not be attacker-growable.
_CANON_CACHE: dict[str, str] = {}
_CANON_CACHE_MAX = 4096
# (canonical id, day) -> (window snapshot, resolved entry). ONLY windowed entries land
# here; see the note above.
_RESOLVED: dict[tuple, tuple] = {}
_RESOLVED_MAX = 4096


def invalidate_catalog_cache() -> None:
    """Drop every memoised resolution.

    Call this after mutating ``CATALOG`` in place in a way the automatic stamping cannot
    see -- editing an existing entry's ``id`` or ``aliases``. Adding or removing an entry
    (length change), replacing the list, and adding/removing/editing a ``window`` are all
    detected without help; this is the escape hatch for everything else. Production never
    needs it: production refreshes replace the whole catalog and call this hook.
    """
    global _INDEX, _CACHE_EPOCH
    _CACHE_EPOCH += 1
    _INDEX = None
    _RESOLVED.clear()
    _CANON_CACHE.clear()


def _canon_cached(model_id: str | None) -> str:
    """``canonical()`` with a bounded memo. Same answer, five fewer regex passes."""
    if not isinstance(model_id, str):
        return canonical(model_id)
    hit = _CANON_CACHE.get(model_id)
    if hit is None:
        hit = canonical(model_id)
        if len(_CANON_CACHE) >= _CANON_CACHE_MAX:
            _CANON_CACHE.clear()
        _CANON_CACHE[model_id] = hit
    return hit


def _catalog_index() -> dict[str, dict]:
    """canonical id (and alias) -> catalog entry, rebuilt when the catalog changes.

    ``setdefault`` in CATALOG order, id before aliases, reproduces the old scan's
    first-match-wins tie-break EXACTLY: the scan took the first entry whose id or alias
    matched, checking the id first, so the first writer of a key must win here too. Two
    entries claiming the same canonical id is a catalog bug either way -- the point is
    that indexing must not silently change WHICH of them gets picked.
    """
    global _INDEX
    stamp = (id(CATALOG), len(CATALOG), _CACHE_EPOCH)
    cached = _INDEX
    if cached is not None and cached[0] == stamp:
        return cached[1]
    idx: dict[str, dict] = {}
    for entry in CATALOG:
        idx.setdefault(canonical(entry["id"]), entry)
        for alias in entry.get("aliases") or []:
            idx.setdefault(canonical(alias), entry)
    _INDEX = (stamp, idx)
    return idx


def today_utc() -> str:
    """Today, UTC, as YYYY-MM-DD. The default pricing date -- see resolve_model()."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _in_window(win: dict | None, at: str | None) -> bool:
    if not win or not at:
        return False
    if win.get("from") and at < win["from"]:
        return False
    if win.get("until") and at > win["until"]:
        return False
    return True


def resolve_model(model_id: str | None, at: str | None = None) -> dict | None:
    """Catalog entry for a model, or None when we hold no published price.

    ``at`` (YYYY-MM-DD) is the date to price AT. It deliberately does NOT default to
    CATALOG_AS_OF: a frozen default keeps an expired promotional window open forever.
    Mirrors resolveModel() in models.js.

    MEMOISED, and the memo key CARRIES THE DAY -- see the block comment above
    ``_catalog_index``. The old body scanned the whole catalog and re-canonicalised every
    entry id on every call (677,266 string comparisons for one 5,000-row summary); this
    one is an O(1) dict hit plus, for the handful of entries that actually carry a
    promotional window, a (canonical id, day)-keyed lookup. Answers are byte-identical to
    the scan -- that equivalence is asserted id-for-id by
    ``test_the_resolution_index_matches_a_brute_force_scan_id_for_id``, and the date
    sensitivity by ``test_the_resolution_memo_key_includes_the_day``.

    The returned dict is SHARED, not a defensive copy -- exactly as before, where the
    no-window branch returned the CATALOG entry itself. Callers must treat it as
    read-only; ``rates_for`` already builds its own dict rather than mutating this one.
    """
    # PROVIDER-QUALIFIED ids (``openrouter:`` / ``hf:`` / ``tgi:``) -- see
    # provider_prices.py. OpenRouter forwards vendor ids at the vendor's list price, so
    # the reviewed catalog answers first and the provider's own dated sheet only fills
    # SKUs the catalog does not carry (``:free``, ``:batch``, models newer than it). HF
    # and TGI never consult the vendor catalog: a hosted open-weight call is not the
    # model author's first-party API price. Mirrors resolveModel() in models.js.
    if isinstance(model_id, str) and ":" in model_id:
        prov, rest = provider_prices.split_marker(model_id)
        if prov:
            if prov == "openrouter":
                ent = resolve_model(rest, at)
                if ent is not None:
                    return ent
            return provider_prices.resolve(prov, rest, at or today_utc())
    cand = _canon_cached(model_id)
    if not cand:
        return None
    best = _catalog_index().get(cand)
    if best is None:
        return None
    win = best.get("window")
    if not win:
        # No dated window: this entry's resolution cannot depend on `at` at all, so
        # there is nothing to merge, nothing to memoise per day, and no date for a
        # cache to get wrong. Read live from the index so a window transcribed onto the
        # entry later is picked up on the very next call.
        return best
    day = at or today_utc()
    key = (cand, day)
    hit = _RESOLVED.get(key)
    # hit[0] is a COPY of the window this answer was computed from. Comparing it to the
    # live one catches a window that was replaced OR edited in place, so a mutated
    # catalog can never be served a stale promotional rate. A <=7-key dict compare, on a
    # path that used to canonicalise ~80 catalog ids. The copy is SHALLOW, which is
    # sufficient because every field a window may carry is a scalar
    # (from/until/in/out/cacheRead/cacheWrite/cacheWrite1h) -- if a nested field is ever
    # added to `window` in models.js, this must become a deep snapshot or the guard stops
    # seeing edits inside it.
    if hit is not None and hit[0] == win:
        return hit[1]
    if _in_window(win, day):
        merged = dict(best)
        promo = {k: v for k, v in win.items() if k not in ("from", "until")}
        merged.update(promo)
        resolved = merged
    else:
        resolved = best
    if len(_RESOLVED) >= _RESOLVED_MAX:
        # Bounded, and cleared wholesale rather than evicted one key at a time: the
        # working set is (windowed models x days on screen), so a clear costs one cold
        # rebuild and never a wrong price.
        _RESOLVED.clear()
    _RESOLVED[key] = (dict(win), resolved)
    return resolved


def rates_for(entry: dict | None, input_tokens: float = 0.0,
              speed: str | None = None, service_tier: str | None = None) -> dict | None:
    """Effective per-token rates, after long-context / speed / service-tier rules."""
    if not entry:
        return None
    r = {
        "in": entry["in"],
        "out": entry["out"],
        "cacheRead": entry.get("cacheRead"),
        "cacheWrite": entry.get("cacheWrite"),
        "cacheWrite1h": entry.get("cacheWrite1h"),
    }

    lc = entry.get("longContext")
    if lc and input_tokens > lc["over"]:
        base_in = entry["in"]
        if r["cacheWrite"] is not None:
            r["cacheWrite"] = lc["in"] * (entry["cacheWrite"] / base_in)
        if r["cacheWrite1h"] is not None:
            r["cacheWrite1h"] = lc["in"] * (entry["cacheWrite1h"] / base_in)
        r["in"] = lc["in"]
        r["out"] = lc["out"]
        if lc.get("cacheRead") is not None:
            r["cacheRead"] = lc["cacheRead"]

    fast = (entry.get("speed") or {}).get("fast")
    if speed == "fast" and fast:
        scale = fast["in"] / r["in"]
        r = {
            "in": fast["in"],
            "out": fast["out"],
            "cacheRead": None if r["cacheRead"] is None else r["cacheRead"] * scale,
            "cacheWrite": None if r["cacheWrite"] is None else r["cacheWrite"] * scale,
            "cacheWrite1h": None if r["cacheWrite1h"] is None else r["cacheWrite1h"] * scale,
        }

    mult = 0.5 if service_tier == "batch" else 1.8 if service_tier == "priority" else 1.0
    if mult != 1.0:
        for k in ("in", "out", "cacheRead", "cacheWrite", "cacheWrite1h"):
            if r[k] is not None:
                r[k] *= mult

    # Fall back only within a model's own sheet: no published cache discount means
    # cache traffic bills at that model's input rate. Never borrow another model's.
    if r["cacheRead"] is None:
        r["cacheRead"] = r["in"]
    if r["cacheWrite"] is None:
        r["cacheWrite"] = r["in"]
    if r["cacheWrite1h"] is None:
        r["cacheWrite1h"] = r["cacheWrite"]
    return r


def is_priceable(model_id: str | None, at: str | None = None) -> bool:
    """True when published rates exist for this exact model ON A GIVEN DAY.

    ``at`` (YYYY-MM-DD) mirrors ``isPriceable(modelId, {at})`` in pricing.js, and it is
    not decorative: a caller that PRICES a row at the row's own day must ask the
    priceability question at that same day. When the two ran in different time frames --
    priceability at TODAY, the price at the row's date -- a catalog refresh, or simply
    the clock crossing a promotional boundary, could flip an already-read historical
    figure with no code change and no data change. Same question, same date.

    ``at=None`` keeps the old behaviour (resolve at today), because that is the honest
    answer to the different question "can we price this model right now?" -- which is
    what ``estimate_call`` below, and callers with no row in hand, are actually asking.
    ``store.py`` and ``reporting.py`` predate this parameter and call
    ``resolve_model(model, pday) is not None`` directly; those are the same expression.
    """
    return resolve_model(model_id, at) is not None


def representative_for(family: str | None, tier_name: str | None) -> str | None:
    fam = REPRESENTATIVE.get(family or "")
    if not fam:
        return None
    return fam.get(BUCKET.get(tier_name or "", "mid")) or fam.get("mid")


def same_model(a: str | None, b: str | None) -> bool:
    """Whether two provider spellings resolve to the same priced catalog entry."""
    left = resolve_model(a)
    right = resolve_model(b)
    if left is not None and right is not None:
        return left["id"] == right["id"]
    if left is not None or right is not None:
        return False
    return normalize_id(a) == normalize_id(b)

# Ordered, case-insensitive family-detection patterns (same order as pricing.js).
_FAMILY_PATTERNS: list[tuple[str, re.Pattern]] = [
    # `fable` and `mythos` name real, catalogued Anthropic top-tier models
    # (`claude-fable-5`, `claude-mythos-5`, `claude-mythos`, alias
    # `claude-mythos-preview`). They were present in the JS alternation and ABSENT here,
    # so an id carrying the codename WITHOUT the `claude-` prefix -- which is how a
    # gateway forward, a proxy rewrite or a provider-side alias can present it --
    # resolved to the anthropic family in the CLI and to None here, and the gateway
    # reported $0 saved on the path that prints no "about" qualifier. Same drift class as
    # the `magistral`/`devstral` incident recorded on the mistral line below; the JS list
    # is the correct one because the catalog holds the models.
    ("anthropic",
     re.compile(r"(claude|haiku|sonnet|opus|fable|mythos|anthropic)", re.IGNORECASE)),
    (
        "openai",
        re.compile(
            r"(gpt|davinci|babbage|chatgpt|\bo1\b|-o1|\bo3\b|-o3|\bo4\b|-o4|openai)",
            re.IGNORECASE,
        ),
    ),
    ("google", re.compile(r"(gemini|palm|bison|gemma)", re.IGNORECASE)),
    # `composer-N` is Grok Build's own model (ex-Cursor Composer). Without it the id was
    # family-less, so an xai route map holding it made `_map_family` return None and the
    # cross-vendor guard in router.decide() stopped firing for the whole route.
    # Lock-step with detectFamily in cli/src/peek/pricing.js.
    ("xai", re.compile(r"grok|\bcomposer-\d", re.IGNORECASE)),
    ("deepseek", re.compile(r"deepseek", re.IGNORECASE)),
    ("qwen", re.compile(r"qwen|qwq", re.IGNORECASE)),
    # Moonshot AI's Kimi. `\bkimi` (not a bare substring) so a word that merely contains the
    # letters is not claimed. Without a family a `kimi-*` request on the Anthropic route was
    # family-less, so the cross-vendor guard never fired and Claude answered it.
    # Lock-step with detectFamily in cli/src/peek/pricing.js.
    ("moonshot", re.compile(r"\bkimi|moonshot", re.IGNORECASE)),
    ("meta", re.compile(r"(llama|meta-llama)", re.IGNORECASE)),
    # Must stay in lock-step with FAMILY_PATTERNS in cli/src/peek/pricing.js. Drift here
    # is silent: a family the JS recognises but Python does not reports $0 saved on the
    # gateway path, which is the path that prints no "about" qualifier.
    ("mistral", re.compile(r"(mistral|mixtral|codestral|ministral|magistral|devstral)", re.IGNORECASE)),
    # Microsoft MAI (mai-code-2, mai-code-2-flash); lock-step with detectFamily in pricing.js.
    ("microsoft", re.compile(r"\bmai-", re.IGNORECASE)),
]


def detect_family(model_id: str | None) -> str | None:
    """Returns None for models we don't actually recognize. That is deliberate:
    an unknown model must be UNPRICEABLE (saved=0), never priced against
    arbitrary 'other' rates and reported as a saving that didn't happen.
    """
    m = str(model_id or "").lower()
    if not m:
        return None
    for family, pattern in _FAMILY_PATTERNS:
        if pattern.search(m):
            return family
    return None  # unrecognized -> unpriceable


def rate(family: str | None, tier_name: str | None) -> dict | None:
    """Per-token rates for a family+tier bucket, priced as that bucket's real model."""
    rep = representative_for(family, tier_name)
    if not rep:
        return None
    return rates_for(resolve_model(rep))


def cost_of_model(
    model_id: str | None,
    in_tok: float = 0.0,
    out_tok: float = 0.0,
    cache_read: float = 0.0,
    cache_create_5m: float = 0.0,
    cache_create_1h: float = 0.0,
    speed: str | None = None,
    service_tier: str | None = None,
    at: str | None = None,
) -> float | None:
    """Exact cost of one call on a specific model, or None if unpriceable.

    ``out_tok`` already includes reasoning/thinking tokens: every provider bills
    reasoning at the output rate and folds it into the reported output count, so a
    higher reasoning-effort setting needs no separate term here.

    ``at`` (YYYY-MM-DD) is the date the call happened, used to select promotional
    windows; defaults to today inside resolve_model().
    """
    entry = resolve_model(model_id, at)
    if entry is None:
        return None
    total_in = in_tok + cache_read + cache_create_5m + cache_create_1h
    r = rates_for(entry, input_tokens=total_in, speed=speed, service_tier=service_tier)
    return (
        (in_tok / 1e6) * r["in"]
        + (cache_create_5m / 1e6) * r["cacheWrite"]
        + (cache_create_1h / 1e6) * r["cacheWrite1h"]
        + (cache_read / 1e6) * r["cacheRead"]
        + (out_tok / 1e6) * r["out"]
    )


def cost_of(family: str | None, tier_name: str | None, in_tok: float, out_tok: float) -> float:
    """Bucket cost, used only where a concrete model id is unavailable."""
    rep = representative_for(family, tier_name)
    if not rep:
        return 0.0
    return cost_of_model(rep, in_tok=in_tok, out_tok=out_tok) or 0.0


def _estimate_route_target(
    family: str,
    actual_model: str,
    eff_tier: str,
    content_tier_name: str | None,
) -> str:
    """Mirror classify.js's default dollar ceiling for estimate_call."""
    requested_cost = cost_of_model(actual_model, in_tok=1_000_000, out_tok=1_000_000)
    target = representative_for(family, eff_tier)
    target_cost = cost_of_model(target, in_tok=1_000_000, out_tok=1_000_000)
    if requested_cost is None or target_cost is None or target_cost <= requested_cost:
        return target or actual_model

    # A top-tier triage verdict is the quality floor. Otherwise the shipped floor is
    # haiku, so the ceiling may walk down until it finds a target no dearer than the
    # requested model. If it finds none, the real router passes through unchanged.
    floor = eff_tier if content_tier_name == "opus" else "haiku"
    for tier in reversed(TIERS[rank(floor):rank(eff_tier)]):
        candidate = representative_for(family, tier)
        candidate_cost = cost_of_model(candidate, in_tok=1_000_000, out_tok=1_000_000)
        if candidate_cost is not None and candidate_cost <= requested_cost:
            return candidate or actual_model
    return actual_model


def estimate_call(
    actual_model: str | None,
    in_tok: float,
    out_tok: float,
    content_tier_name: str | None,
    at: str | None = None,
) -> dict:
    """Core per-call estimate for the PROSPECTIVE report ("what you would save if you
    adopted Cheaper"). ``content_tier_name`` is the tier the classifier picked from the
    prompt text. Mirror of ``pricing.js::estimateCall``.

    TWO QUESTIONS, TWO DATES -- and each subtraction stays inside ONE of them:

      ``at`` is the row's OWN local calendar day (``pday``). It prices ``actual_cost``:
      the HISTORICAL fact of what that call really cost, at the rates in force the day it
      happened. This is the figure reported as "Spent on record", and it must not move
      when a promotional window opens or shuts. Gemini 3.8 Flash, for example, has a
      dated introductory window; restating a historical call at today's price would
      rewrite a number the user has already read and acted on. Callers that omit ``at``
      get today, exactly as before this parameter existed.

      ``saved`` is the PROSPECTIVE counterfactual -- "adopt Cheaper and this shape of
      work costs you less" -- so BOTH of its legs price at TODAY (forward-looking work
      prices at today; only retrospective work prices at the call's date).
      ``baseline_cost`` is therefore the requested model at TODAY, deliberately SEPARATE
      from ``actual_cost``: subtracting a today-priced counterfactual from a day-priced
      historical cost would be the exact frame substitution the ``at`` parameter exists
      to prevent. With no ``at`` the two are identical, which is why this split is
      invisible to every caller that does not date its rows.

    SIGNED, NOT CLAMPED. The route target may cost more than the caller's model for a
    particular token mix, including when both models occupy the same tier. The signed
    delta is returned and split into ``gross``/``extra`` here (the shape
    ``store.fold_rows`` accumulates) so the caller can report the anti-saving instead of
    losing it. This also mirrors the real router: a same-tier target with a different
    model id is still a model substitution and therefore can move dollars.
    """
    family = detect_family(actual_model)
    actual_tier = model_tier(actual_model)  # haiku|sonnet|opus, or None
    priceable = is_priceable(actual_model, at)
    if not family or not actual_tier or not priceable:
        return {
            "family": family or "other",
            "actual_tier": None,
            "eff_tier": None,
            "actual_cost": 0.0,
            "baseline_cost": 0.0,
            "new_cost": 0.0,
            "saved": 0.0,
            "gross": 0.0,
            "extra": 0.0,
            "downgraded": False,
            "priceable": False,
        }
    eff_rank = min(rank(actual_tier), rank(content_tier_name))
    eff_tier = TIERS[eff_rank]
    # HISTORICAL leg -- the row's own day.
    actual_cost = cost_of_model(actual_model, in_tok=in_tok, out_tok=out_tok, at=at) or 0.0
    # PROSPECTIVE legs -- both at TODAY.
    baseline_cost = cost_of_model(actual_model, in_tok=in_tok, out_tok=out_tok) or 0.0
    # The cheaper leg is the route target in the SAME family -- never cross-vendor.
    # Same-tier is not necessarily same-model: the gateway still substitutes the id.
    target = _estimate_route_target(family, str(actual_model), eff_tier, content_tier_name)
    substituted = bool(target) and not same_model(target, actual_model)
    routed_cost = cost_of_model(target, in_tok=in_tok, out_tok=out_tok) if substituted else None
    routed_tier = model_tier(target) if substituted else actual_tier
    new_cost = baseline_cost if routed_cost is None else routed_cost
    saved = baseline_cost - new_cost      # SIGNED: a costlier route is negative
    return {
        "family": family,
        "actual_tier": actual_tier,
        "eff_tier": eff_tier,
        "actual_cost": actual_cost,
        "baseline_cost": baseline_cost,
        "new_cost": new_cost,
        "saved": saved,
        "gross": max(0.0, saved),
        "extra": max(0.0, -saved),
        "downgraded": bool(substituted and routed_tier is not None
                           and rank(routed_tier) < rank(actual_tier)),
        "priceable": True,
    }


if __name__ == "__main__":
    assert detect_family("claude-opus-4") == "anthropic"
    assert detect_family("gpt-4o") == "openai"
    assert detect_family("some-random-model") is None
    # The codename ALONE, without the `claude-` prefix, must still name the family --
    # `claude-fable-5` / `claude-mythos-5` are catalogued Anthropic models and these
    # tokens were in the JS alternation only.
    assert detect_family("fable-5") == "anthropic"
    assert detect_family("mythos-5") == "anthropic"
    assert model_tier("o3-mini") == "haiku"
    assert model_tier("claude-opus-4") == "opus"
    # CATALOG FIRST: the name says sonnet/haiku, the reviewed catalog says otherwise, and
    # the catalog wins -- in both directions.
    assert model_tier("claude-fable-5") == "opus", "named sonnet, catalogued opus"
    assert model_tier("gemini-3.5-flash") == "sonnet", "named haiku, catalogued sonnet"
    assert model_tier("grok-4.3") == "sonnet", "named opus, catalogued sonnet"
    # ...and FAIL CLOSED for an id with no catalog entry and no name signal.
    assert model_tier("some-random-model") is None

    # Retired Opus 4 really is $15/$75; the current Opus 5 is $5/$25. Pricing one as
    # the other is the drift this file existed to prevent.
    assert abs(cost_of_model("claude-opus-4", 1e6, 1e6) - 90.0) < 1e-9
    assert abs(cost_of_model("claude-opus-5", 1e6, 1e6) - 30.0) < 1e-9
    e = estimate_call("claude-opus-4", 1_000_000, 1_000_000, "haiku")
    assert abs(e["saved"] - 84.0) < 1e-9, e

    # Cache: read 0.1x, 5m write 1.25x, 1h write 2x of the model's own input rate.
    assert abs(cost_of_model("claude-opus-5", cache_read=1e6) - 0.5) < 1e-9
    assert abs(cost_of_model("claude-opus-5", cache_create_5m=1e6) - 6.25) < 1e-9
    assert abs(cost_of_model("claude-opus-5", cache_create_1h=1e6) - 10.0) < 1e-9

    # Long-context tier, speed SKU and service tier all change the rate.
    assert abs(cost_of_model("gemini-2.5-pro", in_tok=1e5) - 0.125) < 1e-9
    assert abs(cost_of_model("gemini-2.5-pro", in_tok=3e5) - 0.75) < 1e-9
    assert abs(cost_of_model("claude-opus-5", 1e6, 1e6, speed="fast") - 60.0) < 1e-9
    assert abs(cost_of_model("claude-opus-5", 1e6, 1e6, service_tier="batch") - 15.0) < 1e-9

    # Prefixed / dated ids resolve; open-weight models stay unpriceable.
    assert abs(cost_of_model("us.anthropic.claude-opus-5", 1e6, 1e6) - 30.0) < 1e-9
    assert abs(cost_of_model("claude-opus-5-20260101", 1e6, 1e6) - 30.0) < 1e-9
    assert cost_of_model("llama-4-maverick", 1e6, 1e6) is None
    assert not is_priceable("llama-4-maverick")

    # FAIL CLOSED: an unknown id must never inherit a sibling's rate by prefix.
    # `claude-opus-4-9` inheriting `claude-opus-4` priced a hypothetical new Opus at
    # the retired $15/$75 -- a 3x overstatement with no catalog diff to review.
    # Must stay byte-identical in behaviour to entryMatches() in models.js.
    for unknown in ("claude-opus-4-9", "claude-sonnet-5-2", "gpt-5.7",
                    "gpt-5-codex", "o3-deep-research", "claude-opus-6", "grok-5"):
        assert not is_priceable(unknown), unknown + " must be unpriceable"
        assert cost_of_model(unknown, 1e6, 1e6) is None, unknown + " must price as None"
    assert is_priceable("gpt-5.6"), "the reviewed gpt-5.6 alias must resolve to sol"

    # Promotional windows are evaluated against the date the call happened, and the
    # DEFAULT is today -- never CATALOG_AS_OF, which would hold an expired window open
    # forever. Gemini 3.8 Flash's introductory window ends 2026-12-31.
    assert abs(cost_of_model("gemini-3.8-flash", 1e6, 1e6, at="2026-09-01") - 4.5) < 1e-9
    assert abs(cost_of_model("gemini-3.8-flash", 1e6, 1e6, at="2026-12-31") - 4.5) < 1e-9
    assert abs(cost_of_model("gemini-3.8-flash", 1e6, 1e6, at="2027-01-01") - 9.0) < 1e-9
    assert today_utc() >= "2026-01-01" and len(today_utc()) == 10
    assert estimate_call("totally-unknown", 1_000_000, 1_000_000, "haiku")["saved"] == 0.0
    assert estimate_call("llama-4-maverick", 1_000_000, 1_000_000, "haiku")["saved"] == 0.0

    # SIGNED, NOT CLAMPED. Reachable through the rate SHAPE, not through a mis-tiered
    # name: devstral-small-2 bills less input and more output than its haiku route target,
    # so an input-heavy call costs MORE on the "cheaper" model. A blended comparison hides it, which is
    # why this check is written at the mix that exposes it.
    _neg = estimate_call("devstral-small-2", 100_000, 10_000, "sonnet")
    assert not _neg["downgraded"] and _neg["priceable"]
    assert _neg["saved"] < 0, _neg
    assert abs(_neg["saved"] - (0.013 - 0.0165)) < 1e-9, _neg
    assert _neg["gross"] == 0.0 and abs(_neg["extra"] - 0.0035) < 1e-9, _neg
    assert estimate_call("devstral-small-2", 1_000_000, 1_000_000, "sonnet")["saved"] > 0, \
        "the blended mix hides the inversion -- keep BOTH mixes in this check"

    # TWO QUESTIONS, TWO DATES. Historical costs straddle the real promo boundary;
    # prospective baselines share today's frame. This remains deterministic before and
    # after the window expires.
    _hist_promo = estimate_call(
        "gemini-3.8-flash", 1_000_000, 1_000_000, "sonnet", "2026-12-31")
    _hist_after = estimate_call(
        "gemini-3.8-flash", 1_000_000, 1_000_000, "sonnet", "2027-01-01")
    assert abs(_hist_promo["actual_cost"] - 4.5) < 1e-9, _hist_promo
    assert abs(_hist_after["actual_cost"] - 9.0) < 1e-9, _hist_after
    assert _hist_promo["baseline_cost"] == _hist_after["baseline_cost"]
    # The newest model is priceable but quarantined, so it cannot be a discovery
    # candidate. Both prospective legs use TODAY, independent of the historical row
    # date; their savings and selected target therefore stay identical across the
    # boundary even though the actual historical costs differ.
    assert _hist_promo["saved"] == _hist_after["saved"]
    assert _hist_promo["new_cost"] == _hist_after["new_cost"]

    # THE MEMO MUST NOT FLATTEN THE DATE. Repeat the promo-boundary checks above in the
    # order that a single-key cache would get wrong -- warm on one side of the boundary,
    # then ask for the other -- and in the reverse order too, so neither warming order
    # can be the one that happens to work.
    for _first, _second in (("2026-12-31", "2027-01-01"), ("2027-01-01", "2026-12-31")):
        _want = {"2026-12-31": 4.5, "2027-01-01": 9.0}
        assert abs(cost_of_model("gemini-3.8-flash", 1e6, 1e6, at=_first)
                   - _want[_first]) < 1e-9, _first
        assert abs(cost_of_model("gemini-3.8-flash", 1e6, 1e6, at=_second)
                   - _want[_second]) < 1e-9, (_first, _second)
    # Priceability is asked at the same date as the price.
    assert is_priceable("gemini-3.8-flash", "2027-01-01")
    assert not is_priceable("llama-4-maverick", "2026-09-01")

    # The O(1) index picks the SAME entry OBJECT the brute-force scan picked, for every
    # id and alias the catalog publishes. Identity, not equality: two entries with equal
    # rates would hide a tie-break change that a later price edit would then expose.
    for _e in CATALOG:
        for _id in [_e["id"]] + list(_e.get("aliases") or []):
            _scan = None
            for _cand in CATALOG:
                if _entry_matches(canonical(_id), _cand):
                    _scan = _cand
                    break
            assert _catalog_index().get(canonical(_id)) is _scan, _id

    print("pricing.py self-checks passed (catalog as of %s)" % CATALOG_AS_OF)
