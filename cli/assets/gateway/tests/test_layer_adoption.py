"""Adoption of the older layer libraries into the generic catalog stage (docs/infra-savings/2026-12-21-adoption-table.md).

Covers: every adopted id imports, is registered and wired; `call_layer` drops keywords a module does not take,
normalises a bad return and contains a fault; the one-pass active-name computation equals the old per-name loop;
with everything off `apply_more` hands back the caller's own body and `_noop`; an adopted layer in `off` and in
`shadow` never changes the body.
"""

import features as F
import layer_catalog as lc
import layer_kit as lk
import more_layers as ml

ENV = lambda n, v="shadow": {lk.ENV_PREFIX + n.upper(): v}      # noqa: E731
CODE = "```python\ndef f():\n    x: int = 5\n    y = 60 * 60 * 24\n    return x + y\n```"
BODY = {"model": "claude-sonnet-5-5", "max_tokens": 64, "messages": [{"role": "user", "content": CODE}]}


def test_every_adopted_id_loads_is_registered_and_wired():
    assert len(lc.ADOPTED) == len(set(lc.ADOPTED)) and set(lc.ADOPTED).isdisjoint(lc.NAMES)
    for n in lc.ADOPTED:
        mod = lc.load(n)
        assert mod is not None and callable(getattr(mod, "pre_forward", None)), n
        assert n in lk.LAYERS, n
        assert F.BY_ID[n].wired is True and F.BY_ID[n].env == lk.ENV_PREFIX + n.upper(), n
    assert set(lc.BOOKED_NAMES) <= set(lc.ADOPTED) and set(lc.BOOKED_NAMES) <= set(ml.ESTIMATED_LAYERS)
    ids = [f.id for f in F.FEATURES]
    assert len(ids) == len(set(ids))


def test_call_layer_passes_only_accepted_keywords_and_normalises():
    seen = {}

    class Mod:
        @staticmethod
        def pre_forward(body, *, session="", env=None):
            seen.update(session=session, env=env)
            return body, "ctx"

    body = {"a": 1}
    out = lc.call_layer(Mod, body, session="s", env={"k": "v"}, headers=1, sink=2, model="m", record_event=3)
    assert out == (body, "ctx") and seen == {"session": "s", "env": {"k": "v"}}

    class VarKw:
        @staticmethod
        def pre_forward(body, **kw):
            seen["kw"] = sorted(kw)
            return body, None

    lc.call_layer(VarKw, body, session="s", env={}, headers=1, sink=2, model="m", record_event=3, provider="p")
    assert seen["kw"] == ["env", "headers", "session", "sink"]       # a bare **kw gets only the four safe ones


def test_call_layer_bad_shape_and_faults_leave_the_body_and_never_raise():
    counts = []

    class NotTuple:
        pre_forward = staticmethod(lambda body: "oops")

    class WrongBody:
        pre_forward = staticmethod(lambda body: (None, None))

    class Boom:
        @staticmethod
        def pre_forward(body):
            raise RuntimeError("x")

    body = {"a": 1}
    for mod in (NotTuple, WrongBody, Boom, object()):
        assert lc.call_layer(mod, body, count=counts.append) == (body, None)
    assert counts.count("more.layer_shape_error") == 3 and counts.count("more.error") == 1


def _old_loop(req_headers, env):
    """The per-name loop the stage used before the one-pass computation, over the same names."""
    out = {}
    for n in lc.RUN_NAMES:
        m = lk.layer_mode(n, req_headers, env)
        if m != "off":
            out[n] = m
    return out


