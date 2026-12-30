"""The release gate on features (spec 005, T011, FR-006 and FR-007).

A release fails when a feature
  * acts by default without a saving measured on real traffic, or an owner's exception in
    docs/release/feature-exceptions.json;
  * acts by default, may change what the model reads (its record does not say lossless) and has no proof pass from
    spec 007. 007's proof records do not exist yet, so the list of passes is empty; no exception covers this;
  * is connected to nothing and is still offered as a switch.

"Acts" means its state for a new user is `on`. `shadow` only watches and is allowed. Doc: docs/release/feature-gate.md.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import features
import layer_catalog
import layer_class

ROOT = Path(__file__).resolve().parents[4]
EXCEPTIONS = ROOT / "docs" / "release" / "feature-exceptions.json"
PROOF_PASSES: frozenset = frozenset()          # spec 007's valid proof records; none exist yet
EXCEPTION_KEYS = {"id", "reason", "owner_words", "date"}


def gate(rows: list, classes: dict, exceptions: list, proofs=PROOF_PASSES) -> list:
    """The violations, one line each. `rows` are `features.describe()["features"]` for a new user."""
    out, excepted = [], set()
    known = {r["id"] for r in rows}
    if not isinstance(exceptions, list):
        return ["feature-exceptions.json is not a list"]
    for e in exceptions:
        if (not isinstance(e, dict) or set(e) != EXCEPTION_KEYS or e["id"] not in known
                or not all(isinstance(v, str) and v.strip() for v in e.values())
                or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["date"])):
            out.append("bad exception entry: %r" % (e,))
        else:
            excepted.add(e["id"])
    for r in rows:
        fid, record = r["id"], classes.get(r["id"]) or {}
        if not r["wired"]:
            if r["editable"] or r["state"] != "off":
                out.append("%s: connected to nothing but offered as a switch" % fid)
            continue
        if r["state"] != "on":
            continue
        if record.get("evidence") != "measured_real_traffic" and fid not in excepted:
            out.append("%s: on by default without a saving measured on real traffic" % fid)
        if record.get("lossless") is not True and fid not in proofs and fid not in features.CLIENT_SIDE:
            out.append("%s: on by default, may change what the model reads, and has no proof pass" % fid)
    return out


def _new_user_rows(tmp_path) -> list:
    return features.describe({"CHEAPER_FEATURES_FILE": str(tmp_path / "absent.json")})["features"]


def _exceptions() -> list:
    return json.loads(EXCEPTIONS.read_text(encoding="utf-8"))


def test_the_release_passes_the_gate_with_only_the_owners_exceptions(tmp_path):
    rows = _new_user_rows(tmp_path)
    assert sum(r["wired"] for r in rows) and sum(not r["wired"] for r in rows), "both groups must be inspected"
    assert [e["id"] for e in _exceptions()] == ["idle_thread_advisor", "rule_compact", "script_runner"]
    assert gate(rows, layer_class.CLASS, _exceptions()) == []


def _row(fid="planted", state="on", wired=True, editable=True) -> dict:
    return {"id": fid, "state": state, "wired": wired, "editable": editable}


def test_a_planted_feature_on_without_evidence_fails():
    found = gate([_row()], {"planted": {"lossless": True, "evidence": "estimate_only"}}, [])
    assert found == ["planted: on by default without a saving measured on real traffic"]


def test_a_planted_feature_that_may_lose_content_fails_even_with_evidence_and_an_exception():
    classes = {"planted": {"lossless": False, "evidence": "measured_real_traffic"}}
    exception = {"id": "planted", "reason": "r", "owner_words": "w", "date": "2026-12-24"}
    for exceptions in ([], [exception]):
        assert gate([_row()], classes, exceptions) == [
            "planted: on by default, may change what the model reads, and has no proof pass"]
    assert gate([_row()], classes, [], proofs={"planted"}) == []


def test_a_planted_feature_with_no_record_fails_both_rules():
    assert len(gate([_row()], {}, [])) == 2


def test_evidence_or_an_exception_lets_a_lossless_feature_be_on():
    assert gate([_row()], {"planted": {"lossless": True, "evidence": "measured_real_traffic"}}, []) == []
    exception = {"id": "planted", "reason": "r", "owner_words": "w", "date": "2026-12-24"}
    assert gate([_row()], {"planted": {"lossless": True}}, [exception]) == []


def test_watching_by_default_passes():
    assert gate([_row(state="shadow")], {}, []) == []


@pytest.mark.parametrize("row", [_row(wired=False, state="off"), _row(wired=False, editable=False, state="shadow")])
def test_a_planted_unconnected_switch_fails(row):
    assert gate([row], {}, []) == ["planted: connected to nothing but offered as a switch"]


@pytest.mark.parametrize("entry", [
    {"id": "planted", "reason": "r", "date": "2026-12-24"},
    {"id": "no_such_feature", "reason": "r", "owner_words": "w", "date": "2026-12-24"},
    {"id": "planted", "reason": " ", "owner_words": "w", "date": "2026-12-24"},
    {"id": "planted", "reason": "r", "owner_words": "w", "date": "today"},
])
def test_an_incomplete_exception_is_refused_and_excuses_nothing(entry):
    found = gate([_row()], {"planted": {"lossless": True}}, [entry])
    assert any(v.startswith("bad exception entry") for v in found)
    assert any("without a saving measured" in v for v in found)


def test_a_real_feature_switched_on_by_default_is_seen_through_the_registry(tmp_path, monkeypatch):
    fid = next(i for i in layer_catalog.CODE_NAMES
               if layer_class.CLASS.get(i, {}).get("evidence") != "measured_real_traffic")
    monkeypatch.setitem(layer_catalog.DEFAULTS, fid, "on")
    found = gate(_new_user_rows(tmp_path), layer_class.CLASS, [])
    assert any(v.startswith(fid + ": on by default") for v in found)
