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
               O observed  (shadow or observe event). "+est" present means "would have applied" (a shadow action
                           with no estimate is "+0"); no "+est" means an observation that claims nothing
               N ran, had nothing to change
               S stood down (".reason" = a closed token such as no_session)
               E error, failed open (".error")
               M silent, OR an event whose action string this codec does not know (".unmapped_action"): it BLOCKS
                 the verdict like silence and is never read as "nothing to change"
    est     := integer tokens, an ESTIMATE (would-save in shadow, estimated avoided when applied)
    ov      := the layer's own overhead in ms, one decimal
    flag    := "$" a layer_events row with tokens_avoided > 0 was booked for this call
               "-" a row with tokens_spent > 0 and nothing avoided (a net loss)
               "=" a zero-token observation row

THE VOCABULARY IS MAPPED, NOT GUESSED. Every action string a LayerEvent can carry (read from every emit site in
app/*.py by `tests/test_attribution_codec.py::test_every_emitted_action_is_mapped`) is listed below. Before this
map existed an unknown string was coded N ("ran, nothing to change"), so an observe-only layer whose events are
`watch`, `observe:ok`, `recorded` collapsed to N, became `silent_inert` and a confirmed sunset candidate. An
unmapped action is now outcome M with reason `unmapped_action`, counted by the caller.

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
# Precedence when one layer emits several events in one call. `U` (unmapped) is written as M with a reason; it
# outranks N and S so an unknown event can never be hidden behind "nothing to change".
PRECEDENCE = {"A": 0, "E": 1, "O": 2, "U": 3, "N": 4, "S": 5, "M": 6}
_ID = re.compile(r"^[a-z0-9_]{1,40}$")
_ENTRY = re.compile(
    r"^([a-z0-9_]{1,40})=([os])([AONSEM])(?:\.([a-z0-9_]{1,24}))?(?:\+(\d{1,9}))?"
    r"(?:~(\d{1,5}(?:\.\d)?))?([$\-=])?$")
# Observation vocabulary (outcome O). `_WOULD` are the ones that mean "this would have changed the request".
_WOULD = frozenset(("shadow", "would_prune", "would_throttle", "shadow_hit", "recorded_shadow"))
_OBSERVE = frozenset(("shadow", "observe", "plan", "advise", "would_prune", "would_throttle", "hit", "shadow_hit",
                      "miss", "watch", "slice", "quote_scan", "parallel", "loop_end", "recorded", "recorded_shadow",
                      "on_unsupported"))
_OBSERVE_PREFIX = ("observe:", "recommend:")
_NOTHING = frozenset(("apply", "noop", "no_prune", "skip:none"))     # ran, nothing to change
_STAND_DOWN = {"usage_unreported": "usage_unreported", "disable": "self_disabled", "learning": "learning"}
_ERROR = frozenset(("record_error", "error"))
_EST_CAP = 999_999_999
_REASON_BAD = re.compile(r"[^a-z0-9_]")
UNMAPPED = "unmapped_action"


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


def is_mapped(action) -> bool:
    """True when the codec knows what an action string means. The scan test fails on an emitted action this rejects."""
    act = action.strip().lower() if isinstance(action, str) else ""
    return (act in _OBSERVE or act in _NOTHING or act in _STAND_DOWN or act in _ERROR or act.startswith("skip:")
            or act.startswith(_OBSERVE_PREFIX) or act.startswith("error"))


def classify(ev: dict, on_unknown=None) -> tuple:
    """One event dict {action, applied, est, ov} -> (outcome letter, reason|None, would_apply).

    The letter is one of A O N S E M plus the internal U (unmapped, written as M)."""
    act = ev.get("action")
    act = act.strip().lower() if isinstance(act, str) else ""
    applied = bool(ev.get("applied")) if "applied" in ev else act == "apply"
    if applied:
        return "A", None, False
    if act in _ERROR or act.startswith("error") or act.startswith("skip:error"):
        return "E", "error", False
    if act in _OBSERVE or act.startswith(_OBSERVE_PREFIX):
        return "O", None, act in _WOULD
    if act in _NOTHING:
        return "N", None, False
    if act in _STAND_DOWN:
        return "S", _STAND_DOWN[act], False
    if act.startswith("skip:"):
        return "S", clean_reason(act[5:]), False
    if on_unknown is not None:
        on_unknown(act[:40])                  # unknown vocabulary is COUNTED by the caller, never dropped
    return "U", UNMAPPED, False


def collapse(events, on_unknown=None) -> tuple:
    """Several events for one layer on one call -> (outcome, reason, est, ov).

    Precedence: A, E, O, unmapped, N, S, M. `est` sums the positive estimates; it is 0 (not None) when a shadow-type
    action says "would apply" without an estimate, and None when nothing was estimated. `ov` sums overhead (None when
    no event reported any). No events at all is the silent outcome M."""
    best, reason, est, would, ov, seen_ov = None, None, None, False, 0.0, False
    for e in events or ():
        o, why, w = classify(e, on_unknown)
        if best is None or PRECEDENCE[o] < PRECEDENCE[best]:
            best, reason = o, why
        would = would or w
        v = _num(e.get("est"))
        if v is not None and v > 0:
            est = (est or 0) + int(min(v, _EST_CAP))
        w2 = _num(e.get("ov"))
        if w2 is not None and w2 >= 0:
            ov += w2
            seen_ov = True
    if est is None and would:
        est = 0
    letter = "M" if best in (None, "U") else best
    if letter == "M":
        est = None                              # an estimate from an event we could not read is not trusted
        if best is None:
            reason = None
    return letter, (reason if letter in ("S", "E", "M") else None), (min(est, _EST_CAP) if est is not None else None), \
        (round(ov, 1) if seen_ov else None)


def encode(entries) -> tuple:
    """entries: iterable of (id, mode 'o'|'s', outcome, reason|None, est|None, ov|None, booked '$'|'-'|'='|None).

    Returns (text, truncated). Raises ValueError for an id outside [a-z0-9_]{1,40} (a programming error: the
    caller filters ids it cannot represent and counts them). `est` of 0 is written (`+0`): it means "would apply, no
    estimate"; None writes nothing."""
    parts = []
    for fid, mode, out, reason, est, ov, booked in sorted(entries, key=lambda x: x[0]):
        if not valid_id(fid) or mode not in ("o", "s") or out not in OUTCOMES:
            raise ValueError("bad entry")
        s = "%s=%s%s" % (fid, mode, out)
        if out in ("S", "E", "M") and reason:
            r = clean_reason(reason)
            if r:
                s += "." + r
        if est is not None:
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

    A malformed entry raises ValueError: a corrupt row must be counted by the reader, never read as a quiet
    feature. `est` is None when absent and an int (possibly 0) when present."""
    out = []
    if text:
        for p in text.split(";"):
            m = _ENTRY.match(p)
            if not m:
                raise ValueError("bad entry")
            fid, mode, o, reason, est, ov, booked = m.groups()
            out.append((fid, mode, o, reason, int(est) if est is not None else None,
                        float(ov) if ov is not None else None, booked))
    return out, (len(out) < int(nlayers or 0))


def cfg_hash(pairs) -> str | None:
    """8 hex (blake2b, 4 bytes) of the sorted 'id=mode' pairs of every non-off layer; None when there are none."""
    items = sorted("%s=%s" % (i, m) for i, m in pairs)
    if not items:
        return None
    return hashlib.blake2b(";".join(items).encode("ascii", "replace"), digest_size=4).hexdigest()
