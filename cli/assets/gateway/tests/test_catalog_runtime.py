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
    newer["as_of"] = "2026-09-10"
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
