"""The `script_runner` row (spec 016, T005): the registry and the plugin's script_rule.js answer alike."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import features as F

CLI = Path(__file__).resolve().parents[3]
CASES = json.loads((CLI / "test" / "fixtures" / "script_runner_cases.json").read_text(encoding="utf-8"))
SCRIPT = CLI / "assets" / "plugin" / "hooks" / "script_rule.js"
ROW = F.BY_ID["script_runner"]


def _env(tmp_path, case):
    file = tmp_path / "features.json"
    if case["store"] is None:
        file = tmp_path / "none.json"
    else:
        doc = case["store"]
        file.write_text(doc if isinstance(doc, str) else json.dumps(doc), encoding=case.get("encoding", "utf-8"))
    return {"CHEAPER_FEATURES_FILE": str(file), **case["env"]}


def _rows(env):
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)
    return {f["id"]: f for f in F.describe(env)["features"]}


def _hook_says(env):
    code = "process.stdout.write(String(require(process.argv[1]).isOn(JSON.parse(process.argv[2]))))"
    out = subprocess.run(["node", "-e", code, str(SCRIPT), json.dumps(env)], capture_output=True, text=True,
                         timeout=30, check=True)
    return out.stdout.strip() == "true"


def test_the_row_is_on_by_default_two_state_client_side_and_editable(tmp_path):
    row = _rows({"CHEAPER_FEATURES_FILE": str(tmp_path / "none.json")})["script_runner"]
    assert (row["state"], row["source"], row["editable"], row["tier"]) == ("on", "default", True, None)
    assert ROW.states == F.SWITCH and ROW.default == "on"
    assert "script_runner" in F.CLIENT_SIDE


def test_the_copy_names_the_limits():
    assert len(ROW.summary) <= 400 and len(ROW.proof) <= 600
    text = ROW.summary + " " + ROW.proof
    for phrase in ("Claude Code", "main session", "not measured", "can ignore"):
        assert phrase in text, phrase


def test_the_registry_and_the_hook_agree_on_every_case(tmp_path):
    assert len(CASES) >= 20
    assert {c["on"] for c in CASES} == {True, False}
    for case in CASES:
        env = _env(tmp_path, case)
        state = _rows(env)["script_runner"]["state"]
        assert state == ("on" if case["on"] else "off"), case["name"]
        assert _hook_says(env) is case["on"], case["name"]


def test_a_blank_variable_is_no_choice(tmp_path):
    env = {"CHEAPER_FEATURES_FILE": str(tmp_path / "none.json"), "CHEAPER_SCRIPT_RUNNER": "  "}
    row = _rows(env)["script_runner"]
    assert (row["state"], row["source"]) == ("on", "default")


def test_quality_holds_it_off_and_a_stored_on_wins(tmp_path):
    file = tmp_path / "features.json"
    env = {"CHEAPER_FEATURES_FILE": str(file)}
    profile = {"id": "quality", "members": {}}
    file.write_text(json.dumps({"version": 1, "overrides": {}, "profile": profile}), encoding="utf-8")
    assert _rows(env)["script_runner"]["state"] == "off"
    file.write_text(json.dumps({"version": 1, "overrides": {"script_runner": "on"}, "profile": profile}),
                    encoding="utf-8")
    assert _rows(env)["script_runner"]["state"] == "on"


def test_no_other_row_moves(tmp_path):
    base = {"CHEAPER_FEATURES_FILE": str(tmp_path / "none.json")}
    before = {i: r["state"] for i, r in _rows(base).items() if i != "script_runner"}
    assert len(before) > 300
    after = {i: r["state"] for i, r in _rows({**base, "CHEAPER_SCRIPT_RUNNER": "off"}).items() if i != "script_runner"}
    assert after == before
