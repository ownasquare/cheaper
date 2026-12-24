"""Layer `result_fingerprint` (import-prune 5): a repeated call that returned the same result. SHADOW ONLY.

Spec: a session-scoped hash of the INPUTS that produced a tool result; an identical later result is replaced by
a short reference; only deterministic results. WHAT THE WIRE ALLOWS: the gateway cannot skip a tool call (it
runs none), and the only rewrite it can make is of a result already in the request, which `result_hash` does
for identical CONTENT. This layer adds the input-keyed view: for a call (tool name + canonical input) made more
than once, it checks whether every repeat returned the same text. A tool whose repeats ever differ is
non-deterministic IN THIS HISTORY and is never counted (the spec's "only deterministic results", measured, not
assumed). Earlier boundary doc: 2026-12-21-import-prune-set-result-fingerprint.md (the response-cache key lives
on another branch and is not copied here).

DECISION LIBRARY (pure; the history is the body, no stored state)
  groups(recs)         {call key: [result recs in order]}
  stable(group)        True when the group has 2+ results with identical text and no differing text
  duplicates(recs)     (stable repeats, non-deterministic calls): a repeat is a result after the first of a
                       stable group whose text is at least MIN_TOKENS (placeholder 50)
"""

from __future__ import annotations

from typing import Any

import tool_layer_core as core

LAYER = "result_fingerprint"
MIN_TOKENS = 50        # PLACEHOLDER; CHEAPER_RESULT_FINGERPRINT_MIN_TOKENS
REF_TOKENS = 12        # the size of the short reference that would stand in


def groups(recs: list) -> dict:
    g: dict = {}
    for r in recs:
        if r.kind == "tool_result" and not r.protected and r.text is not None and r.ik:
            g.setdefault(r.ik, []).append(r)
    return g


def stable(group: list) -> bool:
    return len(group) >= 2 and len({core.digest(x.text) for x in group}) == 1


def duplicates(recs: list, min_tokens: int = MIN_TOKENS) -> tuple:
    reps, nondet = [], 0
    for ik, grp in groups(recs).items():
        if len(grp) < 2:
            continue
        if stable(grp):
            reps += [x for x in grp[1:] if core.est_tokens(x.chars) >= min_tokens]
        else:
            nondet += 1
    return reps, nondet


def analyze(body: dict, recs: list, *, env: Any = None, **_: Any) -> core.Result:
    reps, nondet = duplicates(recs, core.param(env, LAYER, "min_tokens", MIN_TOKENS, 1, 100000))
    saved = sum(max(0, core.est_tokens(x.chars) - REF_TOKENS) for x in reps)
    return core.Result("ok", len(reps), saved, {
        "repeats": len(reps), "nondeterministic_calls": nondet,
        "sums": {"repeats_would_reference": len(reps), "nondeterministic_left_alone": nondet},
        "overlap": "the same bytes result_hash would catch; count them once, not twice"})


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Any = None, model: Any = None) -> tuple:
    return core.run_shadow(LAYER, analyze, body, provider=provider, headers=headers, session=session,
                           sink=sink, env=env, model=model)
