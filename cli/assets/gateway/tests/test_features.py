"""features.py: the registry and the runtime override store behind the Features tab.

What these pin: a switch really changes `layer_kit.layer_mode` on the NEXT call (the one hook
that makes it live); the environment kill switch can never be overridden; a bad store file means
no overrides, never an error; only live, wired features can be written; the file is atomic and
private; and the registry cannot drift from the code it describes (env names, wiring, docs).
"""

import json
import os
import stat
import sys
import threading
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import features as F  # noqa: E402
import layer_kit  # noqa: E402

REPO = Path(__file__).resolve().parents[4]
LIVE = {"hoist", "delta", "budget", "prefetch"}


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    p = tmp_path / "home" / "features.json"
    monkeypatch.setenv(F.STORE_ENV, str(p))
    for k in list(os.environ):
        if k.startswith("CHEAPER_LAYER") or k in ("ROUTER_GROK_EFFORT_ROUTING", "ROUTER_META_FALLBACK"):
            monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(F, "CACHE_TTL_S", 0.0)       # every read sees the file as it is now
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)
    return p


def listing():
    return {f["id"]: f for f in F.describe()["features"]}


# --- the registry cannot drift from the code ------------------------------------------------

def test_ids_are_unique_and_every_mode_feature_uses_layer_kits_env_name():
    ids = [f.id for f in F.FEATURES]
    assert len(ids) == len(set(ids)) >= 10
    for f in F.FEATURES:
        if f.states == F.MODES:
            assert f.id in layer_kit.LAYERS, f.id
            assert f.env == layer_kit.ENV_PREFIX + f.id.upper(), f.id
    # and every layer layer_kit knows has a switch
    assert {f.id for f in F.FEATURES if f.states == F.MODES} == set(layer_kit.LAYERS)


def test_exactly_the_four_called_layers_are_live_and_the_libraries_are_not_wired():
    assert {f.id for f in F.FEATURES if f.live and f.wired} == LIVE
    assert {f.id for f in F.FEATURES if not f.wired} == {"cascade", "decompose", "max_tokens_adapt"}
    assert {f.id for f in F.FEATURES if f.wired and not f.live} == {
        "trim", "terminate_shadow", "grok_effort", "meta_fallback"}


def test_every_doc_path_in_the_registry_exists():
    for f in F.FEATURES:
        assert (REPO / f.docs).is_file(), f"{f.id}: {f.docs}"


def test_the_registry_makes_no_free_or_paid_claim():
    assert all(f.tier is None for f in F.FEATURES)       # the billing contract is web's


def test_every_feature_defaults_off():
    assert all(f.default == "off" for f in F.FEATURES)
    assert all(f["state"] == "off" and f["source"] == "default" for f in listing().values())


# --- the hook: a switch changes the next request ------------------------------------------

def test_a_switch_changes_layer_mode_with_no_environment_argument():
    assert layer_kit.layer_mode("hoist") == "off"
    assert F.set_state("hoist", "shadow") == (True, None)
    assert layer_kit.layer_mode("hoist") == "shadow"
    assert F.set_state("hoist", "on") == (True, None)
    assert layer_kit.layer_mode("hoist") == "on"
    assert layer_kit.layer_mode("delta") == "off"        # others untouched
    assert F.clear_state("hoist") == (True, None)
    assert layer_kit.layer_mode("hoist") == "off"


