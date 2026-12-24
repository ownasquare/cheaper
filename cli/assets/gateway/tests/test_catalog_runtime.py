import json
from pathlib import Path

import pricing
import store


def _clone_bundled():
    return json.loads(json.dumps(pricing._BUNDLED_DOC))


def test_generated_catalog_is_valid_and_unsafe_targets_are_rejected():
    assert pricing.validate_catalog_document(_clone_bundled()) == []
    bad = _clone_bundled()
    bad["route_targets"]["anthropic"]["haiku"] = bad["route_targets"]["openai"]["haiku"]
    assert any("crosses families" in error for error in pricing.validate_catalog_document(bad))

    bad = _clone_bundled()
    bad["route_targets"]["anthropic"]["haiku"] = bad["route_targets"]["anthropic"]["opus"]
    assert any("unsafe tier substitution" in error for error in pricing.validate_catalog_document(bad))

    bad = _clone_bundled()
    del bad["models"][0]["routingEligible"]
    assert any("routingEligible must be boolean" in error
               for error in pricing.validate_catalog_document(bad))

    bad = _clone_bundled()
    bad["representative"]["openai"]["top"] = "claude-opus-5"
    assert any("exactly project" in error for error in pricing.validate_catalog_document(bad))

    bad = _clone_bundled()
    bad["models"][1]["aliases"] = ["openai/gpt-6-astra"]
    assert any("duplicate canonical" in error for error in pricing.validate_catalog_document(bad))

    bad = _clone_bundled()
    target_id = bad["route_targets"]["anthropic"]["haiku"]
    next(entry for entry in bad["models"] if entry["id"] == target_id)["routingEligible"] = False
    assert any("not approved for routing" in error
               for error in pricing.validate_catalog_document(bad))

    bad = _clone_bundled()
    next(entry for entry in bad["models"] if entry["id"] == "deepseek-v4-flash")[
        "routingEligible"
    ] = False
    assert any("not approved for routing" in error
               for error in pricing.validate_catalog_document(bad))

    bad = _clone_bundled()
    bad["models"][0]["window"] = {
        "from": "2026-12-31", "until": "2026-09-01", "in": 1, "out": 2,
    }
    assert any("must not be after" in error for error in pricing.validate_catalog_document(bad))


def test_runtime_reload_keeps_last_good_on_malformed_update(monkeypatch, tmp_path):
    target = tmp_path / "catalog" / "current.json"
    monkeypatch.setenv("CHEAPER_CATALOG_FILE", str(target))
    monkeypatch.delenv("CHEAPER_CATALOG_DISABLE_RUNTIME", raising=False)
    newer = _clone_bundled()
    newer["as_of"] = "2026-12-25"  # must be newer than the bundled 2026-12-24 floor
    newer["models"].insert(0, {
        "id": "future-test-model", "family": "openai", "tier": "sonnet", "in": 1, "out": 2,
        "routingEligible": True,
    })

    status = pricing.install_catalog_document(json.dumps(newer))
    assert status["source"] == "operator-file"
    first_digest = status["digest"]
    assert pricing.resolve_model("future-test-model")["out"] == 2

    next(entry for entry in newer["models"] if entry["id"] == "gpt-6-astra")[
        "routingEligible"
    ] = True
    newer["route_targets"]["openai"]["opus"] = "gpt-6-astra"
    newer["representative"]["openai"]["top"] = "gpt-6-astra"
    promoted_status = pricing.install_catalog_document(json.dumps(newer))
    assert pricing.ROUTE_TARGETS["openai"]["opus"] == "gpt-6-astra"
    assert pricing.route_candidates_for("openai", "opus")[0] == "gpt-6-astra"
    assert promoted_status["digest"] != first_digest
    assert store.catalog_digest() == promoted_status["digest"]

    target.write_text("{bad json", encoding="utf-8")
    target.touch()
    assert pricing.reload_catalog_if_changed() is False
    assert pricing.resolve_model("future-test-model")["out"] == 2
    assert pricing.catalog_status()["error"]
    assert pricing.catalog_status()["digest"] == promoted_status["digest"]
    assert store.catalog_digest() == promoted_status["digest"]

    target.unlink()
    assert pricing.reload_catalog_if_changed() is True
    assert pricing.catalog_status()["source"] == "bundled"
    assert pricing.resolve_model("future-test-model") is None


def test_route_candidates_are_derived_only_from_validated_models():
    candidates = pricing.route_candidates_for("openai", "opus")
    assert candidates[0] == pricing.ROUTE_TARGETS["openai"]["opus"]
    assert "gpt-6-astra" not in candidates, "new models remain quarantined until approved"
    assert all(pricing.resolve_model(model_id) is not None for model_id in candidates)


def test_catalog_status_exposes_approved_and_quarantined_counts():
    status = pricing.catalog_status()
    assert status["model_count"] == len(pricing.CATALOG)
    assert status["routing_eligible_count"] > 0
    assert status["quarantined_count"] > 0
    assert status["routing_eligible_count"] + status["quarantined_count"] == status["model_count"]
    assert "gpt-6-astra" in status["quarantined_models"]


