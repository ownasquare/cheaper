"""The model list document, schema 2 (spec 006, data-model.md sections 1 to 7).

Check it, work out a model's lifecycle state, who stands in for a target, and the price of one call.
The Python half of cli/src/catalog_doc.js; both run cli/test/fixtures/catalog/cases. Pure: no file
access and no clock (the caller passes the day). Nothing imports it yet.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, timedelta

try:
    from .pricing import canonical
except ImportError:  # the tests put app/ itself on the path
    from pricing import canonical

MAX_BYTES = 2 * 1024 * 1024
MAX_DEPTH = 20
MAX_SAFE = 2 ** 53 - 1
TIERS = ["haiku", "sonnet", "opus"]
ID_RE = re.compile(r"[a-z0-9][a-z0-9._:@/-]{0,127}")
FAMILY_RE = re.compile(r"[a-z0-9_-]{1,32}")
PREFIX_RE = re.compile(r"[a-z0-9-]{3,32}")
DAY_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
STAMP_RE = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})T([01][0-9]|2[0-3]):[0-5][0-9](:[0-5][0-9])?Z")
HTTPS_RE = re.compile(r"(?=[!-~]+\Z)https://([^/?#]+).*")
BAD_TEXT_RE = re.compile("[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")
SURROGATE_RE = re.compile("[\ud800-\udfff]")
PARTS = ["in", "out", "cacheRead", "cacheWrite", "cacheWrite1h"]
BEST_FOR = ["deep_reasoning", "agentic_coding", "general", "high_volume", "fast", "long_context",
            "vision", "security_research", "chat"]
ACCESS = ["general", "limited", "existing_customers"]
SERVICE_TIERS = ["batch", "flex", "priority"]
EVIDENCE_FIELDS = ["price", "longContext", "speed", "serviceTiers", "offPeak", "regionFactor",
                   "windows", "lifecycle", "ids", "purpose", "capabilities"]
KNOWN_PRICE_RULES: list[str] = []  # price rules this reader can apply; none yet
AUTO_STATES = ["current", "preview", "deprecated"]


class Refusal(Exception):
    def __init__(self, rule: str, code: str = "bad_schema"):
        super().__init__(rule)
        self.rule = rule
        self.code = code


def _refuse(rule: str, code: str = "bad_schema"):
    raise Refusal(rule, code)


def _pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            _refuse("duplicate_key")
        out[key] = value
    return out


def _float(text: str) -> float:
    value = float(text)
    return value if math.isfinite(value) else _refuse("number")


def _int(text: str) -> int:
    if len(text) > 20:
        _refuse("number")
    value = int(text)
    return value if abs(value) <= MAX_SAFE else _refuse("number")


def _too_deep(text: str) -> bool:
    depth, quoted, escaped = 0, False, False
    for c in text:
        if quoted:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == '"':
                quoted = False
        elif c == '"':
            quoted = True
        elif c in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                return True
        elif c in "]}":
            depth -= 1
    return False


def _parse(data: bytes):
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        _refuse("utf8")
    if _too_deep(text):
        _refuse("depth")
    try:
        return json.loads(text, object_pairs_hook=_pairs, parse_float=_float, parse_int=_int,
                          parse_constant=lambda _: _refuse("syntax"))
    except (ValueError, RecursionError):
        _refuse("syntax")


# ---- shape ------------------------------------------------------------------------------------

def _obj(v, rule):
    return v if isinstance(v, dict) else _refuse(rule)


def _list(v, rule, low, high):
    return v if isinstance(v, list) and low <= len(v) <= high else _refuse(rule)


def _whole(v, rule):
    return v if type(v) is int else _refuse(rule)


def _num(v, rule, high):
    return v if type(v) in (int, float) and 0 <= v <= high else _refuse(rule)


def _bool(v, rule):
    return v if isinstance(v, bool) else _refuse(rule)


def _str(v, rule, high=2000):
    return v if isinstance(v, str) and len(v) <= high else _refuse(rule)


def _match(v, pattern, rule):
    return v if isinstance(v, str) and pattern.fullmatch(v) else _refuse(rule)


def _one_of(v, words, rule):
    return v if isinstance(v, str) and v in words else _refuse(rule)


def _day(v, rule="date"):
    if not isinstance(v, str) or not DAY_RE.fullmatch(v) or v < "1000":
        _refuse(rule)
    try:
        date.fromisoformat(v)
    except ValueError:
        _refuse(rule)
    return v


def _https(v, rule, bare=False):
    s = _str(v, rule, 500)
    m = HTTPS_RE.fullmatch(s)
    if not m or (bare and ("@" in m.group(1) or "?" in s or "#" in s)):
        _refuse(rule)
    return s


def _printable(v):
    """No null anywhere, and every text printable: it is shown in terminals."""
    if v is None:
        _refuse("null")
    if isinstance(v, str):
        if SURROGATE_RE.search(v):
            _refuse("surrogate")
        if BAD_TEXT_RE.search(v):
            _refuse("text")
    elif isinstance(v, list):
        for item in v:
            _printable(item)
    elif isinstance(v, dict):
        for key, item in v.items():
            _printable(key)
            _printable(item)


def _sheet(v, rule, required):
    s = _obj(v, rule)
    out = {k: _num(s[k], "price_number", 1000) for k in PARTS if k in s}
    if ("in" in out) != ("out" in out) or (required and "in" not in out):
        _refuse("in_and_out")
    if "unknown" in s:
        out["unknown"] = [_one_of(p, PARTS, "unknown_parts") for p in _list(s["unknown"], "unknown_parts", 0, 5)]
    if "longContext" in s:
        long = _obj(s["longContext"], "long_context")
        out["longContext"] = _sheet(long, "long_context", True)
        out["longContext"]["over"] = _whole(long.get("over"), "long_context")
        if out["longContext"]["over"] < 1:
            _refuse("long_context")
    return out


def _hours(value):
    a, b = [_whole(x, "off_peak") for x in _list(value, "off_peak", 2, 2)]
    return [a, b] if 0 <= a < b <= 24 else _refuse("off_peak")


def _blocks(src, out):
    if "speed" in src:
        speed = _obj(src["speed"], "speed")
        out["speed"] = {"fast": _sheet(speed["fast"], "speed", True)} if "fast" in speed else {}
    if "serviceTiers" in src:
        tiers = _obj(src["serviceTiers"], "service_tiers")
        out["serviceTiers"] = {k: _sheet(tiers[k], "service_tiers", True) for k in SERVICE_TIERS if k in tiers}
    if "offPeak" in src:
        o = _obj(src["offPeak"], "off_peak")
        peak = _obj(o.get("peak"), "off_peak")
        rule = _sheet(o, "off_peak", True)
        days = _list(peak.get("days"), "off_peak", 1, 7)
        rule["peak"] = {
            "days": [d if type(d) is int and 1 <= d <= 7 else _refuse("off_peak") for d in days],
            "hours": [_hours(h) for h in _list(peak.get("hours"), "off_peak", 1, 24)],
        }
        if "exceptDays" in o:
            rule["exceptDays"] = [_day(d) for d in _list(o["exceptDays"], "off_peak", 0, 400)]
        if "knownUntil" in o:
            rule["knownUntil"] = _day(o["knownUntil"])
        out["offPeak"] = rule
    if "regionFactor" in src:
        region = _obj(src["regionFactor"], "region_factor")
        out["regionFactor"] = {"us": _num(region["us"], "region_factor", 10)} if "us" in region else {}
    return out


def _lifecycle(v):
    life = _obj(v, "lifecycle")
    out = {k: _day(life[k]) for k in
           ("announced_on", "available_from", "deprecated_on", "retires_on", "not_before") if k in life}
    if "retires_on" in out:
        out["retires_on_kind"] = _one_of(life.get("retires_on_kind"), ["exact", "earliest"], "retires_on_kind")
    if out.get("deprecated_on") and out.get("retires_on") and out["deprecated_on"] > out["retires_on"]:
        _refuse("dates_order")
    if "successor" in life:
        out["successor"] = _match(life["successor"], ID_RE, "successor")
    for k in ("preview", "withdrawn"):
        if k in life:
            out[k] = _bool(life[k], "lifecycle")
    return out


def _capabilities(v):
    c = _obj(v, "capabilities")
    rule = "capabilities"
    out = {k: _whole(c[k], rule) for k in ("contextTokens", "maxOutputTokens", "cacheMinTokens") if k in c}
    out.update({k: _bool(c[k], rule) for k in ("tools", "vision") if k in c})
    if "efforts" in c:
        out["efforts"] = [_str(e, rule, 32) for e in _list(c["efforts"], rule, 0, 20)]
    if "defaultEffort" in c:
        out["defaultEffort"] = _str(c["defaultEffort"], rule, 32)
    if "betas" in c:
        out["betas"] = [_str(e, rule, 100) for e in _list(c["betas"], rule, 0, 30)]
    if "tokenFactor" in c:
        out["tokenFactor"] = _num(c["tokenFactor"], rule, 10)
    return out


def _model(v):
    m = _obj(v, "model")
    out = _sheet(m, "model", False)
    out["id"] = _match(m.get("id"), ID_RE, "id")
    out["family"] = _match(m.get("family"), FAMILY_RE, "family")
    for k in ("aliases", "apiIds"):
        if k in m:
            out[k] = [_match(a, ID_RE, "id") for a in _list(m[k], k, 0, 20)]
    if "tier" in m:
        out["tier"] = _one_of(m["tier"], TIERS, "tier")
        out["tierBasis"] = _one_of(m.get("tierBasis"), ["reviewed", "name_rule"], "tier_basis")
    out["routingEligible"] = _bool(m.get("routingEligible"), "routing_eligible")
    _blocks(m, out)
    if "windows" in m:
        windows = []
        for w in _list(m["windows"], "windows", 0, 12):
            s = _blocks(_obj(w, "windows"), _sheet(w, "windows", False))
            s.update({k: _day(w[k]) for k in ("from", "until") if k in w})
            if s.get("from") and s.get("until") and s["from"] > s["until"]:
                _refuse("windows_overlap")
            windows.append(s)
        spans = sorted((w.get("from", "0000-00-00"), w.get("until", "9999-99-99")) for w in windows)
        if any(spans[i][0] <= spans[i - 1][1] for i in range(1, len(spans))):
            _refuse("windows_overlap")
        out["windows"] = windows
    if "servedAs" in m:
        s = _obj(m["servedAs"], "served_as")
        out["servedAs"] = {"id": _match(s.get("id"), ID_RE, "served_as"), "from": _day(s.get("from")),
                           "billed": _bool(s.get("billed"), "served_as")}
    if "priceNeeds" in m:
        out["priceNeeds"] = [_str(p, "price_needs", 64) for p in _list(m["priceNeeds"], "price_needs", 0, 5)]
    if "purpose" in m:
        p = _obj(m["purpose"], "purpose")
        summary = _str(p.get("summary"), "purpose", 140)
        if "<" in summary or ">" in summary:
            _refuse("text")
        words = _list(p.get("bestFor"), "purpose", 1, 4)
        out["purpose"] = {"summary": summary, "bestFor": [w for w in words if w in BEST_FOR]}
    if "lifecycle" in m:
        out["lifecycle"] = _lifecycle(m["lifecycle"])
    if "capabilities" in m:
        out["capabilities"] = _capabilities(m["capabilities"])
    if m.get("access") in ACCESS:
        out["access"] = m["access"]
    if "evidence" in m:
        evidence = []
        for e in _list(m["evidence"], "evidence", 1, 16):
            x = _obj(e, "evidence")
            evidence.append({"field": _str(x.get("field"), "evidence", 32),
                             "url": _https(x.get("url"), "evidence"), "read_at": _day(x.get("read_at"))})
        out["evidence"] = [e for e in evidence if e["field"] in EVIDENCE_FIELDS]
    if "unverified" in m:
        out["unverified"] = [_str(u, "unverified", 64) for u in _list(m["unverified"], "unverified", 0, 30)]
    if out["routingEligible"] and not (out.get("tier") and out.get("tierBasis") == "reviewed" and "in" in out):
        _refuse("approved_needs_price_and_tier")
    return out


def _vendor(v):
    x = _obj(v, "vendor")
    label = _str(x.get("label"), "vendor", 64)
    if "<" in label or ">" in label:
        _refuse("text")
    return {
        "label": label,
        "tracked": _bool(x.get("tracked"), "vendor"),
        "checked_at": _day(x.get("checked_at")),
        "sources": [_https(u, "vendor") for u in _list(x.get("sources"), "vendor", 0, 20)],
        "id_prefixes": [_match(p, PREFIX_RE, "id_prefixes")
                        for p in _list(x.get("id_prefixes"), "id_prefixes", 0, 20)],
    }


def _names_of(m):
    return [m["id"], *m.get("aliases", []), *m.get("apiIds", [])]


def _index(doc):
    names = {}
    for m in doc["models"]:
        for name in _names_of(m):
            if names.setdefault(canonical(name), m) is not m:
                _refuse("duplicate_id")
    return names


def _find(doc, model_id):
    key = canonical(model_id)
    if not key:
        return None
    return next((m for m in doc["models"] if any(canonical(n) == key for n in _names_of(m))), None)


def _read(data: bytes):
    if len(data) > MAX_BYTES:
        _refuse("size", "too_large")
    top = _obj(_parse(data), "document")
    _printable(top)
    if type(top.get("schema_version")) is not int or top["schema_version"] != 2:
        _refuse("schema_version")
    doc = {"schema_version": 2, "revision": _whole(top.get("revision"), "revision")}
    text = str(doc["revision"])
    if len(text) != 10:
        _refuse("revision")
    doc["revision_day"] = _day(f"{text[0:4]}-{text[4:6]}-{text[6:8]}", "revision")
    doc["as_of"] = _day(top.get("as_of"))
    published = top.get("published_at")
    stamp = STAMP_RE.fullmatch(published) if isinstance(published, str) else None
    if not stamp:
        _refuse("published_at")
    _day(stamp.group(1), "published_at")
    doc["published_at"] = published
    if "withdraws" in top:
        doc["withdraws"] = [_whole(r, "withdraws") for r in _list(top["withdraws"], "withdraws", 0, 1000)]
    if "corrects" in top:
        doc["corrects"] = []
        for c in _list(top["corrects"], "corrects", 0, 2000):
            x = _obj(c, "corrects")
            doc["corrects"].append({"id": _match(x.get("id"), ID_RE, "corrects"),
                                    "field": _str(x.get("field"), "corrects", 32),
                                    "why": _str(x.get("why"), "corrects", 500)})
    if "revokes" in top:
        doc["revokes"] = [_str(k, "revokes", 64) for k in _list(top["revokes"], "revokes", 0, 16)]
    if "addresses" in top:
        doc["addresses"] = [_https(a, "addresses", True) for a in _list(top["addresses"], "addresses", 0, 3)]

    doc["vendors"] = {}
    for family, v in _obj(top.get("vendors"), "vendor").items():
        _match(family, FAMILY_RE, "family")
        doc["vendors"][family] = _vendor(v)
    doc["models"] = [_model(m) for m in _list(top.get("models"), "models", 1, 2000)]
    names = _index(doc)
    for m in doc["models"]:
        if m["family"] not in doc["vendors"]:
            _refuse("family")
        if "servedAs" in m:
            other = names.get(canonical(m["servedAs"]["id"]))
            if other is None or other is m:
                _refuse("served_as")
            if "servedAs" in other:
                _refuse("served_as_chain")
        successor = m.get("lifecycle", {}).get("successor")
        if successor and canonical(successor) not in names:
            _refuse("successor")
    # A prefix may claim unknown ids for its vendor, so it must not reach into another vendor's.
    for family, v in doc["vendors"].items():
        for prefix in v["id_prefixes"]:
            if any(other != family and any(p.startswith(prefix) for p in o["id_prefixes"])
                   for other, o in doc["vendors"].items()):
                _refuse("id_prefixes")
            if any(m["family"] != family and any(n.startswith(prefix) for n in _names_of(m))
                   for m in doc["models"]):
                _refuse("id_prefixes")

    warnings = []
    doc["route_targets"] = {}
    for family, targets in _obj(top.get("route_targets"), "route_targets").items():
        _match(family, FAMILY_RE, "family")
        slots = _obj(targets, "route_targets")
        doc["route_targets"][family] = {}
        for tier in TIERS:
            if tier not in slots:
                continue
            m = names.get(canonical(_match(slots[tier], ID_RE, "target_missing")))
            if m is None:
                _refuse("target_missing")
            if "in" not in m:
                _refuse("target_unpriced")
            if not m["routingEligible"]:
                _refuse("target_unapproved")
            if m["family"] != family:
                _refuse("target_family")
            if m["tier"] != tier:
                published = any(o["family"] == family and o.get("tier") == tier for o in doc["models"])
                if published or TIERS.index(m["tier"]) > TIERS.index(tier):
                    _refuse("target_tier")
            state = lifecycle_state(m, doc["as_of"])
            if state in ("withdrawn", "upcoming"):
                _refuse("target_" + state)
            if state in ("retired", "redirected"):
                warnings.append(f"target_unusable:{family}.{tier}")
            doc["route_targets"][family][tier] = slots[tier]
    return doc, warnings


def validate(data: bytes, previous: bytes | None, now: str) -> dict:
    """``data`` is the document; ``previous`` the one in use, or None; ``now`` today (YYYY-MM-DD)."""
    try:
        doc, warnings = _read(data)
        if doc["revision_day"] > (date.fromisoformat(now) + timedelta(days=2)).isoformat():
            _refuse("future", "future")
        if previous:
            before, _ = _read(previous)
            if doc["revision"] < before["revision"]:
                _refuse("older", "older")
            if doc["revision"] == before["revision"] and data != previous:
                _refuse("same_revision", "same_revision_differs")
            names = _index(doc)
            if any(canonical(n) not in names for m in before["models"] for n in _names_of(m)):
                _refuse("ids_removed", "ids_removed")
        return {"ok": True, "doc": doc, "warnings": warnings}
    except Refusal as refusal:
        return {"ok": False, "code": refusal.code, "rule": refusal.rule}
    except Exception:  # any error of the reader is a refusal
        return {"ok": False, "code": "bad_schema", "rule": "error"}


# ---- using a checked document -----------------------------------------------------------------

def lifecycle_state(entry: dict, on: str) -> str:
    life = entry.get("lifecycle", {})
    served = entry.get("servedAs")
    retires = life.get("retires_on")
    if life.get("withdrawn"):
        return "withdrawn"
    if served and served["from"] <= on:
        return "redirected"
    if retires and retires <= on and life.get("retires_on_kind") == "exact":
        return "retired"
    if (life["available_from"] > on) if life.get("available_from") else bool(life.get("announced_on")):
        return "upcoming"
    if (life.get("deprecated_on") and life["deprecated_on"] <= on) or retires:
        return "deprecated"
    if life.get("preview"):
        return "preview"
    return "current"


def _may_be_chosen(m, on):
    retires = m.get("lifecycle", {}).get("retires_on")
    return (m["routingEligible"] is True and "in" in m and lifecycle_state(m, on) in AUTO_STATES
            and not (retires and retires <= on))


def _window_on(m, on):
    return next((w for w in m.get("windows", [])
                 if (not w.get("from") or w["from"] <= on) and (not w.get("until") or on <= w["until"])), None)


def _basket(m, on):
    """The router's ranking basket: a million tokens in and a million out, at the day's own price."""
    w = _window_on(m, on)
    s = m if w is None else w
    if "longContext" in s and 1_000_000 > s["longContext"]["over"]:
        s = s["longContext"]
    return s["in"] + s["out"] if "in" in s else math.inf


def usable_targets(doc: dict, family: str, on: str, available) -> dict:
    """Tier -> id. ``available`` is the account's model list, or None when unknown. A tier nobody
    can serve is left out."""
    listed = None if available is None else {canonical(a) for a in available}

    def reachable(m):
        return listed is None or any(canonical(n) in listed for n in _names_of(m))

    out = {}
    for tier in TIERS:
        model_id = doc["route_targets"].get(family, {}).get(tier)
        if not model_id:
            continue
        target = _find(doc, model_id)
        if _may_be_chosen(target, on) and reachable(target):
            out[tier] = model_id
            continue
        stand = sorted(
            (m for m in doc["models"]
             if m["family"] == family and m.get("tier") == target["tier"] and m is not target
             and _may_be_chosen(m, on) and reachable(m)),
            key=lambda m: (AUTO_STATES.index(lifecycle_state(m, on)), _basket(m, on), m["id"]))
        if stand:
            out[tier] = stand[0]["id"]
    return out


def partner_form(model_id) -> bool:
    """An id in a partner cloud's form. Those sellers set their own prices and dates."""
    m = str(model_id or "").lower()
    return bool(re.match(r"(?:(?:[a-z]{2}|apac|us-gov|global)\.)?anthropic\.", m)
                or re.search(r"@(?:[0-9]{8}|latest|default)\Z", m) or re.search(r"-v[0-9]+:[0-9]+\Z", m))


