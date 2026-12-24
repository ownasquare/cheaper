import pricing
from model_discovery import extract_available_ids, select_model_map


def test_provider_model_envelopes_are_enumerated_without_guessing():
    assert extract_available_ids({"data": [{"id": "gpt-6-astra"}, {"id": "gpt-5.6-sol"}]}) == {
        "gpt-6-astra", "gpt-5-6-sol",
    }
    assert extract_available_ids({"models": [{"name": "models/gemini-3.8-flash"}]}) == {
        "gemini-3-8-flash",
    }
    assert extract_available_ids({"unexpected": []}) == set()


def test_selection_intersects_reviewed_candidates_with_account_access():
    defaults = {"haiku": "cheap-v2", "sonnet": "mid-v2", "opus": "top-v2"}
    candidates = {
        "haiku": ["cheap-v2", "cheap-v1"],
        "sonnet": ["mid-v2", "mid-v1"],
        "opus": ["top-v2", "top-v1"],
    }
    selected = select_model_map(defaults, candidates, {
        pricing.canonical("cheap-v1"), pricing.canonical("mid-v2"), pricing.canonical("top-v1"),
    })
    assert selected == {"haiku": "cheap-v1", "sonnet": "mid-v2", "opus": "top-v1"}


def test_explicit_pins_win_and_empty_discovery_keeps_last_good_defaults():
    defaults = {"haiku": "cheap-pin", "sonnet": "mid-v2", "opus": "top-v2"}
    candidates = {"haiku": ["cheap-v2"], "sonnet": ["mid-v2"], "opus": ["top-v2"]}
    assert select_model_map(defaults, candidates, {pricing.canonical("cheap-v2")}, {"haiku"})["haiku"] == "cheap-pin"
    assert select_model_map(defaults, candidates, set()) == defaults


def test_discovery_uses_the_price_lists_normaliser_for_every_id_and_alias():
    """Spec 006 FR-015 / A6: one normaliser. Discovery used its own copy, which missed
    ``global.anthropic.``, so an account that reports only that form lost its model."""
    names = [name for entry in pricing.CATALOG for name in [entry["id"], *entry.get("aliases", [])]]
    assert len(names) >= 80  # an empty catalog must not pass
    for name in names:
        for form in (name, "global.anthropic." + name, "us.anthropic." + name + "-20260101", "models/" + name):
            assert extract_available_ids({"data": [{"id": form}]}) == {pricing.canonical(form)}, form
    available = extract_available_ids({"data": [{"id": "global.anthropic.claude-opus-5-5"}]})
    selected = select_model_map(
        {"opus": "claude-fable-5"}, {"opus": ["claude-opus-5-5"]}, available,
    )
    assert selected["opus"] == "claude-opus-5-5"
