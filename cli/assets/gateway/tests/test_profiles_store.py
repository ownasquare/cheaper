"""The savings-profile store and precedence in features.py.

What these pin: with nothing stored the request path is byte-for-byte unchanged (the identity test); a profile sits
BELOW the process environment and every explicit choice, so it can never undo what an operator pinned (S2, through
the real layer_kit.layer_mode and more_layers._code_modes); one apply is one atomic write that never touches the
overrides (S3); a table that grows shows as ready to apply and is never applied by itself, and one that shrinks
drops members silently (S4); a single toggle can never erase the profile or a key this version does not know (S5);
an older reader of the same file is unaffected (S6); a garbage profile is ignored with a message and never raises
(S7); concurrent writers all land (S8); restart-only and unwired layers are never members (S9); the listing's
source, held and outside logic (S10); the owner's AUTO_APPLY switch (S11); and the old cache reset still reloads (S12).

The shipped table has no members (nothing is measured on real traffic yet), so every test that needs members builds
a table in which chosen live layers are classified safe and measured, through the real registry and the real rule.
"""

import copy
import json
import os
import stat
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import features as F  # noqa: E402
import layer_catalog  # noqa: E402
import layer_class  # noqa: E402
import layer_kit  # noqa: E402
import more_layers  # noqa: E402
import profiles as P  # noqa: E402

SAFE = {"observe_only": False, "saving_kind": "input_tokens", "lossless": True, "quality_risk": "none",
        "latency": "adds_ms", "serial_steps_added": 0, "can_save_steps": False, "evidence": "measured_real_traffic",
        "states_allowed": ["off", "shadow", "on"], "recommended": {"speed": "on", "balanced": "on", "quality": "on"}}
LOSSY = dict(SAFE, lossless=False, quality_risk="medium", latency="reduces")


def table_with(safe=(), lossy=(), floors=None):
    """The real table, with the named live layers classified as measured: `safe` ones join Balanced and Quality,
    `lossy` ones (medium risk, cuts delay) join Speed."""
    classes = copy.deepcopy(dict(layer_class.CLASS))
    for fid in safe:
        classes[fid] = dict(SAFE)
    for fid in lossy:
        classes[fid] = dict(LOSSY)
    return P.build(F._profile_features(), classes, floors), classes


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    p = tmp_path / "home" / "features.json"
    monkeypatch.setenv(F.STORE_ENV, str(p))
    for k in list(os.environ):
        if k.startswith("CHEAPER_LAYER") or k in ("ROUTER_GROK_EFFORT_ROUTING", "ROUTER_META_FALLBACK", F.KILL_ENV):
            monkeypatch.delenv(k, raising=False)
    for f in F.FEATURES:                                     # `by_hand` reads every feature's variable
        monkeypatch.delenv(f.env, raising=False)
    monkeypatch.setattr(F, "SCORECARD_DATA", str(tmp_path / "scorecard_data.json"))
    monkeypatch.setattr(F, "_LOCKED", (None, 0.0, None, frozenset()))
    monkeypatch.setattr(F, "CACHE_TTL_S", 0.0)
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)       # the OLD four-key reset, on purpose (S12)
    return p


@pytest.fixture()
def members(monkeypatch):
    """hoist and delta (caching, wired) plus a catalog code layer join Balanced and Quality as safe layers."""
    flags = {f["id"]: f for f in F._profile_features()}
    code_layer = next(n for n in sorted(layer_catalog.RUN_NAMES) if F.BY_ID[n].live and F.BY_ID[n].wired
                      and {"off", "on"} <= set(F.BY_ID[n].states) and not flags[n]["seam"] and not flags[n]["observer"]
                      and n not in P.RESTART_ONLY)
    table, classes = table_with(safe=("hoist", "delta", code_layer), lossy=("budget",))
    monkeypatch.setattr(F, "PROFILE_TABLE", table)
    monkeypatch.setattr(F, "_layer_class", type("LC", (), {"CLASS": classes}))
    assert set(table.members["balanced"]) == {"hoist", "delta", code_layer}, table.members
    assert set(table.members["speed"]) == {"budget"} and set(table.members["quality"]) == {"hoist", "delta", code_layer}
    return {"code": code_layer, "table": table}


def doc(path):
    return json.loads(path.read_text())


def listing():
    return {f["id"]: f for f in F.describe()["features"]}


# --- S1: nothing stored is the identity path ------------------------------------------------------------------

def test_s1_with_no_store_effective_env_is_the_process_environment_itself():
    assert F.effective_env(os.environ) is os.environ
    assert F.effective_env() is os.environ


