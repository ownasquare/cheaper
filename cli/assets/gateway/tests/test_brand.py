"""brand.py: provider lookup through the price catalogue only, and the wire file's own shape."""

import json
from pathlib import Path

import pytest

import brand
import pricing


@pytest.fixture(autouse=True)
def _default_registry():
    assert brand.load()
    yield
    brand.load()


def test_family_of_uses_the_catalogue_and_never_the_regex():
    # Known answers. `detect_family` (a regex) files these under the wrong vendor or a vendor the
    # catalogue cannot price; the catalogue says nothing, so no provider chip is drawn.
    assert pricing.detect_family("ollama/mistral:7b") == "meta"  # the regex's wrong answer (the substring 'llama')
    assert brand.family_of("ollama/mistral:7b") is None
    assert pricing.resolve_model("ollama/mistral:7b") is None
    assert brand.family_of("opus-mt-en-de") is None
    assert brand.family_of("") is None
    assert brand.family_of(None) is None
    assert brand.family_of(7) is None


def test_family_of_equals_the_catalogue_family_for_every_priced_model():
    catalogue = json.loads((Path(brand.REGISTRY_FILE).parent / "model_prices.json").read_text(encoding="utf-8"))
    ids = [m["id"] for m in catalogue["models"]]
    assert len(ids) >= 20, f"inspected only {len(ids)} catalogue ids"
    seen = 0
    for mid in ids:
        entry = pricing.resolve_model(mid)
        want = entry.get("family") if entry else None
        got = brand.family_of(mid)
        if want in {p["key"] for p in brand.registry()["providers"]}:
            assert got == want, mid
            seen += 1
        else:
            assert got is None, mid
    assert seen >= 10, f"only {seen} ids resolved to a provider"


def test_every_family_the_pricing_regex_can_emit_is_a_registry_provider():
    emitted = {fam for fam, _ in pricing._FAMILY_PATTERNS}
    keys = {p["key"] for p in brand.registry()["providers"]}
    assert len(emitted) >= 10
    assert emitted <= keys, f"pricing emits families the brand registry cannot draw: {sorted(emitted - keys)}"


def test_level_folds_xhigh_and_max_like_the_gateway():
    assert brand.level("HIGH") == "high"
    assert brand.level("xhigh") == "high"
    assert brand.level("max") == "high"
    assert brand.level("none") == "none"
    assert brand.level("banana") is None


def test_level_fold_is_off_once_the_raw_level_is_recorded():
    reg = brand.registry()
    reg["capabilities"]["effortRaw"] = True
    try:
        assert brand.level("max") == "max"
        assert brand.level("xhigh") == "xhigh"
        assert brand.level("high") == "high"
    finally:
        brand.load()
    assert brand.level("max") == "high"  # bucketed data again


ROWS = json.loads((Path(__file__).resolve().parents[3] / "test" / "fixtures" / "brand" / "harness_rows.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", ROWS["cases"], ids=lambda c: f"{c['harness']!r}+{c['source']!r}"[:40])
def test_one_row_is_one_harness_on_every_surface(case):
    """/logs include=brand, the reports harness dimension and the dashboard chip share one answer."""
    import reporting

    row = {"harness": case["harness"], "source": case["source"]}
    assert (brand.harness_of_row(case["harness"], case["source"])["key"]) == case["key"]
    assert reporting.harness_group(row) == case["group"]
    rb = brand.row_brand(harness_field=case["harness"], source=case["source"])
    assert rb["harness"]["key"] == case["key"]


def test_the_reports_harness_group_never_raises_without_a_registry(monkeypatch):
    import reporting

    monkeypatch.setattr(brand, "available", lambda: False)
    assert reporting.harness_group({"harness": "", "source": "cursor"}) == "(unknown)"
    assert reporting.harness_group({"harness": "claude-code", "source": ""}) == "claude-code"


def test_the_wire_file_carries_no_unverified_ua_token_and_no_roster_fields_it_does_not_need():
    reg = brand.registry()
    assert reg["schema"] == 1 and len(reg["etag"]) == 12
    for h in reg["harnesses"]:
        for u in (h.get("match") or {}).get("ua") or []:
            assert u["verified"] is True
        assert "kind" not in h and "coverage" not in h and "defaults" not in h
    assert len(reg["harnesses"]) >= 55 and len(reg["providers"]) == 10
