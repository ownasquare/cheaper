"""DeepSeek fingerprints: capability data, peak-hour pricing and the effort dial.

Sits beside `fingerprints_claude.py` / `fingerprints_codex.py` and exposes the same names the
router builds a `Fingerprint` from (VENDOR, RUNGS, RUNG_TO_TIER, TIER_TO_RUNG, EFFORT_BY_TIER,
the pattern lists), plus the DeepSeek-only data the other vendors have no equivalent for:
a time-of-day price, a continuous reasoning dial, and per-harness benchmark scores. Pure
data and pure functions, standard library only, no network.

WHAT IS VERIFIED AND WHAT IS NOT
================================
OBSERVED (fetched 2026-12-20 from https://api-docs.deepseek.com/quick_start/pricing):
  * `deepseek-flash` is served by DeepSeek-V4.1-Flash-1214; `deepseek-v4-pro` by V4-Pro-0813.
  * Peak = 01:00-04:00 and 06:00-10:00 UTC, Monday-Friday, EXCLUDING Chinese public holidays;
    every other hour, weekends and holidays in full are off-peak. Off-peak is half of peak.
  * Per 1M tokens, peak / off-peak: Flash input miss 0.30 / 0.15, cache hit 0.006 / 0.003,
    output 1.20 / 0.60. Pro input miss 1.32 / 0.66, cache hit 0.044 / 0.022, output 3.96 / 1.98.
  * The legacy ids `deepseek-v4-flash` and `deepseek-v4-flash-vision-exp` are still accepted and
    are billed at the Flash price.
  * `reasoning_effort="high"` is a string the API accepts (its documented examples).
SPEC-CLAIMED, NOT CONFIRMED by the docs page above: the 1-100 numeric reasoning dial, the
Terminal-Bench 4.1 scores, cost per task and the 97% cache-hit figure. They are carried as data
because the owner's spec states them, and nothing branches on them except `retry_plan`.
UNVERIFIED: `CHINESE_HOLIDAYS_2026` was written from memory of the State Council schedule, not
fetched. It only moves a weekday from "peak" to "off-peak" (a cheaper estimate), and dates outside
its coverage are treated as ordinary weekdays, so an out-of-coverage error overestimates cost.

THE PRO INVERSION
=================
V4 Pro ranks above Flash in price and in `tier_rank`, and BELOW it on every agentic-coding
harness we hold a score for (14.1 vs 44.95 on mini-swe-agent). Pro is a long-context knowledge
model, not a coding upgrade. `CODING_UPGRADE_OVER_FLASH` is False and tests pin it, so an edit
cannot quietly treat "more expensive" as "better at terminal work".

HOW IT RELATES TO THE ROUTER'S PATTERNS
=======================================
There is NO DeepSeek-specific vocabulary here. router.py's header records that the regex cascade
is a coin flip at ranking difficulty (AUC 0.517 / 0.499) and that more patterns were measured
not to help; no DeepSeek traffic corpus exists in this repository. The lists below are copies of
Claude's, so classification is byte-identical to what DeepSeek traffic was routed on before
dispatch. What changes is the label (rung) and the emitted effort, not the tier chosen.
"""

from __future__ import annotations

import datetime as _dt
from typing import Optional

import fingerprints_claude as _claude

VENDOR = "deepseek"
MODEL_PREFIX = "deepseek-"

# --- ladder ----------------------------------------------------------------------------
# Two rungs over the catalog's two DeepSeek models. The ROUTER only ever emits flash.
RUNGS = ("flash", "pro")
RUNG_TO_TIER = {"flash": "haiku", "pro": "opus"}
# `opus` maps to "flash" too: the router never emits Pro (see cap_model_map), so the rung
# label matches the model served. "pro" stays in RUNGS, reserved as codex's `low` / `codex` are.
TIER_TO_RUNG = {"haiku": "flash", "sonnet": "flash", "opus": "flash"}

# Same low/medium/high vocabulary as the other vendors: the router EMITS effort in this
# vocabulary and never applies it. `dial_for()` turns it into a 1-100 dial value.
EFFORT_BY_TIER = {"haiku": "low", "sonnet": "medium", "opus": "high"}