def test_s1_an_empty_store_and_a_profile_with_no_members_are_also_the_identity(store):
    store.parent.mkdir(parents=True)
    store.write_text(json.dumps({"version": 1, "overrides": {}}))
    assert F.effective_env(os.environ) is os.environ
    assert F.apply_profile("balanced")[:2] == (True, None)         # the shipped table has no members
    assert doc(store)["profile"]["members"] == {}
    assert F.effective_env(os.environ) is os.environ
    assert [layer_kit.layer_mode(n) for n in layer_kit.LAYERS] == ["shadow" if n == "tool_diet" else "off" for n in layer_kit.LAYERS]


def test_s1_an_override_still_makes_a_chain_that_holds_it():
    F.set_state("hoist", "on")
    env = F.effective_env(os.environ)
    assert env is not os.environ and env.get("CHEAPER_LAYER_HOIST") == "on"


# --- S2: precedence --------------------------------------------------------------------------------------------

def test_s2_a_profile_member_is_on_and_a_non_member_stays_off(members):
    F.apply_profile("balanced")
    assert layer_kit.layer_mode("hoist") == "on" and layer_kit.layer_mode("delta") == "on"
    assert layer_kit.layer_mode("prefetch") == "off"
    assert more_layers._code_modes(None, None).get(members["code"]) == "on"     # the real generic stage sees it


def test_s2_the_environment_beats_the_profile_even_when_empty_or_garbage(members, monkeypatch):
    F.apply_profile("balanced")
    for value, want in (("off", "off"), ("shadow", "shadow"), ("", "off"), ("banana", "off")):
        monkeypatch.setenv("CHEAPER_LAYER_HOIST", value)
        assert layer_kit.layer_mode("hoist") == want, repr(value)
    monkeypatch.delenv("CHEAPER_LAYER_HOIST")
    assert layer_kit.layer_mode("hoist") == "on"                                   # positive control
    code_env = F.BY_ID[members["code"]].env
    monkeypatch.setenv(code_env, "off")
    assert more_layers._code_modes(None, None).get(members["code"]) is None


def test_s2_an_explicit_override_beats_both_the_environment_and_the_profile(members, monkeypatch):
    F.apply_profile("balanced")
    F.set_state("hoist", "off")
    monkeypatch.setenv("CHEAPER_LAYER_HOIST", "on")
    assert layer_kit.layer_mode("hoist") == "off"


def test_s2_the_request_header_and_the_kill_switch_beat_the_profile(members, monkeypatch):
    F.apply_profile("balanced")
    assert layer_kit.layer_mode("hoist", {"x-cheaper-layers-off": "hoist"}) == "off"
    assert layer_kit.layer_mode("hoist", {"x-cheaper-layers-off": "all"}) == "off"
    assert layer_kit.layer_mode("delta", {"x-cheaper-layers-off": "hoist"}) == "on"      # the header names one layer
    # the generic code-layer stage reads the same header: a profile member is skipped for that one request only
    code = members["code"]
    assert more_layers._code_modes(None, None).get(code) == "on"                          # positive control
    assert code not in more_layers._code_modes({"x-cheaper-layers-off": code}, None)
    assert code not in more_layers._code_modes({"x-cheaper-layers-off": "all"}, None)
    assert more_layers._code_modes({"x-cheaper-layers-off": "hoist"}, None).get(code) == "on"
    assert more_layers._code_modes(None, None).get(code) == "on"                          # the next request is unaffected
    monkeypatch.setenv(F.KILL_ENV, "1")
    assert layer_kit.layer_mode("hoist") == "off" and more_layers._code_modes(None, None) == {}


def test_s2_the_overlay_never_mutates_the_process_environment(members):
    before = dict(os.environ)
    F.apply_profile("balanced")
    F.effective_env().get("CHEAPER_LAYER_HOIST")
    layer_kit.layer_mode("hoist")
    assert dict(os.environ) == before


def test_s2_an_explicit_environment_argument_still_wins_over_the_store(members):
    F.apply_profile("balanced")
    assert layer_kit.layer_mode("hoist", None, {}) == "off"           # a caller's own env is respected


# --- S3: what apply writes -------------------------------------------------------------------------------------

def test_s3_apply_is_one_private_atomic_version_1_write_that_leaves_overrides_alone(store, members):
    F.set_state("budget", "shadow")
    assert F.apply_profile("quality")[:2] == (True, None)
    d = doc(store)
    assert d["version"] == 1 and d["overrides"] == {"budget": "shadow"}
    assert sorted(d["profile"]) == ["applied_at", "id", "members", "table_rev"]
    assert d["profile"]["id"] == "quality" and d["profile"]["members"] == dict(members["table"].members["quality"])
    assert d["profile"]["table_rev"] == P.table_rev(d["profile"]["members"])
    assert stat.S_IMODE(store.stat().st_mode) == 0o600 and stat.S_IMODE(store.parent.stat().st_mode) == 0o700
    assert [p.name for p in store.parent.iterdir()] == ["features.json"]


def test_s3_with_no_profile_chosen_the_file_has_exactly_the_old_three_keys(store):
    F.set_state("hoist", "shadow")
    assert sorted(doc(store)) == ["overrides", "updated_at", "version"]


