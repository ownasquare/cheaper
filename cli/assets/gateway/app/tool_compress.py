"""Layer `tool_compress` (constant-propagation 4): by-type reduction of a tool result. SHADOW ONLY.

Spec: by result type, long lists keep the first N and last M plus a count, large objects keep keys plus a size
note, verbose logs keep error and warning lines; the full result stays cached; skip results under 200 tokens or
tools needing full fidelity. WHY NO REWRITE: (1) "the full result stays cached" has no wire path: the model
talks to the harness and the gateway runs no tool, so a reduced result can only be recovered by re-running the
tool; (2) `nonllm_compress` already owns the one wired rewrite of a tool result (decided once, reproduced byte
for byte), and a second rewriter on the same bytes would fight it. So this layer ships the pure by-type reducer
(`reduce`, ready for nonllm_compress's owner to adopt) and records how many tokens it WOULD remove.

DECISION LIBRARY (pure)
  classify(text)   json_array | json_object | log | text
  reduce(text)     (shorter text, kind) or None when it is not worth it (under MIN_SAVING shorter) or not parseable
  skip rules       under MIN_TOKENS (200), is_error, protected, or a tool on FULL_FIDELITY
"""

from __future__ import annotations

import json
import re
from typing import Any, Optional

import tool_layer_core as core

LAYER = "tool_compress"
MIN_TOKENS = 200           # the owner's floor
KEEP_FIRST = 5             # PLACEHOLDER N
KEEP_LAST = 5              # PLACEHOLDER M
MIN_SAVING = 0.25          # keep a reduction only if it is at least this much shorter
FULL_FIDELITY = ("Read", "Edit", "MultiEdit", "Write", "NotebookEdit", "TodoWrite")
_SIGNAL = re.compile(r"\b(error|err|fatal|exception|traceback|fail(?:ed|ure)?|warn(?:ing)?|panic)\b", re.I)
VALUE_CAP = 120            # an object value serialized longer than this is replaced by a size note


def classify(text: str) -> str:
    s = text.lstrip()
    if s[:1] in ("{", "["):
        try:
            return "json_array" if isinstance(json.loads(text), list) else "json_object"
        except ValueError:
            pass
    return "log" if text.count("\n") >= 20 else "text"


def _dump(o: Any) -> str:
    return json.dumps(o, separators=(",", ":"), ensure_ascii=False, default=str)


def reduce(text: str, first: int = KEEP_FIRST, last: int = KEEP_LAST) -> Optional[tuple]:
    kind = classify(text)
    out: Optional[str] = None
    if kind == "json_array":
        arr = json.loads(text)
        if len(arr) > first + last + 1:
            gone = len(arr) - first - last
            out = _dump(arr[:first] + [{"_cheaper": "%d of %d items omitted" % (gone, len(arr))}] + arr[-last:])
    elif kind == "json_object":
        obj, slim = json.loads(text), {}
        for k, v in obj.items():
            ser = _dump(v)
            slim[k] = v if len(ser) <= VALUE_CAP else "<%s, %d chars omitted>" % (type(v).__name__, len(ser))
        out = _dump(slim)
    elif kind == "log":
        lines = text.split("\n")
        keep = {i for i, ln in enumerate(lines) if _SIGNAL.search(ln)}
        keep |= set(range(min(first, len(lines)))) | set(range(max(0, len(lines) - last), len(lines)))
        if len(keep) < len(lines):
            res, prev = [], -1
            for i in sorted(keep):
                if i != prev + 1:
                    res.append("[... %d lines omitted ...]" % (i - prev - 1))
                res.append(lines[i])
                prev = i
            if prev != len(lines) - 1:
                res.append("[... %d lines omitted ...]" % (len(lines) - 1 - prev))
            out = "\n".join(res)
    if out is None or len(out) > len(text) * (1 - MIN_SAVING):
        return None
    return out, kind


def analyze(body: dict, recs: list, *, env: Any = None, **_: Any) -> core.Result:
    import os
    extra = {x.strip() for x in str((os.environ if env is None else env).get("CHEAPER_TOOL_COMPRESS_FULL_TOOLS", ""))[:400].split(",")}
    full = set(FULL_FIDELITY) | {x for x in extra if x}
    kinds: dict = {}
    saved = would = skipped = 0
    for r in recs:
        if r.kind != "tool_result" or r.protected or r.text is None:
            continue
        if r.name in full or core.est_tokens(r.chars) < MIN_TOKENS or r.chars > core.MAX_TEXT:
            skipped += 1
            continue
        red = reduce(r.text)
        if red is None:
            continue
        would += 1
        saved += core.est_tokens(r.chars - len(red[0]))
        kinds[red[1]] = kinds.get(red[1], 0) + 1
    return core.Result("ok", would, saved, {
        "kinds": kinds, "skipped_small_or_full_fidelity": skipped,
        "sums": {"results_would_reduce": would},
        "owner_of_rewrite": "nonllm_compress", "full_result_recoverable": "only by re-running the tool"})


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Any = None, model: Any = None) -> tuple:
    return core.run_shadow(LAYER, analyze, body, provider=provider, headers=headers, session=session,
                           sink=sink, env=env, model=model)