# --- effort dial (spec section 3) --------------------------------------------------------
DIAL_MIN, DIAL_MAX = 1, 100
# Spec section 3: low 25, medium 50, high 75, xhigh 90, max 100. (Spec section 6 prints the
# test line as "low-50-high-75-xhigh-90-max-100"; that contradicts section 3 and section 5's
# "+25" step, so section 3 is followed. The no-reasoning preset is not a dial value: it is
# the absence of thinking, so it is None.)
EFFORT_PRESETS = {"low": 25, "medium": 50, "high": 75, "xhigh": 90, "max": 100}
NO_REASONING_PRESET = None
DEFAULT_WORKHORSE_DIAL = 50
RETRY_DIAL_STEP = 25


def dial_for(effort: Optional[str]) -> Optional[int]:
    """Preset name -> dial value; "none"/None -> None (no reasoning); unknown -> the workhorse
    default rather than an exception, because the effort string comes from a caller."""
    if effort is None or str(effort).strip().lower() in ("none", "off", "no-reasoning"):
        return NO_REASONING_PRESET
    return EFFORT_PRESETS.get(str(effort).strip().lower(), DEFAULT_WORKHORSE_DIAL)


def clamp_dial(value: int) -> int:
    return max(DIAL_MIN, min(DIAL_MAX, int(value)))


# --- peak / off-peak ---------------------------------------------------------------------
# Half-open [start, end) UTC hours: 01:00-04:00 is hours 1, 2, 3.
PEAK_HOURS_UTC = ((1, 4), (6, 10))
OFFPEAK_MULTIPLIER = 0.5

# Chinese public holidays, off-peak in full. UNVERIFIED (see module docstring). Peak windows
# are 09:00-12:00 and 14:00-18:00 Beijing, so the UTC date equals the Beijing date for every
# peak hour and one date test is exact. Make-up working Saturdays are ignored: the vendor's
# wording is "Monday through Friday".
CHINESE_HOLIDAYS_2026 = (
    (_dt.date(2026, 1, 1), _dt.date(2026, 1, 3)),     # New Year
    (_dt.date(2026, 2, 15), _dt.date(2026, 2, 23)),   # Spring Festival
    (_dt.date(2026, 4, 4), _dt.date(2026, 4, 6)),     # Qingming
    (_dt.date(2026, 5, 1), _dt.date(2026, 5, 5)),     # Labour Day
    (_dt.date(2026, 6, 19), _dt.date(2026, 6, 21)),   # Dragon Boat
    (_dt.date(2026, 9, 25), _dt.date(2026, 9, 27)),   # Mid-Autumn
    (_dt.date(2026, 10, 1), _dt.date(2026, 10, 7)),   # National Day
)
HOLIDAY_COVERAGE = (_dt.date(2026, 1, 1), _dt.date(2026, 12, 31))
HOLIDAYS_VERIFIED = False


