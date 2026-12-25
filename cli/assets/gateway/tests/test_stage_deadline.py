"""One place for the mode, the deadline and the pin (spec 002 T019, contracts/request-scope.md "Stage deadline and
loading"; docs/routing/conversation-plan.md "The stage, the breaker and loading").

`layer_kit.layer_mode` asks the conversation's plan, `more_layers` runs the plan's features and stops at the stage
deadline, the breaker leaves a pinned feature on, and a feature that is off is never imported.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import conversation_plan as cp
import layer_catalog
import layer_kit as lk
import layer_timing
import more_layers
import request_scope

HERE = Path(__file__).resolve().parent
EDIT, OTHER = "ws_norm", "comment_strip"          # real byte-changing catalog layers; stand-ins below do the work
MODEL = "claude-opus-5"


# ---- a request in a scope ----------------------------------------------------------------------------
@pytest.fixture()
def scope(monkeypatch, tmp_path):
    cp.reset()
    monkeypatch.setattr(cp, "PATH", str(tmp_path / "plans.db"))
    made = request_scope.Scope(None, [])
    made.arrived = request_scope._now()
    token = request_scope._SCOPE.set(made)
    yield made
    request_scope._SCOPE.reset(token)
    cp.reset()


def planned(scope, *names, **fields):
    scope.plan = cp.Plan(key="k", features={n: "00000000" for n in names}, **fields)
    return scope.plan


def expire(scope) -> None:
    scope.arrived = request_scope._now() - request_scope.STAGE_MS / 1000 - 1


@pytest.fixture()
def stand_in(monkeypatch):
    """Replace a layer's module by one that marks the body, so what ran can be read off what left."""
    fakes: dict = {}
    seen: list = []
    load = layer_catalog.load
    monkeypatch.setattr(layer_catalog, "load", lambda n: fakes[n] if n in fakes else load(n))

    def add(name, then=None, post=None):
        def pre_forward(body, *, env=None, **_kw):
            seen.append((name, None if env is None else env.get("CHEAPER_LAYER_" + name.upper())))
            if then:
                then()
            return {**body, "marks": body.get("marks", []) + [name]}, "ctx-" + name
        fakes[name] = SimpleNamespace(pre_forward=pre_forward, __name__=name)
        if post is not None:
            fakes[name].post_usage = post
        return seen
    add.seen = seen
    return add


def run(env, body=None, events=None):
    body = body if body is not None else {"model": MODEL, "messages": [{"role": "user", "content": "hi"}]}
    out, _headers, done = more_layers.apply_more(
        body, {}, req_headers={}, session="s", model=MODEL, env=env,
        record_event=lambda *a, **k: events.append((a, k)) if events is not None else None)
    return body, out, done


def on(*names) -> dict:
    return {"CHEAPER_LAYER_" + n.upper(): "on" for n in names}


def bumps(key: str) -> int:
    return more_layers.COUNTERS.snapshot().get(key, 0)


# ---- the mode ------------------------------------------------------------------------------------------
def test_without_a_plan_the_switch_answers(scope):
    assert lk.layer_mode(EDIT, {}, on(EDIT)) == "on"
    assert lk.layer_mode(EDIT, {}, {}) == "off"


def test_a_planned_feature_stays_on_and_an_unplanned_one_stays_off(scope):
    planned(scope, EDIT)
    assert lk.layer_mode(EDIT, {}, {}) == "on", "switched off, and the running conversation has it"
    assert lk.layer_mode(OTHER, {}, on(OTHER)) == "off", "switched on after the conversation began"


def test_the_kill_header_and_switch_outrank_the_plan_and_mark_it(scope):
    plan = planned(scope, EDIT)
    assert lk.layer_mode(EDIT, {lk.KILL_HEADER: EDIT}, {}) == "off"
    assert plan.broken == "straight"
    plan = planned(scope, EDIT)
    assert lk.layer_mode(EDIT, {}, {lk.ENV_DISABLE_ALL: "1", **on(EDIT)}) == "off"
    assert plan.broken == "straight"


def test_a_fault_in_the_plan_means_no_edit(scope, monkeypatch):
    planned(scope, EDIT)

    def broke(*_a):
        raise RuntimeError("plan broke")
    monkeypatch.setattr(cp, "mode_for", broke)
    assert lk.layer_mode(EDIT, {}, on(EDIT)) == "off"


