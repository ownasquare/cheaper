"""feature_verdict: the pure verdict engine of the Feature Evidence build (policy v1).

WHAT IT IS
----------
One TOTAL function, `verdict(inputs, policy=None)`, that turns the counts a feature accumulated over a window into
exactly one code from a closed set of 22, with an action, a confidence, a sunset flag with its blockers, reasons and a
fixed-wording label. `rank(rows, profile)` orders rows for a lens (a sort plus a filter, never a composite score).
The ladder is the executable specification in docs/attribution/policy-v1.md (design 8.1 to 8.6).

WHY IT IS PURE
--------------
It imports nothing from the gateway (`app`, `router`, `store`, `metrics`, `features`), reads no file and no database,
and touches the environment only to read the `CHEAPER_ATTR_POLICY_<NAME>` thresholds. So the capture path, the report
and the tests all call the same function, and a verdict can be recomputed from stored counts at any later date under the
policy version it was stored with (`POLICY_V`).

TOTALITY (a test, not a hope)
-----------------------------
Every input yields exactly one code from `VERDICT_CODES` and the function never raises. A garbage number (None, NaN,
infinity, a string, a bool, a negative, a huge integer) is coerced to a safe value; an unknown class, trait, state or
lab label, and counts that do not add up, are routed to a safe reading AND block the sunset flag with the closed
blocker `bad_input`. A feature the system cannot see (booking defect, counters only, no session id) is never read as one
that does nothing, and nothing user-supplied is ever echoed: labels and reasons are fixed templates filled only with
numbers this module computed.

SUNSET RULE (one rule, grid-tested)
-----------------------------------
`sunset_candidate` is true exactly when `sunset_blockers` is empty. A verdict outside `SUNSET_CODES` always carries a
blocker that names why (`blocked`, `waiting`, `inactive`, `unmeasured`, `contributing`, `not_sunset_code`). A verdict inside
it carries `min_days`, `min_age`, `min_chats`, `min_active_days`, `instr_v`, `codec_v`, `unknown_actions`, `uncalibrated` or
`bad_input` until the gates pass. The unit of analysis is the CHAT (the design critic's change): the zero-event bound is taken
over chats, and a light user stays `collecting` with a meter of calls, chats and days. The one exception is the lab overlay:
a pre-registered lab run that found net harm sets the flag on any wired feature, independent of this user's exposure.
Nothing here ever switches anything off.
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, fields
from types import SimpleNamespace
from typing import Any, Mapping, Optional

POLICY_V = 1
ENV_PREFIX = "CHEAPER_ATTR_POLICY_"

# ---------------------------------------------------------------------------------------------- thresholds
# kind: "int" whole number lo..hi; "frac" float in (lo, hi]; "pos" float in (lo, hi]; "word" one of the tuple hi.
_SPEC = {
    "MIN_FOR_FLAGS": ("int", 1, 10_000_000), "MIN_SEEN": ("int", 1, 10_000_000),
    "MIN_DAYS": ("int", 1, 3650), "MIN_ELIG": ("int", 1, 10_000_000),
    "SUNSET_DAYS": ("int", 1, 3650), "SUNSET_AGE_DAYS": ("int", 1, 3650),
    "MIN_CHATS": ("int", 1, 10_000_000), "MIN_ACTIVE_DAYS": ("int", 1, 3650),
    "ELIG_CHATS_SUNSET": ("int", 1, 10_000_000), "ACTIVE_DAYS_SUNSET": ("int", 1, 3650),
    "MIN_DAY_CALLS": ("int", 1, 10_000_000),
    "PLUMB_SHARE": ("frac", 0.0, 1.0), "ERR_SHARE": ("frac", 0.0, 1.0), "SILENT_SHARE": ("frac", 0.0, 1.0),
    "BOOK_MIN": ("int", 1, 10_000_000), "BOOK_GAP": ("frac", 0.0, 1.0), "WORK_SHARE": ("frac", 0.0, 1.0),
    "FIRE_MIN": ("int", 1, 10_000_000), "LOSS_ROWS": ("int", 1, 10_000_000), "SPEND_N": ("int", 1, 10_000_000),
    "SPEND_NEGL": ("frac", 0.0, 1.0), "SPEND_MARG": ("frac", 0.0, 1.0),
    "EFFECTIVE_APPLIED": ("int", 1, 10_000_000),
    "OVERHEAD_TUNE_MS": ("pos", 0.0, 100000.0), "OVERHEAD_FLAG_MS": ("pos", 0.0, 100000.0),
    "PARTIAL_PLUMB": ("frac", 0.0, 1.0), "WINDOW_DEFAULT": ("word", None, ("all", "7d", "30d", "90d")),
}

# Policy v1 defaults (PROPOSED, docs/attribution/policy-v1.md). One line per name so each is a single edit.
THRESHOLDS = {
    "MIN_FOR_FLAGS": 50,
    "MIN_SEEN": 300,
    "MIN_DAYS": 3,
    "MIN_ELIG": 300,
    "SUNSET_DAYS": 7,
    "SUNSET_AGE_DAYS": 14,
    "MIN_CHATS": 20,
    "MIN_ACTIVE_DAYS": 3,
    "ELIG_CHATS_SUNSET": 30,
    "ACTIVE_DAYS_SUNSET": 5,
    "MIN_DAY_CALLS": 10,
    "PLUMB_SHARE": 0.5,
    "ERR_SHARE": 0.05,
    "SILENT_SHARE": 0.5,
    "BOOK_MIN": 10,
    "BOOK_GAP": 0.2,
    "WORK_SHARE": 0.8,
    "FIRE_MIN": 20,
    "LOSS_ROWS": 20,
    "SPEND_N": 300,
    "SPEND_NEGL": 0.001,
    "SPEND_MARG": 0.01,
    "EFFECTIVE_APPLIED": 100,
    "OVERHEAD_TUNE_MS": 100.0,
    "OVERHEAD_FLAG_MS": 200.0,
    "PARTIAL_PLUMB": 0.3,
    "WINDOW_DEFAULT": "all",
}
INSTR_V_MIN = 1          # the evidence build's instrumentation level the sunset flag needs (design 8.2)


def _coerce_threshold(name: str, raw: Any) -> tuple:
    """`(value, None)` for a valid threshold or `(None, problem)`; the problem is a closed word, never the value."""
    kind, lo, hi = _SPEC[name]
    if kind == "word":
        v = raw.strip().lower() if isinstance(raw, str) else raw
        return (v, None) if isinstance(v, str) and v in hi else (None, "not_allowed")
    if isinstance(raw, bool) or raw is None:
        return None, "not_a_number"
    if isinstance(raw, str):
        text = raw.strip()
        if kind == "int":
            if not re.fullmatch(r"[0-9]{1,12}", text):
                return None, "not_an_integer"
            v: Any = int(text)
        else:
            try:
                v = float(text)
            except ValueError:
                return None, "not_a_number"
    elif isinstance(raw, (int, float)):
        v = raw
    else:
        return None, "not_a_number"
    if isinstance(v, float) and not math.isfinite(v):
        return None, "not_a_number"
    if kind == "int":
        if isinstance(v, float):
            if v != int(v):
                return None, "not_an_integer"
            v = int(v)
        return (v, None) if lo <= v <= hi else (None, "out_of_range")
    v = float(v)
    return (v, None) if lo < v <= hi else (None, "out_of_range")


def _env_of(env: Optional[Mapping[str, str]]) -> Mapping[str, str]:
    return os.environ if env is None else env


def policy_overrides(env: Optional[Mapping[str, str]] = None) -> dict:
    """The VALID `CHEAPER_ATTR_POLICY_<NAME>` overrides in `env` (default: the process environment)."""
    src, out = _env_of(env), {}
    for name in THRESHOLDS:
        raw = src.get(ENV_PREFIX + name)
        if raw is None:
            continue
        value, problem = _coerce_threshold(name, raw)
        if problem is None:
            out[name] = value
    return out


def policy_problems(env: Optional[Mapping[str, str]] = None) -> list:
    """Every override that was present but unusable: `[{"name", "problem"}]`. A bad value falls back to the default.
    The value itself is never reported (it is user-supplied text)."""
    src, out = _env_of(env), []
    for name in THRESHOLDS:
        raw = src.get(ENV_PREFIX + name)
        if raw is None:
            continue
        _value, problem = _coerce_threshold(name, raw)
        if problem is not None:
            out.append({"name": name, "problem": problem})
    return out


def effective_policy(env: Optional[Mapping[str, str]] = None) -> dict:
    """`THRESHOLDS` with the valid environment overrides applied; what the payload prints as `thresholds`."""
    pol = dict(THRESHOLDS)
    pol.update(policy_overrides(env))
    return pol


def _sanitize_policy(policy: Any) -> dict:
    """A policy dict is trusted only name by name: an invalid or missing value falls back to the default."""
    if policy is None:
        return effective_policy()
    if policy is THRESHOLDS or not isinstance(policy, Mapping):
        return dict(THRESHOLDS) if policy is THRESHOLDS else effective_policy()
    out = dict(THRESHOLDS)
    for name in THRESHOLDS:
        if name in policy:
            value, problem = _coerce_threshold(name, policy[name])
            if problem is None:
                out[name] = value
    return out


# ---------------------------------------------------------------------------------------------- closed vocabulary
FAMILY = {
    "not_wired": "inactive", "routing": "inactive", "never_on": "inactive",
    "collecting": "waiting", "exposure_unknown": "waiting", "no_traffic": "waiting",
    "blocked_plumbing": "fix_first", "faulting": "fix_first", "uninstrumented": "fix_first",
    "booking_defect": "fix_first",
    "unmeasurable": "unmeasured", "observer_active": "unmeasured",
    "mismatch": "decide", "silent_inert": "decide", "shadow_found_nothing": "decide", "shadow_would_save": "decide",
    "net_negative": "decide", "negligible": "decide", "marginal": "decide", "tune": "decide",
    "meaningful": "contributing", "minor": "contributing",
}
VERDICT_CODES = tuple(FAMILY)
FAMILIES = ("contributing", "decide", "fix_first", "unmeasured", "waiting", "inactive")
ACTIONS = ("keep", "tune", "turn_off", "try_on", "leave_off", "wait", "fix_plumbing", "fix_booking", "fix_events",
           "investigate", "make_measurable", "try_in_shadow", "collect_more", "none")
CONFIDENCES = ("confirmed", "candidate", "none")
SUNSET_CODES = ("mismatch", "silent_inert", "shadow_found_nothing", "negligible", "net_negative")
CLASSES = ("row_on_apply", "row_shadow_est", "row_observation", "row_blocked", "counters_only", "not_wired",
           "routing_switch")
TRAITS = ("acting", "observer")
STATES = ("off", "shadow", "on")
LABS = ("harm", "effective", "stale")
PROFILES = ("balanced", "speed", "quality", "cost")
RANKED_CODES = ("meaningful", "minor", "tune", "marginal")
BLOCKERS = ("min_days", "min_age", "min_chats", "min_active_days", "instr_v", "codec_v", "unknown_actions",
            "uncalibrated", "bad_input", "blocked", "waiting", "inactive", "unmeasured", "contributing",
            "not_sunset_code")
_FAMILY_BLOCKER = {"fix_first": "blocked", "waiting": "waiting", "inactive": "inactive", "unmeasured": "unmeasured",
                   "contributing": "contributing", "decide": "not_sunset_code"}
REASON_CODES = ("zero_fired", "ledger_rows_without_exposure", "value_fraction_unknown", "possible_defect",
                "few_applications", "applies_but_no_value_record", "applies_but_no_net_value", "reduce_overhead",
                "slow", "partial_plumbing", "lab_net_negative", "lab_effective", "lab_stale", "counts_inconsistent",
                "bad_input", "unknown_actions", "codec_mismatch", "uncalibrated")
CODEC_V = 1               # the call-record codec version this ladder reads; other rows block the sunset flag
_MAXC = 10 ** 12          # a count above this is a corrupt count; the cap keeps every product finite and exact


@dataclass(frozen=True)
class VerdictInputs:
    """Everything the ladder reads. Counts are over calls the stage reached, `truncated` and `fallback` calls already
    excluded (design 8.1). All fields are optional: a missing count is 0 and a missing fraction is unknown."""
    cls: Any = "row_on_apply"        # one of CLASSES (attribution_classes `books`)
    trait: Any = "acting"            # acting | observer
    state_now: Any = "on"            # off | shadow | on
    ledger_rows: Any = 0             # layer_events rows in the epoch
    seen_on: Any = 0
    seen_shadow: Any = 0
    A: Any = 0                       # applied
    A_est: Any = 0                   # applied calls with an estimate above 0
    booked_A: Any = 0                # applied calls with a ledger flag ($, - or =)
    O_est: Any = 0                   # observed / would-apply with an estimate above 0
    O_zero: Any = 0                  # observed with no estimate
    N: Any = 0                       # ran, nothing to change
    S_plumb: Any = 0                 # stood down, plumbing reason class
    S_work: Any = 0                  # stood down, workload reason class
    S_unclass: Any = 0               # stood down, unlisted reason (never workload)
    E: Any = 0
    M: Any = 0
    est_would: Any = 0               # would-apply estimate tokens (informational)
    tok_avoided: Any = 0
    tok_spent: Any = 0
    loss_rows: Any = 0
    days: Any = 0                    # calendar days with a considered call inside the evidence epoch
    age_days: Any = 0                # days since the later of the mode's entry and the last code change
    n_ok: Any = 0                    # successful calls with provider-reported usage
    s_lo: Any = None                 # estimated value over billed spend, lower bound (fraction)
    s_hi: Any = None                 # the same, upper bound
    p95_ms: Any = None               # the layer's own overhead, p95
    guardrail_breach: Any = False
    lab: Any = None                  # None | harm | effective | stale
    instr_v: Any = 1                 # the evidence build's instrumentation level
    # Added after the design critic (docs/attribution/policy-v1.md section 9): the unit of analysis is the CHAT.
    A_not_ok: Any = 0                # applied calls that are not ok-calls (status not 200, or usage not provider-reported)
    elig_chats: Any = 0              # distinct chats with at least one eligible call
    active_days: Any = 0             # local days with at least MIN_DAY_CALLS considered calls
    calibrated: Any = False          # True only once a calibration ratio exists for the feature (False for every feature in v1)
    codec_v: Any = 1                 # the call-record codec version the counts were folded from
    unknown_actions: Any = 0         # events whose action word the codec did not know (the codec counts them as silent)


_COUNT_FIELDS = ("ledger_rows", "seen_on", "seen_shadow", "A", "A_est", "booked_A", "O_est", "O_zero", "N", "S_plumb",
                 "S_work", "S_unclass", "E", "M", "est_would", "tok_avoided", "tok_spent", "loss_rows", "days",
                 "age_days", "n_ok", "instr_v", "A_not_ok", "elig_chats", "active_days", "codec_v", "unknown_actions")
_INPUT_NAMES = tuple(f.name for f in fields(VerdictInputs))


def cp_zero_upper(n: Any) -> float:
    """Exact one-sided 95% upper bound on the rate after 0 events in n trials: `1 - 0.05 ** (1 / n)`.
    300 trials give 0.994% (design 8.8). An unusable n is "no information": 1.0."""
    try:
        if isinstance(n, bool) or n is None:
            return 1.0
        k = float(n)
        if not math.isfinite(k) or k < 1:
            return 1.0
        return min(1.0, max(0.0, 1.0 - 0.05 ** (1.0 / k)))
    except (TypeError, ValueError, OverflowError):
        return 1.0


# ---------------------------------------------------------------------------------------------- coercion
def _count(x: Any, bad: list) -> int:
    """A non-negative integer: None is 0 quietly; every other unusable value is 0 and flags the input as garbage."""
    if x is None:
        return 0
    try:
        if isinstance(x, bool):
            bad.append(1)
            return 0
        if isinstance(x, int):
            v = x
        elif isinstance(x, float):
            if not math.isfinite(x):
                bad.append(1)
                return 0
            v = int(x)
        elif isinstance(x, str):
            f = float(x.strip())
            if not math.isfinite(f):
                bad.append(1)
                return 0
            v = int(f)
        else:
            bad.append(1)
            return 0
    except (TypeError, ValueError, OverflowError):
        bad.append(1)
        return 0
    if v < 0:
        bad.append(1)
        return 0
    return v if v < _MAXC else _MAXC


def _number(x: Any) -> Optional[float]:
    """A finite float or None. Booleans, strings that do not parse, NaN and infinity are None."""
    if x is None or isinstance(x, bool):
        return None
    try:
        if isinstance(x, (int, float)):
            v = float(x)
        elif isinstance(x, str):
            v = float(x.strip())
        else:
            return None
    except (TypeError, ValueError, OverflowError):
        return None
    return v if math.isfinite(v) else None


def _frac(x: Any, bad: list) -> Optional[float]:
    """A share of billed spend in [0, 1000], or None (unknown). It is value over what was STILL billed, so it can pass 1
    (a layer that removed most of a call's tokens); the ladder only compares it with 0.1% and 1%. Anything else is
    unknown and flags garbage."""
    if x is None:
        return None
    v = _number(x)
    if v is None or v < 0.0 or v > 1000.0:
        bad.append(1)
        return None
    return v


def _ms(x: Any, bad: list) -> Optional[float]:
    if x is None:
        return None
    v = _number(x)
    if v is None or v < 0.0:
        bad.append(1)
        return None
    return v


def _enum(x: Any, allowed: tuple, default: Any, bad: list) -> Any:
    if isinstance(x, str) and x in allowed:
        return x
    bad.append(1)
    return default


def _norm(inputs: Any) -> tuple:
    """`(namespace, garbage, inconsistent)`: the inputs coerced to safe values, whether any value was unusable, and
    whether the counts fail the identities (outcomes add up to seen, applied needs mode on, and so on)."""
    if inputs is None:
        raw: Mapping[str, Any] = {}
    elif isinstance(inputs, VerdictInputs):
        raw = {k: getattr(inputs, k) for k in _INPUT_NAMES}
    elif isinstance(inputs, Mapping):
        raw = {k: inputs[k] for k in _INPUT_NAMES if k in inputs}
    else:
        raw = {}
    d = VerdictInputs.__dataclass_fields__
    bad: list = []
    n = SimpleNamespace()
    for name in _COUNT_FIELDS:
        setattr(n, name, _count(raw.get(name, d[name].default), bad))
    # An unknown class reads as `counters_only` (no booking or saving claim can follow), an unknown trait as
    # `observer` (it can never be called inert), an unknown state as `on` (no advice to switch anything).
    n.cls = _enum(raw.get("cls", d["cls"].default), CLASSES, "counters_only", bad)
    n.trait = _enum(raw.get("trait", d["trait"].default), TRAITS, "observer", bad)
    n.state_now = _enum(raw.get("state_now", d["state_now"].default), STATES, "on", bad)
    lab = raw.get("lab")
    n.lab = lab if lab is None or (isinstance(lab, str) and lab in LABS) else None
    if lab is not None and n.lab is None:
        bad.append(1)
    n.s_lo = _frac(raw.get("s_lo"), bad)
    n.s_hi = _frac(raw.get("s_hi"), bad)
    n.p95_ms = _ms(raw.get("p95_ms"), bad)
    gb = raw.get("guardrail_breach", False)
    n.guardrail_breach = gb is True
    if gb is not True and gb is not False and gb is not None:
        bad.append(1)
    cal = raw.get("calibrated", False)
    n.calibrated = cal is True
    if cal is not True and cal is not False and cal is not None:
        bad.append(1)
    n.seen = n.seen_on + n.seen_shadow
    n.plumb = n.S_plumb + n.S_unclass
    n.observer = n.cls == "row_observation" or n.trait == "observer"
    n.n_fired = n.A + n.O_est + (n.O_zero if n.observer else 0)
    n.n_elig = n.seen - n.plumb - n.E - n.M
    outcomes = n.A + n.O_est + n.O_zero + n.N + n.S_plumb + n.S_work + n.S_unclass + n.E + n.M
    inconsistent = (outcomes != n.seen or n.A > n.seen_on or n.A_est > n.A or n.booked_A > n.A or n.n_ok > n.seen
                    or n.A_not_ok > n.A or n.elig_chats > max(n.n_elig, 0) or n.active_days > n.days)
    n.inconsistent = inconsistent
    return n, bool(bad), inconsistent


# ---------------------------------------------------------------------------------------------- wording
# Fixed templates (design 8.6, renamed after the design critic). Placeholders are filled ONLY with numbers computed here,
# never with anything the caller supplied. An estimated figure is always "estimated", always "API-equivalent" (a
# subscription is not billed per token) and always carries its price-range caveat; the stems that read as money kept
# ("sav...") appear in no label and no reason, so they can never sit beside an estimate (a test scans every text).
_EST_TAIL = "(a price range; estimator error is not included)"
_REASON_TEXT = {
    "zero_fired": "0 of {n} eligible calls across {c} chats; under {u}% of chats at 95%.",
    "ledger_rows_without_exposure": "Value rows exist for this period but no per-call exposure was recorded for it.",
    "value_fraction_unknown": "The share of API-equivalent spend it would touch is not known yet.",
    "possible_defect": "It ran on eligible calls and never fired. If you expected it to work, check it.",
    "few_applications": "It has applied {a} of the {need} times needed before it can be judged.",
    "applies_but_no_value_record": "It applies, but no value record exists for it.",
    "applies_but_no_net_value": "It applies, but the net value recorded for it is not above zero.",
    "reduce_overhead": "Its own work took {ms} ms at p95.",
    "slow": "Its own work is slower than the {ms} ms flag at p95.",
    "partial_plumbing": "{x}% of calls stood down for fixable reasons.",
    "lab_net_negative": "A pre-registered lab run found it costs more than it avoids, on lab tasks built to trigger it, "
                        "not on your traffic.",
    "lab_effective": "A pre-registered lab run found a real effect, on lab tasks built to trigger it, not on your traffic.",
    "lab_stale": "Its lab record is for different code and no longer applies.",
    "counts_inconsistent": "The recorded counts do not add up, so the sunset flag is held back.",
    "bad_input": "Some inputs were not understood and were ignored.",
    "unknown_actions": "Some of its events used a word this version does not know. They were counted as silent, "
                       "never as nothing to change, and the sunset flag is held back.",
    "codec_mismatch": "These counts were folded from a different record version, so the sunset flag is held back.",
    "uncalibrated": "Its value has not been calibrated against a measured run, so a small value cannot lead to a "
                    "sunset flag.",
}
_LABEL = {
    "not_wired": "Not connected to the gateway yet, so switching it does nothing.",
    "routing": "A routing switch, judged in Reports and not here.",
    "never_on": "Off. Turn on shadow to learn.",
    "no_traffic": "On, but no calls have reached it yet.",
    "no_traffic_shadow": "Shadow: watching only, no calls have reached it yet.",
    "exposure_unknown": "Value rows exist from before per-call records began, so its exposure is unknown.",
    "blocked_plumbing": "Cannot act on your traffic: it stood down on {x}% of calls for fixable setup reasons. "
                        "This says nothing about whether it works.",
    "faulting": "Failed on {x}% of calls and fell back to the unchanged request. Investigate.",
    "uninstrumented": "Ran on {x}% of calls but reported nothing, so it cannot be judged. Fix its events.",
    "booking_defect": "Applies but its value is not recorded (a defect).",
    "collecting": "Not enough evidence yet: {have}/{need} calls, {chats}/{need_chats} chats, {days}/{need_days} days.",
    "collecting_few": "Not enough evidence yet: it has applied {have}/{need} times; {chats}/{need_chats} chats, "
                      "{days}/{need_days} days.",
    "shadow_found_nothing": "Shadow found nothing to change on {n} eligible calls across {c} chats over {d} days. "
                            "Leave it off.",
    "mismatch": "Does not match how you use Cheaper: your requests offered nothing for it to act on in {x}% "
                "of eligible calls.",
    "silent_inert": "Never fired on {n} eligible calls across {c} chats over {d} days (under {u}% of chats at 95%). "
                    "Safe to turn off. If you expected it to work, check it.",
    "observer_active": "Observer: it reports what it sees on {x}% of calls and claims no value by design.",
    "shadow_try_on": "In shadow it would have applied on {x}% of calls. Estimated reduction of {spend}. "
                     "Turn on to find out.",
    "shadow_leave_off": "In shadow it would have applied on {x}% of calls. Estimated reduction of {spend}. "
                        "Too small to turn on.",
    "shadow_unknown": "In shadow it would have applied on {x}% of calls. Its share of API-equivalent spend is not "
                      "known yet.",
    "unmeasurable": "Applies on {x}% of calls but records no value, so its worth cannot be shown.",
    "net_negative": "Costs more than it avoids (estimate): {s} tokens spent against {a} avoided. "
                    "Candidate, confirm with a baseline run.",
    "net_negative_guard": "Calls it changed lose cache reads more often than the others (observational). Investigate.",
    "negligible": "Worth under 0.1% of API-equivalent spend even at the most generous estimate. "
                  "Candidate, confirm with a baseline run.",
    "marginal": "Worth under 1% of API-equivalent spend at the most generous estimate (estimate).",
    "tune": "Worth tuning: {parts}.",
    "meaningful": "Estimated reduction of {spend}. Fires on {x}% of eligible calls{ov}.",
    "minor": "Estimated reduction of {spend}.",
    "minor_unknown": "Applies and records a value; its share of API-equivalent spend is not known yet.",
    "lab_harm": "A lab run found it costs more than it avoids, on lab tasks built to trigger it, not on your traffic. "
                "Candidate, confirm with a baseline run.",
}


def _pct(frac: float) -> str:
    """A share as a percentage with at most two decimals and no trailing zeros: 0.0099 -> "0.99", 0.154 -> "15.4"."""
    text = ("%.2f" % (frac * 100.0)).rstrip("0").rstrip(".")
    return text or "0"


def _ratio(a: int, b: int) -> float:
    return 0.0 if b <= 0 else min(max(a / b, 0.0), 1.0)


def _int(v: int) -> str:
    return "{:,}".format(int(v))


def _dec(v: float) -> str:
    return ("%.1f" % v).rstrip("0").rstrip(".") or "0"


def _spend(lo: Optional[float], hi: Optional[float]) -> str:
    """The estimated range as a phrase for "Estimated reduction of ...": always API-equivalent, always a price range."""
    if lo is not None and hi is not None:
        what = "%s%% to %s%% of API-equivalent spend" % (_pct(lo), _pct(hi))
    elif lo is not None:
        what = "at least %s%% of API-equivalent spend" % _pct(lo)
    elif hi is not None:
        what = "at most %s%% of API-equivalent spend" % _pct(hi)
    else:
        return "an unknown share of API-equivalent spend"
    return what + " " + _EST_TAIL


def _reason(code: str, **kw: str) -> dict:
    return {"code": code, "text": _REASON_TEXT[code].format(**kw)}


def _label(code: str, n: Any, p: Mapping[str, Any], action: str, tune_parts: list) -> str:
    fire = _pct(_ratio(n.n_fired, n.n_elig))
    seen = n.seen
    if code == "blocked_plumbing":
        return _LABEL[code].format(x=_pct(_ratio(n.plumb, seen)))
    if code == "faulting":
        return _LABEL[code].format(x=_pct(_ratio(n.E, seen)))
    if code == "uninstrumented":
        return _LABEL[code].format(x=_pct(_ratio(n.M, seen)))
    if code == "shadow_found_nothing":
        return _LABEL[code].format(n=_int(max(n.n_elig, 0)), c=_int(n.elig_chats), d=_int(n.days))
    if code == "mismatch":
        return _LABEL[code].format(x=_pct(_ratio(n.S_work, n.n_elig)))
    if code == "silent_inert":
        return _LABEL[code].format(n=_int(max(n.n_elig, 0)), c=_int(n.elig_chats), d=_int(n.days),
                                   u=_pct(cp_zero_upper(n.elig_chats)))
    if code == "observer_active":
        return _LABEL[code].format(x=fire)
    if code == "shadow_would_save":
        if action == "try_on":
            return _LABEL["shadow_try_on"].format(x=fire, spend=_spend(n.s_lo, n.s_hi))
        if action == "leave_off":
            return _LABEL["shadow_leave_off"].format(x=fire, spend=_spend(None, n.s_hi))
        return _LABEL["shadow_unknown"].format(x=fire)
    if code == "unmeasurable":
        return _LABEL[code].format(x=_pct(_ratio(n.A, seen)))
    if code == "net_negative":
        if n.guardrail_breach and not (n.loss_rows >= p["LOSS_ROWS"] and n.tok_spent >= n.tok_avoided):
            return _LABEL["net_negative_guard"]
        return _LABEL[code].format(s=_int(n.tok_spent), a=_int(n.tok_avoided))
    if code == "tune":
        return _LABEL[code].format(parts="; ".join(tune_parts))
    if code == "meaningful":
        ov = "" if n.p95_ms is None else ", at most %s ms added" % _dec(n.p95_ms)
        return _LABEL[code].format(x=fire, spend=_spend(n.s_lo, n.s_hi), ov=ov)
    if code == "minor":
        if n.s_lo is not None and n.s_hi is not None:
            return _LABEL[code].format(spend=_spend(n.s_lo, n.s_hi))
        return _LABEL["minor_unknown"]
    if code == "no_traffic" and n.state_now == "shadow":
        return _LABEL["no_traffic_shadow"]
    return _LABEL[code]


# ---------------------------------------------------------------------------------------------- the ladder
def _ladder(n: Any, p: Mapping[str, Any]) -> tuple:
    """First match wins (design 8.2). Returns `(code, action, confidence, reasons, tune_parts, few)`; `reasons` is a list
    of `(reason code, kwargs)`. Every division below is guarded by the comparison that precedes it."""
    seen = n.seen
    if n.cls == "not_wired":
        return "not_wired", "none", "none", [], [], False
    if n.cls == "routing_switch":
        return "routing", "none", "none", [], [], False
    if seen == 0:
        if n.ledger_rows > 0:
            return "exposure_unknown", "collect_more", "none", [("ledger_rows_without_exposure", {})], [], False
        if n.state_now == "off":
            return "never_on", "try_in_shadow", "none", [], [], False
        return "no_traffic", "none", "none", [], [], False
    n50 = seen >= p["MIN_FOR_FLAGS"]
    if n50 and n.plumb / seen >= p["PLUMB_SHARE"]:
        return "blocked_plumbing", "fix_plumbing", "confirmed", [], [], False
    if n50 and n.E / seen >= p["ERR_SHARE"]:
        return "faulting", "investigate", "confirmed", [], [], False
    if n50 and n.M / seen >= p["SILENT_SHARE"]:
        return "uninstrumented", "fix_events", "confirmed", [], [], False
    # Only calls with status 200 and provider-reported usage can book a row, so the gap is judged on those: an applied call
    # that was a 429 or a 502 is not an unbooked row (a parent that already restricts A_est loses nothing here).
    a_est_ok = min(n.A_est, max(n.A - n.A_not_ok, 0))
    if n.cls in ("row_on_apply", "row_blocked") and a_est_ok >= p["BOOK_MIN"] and \
            (a_est_ok - n.booked_A) / a_est_ok >= p["BOOK_GAP"]:
        return "booking_defect", "fix_booking", "confirmed", [], [], False
    zero = n.n_fired == 0
    reasons: list = []
    if zero and n.n_elig >= p["MIN_FOR_FLAGS"] and n.elig_chats >= 1:
        # The unit of analysis is the CHAT: calls inside one chat share a cached prefix and are not independent.
        reasons.append(("zero_fired", {"n": _int(n.n_elig), "c": _int(n.elig_chats),
                                       "u": _pct(cp_zero_upper(n.elig_chats))}))
    if seen < p["MIN_SEEN"] or n.days < p["MIN_DAYS"] or n.active_days < p["MIN_ACTIVE_DAYS"] \
            or n.elig_chats < p["MIN_CHATS"] or (zero and n.n_elig < p["MIN_ELIG"]):
        return "collecting", "wait", "none", reasons, [], False
    if zero:
        if n.seen_on == 0:
            return "shadow_found_nothing", "leave_off", "confirmed", reasons, [], False
        if n.S_work / n.n_elig >= p["WORK_SHARE"]:
            return "mismatch", "turn_off", "confirmed", reasons, [], False
        return "silent_inert", "turn_off", "confirmed", reasons + [("possible_defect", {})], [], False
    if n.seen_on == 0:                                      # shadow only: nothing was realised
        if n.observer:
            return "observer_active", "none", "none", reasons, [], False
        if n.s_hi is None:
            return "shadow_would_save", "collect_more", "candidate", [("value_fraction_unknown", {})], [], False
        act = "try_on" if n.s_hi >= p["SPEND_MARG"] else "leave_off"
        return "shadow_would_save", act, "candidate", [], [], False
    if n.observer:
        return "observer_active", "none", "none", reasons, [], False
    if n.cls == "counters_only":
        return "unmeasurable", "make_measurable", "none", [("applies_but_no_value_record", {})], [], False
    if n.A < p["FIRE_MIN"]:
        return "collecting", "wait", "none", [("few_applications", {"a": _int(n.A), "need": _int(p["FIRE_MIN"])})], \
            [], True
    if (n.loss_rows >= p["LOSS_ROWS"] and n.tok_spent >= n.tok_avoided) or n.guardrail_breach:
        return "net_negative", ("investigate" if n.guardrail_breach else "turn_off"), "candidate", [], [], False
    if n.tok_avoided - n.tok_spent <= 0:
        return "unmeasurable", "make_measurable", "none", [("applies_but_no_net_value", {})], [], False
    if n.s_hi is not None and n.n_ok >= p["SPEND_N"]:
        if n.s_hi < p["SPEND_NEGL"]:
            return "negligible", "turn_off", "candidate", [], [], False
        if n.s_hi < p["SPEND_MARG"]:
            return "marginal", "tune", "candidate", [], [], False
    tune_reasons: list = []
    parts: list = []
    if n.p95_ms is not None and n.p95_ms >= p["OVERHEAD_TUNE_MS"]:
        tune_reasons.append(("reduce_overhead", {"ms": _dec(n.p95_ms)}))
        parts.append("its own work is slow (%s ms at p95)" % _dec(n.p95_ms))
        if n.p95_ms >= p["OVERHEAD_FLAG_MS"]:
            tune_reasons.append(("slow", {"ms": _dec(p["OVERHEAD_FLAG_MS"])}))
    if p["PARTIAL_PLUMB"] <= n.plumb / seen < p["PLUMB_SHARE"]:
        tune_reasons.append(("partial_plumbing", {"x": _pct(n.plumb / seen)}))
        parts.append("%s%% of calls stood down for fixable reasons" % _pct(n.plumb / seen))
    if tune_reasons:
        return "tune", "tune", "candidate", tune_reasons, parts, False
    if n.A >= p["EFFECTIVE_APPLIED"] and n.s_lo is not None and n.s_lo >= p["SPEND_MARG"]:
        return "meaningful", "keep", "candidate", [], [], False
    return "minor", "keep", "candidate", [], [], False


def _progress(n: Any, p: Mapping[str, Any], few: bool) -> dict:
    """The evidence meter of a `collecting` verdict. For the few-applications path the calls are applications."""
    if n.active_days < p["MIN_ACTIVE_DAYS"]:
        have_days, need_days = n.active_days, int(p["MIN_ACTIVE_DAYS"])
    else:
        have_days, need_days = n.days, int(p["MIN_DAYS"])
    chats = {"have_chats": n.elig_chats, "need_chats": int(p["MIN_CHATS"])}
    if few:
        return {"have_calls": n.A, "need_calls": int(p["FIRE_MIN"]), **chats, "have_days": have_days,
                "need_days": need_days}
    if n.seen < p["MIN_SEEN"] or n.n_fired != 0:
        have, need = n.seen, int(p["MIN_SEEN"])
    else:
        have, need = max(n.n_elig, 0), int(p["MIN_ELIG"])
    return {"have_calls": have, "need_calls": need, **chats, "have_days": have_days, "need_days": need_days}


def _safe() -> dict:
    """What a verdict collapses to if anything unforeseen goes wrong: waiting, never a sunset candidate."""
    return {"code": "collecting", "family": "waiting", "action": "wait", "confidence": "none",
            "sunset_candidate": False, "sunset_blockers": ["bad_input", "waiting"],
            "reasons": [_reason("bad_input")], "label": "Not enough evidence yet.",
            "progress": {"have_calls": 0, "need_calls": int(THRESHOLDS["MIN_SEEN"]), "have_chats": 0,
                         "need_chats": int(THRESHOLDS["MIN_CHATS"]), "have_days": 0,
                         "need_days": int(THRESHOLDS["MIN_DAYS"])}}


def verdict(inputs: Any = None, policy: Any = None) -> dict:
    """The one verdict for one feature over one window. TOTAL: never raises, always one code from `VERDICT_CODES`.

    `inputs` is a `VerdictInputs` (or a mapping with its field names). `policy` is a thresholds mapping (default:
    `effective_policy()`, the defaults with valid `CHEAPER_ATTR_POLICY_*` overrides); a value that is missing or invalid
    falls back to the default for that name. Returns exactly: code, family, action, confidence, sunset_candidate,
    sunset_blockers, reasons [{code, text}], label, progress (collecting only, else None)."""
    try:
        return _verdict(inputs, policy)
    except Exception:
        return _safe()


def _verdict(inputs: Any, policy: Any) -> dict:
    p = _sanitize_policy(policy)
    n, garbage, inconsistent = _norm(inputs)
    code, action, conf, rs, tune_parts, few = _ladder(n, p)
    family = FAMILY[code]
    reasons = [_reason(c, **kw) for c, kw in rs]
    if code in SUNSET_CODES:
        blockers = [b for b, hit in (
            ("min_days", n.days < p["SUNSET_DAYS"]),
            ("min_age", n.age_days < p["SUNSET_AGE_DAYS"]),
            ("min_chats", n.elig_chats < p["ELIG_CHATS_SUNSET"]),
            ("min_active_days", n.active_days < p["ACTIVE_DAYS_SUNSET"]),
            ("instr_v", n.instr_v < INSTR_V_MIN),
            ("codec_v", n.codec_v != CODEC_V),
            ("unknown_actions", n.unknown_actions > 0),
            # An estimate that says "worth almost nothing" is only trusted once its estimator has been calibrated.
            ("uncalibrated", code == "negligible" and not n.calibrated)) if hit]
    else:
        blockers = [_FAMILY_BLOCKER[family]]
    if n.unknown_actions > 0:
        reasons.append(_reason("unknown_actions"))
    if n.codec_v != CODEC_V:
        reasons.append(_reason("codec_mismatch"))
    if code in ("negligible", "marginal") and not n.calibrated:
        reasons.append(_reason("uncalibrated"))
    if garbage:
        reasons.append(_reason("bad_input"))
    if inconsistent:
        reasons.append(_reason("counts_inconsistent"))
    if (garbage or inconsistent) and "bad_input" not in blockers:
        blockers.append("bad_input")
    label_code = "collecting_few" if (code == "collecting" and few) else code
    progress = None
    if code == "collecting":
        progress = _progress(n, p, few)
        label = _LABEL[label_code].format(
            have=_int(progress["have_calls"]), need=_int(progress["need_calls"]), chats=_int(progress["have_chats"]),
            need_chats=_int(progress["need_chats"]), days=_int(progress["have_days"]),
            need_days=_int(progress["need_days"]))
    else:
        label = _label(code, n, p, action, tune_parts)
    if n.lab == "harm" and code not in ("not_wired", "routing"):
        # The lab overlay is independent of this user's exposure and of the age gate (design 8.2, 8.4).
        blockers = [b for b in blockers if b == "bad_input"]       # sound inputs are not needed, but garbage still blocks
        reasons.append(_reason("lab_net_negative"))
        if action not in ("fix_plumbing", "fix_booking", "fix_events"):
            action = "turn_off"
        label = _LABEL["lab_harm"]
    elif n.lab == "effective":
        reasons.append(_reason("lab_effective"))
    elif n.lab == "stale":
        reasons.append(_reason("lab_stale"))
    return {"code": code, "family": family, "action": action, "confidence": conf,
            "sunset_candidate": not blockers, "sunset_blockers": blockers, "reasons": reasons, "label": label,
            "progress": progress}


# ---------------------------------------------------------------------------------------------- ranking lenses
SPEED_MIN_COVERAGE = 0.5
SPEED_MAX_P95_MS = 20.0
QUALITY_RISKS = ("observer", "lossless_rewrite")
RANK_EXCLUDE_REASONS = ("not_ranked_state", "overhead_unmeasured", "overhead_too_high", "quality_not_measured",
                        "not_a_row")


def _dig(obj: Any, *path: str) -> Any:
    for key in path:
        if not isinstance(obj, Mapping):
            return None
        obj = obj.get(key)
    return obj


def _row_view(row: Any) -> dict:
    """One flat view of a row, flat (`code`, `s_lo`, ...) or shaped like design 9.3 (`verdict.code`,
    `effect.spend_fraction.lo`, `cost.overhead_ms.p95`). Anything not a finite number is None."""
    def pick(flat: str, *path: str) -> Any:
        v = row.get(flat)
        return _dig(row, *path) if v is None else v
    code = pick("code", "verdict", "code")
    rid = row.get("id")
    risk = row.get("risk")
    return {"id": rid[:40] if isinstance(rid, str) else "",
            "code": code if isinstance(code, str) and code in FAMILY else None,
            "risk": risk if isinstance(risk, str) else None,
            "s_lo": _number(pick("s_lo", "effect", "spend_fraction", "lo")),
            "s_hi": _number(pick("s_hi", "effect", "spend_fraction", "hi")),
            "net": _number(pick("net_tokens", "effect", "net_tokens")),
            "tpm": _number(pick("tok_per_ms", "cost", "tok_per_ms")),
            "p95": _number(pick("p95_ms", "cost", "overhead_ms", "p95")),
            "cov": _number(pick("ov_coverage", "cost", "overhead_ms", "coverage"))}


def _desc(x: Optional[float]) -> tuple:
    """A sort key that puts larger numbers first and None last, so a missing figure never raises or wins."""
    return (1, 0.0) if x is None else (0, -x)


def rank(rows: Any, profile: Any = "balanced") -> dict:
    """Order `rows` for a lens (design 8.5): a filter plus a sort, never a composite score. Only rows whose verdict is
    `meaningful`, `minor`, `tune` or `marginal` are ranked; every other row is returned unranked in `excluded` with a
    closed reason. Returns `{"profile", "ids": [...ranked], "excluded": [{"id", "reason", "code"}]}`.

      balanced  no filter        s_lo desc, ties by net tokens desc
      speed     overhead coverage >= 0.5 and p95 <= 20 ms     net tokens per ms desc
      quality   risk observer or lossless_rewrite             s_lo desc
      cost      no filter        s_hi desc (an upper bound: a labelled estimate)

    An unknown profile is read as `balanced` and reported as such. Ties end on the id, so the order is deterministic."""
    prof = profile if isinstance(profile, str) and profile in PROFILES else "balanced"
    ranked: list = []
    excluded: list = []
    for row in (rows if isinstance(rows, (list, tuple)) else []):
        if not isinstance(row, Mapping):
            excluded.append({"id": "", "reason": "not_a_row", "code": None})
            continue
        v = _row_view(row)
        reason = None
        if v["code"] not in RANKED_CODES:
            reason = "not_ranked_state"
        elif prof == "speed":
            if v["cov"] is None or v["cov"] < SPEED_MIN_COVERAGE or v["p95"] is None:
                reason = "overhead_unmeasured"
            elif v["p95"] > SPEED_MAX_P95_MS:
                reason = "overhead_too_high"
        elif prof == "quality" and v["risk"] not in QUALITY_RISKS:
            reason = "quality_not_measured"
        if reason is not None:
            excluded.append({"id": v["id"], "reason": reason, "code": v["code"]})
            continue
        if prof == "speed":
            key = (_desc(v["tpm"]), _desc(v["net"]), v["id"])
        elif prof == "cost":
            key = (_desc(v["s_hi"]), _desc(v["net"]), v["id"])
        else:
            key = (_desc(v["s_lo"]), _desc(v["net"]), v["id"])
        ranked.append((key, v["id"]))
    ranked.sort(key=lambda kv: kv[0])
    return {"profile": prof, "ids": [rid for _k, rid in ranked], "excluded": excluded}