def test_the_override_beats_the_environment_and_clearing_returns_to_it(monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_DELTA", "shadow")
    assert layer_kit.layer_mode("delta") == "shadow"
    F.set_state("delta", "on")
    assert layer_kit.layer_mode("delta") == "on" and listing()["delta"]["source"] == "override"
    F.clear_state("delta")
    assert layer_kit.layer_mode("delta") == "shadow" and listing()["delta"]["source"] == "env"


def test_an_explicit_environment_argument_still_wins_over_the_store():
    F.set_state("hoist", "on")
    assert layer_kit.layer_mode("hoist", None, {}) == "off"      # a caller's own env is respected


def test_the_kill_switch_always_wins(monkeypatch):
    F.set_state("hoist", "on")
    monkeypatch.setenv(F.KILL_ENV, "1")
    assert layer_kit.layer_mode("hoist") == "off"
    row = listing()["hoist"]
    assert row["locked_by"] == F.KILL_ENV and row["editable"] is False and row["state"] == "off"


def test_the_per_request_kill_header_still_wins():
    F.set_state("hoist", "on")
    assert layer_kit.layer_mode("hoist", {"x-cheaper-layers-off": "hoist"}) == "off"
    assert layer_kit.layer_mode("hoist", {"x-cheaper-layers-off": "all"}) == "off"
    assert layer_kit.layer_mode("hoist", {}) == "on"


def test_the_overlay_never_mutates_the_process_environment():
    before = dict(os.environ)
    F.set_state("hoist", "on")
    F.effective_env().get("CHEAPER_LAYER_HOIST")
    assert dict(os.environ) == before


# --- what may be written ----------------------------------------------------------------------

@pytest.mark.parametrize("fid,state,err", [
    ("nope", "on", "unknown_feature"),
    ("hoist", "maybe", "bad_state"),
    ("hoist", "", "bad_state"),
    ("hoist", None, "bad_state"),
    ("trim", "on", "needs_restart"),
    ("grok_effort", "on", "needs_restart"),
    ("cascade", "on", "not_wired"),
    ("decompose", "shadow", "not_wired"),
    ("max_tokens_adapt", "shadow", "not_wired"),
])
def test_refusals_carry_a_reason_and_write_nothing(store, fid, state, err):
    assert F.set_state(fid, state) == (False, err)
    assert not store.exists()


def test_shadow_is_not_a_state_of_an_on_off_feature():
    assert "shadow" not in F.BY_ID["trim"].states
    assert F.set_state("trim", "shadow") == (False, "needs_restart")   # restart check comes first


def test_the_file_is_private_atomic_and_leaves_no_temp_file(store):
    F.set_state("hoist", "shadow")
    assert stat.S_IMODE(store.stat().st_mode) == 0o600
    assert stat.S_IMODE(store.parent.stat().st_mode) == 0o700
    assert [p.name for p in store.parent.iterdir()] == ["features.json"]
    doc = json.loads(store.read_text())
    assert doc["version"] == F.STORE_VERSION and doc["overrides"] == {"hoist": "shadow"}


def test_an_unwritable_store_is_reported_not_raised(tmp_path, monkeypatch):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setenv(F.STORE_ENV, str(blocker / "sub" / "features.json"))
    assert F.set_state("hoist", "on") == (False, "store_unwritable")
    assert layer_kit.layer_mode("hoist") == "off"


def test_concurrent_writers_all_land(store):
    names = ["hoist", "delta", "budget", "prefetch"]
    threads = [threading.Thread(target=F.set_state, args=(n, "shadow")) for n in names * 5]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert json.loads(store.read_text())["overrides"] == {n: "shadow" for n in names}


# --- a bad store is no overrides, never an error ---------------------------------------------

@pytest.mark.parametrize("content,needle", [
    ("{not json", "not valid JSON"),
    (json.dumps({"version": 99, "overrides": {"hoist": "on"}}), "unknown version"),
    (json.dumps({"version": 1, "overrides": ["hoist"]}), "no overrides object"),
    (json.dumps([1, 2]), "unknown version"),
])
def test_a_bad_store_means_no_overrides_and_says_so(store, content, needle):
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(content)
    assert layer_kit.layer_mode("hoist") == "off"
    d = F.describe()
    assert needle in d["store"]["error"]
    assert all(f["state"] == "off" for f in d["features"])


def test_entries_that_are_invalid_today_are_dropped_not_obeyed(store):
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(json.dumps({"version": 1, "overrides": {
        "hoist": "bogus", "cascade": "on", "trim": "on", "ghost": "on", "delta": "shadow"}}))
    assert layer_kit.layer_mode("hoist") == "off"
    assert layer_kit.layer_mode("cascade") == "off"
    assert layer_kit.layer_mode("delta") == "shadow"
    assert F.load_overrides(fresh=True)[0] == {"delta": "shadow"}


def test_the_hook_never_raises_when_features_breaks(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("store exploded")
    monkeypatch.setenv("CHEAPER_LAYER_HOIST", "shadow")
    monkeypatch.setattr(F, "effective_env", boom)
    assert layer_kit.layer_mode("hoist") == "shadow"          # the plain environment, not a crash


def test_an_edit_by_another_process_is_seen_after_the_cache_ttl(store, monkeypatch):
    monkeypatch.setattr(F, "CACHE_TTL_S", 0.05)
    assert layer_kit.layer_mode("hoist") == "off"
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(json.dumps({"version": 1, "overrides": {"hoist": "on"}}))
    import time
    time.sleep(0.12)
    assert layer_kit.layer_mode("hoist") == "on"


# --- the listing ------------------------------------------------------------------------------

def test_the_listing_is_one_entry_per_feature_with_the_fields_the_ui_reads():
    rows = F.describe()["features"]
    assert [r["id"] for r in rows] == [f.id for f in F.FEATURES]
    need = {"id", "label", "group", "summary", "states", "default", "state", "source", "env",
            "live", "wired", "editable", "locked_by", "proof", "docs", "tier"}
    assert all(need <= set(r) for r in rows)
    assert {r["id"] for r in rows if r["editable"]} == LIVE


def test_a_restart_only_feature_shows_the_state_it_started_with_and_is_not_editable(monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_TRIM", "1")
    monkeypatch.setenv("ROUTER_GROK_EFFORT_ROUTING", "true")
    rows = listing()
    assert rows["trim"]["state"] == "on" and rows["trim"]["source"] == "env"
    assert rows["trim"]["editable"] is False and rows["trim"]["live"] is False
    assert rows["grok_effort"]["state"] == "on"
    assert rows["meta_fallback"]["state"] == "off"


def test_every_row_says_what_is_proven():
    for r in F.describe()["features"]:
        assert len(r["summary"]) > 30 and len(r["proof"]) > 20, r["id"]


# --- max_tokens_adapt: a shadow-only library row ------------------------------------------------

def test_max_tokens_adapt_is_a_shadow_only_unwired_row_that_cannot_be_switched():
    f = F.BY_ID["max_tokens_adapt"]
    assert f.states == F.SHADOW_ONLY == ("off", "shadow") and f.wired is False
    assert f.env == layer_kit.ENV_PREFIX + "MAX_TOKENS_ADAPT" and f.default == "off"
    assert "max_tokens_adapt" not in layer_kit.LAYERS          # registration is the wiring PR's
    assert listing()["max_tokens_adapt"]["editable"] is False
    assert F.set_state("max_tokens_adapt", "off") == (False, "not_wired")


@pytest.mark.parametrize("raw,state", [("", "off"), ("off", "off"), ("shadow", "shadow"),
                                       ("on", "shadow"), (" Shadow ", "shadow"), ("typo", "off")])
def test_the_listing_shows_the_state_the_layer_would_run_in(monkeypatch, raw, state):
    monkeypatch.setenv("CHEAPER_LAYER_MAX_TOKENS_ADAPT", raw)
    assert listing()["max_tokens_adapt"]["state"] == state


def test_the_global_kill_switch_shows_a_shadow_only_feature_as_off(monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_MAX_TOKENS_ADAPT", "shadow")
    assert listing()["max_tokens_adapt"]["state"] == "shadow"
    monkeypatch.setenv(F.KILL_ENV, "1")
    assert listing()["max_tokens_adapt"]["state"] == "off"
