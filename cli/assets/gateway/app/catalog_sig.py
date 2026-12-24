"""Signature check of the signed model list (spec 006, data-model.md section 9).

Mirrors cli/src/catalog_sig.js; both run cli/test/fixtures/catalog/sig/cases.json. Standard library only:
RSA verification raises the signature to the public exponent and compares the WHOLE expected block, so
nothing is parsed out of attacker-controlled bytes.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re

ALG = "RS256"  # fixed here, never taken from the file
MAX_BYTES = 2 * 1024 * 1024
MAX_SIGNATURES = 4
SIG_BYTES = 384  # RSA-3072
MAX_DEPTH = 20  # data-model.md section 5; the same cap in both runtimes
EXPONENT = 65537
# Position is rank: a key can be ended only by a later one, never by itself or an earlier one.
KEY_ORDER = ("cheaper-catalog-1", "cheaper-catalog-2")
# Public halves as JWK ``n`` values. Empty until the owner makes the keys (spec 006 O1, T028), so every
# signed list is refused until then. Tests pass their own keys in; the environment never does.
PUBLIC_KEYS: dict[str, str] = {}
_BASE64 = re.compile(r"(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?")
_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def _strict_base64(text: object) -> bytes:
    if not isinstance(text, str) or not _BASE64.fullmatch(text):
        raise ValueError("base64")
    return base64.b64decode(text)


def _refuse_constant(name: str) -> None:
    raise ValueError(name)


def _too_deep(text: str) -> bool:
    depth = 0
    quoted = escaped = False
    for char in text:
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in "[{":
            depth += 1
            if depth > MAX_DEPTH:
                return True
        elif char in "]}":
            depth -= 1
    return False


def _read_envelope(data: bytes) -> tuple[bytes, list[tuple[str, bytes]]]:
    text = data.decode("utf-8")
    if _too_deep(text):
        raise ValueError("depth")
    # parse_int=float: Python refuses integers over 4,300 digits, Node reads them.
    doc = json.loads(text, parse_constant=_refuse_constant, parse_int=float)
    if not isinstance(doc, dict) or type(doc.get("envelope")) not in (int, float) or doc["envelope"] != 1:
        raise ValueError("shape")
    entries = doc.get("signatures")
    if not isinstance(entries, list) or not 1 <= len(entries) <= MAX_SIGNATURES:
        raise ValueError("signatures")
    signatures = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("kid"), str) or entry.get("alg") != ALG:
            raise ValueError("signature entry")
        signatures.append((entry["kid"], _strict_base64(entry.get("sig"))))
    return _strict_base64(doc.get("payload")), signatures


def _modulus(n: str) -> int:
    raw = base64.urlsafe_b64decode(n + "=" * (-len(n) % 4))
    value = int.from_bytes(raw, "big")
    if len(raw) != SIG_BYTES or value.bit_length() != SIG_BYTES * 8:
        raise ValueError("key size")
    return value


def _signature_is_valid(payload: bytes, signature: bytes, n: str) -> bool:
    try:
        modulus = _modulus(n)
    except Exception:  # a malformed held key verifies nothing
        return False
    if len(signature) != SIG_BYTES:
        return False
    number = int.from_bytes(signature, "big")
    # ``pow`` would accept signature + modulus, which Node refuses.
    if number >= modulus:
        return False
    block = pow(number, EXPONENT, modulus).to_bytes(SIG_BYTES, "big")
    info = _SHA256_PREFIX + hashlib.sha256(payload).digest()
    expected = b"\x00\x01" + b"\xff" * (SIG_BYTES - 3 - len(info)) + b"\x00" + info
    return hmac.compare_digest(block, expected)


def verify_envelope(data: bytes, keys: dict[str, str] | None = None, revoked=()) -> dict:
    """``{"ok": True, "payload", "signers"}`` or ``{"ok": False, "code"}``."""
    keys = PUBLIC_KEYS if keys is None else keys
    revoked = list(revoked or ())
    if len(data) > MAX_BYTES:
        return {"ok": False, "code": "too_large"}
    try:
        payload, signatures = _read_envelope(data)
    except Exception:  # any fault, RecursionError included, which is not a ValueError
        return {"ok": False, "code": "bad_envelope"}
    signers: list[str] = []
    saw_bad = saw_revoked = False
    for kid, signature in signatures:
        if kid not in keys:
            continue
        if kid in revoked:
            saw_revoked = True
        elif _signature_is_valid(payload, signature, keys[kid]):
            signers.append(kid)
        else:
            saw_bad = True
    if signers:
        return {"ok": True, "payload": payload, "signers": signers}
    code = "bad_signature" if saw_bad else "revoked_key" if saw_revoked else "unknown_key"
    return {"ok": False, "code": code}


def ended_keys(revokes: object, signers: list[str]) -> dict[str, list[str]]:
    """Which keys the ``revokes`` of a verified document really ends, given who signed it."""
    rank = {kid: index for index, kid in enumerate(KEY_ORDER)}
    strongest = max((rank.get(kid, -1) for kid in signers), default=-1)
    ended: list[str] = []
    ignored: list[str] = []
    for kid in revokes if isinstance(revokes, list) else []:
        known = isinstance(kid, str) and kid in rank
        (ended if known and rank[kid] < strongest else ignored).append(kid)
    return {"ended": ended, "ignored": ignored}
