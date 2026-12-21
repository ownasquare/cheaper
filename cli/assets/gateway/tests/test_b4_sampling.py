"""Batch 4 SAMPLING family: 22 plan layers (docs/infra-savings/2026-12-21-sampling-b4-family.md).

Per the owner: low remaining budget or a very long session adjusts, a high or moderate one does not,
floors and caps hold, shadow/on/off go through pre_forward, and nothing is written without the gate.
"""

import importlib
import json
import os

import pytest

import layer_catalog as lc
import layer_kit as lk
import sampling_plan as sp

H = {"anthropic-version": "2023-06-01"}
POEM = "Write a short poem about autumn."
SECRET = "SENTINEL-PROMPT-TEXT-12345"
ASST = {"role": "assistant", "content": "ok " + SECRET}
# id, param, kind, test baseline (env) or None, expected value, bound, step, one half-step inside the bound
TABLE = (
    ('length_presence', 'presence_penalty', 'length', 0.5, 0.38, 0.0, -0.02, 0.01),
    ('length_topk', 'top_k', 'length', None, 16, 8, -4, 10.0),
    ('length_minp', 'min_p', 'length', None, 0.005, 0.005, -0.01, 0.01),
    ('length_typicalp', 'typical_p', 'length', None, 0.88, 0.4, -0.02, 0.41),
    ('length_eta', 'eta_cutoff', 'length', 0.1, 0.04, 0.005, -0.01, 0.01),
    ('length_mirostat', 'mirostat_tau', 'length', None, 4.4, 0.5, -0.1, 0.55),
    ('length_topa', 'top_a', 'length', 0.3, 0.18, 0.0, -0.02, 0.01),
    ('length_mirostat_eta', 'mirostat_eta', 'length', None, 0.005, 0.005, -0.02, 0.015),
    ('repetition_freq', 'frequency_penalty', 'rate', None, 0.05, 2.0, 0.05, 1.975),
    ('remaining_ctx_presence', 'presence_penalty', 'ctx', None, 0.05, 2.0, 0.05, 1.975),
    ('remaining_ctx_frequency', 'frequency_penalty', 'ctx', None, 0.05, 2.0, 0.05, 1.975),
    ('remaining_ctx_topp', 'top_p', 'ctx', None, 0.95, 0.5, -0.05, 0.525),
    ('remaining_ctx_repetition', 'repetition_penalty', 'ctx', None, 1.1, 2.0, 0.1, 1.95),
    ('remaining_ctx_topk', 'top_k', 'ctx', None, 30, 1, -10, 6.0),
    ('remaining_out_presence', 'presence_penalty', 'out', None, 0.1, 1.0, 0.1, 0.95),
    ('remaining_out_frequency', 'frequency_penalty', 'out', None, 0.1, 2.0, 0.1, 1.95),
    ('remaining_out_topp', 'top_p', 'out', None, 0.95, 0.5, -0.05, 0.525),
    ('remaining_out_topk', 'top_k', 'out', None, 30, 1, -10, 6.0),
    ('remaining_out_mirostat', 'mirostat_tau', 'out', None, 4.9, 2.0, -0.1, 2.05),
    ('remaining_out_typicalp', 'typical_p', 'out', None, 0.95, 0.9, -0.05, 0.925),
    ('remaining_out_minp', 'min_p', 'out', None, 0.05, 0.05, -0.05, 0.075),
    ('remaining_out_topa', 'top_a', 'out', 0.3, 0.25, 0.1, -0.05, 0.125),
)
IDS = [t[0] for t in TABLE]
ROW = {t[0]: t for t in TABLE}


def mod(lid):
    return importlib.import_module(lid)


def turns_body(n, text=POEM, **kw):
    msgs = []
    for i in range(n - 1):
        msgs += [{"role": "user", "content": "turn %d" % i}, ASST]
    msgs.append({"role": "user", "content": text})
    b = {"model": "claude-haiku-4-5", "max_tokens": 512, "messages": msgs}
    b.update(kw)
    return b