CASES = [
    ({}, None),
    (ENV("type_strip"), None),
    (ENV("type_strip", "on"), None),
    (ENV("type_strip", " ON "), None),
    (ENV("type_strip", "yes"), None),                      # a typo is off
    ({**ENV("const_fold", "on"), **ENV("type_strip"), **ENV("branch_prune"), **ENV("rewrite", "on")}, None),
    ({**ENV("type_strip"), lk.ENV_DISABLE_ALL: "1"}, None),
    ({**ENV("type_strip"), lk.ENV_DISABLE_ALL: "0"}, None),
    (ENV("type_strip"), {"x-cheaper-layers-off": "all"}),
    (ENV("type_strip"), {"X-Cheaper-Layers-Off": "type_strip"}),
    ({**ENV("type_strip"), **ENV("set_norm", "on")}, {"x-cheaper-layers-off": "Set_Norm, other"}),
    ({"cheaper_layer_type_strip": "on", "CHEAPER_LAYER_NOPE": "on", "PATH": "/bin"}, None),   # wrong case, unknown
    ({**ENV("max_tokens_adapt", "on"), **ENV("tool_result_reuse")}, {"x-cheaper-layers-off": "1"}),
]


def test_active_names_equal_the_old_per_name_loop():
    for env, hdrs in CASES:
        assert ml._code_modes(hdrs, env) == _old_loop(hdrs, env), (env, hdrs)
        assert list(ml._code_modes(hdrs, env)) == list(_old_loop(hdrs, env))        # same run order
    assert ml._code_modes(None, {**ENV("type_strip"), **ENV("rewrite")}) == {"rewrite": "shadow", "type_strip": "shadow", "tool_diet": "shadow"} \
        or list(ml._code_modes(None, {**ENV("type_strip"), **ENV("rewrite")})) == ["type_strip", "rewrite", "tool_diet"]


def test_the_active_name_pass_is_cheap_with_everything_off():
    import timeit
    per_call_ms = min(timeit.repeat(lambda: ml._code_modes({}, {"PATH": "/bin", "HOME": "/h"}),
                                    number=200, repeat=3)) / 200 * 1000
    assert per_call_ms < 5, per_call_ms        # the doc quotes the measured figure; this only guards a regression


def _apply(env, hdrs=None, body=None):
    rows = []
    out, h, done = ml.apply_more(BODY if body is None else body, {"x-api-key": "t"}, req_headers=hdrs or {},
                                 session="s", model="claude-sonnet-5-5",
                                 record_event=lambda layer, **kw: rows.append((layer, kw)), env=env)
    return out, h, done, rows


def test_with_everything_off_apply_more_returns_the_callers_own_body_and_noop():
    out, h, done, rows = _apply({"PATH": "/bin"})
    assert out is BODY and done is ml._noop and rows == []
    out, h, done, rows = _apply({**ENV("type_strip", "on"), lk.ENV_DISABLE_ALL: "1"})
    assert out is BODY and done is ml._noop


def test_an_adopted_layer_in_shadow_and_a_catalog_layer_on_through_apply_more():
    seen = lambda: sum(v for k, v in ml.COUNTERS.snapshot().items() if k.startswith("type_strip."))   # noqa: E731
    before = seen()
    out, h, done, rows = _apply(ENV("type_strip"))
    assert out is BODY and seen() == before + 1          # the adopted layer ran (its own decision is counted)
    out2, h2, done2, rows2 = _apply({**ENV("type_strip"), **ENV("const_fold", "on")})
    assert out2 is not BODY and BODY["messages"][0]["content"] == CODE            # the caller's body is never mutated
    done2({"status": 200, "usage_source": "body", "request_id": "r", "input_tokens": 1, "output_tokens": 1})
    assert all(layer != "type_strip" for layer, _ in rows2)                        # shadow books nothing


