"""The four spec 011 switches (FR-001): off by default, two states, plugin-side, in no savings profile, and the
plugin hook reads the same store the gateway writes. Spec: specs/011-spend-notices/."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import features as F  # noqa: E402

HOOK = Path(__file__).resolve().parents[2] / "plugin" / "hooks" / "thrift.js"
ENVS = {"recon_notice": "CHEAPER_RECON_NOTICE", "full_read_notice": "CHEAPER_FULL_READ_NOTICE",
        "parallel_sessions_notice": "CHEAPER_PARALLEL_NOTICE", "plan_gate": "CHEAPER_PLAN_GATE"}


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    p = tmp_path / "home" / "features.json"
    monkeypatch.setenv(F.STORE_ENV, str(p))
    for k in list(ENVS.values()) + [F.KILL_ENV]:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(F, "CACHE_TTL_S", 0.0)
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)
    return p


def test_each_switch_is_off_by_default_plugin_side_and_editable():
    listing = {f["id"]: f for f in F.describe()["features"]}
    for fid, env in ENVS.items():
        f = F.BY_ID[fid]
        assert (f.default, f.states, f.env, f.live, f.wired, f.group) == ("off", F.SWITCH, env, True, True, "Observation")
        assert fid in F.CLIENT_SIDE
        assert listing[fid]["state"] == "off"
        assert len(f.summary) <= 400 and len(f.proof) <= 600
        assert "0.5.10" in f.proof


def test_no_savings_profile_may_switch_one_on():
    # The committed profile table can hold no member at all, so also check why: a profile only admits classified
    # layers, and a stored profile that claims one of these is dropped.
    table = F.PROFILE_TABLE.members
    assert table and F._layer_class.CLASS, "non-vacuity"
    assert not (set(F._layer_class.CLASS) & set(ENVS))
    for name, members in table.items():
        assert not (set(members) & set(ENVS))
        assert F._effective_members({"id": name, "members": {fid: "on" for fid in ENVS}}) == {}


def test_set_state_on_is_seen_by_the_plugin_hook(store):
    node = shutil.which("node")
    assert node, "node is needed to run the plugin hook"
    script = "process.stdout.write(JSON.stringify(require(process.argv[1]).switches()))"

    def seen():
        env = {k: v for k, v in os.environ.items() if k not in ENVS.values()}
        env["CHEAPER_FEATURES_FILE"] = str(store)
        out = subprocess.run([node, "-e", script, str(HOOK)], env=env, capture_output=True, text=True, timeout=30,
                             check=True).stdout
        return json.loads(out)

    assert seen() == {**{fid: False for fid in ENVS}, "block_handover": False}
    for fid in ENVS:
        assert F.set_state(fid, "on") == (True, None)
    assert seen() == {**{fid: True for fid in ENVS}, "block_handover": False}
    assert F.set_state("plan_gate", "off") == (True, None)
    assert seen()["plan_gate"] is False
