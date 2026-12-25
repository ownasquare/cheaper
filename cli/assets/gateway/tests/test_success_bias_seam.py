"""The success_bias seam in the decide path: `router.decide(..., bias_tier=)`, `success_bias.seam`, the
`arm` column of the learning store, and the /v1/messages handler, all against the REAL `decide`.

Every expected tier here was derived by hand from `router._content_tier` and the guard in `decide`:

  MODERATE  "Summarize these meeting notes ..."  three moderate signals (summar, analyz, action items),
            no hard signal -> content tier sonnet; task class `summarize` (not critical, not default).
  HARD      "Explain whether this login endpoint is vulnerable to SQL injection" -> two unambiguous
            risk terms -> auto-escalate opus; task class `explain`.
  CODEGEN   "Refactor this module and add unit tests for the endpoint." -> sonnet; class `code_gen`.
  NOCLASS   "Optimize the algorithm latency and benchmark the integration" -> sonnet; class `default`.
  SIMPLE    "Rephrase this sentence to sound more formal." -> no signal -> haiku.

So with the default config the bias can only ever move MODERATE-like requests from sonnet to haiku.
Each guard has a test that goes red when the guard line is removed (the negative controls are recorded
in docs/infra-savings/2026-12-20-success-bias.md).
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

import layer_kit as lk  # noqa: E402
import learning_store as L  # noqa: E402
import success_bias as sb  # noqa: E402
from router import RouterConfig, decide  # noqa: E402

MODERATE = "Summarize these meeting notes and analyze the action items for the team"
HARD = "Explain whether this login endpoint is vulnerable to SQL injection"
CODEGEN = "Refactor this module and add unit tests for the endpoint."
NOCLASS = "Optimize the algorithm latency and benchmark the integration"
SIMPLE = "Rephrase this sentence to sound more formal."
OPUS_REQ = "claude-opus-4-6"


def body(text, model=OPUS_REQ):
    return {"model": model, "messages": [{"role": "user", "content": text}]}


@pytest.fixture()
def cfg():
    return RouterConfig()


# ------------------------------------------------------------------ decide(bias_tier=): the guard

def test_bias_moves_a_moderate_request_exactly_one_step_down(cfg):
    base = decide(body(MODERATE), cfg)
    biased = decide(body(MODERATE), cfg, bias_tier="haiku")
    assert (base.tier, base.model) == ("sonnet", cfg.models["sonnet"])
    assert (biased.tier, biased.model) == ("haiku", cfg.models["haiku"])
    assert biased.reason == base.reason + "; success_bias advice: one step down to 'haiku'"
    assert biased.effort == base.effort == "medium"       # effort follows the work, not the bias
    assert biased.rung == "haiku" and biased.vendor == base.vendor


def test_bias_is_keyword_only(cfg):
    with pytest.raises(TypeError):
        decide(body(MODERATE), cfg, None, None, None, "haiku")    # a sixth positional is refused


def test_bias_never_overrides_an_auto_escalate_classification(cfg):
    base = decide(body(HARD), cfg)
    assert base.tier == "opus" and "auto-escalate" in base.reason
    for b in ("sonnet", "haiku"):
        assert decide(body(HARD), cfg, bias_tier=b) == base


def test_bias_never_overrides_a_triage_verdict(cfg):
    base = decide(body(MODERATE), cfg, triage_tier="sonnet")
    assert base.tier == "sonnet" and base.reason.startswith("cheap-model triage verdict")
    assert decide(body(MODERATE), cfg, triage_tier="sonnet", bias_tier="haiku") == base


def test_bias_never_raises_a_tier(cfg):
    base = decide(body(SIMPLE), cfg)
    assert base.tier == "haiku"
    assert decide(body(SIMPLE), cfg, bias_tier="sonnet") == base
    assert decide(body(SIMPLE), cfg, bias_tier="opus") == base


def test_bias_to_the_same_tier_is_a_no_op(cfg):
    assert decide(body(MODERATE), cfg, bias_tier="sonnet") == decide(body(MODERATE), cfg)


def test_the_min_tier_floor_still_wins(cfg):
    floored = RouterConfig(min_tier="sonnet")
    base = decide(body(MODERATE), floored)
    biased = decide(body(MODERATE), floored, bias_tier="haiku")
    assert base.tier == "sonnet"
    assert biased.tier == "sonnet" and biased.model == floored.models["sonnet"]
    assert "raised to min_tier 'sonnet'" in biased.reason


def test_the_vendor_guard_still_wins(cfg):
    d = decide(body(MODERATE, model="gpt-5.4"), cfg, bias_tier="haiku")
    assert d.tier is None and d.model == "gpt-5.4" and "cross-vendor" in d.reason


def test_the_requested_model_cap_still_applies_after_the_bias(cfg):
    # A caller naming haiku is capped to haiku with or without advice; the bias adds no step below it.
    base = decide(body(MODERATE, model="claude-haiku-4-5"), cfg)
    biased = decide(body(MODERATE, model="claude-haiku-4-5"), cfg, bias_tier="haiku")
    assert base.tier == biased.tier == "haiku"


# ------------------------------------------------------- off is a no-op: parametrised over inputs

_TEXTS = (
    MODERATE, HARD, CODEGEN, NOCLASS, SIMPLE,
    "What's 2+2?",
    "Refactor this module and add unit tests for the endpoint.",
    "Diagnose this deadlock between two locks and prove the fix is correct.",
    "Is this endpoint vulnerable to SQL injection?",
    "Prove that this lock-free queue is free of the ABA problem.",
    "summarize this. " + "x " * 3000,
    "Diagnose this deadlock and prove the fix.",
    "First, paginate the endpoint and then write tests for it",
)
_MODELS = (OPUS_REQ, "claude-sonnet-4-5", "claude-haiku-4-5", "gpt-5.4", "claude-tiny-9", "")
_CFGS = (RouterConfig(), RouterConfig(min_tier="sonnet"), RouterConfig(allow_upgrade_above_requested=True))


@pytest.mark.parametrize("text", _TEXTS)
@pytest.mark.parametrize("model", _MODELS)
@pytest.mark.parametrize("ci", range(len(_CFGS)))
@pytest.mark.parametrize("triage", (None, "haiku", "sonnet", "opus"))
def test_no_advice_is_byte_identical(text, model, ci, triage):
    c = _CFGS[ci]
    ref = decide(body(text, model), c, triage_tier=triage)
    for advice in (None, "", "HAIKU", "gpt-5", "sonnet "):
        assert decide(body(text, model), c, triage_tier=triage, bias_tier=advice) == ref


@pytest.mark.parametrize("text", _TEXTS)
@pytest.mark.parametrize("model", _MODELS)
def test_the_seam_off_calls_decide_once_with_the_handlers_own_arguments(text, model, cfg, tmp_path):
    calls = []

    def decide_fn(**kw):
        calls.append(kw)
        return decide(body(text, model), cfg, **kw)
    d, plan = sb.seam(body(text, model), decide_fn=decide_fn, models=cfg.models,
                      env={"CHEAPER_LEARNING_DB": str(tmp_path / "l.db")})
    assert calls == [{}]                 # one call, no bias keyword at all
    assert plan is None and d == decide(body(text, model), cfg)
    assert not (tmp_path / "l.db").exists()


# --------------------------------------------------------------- seam + real decide: who is eligible

def armed(tmp_path, **extra):
    return {"CHEAPER_LAYER_SUCCESS_BIAS": "on", "CHEAPER_SUCCESS_BIAS_TAU": "0.8",
            "ROUTER_LEARNING": "record", "CHEAPER_LEARNING_DB": str(tmp_path / "learning.db"), **extra}


def run(b, env, cfg, triage=None, unit=None, monkeypatch=None, headers=None):
    if unit is not None:
        monkeypatch.setattr(sb, "unit", lambda conv, cell: unit)
    return sb.seam(b, decide_fn=lambda **kw: decide(b, cfg, triage_tier=triage, **kw), headers=headers,
                   models=cfg.models, env=env, now=1_000_000.0)


def test_eligible_bias_arm_is_served_the_cheaper_tier_and_labelled(cfg, tmp_path, monkeypatch):
    d, plan = run(body(MODERATE), armed(tmp_path), cfg, unit=0.0, monkeypatch=monkeypatch)
    assert (d.tier, d.model) == ("haiku", cfg.models["haiku"])
    assert plan.applied and plan.kind == "bias" and plan.task_class == "summarize"
    assert plan.arm == f"bias:{cfg.models['haiku']}>{cfg.models['sonnet']}"
    assert plan.base_model == cfg.models["sonnet"] and plan.fraction == pytest.approx(0.05)


def test_eligible_control_arm_is_served_the_base_and_labelled(cfg, tmp_path, monkeypatch):
    d, plan = run(body(MODERATE), armed(tmp_path), cfg, unit=0.99, monkeypatch=monkeypatch)
    assert d == decide(body(MODERATE), cfg)
    assert not plan.applied and plan.kind == "ctrl" and plan.reason == "control_arm"
    assert plan.arm == f"ctrl:{cfg.models['haiku']}>{cfg.models['sonnet']}"


def test_the_explore_boundary_is_strict(cfg, tmp_path, monkeypatch):
    # kind = "bias" iff unit < fraction; at exactly the fraction it is control.
    _d, plan = run(body(MODERATE), armed(tmp_path), cfg, unit=0.05, monkeypatch=monkeypatch)
    assert plan.kind == "ctrl"


@pytest.mark.parametrize("label,text,model,triage,reason", [
    ("auto-escalate", HARD, OPUS_REQ, None, "decide_declined"),
    ("triage verdict", MODERATE, OPUS_REQ, "sonnet", "decide_declined"),
    ("critical class", CODEGEN, OPUS_REQ, None, "critical_class"),
    ("default class", NOCLASS, OPUS_REQ, None, "default_class"),
    ("passthrough", MODERATE, "gpt-5.4", None, "no_step_down"),
    ("already cheapest", SIMPLE, OPUS_REQ, None, "no_step_down"),
    ("capped by the caller", MODERATE, "claude-haiku-4-5", None, "no_step_down"),
])
def test_ineligible_requests_are_served_the_unbiased_decision(cfg, tmp_path, monkeypatch, label, text,
                                                              model, triage, reason):
    b = body(text, model)
    d, plan = run(b, armed(tmp_path), cfg, triage=triage, unit=0.0, monkeypatch=monkeypatch)
    assert d == decide(b, cfg, triage_tier=triage), label
    assert plan is not None and not plan.eligible and not plan.applied and plan.reason == reason, label
    assert plan.arm is None, label


def test_the_min_tier_floor_makes_decide_decline(tmp_path, monkeypatch):
    floored = RouterConfig(min_tier="sonnet")
    d, plan = run(body(MODERATE), armed(tmp_path), floored, unit=0.0, monkeypatch=monkeypatch)
    assert d.tier == "sonnet" and plan.reason == "decide_declined" and plan.arm is None


def test_shadow_never_biases_and_writes_no_label(cfg, tmp_path, monkeypatch):
    d, plan = run(body(MODERATE), armed(tmp_path, CHEAPER_LAYER_SUCCESS_BIAS="shadow"), cfg,
                  unit=0.0, monkeypatch=monkeypatch)
    assert d == decide(body(MODERATE), cfg)
    assert plan.eligible and plan.kind == "bias" and not plan.applied and plan.reason == "shadow"
    assert plan.arm is None


def test_on_without_a_tau_or_without_the_store_never_biases(cfg, tmp_path, monkeypatch):
    env = armed(tmp_path)
    del env["CHEAPER_SUCCESS_BIAS_TAU"]
    d, plan = run(body(MODERATE), env, cfg, unit=0.0, monkeypatch=monkeypatch)
    assert d.tier == "sonnet" and plan.reason == "proxy_not_validated" and plan.arm is None
    env = armed(tmp_path, ROUTER_LEARNING="off")
    d, plan = run(body(MODERATE), env, cfg, unit=0.0, monkeypatch=monkeypatch)
    assert d.tier == "sonnet" and plan.reason == "no_learning_store" and plan.arm is None


def test_the_kill_header_turns_it_off_per_request(cfg, tmp_path, monkeypatch):
    d, plan = run(body(MODERATE), armed(tmp_path), cfg, unit=0.0, monkeypatch=monkeypatch,
                  headers={"x-cheaper-layers-off": "success_bias"})
    assert d == decide(body(MODERATE), cfg) and plan is None


def test_the_same_conversation_always_lands_in_the_same_arm(cfg, tmp_path):
    env = armed(tmp_path)
    kinds = set()
    for _ in range(3):
        _d, plan = run(body(MODERATE), env, cfg)
        kinds.add(plan.kind)
    loop = {"model": OPUS_REQ, "messages": [
        {"role": "user", "content": MODERATE},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "x", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}]}
    _d, plan = run(loop, env, cfg)
    kinds.add(plan.kind)
    assert len(kinds) == 1


def test_a_fault_in_the_mode_read_serves_the_unbiased_decision_and_is_counted(cfg, tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("mode read broke")
    monkeypatch.setattr(lk, "layer_mode", boom)
    before = sb.COUNTERS["errors"]
    d, plan = run(body(MODERATE), armed(tmp_path), cfg)
    assert d == decide(body(MODERATE), cfg) and plan is None
    assert sb.COUNTERS["errors"] == before + 1


def test_a_fault_in_the_biased_decide_call_serves_the_unbiased_decision(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(sb, "unit", lambda conv, cell: 0.0)

    def decide_fn(**kw):
        if kw.get("bias_tier"):
            raise RuntimeError("probe broke")
        return decide(body(MODERATE), cfg, **kw)
    before = sb.COUNTERS["errors"]
    d, plan = sb.seam(body(MODERATE), decide_fn=decide_fn, models=cfg.models, env=armed(tmp_path))
    assert d == decide(body(MODERATE), cfg) and plan is None
    assert sb.COUNTERS["errors"] == before + 1


def test_a_fault_in_decide_itself_still_propagates(tmp_path):
    def decide_fn(**kw):
        raise ValueError("decide broke")
    with pytest.raises(ValueError, match="decide broke"):
        sb.seam(body(MODERATE), decide_fn=decide_fn, env=armed(tmp_path))


# ------------------------------------------------------------------- the learning store's arm column

_OLD_SCHEMA = """
CREATE TABLE turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT, conv TEXT NOT NULL, turn_idx INTEGER NOT NULL,
    family TEXT NOT NULL, model TEXT, tier TEXT, effort TEXT, task_class TEXT, n_msgs INTEGER,
    hops INTEGER DEFAULT 0, tool_errors INTEGER DEFAULT 0, text_len INTEGER, status INTEGER,
    sketch BLOB, sim_next REAL, ts REAL NOT NULL, ts_next REAL, UNIQUE (conv, turn_idx, family));
CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
INSERT INTO meta (k, v) VALUES ('salt', 'oldsalt');
INSERT INTO turns (conv, turn_idx, family, model, tier, ts) VALUES ('c0', 0, 'anthropic', 'S', 'sonnet', 1.0);
"""


def _old_db(path):
    con = sqlite3.connect(str(path))
    con.executescript(_OLD_SCHEMA)
    con.commit()
    con.close()


def _cols(path):
    con = sqlite3.connect(str(path))
    try:
        return [r[1] for r in con.execute("PRAGMA table_info(turns)")]
    finally:
        con.close()


def test_a_database_from_a_schema_without_arm_is_migrated_and_keeps_its_rows(tmp_path):
    p = tmp_path / "old.db"
    _old_db(p)
    assert "arm" not in _cols(p)
    st = L.LearningStore(str(p))
    assert "arm" in _cols(p) and st.salt == "oldsalt"
    rows = st.rows()
    assert len(rows) == 1 and rows[0]["conv"] == "c0" and rows[0]["arm"] is None
    f1 = L.turn_facts(body(MODERATE), salt=st.salt)
    f2 = L.turn_facts(body(SIMPLE), salt=st.salt)
    st.note_turn(f1, family="anthropic", model="H", tier="haiku", effort="", now=2.0, arm="bias:H>S")
    st.note_turn(f2, family="anthropic", model="S", tier="sonnet", effort="", now=3.0)
    arms = {r["conv"]: r["arm"] for r in st.rows()}
    assert arms == {"c0": None, f1.conv: "bias:H>S", f2.conv: None}
    # and success_bias can read the migrated file
    assert [r["arm"] for r in sb.load_rows(str(p), now=4.0)] == ["bias:H>S"]


def test_an_unlabelled_turn_on_an_unmigratable_old_file_still_records(tmp_path, monkeypatch):
    p = tmp_path / "old.db"
    _old_db(p)
    monkeypatch.setattr(L.LearningStore, "_migrate", staticmethod(lambda c: None))
    st = L.LearningStore(str(p))
    st.note_turn(L.turn_facts(body(SIMPLE), salt=st.salt), family="anthropic", model="S", tier="sonnet",
                 effort="", now=2.0)                       # arm=None: the statement that never names `arm`
    assert len(st.rows()) == 2


def test_learning_off_records_nothing_even_with_an_arm(tmp_path):
    db = tmp_path / "l.db"
    done = L.observe_request(body(MODERATE), family="anthropic", model="H", tier="haiku", arm="bias:H>S",
                             env={"CHEAPER_LEARNING_DB": str(db)})
    assert done is L._noop and not db.exists()


def test_observe_request_writes_the_arm_on_the_first_hop_only(tmp_path):
    env = {"ROUTER_LEARNING": "record", "CHEAPER_LEARNING_DB": str(tmp_path / "l.db")}
    L._stores.clear()
    L.observe_request(body(MODERATE), family="anthropic", model="H", tier="haiku", arm="bias:H>S", env=env)
    L.observe_request(body(MODERATE), family="anthropic", model="H", tier="haiku", arm="ctrl:H>S", env=env)
    rows = L.get_store(env).rows()
    assert len(rows) == 1 and rows[0]["arm"] == "bias:H>S"
    L._stores.clear()


# --------------------------------------------------------------------- the handler, end to end

@pytest.fixture()
def gw(monkeypatch, tmp_path):
    import app as app_module
    import features as F

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        try:
            captured["body"] = json.loads(request.content.decode())
        except Exception:
            captured["body"] = None
        return httpx.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "m",
            "content": [{"type": "text", "text": "ok"}],
            "usage": {"input_tokens": 5, "output_tokens": 2}})

    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    # This file posts one conversation again and again with the switches changed in between, to test the layer's own
    # seam. Which conversation may be edited is test_stage_deadline.py's and test_conversation_plan.py's subject.
    monkeypatch.setattr(app_module.conversation_plan, "begin", lambda *a: None)
    monkeypatch.setenv(F.STORE_ENV, str(tmp_path / "features.json"))
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)
    monkeypatch.setenv(L.ENV_DB, str(tmp_path / "learning.db"))
    for k in (L.ENV_MODE, "CHEAPER_LAYER_SUCCESS_BIAS", sb.ENV_TAU, lk.ENV_DISABLE_ALL):
        monkeypatch.delenv(k, raising=False)
    L._stores.clear()
    from fastapi.testclient import TestClient
    client = TestClient(app_module.app)
    client.upstream = captured
    yield client
    L._stores.clear()


def post(client, text=MODERATE, headers=None):
    h = {"x-api-key": "test", "anthropic-version": "2023-06-01", **(headers or {})}
    return client.post("/v1/messages", headers=h,
                       json={"model": OPUS_REQ, "max_tokens": 16, "messages": [{"role": "user", "content": text}]})


def arm_env(monkeypatch, mode="on"):
    monkeypatch.setenv("CHEAPER_LAYER_SUCCESS_BIAS", mode)
    monkeypatch.setenv(sb.ENV_TAU, "0.8")
    monkeypatch.setenv(L.ENV_MODE, "record")


def test_handler_default_off_serves_the_unbiased_tier_and_counts_nothing(gw):
    before = dict(sb.COUNTERS)
    r = post(gw)
    assert r.status_code == 200 and r.headers["x-router-tier"] == "sonnet"
    assert gw.upstream["body"]["model"] == r.headers["x-router-model"]
    assert "success_bias" not in r.headers["x-router-reason"]
    assert sb.COUNTERS["requests"] == before["requests"]


def test_handler_bias_arm_forwards_the_cheaper_model_and_labels_the_turn(gw, monkeypatch):
    sonnet_model = post(gw).headers["x-router-model"]
    arm_env(monkeypatch)
    monkeypatch.setattr(sb, "unit", lambda conv, cell: 0.0)
    r = post(gw)
    assert r.status_code == 200 and r.headers["x-router-tier"] == "haiku"
    haiku_model = r.headers["x-router-model"]
    assert gw.upstream["body"]["model"] == haiku_model != sonnet_model
    assert "success_bias advice" in r.headers["x-router-reason"]
    rows = L.get_store(dict(os.environ)).rows()
    assert [x["arm"] for x in rows] == [f"bias:{haiku_model}>{sonnet_model}"]
    assert rows[0]["model"] == haiku_model and rows[0]["tier"] == "haiku"


def test_handler_control_arm_forwards_the_base_model_and_labels_the_turn(gw, monkeypatch):
    arm_env(monkeypatch)
    monkeypatch.setattr(sb, "unit", lambda conv, cell: 0.99)
    r = post(gw)
    assert r.headers["x-router-tier"] == "sonnet"
    rows = L.get_store(dict(os.environ)).rows()
    assert len(rows) == 1 and rows[0]["arm"].startswith("ctrl:") and rows[0]["arm"].endswith(
        ">" + r.headers["x-router-model"])


def test_handler_shadow_never_biases(gw, monkeypatch):
    arm_env(monkeypatch, mode="shadow")
    monkeypatch.setattr(sb, "unit", lambda conv, cell: 0.0)
    r = post(gw)
    assert r.headers["x-router-tier"] == "sonnet"
    assert [x["arm"] for x in L.get_store(dict(os.environ)).rows()] == [None]


def test_handler_with_routing_bypassed_never_reaches_the_seam(gw, monkeypatch):
    arm_env(monkeypatch)
    called = []
    monkeypatch.setattr(sb, "seam", lambda *a, **k: called.append(1))
    r = post(gw, headers={"x-router-bypass": "1"})
    assert r.status_code == 200 and called == [] and "x-router-tier" not in r.headers


def test_handler_survives_a_faulty_layer(gw, monkeypatch):
    arm_env(monkeypatch)

    def boom(*a, **k):
        raise RuntimeError("layer broke")
    monkeypatch.setattr(sb, "_route", boom)
    r = post(gw)
    assert r.status_code == 200 and r.headers["x-router-tier"] == "sonnet"