def _rich_body():
    big = "line of output that repeats\n" * 12 + "\n".join(f"row {i} some text here" for i in range(60))
    py = CODE + "\n" + "\n".join(f"v{i} = {{1, 1, 2}}" for i in range(4))
    return {"model": "claude-sonnet-5-5", "max_tokens": 128, "messages": [
        {"role": "user", "content": [{"type": "text", "text": py}]},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "/a.py"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": big}]},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t2", "name": "Read", "input": {"file_path": "/a.py"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t2", "content": big}]},
        {"role": "user", "content": [{"type": "text", "text": "Explain the file above in detail please."}]}]}


def _run(name, mode, body):
    counts, events = [], lk.MemorySink()
    env = ENV(name, mode) if mode != "off" else {}
    out, ctx = lc.call_layer(lc.load(name), body, count=counts.append, provider="anthropic", headers={},
                             session="adopt-" + name, sink=events, env=env, model="claude-sonnet-5-5",
                             record_event=lambda *a, **k: None)
    lc.call_post(lc.load(name), ctx, {"input_tokens": 10, "output_tokens": 5, "status": 200}, count=counts.append,
                 sink=events, record_event=lambda *a, **k: None, model="claude-sonnet-5-5", request_id="r")
    return out, ctx, counts, events


def test_each_adopted_layer_off_leaves_the_body_alone_and_runs_nothing():
    for n in lc.ADOPTED:
        body = _rich_body()
        out, ctx, counts, events = _run(n, "off", body)
        assert out is body and counts == [] and events.events == [], n
        assert ctx is None or callable(ctx), n          # an adapter may hand back a no-op `on_complete`


def test_each_adopted_layer_in_shadow_returns_the_same_body_object_without_a_fault():
    for n in lc.ADOPTED:
        body = _rich_body()
        snapshot = repr(body)
        out, ctx, counts, events = _run(n, "shadow", body)
        assert out is body and repr(body) == snapshot, n
        assert counts == [], (n, counts)                  # no more.error, no more.layer_shape_error, no record_error


def test_each_adopted_layer_in_on_runs_without_a_fault_and_never_mutates_the_callers_body():
    for n in lc.ADOPTED:
        body = _rich_body()
        snapshot = repr(body)
        out, ctx, counts, events = _run(n, "on", body)
        assert repr(body) == snapshot and counts == [], (n, counts)


def test_the_shadow_runs_above_are_not_vacuous():
    """A layer whose mode is misread would pass the tests above by doing nothing; most must record a decision."""
    ran = [n for n in lc.ADOPTED if _run(n, "shadow", _rich_body())[3].events or _run(n, "shadow", _rich_body())[1] is not None]
    assert len(lc.ADOPTED) >= 30 and len(ran) >= len(lc.ADOPTED) - 5, sorted(set(lc.ADOPTED) - set(ran))


def _sink_with(rows):
    return ml._Sink(lambda layer, **kw: rows.append((layer, kw)), "claude-sonnet-5-5", "s")


def _apply_event(layer, est=40, basis="chars_over_3_5"):
    return lk.LayerEvent(layer, "on", "apply", True, est_tokens_avoided=est, est_basis=basis,
                         detail={"edits": 2, "chars_removed": 140})


def test_a_booked_adopted_layer_books_like_a_catalog_code_layer_and_only_after_the_call():
    rows = []
    sink = _sink_with(rows)
    for n in lc.BOOKED_NAMES:
        sink.record(_apply_event(n))
    assert rows == []                                      # nothing before the call succeeded
    sink.request_id = "r1"
    sink.flush_code()
    assert sorted(l for l, _ in rows) == sorted(lc.BOOKED_NAMES)
    assert all(kw["tokens_avoided"] == 40 and kw["basis"] == "chars_over_3_5" and kw["token_class"] == "in_tok" for _, kw in rows)


def test_planners_observers_and_self_booking_layers_are_counted_not_booked():
    rows = []
    sink = _sink_with(rows)
    for n in set(lc.ADOPTED) - set(lc.BOOKED_NAMES):
        sink.record(_apply_event(n))
    sink.record(_apply_event("type_strip", basis=None))                      # a booked layer with no basis books nothing
    sink.record(lk.LayerEvent("type_strip", "shadow", "shadow", False, est_tokens_avoided=9, est_basis="b"))
    sink.request_id = "r2"
    sink.flush_code()
    assert rows == []
    assert ml.COUNTERS.snapshot().get("ast_diff.apply", 0) >= 1
