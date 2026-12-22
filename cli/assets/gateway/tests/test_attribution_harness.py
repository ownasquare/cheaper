"""Tests for attribution_harness: harness classification from headers, with the raw user agent never leaving the module."""
from __future__ import annotations

import importlib
import importlib.util
import json
import os
import random
import re
import sys
import time

import pytest

import brand


def _load(name):
    """The module under test: the shipped one, or the mutated copy the mutation driver points at."""
    path = os.environ.get("CHEAPER_UNDER_TEST_" + name.upper())
    if not path:
        return importlib.import_module(name)
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _identity(mod, name):
    want = os.environ.get("CHEAPER_UNDER_TEST_" + name.upper())
    if want:
        assert os.path.samefile(mod.__file__, want)
    else:
        assert os.path.basename(mod.__file__) == name + ".py"


ah = _load("attribution_harness")


def test_module_under_test_is_the_expected_file():
    _identity(ah, "attribution_harness")


SRC_FORMS = re.compile(r"^(?:x_cheaper_source|unknown|ua_rule:[a-z0-9_]{1,24})$")
RULES = json.load(open(ah.UA_FILE, encoding="utf-8"))["rules"]


def _closed_outputs(res):
    harness, src = res
    assert harness in ah.HARNESS_IDS and SRC_FORMS.fullmatch(src), res
    if src.startswith("ua_rule:"):
        assert src[8:] in ah.rule_ids() + ah.RESERVED_RULE_IDS, res
    return harness, src


def test_shipped_rule_file_is_clean_and_every_rule_proves_itself_from_its_own_examples():
    assert ah.rule_problems() == [] and len(ah.rule_ids()) == len(RULES) >= 10
    n_pos = n_neg = 0
    for r in RULES:
        assert r["harness"] in ah.HARNESS_IDS and r["evidence"] in ("observed", "public_format", "unverified_guess")
        assert r["examples"] and r["not_examples"], r["id"]
        for ua in r["examples"]:
            assert ah.classify_harness(ua, None) == (r["harness"], "ua_rule:" + r["id"]), (r["id"], ua)
            n_pos += 1
        for ua in r["not_examples"]:
            assert ah.classify_harness(ua, None)[1] != "ua_rule:" + r["id"], (r["id"], ua)
            n_neg += 1
    assert n_pos >= 25 and n_neg >= 15


def test_every_named_harness_is_reachable_from_a_user_agent_and_the_evidence_grades_are_honest():
    reached = {ah.classify_harness(r["examples"][0], None)[0] for r in RULES}
    assert set(ah.NAMED) <= reached and {"sdk", "other"} <= reached
    ev = ah.rule_evidence()
    assert {k for k, v in ev.items() if v == "observed"} == {"claude_cli", "cursor", "test_client"}
    assert ev["grok"] == "unverified_guess" and ev["pi"] == "unverified_guess"


def test_known_user_agents_by_hand():
    cases = {"claude-cli/2.0.14 (external, cli)": "claude-code", "codex_cli_rs/0.46.0 (Mac OS 15.1.0; arm64) iTerm.app/3.5": "codex",
             "GeminiCLI/0.8.2 (darwin; arm64)": "gemini", "opencode/1.2.3": "opencode", "copilot/0.0.340": "copilot",
             "cursor/0.42.1": "cursor", "Anthropic/Python 0.40.0": "sdk", "OpenAI/JS 4.1.0": "sdk", "curl/8.7.1": "other",
             "Mozilla/5.0 (Macintosh)": "other", "testclient": "other", "pip/23.0": "other", "": "unknown", None: "unknown",
             "   ": "unknown", "\x00\x01\x02": "unknown", "\u00e9\u00e8": "unknown"}
    for ua, want in cases.items():
        assert ah.classify_harness(ua, None)[0] == want, ua
    assert ah.classify_harness("Mozilla/5.0", None) == ("other", "ua_rule:unmatched")
    assert ah.classify_harness("", None) == ("unknown", "unknown") == ah.classify_harness(None, None)


