"""GET /api/v1/features (the new `profile` object) and PUT /api/v1/features/profile through the real gateway app.

What these pin: the listing gains exactly one top-level key and the profile object's key set is fixed, with no
billing vocabulary anywhere in its keys (board hard rule 3); the PUT needs the token AND the admin header, takes only
{"profile": "speed|balanced|quality"} or {"profile": null}, answers every refusal with a code and writes nothing;
a successful PUT changes what layer_mode and /api/v1/layers answer on the very next call and never touches the
overrides; the profile route is answered locally (never proxied by the catch-all) and cannot shadow a real feature
id; and the payload the desktop dashboard and the web admin print is the committed fixture.

Regenerate the fixture after a deliberate copy or shape change, then read the diff before committing it:
    CHEAPER_WRITE_PROFILE_FIXTURE=1 python3 -m pytest tests/test_profiles_api.py -k committed_payload_fixture
(from cli/assets/gateway, through heavy-run like every test run). Without that variable the test only compares.
"""

import json
import os
import sys
import time
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "app"))
sys.path.insert(0, str(HERE))

import httpx  # noqa: E402
import pytest  # noqa: E402

import features as F  # noqa: E402
import layer_class  # noqa: E402
import layer_kit  # noqa: E402
import profiles as P  # noqa: E402
from test_profiles_store import table_with  # noqa: E402

ADMIN = {"x-cheaper-admin": "1"}
# Patch A7 (docs/routing/app-seams-a7.patch) is what lets the route take {"enabled": ...}. As in test_app_seams.py, a tree
# without it skips these, and CHEAPER_REQUIRE_SEAMS=1 turns the skip off.
_APP = (HERE.parent / "app" / "app.py").read_text(encoding="utf-8")
a7 = pytest.mark.skipif(not ("features.switch_profile" in _APP or os.environ.get("CHEAPER_REQUIRE_SEAMS") == "1"),
                        reason="patch A7 (docs/routing/app-seams-a7.patch) is not applied")
FIXTURE = HERE / "fixtures" / "features_payload_profile.json"
FORBIDDEN_KEYS = ("tier", "plan", "price", "entitlement", "renews", "billing", "subscription", "checkout", "upgrade")
PROFILE_KEYS = {"version", "default", "selected", "status", "applied", "pending", "held", "held_total", "outside",
                "outside_total", "skipped", "skipped_total", "options", "identical", "unclassified", "registry", "note",
                "kill_switch", "error", "enabled", "last", "switched_on", "why_none", "not_fitting", "by_hand"}
OPTION_KEYS = {"id", "label", "caption", "detail", "on", "on_total", "shadow", "shadow_total", "waiting", "waiting_total",
               "capped_total"}
ROW_IDS = ("hoist", "delta", "budget", "prefetch")


def all_keys(node, out=None):
    out = [] if out is None else out
    if isinstance(node, dict):
        for k, v in node.items():
            out.append(str(k))
            all_keys(v, out)
    elif isinstance(node, list):
        for v in node:
            all_keys(v, out)
    return out


def with_members(mp):
    """hoist and delta join Balanced and Quality; budget (lossy, medium risk) joins Speed."""
    table, classes = table_with(safe=("hoist", "delta"), lossy=("budget",))
    mp.setattr(F, "PROFILE_TABLE", table)
    mp.setattr(F, "_layer_class", type("LC", (), {"CLASS": classes}))
    return table


@pytest.fixture()
def rig(monkeypatch, auth_headers, tmp_path):
    import app as app_module
    from fastapi.testclient import TestClient

    class R:
        pass

    r = R()
    r.hits = []

    def handler(request):
        r.hits.append(str(request.url))
        return httpx.Response(200, json={"proxied": True})

    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    store = tmp_path / "features.json"
    monkeypatch.setenv(F.STORE_ENV, str(store))
    monkeypatch.setattr(F, "SCORECARD_DATA", str(tmp_path / "scorecard_data.json"))
    monkeypatch.setattr(F, "_LOCKED", (None, 0.0, None, frozenset()))
    for k in list(os.environ):
        if k.startswith("CHEAPER_LAYER") or k == "CHEAPER_LAYERS_DISABLE":
            monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(F, "CACHE_TTL_S", 0.0)
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)
    r.store, r.client, r.headers, r.mp = store, TestClient(app_module.app), auth_headers, monkeypatch
    r.get = lambda: r.client.get("/api/v1/features", headers=auth_headers)
    r.put = lambda body, extra=ADMIN, headers=None, fid="profile": r.client.put(
        f"/api/v1/features/{fid}", content=json.dumps(body),
        headers={**(auth_headers if headers is None else headers), "content-type": "application/json", **extra})
    return r