def test_the_plan_is_made_from_the_switches_not_from_a_plan(scope, monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_WS_NORM", "on")
    assert EDIT in cp._on_now({})


# ---- the stage runs the plan's features ----------------------------------------------------------------
def test_a_switched_off_feature_keeps_editing_its_conversation(scope, stand_in):
    stand_in(EDIT)
    planned(scope, EDIT, "trim", "no_such_feature")          # names the generic stage does not run
    _, out, _ = run({})
    assert out["marks"] == [EDIT]


def test_a_feature_outside_the_plan_does_not_start_editing(scope, stand_in):
    stand_in(OTHER)
    planned(scope)
    body, out, _ = run(on(OTHER))
    assert out is body and stand_in.seen == []


def test_a_module_with_its_own_switch_reader_is_told_what_the_plan_says(scope, stand_in):
    stand_in("incremental_inject")
    planned(scope, mode="observe", stored=False)
    run(on("incremental_inject"))
    assert stand_in.seen == [("incremental_inject", "shadow")]


# ---- the breaker ---------------------------------------------------------------------------------------
def test_a_tripped_feature_stays_on_in_a_conversation_that_has_it(scope, stand_in):
    stand_in(EDIT)
    for _ in range(layer_timing.STRIKES):
        layer_timing.TIMING.record(EDIT, 10_000.0)
    planned(scope)
    body, out, _ = run(on(EDIT))
    assert out is body
    planned(scope, EDIT)
    _, out, _ = run(on(EDIT))
    assert out["marks"] == [EDIT]
    assert not layer_timing.TIMING.allow(EDIT), "the trip itself stands"


def test_a_tripped_layer_is_pinned_under_its_feature_id(scope):
    """`cluster` is timed under its module's name, `cluster_reuse`."""
    for _ in range(layer_timing.STRIKES):
        layer_timing.TIMING.record("cluster_reuse", 10_000.0)
    module = SimpleNamespace(pre_forward=lambda body, **kw: ({**body, "ran": 1}, None), __name__="cluster_reuse")
    planned(scope, "cluster")
    assert layer_catalog.call_layer(module, {}, feature="cluster")[0] == {"ran": 1}
    assert layer_catalog.call_layer(module, {}, feature="rewrite")[0] == {}


# ---- the deadline --------------------------------------------------------------------------------------
def test_at_the_deadline_the_caller_s_body_leaves_and_the_plan_is_marked(scope, stand_in):
    first, second = sorted((EDIT, OTHER), key=layer_catalog.RUN_NAMES.index)
    stand_in(first, then=lambda: expire(scope))
    stand_in(second)
    plan = planned(scope, first, second)
    before, events = bumps("more.deadline"), []
    body, out, done = run({}, events=events)
    done({"status": 200, "usage_source": "body", "input_tokens": 1})
    assert out is body
    assert [n for n, _ in stand_in.seen] == [first]
    assert plan.broken == "deadline" and bumps("more.deadline") == before + 1
    assert events == []


def test_out_of_time_at_the_start_a_conversation_without_edits_runs_nothing(scope, stand_in):
    stand_in(EDIT)
    planned(scope)
    expire(scope)
    body, out, _ = run(on(EDIT))
    assert out is body and stand_in.seen == []


def test_the_deadline_is_read_between_features_not_after_the_last(scope, stand_in):
    stand_in(EDIT, then=lambda: expire(scope))
    plan = planned(scope, EDIT)
    _, out, _ = run({})
    assert out["marks"] == [EDIT] and plan.broken is None


def test_a_watch_only_feature_left_over_does_not_undo_the_edits(scope, stand_in, monkeypatch):
    import prefetch
    watched: list = []
    monkeypatch.setattr(prefetch, "pre_forward", lambda *a, **k: watched.append(1))
    stand_in(EDIT, then=lambda: expire(scope))
    plan = planned(scope, EDIT)
    before = bumps("more.deadline")
    _, out, _ = run({"CHEAPER_LAYER_PREFETCH": "shadow"})
    assert out["marks"] == [EDIT] and plan.broken is None and watched == []
    assert bumps("more.deadline") == before + 1


def test_a_shadow_layer_out_of_time_is_left_out_without_breaking_anything(scope, stand_in):
    first, second = sorted((EDIT, OTHER), key=layer_catalog.RUN_NAMES.index)
    stand_in(first, then=lambda: expire(scope))
    stand_in(second)
    plan = planned(scope, first)
    _, out, _ = run({"CHEAPER_LAYER_" + second.upper(): "shadow"})
    assert out["marks"] == [first] and plan.broken is None
    assert [n for n, _ in stand_in.seen] == [first]


def test_the_stage_names_its_events_as_their_modules_do():
    import importance_prune
    import marginal_resize
    import tool_subset
    assert (tool_subset.LAYER, marginal_resize.LAYER, importance_prune.LAYER) == ("tool_subset", "resize", "prune")


def test_a_slot_held_by_a_feature_is_given_back_at_the_deadline(scope, stand_in):
    released: list = []
    assert "parallelism_throttle" in layer_catalog.POST_ALWAYS
    stand_in("parallelism_throttle", then=lambda: expire(scope), post=lambda ctx, usage: released.append(ctx))
    stand_in("const_prop")
    planned(scope, "parallelism_throttle", "const_prop")
    body, out, done = run({})
    done({"status": 500})
    assert out is body and released == ["ctx-parallelism_throttle"]


def test_without_a_scope_there_is_no_deadline(stand_in):
    stand_in(EDIT)
    stand_in(OTHER)
    _, out, _ = run(on(EDIT, OTHER))
    assert sorted(out["marks"]) == sorted((EDIT, OTHER))


# ---- through the gateway ---------------------------------------------------------------------------------
def test_a_conversation_keeps_its_edits_across_turns_and_a_late_one_gets_none(monkeypatch, tmp_path, stand_in):
    import httpx
    from fastapi.testclient import TestClient

    import app
    cp.reset()
    monkeypatch.setattr(cp, "PATH", str(tmp_path / "plans.db"))
    sent: list = []

    def answer(request):
        if request.url.path == "/v1/messages":
            sent.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": MODEL,
                                         "content": [{"type": "text", "text": "ok"}],
                                         "usage": {"input_tokens": 3, "output_tokens": 1}})

    monkeypatch.setattr(app, "_client", httpx.AsyncClient(
        transport=httpx.MockTransport(answer), event_hooks={"request": [request_scope.on_provider_request]}))
    stand_in(EDIT)
    monkeypatch.setenv("CHEAPER_LAYER_WS_NORM", "on")
    first = [{"role": "user", "content": "first"}]
    later = first + [{"role": "assistant", "content": "ok"}, {"role": "user", "content": "second"}]
    with TestClient(app.app) as client:
        def post(session, messages):
            r = client.post("/v1/messages", headers={"x-api-key": "lab-not-a-key", "x-session-id": session},
                            json={"model": MODEL, "max_tokens": 64, "messages": messages})
            assert r.status_code == 200
        post("kept", first)
        monkeypatch.setenv("CHEAPER_LAYER_WS_NORM", "off")
        post("kept", later)
        monkeypatch.setenv("CHEAPER_LAYER_WS_NORM", "on")
        post("late", later)
    cp.reset()
    assert [b.get("marks") for b in sent] == [[EDIT], [EDIT], None]


