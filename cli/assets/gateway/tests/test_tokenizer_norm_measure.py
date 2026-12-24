"""Known-answer tests for ``scripts/tokenizer_norm_measure.py``.

The script is how the owner decides which rules may be approved, so a wrong "approve" here would switch a rule on
for real traffic. Every expected value is worked out by hand from a tiny sample. The token counters below are fakes
with a known shape: one charges a token per whitespace RUN (like a BPE pre-tokenizer, where collapsing a run saves
nothing), one charges per character.
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import urllib.error

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import tokenizer_norm_measure as tm  # noqa: E402

RUN_COUNTER = lambda t: len(re.findall(r"\S+|\s+", t))          # noqa: E731  a word or a whitespace run is a token
CHAR_COUNTER = len                                               # one token per character


def test_chars_only_report_matches_a_hand_count():
    rep = tm.measure(["a   b", "clean text"], None)
    row = rep["rows"]["inline_ws"]
    assert rep["counter"] == "chars" and rep["suggest"] == []
    assert (row["changed"], row["chars_removed"], row["bytes_removed"]) == (1, 2, 2)
    assert row["tokens_before"] is None and rep["rows"]["all_applicable"]["changed"] == 1
    assert rep["rows"]["nbsp"]["changed"] == 0 and rep["calls"] == 0


def test_nbsp_removes_bytes_not_characters():
    row = tm.measure(["a\u00a0b"], None)["rows"]["nbsp"]
    assert (row["changed"], row["chars_removed"], row["bytes_removed"]) == (1, 0, 1)


def test_a_counter_that_charges_per_whitespace_run_approves_nothing():
    samples = ["a   b  c"] * 5
    rep = tm.measure(samples, RUN_COUNTER, min_samples=2)
    row = rep["rows"]["inline_ws"]
    assert row["counted"] == 5 and row["tokens_delta"] == 0 and rep["suggest"] == []


def test_a_counter_that_charges_per_character_approves_the_rules_that_shorten_text():
    samples = ["a   b  \n\n\n\nc \u00a0 d  "] * 4
    rep = tm.measure(samples, CHAR_COUNTER, min_samples=2)
    assert rep["rows"]["inline_ws"]["tokens_delta"] < 0 and rep["rows"]["inline_ws"]["worse"] == 0
    assert {"inline_ws", "trailing_ws", "blank_lines"} <= set(rep["suggest"])
    assert "nbsp" not in rep["suggest"]                  # one character for one character: no gain, no approval
    assert "space_before_punct" not in rep["suggest"]    # never suggested: it is observe-only


def test_too_few_changed_samples_is_not_enough_to_approve():
    rep = tm.measure(["a   b"] * 3, CHAR_COUNTER, min_samples=30)
    assert rep["rows"]["inline_ws"]["tokens_delta"] < 0 and rep["suggest"] == []


def test_one_sample_that_gets_worse_blocks_the_approval():
    def counter(t):
        return len(t) + (50 if t == "x y" else 0)        # the normalized form of one sample costs MORE
    rep = tm.measure(["a   b"] * 3 + ["x   y"], counter, min_samples=2)
    row = rep["rows"]["inline_ws"]
    assert row["worse"] == 1 and "inline_ws" not in rep["suggest"]


def test_a_failing_counter_stops_that_variant_and_says_why():
    def boom(t):
        raise RuntimeError("count_tokens HTTP 429")
    rep = tm.measure(["a   b"] * 3, boom, min_samples=1)
    assert rep["rows"]["inline_ws"]["stopped"] == "error:RuntimeError" and rep["suggest"] == []


def test_the_call_cap_is_honored():
    rep = tm.measure(["a   b"] * 50, CHAR_COUNTER, min_samples=1, max_calls=10)
    assert rep["calls"] <= 10 and any(r["stopped"] == "max_calls" for r in rep["rows"].values())


def test_read_samples_walks_directories_filters_and_skips_unreadable(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.md").write_text("one   two")
    (tmp_path / "sub" / "b.md").write_text("three")
    (tmp_path / "c.txt").write_text("skipped by the glob")
    (tmp_path / "bad.md").write_bytes(b"\xff\xfe\x00bad")
    (tmp_path / "blank.md").write_text("  \n ")
    assert sorted(tm.read_samples([str(tmp_path)], "*.md")) == ["one   two", "three"]
    assert len(tm.read_samples([str(tmp_path)], "*.md", max_files=1)) == 1
    assert tm.read_samples([str(tmp_path / "missing")]) == []


def test_anthropic_counter_sends_the_key_and_the_model_and_never_leaks_the_key(monkeypatch):
    seen = {}

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, timeout=None):
        seen["url"] = req.full_url
        seen["key"] = req.get_header("X-api-key")
        seen["body"] = json.loads(req.data)
        return Resp(b'{"input_tokens": 42}')

    monkeypatch.setattr(tm.urllib.request, "urlopen", fake)
    assert tm.anthropic_counter("claude-opus-5-5", "SECRET-KEY-VALUE")("hello") == 42
    assert seen["url"].endswith("/v1/messages/count_tokens") and seen["key"] == "SECRET-KEY-VALUE"
    assert seen["body"] == {"model": "claude-opus-5-5", "messages": [{"role": "user", "content": "hello"}]}

    def deny(req, timeout=None):
        raise urllib.error.HTTPError(req.full_url, 401, "no", {}, None)

    monkeypatch.setattr(tm.urllib.request, "urlopen", deny)
    with pytest.raises(RuntimeError) as e:
        tm.anthropic_counter("m", "SECRET-KEY-VALUE")("hello")
    assert "401" in str(e.value) and "SECRET-KEY-VALUE" not in str(e.value)

    monkeypatch.setattr(tm.urllib.request, "urlopen", lambda req, timeout=None: Resp(b'{"nope": 1}'))
    with pytest.raises(RuntimeError):
        tm.anthropic_counter("m", "k")("hello")


def test_main_prints_counts_only_never_sample_text(tmp_path, capsys):
    (tmp_path / "a.md").write_text("PRIVATE-MARKER-123   keep   going  \n\n\n\nend")
    assert tm.main([str(tmp_path), "--glob", "*.md"]) == 0
    out = capsys.readouterr().out
    assert "PRIVATE-MARKER" not in out and "inline_ws" in out and "NOT a token count" in out
    assert tm.main([str(tmp_path), "--glob", "*.md", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["counter"] == "chars" and doc["rows"]["inline_ws"]["changed"] == 1


def test_main_refuses_the_provider_counter_without_a_key_or_a_placeable_model(tmp_path, capsys, monkeypatch):
    (tmp_path / "a.md").write_text("a   b")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert tm.main([str(tmp_path), "--counter", "anthropic", "--model", "claude-opus-5-5"]) == 2
    monkeypatch.setenv("ANTHROPIC_API_KEY", "SECRET-KEY-VALUE")
    assert tm.main([str(tmp_path), "--counter", "anthropic", "--model", "gpt-5"]) == 2
    err = capsys.readouterr().err
    assert "SECRET-KEY-VALUE" not in err
    assert tm.main([str(tmp_path / "nothing-here")]) == 2


def test_render_shows_the_suggested_entry_for_the_tokenizer_in_use():
    rep = tm.measure(["a   b"] * 3, CHAR_COUNTER, min_samples=2)
    text = tm.render(rep, "anthropic:4.7+")
    assert '{"anthropic:4.7+": [' in text and "the owner decides" in text