# --- A1: the listing -----------------------------------------------------------------------------------------

def test_a1_the_listing_gains_exactly_one_top_level_key_and_the_profile_object_has_a_fixed_shape(rig):
    j = rig.get().json()
    assert set(j) == {"features", "store", "kill_switch", "profile", "code_sha"}
    p = j["profile"]
    assert set(p) == PROFILE_KEYS
    assert [o["id"] for o in p["options"]] == ["speed", "balanced", "quality"]
    assert all(set(o) == OPTION_KEYS for o in p["options"])
    assert set(p["selected"]) == {"id", "source", "applied_at"} and set(p["status"]) == {"kind", "text", "action"}
    assert set(p["unclassified"]) == {"count", "reasons", "on"}
    assert all("profile_state" in f for f in j["features"])


def test_a1_by_default_balanced_is_selected_and_nothing_is_applied(rig):
    p = rig.get().json()["profile"]
    assert p["default"] == "balanced" and p["selected"] == {"id": "balanced", "source": "default", "applied_at": None}
    assert p["status"]["kind"] == "default" and p["applied"] == {"on": 0, "shadow": 0} and p["identical"] is True
    assert all(o["on"] == [] and o["shadow"] == [] for o in p["options"])
    rows = rig.get().json()["features"]                 # only the two named defaults are not off, and no profile put it there
    assert all(f["state"] == {"tool_diet": "shadow", "idle_thread_advisor": "on", "rule_compact": "on", "script_runner": "on"}.get(f["id"], "off") and f["source"] == "default" for f in rows)


def test_a1_no_key_in_the_profile_object_or_the_put_answer_names_a_plan_a_price_or_a_tier(rig):
    with pytest.MonkeyPatch.context() as mp:
        with_members(mp)
        j = rig.get().json()
        answer = rig.put({"profile": "balanced"}).json()
    for tree in (j["profile"], answer):
        bad = [k for k in all_keys(tree) if any(w in k.lower() for w in FORBIDDEN_KEYS)]
        assert bad == [], bad
    assert all_keys(j["profile"]) and all(f["tier"] is None for f in j["features"])
    # positive control: the scan does find a forbidden key
    assert [k for k in all_keys({"a": [{"price_tier": 1}]}) if any(w in k.lower() for w in FORBIDDEN_KEYS)] == ["price_tier"]


# --- A2: the PUT ---------------------------------------------------------------------------------------------

def test_a2_it_is_answered_locally_and_never_proxied(rig):
    assert rig.put({"profile": "quality"}).status_code == 200
    assert rig.hits == [], "the catch-all must not see this route"


def test_a2_it_needs_the_token_and_the_admin_header(rig):
    assert rig.put({"profile": "quality"}, headers={}).status_code == 401
    assert rig.put({"profile": "quality"}, headers={"x-cheaper-token": "0" * 64}).status_code == 401
    no_hdr = rig.put({"profile": "quality"}, extra={})
    assert no_hdr.status_code == 403 and no_hdr.json()["error"] == "missing_admin_header"
    assert rig.put({"profile": "quality"}, extra={"x-cheaper-admin": "0"}).status_code == 403
    assert not rig.store.exists()


