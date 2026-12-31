"""A savings-profile switch and a single toggle both reach the feature listeners (the evidence log)."""
import features


def _listen(monkeypatch):
    seen = []
    monkeypatch.setattr(features, "_LISTENERS", [lambda *a: seen.append(a)])
    return seen


def test_profile_apply_and_clear_notify_only_the_features_that_move(monkeypatch, tmp_path):
    env = {"CHEAPER_FEATURES_FILE": str(tmp_path / "features.json")}
    seen = _listen(monkeypatch)
    monkeypatch.setattr(features, "_member_ok", lambda i, s: True)
    # Profiles switch nothing until a layer has real-traffic evidence, so the real member lists are empty.
    fake = {p: {} for p in features.PROFILE_TABLE.members}
    fake["quality"] = {i: "on" for i in sorted(features.BY_ID)[:3]}
    monkeypatch.setattr(features, "PROFILE_TABLE", features.PROFILE_TABLE._replace(members=fake)
                        if hasattr(features.PROFILE_TABLE, "_replace") else
                        type("T", (), {"members": fake})())
    first = sorted(fake["quality"])[0]
    features.set_state(first, "off", env)
    assert seen == [(first, "off", None, "api")]
    seen.clear()
    ok, err, info = features.apply_profile("quality", env)
    assert (ok, err) == (True, None)
    members = fake["quality"]
    assert sorted(a[0] for a in seen) == sorted(i for i in members if i != first)
    assert len(seen) >= 1 and all(a[3] == "profile" and a[2] is None and a[1] == members[a[0]] for a in seen)
    seen.clear()
    features.apply_profile(None, env)
    assert seen and all(a[1] is None and a[3] == "profile" and a[0] != first for a in seen)


def test_clearing_an_absent_override_is_silent(monkeypatch, tmp_path):
    env = {"CHEAPER_FEATURES_FILE": str(tmp_path / "features.json")}
    seen = _listen(monkeypatch)
    assert features.clear_state(sorted(features.BY_ID)[0], env) == (True, None)
    assert seen == []


def test_off_and_on_notify_only_the_features_that_move(monkeypatch, tmp_path):
    env = {"CHEAPER_FEATURES_FILE": str(tmp_path / "features.json")}
    seen = _listen(monkeypatch)
    monkeypatch.setattr(features, "SCORECARD_DATA", str(tmp_path / "scorecard_data.json"))
    monkeypatch.setattr(features, "_LOCKED", (None, 0.0, None, frozenset()))
    monkeypatch.setattr(features, "_member_ok", lambda i, s: True)
    ids = sorted(features.BY_ID)[:3]
    fake = {p: {} for p in features.PROFILE_TABLE.members}
    fake["balanced"] = {i: "on" for i in ids}
    monkeypatch.setattr(features, "PROFILE_TABLE", type("T", (), {"members": fake, "capped": {}, "waiting": {}})())
    monkeypatch.setattr(features, "describe", lambda environ=None: {"profile": {}, "kill_switch": False})
    assert features.switch_profile({"enabled": True}, env)[:2] == (True, None)
    assert sorted(seen) == [(i, "on", None, "profile") for i in ids]
    seen.clear()
    assert features.switch_profile({"enabled": False}, env)[:2] == (True, None)
    assert sorted(seen) == [(i, None, "on", "profile") for i in ids]
    seen.clear()
    features.switch_profile({"enabled": False}, env)                  # already off
    assert seen == []
