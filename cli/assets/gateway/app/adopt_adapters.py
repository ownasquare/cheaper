"""adopt_adapters: `pre_forward` adapters for older layer libraries that have a sound request-body API but no
`pre_forward` of their own (docs/infra-savings/2026-12-21-adoption-table.md).

Each adapter has the standard stage shape `pre_forward(body, *, provider, headers, session, sink, env, model)
-> (body, ctx)` and nothing else. They add no behaviour: they read the layer's own mode (`layer_kit.layer_mode`,
so the env, the kill-all switch and `x-cheaper-layers-off` apply), call the module's own entry point and return
its result. `ctx` is the module's `on_complete(usage)` callback when it returns one (the generic stage calls it
after the response), else None. Nothing is imported until a layer runs, so a module that will not import is one
`more.error` count and never a gateway failure. Never raises past the generic `call_layer`, which contains it.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, Mapping, Optional

import layer_kit as lk


def _mode(layer: str, headers: Any, env: Optional[Mapping[str, str]]) -> str:
    return lk.layer_mode(layer, headers, env)


def _error_template(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                    sink: Any = None, env: Optional[Mapping[str, str]] = None) -> tuple:
    import error_template
    new, _ev = error_template.apply(body, headers=headers, env=env, session=session, sink=sink)
    return new, None


def _path_norm(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
               sink: Any = None, env: Optional[Mapping[str, str]] = None) -> tuple:
    mode = _mode("path_norm", headers, env)
    if mode == "off":
        return body, None
    import path_norm
    new, _ev = path_norm.apply(body, mode, session=session, sink=sink)
    return new, None


def _array_trunc(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                 sink: Any = None, env: Optional[Mapping[str, str]] = None) -> tuple:
    mode = _mode("array_trunc", headers, env)
    if mode == "off":
        return body, None
    import array_trunc
    new, _summary = array_trunc.rewrite_body(body, mode=mode, sink=sink, session=session, env=env,
                                             req_headers=headers)
    return new, None


def _except_extract(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                    sink: Any = None, env: Optional[Mapping[str, str]] = None) -> tuple:
    import except_extract
    _same, _scan = except_extract.scan_request(body, headers=headers, env=env, sink=sink, session=session)
    return body, None


def _sum_trigger(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                 sink: Any = None, env: Optional[Mapping[str, str]] = None) -> tuple:
    import sum_trigger
    sum_trigger.observe(body, session=session, headers=headers, env=env, sink=sink)
    return body, None


def _pattern(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
             sink: Any = None, env: Optional[Mapping[str, str]] = None, model: str = "") -> tuple:
    import pattern_cache
    done = pattern_cache.observe(body, session=session, family=provider, model=model, req_headers=headers, env=env)
    return body, done


def _model_switch(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                  sink: Any = None, env: Optional[Mapping[str, str]] = None, model: str = "") -> tuple:
    import model_switch
    done = model_switch.observe_request(body, headers=headers, session=session, model=model, family=provider,
                                        sink=sink, env=env)
    return body, done


def _effort_downgrade(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                      sink: Any = None, env: Optional[Mapping[str, str]] = None, model: str = "") -> tuple:
    import effort_downgrade
    effort_downgrade.observe_request(body, headers=headers, session=session, model=model, family=provider,
                                     sink=sink, env=env)       # the advice is for a consumer that does not exist
    return body, None


def _depth_limit(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                 sink: Any = None, env: Optional[Mapping[str, str]] = None, model: str = "") -> tuple:
    import depth_limit
    _b, _h, done = depth_limit.apply_depth(body, None, req_headers=headers, session=session, model=model,
                                           family=provider, env=env, sink=sink)
    return body, done


STAGES = {name: SimpleNamespace(pre_forward=fn) for name, fn in (
    ("error_template", _error_template), ("path_norm", _path_norm), ("array_trunc", _array_trunc),
    ("except_extract", _except_extract), ("sum_trigger", _sum_trigger), ("pattern", _pattern),
    ("model_switch", _model_switch), ("effort_downgrade", _effort_downgrade), ("depth_limit", _depth_limit))}