@pytest.mark.parametrize("raw", ["not json", "[]", "{}", '{"state": "on"}', '{"mode": "speed"}', "null", '"speed"'])
def test_a2_a_malformed_body_is_a_400_bad_json_and_names_the_expected_shape(rig, raw):
    r = rig.client.put("/api/v1/features/profile", content=raw,
                       headers={**rig.headers, **ADMIN, "content-type": "application/json"})
    assert r.status_code == 400 and r.json()["error"] == "bad_json" and not rig.store.exists()
    if raw != "not json":
        assert '"profile"' in r.json()["message"]


@pytest.mark.parametrize("value", ["turbo", "", "Speed", "BALANCED", 1, 0, True, ["speed"], {"id": "speed"}])
def test_a2_an_unknown_profile_is_a_400_bad_profile_and_writes_nothing(rig, value):
    r = rig.put({"profile": value})
    assert r.status_code == 400 and r.json() == {"error": "bad_profile", "feature": "profile"}
    assert not rig.store.exists()


def test_a2_success_answers_the_profile_what_changed_and_what_was_there_before(rig):
    with pytest.MonkeyPatch.context() as mp:
        with_members(mp)
        r = rig.put({"profile": "balanced"})
        assert r.status_code == 200
        body = r.json()
        assert set(body) == {"profile", "changed", "previous", "kill_switch"}
        assert body["changed"] == {"on": 2, "shadow": 0, "released": 0}
        assert body["previous"] == {"id": None, "source": "default"} and body["kill_switch"] is False
        assert body["profile"]["selected"]["id"] == "balanced" and body["profile"]["selected"]["source"] == "chosen"
        assert body["profile"]["applied"] == {"on": 2, "shadow": 0}
        assert body["profile"] == rig.get().json()["profile"]
        second = rig.put({"profile": "speed"}).json()
        assert second["previous"] == {"id": "balanced", "source": "chosen"}
        assert second["changed"] == {"on": 1, "shadow": 0, "released": 2}


def test_a2_a_put_changes_the_next_layer_mode_the_listing_and_the_layers_route_and_leaves_overrides_alone(rig):
    with pytest.MonkeyPatch.context() as mp:
        with_members(mp)
        rig.client.put("/api/v1/features/budget", content='{"state": "shadow"}',
                       headers={**rig.headers, **ADMIN, "content-type": "application/json"})
        assert layer_kit.layer_mode("hoist") == "off"
        assert rig.put({"profile": "quality"}).status_code == 200
        assert layer_kit.layer_mode("hoist") == "on" and layer_kit.layer_mode("delta") == "on"
        rows = {f["id"]: f for f in rig.get().json()["features"]}
        assert (rows["hoist"]["state"], rows["hoist"]["source"], rows["hoist"]["profile_state"]) == ("on", "profile", "on")
        assert rig.client.get("/api/v1/layers", headers=rig.headers).json()["modes"]["hoist"] == "on"
        assert json.loads(rig.store.read_text())["overrides"] == {"budget": "shadow"}      # not materialised
        assert rows["budget"]["source"] == "override" and rows["budget"]["state"] == "shadow"


def test_a2_null_clears_the_choice_and_releases_what_it_switched_on(rig):
    with pytest.MonkeyPatch.context() as mp:
        with_members(mp)
        rig.put({"profile": "balanced"})
        r = rig.put({"profile": None})
        assert r.status_code == 200 and r.json()["changed"]["released"] == 2
        assert r.json()["profile"]["selected"]["source"] == "default" and layer_kit.layer_mode("hoist") == "off"
        assert "profile" not in json.loads(rig.store.read_text())


def test_a2_the_kill_switch_does_not_refuse_an_apply_and_the_answer_says_paused(rig, monkeypatch):
    with pytest.MonkeyPatch.context() as mp:
        with_members(mp)
        monkeypatch.setenv("CHEAPER_LAYERS_DISABLE", "1")
        r = rig.put({"profile": "balanced"})
        assert r.status_code == 200 and r.json()["kill_switch"] is True
        assert r.json()["profile"]["status"]["kind"] == "paused" and layer_kit.layer_mode("hoist") == "off"
        assert json.loads(rig.store.read_text())["profile"]["id"] == "balanced"             # saved, not running