def price_for(doc: dict, call: dict) -> dict:
    """The reason a call has no price, or its figure. The call's keys are those of priceFor in
    catalog_doc.js."""
    def no(reason):
        return {"ok": False, "reason": reason}

    on = call.get("day") or str(call.get("time") or "")[:10]
    model_id = str(call.get("id") or "")
    if re.match(r"(openrouter|hf|tgi):", model_id):
        seller = call.get("seller")
        return _figure(seller, call, 1, None, None) if seller else no("seller_not_priced")
    if partner_form(model_id):
        return no("seller_not_priced")
    row = _find(doc, model_id)
    if row is None or lifecycle_state(row, on) == "withdrawn":
        return no("no_official_price")
    served = row.get("servedAs")
    if served and served["from"] <= on:
        if not served["billed"]:
            return no("no_official_price")
        row = _find(doc, served["id"])
    if any(r not in KNOWN_PRICE_RULES for r in row.get("priceNeeds", [])):
        return no("needs_newer_reader")
    window = _window_on(row, on)
    base = row if window is None else window
    if "in" not in base:
        return no("no_official_price")

    speed = call.get("speed")
    fast = speed not in (None, "", "standard")
    kind = call.get("serviceTier")
    if kind in (None, "", "standard", "default", "auto"):
        kind = None
    chosen, field = base, "price" if window is None else "windows"
    if fast and kind:
        return no("kind_not_priced")
    if fast:
        chosen, field = (base.get("speed", {}).get("fast") if speed == "fast" else None), "speed"
        if chosen is None:
            return no("kind_not_priced")
    elif kind:
        chosen, field = base.get("serviceTiers", {}).get(kind), "serviceTiers"
        if chosen is None:
            return no("kind_not_priced")
    elif "offPeak" in base:
        rule = base["offPeak"]
        if not call.get("time"):
            return no("time_unknown")
        at = datetime.fromisoformat(call["time"].replace("Z", "+00:00"))
        in_peak = (at.isoweekday() in rule["peak"]["days"]
                   and any(a <= at.hour < b for a, b in rule["peak"]["hours"]))
        excepted = on in rule.get("exceptDays", [])
        if in_peak and rule.get("knownUntil") and on > rule["knownUntil"] and not excepted:
            return no("time_unknown")
        if not in_peak or excepted:
            chosen, field = rule, "offPeak"
    factor = 1
    region = call.get("region")
    if region and region != "global":
        factor = base.get("regionFactor", {}).get(region)
        if not factor:
            return no("kind_not_priced")
    total = sum(call.get(k) or 0 for k in
                ("inputTokens", "cacheReadTokens", "cacheWriteTokens", "cacheWrite1hTokens"))
    longer = False
    if "longContext" in chosen and total > chosen["longContext"]["over"]:
        chosen, longer = chosen["longContext"], True

    def proof(name):
        return next((e for e in row.get("evidence", []) if e["field"] == name), None)

    source = (longer and field == "price" and proof("longContext")) or proof(field)
    return _figure(chosen, call, factor, source, row["id"])