def qual_case(lid):
    """(body, cfg, history provider) that qualifies the layer."""
    _, _, kind, base, _, _, _, _ = ROW[lid]
    cfg = {} if base is None else {"BASELINE": base}
    if kind == "length":
        return turns_body(26), cfg, None
    if kind == "rate":
        return turns_body(1), cfg, lambda k, c: {"rate": 0.4, "n": 500}
    if kind == "ctx":
        return turns_body(1, "x" * 3600), dict(cfg, WINDOW=1000), None
    return turns_body(4, max_tokens=512), cfg, None          # out: 3 assistant turns eat the budget


def calm_case(lid):
    """(body, history provider, expected skip reason): the guarded case that must NOT adjust."""
    kind = ROW[lid][2]
    if kind == "length":
        return turns_body(20), None, "below_threshold"
    if kind == "rate":
        return turns_body(1), (lambda k, c: {"rate": 0.1, "n": 500}), "below_rate"
    return turns_body(1), None, "budget_ok"


def env(lid, mode="shadow", **cfg):
    e = {"CHEAPER_LAYER_" + lid.upper(): mode}
    e.update({"CHEAPER_%s_%s" % (lid.upper(), k): str(v) for k, v in cfg.items()})
    return e


def run(lid, b, mode="shadow", headers=H, hp=None, cfg=None, **kw):
    sink = lk.MemorySink()
    out, ctx = mod(lid).pre_forward(b, env=env(lid, mode, **(cfg or {})), headers=headers, sink=sink,
                                    history_provider=hp, **kw)
    return out, ctx, sink


@pytest.mark.parametrize("lid", IDS)
def test_low_remaining_or_long_session_adjusts(lid):
    b, cfg, hp = qual_case(lid)
    p = mod(lid).plan(b, env(lid, **cfg), history_provider=hp)
    assert p.apply and p.reason == "ok" and p.param == ROW[lid][1], p
    assert p.would_set == pytest.approx(ROW[lid][4])


@pytest.mark.parametrize("lid", IDS)
def test_high_remaining_or_moderate_session_does_not(lid):
    b, hp, why = calm_case(lid)
    cfg = qual_case(lid)[1]
    cfg = {k: v for k, v in cfg.items() if k == "BASELINE"}
    p = mod(lid).plan(b, env(lid, **cfg), history_provider=hp)
    assert not p.apply and p.would_set is None and p.reason == why, p


@pytest.mark.parametrize("lid", IDS)
def test_floor_or_cap_holds(lid):
    _, _, _, _, _, bound, step, near = ROW[lid]
    b, cfg, hp = qual_case(lid)
    inside = dict(cfg, BASELINE=near)
    assert mod(lid).plan(b, env(lid, **inside), history_provider=hp).would_set == pytest.approx(bound)
    at = dict(cfg, BASELINE=bound)
    p = mod(lid).plan(b, env(lid, **at), history_provider=hp)
    assert not p.apply and p.reason == "at_bound" and p.would_set is None


@pytest.mark.parametrize("lid", IDS)
def test_explicit_client_value_wins(lid):
    b, cfg, hp = qual_case(lid)
    param = ROW[lid][1]
    mine = dict(b, **{param: 0.5})
    out, ctx, sink = run(lid, mine, mode="on", hp=hp, allow_write=True, cfg=cfg)
    assert out is mine and out[param] == 0.5
    assert sink.events[0].action == "skip:client_value"


@pytest.mark.parametrize("lid", IDS)
def test_off_by_default_and_kill_switches(lid):
    b, cfg, hp = qual_case(lid)
    assert mod(lid).mode_for(None, {}) == "off"
    out, ctx = mod(lid).pre_forward(b, env={}, headers=H)
    assert out is b and ctx is None
    out, ctx, _ = run(lid, b, mode="off", hp=hp, cfg=cfg)
    assert out is b and ctx is None
    out, ctx, _ = run(lid, b, hp=hp, cfg=cfg, headers=dict(H, **{"x-cheaper-layers-off": lid}))
    assert out is b and ctx is None
    e = dict(env(lid, "on"), CHEAPER_LAYERS_DISABLE="1")
    assert mod(lid).mode_for(None, e) == "off"