def test_s3_choosing_another_profile_replaces_the_members_and_releases_the_old_ones(members):
    F.apply_profile("balanced")
    assert layer_kit.layer_mode("hoist") == "on"
    ok, err, info = F.apply_profile("speed")
    assert (ok, err) == (True, None) and info["changed"] == {"on": 1, "shadow": 0, "released": 3}
    assert layer_kit.layer_mode("hoist") == "off" and layer_kit.layer_mode("budget") == "on"
    assert info["previous"] == {"id": "balanced", "source": "chosen"}


def test_s3_a_failed_write_reports_it_and_changes_nothing(tmp_path, monkeypatch, members):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv(F.STORE_ENV, str(blocker / "sub" / "features.json"))
    assert F.apply_profile("balanced")[:2] == (False, "store_unwritable")
    assert layer_kit.layer_mode("hoist") == "off"


@pytest.mark.parametrize("bad", ["turbo", "", "Speed", 1, ["speed"], {"id": "speed"}, True])
def test_s3_an_unknown_profile_is_refused_and_writes_nothing(store, bad):
    assert F.apply_profile(bad) == (False, "bad_profile", None)
    assert not store.exists()


def test_s3_clearing_removes_the_choice_and_never_touches_overrides(store, members):
    F.set_state("budget", "shadow")
    F.apply_profile("balanced")
    ok, err, info = F.apply_profile(None)
    assert (ok, err) == (True, None) and info["changed"]["released"] == 3 and "profile" not in doc(store)
    assert doc(store)["overrides"] == {"budget": "shadow"} and layer_kit.layer_mode("hoist") == "off"
    before = store.stat().st_mtime_ns
    assert F.apply_profile(None)[:2] == (True, None)                 # nothing stored: a no-op that writes nothing
    assert store.stat().st_mtime_ns == before


# --- S4: the snapshot ------------------------------------------------------------------------------------------

def test_s4_a_table_that_grows_is_ready_to_apply_and_nothing_switches_by_itself(store, monkeypatch, members):
    small, classes = table_with(safe=("hoist",))
    monkeypatch.setattr(F, "PROFILE_TABLE", small)
    F.apply_profile("balanced")
    assert layer_kit.layer_mode("delta") == "off"
    monkeypatch.setattr(F, "PROFILE_TABLE", members["table"])                  # the table now also holds delta
    view = F.describe()["profile"]
    assert layer_kit.layer_mode("delta") == "off"                              # grew: NOT applied by itself
    assert view["pending"]["add"] == 2 and view["status"]["action"]["kind"] == "apply"
    assert layer_kit.layer_mode("hoist") == "on" and view["applied"]["on"] == 1
    F.apply_profile("balanced")                                                # re-selecting applies it
    assert layer_kit.layer_mode("delta") == "on" and F.describe()["profile"]["pending"]["add"] == 0


def test_s4_a_table_that_shrinks_drops_the_member_silently_and_reports_it(store, monkeypatch, members):
    F.apply_profile("balanced")
    small, _ = table_with(safe=("hoist",))
    monkeypatch.setattr(F, "PROFILE_TABLE", small)
    assert layer_kit.layer_mode("hoist") == "on" and layer_kit.layer_mode("delta") == "off"
    view = F.describe()["profile"]
    assert view["applied"]["on"] == 1 and view["pending"]["remove"] == 2
    assert doc(store)["profile"]["members"]["delta"] == "on"                   # the snapshot is kept; it is not applied


def test_s4_a_member_whose_state_changed_in_the_table_is_not_applied_at_the_old_state(store, monkeypatch, members):
    F.apply_profile("balanced")
    flipped = P.Table(**{**members["table"].__dict__,
                         "members": {**members["table"].members, "balanced": {**members["table"].members["balanced"], "hoist": "shadow"}}})
    monkeypatch.setattr(F, "PROFILE_TABLE", flipped)
    assert layer_kit.layer_mode("hoist") == "off"                              # snapshot said on, table says shadow
    assert F.describe()["profile"]["pending"]["change"] == 1


# --- S5: a single toggle never erases the profile or an unknown key ---------------------------------------------

def test_s5_set_state_and_clear_state_keep_the_profile_and_unknown_top_level_keys(store, members):
    F.apply_profile("quality")
    d = doc(store)
    d["future_key"] = {"a": [1, 2]}
    store.write_text(json.dumps(d))
    F.set_state("budget", "shadow")
    after = doc(store)
    assert after["profile"]["id"] == "quality" and after["future_key"] == {"a": [1, 2]}
    assert after["overrides"] == {"budget": "shadow"}
    F.clear_state("budget")
    after = doc(store)
    assert after["profile"]["id"] == "quality" and after["future_key"] == {"a": [1, 2]} and after["overrides"] == {}
    F.apply_profile("balanced")
    assert doc(store)["future_key"] == {"a": [1, 2]}                          # apply keeps it too