def _figure(sheet, call, factor, source, model):
    in_rate = sheet["in"]
    rates = {"in": in_rate, "out": sheet["out"], "cacheRead": sheet.get("cacheRead", in_rate),
             "cacheWrite": sheet.get("cacheWrite", in_rate), "cacheWrite1h": sheet.get("cacheWrite1h")}
    used = {"in": "inputTokens", "out": "outputTokens", "cacheRead": "cacheReadTokens",
            "cacheWrite": "cacheWriteTokens", "cacheWrite1h": "cacheWrite1hTokens"}
    usd = 0
    for part in PARTS:
        tokens = call.get(used[part]) or 0
        if not tokens:
            continue
        if part in sheet.get("unknown", []):
            return {"ok": False, "reason": "no_official_price"}
        if rates[part] is None:
            return {"ok": False, "reason": "kind_not_priced"}
        usd += tokens * rates[part]
    seller = call.get("seller")
    return {"ok": True, "usd": usd * factor / 1e6, "model": model or call.get("id"),
            "url": source["url"] if source else (seller and sheet.get("url")) or None,
            "read_at": source["read_at"] if source else (seller and sheet.get("read_at")) or None}


def capability(doc: dict, model_id: str, name: str):
    row = _find(doc, model_id)
    return row.get("capabilities", {}).get(name) if row else None
