"""Layer `tool_batch` (gen 5, phase two): which tool pairs could have been one turn. SHADOW ONLY.

Spec: pairs of tools historically called together with no data dependence are batched into one turn; never when
a dependence is detected. WHAT THE WIRE ALLOWS: the model decides what to call, and the harness runs it; the
gateway cannot merge two calls into one turn. So this layer reads the history the client re-sends every turn,
records which pairs it would recommend and how many turns batching them would have saved. It edits nothing.

DECISION LIBRARY (pure; the history is the body itself, so there is no stored state)
  Two kinds of sighting of a pair of tool names:
    together     both calls issued in the same assistant turn (independent by construction)
    consecutive  A in one tool-calling turn, B in the next one, with no new user text between them
  dependent(a_in, a_result, b_in)
               True when a string or number of B's input occurs in A's result text or A's input, or when A's
               result is not plain text (unknown counts as dependent). A value of 1 or 2 characters must occur
               as a whole word or number, so 7 is not found inside 1700. Booleans and null are ignored.
               B is checked against EVERY call of the previous turn: depending on one is depending on the turn.
  recommended  a pair seen (together or consecutive) at least MIN_SUPPORT times and NEVER seen dependent, in
               either order. Logged as digests, never as tool names.
  turns_would_save
               turn boundaries where an independent consecutive pair, seen that way MIN_SUPPORT times, sat.
Protected blocks (cache_control, error results, unresolved calls) are never A; a protected or unresolved call
is never B. A turn is never skipped over to make two other turns neighbours.
"""

from __future__ import annotations

import re
from collections import Counter
from itertools import combinations
from typing import Any, Optional

import tool_layer_core as core

LAYER = "tool_batch"
MIN_SUPPORT = 2            # PLACEHOLDER (the owner gave none); CHEAPER_TOOL_BATCH_MIN_SUPPORT
SHORT = 3                  # a value under this many characters must match as a whole word or number
MAX_DIGESTS = 100          # a bound on the event; `recommended_kinds` still counts all of them
_ESCAPED_SPACE = re.compile(r"\\[ntr]")


def _leaves(x: Any, out: list) -> None:
    if isinstance(x, str):
        if x:
            out.append(x)
    elif isinstance(x, (int, float)) and not isinstance(x, bool):
        out.append(str(x))
    elif isinstance(x, dict):
        for v in x.values():
            _leaves(v, out)
    elif isinstance(x, list):
        for v in x:
            _leaves(v, out)


def _haystack(calls: list) -> tuple:
    """(long, short) search texts over [(input, result text)]; short leaves out the input's key names."""
    short: list = []
    canon: list = []
    for inp, text in calls:
        short.append(text)
        _leaves(inp, short)
        canon.append(core.canon(inp) or "")
    plain = "\n".join(short)
    return plain + "\n" + "\n".join(canon), _ESCAPED_SPACE.sub(" ", plain)


def _uses(b_in: Any, hay: tuple) -> bool:
    long, short = hay
    vals: list = []
    _leaves(b_in, vals)
    for v in set(vals):
        if len(v) >= SHORT:
            if v in long:
                return True
        elif any(c.isalnum() for c in v) and re.search(
                r"(?<![^\W_])(?<!\d\.)" + re.escape(v) + r"(?![^\W_])(?!\.\d)", short):
            return True
    return False


def dependent(a_in: Any, a_result: Optional[str], b_in: Any) -> bool:
    if a_result is None:
        return True
    return _uses(b_in, _haystack([(a_in, a_result)]))


def _has_text(content: Any) -> bool:
    """Whether a message carries text at all. The text itself is never looked at beyond being non-blank."""
    if isinstance(content, str):
        return bool(content.strip())
    return isinstance(content, list) and any(
        isinstance(x, dict) and x.get("type") == "text" and isinstance(x.get("text"), str) and x["text"].strip()
        for x in content)