# ---- loading -------------------------------------------------------------------------------------------
# Modules of features that `app.py` itself imports, directly or through `quota_scheduler`. Not this task's to move.
APP_IMPORTS = {"quota_scheduler", "output_budget", "nonllm_compress", "success_bias", "constrained_decode"}
PROBE = r'''
import json, sys
sys.path[:0] = [sys.argv[1], sys.argv[2]]
import conftest, httpx
from fastapi.testclient import TestClient
import app, layer_catalog

names = {layer_catalog.STAGE_MODULE.get(n, n) for n in layer_catalog.RUN_NAMES} - {"adopt_adapters"}
names |= set(layer_catalog.ADAPTER_IDS) - {"pattern"} | {
    "pattern_cache", "cache_prefix", "delta_context", "hoist", "importance_prune", "marginal_resize",
    "nonllm_compress", "midstream_cap", "output_budget", "prefetch", "quota_scheduler", "tool_subset",
    "session_tool_share", "success_bias", "constrained_decode"}
at_start = names & set(sys.modules)
posts = []

def answer(request):
    posts.append(request.method)
    return httpx.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5",
                                     "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn",
                                     "usage": {"input_tokens": 3, "output_tokens": 1}})

app._client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
reply = TestClient(app.app).post("/v1/messages", headers={"x-api-key": "lab-not-a-key", "x-session-id": "load"},
                                 json={"model": "claude-opus-5", "max_tokens": 64, "system": "Be brief.",
                                       "tools": [{"name": "Bash", "input_schema": {"type": "object"}}],
                                       "messages": [{"role": "user", "content": "say ok"}]})
print(json.dumps({"status": reply.status_code, "posts": posts.count("POST"), "checked": len(names),
                  "at_start": sorted(at_start), "new": sorted(names & set(sys.modules) - at_start)}))
'''


def probe(switches: dict) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CHEAPER_", "ROUTER_"))}
    env.update(switches)
    done = subprocess.run([sys.executable, "-c", PROBE, str(HERE), str(HERE.parent / "app")],
                          capture_output=True, text=True, timeout=120, env=env)
    assert done.returncode == 0, done.stderr[-4000:]
    got = json.loads(done.stdout.strip().splitlines()[-1])
    assert got["status"] == 200 and got["posts"] >= 1 and got["checked"] > 200, got
    return got


def test_a_feature_that_is_off_is_never_imported():
    got = probe({"CHEAPER_LAYER_TOOL_DIET": "off"})          # the one feature that is not off by default
    assert set(got["at_start"]) <= APP_IMPORTS, got
    assert got["new"] == [], got


def test_features_that_are_on_or_watching_are_imported_before_the_first_request():
    got = probe({**on("ws_norm", "hoist", "path_norm", "pattern", "resize"), "CHEAPER_LAYER_COMMENT_STRIP": "shadow"})
    wanted = {"ws_norm", "hoist", "cache_prefix", "path_norm", "pattern_cache", "marginal_resize", "comment_strip",
              "tool_diet"}
    assert wanted <= set(got["at_start"]), got
    assert got["new"] == [], got