@pytest.mark.parametrize("lid", IDS)
def test_shadow_records_and_never_writes(lid):
    b, cfg, hp = qual_case(lid)
    snap = json.dumps(b, sort_keys=True)
    out, ctx, sink = run(lid, b, mode="shadow", hp=hp, cfg=cfg, allow_write=True)
    assert out is b and json.dumps(b, sort_keys=True) == snap
    ev = sink.events[0]
    assert ev.action == "shadow" and not ev.applied
    assert ev.detail["would_set"] == pytest.approx(ROW[lid][4]) and ev.detail["param"] == ROW[lid][1]


@pytest.mark.parametrize("lid", IDS)
def test_on_without_the_write_gate_writes_nothing(lid):
    b, cfg, hp = qual_case(lid)
    out, ctx, sink = run(lid, b, mode="on", hp=hp, cfg=cfg)
    assert out is b and ROW[lid][1] not in out
    assert sink.events[0].reason == "write_disabled" and not ctx.applied
    assert mod(lid).retry_body(ctx) is b


@pytest.mark.parametrize("lid", IDS)
def test_on_with_the_gate_writes_only_what_the_api_accepts(lid):
    b, cfg, hp = qual_case(lid)
    param = ROW[lid][1]
    out, ctx, sink = run(lid, b, mode="on", hp=hp, cfg=cfg, allow_write=True)
    ok, why = sp.legal_write(param, b, H)
    if ok:
        assert out[param] == pytest.approx(ROW[lid][4]) and out is not b and ctx.applied
        assert param not in b                           # the caller's body is never mutated
    else:
        assert out is b and not ctx.applied and sink.events[0].reason == why
    if param not in sp.WRITABLE:
        assert why == "no_api_field" and out is b       # no Messages API field: record only


def test_non_anthropic_provider_is_left_alone():
    b, cfg, hp = qual_case("length_topk")
    out, ctx, sink = run("length_topk", b, hp=hp, cfg=cfg, provider="openai")
    assert out is b and sink.events[0].reason == "provider"


def test_budget_estimate_reads_lengths_and_roles_only():
    secret_blocks = [{"type": "tool_result", "tool_use_id": "t", "content": SECRET * 50}]
    b = turns_body(4)
    b["messages"][1] = {"role": "assistant", "content": SECRET}
    b["messages"][2] = {"role": "user", "content": secret_blocks}
    f = sp.facts_of(b)
    assert f.assistant_turns == 3 and f.max_tokens == 512 and f.ctx_tokens > 50
    out, ctx, sink = run("remaining_out_topp", b, cfg={})
    assert SECRET not in json.dumps([e.detail for e in sink.events], default=str)
    assert sp.size_facts("not a body") == (0, 0, 0)


def test_missing_max_tokens_skips_the_output_budget_rules():
    b = turns_body(4)
    del b["max_tokens"]
    p = mod("remaining_out_topp").plan(b, env("remaining_out_topp"))
    assert not p.apply and p.reason == "no_max_tokens"


def test_existing_layers_keep_their_behaviour():
    p = mod("topk_anneal").plan(turns_body(9), env("topk_anneal"))
    assert p.would_set == 25 and p.reason == "ok"
    p = mod("length_topp").plan(turns_body(26), env("length_topp"))
    assert p.would_set == 0.98                       # ONE step: the old `length` rule is untouched
    p = mod("rep_adapt").plan(turns_body(1), env("rep_adapt"), history_provider=lambda k, c: {"rate": 0.4, "n": 500})
    assert p.would_set == 1.2


def test_every_layer_is_registered_through_the_catalog():
    for lid in IDS:
        row = lc.BY_ID[lid]
        assert row["kind"] == "plan" and row["group"] == "Sampling" and row["id"] == lid
        assert lid in lk.LAYERS
        doc = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", row["doc"])
        assert os.path.exists(doc), row["doc"]
    assert len(IDS) == 22 and len(set(IDS)) == 22