# --- S6: an older reader of the same file -----------------------------------------------------------------------

def test_s6_the_file_an_older_gateway_reads_is_still_a_valid_version_1_overrides_file(store, members):
    F.set_state("hoist", "shadow")
    F.apply_profile("balanced")
    d = doc(store)

    def old_reader(raw):                     # what the gateway before profiles read: version, then overrides only
        if not isinstance(raw, dict) or raw.get("version") != 1 or not isinstance(raw.get("overrides"), dict):
            return None
        return raw["overrides"]
    assert old_reader(d) == {"hoist": "shadow"}


# --- S7: a bad profile -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("bad,why", [
    ("nope", "not an object"),
    ({"id": "turbo", "members": {}}, "unknown profile"),
    ({"id": "balanced"}, "no members object"),
    ({"id": "balanced", "members": ["hoist"]}, "no members object"),
    ({"members": {}}, "unknown profile"),
])
def test_s7_a_garbage_profile_is_ignored_with_a_message_and_overrides_are_still_honoured(store, bad, why):
    store.parent.mkdir(parents=True)
    store.write_text(json.dumps({"version": 1, "overrides": {"hoist": "shadow"}, "profile": bad}))
    assert layer_kit.layer_mode("hoist") == "shadow"
    d = F.describe()
    assert d["store"]["error"] == f"store profile ignored: {why}" and d["profile"]["error"] == d["store"]["error"]
    assert d["profile"]["selected"]["source"] == "default" and d["profile"]["applied"] == {"on": 0, "shadow": 0}


def test_s7_a_version_99_file_is_still_ignored_wholesale_profile_and_all(store):
    store.parent.mkdir(parents=True)
    store.write_text(json.dumps({"version": 99, "overrides": {"hoist": "on"}, "profile": {"id": "quality", "members": {"hoist": "on"}}}))
    assert layer_kit.layer_mode("hoist") == "off"
    assert "unknown version" in F.describe()["store"]["error"]
    assert F.load_profile(fresh=True)[0] is None


def test_s7_members_that_are_not_valid_today_are_dropped_not_obeyed(store, members):
    store.parent.mkdir(parents=True)
    stored = {"id": "balanced", "applied_at": 1, "table_rev": "x",
              "members": {"hoist": "on", "trim": "on", "cascade": "on", "ghost": "on", "delta": "off", "budget": "bogus"}}
    store.write_text(json.dumps({"version": 1, "overrides": {}, "profile": stored}))
    got, effective, err = F.load_profile(fresh=True)
    assert err is None and got["members"] == {"hoist": "on"} and effective == {"hoist": "on"}


# --- S8: concurrency -------------------------------------------------------------------------------------------

