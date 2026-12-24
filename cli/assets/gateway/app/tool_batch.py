"""Layer `tool_batch` (gen 5, phase two): which tool pairs could have been one turn. SHADOW ONLY.

Spec: pairs of tools historically called together with no data dependence are batched into one turn; never when
a dependence is detected. WHAT THE WIRE ALLOWS: the model decides what to call, and the harness runs it; the
gateway cannot merge two calls into one turn. So this layer measures, from the history the client re-sends every
turn, how many assistant turns a batching hint would have saved, and records it. It edits nothing.

DECISION LIBRARY (pure; the history is the body itself, so there is no stored state)
  pairs(recs)        the consecutive calls A then B made in DIFFERENT assistant turns, each with its result
  dependent(a, b)    True when a string or number of B's input (3+ characters) occurs in A's result text or in
                     A's input, or when A's result is not plain text (unknown counts as dependent)
  batchable(recs)    pair names (A, B) seen at least MIN_SUPPORT times with ZERO dependent sightings
Protected blocks (cache_control, error results, unresolved calls, orphans) are never part of a pair.
"""

from __future__ import annotations

from typing import Any, Optional

import tool_layer_core as core

LAYER = "tool_batch"
MIN_SUPPORT = 2            # PLACEHOLDER (the owner gave none); CHEAPER_TOOL_BATCH_MIN_SUPPORT


def _leaves(x: Any, out: list) -> None:
    if isinstance(x, str):
        if len(x) >= 3:
            out.append(x)
    elif isinstance(x, (int, float)) and not isinstance(x, bool):
        if len(str(x)) >= 3:
            out.append(str(x))
    elif isinstance(x, dict):
        for v in x.values():
            _leaves(v, out)
    elif isinstance(x, list):
        for v in x:
            _leaves(v, out)


def dependent(a_in: Any, a_result: Optional[str], b_in: Any) -> bool:
    if a_result is None:
        return True
    hay = a_result + "\n" + (core.canon(a_in) or "")
    vals: list = []
    _leaves(b_in, vals)
    return any(v in hay for v in vals)


def pairs(recs: list) -> list:
    """[(A call rec, A result rec, B call rec)] for consecutive calls in different assistant turns."""
    calls = [r for r in recs if r.kind == "tool_use" and not r.protected and r.paired is not None]
    out = []
    for a, b in zip(calls, calls[1:]):
        res = recs[a.paired]
        if b.mi != a.mi and not res.protected and res.text is not None and a.name != "unknown" and b.name != "unknown":
            out.append((a, res, b))
    return out


def batchable(recs: list, min_support: int = MIN_SUPPORT) -> dict:
    """{(A name, B name): [independent sightings, dependent sightings]} for the pairs that qualify."""
    seen: dict = {}
    for a, res, b in pairs(recs):
        s = seen.setdefault((a.name, b.name), [0, 0])
        s[1 if dependent(a.inp, res.text, b.inp) else 0] += 1
    return {k: v for k, v in seen.items() if v[1] == 0 and v[0] >= min_support}


def analyze(body: dict, recs: list, *, env: Any = None, **_: Any) -> core.Result:
    ms = core.param(env, LAYER, "min_support", MIN_SUPPORT, 1, 50)
    ok = batchable(recs, ms)
    all_pairs = pairs(recs)
    turns = sum(v[0] for v in ok.values())
    dep = sum(1 for a, res, b in all_pairs if dependent(a.inp, res.text, b.inp))
    return core.Result("ok", turns, None, {
        "pairs_seen": len(all_pairs), "dependent_pairs": dep, "batchable_kinds": len(ok),
        "sums": {"turns_would_save": turns, "dependent_left_alone": dep},
        "estimate": "turns only: no token estimate (the saved replay depends on the provider cache)"})


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Any = None, model: Any = None) -> tuple:
    return core.run_shadow(LAYER, analyze, body, provider=provider, headers=headers, session=session,
                           sink=sink, env=env, model=model)
