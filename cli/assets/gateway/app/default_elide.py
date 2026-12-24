"""Layer `default_elide` (ljust 5, phase two): tool arguments that always equal their default. SHADOW ONLY.

Spec: tool arguments that matched their default on all recent calls of that tool, per session, are omitted;
never required arguments or arguments the user asked for. WHAT THE WIRE ALLOWS: a `tool_use` input is the
model's own output, already in the history; editing it would change a prefix the provider matches byte for
byte. So this layer only records which arguments WOULD be omitted and the tokens they cost in the history.

DECISION LIBRARY (pure; the history is the body, so no stored state)
  defaults(tools)         {tool: {arg: default}} from `input_schema.properties[*].default`, minus every name in
                          `required`; a tool with no schema contributes nothing
  elidable(recs, tools)   {(tool, arg): occurrences} for an argument that equals its default on EVERY one of the
                          tool's last WINDOW resolved calls, with at least MIN_CALLS calls in the window
Never counted: a call in a protected block (cache_control, error result, unresolved, orphan). The spec's "unless
the user asked for it" cannot be checked: a user directive is never read, so that case is the reason this layer
stays shadow-only.
"""

from __future__ import annotations

from typing import Any

import tool_layer_core as core

LAYER = "default_elide"
WINDOW = 5               # PLACEHOLDER: "recent calls"; CHEAPER_DEFAULT_ELIDE_WINDOW
MIN_CALLS = 3            # PLACEHOLDER: calls needed before "all of them" means anything


def defaults(tools: Any) -> dict:
    out: dict = {}
    for t in tools if isinstance(tools, list) else ():
        if not isinstance(t, dict) or not isinstance(t.get("name"), str):
            continue
        sch = t.get("input_schema") if isinstance(t.get("input_schema"), dict) else {}
        props = sch.get("properties") if isinstance(sch.get("properties"), dict) else {}
        req = set(sch.get("required") or []) if isinstance(sch.get("required"), list) else set()
        d = {k: v["default"] for k, v in props.items() if isinstance(v, dict) and "default" in v and k not in req}
        if d:
            out[t["name"]] = d
    return out


def elidable(recs: list, tools: Any, window: int = WINDOW, min_calls: int = MIN_CALLS) -> dict:
    dflt = defaults(tools)
    by_tool: dict = {}
    for r in recs:
        if r.kind == "tool_use" and not r.protected and r.name in dflt and isinstance(r.inp, dict):
            by_tool.setdefault(r.name, []).append(r)
    out: dict = {}
    for name, calls in by_tool.items():
        recent = calls[-window:]
        if len(recent) < min_calls:
            continue
        for arg, dv in dflt[name].items():
            if all(arg in c.inp and c.inp[arg] == dv for c in recent):
                out[(name, arg)] = len(calls)       # every call of the tool in the history carries it
    return out


def analyze(body: dict, recs: list, *, env: Any = None, **_: Any) -> core.Result:
    w = core.param(env, LAYER, "window", WINDOW, 1, 50)
    mc = core.param(env, LAYER, "min_calls", MIN_CALLS, 1, 50)
    el = elidable(recs, body.get("tools"), w, mc)
    chars = 0
    for (name, arg), _n in el.items():
        for r in recs:
            if r.kind == "tool_use" and r.name == name and isinstance(r.inp, dict) and arg in r.inp:
                chars += len(arg) + len(core.canon(r.inp[arg]) or "") + 4
    est = core.est_tokens(chars)
    return core.Result("ok", len(el), est, {
        "args_elidable": len(el), "tools_with_defaults": len(defaults(body.get("tools"))),
        "sums": {"args_elidable": len(el)}, "user_asked_check": "not_possible_directive_never_read"})


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Any = None, model: Any = None) -> tuple:
    return core.run_shadow(LAYER, analyze, body, provider=provider, headers=headers, session=session,
                           sink=sink, env=env, model=model)
