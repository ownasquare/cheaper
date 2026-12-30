"""The `rule_compact` switch (spec 014 FR-001, T008): on by default, plugin-side, in no savings profile, and the gateway
listing and the guard (which the hook and the CLI both use) read it the same way. Temporary homes only."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import features as F  # noqa: E402
import layer_kit  # noqa: E402

GUARD = Path(__file__).resolve().parents[2] / "plugin" / "hooks" / "rule_guard.js"
ENV = "CHEAPER_RULE_COMPACT"
ID = "rule_compact"


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    p = tmp_path / "home" / "features.json"
    monkeypatch.setenv(F.STORE_ENV, str(p))
    monkeypatch.delenv(ENV, raising=False)
    monkeypatch.delenv(F.KILL_ENV, raising=False)
    monkeypatch.setattr(F, "CACHE_TTL_S", 0.0)
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)
    return p


def row():
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)
    return {f["id"]: f for f in F.describe()["features"]}[ID]


def guard_state(store):
    """What the installed guard answers with its shipped default; thrift.js and rule_watch.js call this same function."""
    node = shutil.which("node")
    assert node, "node is needed to run the guard"
    code = ("const g=require(process.argv[1]);"
            "process.stdout.write(g.stateOf('rule_compact',process.env,g.DEFAULT)?'on':'off')")
    env = dict(os.environ, CHEAPER_FEATURES_FILE=str(store))
    return subprocess.run([node, "-e", code, str(GUARD)], env=env, capture_output=True, text=True, timeout=30,
                          check=True).stdout


def both(store):
    return row()["state"], guard_state(store)


def test_the_row_is_on_by_default_plugin_side_and_says_what_it_does():
    f = F.BY_ID[ID]
    assert (f.default, f.states, f.env, f.live, f.wired, f.group) == ("on", F.SWITCH, ENV, True, True, "Observation")
    assert ID in F.CLIENT_SIDE and ID not in layer_kit.LAYERS
    assert (row()["state"], row()["source"], row()["editable"]) == ("on", "default", True)
    assert len(f.summary) <= 400 and len(f.proof) <= 600
    for part in ("your own tokens", "settings file", "Claude Code"):
        assert part in f.summary
    assert "was not measured" in f.proof and "no saving" in f.proof


def test_the_features_tab_shows_the_whole_text_and_hides_none_of_it():
    """The tab moves a sentence that names a file or a variable into a collapsed part, so the text holds none."""
    page = (Path(__file__).resolve().parents[1] / "app" / "dashboard.html").read_text(encoding="utf-8")
    found = re.findall(r"var TECH_RE = /(.+)/;", page)
    assert len(found) == 1, "the tab's rule was found"
    hidden = re.compile(found[0])
    assert hidden.search("your CLAUDE.md"), "non-vacuity: the rule reads as it does in the page"
    f = F.BY_ID[ID]
    assert not hidden.search(f.summary) and not hidden.search(f.proof)


def test_a_new_user_and_a_blank_variable_read_on(store, monkeypatch):
    assert both(store) == ("on", "on")
    for blank in ("", "  "):
        monkeypatch.setenv(ENV, blank)
        assert (both(store), row()["source"]) == (("on", "on"), "default"), repr(blank)


def test_off_by_choice_by_variable_by_kill_switch_and_under_quality(store, monkeypatch):
    for value, want in (("0", "off"), ("maybe", "off"), ("1", "on"), ("YES", "on")):
        monkeypatch.setenv(ENV, value)
        assert both(store) == (want, want), value
    monkeypatch.setenv(F.KILL_ENV, "1")
    assert both(store) == ("off", "off")
    monkeypatch.delenv(F.KILL_ENV)
    monkeypatch.delenv(ENV)
    assert F.set_state(ID, "off") == (True, None)
    assert both(store) == ("off", "off")
    store.write_text(json.dumps({"version": 1, "overrides": {}, "profile": {"id": "quality", "members": {}}}))
    assert both(store) == ("off", "off")
    monkeypatch.setenv(ENV, "")
    assert both(store) == ("off", "off"), "a blank variable does not beat Quality"


def test_an_unreadable_store_is_off_also_with_a_blank_variable(store, monkeypatch):
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text("{not json")
    assert both(store) == ("off", "off")
    monkeypatch.setenv(ENV, "")
    assert both(store) == ("off", "off")


def test_a_store_that_cannot_be_used_beats_the_variable(store, monkeypatch):
    store.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv(ENV, "1")
    for body in (b"{not json", b"null", b'{"version":2,"overrides":{}}', b'{"version":1,"overrides":[]}',
                 b'{"version":1,"overrides":{},"x":"\xff"}'):
        store.write_bytes(body)
        assert both(store) == ("off", "off"), body
    # Only this switch's own entry is wrong: the file is usable, and the variable stands.
    store.write_text(json.dumps({"version": 1, "overrides": {ID: "maybe"}}))
    assert both(store) == ("on", "on")


def test_no_savings_profile_may_switch_it_on():
    assert F.PROFILE_TABLE.members, "non-vacuity"
    for name, members in F.PROFILE_TABLE.members.items():
        assert ID not in members
        assert F._effective_members({"id": name, "members": {ID: "on"}}) == {}


def test_a_blank_variable_still_reads_off_for_another_switch(monkeypatch):
    monkeypatch.setenv("CHEAPER_IDLE_ADVISOR", "")
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)
    assert {f["id"]: f for f in F.describe()["features"]}["idle_thread_advisor"]["state"] == "off"
