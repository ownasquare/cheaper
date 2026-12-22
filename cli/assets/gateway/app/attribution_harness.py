"""attribution_harness: which coding harness made a call, from a header, never from content (design 5.1, 5.7).

`classify_harness(user_agent, x_cheaper_source) -> (harness, src)`

  harness  one of claude-code | codex | gemini | grok | opencode | copilot | pi | cursor | sdk | other | unknown
  src      `x_cheaper_source` | `ua_rule:<rule id>` | `unknown`

ORDER OF EVIDENCE (first hit wins)
  1. `x-cheaper-source`: a caller that names itself wins. The value is resolved through the BRAND REGISTRY (`brand.py`,
     `brand_registry.json`: the one table of harness ids, aliases and display names; nothing here duplicates it) and then
     mapped to the closed set above. A value the registry does not know is IGNORED, never returned and never stored.
  2. a VERIFIED user-agent token in the registry (`match.ua`; the registry carries none today), reported as `ua_rule:registry`.
  3. the user-agent rules in `harness_ua.json` (a regex per rule id, as DATA, each with its evidence grade), reported as
     `ua_rule:<id>`. A user agent that matches nothing is `other` with `ua_rule:unmatched`.
  4. no user agent and no usable source: `unknown` with `unknown`.

THE RAW USER AGENT NEVER LEAVES THIS MODULE. Both outputs are members of closed sets (the harness enum and the rule ids in the
data file), so a hostile header can choose among them but can never be echoed, stored or grouped on. The user agent is cut to
512 characters before any work, stripped of control and non-ASCII characters, lowercased and cut again to `ua_max_chars`,
so a megabyte header costs a slice and the patterns (all anchored and simple) cannot backtrack badly.

A bad rule in the data file (an invalid id, a pattern that does not compile, an unknown harness) is skipped and listed by
`rule_problems()`; it never breaks import and never raises at request time.

Registry ids map to the closed set by: the eight named harnesses map to themselves; `harness_ua.json` `registry_map.to_closed`
folds near twins (`cursor-agent` to cursor, `grok-build` to grok, `copilot-gui` to copilot); `registry_map.sdk_keys` are `sdk`;
every other registry harness is `other`. A test fails when any key named there is missing from the registry.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any

try:                                  # the registry is the one name table; a missing one degrades, never raises
    import brand as _brand
except Exception:                     # pragma: no cover - exercised by test with the module absent
    _brand = None

NAMED = ("claude-code", "codex", "gemini", "grok", "opencode", "copilot", "pi", "cursor")
HARNESS_IDS = NAMED + ("sdk", "other", "unknown")
SRC_SOURCE = "x_cheaper_source"
SRC_UNKNOWN = "unknown"
SRC_RULE_PREFIX = "ua_rule:"
RULE_REGISTRY = "registry"
RULE_UNMATCHED = "unmatched"
RESERVED_RULE_IDS = (RULE_REGISTRY, RULE_UNMATCHED)
UA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "harness_ua.json")
UA_HARD_CAP = 512
SOURCE_HARD_CAP = 256        # brand.norm walks every character, so the source is cut BEFORE any registry call
_RULE_ID = re.compile(r"^[a-z0-9_]{1,24}$")
_PATTERN_MAX = 200


def load_rules(path: str | None = None) -> dict:
    """Read the rule data. Returns `{rules: [(id, harness, compiled)], to_closed, sdk_keys, ua_max, problems, evidence}`.
    Never raises: a missing or unreadable file gives no rules and one problem; each bad rule is skipped and named."""
    out: dict = {"rules": [], "to_closed": {}, "sdk_keys": frozenset(), "ua_max": 160, "problems": [], "evidence": {}}
    try:
        with open(path or UA_FILE, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        if not isinstance(doc, dict) or doc.get("schema") != 1:
            raise ValueError("schema")
    except (OSError, ValueError):
        out["problems"].append({"rule": "", "problem": "unreadable_file"})
        return out
    cap = doc.get("ua_max_chars")
    if isinstance(cap, int) and not isinstance(cap, bool) and 16 <= cap <= UA_HARD_CAP:
        out["ua_max"] = cap
    reg = doc.get("registry_map") if isinstance(doc.get("registry_map"), dict) else {}
    tc = reg.get("to_closed") if isinstance(reg.get("to_closed"), dict) else {}
    out["to_closed"] = {str(k): v for k, v in tc.items() if isinstance(v, str) and v in HARNESS_IDS}
    sdk = reg.get("sdk_keys") if isinstance(reg.get("sdk_keys"), list) else []
    out["sdk_keys"] = frozenset(k for k in sdk if isinstance(k, str))
    seen: list = []
    for r in doc.get("rules") if isinstance(doc.get("rules"), list) else []:
        rid = r.get("id") if isinstance(r, dict) else None
        if not isinstance(rid, str) or not _RULE_ID.fullmatch(rid) or rid in RESERVED_RULE_IDS or rid in seen:
            out["problems"].append({"rule": rid if isinstance(rid, str) and _RULE_ID.fullmatch(rid) else "", "problem": "bad_id"})
            continue
        harness, pat = r.get("harness"), r.get("pattern")
        if harness not in HARNESS_IDS or harness == "unknown":
            out["problems"].append({"rule": rid, "problem": "bad_harness"})
            continue
        if not isinstance(pat, str) or not 1 <= len(pat) <= _PATTERN_MAX:
            out["problems"].append({"rule": rid, "problem": "bad_pattern"})
            continue
        try:
            compiled = re.compile(pat, re.ASCII)
        except re.error:
            out["problems"].append({"rule": rid, "problem": "bad_pattern"})
            continue
        seen.append(rid)
        out["rules"].append((rid, harness, compiled))
        out["evidence"][rid] = r.get("evidence") if isinstance(r.get("evidence"), str) else "unverified_guess"
    return out


_RULES = load_rules()


def rule_problems() -> list:
    """Rules in the data file that were skipped, as `[{rule, problem}]` with closed problem words."""
    return list(_RULES["problems"])


def rule_ids() -> tuple:
    return tuple(rid for rid, _h, _c in _RULES["rules"])


def rule_evidence() -> dict:
    """`{rule id: observed | public_format | unverified_guess}`: how far each user-agent rule is trusted."""
    return dict(_RULES["evidence"])


def clean_ua(user_agent: Any, limit: int | None = None) -> str:
    """The user agent as the patterns see it: ASCII only, controls dropped, lowercased, whitespace collapsed, bounded.
    Used for matching only; never stored or returned by `classify_harness`."""
    if not isinstance(user_agent, str):
        return ""
    cap = limit or _RULES["ua_max"]
    out: list = []
    gap = True
    for ch in user_agent[:UA_HARD_CAP]:
        c = ord(ch)
        if c in (9, 10, 11, 12, 13, 32):
            if not gap:
                out.append(" ")
                gap = True
            continue
        if c < 32 or c > 126:
            continue
        out.append(chr(c + 32) if 65 <= c <= 90 else ch)
        gap = False
    return "".join(out)[:cap].rstrip(" ")


def _closed_of_key(key: str) -> str:
    """The closed harness id of a registry harness key."""
    if key in NAMED:
        return key
    mapped = _RULES["to_closed"].get(key)
    if mapped:
        return mapped
    return "sdk" if key in _RULES["sdk_keys"] else "other"


def _from_source(source: Any) -> str | None:
    """Closed id for a self-reported source, or None when the registry does not know it."""
    if not isinstance(source, str):
        return None
    source = source[:SOURCE_HARD_CAP]
    if not source.strip():
        return None
    if _brand is not None and _brand.available():
        info = _brand.classify_source(source)
        key = info.get("key")
        if not key:
            entry = _brand.harness(source)
            key = entry.get("key") if isinstance(entry, dict) else None
        return _closed_of_key(key) if key else None
    token = clean_ua(source, 64)                       # registry missing: only the eight named ids are believed
    return token if token in NAMED else None


_TOKEN_CHARS = frozenset("abcdefghijklmnopqrstuvwxyz0123456789._-")
_UA_TOKENS: tuple = (None, {})        # (registry object the map was built from, token -> registry harness key)


def _registry_ua_key(ua: str) -> str | None:
    """The registry harness whose VERIFIED user-agent token starts `ua` (`match.ua` entries with `verified: true`), or None.
    Only the token path of the registry is used for a user agent: a user agent that merely equals a harness name proves
    nothing (that exactness is what a self-reported `x-cheaper-source` is for)."""
    global _UA_TOKENS
    if _brand is None or not _brand.available():
        return None
    reg = _brand.registry()
    if _UA_TOKENS[0] is not reg:
        tokens: dict = {}
        for h in (reg or {}).get("harnesses") or []:
            for u in ((h.get("match") or {}).get("ua") or []) if isinstance(h, dict) else []:
                if isinstance(u, dict) and u.get("verified") is True and isinstance(u.get("token"), str) and u["token"]:
                    tokens.setdefault(u["token"], h.get("key"))
        _UA_TOKENS = (reg, tokens)
    end = 0
    while end < len(ua) and ua[end] in _TOKEN_CHARS:
        end += 1
    return _UA_TOKENS[1].get(ua[:end]) if end else None


def classify_harness(user_agent: Any = None, x_cheaper_source: Any = None) -> tuple:
    """`(harness, src)` for one call. Total: never raises, always members of the closed sets documented above."""
    try:
        mapped = _from_source(x_cheaper_source)
        if mapped is not None:
            return mapped, SRC_SOURCE
        ua = clean_ua(user_agent)
        if not ua:
            return "unknown", SRC_UNKNOWN
        key = _registry_ua_key(ua)
        if key:
            return _closed_of_key(key), SRC_RULE_PREFIX + RULE_REGISTRY
        for rid, harness, compiled in _RULES["rules"]:
            if compiled.search(ua):
                return harness, SRC_RULE_PREFIX + rid
        return "other", SRC_RULE_PREFIX + RULE_UNMATCHED
    except Exception:
        return "unknown", SRC_UNKNOWN


def display_name(harness_id: Any) -> str:
    """The label to show for a closed harness id: the registry's own label for the eight named harnesses (never a second
    copy of the name table), plain words for `sdk`, `other` and `unknown`."""
    if harness_id in NAMED and _brand is not None and _brand.available():
        entry = _brand.harness(harness_id)
        if isinstance(entry, dict) and isinstance(entry.get("label"), str):
            return entry["label"]
    return {"sdk": "SDK", "other": "Other"}.get(harness_id if isinstance(harness_id, str) else "", "Unknown")
