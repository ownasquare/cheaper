from model_discovery import canonical_model_id, extract_available_ids, select_model_map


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
        canonical_model_id("cheap-v1"), canonical_model_id("mid-v2"), canonical_model_id("top-v1"),
    })
    assert selected == {"haiku": "cheap-v1", "sonnet": "mid-v2", "opus": "top-v1"}


def test_explicit_pins_win_and_empty_discovery_keeps_last_good_defaults():
    defaults = {"haiku": "cheap-pin", "sonnet": "mid-v2", "opus": "top-v2"}
    candidates = {"haiku": ["cheap-v2"], "sonnet": ["mid-v2"], "opus": ["top-v2"]}
    assert select_model_map(defaults, candidates, {canonical_model_id("cheap-v2")}, {"haiku"})["haiku"] == "cheap-pin"
    assert select_model_map(defaults, candidates, set()) == defaults
