"""scorecard: the decision for one scorecard row, and the waiting budget (spec 002, T051).

Contract: specs/002-feature-evaluation/contracts/scorecard.md "Decision". The row it reads, field by field, and every
choice the contract left open are in docs/scorecard/decision-rule.md.

    decide(row, limits, today) -> {decision, rule, reason, missing, hold_until, locked}
    fit_budget(rows, limits)   -> the rows again, with the kept features that do not fit the waiting budget on hold
    is_locked(row), lock_reason(row)    what keeps a feature from being switched on
    light_of(row, limits)      -> (light, fails), what build.py writes into ScorecardRow.light

Pure: no file, clock, environment or gateway state is read, and no argument is changed. The verdict policy is only read,
as its default thresholds, so an environment override cannot move a removal.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any, NamedTuple, Optional

import limits as limit_file
from feature_verdict import THRESHOLDS

SCORECARD_V = 1
HOLD_DAYS = 30
BUDGET_LIMIT = "wait_p95_ms"
SAVINGS_LINE = "plugin_savings_line"
PRODUCT = "cheaper"
STATES = ("pass", "fail", "not_measured", "not_applicable")
PASSED = ("pass", "not_applicable")
STEPS = ("none", "watched", "tried", "compared")
REAL_STEPS = ("tried", "compared")  # FR-072: "keep" of a saver rests on one of these
WATCHED_STEPS = ("watched",) + REAL_STEPS  # FR-039: enough for a row that removes no text

DIMENSIONS = {1: "reach", 2: "safety", 3: "answer quality", 4: "waiting added", 5: "CPU", 6: "memory", 7: "disk",
              8: "processes and threads", 9: "life cycle", 10: "other tools", 11: "ease of use", 12: "savings"}


class ExtraRow(NamedTuple):
    feature: str
    name: str
    kind: str
    family: str


# The rows that are not in the feature list. One list: build.py and the API take their rows from here.
EXTRA_ROWS = (
    ExtraRow("model_router", "Model router", "saver", "router"),
    ExtraRow("plugin_routing_advice", "Routing advice and agents", "saver", "plugin"),
    ExtraRow(SAVINGS_LINE, "Savings line", "saver", "plugin"),
    ExtraRow("plugin_reminders", "Session reminders", "saver", "plugin"),
    ExtraRow("plugin_compact_guide", "Guide for summarising a chat", "saver", "plugin"),
    ExtraRow("plugin_limit_tool_calls", "Limit on tool calls", "saver", "plugin"),
    ExtraRow("plugin_limit_tool_output", "Limit on tool output", "saver", "plugin"),
    ExtraRow("plugin_limit_session_tokens", "Limit on session tokens", "saver", "plugin"),
    ExtraRow(PRODUCT, "Cheaper as a whole", "saver", "product"),
)

# (dimension, key in its value, limit id, unit, does the limit itself fail)
_FEATURE_CHECKS = (
    (4, "p95_ms", "f_wait_p95_ms", "ms", True),  # "under 100 ms"
    (5, "mean_ms", "f_cpu_ms", "ms", False),  # "at most"
    (6, "kept_mb", "f_mem_kept_mb", "MB", False),
    (6, "growth_mb_per_1k", "f_mem_growth_mb_per_1k", "MB per 1,000 requests", False),
)
_PRODUCT_CHECKS = (
    (4, "p95_ms", BUDGET_LIMIT, "ms", False),  # "over hard"
    (5, "idle_pct", "cpu_idle_pct", "% of a core, idle", False),
    (5, "busy_pct", "cpu_busy_pct", "% of a core, busy", False),
    (6, "total_mb", "mem_total_mb", "MB", False),
    (6, "growth_mb_per_1k", "mem_growth_mb_per_1k", "MB per 1,000 requests", False),
)
# "Light": strictly under each of these, and no store and no process.
_LIGHT_CHECKS = ((4, "p95_ms", "light_wait_ms"), (5, "mean_ms", "light_cpu_ms"), (6, "kept_mb", "light_mem_mb"))
_LIGHT_FLAGS = ((7, "has_store"), (8, "has_process"))

# The verdict policy's sample sizes, by the key of dimension 12 that holds each count.
_SAMPLES = (("eligible_calls", "MIN_ELIG"), ("eligible_chats", "MIN_CHATS"), ("ok_calls", "SPEND_N"),
            ("days", "MIN_DAYS"), ("active_days", "MIN_ACTIVE_DAYS"))

LOCK_REASON = ("It failed the safety check: a later request was refused or earlier text was changed. "
               "It cannot be switched on until it passes that check.")


# ---------------------------------------------------------------------------------------------- reading a row
def _dict(x: Any) -> dict:
    return x if isinstance(x, dict) else {}


def _number(x: Any) -> Optional[float]:
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    try:
        return x if math.isfinite(x) else None
    except OverflowError:
        return None


def _date(x: Any) -> Optional[date]:
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    if isinstance(x, str):
        try:
            return date.fromisoformat(x)
        except ValueError:
            return None
    return None


def _dims(row: Any) -> dict:
    out = {}
    listed = _dict(row).get("dimensions")
    for d in listed if isinstance(listed, (list, tuple)) else ():
        i = _dict(d).get("id")
        if isinstance(i, str) and i.isdigit():
            i = int(i)
        if isinstance(i, int) and not isinstance(i, bool) and i in DIMENSIONS:
            out[i] = d
    return out


def _state(dims: dict, i: int) -> str:
    state = _dict(dims.get(i)).get("state")
    return state if isinstance(state, str) and state in STATES else "not_measured"


def _value(dims: dict, i: int) -> dict:
    return _dict(_dict(dims.get(i)).get("value"))


def _table(limits: Any) -> dict:
    """Both `limits.load()` and its inner `{id: limit}` are accepted."""
    limits = _dict(limits)
    return limits["limits"] if isinstance(limits.get("limits"), dict) else limits


def _limit(table: dict, limit_id: str) -> tuple:
    """`(hard or None, does it act)`."""
    limit = _dict(table.get(limit_id))
    return _number(limit.get("hard")), limit_file.acts(limit)


# ---------------------------------------------------------------------------------------------- safety
def _unsafe_counts(value: dict) -> bool:
    """A refusal or a changed earlier byte, at the top or one level down (one entry per situation)."""
    for part in (value, *(v for v in value.values() if isinstance(v, dict))):
        if any((_number(part.get(k)) or 0) > 0 for k in ("refused", "changed")):
            return True
    return False


def is_locked(row: Any) -> bool:
    """True when the feature may not be switched on: dimension 2 fails, or the row was locked and has not passed since."""
    dims = _dims(row)
    if _state(dims, 2) == "fail" or _unsafe_counts(_value(dims, 2)):
        return True
    return _dict(row).get("locked") is True and _state(dims, 2) not in PASSED


def lock_reason(row: Any) -> Optional[str]:
    return LOCK_REASON if is_locked(row) else None


# ---------------------------------------------------------------------------------------------- judging
def _judge(dims: dict, table: dict, product: bool) -> tuple:
    """`(states of rows 1 to 11, warnings)`. Rows 4 to 6 are judged here from their figures and the limits; a reported
    pass or fail on them is not trusted. An absent limit or figure cannot judge: `not_measured`."""
    states = {i: _state(dims, i) for i in range(1, 12)}
    if _unsafe_counts(_value(dims, 2)):
        states[2] = "fail"
    checks = _PRODUCT_CHECKS if product else _FEATURE_CHECKS
    warnings = []
    for i in (4, 5, 6):
        if states[i] in ("not_measured", "not_applicable"):
            continue
        failed = unknown = False
        for dimension, key, limit_id, unit, at_fails in checks:
            if dimension != i:
                continue
            figure, (hard, acts) = _number(_value(dims, i).get(key)), _limit(table, limit_id)
            if figure is None or hard is None:
                unknown = True
            elif figure > hard or (at_fails and figure == hard):
                if acts:
                    failed = True
                else:
                    warnings.append("over a proposed limit: dimension %d (%s)%s" % (
                        i, DIMENSIONS[i], _figures(dims, i, figure, hard, unit)))
        states[i] = "fail" if failed else "not_measured" if unknown else "pass"
    return states, warnings


def _figures(dims: dict, i: int, figure: float, hard: float, unit: str) -> str:
    """Lab figures may be published. Anything measured on real use may not (FR-074)."""
    basis = _dict(dims.get(i)).get("basis")
    if not (isinstance(basis, str) and basis.startswith("lab")):
        return ""
    return ", %g %s against %g %s" % (figure, unit, hard, unit)


def light_of(row: Any, limits: Any) -> tuple:
    """`(light, fails)`. `light` is None while it cannot be told. `fails` is True when what makes it heavy counts: a
    store, a process, or a figure at or over a limit that acts. A `proposed` figure alone never counts."""
    dims, table = _dims(row), _table(limits)
    heavy = fails = unknown = False
    for i, key, limit_id in _LIGHT_CHECKS:
        state = _state(dims, i)
        if state == "not_applicable":
            continue
        figure, (hard, acts) = _number(_value(dims, i).get(key)), _limit(table, limit_id)
        if state == "not_measured" or figure is None or hard is None:
            unknown = True
        elif figure >= hard:
            heavy, fails = True, fails or acts
    for i, key in _LIGHT_FLAGS:
        if _state(dims, i) == "not_applicable":
            continue
        flag = _value(dims, i).get(key)
        if flag is True:
            heavy = fails = True
        elif flag is not False:
            unknown = True
    if fails:
        return False, True
    if unknown:
        return None, False
    return (not heavy), False


def _enough(saving: dict) -> bool:
    return all((_number(saving.get(key)) or 0) >= THRESHOLDS[name] for key, name in _SAMPLES)


def _share(saving: dict, key: str) -> Optional[float]:
    """A share of spend as a fraction. A range that is upside down says nothing."""
    lo, hi = _number(saving.get("share_lo")), _number(saving.get("share_hi"))
    if lo is not None and hi is not None and lo > hi:
        return None
    return _number(saving.get(key))


def _named(numbers: list) -> str:
    return ", ".join("dimension %d (%s)" % (i, DIMENSIONS[i]) for i in numbers)


# ---------------------------------------------------------------------------------------------- the rule
def decide(row: Any, limits: Any, today: Any) -> dict:
    """The nine rules, first match wins. The row for Cheaper as a whole skips every rule that removes."""
    now = _date(today)
    if now is None:
        raise ValueError("today must be a date or YYYY-MM-DD")
    row, table, dims = _dict(row), _table(limits), _dims(row)
    feature = row.get("feature")
    product, savings_line = feature == PRODUCT, feature == SAVINGS_LINE
    observer = row.get("kind") == "observer" and not product
    step = row.get("evidence_step") if row.get("evidence_step") in STEPS else "none"
    states, warnings = _judge(dims, table, product)
    failed = [i for i in range(1, 12) if states[i] == "fail"]
    missing = ["dimension %d (%s) not measured" % (i, DIMENSIONS[i])
               for i in range(1, 12) if states[i] == "not_measured"]
    reach, saving = _value(dims, 1), _value(dims, 12)
    light, heavy_fails = light_of(row, table)
    read_by = saving.get("read_by")

    def answer(decision: str, rule: Any, text: str, hold_until: Optional[str] = None) -> dict:
        reason = text + "".join(" Warning: %s." % w for w in warnings)
        return {"decision": decision, "rule": rule, "reason": reason, "missing": list(missing),
                "hold_until": hold_until, "locked": is_locked(row)}

    # 1: a failed repair, or a fault that cannot be corrected
    broken = [i for i in failed if i >= 2]
    if not product:
        repair = _dict(row.get("repair"))
        if repair.get("tried") is True and repair.get("dimension") in broken:
            return answer("remove", 1, "It failed again after a repair: %s." % _named([repair["dimension"]]))
        final = [i for i in broken if dims[i].get("correctable") == "no" and dims[i].get("how")
                 and dims[i].get("judged_by")] if broken else []
        if final:
            return answer("remove", 1, "Recorded as not correctable without losing the saving: %s." % _named(final))

    # 2: it can never act
    missing_input = reach.get("missing_input")
    if (not product and 1 in failed and not missing_input
            and (reach.get("every_shape") is True or reach.get("by_own_code") is True)):
        return answer("remove", 2, "It can never act on any supported tool, and no missing input explains it.")

    # 3: no value. An observer is asked FR-044's question here instead.
    if observer:
        if isinstance(read_by, (list, tuple)) and not read_by:
            return answer("remove", "observer", "It only watches, and no kept feature or named decision reads it.")
        if heavy_fails:
            return answer("remove", "observer", "It only watches, and it is not light.")
    elif not product and not savings_line:
        same = saving.get("same_text_as")
        if isinstance(same, str) and same and same != feature:
            return answer("remove", 3, "A kept feature already removes the same text: %s." % same)
        if step != "none" and _enough(saving):
            most, added = _share(saving, "share_hi"), _number(saving.get("family_share_hi"))
            if most is not None and most < THRESHOLDS["SPEND_NEGL"]:
                return answer("remove", 3, "Under 0.1% of spend at the most generous estimate, with enough calls.")
            if added is not None and added < THRESHOLDS["SPEND_NEGL"]:
                return answer("remove", 3, "It adds under 0.1% of spend to its family, with enough calls.")

    # 4 to 7: fix
    if states[2] == "fail":
        return answer("fix", 4, "Fix safety: the provider did not accept every later request unchanged.")
    if 1 in failed and missing_input:
        return answer("fix", 5, "Fix a missing input: it never acts without something Cheaper could supply.")
    if states[3] == "fail":
        return answer("fix", 6, "Fix answers: it loses answer quality beyond the margin.")
    machine = [i for i in failed if i >= 4]
    if machine:
        return answer("fix", 7, "Fix the machine cost or behaviour: %s." % _named(machine))

    # 8: keep
    needs = []
    if 1 in failed:
        needs.append("why it never acted: not shown in every shape or by its code")
    if row.get("stale") is True:
        needs.append("a measurement of the module as it is now")
    if observer:
        if not (isinstance(read_by, (list, tuple)) and read_by):
            needs.append("which kept feature or named decision reads it")
        if light is None:
            needs.append("whether it is light")
    elif not savings_line:
        least = _share(saving, "share_lo")
        if _state(dims, 12) != "pass" or least is None or least < THRESHOLDS["SPEND_NEGL"]:
            needs.append("a saving of at least 0.1% of spend, shown on real use")
        if not _enough(saving):
            needs.append("enough calls, chats and days by the verdict policy")
        if saving.get("tokens_counted") is not True:
            needs.append("a count of the tokens removed")
        if not saving.get("usd_basis"):
            needs.append("what the money figure rests on")
    quiet = observer or savings_line  # they remove no text, so there is nothing to try or compare
    real = step in (WATCHED_STEPS if quiet else REAL_STEPS)
    all_passed = all(states[i] in PASSED for i in range(1, 12))
    if all_passed and not needs and real:
        if observer:
            text = "It is light, and a kept feature or a named decision reads it."
            if light is False:
                warnings.append("not light by a proposed limit")
        elif savings_line:
            text = "Rows 1 to 11 pass. It is not meant to save anything."
        elif _share(saving, "share_lo") >= THRESHOLDS["SPEND_MARG"]:
            text = "Saves 1% of spend or more."
        else:
            text = "Saves between 0.1% and 1% of spend."
            if not product:
                if heavy_fails:
                    return answer("fix", 7, "Fix the machine cost: it saves under 1% of spend and is not light.")
                if light is None:
                    needs.append("whether it is light")
                elif light is False:
                    warnings.append("not light by a proposed limit")
        if not needs:
            return answer("keep", 8, "%s Evidence step: %s." % (text, step))

    # 9: hold
    only_real = all_passed and not needs
    if not real:
        needs.append("real use, evidence step watched or higher" if quiet
                     else "real use, evidence step tried or compared")
    missing.extend(needs)
    # FR-043: the time does not run for a row that passed the lab and was never given a trial. A quiet row never gets
    # one, so while being watched is all it lacks there is no end date.
    stuck = only_real and quiet
    start = _date(row.get("missing_from"))
    until = start + timedelta(days=HOLD_DAYS) if start and not stuck else None
    if until and now > until and not product:
        return answer("remove", "hold_ended", "The time to collect the missing evidence has ended. Missing: %s."
                      % "; ".join(missing))
    text = "Not decided yet. Missing: %s." % "; ".join(missing)
    if until is None:
        text += " The time does not run."
    return answer("hold", 9, text, until.isoformat() if until else None)


# ---------------------------------------------------------------------------------------------- waiting budget
def _waiting_ms(dims: dict) -> Optional[float]:
    """The mean waiting a feature adds; the 95th percentile, which is not smaller in practice, when no mean was kept."""
    if _state(dims, 4) == "not_applicable":
        return 0.0
    for key in ("mean_ms", "p95_ms"):
        figure = _number(_value(dims, 4).get(key))
        if figure is not None:
            return max(0.0, figure)
    return None


def _to_hold(row: dict, why: str, missing: str) -> None:
    row.update(decision="hold", rule=9, reason="%s The time does not run." % why, missing=[missing], hold_until=None)


def fit_budget(rows: Any, limits: Any) -> list:
    """FR-045, after every row is decided (each row holds its `decide` result). New rows, same order. While the kept
    features together wait longer than the budget, the one that saves least per millisecond goes on hold. The plugin's
    hooks and the row for the whole product are not features on the request's path and do not count."""
    out = [dict(r) for r in rows]
    hard, acts = _limit(_table(limits), BUDGET_LIMIT)
    if hard is None or not acts:
        return out
    kept, total = [], 0.0
    for row in out:
        feature = str(row.get("feature"))
        if row.get("decision") != "keep" or feature == PRODUCT or feature.startswith("plugin_"):
            continue
        dims = _dims(row)
        ms = _waiting_ms(dims)
        if ms is None:
            _to_hold(row, "How long it makes a request wait is not known, so the budget cannot be checked.",
                     "mean waiting")
            continue
        total += ms
        if ms > 0:  # taking out a feature that adds no waiting frees nothing
            share = _share(_value(dims, 12), "share_lo") or 0.0
            kept.append(((share / ms, -ms, feature), ms, row))
    for _key, ms, row in sorted(kept, key=lambda k: k[0]):
        if total <= hard:
            break
        _to_hold(row, "The kept features together wait longer than the budget of %g ms, and this one saves least per "
                      "millisecond." % hard, "room in the waiting budget")
        total -= ms
    return out
