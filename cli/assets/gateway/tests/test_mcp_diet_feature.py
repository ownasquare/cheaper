"""The `mcp_diet` switch (spec 015 FR-001): off by default, three states, plugin-side, in no savings profile, the
gateway listing and the plugin hook read it the same way, and its text says what `on` does."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import features as F  # noqa: E402
import layer_kit  # noqa: E402

HOOK = Path(__file__).resolve().parents[2] / "plugin" / "hooks" / "thrift.js"
ENV = "CHEAPER_MCP_DIET"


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
    return {f["id"]: f for f in F.describe()["features"]}["mcp_diet"]


def hook_mode(store):
    node = shutil.which("node")
    assert node, "node is needed to run the plugin hook"
    env = dict(os.environ, CHEAPER_FEATURES_FILE=str(store))
    out = subprocess.run([node, "-e", "process.stdout.write(require(process.argv[1]).mcpDietMode())", str(HOOK)],
                         env=env, capture_output=True, text=True, timeout=30, check=True)
    return out.stdout


def test_the_row_is_off_by_default_plugin_side_and_editable():
    f = F.BY_ID["mcp_diet"]
    assert (f.default, f.states, f.env, f.live, f.wired, f.group) == ("off", F.MODES, ENV, True, True, "Observation")
    assert "mcp_diet" in F.CLIENT_SIDE and "mcp_diet" not in layer_kit.LAYERS
    assert (row()["state"], row()["editable"], row()["locked_by"]) == ("off", True, None)
    assert len(f.summary) <= 400 and len(f.proof) <= 600
    for part in ("settings.local.json", "0.5.17", "No saving measured"):
        assert part in f.proof


def test_no_savings_profile_may_switch_it_on():
    assert F.PROFILE_TABLE.members, "non-vacuity"
    for name, members in F.PROFILE_TABLE.members.items():
        assert "mcp_diet" not in members
        assert F._effective_members({"id": name, "members": {"mcp_diet": "on"}}) == {}


def test_the_listing_and_the_hook_agree_on_every_state(store):
    assert hook_mode(store) == "off"
    for state in ("shadow", "on", "off"):
        assert F.set_state("mcp_diet", state) == (True, None)
        assert (row()["state"], hook_mode(store)) == (state, state)


def test_the_environment_and_the_kill_switch(store, monkeypatch):
    for value, want in (("on", "on"), ("shadow", "shadow"), ("ON", "on"), ("yes", "off"), ("", "off")):
        monkeypatch.setenv(ENV, value)
        assert (row()["state"], hook_mode(store)) == (want, want), value
    monkeypatch.setenv(ENV, "on")
    monkeypatch.setenv(F.KILL_ENV, "1")
    assert (row()["state"], row()["locked_by"], hook_mode(store)) == ("off", F.KILL_ENV, "off")


def test_the_text_names_the_file_and_that_the_model_cannot_call_the_servers():
    f = F.BY_ID["mcp_diet"]
    assert "settings file" in f.summary and "cannot call" in f.summary
    assert ".claude/settings.local.json" in f.proof and "cheaper mcp restore" in f.proof
    assert F.BY_ID["rule_diet"].env == "CHEAPER_RULE_DIET", "the rule diet row is unchanged"
