"""attribution_codec: the per-call packed layer record (codec v1). PURE: stdlib only, no gateway state.

WHY IT EXISTS
-------------
`layer_events` is the only durable per-feature record and holds a row only when a layer booked a saving, so
"off", "shadow", "stood down", "silent" and "never reached" all look the same (an absent row). Feature
evidence needs a DENOMINATOR: for every call, what each non-off feature did. One call is one row of
`call_attr`; this module packs "what every non-off feature did on that call" into one short string and
unpacks it. Design: docs/attribution/2026-12-21-feature-evidence.md section 5.2.

    layers  := entry *(";" entry)           ids sorted ascending, so the config hash is canonical
    entry   := id "=" mode outcome ["." reason] ["+" est] ["~" ov] [flag]
    mode    := "o" on | "s" shadow          (an off layer is never written)
    outcome := A applied   (the request body was changed)
               O observed  (shadow or observe event; "+est" above 0 means "would have applied")
               N ran, had nothing to change
               S stood down (".reason" = a closed token such as no_session)
               E error, failed open
               M silent    (mode is not off but the layer emitted no event on this call)
    est     := integer tokens, an ESTIMATE (would-save in shadow, estimated avoided when applied)
    ov      := the layer's own overhead in ms, one decimal
    flag    := "$" a layer_events row with tokens_avoided > 0 was booked for this call
               "-" a row with tokens_spent > 0 and nothing avoided (a net loss)
               "=" a zero-token observation row

NO prefix truncation: cutting a sorted list would drop every late-alphabet layer from the denominators and
make them read as never on. An over-cap string is written EMPTY and flagged truncated; the caller keeps the
true count in `nlayers` and the call is excluded from every layer denominator.

Nothing here ever holds free text: ids and reasons are matched against a closed character set, and every
other field is a number, so a hostile layer action string can never reach the database as itself.
"""
from __future__ import annotations

import hashlib
import math
import re

OUTCOMES = "AONSEM"
CAP_CHARS = 8000
CODEC_V = 1
PRECEDENCE = {"A": 0, "E": 1, "O": 2, "N": 3, "S": 4, "M": 5}
_ID = re.compile(r"^[a-z0-9_]{1,40}$")
_ENTRY = re.compile(
    r"^([a-z0-9_]{1,40})=([os])([AONSEM])(?:\.([a-z0-9_]{1,24}))?(?:\+(\d{1,9}))?"
    r"(?:~(\d{1,5}(?:\.\d)?))?([$\-=])?$")
_OBSERVE_ACTIONS = frozenset(("shadow", "observe", "plan", "advise", "would_prune", "hit"))
_EST_CAP = 999_999_999
_REASON_BAD = re.compile(r"[^a-z0-9_]")


def valid_id(fid) -> bool:
    return isinstance(fid, str) and bool(_ID.match(fid))


def clean_reason(reason) -> str | None:
    """A closed-token reason (lowercase letters, digits, underscore, at most 24), or None."""
    if not isinstance(reason, str):
        return None
    out = _REASON_BAD.sub("_", reason.strip().lower())[:24].strip("_")
    return out or None


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def classify(ev: dict, on_unknown=None) -> tuple:
    """One event dict {action, applied, est, ov} -> (outcome letter, reason|None)."""
    act = ev.get("action")
    act = act.strip().lower() if isinstance(act, str) else ""
    applied = bool(ev.get("applied")) if "applied" in ev else act == "apply"
    est = _num(ev.get("est")) or 0
    if applied:
        return "A", None
    if act in ("skip:error", "error"):
        return "E", None
    if act in _OBSERVE_ACTIONS:
        return "O", None
    if act == "skip:none":
        return "N", None
    if act.startswith("skip:"):
        return "S", clean_reason(act[5:])
    if act == "apply":
        return "N", None                      # an apply event that changed nothing
    if on_unknown is not None:
        on_unknown(act[:40])                  # unknown vocabulary is COUNTED by the caller, never dropped
    return ("O", None) if est > 0 else ("N", None)


def collapse(events, on_unknown=None) -> tuple:
    """Several events for one layer on one call -> (outcome, reason, est, ov).

    Precedence: A beats E beats O beats N beats S beats M. `est` sums the non-negative estimates and `ov`
    sums overhead (None when no event reported any). No events at all is the silent outcome M.
    """
    best, reason, est, ov, seen_ov = None, None, 0, 0.0, False
    for e in events or ():
        o, why = classify(e, on_unknown)
        if best is None or PRECEDENCE[o] < PRECEDENCE[best]:
            best, reason = o, (why if o == "S" else None)
        v = _num(e.get("est"))
        if v is not None and v > 0:
            est += int(min(v, _EST_CAP))
        w = _num(e.get("ov"))
        if w is not None and w >= 0:
            ov += w
            seen_ov = True
    return (best or "M"), reason, min(est, _EST_CAP), (round(ov, 1) if seen_ov else None)


def encode(entries) -> tuple:
    """entries: iterable of (id, mode 'o'|'s', outcome, reason|None, est|None, ov|None, booked '$'|'-'|'='|None).

    Returns (text, truncated). Raises ValueError for an id outside [a-z0-9_]{1,40} (a programming error: the
    caller filters ids it cannot represent and counts them)."""
    parts = []
    for fid, mode, out, reason, est, ov, booked in sorted(entries, key=lambda x: x[0]):
        if not valid_id(fid) or mode not in ("o", "s") or out not in OUTCOMES:
            raise ValueError("bad entry")
        s = "%s=%s%s" % (fid, mode, out)
        if out == "S" and reason:
            r = clean_reason(reason)
            if r:
                s += "." + r
        if est:
            s += "+%d" % max(0, min(int(est), _EST_CAP))
        if ov is not None:
            s += "~%.1f" % max(0.0, min(float(ov), 99999.0))
        if booked in ("$", "-", "="):
            s += booked
        parts.append(s)
    text = ";".join(parts)
    if len(text) > CAP_CHARS:
        return "", True
    return text, False


def decode(text, nlayers=0) -> tuple:
    """-> (entries, truncated). truncated is True when fewer entries decoded than the true count `nlayers`.

    A malformed entry raises ValueError: a corrupt row must be counted by the reader, never read as a
    quiet feature."""
    out = []
    if text:
        for p in text.split(";"):
            m = _ENTRY.match(p)
            if not m:
                raise ValueError("bad entry")
            fid, mode, o, reason, est, ov, booked = m.groups()
            out.append((fid, mode, o, reason, int(est) if est else None,
                        float(ov) if ov else None, booked))
    return out, (len(out) < int(nlayers or 0))


def cfg_hash(pairs) -> str | None:
    """8 hex (blake2b, 4 bytes) of the sorted 'id=mode' pairs of every non-off layer; None when there are none."""
    items = sorted("%s=%s" % (i, m) for i, m in pairs)
    if not items:
        return None
    return hashlib.blake2b(";".join(items).encode("ascii", "replace"), digest_size=4).hexdigest()
