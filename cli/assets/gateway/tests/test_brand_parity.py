"""G4 (Python half): brand.py against the fixture table brand_core.js is also held to.

cli/test/brand_parity.test.js runs the SAME file through the JavaScript core. If the two
resolvers ever disagree on a case, one of these two suites goes red.
"""

import json
from pathlib import Path

import pytest

import brand

FIXTURE = Path(__file__).resolve().parents[3] / "test" / "fixtures" / "brand" / "resolve.json"
FIX = json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _default_registry():
    assert brand.load(), "the shipped brand_registry.json must load"
    yield
    brand.load()


def test_fixture_floor():
    n = len(FIX["norm"]) + len(FIX["classify"]) + len(FIX["harness"]) + len(FIX["provider"]) + len(FIX["verified"]["classify"])
    assert n >= 60, n


@pytest.mark.parametrize("case", FIX["norm"], ids=lambda c: repr(c["in"])[:30])
def test_norm(case):
    assert brand.norm(case["in"]) == case["out"]


@pytest.mark.parametrize("case", FIX["classify"], ids=lambda c: repr(c["in"])[:30])
def test_classify_with_the_committed_registry(case):
    got = brand.classify_source(case["in"])
    assert got == {"key": case["key"], "basis": case["basis"], "sub": case["sub"]}


@pytest.mark.parametrize("case", FIX["harness"], ids=lambda c: repr(c["in"])[:30])
def test_harness_resolution(case):
    e = brand.harness(case["in"])
    assert (e["key"] if e else None) == case["key"]


@pytest.mark.parametrize("case", FIX["provider"], ids=lambda c: repr(c["in"])[:30])
def test_provider_resolution(case):
    e = brand.provider(case["in"])
    assert (e["key"] if e else None) == case["key"]


def test_a_verified_token_classifies_by_exact_first_token_only(tmp_path):
    reg = json.loads(Path(brand.REGISTRY_FILE).read_text(encoding="utf-8"))
    h = next(x for x in reg["harnesses"] if x["key"] == FIX["verified"]["harness"])
    h["match"] = {"ua": [{"token": FIX["verified"]["token"], "verified": True}]}
    p = tmp_path / "brand_registry.json"
    p.write_text(json.dumps(reg), encoding="utf-8")
    assert brand.load(str(p))
    for case in FIX["verified"]["classify"]:
        got = brand.classify_source(case["in"])
        assert got == {"key": case["key"], "basis": case["basis"], "sub": case["sub"]}, case["in"]


def test_an_unverified_token_is_inert_even_if_it_reaches_the_file(tmp_path):
    reg = json.loads(Path(brand.REGISTRY_FILE).read_text(encoding="utf-8"))
    h = next(x for x in reg["harnesses"] if x["key"] == "claude-code")
    h["match"] = {"ua": [{"token": "claude-cli", "verified": False}]}
    p = tmp_path / "brand_registry.json"
    p.write_text(json.dumps(reg), encoding="utf-8")
    assert brand.load(str(p))
    assert brand.classify_source("claude-cli")["key"] is None


def test_harness_of_row_prefers_the_transcript_field():
    assert brand.harness_of_row("codex", "cursor") == {"key": "codex", "basis": "transcript", "sub": False}
    assert brand.harness_of_row("unknown", "cursor")["key"] == "cursor"
    assert brand.harness_of_row("", "cursor (openai)")["basis"] == "reported"
    assert brand.harness_of_row("", "curl/8.4.0")["key"] is None


def test_a_missing_or_broken_registry_degrades_to_unknown(tmp_path):
    assert brand.load(str(tmp_path / "nope.json")) is False
    assert brand.harness("codex") is None
    assert brand.classify_source("codex") == {"key": None, "basis": None, "sub": False}
    assert brand.family_of("claude-haiku-5-5") is None
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert brand.load(str(bad)) is False
    bad.write_text(json.dumps({"schema": 2}), encoding="utf-8")
    assert brand.load(str(bad)) is False