def test_s8_twenty_writers_mixing_toggles_and_applies_all_land(store, members):
    names = ["hoist", "delta", "budget", "prefetch"]
    threads = [threading.Thread(target=F.set_state, args=(n, "shadow")) for n in names * 5]
    threads += [threading.Thread(target=F.apply_profile, args=("quality",)) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    d = doc(store)
    assert d["overrides"] == {n: "shadow" for n in names} and d["profile"]["id"] == "quality"
    assert [p.name for p in store.parent.iterdir()] == ["features.json"]


def test_s8_the_readers_keep_their_shapes():
    assert isinstance(F.load_overrides(), tuple) and len(F.load_overrides()) == 2
    stored, effective, err = F.load_profile()
    assert stored is None and effective == {} and err is None


# --- S9: restart-only and unwired layers are never members -----------------------------------------------------

def test_s9_restart_only_unwired_and_unknown_ids_never_become_members_even_if_the_table_lists_them(store, monkeypatch, members):
    poisoned = P.Table(**{**members["table"].__dict__, "members": {
        "speed": {}, "quality": {}, "balanced": {"trim": "on", "cascade": "on", "ghost": "on", "hoist": "on"}}})
    monkeypatch.setattr(F, "PROFILE_TABLE", poisoned)
    F.apply_profile("balanced")
    assert doc(store)["profile"]["members"] == {"hoist": "on"}
    assert layer_kit.layer_mode("hoist") == "on" and layer_kit.layer_mode("cascade") == "off"
    assert all(F.BY_ID[i].live and F.BY_ID[i].wired for i in F.load_profile(fresh=True)[1])


def test_s9_shadow_is_a_member_state_the_store_carries_even_though_no_rule_admits_it(store, monkeypatch, members):
    shadowed = P.Table(**{**members["table"].__dict__, "members": {
        "speed": {}, "quality": {}, "balanced": {"hoist": "shadow", "delta": "on"}}})
    monkeypatch.setattr(F, "PROFILE_TABLE", shadowed)
    F.apply_profile("balanced")
    assert layer_kit.layer_mode("hoist") == "shadow" and layer_kit.layer_mode("delta") == "on"
    assert F.describe()["profile"]["applied"] == {"on": 1, "shadow": 1}


# --- S10: the listing --------------------------------------------------------------------------------------------

def test_s10_source_is_profile_only_when_nothing_above_it_decides(members, monkeypatch):
    F.apply_profile("balanced")
    rows = listing()
    assert (rows["hoist"]["source"], rows["hoist"]["profile_state"], rows["hoist"]["state"]) == ("profile", "on", "on")
    assert rows["prefetch"]["source"] == "default" and rows["prefetch"]["profile_state"] is None
    F.set_state("hoist", "shadow")
    assert listing()["hoist"]["source"] == "override" and listing()["hoist"]["profile_state"] == "on"
    F.clear_state("hoist")
    monkeypatch.setenv("CHEAPER_LAYER_HOIST", "on")
    assert listing()["hoist"]["source"] == "env"


def test_s10_held_by_override_held_by_env_and_an_equal_override_is_not_held(members, monkeypatch):
    F.apply_profile("balanced")
    F.set_state("hoist", "off")
    monkeypatch.setenv("CHEAPER_LAYER_DELTA", "shadow")
    F.set_state(members["code"], "on")                          # equal to what the profile asks: not held
    view = F.describe()["profile"]
    held = {h["id"]: h for h in view["held"]}
    assert set(held) == {"hoist", "delta"} and held["hoist"]["by"] == "override" and held["delta"]["by"] == "env"
    assert held["delta"]["state"] == "shadow" and view["status"]["kind"] == "custom" and view["held_total"] == 2
    assert "2 of your settings differ" in view["status"]["text"]


def test_s10_a_lossy_layer_switched_on_by_hand_is_outside_quality_but_a_lossless_one_is_not(members, monkeypatch):
    F.apply_profile("quality")
    monkeypatch.setenv("CHEAPER_LAYER_BUDGET", "on")
    view = F.describe()["profile"]
    assert [o["id"] for o in view["outside"]] == ["budget"] and view["status"]["kind"] == "custom"
    monkeypatch.delenv("CHEAPER_LAYER_BUDGET")
    F.set_state("hoist", "shadow")                             # hoist is lossless: held (it is a member), not outside
    view = F.describe()["profile"]
    assert view["outside_total"] == 0 and [h["id"] for h in view["held"]] == ["hoist"]


def test_s10_the_kill_switch_pauses_the_status_and_drops_held_and_outside(members, monkeypatch):
    F.apply_profile("balanced")
    F.set_state("hoist", "off")
    monkeypatch.setenv(F.KILL_ENV, "1")
    d = F.describe()
    assert d["profile"]["status"]["kind"] == "paused" and d["profile"]["kill_switch"] is True and d["kill_switch"] is True
    assert d["profile"]["held"] == [] and d["profile"]["status"]["action"] is None
    ok, err, info = F.apply_profile("speed")                    # accepted, as set_state is, and reported as paused
    assert (ok, err) == (True, None) and info["kill_switch"] is True and info["profile"]["status"]["kind"] == "paused"


def test_s10_the_default_state_is_never_custom_and_the_listing_row_shape_only_grew():
    d = F.describe()
    assert d["profile"]["status"]["kind"] == "default" and d["profile"]["selected"]["source"] == "default"
    need = {"id", "label", "group", "summary", "states", "default", "state", "source", "env", "live", "wired",
            "editable", "locked_by", "proof", "docs", "tier", "profile_state"}
    assert all(need == set(r) for r in d["features"])
    assert all(r["tier"] is None for r in d["features"])


# --- S11: the owner's auto-apply switch -------------------------------------------------------------------------

def test_s11_with_auto_apply_off_a_never_chosen_install_switches_nothing(members):
    assert P.AUTO_APPLY_DEFAULT_BALANCED is False
    assert layer_kit.layer_mode("hoist") == "off" and F.effective_env(os.environ) is os.environ
    view = F.describe()["profile"]
    assert view["status"]["kind"] == "default" and view["pending"]["add"] == 3 and view["applied"]["on"] == 0
    assert view["status"]["action"] == {"kind": "apply", "profile": "balanced", "label": "Apply"}


def test_s11_with_auto_apply_on_a_never_chosen_install_gets_the_balanced_table_live(members, monkeypatch):
    monkeypatch.setattr(P, "AUTO_APPLY_DEFAULT_BALANCED", True)
    assert layer_kit.layer_mode("hoist") == "on" and layer_kit.layer_mode("delta") == "on"
    view = F.describe()["profile"]
    assert view["selected"]["source"] == "default" and view["applied"]["on"] == 3 and view["status"]["kind"] == "default"
    assert view["pending"] == {"add": 0, "change": 0, "remove": 0}
    F.set_state("hoist", "off")                                  # an explicit choice still wins over the default
    assert layer_kit.layer_mode("hoist") == "off"


# --- S12: the old cache reset still reloads, and the TTL still applies ---------------------------------------------

def test_s12_the_four_key_cache_reset_still_forces_a_reload(store, monkeypatch, members):
    monkeypatch.setattr(F, "CACHE_TTL_S", 3600.0)
    assert layer_kit.layer_mode("hoist") == "off"
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(json.dumps({"version": 1, "overrides": {"hoist": "on"}}))
    assert layer_kit.layer_mode("hoist") == "off"                               # still inside the TTL: cached
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)
    assert layer_kit.layer_mode("hoist") == "on"