def _new_request(msgs: list, after: int, before: int) -> bool:
    return any(isinstance(m, dict) and m.get("role") == "user" and _has_text(m.get("content"))
               for m in msgs[after + 1:before])


def _key(a: str, b: str) -> tuple:
    return (a, b) if a <= b else (b, a)


def _scan(recs: list, msgs: list) -> tuple:
    """(together, steps): turns in which each unordered name pair was issued at once, and for each pair of
    neighbouring tool turns a {(A name, B name): dependent} map."""
    turns: dict = {}
    for r in recs:
        if r.kind == "tool_use":
            turns.setdefault(r.mi, []).append((r, recs[r.paired] if r.paired is not None else None))

    def is_b(use: Any) -> bool:
        return not use.protected and use.paired is not None and use.name != "unknown"

    together: Counter = Counter()
    steps: list = []
    prev: Optional[tuple] = None
    for mi, calls in turns.items():
        names = Counter(u.name for u, _r in calls if is_b(u))
        together.update(combinations(sorted(names), 2))
        together.update((n, n) for n, c in names.items() if c > 1)
        if prev is not None and names and not _new_request(msgs, prev[0], mi):
            a_names = {u.name for u, r in prev[1] if is_b(u) and not r.protected and r.text is not None}
            if a_names:
                unknown = any(r is None or r.text is None for _u, r in prev[1])
                hay = None if unknown else _haystack([(u.inp, r.text) for u, r in prev[1]])
                b_dep: dict = {}
                for u, _r in calls:
                    if is_b(u):
                        b_dep[u.name] = b_dep.get(u.name, False) or unknown or _uses(u.inp, hay)
                steps.append({(a, b): d for a in a_names for b, d in b_dep.items()})
        prev = (mi, calls)
    return together, steps


def _judge(together: Counter, steps: list, min_support: int) -> tuple:
    """(seen, batchable, recommended): see the module text."""
    seen: dict = {}
    for step in steps:
        for k, dep in step.items():
            seen.setdefault(k, [0, 0])[1 if dep else 0] += 1
    bad = {_key(*k) for k, v in seen.items() if v[1]}
    ok = {k: v for k, v in seen.items() if _key(*k) not in bad and v[0] >= min_support}
    support = Counter(together)
    for k, v in seen.items():
        support[_key(*k)] += v[0]
    return seen, ok, sorted(k for k, n in support.items() if k not in bad and n >= min_support)


def batchable(recs: list, min_support: int = MIN_SUPPORT, msgs: Any = ()) -> dict:
    """{(A name, B name): [independent sightings, dependent sightings]} for the consecutive pairs that qualify."""
    return _judge(*_scan(recs, list(msgs)), min_support)[1]


def analyze(body: dict, recs: list, *, env: Any = None, **_: Any) -> core.Result:
    ms = core.param(env, LAYER, "min_support", MIN_SUPPORT, 1, 50)
    together, steps = _scan(recs, body.get("messages") or [])
    seen, ok, rec = _judge(together, steps, ms)
    turns = sum(1 for step in steps if any(k in ok and not dep for k, dep in step.items()))
    dep = sum(v[1] for v in seen.values())
    return core.Result("ok", turns, None, {
        "pairs_seen": sum(v[0] + v[1] for v in seen.values()), "dependent_pairs": dep,
        "batchable_kinds": len(ok), "co_issued_pairs": sum(together.values()),
        "recommended_kinds": len(rec),
        "recommended": [core.digest(a + "\x00" + b) for a, b in rec[:MAX_DIGESTS]],
        "sums": {"turns_would_save": turns, "dependent_left_alone": dep},
        "estimate": "turns only: no token estimate (the saved replay depends on the provider cache)"})


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Any = None, model: Any = None) -> tuple:
    return core.run_shadow(LAYER, analyze, body, provider=provider, headers=headers, session=session,
                           sink=sink, env=env, model=model)