# ---- 2026-12-15 refresh -----------------------------------------------------
# Pinned by hand from the providers' official pages, NOT read from the catalog: a list
# derived from the catalog resolves by construction and could never catch a missing
# current model. Mirrors NEWEST_BY_FAMILY in cli/test/catalog.test.js.
NEWEST_BY_FAMILY = {
    "anthropic": {"claude-opus-5-5": "opus", "claude-sonnet-5-5": "sonnet",
                  "claude-haiku-5-5": "haiku", "claude-fable-5-2": "opus",
                  "claude-mythos-5-2": "opus"},
    "openai": {"gpt-6.3-astra": "opus", "gpt-6.2-sol": "opus", "gpt-6.1-terra": "sonnet",
               "gpt-6-luna": "haiku"},
    # Antigravity-block tiers (owner spec, 2026-12-20); the refresh read neon sonnet / hydrogen haiku.
    "google": {"gemini-4-carbon": "opus", "gemini-4-neon": "opus", "gemini-4-hydrogen": "sonnet"},
    "xai": {"grok-4.7": "opus"},
    "mistral": {"mistral-large-4": "opus"},
    "microsoft": {"mai-code-2": "opus", "mai-code-2-flash": "haiku"},
}


def test_every_family_newest_official_id_resolves_with_its_tier():
    for family, ids in NEWEST_BY_FAMILY.items():
        for model_id, tier in ids.items():
            entry = pricing.resolve_model(model_id, "2026-12-15")
            assert entry is not None, f"{model_id} (newest {family}) is unpriceable"
            assert entry["family"] == family
            assert entry["tier"] == tier, model_id
            assert pricing.model_tier(model_id) == tier, model_id


def test_copilot_mai_promo_window_and_family():
    def rates(model_id, at):
        e = pricing.resolve_model(model_id, at)
        assert e is not None and e["routingEligible"] is False
        return [e["in"], e["out"], e["cacheRead"]]
    assert rates("mai-code-2", "2026-12-15") == [0.5, 2.5, 0.025]
    assert rates("mai-code-2", "2027-05-16") == [0.5, 2.5, 0.025]
    assert rates("mai-code-2", "2027-05-17") == [1, 5, 0.05]
    assert rates("mai-code-2-flash", "2026-12-15") == [0.05, 0.25, 0.005]
    assert rates("mai-code-2-flash", "2027-05-17") == [0.1, 0.5, 0.01]
    assert pricing.detect_family("mai-code-2-flash") == "microsoft"
    assert pricing.detect_family("gemini-4-carbon") == "google"


def test_claude_5_5_rates_and_bedrock_global_prefix():
    opus = pricing.resolve_model("claude-opus-5-5")
    assert [opus["in"], opus["out"], opus["cacheRead"], opus["cacheWrite"], opus["cacheWrite1h"]] \
        == [4, 20, 0.2, 5, 8]
    haiku = pricing.resolve_model("claude-haiku-5-5")
    short = pricing.rates_for(haiku, input_tokens=100_000)
    long = pricing.rates_for(haiku, input_tokens=100_001)
    assert short["in"] == 0.1 and short["out"] == 0.5
    assert [long["in"], long["out"], long["cacheRead"]] == [0.5, 2.5, 0.05]
    assert pricing.resolve_model("global.anthropic.claude-fable-5-2")["id"] == "claude-fable-5-2"
    sol = pricing.resolve_model("gpt-5.6-sol")
    assert [sol["in"], sol["out"], sol["cacheRead"], sol["cacheWrite"]] == [5, 30, 0.5, 6.25]
    assert pricing.representative_for("anthropic", "opus") == "claude-opus-5-5"
    assert pricing.representative_for("anthropic", "haiku") == "claude-haiku-5-5"


# ---- 2026-12-24 refresh (spec 006 T001) --------------------------------------
# The same hand-written table as cli/test/catalog.test.js, so the two runtimes cannot drift.
_FACTS = json.loads((Path(__file__).resolve().parents[3] / "test" / "fixtures" / "catalog"
                     / "retired-2026-12-24.json").read_text(encoding="utf-8"))


def test_no_retired_model_is_approved_for_automatic_routing():
    doc = pricing._BUNDLED_DOC
    by_id = {row["id"]: row for row in doc["models"]}
    rows = [(i, d) for vendor in _FACTS["retired"].values() for i, d in vendor.items()]
    assert len(rows) == 27
    candidates = [i for tiers in doc["route_candidates"].values() for ids in tiers.values() for i in ids]
    assert candidates
    for model_id, day in rows:
        assert day <= doc["as_of"], model_id
        row = by_id[model_id]
        assert row["in"] > 0 and row["out"] > 0, model_id + " keeps its price for history"
    assert [i for i, _ in rows
            if by_id[i]["routingEligible"] is not False or i in candidates] == []


def test_vendor_api_ids_resolve_to_the_price_of_their_row():
    assert len(_FACTS["apiIds"]) >= 10
    for api_id, row_id in _FACTS["apiIds"].items():
        found = pricing.resolve_model(api_id, "2026-12-24")
        assert found, api_id + " is unpriced"
        assert found["id"] == row_id, api_id
