"""sys_drop: System segments with zero references over the last 4 turns. A segment holding a directive (always, never, must, ...) is keep-set and is never marked by a drop layer.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_SYS_DROP=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-sys-drop.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "sys_drop"
PARAMS = k.params(30, window=(4, 1, 1000), min_turns=(4, 1, 1000))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    pool, kept = k.sys_pool(blocks, cfg, drop=True)
    adv = k.mark_when(blocks, cfg, lambda b, m, c: not any(t >= c.current_turn - c.get("window") + 1 for t in m.turns),
                      "drop", lambda b, m: "refs_in_window=0 tokens=%d" % b.tokens, pool=pool)
    adv.detail["directive_kept"] = kept
    return adv


_L = ca.AdviceLayer(LAYER, score, PARAMS, allow_system=True)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