def test_x_cheaper_source_wins_through_the_brand_registry():
    for src, want in (("claude-code", "claude-code"), ("Claude", "claude-code"), ("Claude Code", "claude-code"),
                      ("CODEX", "codex"), ("gemini", "gemini"), ("opencode", "opencode"), ("copilot", "copilot"),
                      ("pi", "pi"), ("cursor", "cursor"), ("grok", "grok"), ("cursor-agent", "cursor"),
                      ("grok-build", "grok"), ("copilot-gui", "copilot"), ("openai-sdk", "sdk"),
                      ("anthropic-sdk", "sdk"), ("langchain", "sdk"), ("windsurf", "other"), ("aider", "other"),
                      ("claude-desktop", "other"), ("cursor (openai)", "cursor")):
        assert ah.classify_harness("curl/8.7.1", src) == (want, "x_cheaper_source"), src
    assert ah.classify_harness(None, "codex") == ("codex", "x_cheaper_source")        # no user agent needed


def test_an_unrecognised_source_is_ignored_never_returned_and_the_user_agent_decides():
    for junk in ("banana", "claude-cli", "x" * 100000, "claude-code\x00evil", "ZZSENT_source", 5, [], b"codex", "   "):
        got = ah.classify_harness("opencode/1.0", junk)
        assert got == ("opencode", "ua_rule:opencode"), junk
        assert "ZZSENT" not in json.dumps(ah.classify_harness("zzz", junk))
    assert ah.classify_harness(None, "banana") == ("unknown", "unknown")


def test_nothing_of_the_raw_user_agent_or_source_is_ever_returned():
    rnd = random.Random(11)
    for _ in range(3000):
        tok = "".join(rnd.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(rnd.randint(6, 14))) + "qzx"
        head = rnd.choice(["claude-cli/", "codex_cli_rs/", "cursor/", "Mozilla/", "weird ", "anthropic/js ", "", "opencode "])
        ua = head + tok + rnd.choice(["", " (x)", "/1.2.3"])
        res = _closed_outputs(ah.classify_harness(ua, rnd.choice([None, "banana " + tok, tok, "claude-code"])))
        assert tok not in "|".join(res), (ua, res)
        assert all(part in ah.HARNESS_IDS or SRC_FORMS.fullmatch(part) for part in res)


def test_hostile_user_agents_are_bounded_total_and_fast():
    bombs = ["a" * 2_000_000, "claude-cli/" + "x" * 5_000_000, "(" * 100000, "claude-cli/" + "\x00" * 300000,
             "\n".join(["claude-cli/1"] * 50000), "\u202e" * 100000, "a" * 5000 + "!", " " * 1_000_000 + "codex_cli_rs/1",
             "claude-cli/\r\n\r\nSet-Cookie: x=1", "%00%0d%0a" * 5000, "\ud800" * 1000]
    t0 = time.time()
    for ua in bombs:
        _closed_outputs(ah.classify_harness(ua, None))
        _closed_outputs(ah.classify_harness(ua, ua))
    assert time.time() - t0 < 30.0                       # a gross bound only: the exact bounds are asserted below
    assert ah.classify_harness("claude-cli/" + "x" * 5_000_000, None) == ("claude-code", "ua_rule:claude_cli")
    for a in (5, 1.5, [], {}, object(), b"claude-cli/1", True):
        for b in (None, 5, [], object()):
            _closed_outputs(ah.classify_harness(a, b))
    assert len(ah.clean_ua("A" * 10000)) == 160 and ah.clean_ua("A\x00B\n  C\u00e9") == "ab c"


def test_the_source_is_cut_before_the_registry_ever_sees_it():
    seen = []

    class Spy:
        @staticmethod
        def available():
            return True

        @staticmethod
        def classify_source(s):
            seen.append(len(s))
            return {}

        @staticmethod
        def harness(s):
            seen.append(len(s))
            return None

        @staticmethod
        def registry():
            return {"harnesses": []}

    real = ah._brand
    ah._brand = Spy
    try:
        assert ah.classify_harness("curl/1", "x" * 5_000_000) == ("other", "ua_rule:generic_http")
        assert ah.classify_harness("curl/1", "claude-code" + " " * 1_000_000 + "y") == ("other", "ua_rule:generic_http")
    finally:
        ah._brand = real
    assert seen and max(seen) <= ah.SOURCE_HARD_CAP == 256, seen