def test_a2_an_unwritable_store_is_a_500_with_a_code_and_nothing_written(rig, tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv(F.STORE_ENV, str(blocker / "sub" / "features.json"))
    r = rig.put({"profile": "quality"})
    assert r.status_code == 500 and r.json() == {"error": "store_unwritable", "feature": "profile"}


# --- A3: the existing route is unchanged ------------------------------------------------------------------------

def test_a3_a_real_feature_with_a_body_that_lacks_state_is_still_a_400_bad_json(rig):
    r = rig.put({"profile": "speed"}, fid="hoist")
    assert r.status_code == 400 and r.json()["error"] == "bad_json" and not rig.store.exists()


def test_a3_a_real_feature_still_switches_and_leaves_a_stored_profile_alone(rig):
    with pytest.MonkeyPatch.context() as mp:
        with_members(mp)
        rig.put({"profile": "quality"})
        r = rig.put({"state": "shadow"}, fid="prefetch")
        assert r.status_code == 200 and (r.json()["id"], r.json()["state"]) == ("prefetch", "shadow")
        assert json.loads(rig.store.read_text())["profile"]["id"] == "quality"


def test_a3_profile_is_not_a_feature_so_the_route_can_never_shadow_one():
    assert "profile" not in F.BY_ID
    assert F.set_state("profile", "on") == (False, "unknown_feature")


def test_a3_a_listing_call_turns_no_layer_on(rig):
    rig.get()
    assert [layer_kit.layer_mode(n) for n in layer_kit.LAYERS] == ["shadow" if n == "tool_diet" else "off" for n in layer_kit.LAYERS]


# --- spec 002 T073: the profile is paused and brought back ------------------------------------------------------


def test_t073_the_listing_says_off_the_last_choice_and_why_nothing_is_on(rig):
    p = rig.get().json()["profile"]
    assert (p["enabled"], p["last"], p["switched_on"]) == (False, None, 0)
    assert p["why_none"] == F.WHY_NO_EVIDENCE and p["not_fitting"] == [] and p["by_hand"] == []


@a7
def test_t073_off_and_on_through_the_route(rig):
    with pytest.MonkeyPatch.context() as mp:
        with_members(mp)
        rig.put({"profile": "speed"})
        off = rig.put({"enabled": False})
        assert off.status_code == 200 and off.json()["changed"]["released"] == 1
        assert (off.json()["profile"]["enabled"], off.json()["profile"]["last"]) == (False, "speed")
        assert off.json()["profile"] == rig.get().json()["profile"] and layer_kit.layer_mode("budget") == "off"
        on = rig.put({"enabled": True})
        assert on.status_code == 200 and on.json()["profile"]["selected"]["id"] == "speed"
        assert set(on.json()) == {"profile", "changed", "previous", "kill_switch"}
        assert layer_kit.layer_mode("budget") == "on" and rig.hits == []


@a7
@pytest.mark.parametrize("body", [{"profile": "speed", "enabled": True}, {"enabled": "true"}, {"enabled": 1},
                                  {"enabled": None}])
def test_t073_both_keys_or_another_type_is_a_400_and_writes_nothing(rig, body):
    r = rig.put(body)
    assert r.status_code == 400 and r.json()["error"] == "bad_json" and '"enabled"' in r.json()["message"]
    assert not rig.store.exists()


@a7
def test_t073_a_locked_feature_is_refused_with_409_and_the_reason(rig):
    Path(F.SCORECARD_DATA).write_text(json.dumps(
        {"rows": [{"feature": "hoist", "dimensions": [{"id": 2, "state": "fail"}], "locked": True}]}))
    r = rig.put({"state": "on"}, fid="hoist")
    assert r.status_code == 409
    assert r.json() == {"error": "failed_safety", "feature": "hoist", "message": F.lock_reason("hoist")}
    assert not rig.store.exists()


# --- the payload the clients print ---------------------------------------------------------------------------------

def scenarios(mp, tmp_path, auth_headers):
    """Real describe() output for four states, trimmed to four feature rows, with the clock and the path fixed."""
    import app as app_module
    from fastapi.testclient import TestClient

    mp.setenv(F.STORE_ENV, str(tmp_path / "scenario" / "features.json"))
    for k in list(os.environ):
        if k.startswith("CHEAPER_LAYER") or k == "CHEAPER_LAYERS_DISABLE":
            mp.delenv(k, raising=False)
    for f in F.FEATURES:                       # `by_hand` reads every feature's variable
        mp.delenv(f.env, raising=False)
    mp.setattr(F, "SCORECARD_DATA", str(tmp_path / "no_scorecard.json"))
    mp.setattr(F, "_LOCKED", (None, 0.0, None, frozenset()))
    mp.setattr(F, "CACHE_TTL_S", 0.0)
    # Only features.py's clock: the HTTP client and the token check keep the real one.
    mp.setattr(F, "time", types.SimpleNamespace(time=lambda: 1766400000.0, monotonic=time.monotonic))
    client = TestClient(app_module.app)

    def snap():
        F._CACHE.update(path=None, at=0.0, overrides={}, error=None)
        j = client.get("/api/v1/features", headers=auth_headers).json()
        j["features"] = [f for f in j["features"] if f["id"] in ROW_IDS]
        j["store"] = {"error": j["store"]["error"]}
        assert j.pop("code_sha")          # changes with every code change, so it is not part of the fixture
        return json.loads(json.dumps(j))

    def put(body, fid="profile"):
        r = client.put(f"/api/v1/features/{fid}", content=json.dumps(body),
                       headers={**auth_headers, **ADMIN, "content-type": "application/json"})
        assert r.status_code == 200, r.text

    out = {"shipped_default": snap()}          # the real table as it ships: nothing qualifies, nothing to apply
    with_members(mp)                           # the four states below use a table in which two layers qualify
    out["default"] = snap()
    put({"profile": "quality"})
    out["applied_exact"] = snap()
    put({"state": "off"}, fid="hoist")                      # held by an override
    mp.setenv("CHEAPER_LAYER_BUDGET", "on")                  # outside: a lossy layer turned on by the environment
    out["custom"] = snap()
    mp.setenv("CHEAPER_LAYERS_DISABLE", "1")
    out["paused"] = snap()
    return out


def test_the_committed_payload_fixture_is_exactly_what_the_gateway_answers(monkeypatch, tmp_path, auth_headers):
    fresh = scenarios(monkeypatch, tmp_path, auth_headers)
    if os.environ.get("CHEAPER_WRITE_PROFILE_FIXTURE") == "1":
        FIXTURE.write_text(json.dumps(fresh, indent=1, sort_keys=True) + "\n")
    assert json.loads(FIXTURE.read_text()) == fresh


def test_the_fixture_covers_the_four_states_and_its_shape_equals_the_live_listing(monkeypatch, tmp_path, auth_headers):
    fx = json.loads(FIXTURE.read_text())
    assert set(fx) == {"shipped_default", "default", "applied_exact", "custom", "paused"}
    assert [fx[k]["profile"]["status"]["kind"] for k in ("shipped_default", "default", "applied_exact", "custom", "paused")] == \
        ["default", "default", "exact", "custom", "paused"]
    shipped = fx["shipped_default"]["profile"]
    assert shipped["applied"] == {"on": 0, "shadow": 0} and shipped["identical"] is True and shipped["status"]["action"] is None
    assert "no feature is switched on" in shipped["status"]["text"]
    live = scenarios(monkeypatch, tmp_path, auth_headers)["default"]
    for state in fx.values():
        assert set(state) == set(live) == {"features", "store", "kill_switch", "profile"}
        assert set(state["profile"]) == PROFILE_KEYS
        assert [set(f) for f in state["features"]] == [set(f) for f in live["features"]]
        assert [f["id"] for f in state["features"]] == list(ROW_IDS)
    assert fx["custom"]["profile"]["held"][0]["by"] == "override" and fx["custom"]["profile"]["outside"][0]["by"] == "env"
    assert fx["paused"]["kill_switch"] is True and fx["applied_exact"]["profile"]["applied"]["on"] == 2