def test_s12_an_edit_by_another_process_is_seen_after_the_ttl_including_a_profile(store, monkeypatch, members):
    monkeypatch.setattr(F, "CACHE_TTL_S", 0.05)
    assert layer_kit.layer_mode("hoist") == "off"
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(json.dumps({"version": 1, "overrides": {}, "profile": {
        "id": "balanced", "applied_at": 1, "table_rev": "x", "members": {"hoist": "on"}}}))
    time.sleep(0.12)
    assert layer_kit.layer_mode("hoist") == "on"


def test_the_overlay_is_computed_on_reload_not_per_request(store, members, monkeypatch):
    F.apply_profile("balanced")
    calls = []
    real = F._effective_members
    monkeypatch.setattr(F, "_effective_members", lambda s: (calls.append(1), real(s))[1])
    monkeypatch.setattr(F, "CACHE_TTL_S", 3600.0)
    for _ in range(50):
        layer_kit.layer_mode("hoist")
    assert len(calls) <= 1


# --- the rule never takes the listing down, and a tripped breaker is visible ------------------------------------------

def test_t11_a_view_that_raises_never_fails_the_listing(members, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("x")

    monkeypatch.setattr(F._profiles, "build_view", boom)
    d = F.describe()
    assert len(d["features"]) == len(F.FEATURES) >= 300           # every row is still listed
    assert d["profile"] == {"version": 1, "error": "profile view unavailable: RuntimeError"}
    assert d["kill_switch"] is False and d["store"]["error"] is None


def test_t13_the_listing_shows_a_member_the_breaker_switched_off_as_skipped(members):
    # The breaker only wraps the catalog code layers that run through layer_catalog.call_layer (the layers invoked
    # directly, hoist and delta among them, never reach it), so the member used here is the catalog code layer.
    import layer_timing
    code = members["code"]
    F.apply_profile("balanced")
    layer_timing.TIMING.reset()
    try:
        assert F.describe()["profile"]["skipped"] == []                      # nothing tripped yet
        for _ in range(layer_timing.STRIKES):                                # three over-budget calls trip the real breaker
            layer_timing.TIMING.record(code, layer_timing.DEFAULT_BUDGET_MS + 500.0, env={})
        assert layer_timing.TIMING.allow(code) is False                      # the real call path would now skip it
        d = F.describe()
        p = d["profile"]
        assert [s["id"] for s in p["skipped"]] == [code] and p["skipped_total"] == 1 and p["skipped"][0]["off_for_s"] > 0
        assert "1 feature is paused for a few minutes because it was too slow" in p["status"]["text"]
        row = next(r for r in d["features"] if r["id"] == code)
        assert row["state"] == "on" and row["source"] == "profile"           # the setting is unchanged; the pause is temporary
    finally:
        layer_timing.TIMING.reset()
    assert F.describe()["profile"]["skipped"] == []


# --- spec 002 T073: the profile is paused and brought back (contracts/profile-and-build.md "Profile switch") --------


def view():
    return F.describe()["profile"]


def reread():
    """What a restarted gateway sees: nothing cached, only the file."""
    F._CACHE.clear()
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)


def stored(path, **keys):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": 1, "overrides": {}, **keys}))


OLD_PROFILE = {"id": "speed", "applied_at": 1, "table_rev": "x", "members": {"budget": "on"}}


def test_t073_choosing_a_profile_remembers_it_and_is_not_off(store, members):
    assert F.switch_profile({"profile": "speed"})[:2] == (True, None)
    d = doc(store)
    assert (d["profile"]["id"], d["last_profile"], d["profile_off"]) == ("speed", "speed", False)
    assert (view()["enabled"], view()["last"]) == (True, "speed")


