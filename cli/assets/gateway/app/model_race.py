"""Layer `model_race` (net-new 4): race the cheapest viable model against the next tier. LIBRARY + SHADOW.

NOT WIRED: a race needs the forwarding path to start two upstream calls, hold both streams, run the quality
check on the cheap answer and cancel the loser's connection for real. That is a seam in `app.py`, which belongs
to the decide-path owner (board hard rule 1). This module ships the tested decision and accounting library and a
shadow recorder; `pre_forward` returns the caller's body unchanged and never makes a second call.

Spec: eligible task classes (explain, review, light code fix) launch the cheapest viable model and the next tier
in parallel; the first result that passes a lightweight quality check is returned and the other is cancelled for
real; off for high-stakes or latency-sensitive requests; a task class auto-disables when race cost exceeds the
single-call baseline by more than 20 percent over a rolling window.

DECISION LIBRARY (pure; ledger and rates injected, no clock)
  eligible(task, est_in, headers)    (ok, reason): explain and review; code_fix only when light (est input under
                                     LIGHT_MAX); never summarize/code_gen/default, never a latency header
  cost model (scripts/race_cost_model.py, same algebra)   race = c_full + p*(u_in + f*u_out) + (1-p)*u_full;
                                     net_vs_up = u_full - race; break_even_p = c_full / ((1-f)*u_out)
  RaceLedger(window, min_sample)     per task class rolling (race cost, baseline cost); `overrun` > OVERRUN_LIMIT
                                     with at least min_sample races marks the class disabled
  cancel_plan(cheap_passed, f)       who is cancelled, and the share of its answer already billed
  default_quality_check(text, meta)  non-empty, not cut at max_tokens, balanced code fences; replaceable
"""

from __future__ import annotations

from collections import deque
from typing import Any, Callable, Optional

import layer_kit as lk
import task_class as tc
import tool_layer_core as core

LAYER = "model_race"
OVERRUN_LIMIT = 0.20       # the owner's auto-disable line
WINDOW = 50                # PLACEHOLDER: races in the rolling window; CHEAPER_MODEL_RACE_WINDOW
MIN_SAMPLE = 10            # PLACEHOLDER: races before the overrun can disable a class
LIGHT_MAX = 3000           # PLACEHOLDER: estimated input tokens that make a code fix "light"
QualityCheck = Callable[[str, dict], bool]


def eligible(task: str, est_in: int, headers: Any = None, light_max: int = LIGHT_MAX) -> tuple:
    for h in ("x-cheaper-latency-sensitive", "x-cheaper-no-race"):
        if lk.header(headers, h):
            return False, "latency_sensitive"
    if task in (tc.EXPLAIN, tc.REVIEW):
        return True, "ok"
    if task == tc.CODE_FIX:
        return (True, "ok") if est_in < light_max else (False, "not_light_code_fix")
    return False, "task_class:" + task


def race_cost(c_full: float, u_in: float, u_out: float, p: float, f: float) -> float:
    return c_full + p * (u_in + f * u_out) + (1 - p) * (u_in + u_out)


def net_vs_up(c_full: float, u_in: float, u_out: float, p: float, f: float) -> float:
    return (u_in + u_out) - race_cost(c_full, u_in, u_out, p, f)


def break_even_p(c_full: float, u_out: float, f: float) -> Optional[float]:
    d = (1 - f) * u_out
    return c_full / d if d > 0 else None


class RaceLedger:
    def __init__(self, window: int = WINDOW, min_sample: int = MIN_SAMPLE) -> None:
        self.window, self.min_sample = window, min_sample
        self._by: dict = {}

    def record(self, task: str, race: float, baseline: float) -> None:
        self._by.setdefault(task, deque(maxlen=self.window)).append((float(race), float(baseline)))

    def overrun(self, task: str) -> Optional[float]:
        d = self._by.get(task)
        if not d or len(d) < self.min_sample:
            return None
        base = sum(b for _r, b in d)
        return (sum(r for r, _b in d) - base) / base if base > 0 else None

    def disabled(self, task: str) -> bool:
        o = self.overrun(task)
        return o is not None and o > OVERRUN_LIMIT


def cancel_plan(cheap_passed: bool, f: float) -> dict:
    """When the cheap answer passes, the next tier is cancelled after it has generated share `f` of its answer
    (its input is billed whole); when it fails, nothing is cancelled and the next tier runs on."""
    if cheap_passed:
        return {"return": "cheap", "cancel": "next_tier", "billed_output_share_of_cancelled": f}
    return {"return": "next_tier", "cancel": None, "billed_output_share_of_cancelled": 0.0}


def default_quality_check(text: str, meta: Optional[dict] = None) -> bool:
    meta = meta or {}
    if not isinstance(text, str) or len(text.strip()) < 20:
        return False
    if meta.get("stop_reason") in ("max_tokens", "refusal"):
        return False
    return text.count("```") % 2 == 0


def analyze(body: dict, recs: list, *, headers: Any = None, env: Any = None, ledger: Optional[RaceLedger] = None,
            **_: Any) -> core.Result:
    est_in = core.est_tokens(len(core.canon(body) or ""))
    task = tc.classify(body).name
    ok, why = eligible(task, est_in, headers, core.param(env, LAYER, "light_max", LIGHT_MAX, 100, 1000000))
    if not ok:
        return core.Result("ineligible:" + why, 0, None, {"task_class": task})
    off = bool(ledger and ledger.disabled(task))
    return core.Result("ok" if not off else "class_disabled_overrun", 0 if off else 1, None, {
        "task_class": task, "race_extra_input_tokens": est_in,
        "sums": {"eligible_races": 0 if off else 1},
        "wired": "library_only: needs two-upstream forwarding and real stream cancellation in app.py"})


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Any = None, model: Any = None,
                ledger: Optional[RaceLedger] = None) -> tuple:
    return core.run_shadow(LAYER, analyze, body, provider=provider, headers=headers, session=session,
                           sink=sink, env=env, model=model, needs_recs=False, ledger=ledger)
