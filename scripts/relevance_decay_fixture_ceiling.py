#!/usr/bin/env python3
"""Fixture ceiling for relevance decay: what the scorer would save in a SYNTHETIC session, net of the cache.

Fixtures only (no transcript, no event store, no network). The numbers say how the saving moves with the share of
old results the model names again; they are NOT a forecast for real traffic (the real share is unmeasured).
Model, in fresh-input-token equivalents (cache read 0.1, 5-minute write 1.25), session of R rounds, one cold gap
at round R//2 where the checkpoint is taken, replayed on every later call:
    baseline call k  = 0.1*P[k-1] + 1.25*(P[k] - P[k-1])      (the prefix is read, the new turn is written)
    cold call        = 1.25*(P[c] - D)  vs  1.25*P[c]          (the whole prompt is written either way)
    replay call k>c  = 0.1*(P[k-1] - D) + 1.25*(P[k] - P[k-1]) (D tokens fewer to read)
Usage: python3 scripts/relevance_decay_fixture_ceiling.py
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))
import relevance_decay as rd  # noqa: E402


def session(rounds, share):
    """Round r reads src/m<r>.py (about 860 tokens). A `share` of results are named again 15 to 34 rounds later."""
    mention = {}
    for r in range(rounds):
        if (r * 7919) % 100 < share * 100:
            mention.setdefault(r + 15 + (r * 13) % 20, []).append("m%d" % r)
    msgs = [{"role": "user", "content": "Task: fix the app"}]
    for r in range(rounds):
        said = "Reading src/m%d.py." % r + "".join(" Back to src/%s.py." % n for n in mention.get(r, ()))
        body = "\n".join("m%d line %d: value = compute_m%d(%d)  # see src/m%d.py" % (r, k, r, k, r) for k in range(40))
        msgs.append({"role": "assistant", "content": [{"type": "text", "text": said}, {"type": "tool_use", "id": "t%d" % r,
                     "name": "Read", "input": {"path": "src/m%d.py" % r}}]})
        msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t%d" % r, "content": body}]})
    return {"model": "claude-sonnet-5-5", "messages": msgs}


def run(rounds, share):
    full, cfg = session(rounds, share), rd.DecayConfig()
    at = lambda k: {**full, "messages": full["messages"][:2 * k + 1]}
    p = [rd._tokens_from(at(k), 0) for k in range(rounds + 1)]
    c = rounds // 2
    d = rd.plan_decay(at(c), cfg).delta_tokens
    base = 1.25 * p[c] + sum(0.1 * p[k - 1] + 1.25 * (p[k] - p[k - 1]) for k in list(range(1, c)) + list(range(c + 1, rounds + 1)))
    saved = 1.25 * d + sum(0.1 * d for _ in range(c + 1, rounds + 1))
    return p[c], d, base, saved


if __name__ == "__main__":
    print("rounds  named-again  prompt@cold  removed D  D/prompt  session input cost  saved   saved share")
    for rounds in (60, 100, 200):
        for share in (0.0, 0.3, 0.6):
            pc, d, base, saved = run(rounds, share)
            print("%6d  %10.0f%%  %11d  %9d  %7.0f%%  %18.0f  %6.0f  %10.1f%%" % (
                rounds, share * 100, pc, d, 100.0 * d / pc, base, saved, 100.0 * saved / base))