def test_every_registry_harness_maps_into_the_closed_set_and_the_data_names_only_real_keys():
    keys = [h["key"] for h in brand.registry()["harnesses"]]
    assert len(keys) >= 40 and set(ah.NAMED) <= set(keys)
    rules = ah.load_rules()
    assert set(rules["to_closed"]) <= set(keys) and rules["sdk_keys"] <= set(keys)
    assert set(rules["to_closed"].values()) <= set(ah.NAMED)
    for k in keys:
        assert ah._closed_of_key(k) in ah.HARNESS_IDS and ah._closed_of_key(k) != "unknown", k
    for k in list(rules["to_closed"]) + sorted(rules["sdk_keys"]):
        assert ah._closed_of_key(k) not in ("other",), k
    for h in ah.NAMED:
        assert ah.display_name(h) == brand.harness(h)["label"]
    assert [ah.display_name(x) for x in ("sdk", "other", "unknown", "nope", None)] == ["SDK", "Other", "Unknown", "Unknown", "Unknown"]


def test_a_verified_registry_token_outranks_the_rules_and_an_unverified_one_is_ignored(tmp_path):
    reg = json.load(open(brand.REGISTRY_FILE, encoding="utf-8"))
    for h in reg["harnesses"]:
        if h["key"] == "aider":
            h["match"] = {"ua": [{"token": "zzagent", "verified": True}, {"token": "zzmaybe", "verified": False}]}
        if h["key"] == "pi":
            h["match"] = {"ua": [{"token": "curl", "verified": True}]}
    p = tmp_path / "reg.json"
    p.write_text(json.dumps(reg))
    try:
        assert brand.load(str(p))
        assert ah.classify_harness("ZZAgent/1.2 (x)", None) == ("other", "ua_rule:registry")
        assert ah.classify_harness("zzmaybe/1", None) == ("other", "ua_rule:unmatched")
        assert ah.classify_harness("curl/8.7.1", None) == ("pi", "ua_rule:registry")       # the registry is checked first
        assert ah.classify_harness("zzagentx/1", None) == ("other", "ua_rule:unmatched")   # a whole token, never a prefix
    finally:
        assert brand.load()                                                              # restore the shipped registry
    assert ah.classify_harness("curl/8.7.1", None) == ("other", "ua_rule:generic_http")


def test_a_bad_rule_in_the_data_never_breaks_loading(tmp_path):
    doc = {"schema": 1, "ua_max_chars": 99, "registry_map": {"to_closed": {"x": "nope", "cursor-agent": "cursor"}, "sdk_keys": ["a", 3]},
           "rules": [{"id": "ok_one", "harness": "codex", "pattern": "^codex"}, {"id": "BAD ID", "harness": "codex", "pattern": "x"},
                     {"id": "bad_re", "harness": "codex", "pattern": "(["}, {"id": "bad_h", "harness": "nope", "pattern": "x"},
                     {"id": "ok_one", "harness": "pi", "pattern": "^pi/"}, {"id": "registry", "harness": "pi", "pattern": "x"},
                     {"id": "no_pat", "harness": "pi"}, {"id": "unk", "harness": "unknown", "pattern": "x"}, "junk", None]}
    p = tmp_path / "ua.json"
    p.write_text(json.dumps(doc))
    got = ah.load_rules(str(p))
    assert [r[0] for r in got["rules"]] == ["ok_one"] and got["ua_max"] == 99 and got["to_closed"] == {"cursor-agent": "cursor"}
    assert len(got["problems"]) == 9 and all(set(x) == {"rule", "problem"} for x in got["problems"])
    for bad in ("", "{not json", json.dumps({"schema": 2}), json.dumps([1])):
        p.write_text(bad)
        r = ah.load_rules(str(p))
        assert r["rules"] == [] and r["problems"] == [{"rule": "", "problem": "unreadable_file"}]
    assert ah.load_rules(str(tmp_path / "missing.json"))["rules"] == []


def test_without_the_registry_only_the_eight_named_ids_are_believed(monkeypatch):
    monkeypatch.setattr(ah, "_brand", None)
    assert ah.classify_harness("curl/1", "claude-code") == ("claude-code", "x_cheaper_source")
    assert ah.classify_harness("curl/1", "windsurf") == ("other", "ua_rule:generic_http")
    assert ah.classify_harness("claude-cli/1", None) == ("claude-code", "ua_rule:claude_cli")
    assert ah.display_name("claude-code") == "Unknown"


def test_module_is_pure_and_never_builds_a_home_path():
    src = open(ah.__file__, encoding="utf-8").read()
    assert not re.search(r"Path\.home\(\)|expanduser\(\s*[\"']~|[\"']\.cheaper[\"']|/\.cheaper|os\.environ", src)
    assert "import brand" in src and "import app\n" not in src and "import metrics" not in src