def test_t073_off_stops_the_profile_keeps_the_choice_and_on_brings_it_back_after_a_restart(store, members):
    F.switch_profile({"profile": "speed"})
    ok, err, info = F.switch_profile({"enabled": False})
    assert (ok, err) == (True, None) and info["changed"] == {"on": 0, "shadow": 0, "released": 1}
    d = doc(store)
    assert "profile" not in d and d["last_profile"] == "speed" and d["profile_off"] is True
    assert layer_kit.layer_mode("budget") == "off" and F.effective_env(os.environ) is os.environ
    reread()
    p = view()
    assert (p["enabled"], p["last"], p["switched_on"]) == (False, "speed", 0)
    assert p["status"] == {"kind": "default", "text": F.OFF_STATUS, "action": None}
    assert p["selected"]["source"] == "default"                                    # existing fields keep their meaning
    ok, err, info = F.switch_profile({"enabled": True})
    assert (ok, err) == (True, None) and info["changed"]["on"] == 1
    assert info["previous"] == {"id": None, "source": "default"}
    d = doc(store)
    assert d["profile"]["id"] == "speed" and d["profile_off"] is False
    assert layer_kit.layer_mode("budget") == "on" and (view()["enabled"], view()["switched_on"]) == (True, 1)


def test_t073_on_with_no_earlier_choice_applies_balanced(store, members):
    assert F.switch_profile({"enabled": True})[:2] == (True, None)
    assert doc(store)["profile"]["id"] == "balanced" and doc(store)["last_profile"] == "balanced"
    assert layer_kit.layer_mode("hoist") == "on" and view()["switched_on"] == 3


def test_t073_off_before_any_choice_is_recorded_and_names_no_last_profile(store, members):
    assert F.switch_profile({"enabled": False})[:2] == (True, None)
    assert doc(store)["profile_off"] is True and "last_profile" not in doc(store)
    assert (view()["enabled"], view()["last"]) == (False, None)


@pytest.mark.parametrize("enabled", [True, False])
def test_t073_asking_for_the_state_already_in_force_writes_nothing(store, members, enabled):
    F.switch_profile({"profile": "quality"})
    F.switch_profile({"enabled": enabled})
    before = (store.stat().st_mtime_ns, store.read_bytes())
    ok, err, info = F.switch_profile({"enabled": enabled})
    assert (ok, err) == (True, None) and info["changed"] == {"on": 0, "shadow": 0, "released": 0}
    assert (store.stat().st_mtime_ns, store.read_bytes()) == before


def test_t073_null_forgets_the_choice_and_the_pause(store, members):
    F.switch_profile({"profile": "speed"})
    F.switch_profile({"enabled": False})
    assert F.switch_profile({"profile": None})[:2] == (True, None)
    assert sorted(doc(store)) == ["overrides", "updated_at", "version"]
    assert (view()["enabled"], view()["last"]) == (False, None) and view()["status"]["text"] != F.OFF_STATUS


@pytest.mark.parametrize("body", [
    {"profile": "speed", "enabled": True}, {"profile": None, "enabled": False}, {}, {"state": "on"}, [], "speed", None,
    {"enabled": "true"}, {"enabled": 1}, {"enabled": 0}, {"enabled": None},
])
def test_t073_both_keys_neither_or_another_type_is_refused_and_writes_nothing(store, members, body):
    assert F.switch_profile(body) == (False, "bad_json", None)
    assert not store.exists()


def test_t073_an_unknown_profile_in_the_body_is_still_bad_profile(store):
    assert F.switch_profile({"profile": "turbo"}) == (False, "bad_profile", None)
    assert not store.exists()


def test_t073_an_older_store_file_with_only_a_profile_is_on_and_comes_back_after_off(store, members):
    stored(store, profile=OLD_PROFILE)
    assert (view()["enabled"], view()["last"]) == (True, "speed")
    F.switch_profile({"enabled": False})
    assert doc(store)["last_profile"] == "speed"
    F.switch_profile({"enabled": True})
    assert doc(store)["profile"]["id"] == "speed"


def test_t073_an_older_store_file_with_no_profile_is_off_with_no_last_choice(store, members):
    stored(store)
    assert (view()["enabled"], view()["last"]) == (False, None)


def test_t073_a_profile_an_older_build_applied_after_the_pause_wins(store, members):
    stored(store, profile=OLD_PROFILE, profile_off=True, last_profile="quality")
    assert (view()["enabled"], view()["last"]) == (True, "speed") and layer_kit.layer_mode("budget") == "on"


@pytest.mark.parametrize("keys", [{"last_profile": "turbo"}, {"last_profile": ["speed"]}, {"profile_off": "yes"}])
def test_t073_garbage_in_the_new_keys_is_ignored_and_the_file_stays_usable(store, members, keys):
    stored(store, **keys)
    d = F.describe()
    assert d["store"]["error"] is None and (d["profile"]["enabled"], d["profile"]["last"]) == (False, None)
    F.switch_profile({"enabled": True})
    assert doc(store)["profile"]["id"] == "balanced"


def test_t073_a_single_toggle_keeps_the_pause_and_the_last_choice(store, members):
    F.switch_profile({"profile": "quality"})
    F.switch_profile({"enabled": False})
    F.set_state("budget", "shadow")
    F.clear_state("budget")
    assert doc(store)["profile_off"] is True and doc(store)["last_profile"] == "quality"


