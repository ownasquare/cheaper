"""fieldentropy_truncate: High-entropy fields (identifiers, digests, encoded blobs) nobody referenced, in results over 40 tokens.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_FIELDENTROPY_TRUNCATE=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-fieldentropy-truncate.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "fieldentropy_truncate"
PARAMS = k.params(41, field_min_tokens=(8, 1, 100000), min_entropy=(4.5, 0.0, 8.0))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return k.field_rule(blocks, cfg, cfg.get("min_entropy"))


_L = ca.AdviceLayer(LAYER, score, PARAMS, pairs=False)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
