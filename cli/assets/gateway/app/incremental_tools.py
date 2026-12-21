"""Layer `incremental_tools` (second-wave 4): manifest first, ranges on request. SHADOW ONLY.

Spec: a tool result over a size threshold first gets a short manifest (path, size, structure summary); the model
asks for ranges; skip results under 2,000 tokens or atomic tools; a manifest-then-full-result request is a miss,
and above a 10 percent miss rate the layer disables itself for that tool. WHAT THE WIRE ALLOWS: the gateway runs
no tool and the harness offers no range tool, so "the model asks for a range" has no path. This layer records
which results WOULD have been replaced by a manifest, the tokens that would save, and the miss rate the
history shows, so the owner can decide whether a range tool is worth building.

DECISION LIBRARY (pure; the history is the body, so no stored state)
  manifest(text, hint)   {"path", "chars", "lines", "shape", "keys"}: shape is json_object, json_array, log or text
  eligible(rec)          result of at least MIN_TOKENS (2,000), plain text, not protected, tool not atomic
  miss_rates(recs)       per tool: of its eligible results, how many were followed by a LATER call with the same
                         tool and input (the model re-asking for the full thing); `disabled` above MISS_LIMIT
                         once a tool has MIN_SAMPLE eligible results
"""

from __future__ import annotations

import json
from typing import Any, Optional

import tool_layer_core as core

LAYER = "incremental_tools"
MIN_TOKENS = 2000          # the owner's threshold
MISS_LIMIT = 0.10          # the owner's miss rate
MIN_SAMPLE = 5             # PLACEHOLDER: results before a rate can disable a tool
ATOMIC = ("edit", "write", "todo", "notebook", "multiedit")    # PLACEHOLDER name fragments (lower case)
PATH_KEYS = ("file_path", "path", "filename", "command", "url", "pattern")


def atomic(tool: str, extra: str = "") -> bool:
    n = tool.lower()
    return any(a in n for a in ATOMIC) or n in {x.strip().lower() for x in extra.split(",") if x.strip()}


def manifest(text: str, inp: Any = None) -> dict:
    path = None
    if isinstance(inp, dict):
        for k in PATH_KEYS:
            if isinstance(inp.get(k), str):
                path = inp[k][:200]
                break
    shape, keys = "text", None
    s = text.lstrip()
    if s[:1] in "{[":
        try:
            obj = json.loads(text)
            shape = "json_object" if isinstance(obj, dict) else "json_array"
            keys = sorted(obj)[:20] if isinstance(obj, dict) else len(obj)
        except ValueError:
            shape = "text"
    if shape == "text" and text.count("\n") > 20 and sum(1 for ln in text.split("\n", 400)[:400]
                                                          if ln[:1].isdigit() or "[" in ln[:30]) > 10:
        shape = "log"
    return {"path": path, "chars": len(text), "lines": text.count("\n") + 1, "shape": shape, "keys": keys}


def manifest_tokens(m: dict) -> int:
    return core.est_tokens(len(json.dumps(m, separators=(",", ":"), default=str)) + 60)


def eligible(rec: Any, extra_atomic: str = "") -> bool:
    return (rec.kind == "tool_result" and not rec.protected and rec.text is not None
            and core.est_tokens(rec.chars) >= MIN_TOKENS and not atomic(rec.name, extra_atomic))


def miss_rates(recs: list, extra_atomic: str = "", min_sample: int = MIN_SAMPLE) -> dict:
    out: dict = {}
    for i, r in enumerate(recs):
        if not eligible(r, extra_atomic):
            continue
        st = out.setdefault(r.name, {"results": 0, "misses": 0})
        st["results"] += 1
        if r.ik and any(x.kind == "tool_use" and x.ik == r.ik and x.mi > r.mi for x in recs[i + 1:]):
            st["misses"] += 1
    for st in out.values():
        st["disabled"] = st["results"] >= min_sample and st["misses"] / st["results"] > MISS_LIMIT
    return out


def analyze(body: dict, recs: list, *, env: Any = None, **_: Any) -> core.Result:
    import os
    extra = str((os.environ if env is None else env).get("CHEAPER_INCREMENTAL_TOOLS_ATOMIC", ""))[:400]
    rates = miss_rates(recs, extra, core.param(env, LAYER, "min_sample", MIN_SAMPLE, 1, 1000))
    would, saved, skipped_off = 0, 0, 0
    uses = {r.id: r for r in recs if r.kind == "tool_use"}
    for r in recs:
        if not eligible(r, extra):
            continue
        if rates.get(r.name, {}).get("disabled"):
            skipped_off += 1
            continue
        would += 1
        saved += max(0, core.est_tokens(r.chars) - manifest_tokens(manifest(r.text, getattr(uses.get(r.id), "inp", None))))
    return core.Result("ok", would, saved, {
        "tools": {k: v for k, v in rates.items()}, "skipped_tool_disabled": skipped_off,
        "sums": {"results_would_manifest": would, "tools_disabled": sum(1 for v in rates.values() if v["disabled"])},
        "range_tool": "none_exists: the model has no way to ask for a range"})


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Any = None, model: Any = None) -> tuple:
    return core.run_shadow(LAYER, analyze, body, provider=provider, headers=headers, session=session,
                           sink=sink, env=env, model=model)