def test_t073_hand_set_switches_survive_off_and_on_and_are_named(store, members, monkeypatch):
    F.switch_profile({"profile": "balanced"})
    F.set_state("budget", "on")
    F.set_state("delta", "off")
    monkeypatch.setenv(F.BY_ID["prefetch"].env, "shadow")                      # watching is not "switched on"
    named = [F.BY_ID["budget"].label]
    assert view()["by_hand"] == named
    for enabled in (False, True):
        F.switch_profile({"enabled": enabled})
        assert doc(store)["overrides"] == {"budget": "on", "delta": "off"}
        assert layer_kit.layer_mode("budget") == "on" and layer_kit.layer_mode("delta") == "off"
        assert view()["by_hand"] == named


def test_t073_an_environment_on_is_named_and_the_profile_does_not_count_it(store, members, monkeypatch):
    F.switch_profile({"profile": "balanced"})
    monkeypatch.setenv("CHEAPER_LAYER_HOIST", "on")
    p = view()
    assert p["by_hand"] == [F.BY_ID["hoist"].label] and p["switched_on"] == 2 and p["why_none"] is None


def thirteen():
    flags = {f["id"]: f for f in F._profile_features()}
    ids = [n for n in sorted(F.BY_ID) if F.BY_ID[n].live and F.BY_ID[n].wired and {"off", "on"} <= set(F.BY_ID[n].states)
           and not flags[n]["seam"] and not flags[n]["observer"] and n not in P.RESTART_ONLY][:13]
    assert len(ids) == 13
    return ids


def test_t073_thirteen_kept_features_give_twelve_on_and_one_name_that_did_not_fit(store, monkeypatch):
    ids = thirteen()
    table, classes = table_with(safe=ids)
    monkeypatch.setattr(F, "PROFILE_TABLE", table)
    monkeypatch.setattr(F, "_layer_class", type("LC", (), {"CLASS": classes}))
    assert len(table.capped["balanced"]) == 1
    name = [F.BY_ID[table.capped["balanced"][0]].label]
    assert view()["not_fitting"] == name                                     # before any choice: what Balanced would hold
    F.switch_profile({"enabled": True})
    p = view()
    assert p["switched_on"] == 12 and p["not_fitting"] == name and p["why_none"] is None
    F.switch_profile({"enabled": False})
    assert view()["not_fitting"] == name


def test_t073_why_none_says_the_true_reason(store, members, monkeypatch):
    assert view()["why_none"] == F.WHY_OFF
    F.switch_profile({"enabled": True})
    assert view()["why_none"] is None
    for name in ("hoist", "delta", members["code"]):
        F.set_state(name, "off")
    assert (view()["switched_on"], view()["why_none"]) == (0, F.WHY_OWN_SETTINGS)
    monkeypatch.setenv(F.KILL_ENV, "1")
    assert view()["why_none"] == P.COPY["status_paused"]


def test_t073_with_nothing_measured_it_says_so_on_and_off(store):
    assert view()["why_none"] == F.WHY_NO_EVIDENCE
    F.switch_profile({"enabled": True})
    assert (view()["enabled"], view()["switched_on"], view()["why_none"]) == (True, 0, F.WHY_NO_EVIDENCE)


def test_t073_a_table_that_grew_says_it_is_not_applied_yet(store, members, monkeypatch):
    monkeypatch.setattr(F, "PROFILE_TABLE", table_with()[0])
    F.switch_profile({"enabled": True})                                      # chosen while nothing qualified
    monkeypatch.setattr(F, "PROFILE_TABLE", members["table"])
    F.switch_profile({"enabled": True})                                      # already on: applies nothing by itself
    assert layer_kit.layer_mode("hoist") == "off" and view()["why_none"] == F.WHY_NOT_APPLIED


def test_t073_on_leaves_a_locked_feature_out_and_it_is_not_named_as_on(store, members):
    Path(F.SCORECARD_DATA).write_text(json.dumps(
        {"rows": [{"feature": "hoist", "dimensions": [{"id": 2, "state": "fail"}], "locked": True}]}))
    F.set_state("delta", "shadow")
    stored_doc = doc(store)
    stored_doc["overrides"]["hoist"] = "on"                                  # chosen before the lock
    store.write_text(json.dumps(stored_doc))
    F.switch_profile({"enabled": True})
    assert "hoist" not in doc(store)["profile"]["members"]
    assert F.BY_ID["hoist"].label not in view()["by_hand"]


def test_t073_with_auto_apply_on_a_pause_still_switches_nothing(store, members, monkeypatch):
    monkeypatch.setattr(P, "AUTO_APPLY_DEFAULT_BALANCED", True)
    assert (view()["enabled"], view()["switched_on"]) == (True, 3)
    F.switch_profile({"enabled": False})
    assert layer_kit.layer_mode("hoist") == "off" and (view()["enabled"], view()["switched_on"]) == (False, 0)
    F.switch_profile({"profile": None})
    assert layer_kit.layer_mode("hoist") == "on"