def _utc(dt: _dt.datetime) -> _dt.datetime:
    """Naive datetimes are taken as UTC; aware ones are converted."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=_dt.timezone.utc)
    return dt.astimezone(_dt.timezone.utc)


def is_chinese_holiday(d: _dt.date) -> bool:
    return any(a <= d <= b for a, b in CHINESE_HOLIDAYS_2026)


def is_peak_now(dt: _dt.datetime) -> bool:
    """True when `dt` falls in a DeepSeek peak window (full price)."""
    u = _utc(dt)
    if u.weekday() >= 5 or is_chinese_holiday(u.date()):
        return False
    return any(a <= u.hour < b for a, b in PEAK_HOURS_UTC)


def next_offpeak(dt: _dt.datetime, horizon_days: int = 14) -> _dt.datetime:
    """The first moment at or after `dt` that is off-peak, for scheduling non-urgent calls.
    Returns `dt` itself when it already is. Hour-granular; raises if none in the horizon
    (which cannot happen with the real windows, so it would mean the table was broken)."""
    cur = _utc(dt)
    if not is_peak_now(cur):
        return dt
    cur = cur.replace(minute=0, second=0, microsecond=0)
    for _ in range(horizon_days * 24):
        cur += _dt.timedelta(hours=1)
        if not is_peak_now(cur):
            return cur
    raise RuntimeError("no off-peak hour within the horizon: the peak table is broken")


# --- per-model fingerprints --------------------------------------------------------------
# Harness keys for tb4_1_score_by_harness (percent). A model with no published score for a
# harness simply has no key: absence is "unknown", never zero.
HARNESS_CLAUDE_CODE = "claude-code"           # vendor self-reported through Claude Code
HARNESS_DEEPSEEK = "deepseek-harness"         # independent, DeepSeek Harness
HARNESS_MINI_SWE_AGENT = "mini-swe-agent"     # Vals.ai

_COMMON = {
    "context_window": 1_000_000,
    "max_output": 384_000,
    "effort_dial_min": DIAL_MIN,
    "effort_dial_max": DIAL_MAX,
    "effort_presets": dict(EFFORT_PRESETS),
    "open_weights": True,
    "license": "MIT",
    "peak_hours_utc": [list(w) for w in PEAK_HOURS_UTC],
    "offpeak_multiplier": OFFPEAK_MULTIPLIER,
    "swe_bench_published": False,
}

MODEL_FINGERPRINTS = {
    "deepseek-flash": {
        **_COMMON,
        "tier_rank": 2,                       # workhorse
        "peak_price_in": 0.30, "peak_price_out": 1.20,
        "offpeak_price_in": 0.15, "offpeak_price_out": 0.60,
        "cache_read_price": 0.006, "cache_read_price_offpeak": 0.003,
        "tb4_1_score_by_harness": {
            HARNESS_CLAUDE_CODE: 61.1, HARNESS_DEEPSEEK: 54.0, HARNESS_MINI_SWE_AGENT: 44.95,
        },
        "cost_per_task_range": (0.43, 0.68),
        "active_params": "16B", "total_params": "552B",
        "parallel_tool_calls": True,          # 1214 build
        "notes": "V4.1 Flash 1214 (Dec 14 2026 build). Terminal-Bench spread across harnesses "
                 "is 16 points. Agentic-coding default.",
    },
    "deepseek-v4-pro": {
        **_COMMON,
        "tier_rank": 1,                       # planner
        "peak_price_in": 1.32, "peak_price_out": 3.96,
        "offpeak_price_in": 0.66, "offpeak_price_out": 1.98,
        "cache_read_price": 0.044, "cache_read_price_offpeak": 0.022,
        # Only the Vals figure is published for Pro. Do not invent the other two.
        "tb4_1_score_by_harness": {HARNESS_MINI_SWE_AGENT: 14.1},
        "cost_per_task_range": None,
        "active_params": None, "total_params": None,
        "parallel_tool_calls": None,          # not stated for Pro
        "notes": "V4 Pro 0813. Weaker than Flash at agentic coding; route to it for long-context "
                 "knowledge work only.",
    },
}

# Legacy ids the vendor still accepts and bills as Flash.
MODEL_ALIASES = {
    "deepseek-v4-flash": "deepseek-flash",
    "deepseek-v4-flash-vision-exp": "deepseek-flash",
}

CODING_UPGRADE_OVER_FLASH = False   # the Pro inversion, see module docstring
CODING_TASK_KINDS = ("terminal", "repo", "agentic_coding")
LONG_CONTEXT_TASK_KINDS = ("long_context_knowledge",)

CACHE_HIT_FLOOR = 0.80   # below this a session has a prompt-structure defect (spec section 3.2)


def canonical_model_id(model_id: Optional[str]) -> Optional[str]:
    """A DeepSeek model id (alias resolved) or None for anything else. Prefix dispatch: only
    ids starting `deepseek-` are ours, and an unlisted one (deepseek-r1, a future name) is None
    rather than a guess, so the caller falls back to the generic path."""
    if not isinstance(model_id, str):
        return None
    m = model_id.strip().lower()
    if not m.startswith(MODEL_PREFIX):
        return None
    m = MODEL_ALIASES.get(m, m)
    return m if m in MODEL_FINGERPRINTS else None


def fingerprint_for_model(model_id: Optional[str]) -> Optional[dict]:
    cid = canonical_model_id(model_id)
    return MODEL_FINGERPRINTS[cid] if cid else None


def cap_model_map(models: dict, pinned=()) -> dict:
    """A copy of a tier -> model-id map with every UNPINNED tier that resolves to V4 Pro
    replaced by Flash. The replacement is the map's own Flash id when it has one (so the
    catalog-priced id keeps the dollar ceiling on), else `deepseek-flash`. A tier in `pinned`
    (an operator's explicit choice) and any non-DeepSeek id are left exactly as given."""
    out = dict(models)
    flash = next((m for m in models.values() if canonical_model_id(m) == "deepseek-flash"),
                 "deepseek-flash")
    for tier, model in models.items():
        if tier not in pinned and canonical_model_id(model) == "deepseek-v4-pro":
            out[tier] = flash
    return out


def preferred_model_for(task_kind: str) -> str:
    """Flash for terminal / repo / agentic coding, Pro only for long-context knowledge work."""
    if task_kind in LONG_CONTEXT_TASK_KINDS:
        return "deepseek-v4-pro"
    return "deepseek-flash"


def score_for_harness(model_id: str, harness: str) -> Optional[float]:
    """Terminal-Bench 4.1 percent for the harness Cheaper actually runs, or None if none is
    published. Never falls back to a different harness's number: a 16-point range between
    harnesses is the reason this exists."""
    fp = fingerprint_for_model(model_id)
    return None if fp is None else fp["tb4_1_score_by_harness"].get(harness)


def effective_price(model_id: str, dt: _dt.datetime, cache_hit_ratio: float = 0.0,
                    output_per_input: float = 0.0) -> float:
    """Blended USD per 1M INPUT tokens at time `dt`: the cached share of input at the cache-hit
    rate, the rest at the miss rate, plus `output_per_input` output tokens per input token at the
    output rate. Defaults price the input side only. Raises on a model that is not ours."""
    fp = fingerprint_for_model(model_id)
    if fp is None:
        raise ValueError(f"not a DeepSeek model: {model_id!r}")
    if not 0.0 <= cache_hit_ratio <= 1.0:
        raise ValueError("cache_hit_ratio must be within [0, 1]")
    if output_per_input < 0:
        raise ValueError("output_per_input must be >= 0")
    peak = is_peak_now(dt)
    miss = fp["peak_price_in"] if peak else fp["offpeak_price_in"]
    hit = fp["cache_read_price"] if peak else fp["cache_read_price_offpeak"]
    out = fp["peak_price_out"] if peak else fp["offpeak_price_out"]
    return cache_hit_ratio * hit + (1.0 - cache_hit_ratio) * miss + output_per_input * out


def cache_defect(cache_hit_ratio: float) -> bool:
    """True when a session's cache-hit ratio is under the floor: flag it as a prompt-structure
    defect (stable prefix not stable), not as a model problem."""
    return cache_hit_ratio < CACHE_HIT_FLOOR


# --- retry (spec section 5) --------------------------------------------------------------
TOOL_CALL_ERROR = "tool_call_error"
REASONING_FAILURE = "reasoning_failure"


def retry_plan(failure_kind: str, model_id: str, dial: Optional[int]) -> dict:
    """What to change on a retry. The MODEL NEVER CHANGES: Pro is worse at this work, so a
    failed Flash call is not retried on Pro. A tool-call error keeps the dial and pins the 1214
    build; a reasoning failure raises the dial by 25 (capped at 100)."""
    cid = canonical_model_id(model_id)
    if cid is None:
        raise ValueError(f"not a DeepSeek model: {model_id!r}")
    base = DEFAULT_WORKHORSE_DIAL if dial is None else clamp_dial(dial)
    if failure_kind == TOOL_CALL_ERROR:
        return {"model": cid, "dial": base, "enforce_build": "1214"}
    if failure_kind == REASONING_FAILURE:
        return {"model": cid, "dial": clamp_dial(base + RETRY_DIAL_STEP), "enforce_build": None}
    raise ValueError(f"unknown failure kind: {failure_kind!r}")


# --- patterns ------------------------------------------------------------------------------
# Copies, not aliases: a later `.append` here must never mutate the Claude lists.
STRONG_PATTERNS = list(_claude.STRONG_PATTERNS)
WEAK_GROUPS = {g: list(ps) for g, ps in _claude.WEAK_GROUPS.items()}
RISK_CUE_PATTERN = _claude.RISK_CUE_PATTERN
SONNET_PATTERNS = list(_claude.SONNET_PATTERNS)
MULTISTEP_PATTERNS = list(_claude.MULTISTEP_PATTERNS)
CUE_ONLY_GROUPS: frozenset = frozenset()
