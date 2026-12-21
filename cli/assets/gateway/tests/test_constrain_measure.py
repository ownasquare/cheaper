"""Known-answer tests for ``scripts/constrain_measure.py`` (layer 2, constrained decoding).

The script backs the feasibility doc ``docs/infra-savings/2026-12-21-constrain-step-zero.md``: its
two reports decide whether a grammar-completion layer is worth building, so every expected value
below is computed BY HAND from the fixture, not copied from the script's own output.

What each group proves:

    find_json_span      the grammar probe: an object, an array of two or more, never a scalar or
                        a one-item array ("[1]" in prose), never a truncated value, unicode safe,
                        and a hard bound on how many start positions it tries
    classify_response   the split around the grammar-valid span: pre, valid, post, between
    transcripts         file selection, id merging across lines, the sidechain split, and above
                        all that NOTHING from a block (text, tool input, path) reaches the output
    analyze_calls       the ledger ceiling: bucket edges, unpriced calls, dollar shares
"""

from __future__ import annotations

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import constrain_measure as cm  # noqa: E402
import traffic_analysis as ta  # noqa: E402


# --------------------------------------------------------------------------- find_json_span

def test_object_in_prose_is_found_with_exact_offsets():
    text = 'x {"a": 1} y'
    # '{' is at index 2 and `{"a": 1}` is 8 characters, so the span is (2, 10).
    assert cm.find_json_span(text) == (2, 10)
    assert text[2:10] == '{"a": 1}'


def test_array_needs_two_items_and_empty_or_scalar_values_are_not_grammar():
    assert cm.find_json_span("[1, 2]") == (0, 6)
    assert cm.find_json_span("see [1] above") is None      # a citation marker, not a value
    assert cm.find_json_span("{}") is None                  # an empty object says nothing
    assert cm.find_json_span("plain text, no braces") is None
    assert cm.find_json_span("") is None


def test_truncated_value_is_not_valid():
    assert cm.find_json_span('{"a": ') is None
    assert cm.find_json_span('{"a": [1, 2') is None


def test_unicode_offsets_count_characters_not_bytes():
    text = 'é {"k": "ü"} ✓'
    # 'é' and ' ' occupy 0 and 1; `{"k": "ü"}` is 10 characters, so (2, 12).
    assert cm.find_json_span(text) == (2, 12)


def test_probe_count_is_bounded():
    valid = '{"a": 1}'
    # Seven invalid '{' then the valid object is the 8th start position: found.
    assert cm.find_json_span("{" * 7 + valid) is not None
    # Eight invalid '{' push the valid object to the 9th probe, past the bound of 8: refused.
    assert cm.find_json_span("{" * 8 + valid) is None


# ---------------------------------------------------------------------------- classify_response

def test_tool_call_splits_pre_valid_post_and_between():
    blocks = [("thinking", 400, None), ("text", 10, "x" * 10), ("tool_use", 30, None),
              ("text", 7, "y" * 7), ("tool_use", 9, None), ("text", 5, "z" * 5)]
    c = cm.classify_response(blocks)
    assert c == {"cls": "tool_call", "pre": 10, "post": 5, "between": 7, "valid": 39}


def test_tool_call_with_no_text_has_no_filler():
    c = cm.classify_response([("thinking", 90, None), ("tool_use", 4, None)])
    assert (c["cls"], c["pre"], c["post"], c["valid"]) == ("tool_call", 0, 0, 4)


def test_server_tool_use_counts_as_the_grammar_too():
    c = cm.classify_response([("text", 3, "abc"), ("server_tool_use", 6, None)])
    assert (c["cls"], c["pre"], c["post"]) == ("tool_call", 3, 0)


def test_json_whole_has_no_filler():
    c = cm.classify_response([("text", 8, '{"a": 1}')])
    assert c == {"cls": "json_whole", "pre": 0, "post": 0, "between": 0, "valid": 8}


def test_json_embedded_counts_prose_around_the_value():
    text = 'Here: {"a": 1} Done.'
    c = cm.classify_response([("text", len(text), text)])
    # '{' is at 6, the value ends at 14; 'Here:' (5) before, 'Done.' (5) after.
    assert c == {"cls": "json_embedded", "pre": 5, "post": 5, "between": 0, "valid": 8}


def test_a_json_code_fence_counts_its_markers_as_filler():
    # Documented overstatement: the fence markers are part of how the answer is written.
    text = '```json\n{"a": 1}\n```'
    c = cm.classify_response([("text", len(text), text)])
    assert (c["cls"], c["pre"], c["post"]) == ("json_embedded", 7, 3)


def test_prose_and_no_visible_text():
    assert cm.classify_response([("text", 18, "No structure here.")])["cls"] == "prose"
    assert cm.classify_response([("thinking", 50, None)])["cls"] == "no_visible_text"
    assert cm.classify_response([])["cls"] == "no_visible_text"


# -------------------------------------------------------------------------------- transcripts

SECRETS = ("SECRET-TEXT-ONE", "SECRET-TOOL-INPUT", "SECRET-PROSE", "SECRET-JSON", "SECRET-USER",
           "SECRET-THINKING", "sess-secret-id", "secret-cwd")


def _line(msg_id, blocks, *, out, side=False, kind="assistant"):
    return json.dumps({
        "type": kind, "isSidechain": side, "sessionId": "sess-secret-id", "cwd": "/secret-cwd",
        "message": {"id": msg_id, "role": "assistant", "content": blocks,
                    "usage": {"output_tokens": out}, "stop_reason": "tool_use"},
    }, separators=(",", ":"))


def _write_fixture(root):
    sub = root / "proj-a"
    sub.mkdir(parents=True)
    lines = [
        # m1: one API response over three lines; usage reads 5, 50, then 20, so the MAX (50) must
        # win and not the last line (20).
        _line("m1", [{"type": "thinking", "thinking": "SECRET-THINKING", "signature": "s"}], out=5),
        _line("m1", [{"type": "text", "text": "SECRET-TEXT-ONE"}], out=50),            # 15 chars
        _line("m1", [{"type": "tool_use", "id": "t", "name": "Bash",
                      "input": {"cmd": "SECRET-TOOL-INPUT"}}], out=20),
        # m2: prose only.
        _line("m2", [{"type": "text", "text": "SECRET-PROSE and nothing structured"}], out=7),
        # m3: JSON embedded: 'before ' + {"k":"SECRET-JSON"} + ' after'.
        _line("m3", [{"type": "text", "text": 'before {"k":"SECRET-JSON"} after'}], out=12),
        # m4: a sub-agent tool call with no text.
        _line("m4", [{"type": "tool_use", "id": "u", "name": "Read", "input": {}}], out=3, side=True),
        # a user line whose raw bytes CONTAIN the assistant marker (a nested object) must be
        # skipped on its real top-level type, and its tool_result text must never be read,
        json.dumps({"type": "user", "meta": {"type": "assistant"},
                    "message": {"role": "user", "content": [
                        {"type": "tool_result", "content": "SECRET-USER echo"}]}},
                   separators=(",", ":")),
        # an unrelated line type,
        json.dumps({"type": "api-request", "sessionId": "sess-secret-id"}, separators=(",", ":")),
        # and a malformed assistant line, which is counted and skipped.
        '{"type":"assistant", this is not json',
    ]
    (sub / "s1.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return sub / "s1.jsonl"


def test_known_answer_aggregate(tmp_path):
    _write_fixture(tmp_path)
    res = cm.analyze_transcripts(str(tmp_path), since_days=365, max_files=10)
    src, by = res["source"], res["by_class"]
    assert (src["files"], src["bad_lines"], src["assistant_lines"]) == (1, 1, 6)
    assert by["ALL"]["responses"] == 4
    assert by["ALL"]["out_tokens"] == 50 + 7 + 12 + 3        # the largest usage per id, summed
    assert by["tool_call"]["responses"] == 2                 # m1 and m4
    assert by["main:tool_call"]["responses"] == 1 and by["sub:tool_call"]["responses"] == 1
    # m1 has 15 characters of text before its tool call; m4 has none.
    assert by["tool_call"]["pre_chars"] == len("SECRET-TEXT-ONE") == 15
    assert by["tool_call"]["with_pre"] == 1 and by["tool_call"]["share_with_pre"] == 0.5
    assert by["tool_call"]["post_chars"] == 0
    assert by["tool_call"]["with_post"] == 0 and by["tool_call"]["share_with_post"] == 0.0
    assert by["prose"]["responses"] == 1
    # m3: 'before' (6) ahead of the value and 'after' (5) behind it; 5 // 4 = 1 estimated token.
    assert by["json_embedded"]["pre_chars"] == 6 and by["json_embedded"]["post_chars"] == 5
    assert by["json_embedded"]["with_pre"] == 1 and by["json_embedded"]["with_post"] == 1
    assert by["json_embedded"]["share_with_post"] == 1.0
    assert by["json_embedded"]["post_tokens_est"] == 1
    assert by["json_embedded"]["post_share_of_all_output"] == round(1 / 72, 6)
    assert "json_whole" not in by


def test_no_block_content_path_or_id_reaches_the_output(tmp_path):
    _write_fixture(tmp_path)
    res = cm.analyze_transcripts(str(tmp_path), since_days=365, max_files=10)
    blob = json.dumps(res)
    for secret in SECRETS + (str(tmp_path), "s1.jsonl", "proj-a", "Bash", "Read"):
        assert secret not in blob, secret
    assert len(blob) > 200                                   # not vacuous: the report is real


def test_old_files_non_jsonl_and_the_file_cap(tmp_path):
    new = _write_fixture(tmp_path)
    old_dir = tmp_path / "proj-b"
    old_dir.mkdir()
    old = old_dir / "old.jsonl"
    old.write_text(_line("o1", [{"type": "text", "text": "old"}], out=1) + "\n", encoding="utf-8")
    ancient = 1_000_000_000                                   # 2001, far outside any window
    os.utime(old, (ancient, ancient))
    (tmp_path / "notes.txt").write_text(_line("n1", [], out=1), encoding="utf-8")

    found = [p for _, _, p in cm.list_transcripts(str(tmp_path), since_days=30, max_files=10)]
    assert found == [os.path.realpath(str(new))]              # the old file and the .txt are out
    both = cm.list_transcripts(str(tmp_path), since_days=100000, max_files=10)
    assert len(both) == 2
    capped = [p for _, _, p in cm.list_transcripts(str(tmp_path), 100000, 1)]
    assert capped == [os.path.realpath(str(new))]


def test_byte_cap_skips_a_file_and_counts_it(tmp_path):
    f = _write_fixture(tmp_path)
    res = cm.analyze_transcripts(str(tmp_path), since_days=365, max_files=10,
                                 max_bytes=f.stat().st_size - 1)
    assert res["source"]["skipped_over_byte_cap"] == 1 and res["source"]["files"] == 0
    assert res["by_class"] == {}


def test_main_prints_json_for_the_transcripts_subcommand(tmp_path, capsys):
    _write_fixture(tmp_path)
    assert cm.main(["transcripts", "--root", str(tmp_path), "--since-days", "365"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["by_class"]["ALL"]["responses"] == 4


# ---------------------------------------------------------------------------------- requests

def _req(params, kind="api-request"):
    return json.dumps({"type": kind, "sessionId": "sess-secret-id", "params": params},
                      separators=(",", ":"))


def _write_requests(root):
    sub = root / "proj-r"
    sub.mkdir(parents=True)
    lines = [
        _req({"model": "SECRET-MODEL", "max_tokens": 10, "output_config": {"effort": "high"}}),
        _req({"model": "SECRET-MODEL", "output_config": {"effort": "low", "format": {"type": "x"}}}),
        _req({"max_tokens": 5, "tool_choice": {"type": "any"}, "SECRET-ODD-KEY": 1}),
        _req({"tool_choice": {"type": "auto"}}),
        _req({"stop_sequences": ["SECRET-STOP"]}),
        _req({}, kind="api-request-shape"),             # a different line type: not a request
        _req({"model": "m"}, kind="api-request-blob"),  # likewise
        '{"type":"api-request", broken',                 # counted as a bad line, not a request
    ]
    (sub / "r1.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_request_fields_known_answer_and_nothing_unlisted_is_printed(tmp_path):
    _write_requests(tmp_path)
    res = cm.analyze_requests(str(tmp_path), since_days=365, max_files=10)
    assert res["requests"] == 5 and res["source"]["bad_lines"] == 1
    assert res["with_output_config"] == 2 and res["with_output_config_format"] == 1
    # Two requests carry tool_choice and one carries stop_sequences: the counts differ on
    # purpose, so a counter wired to the wrong field cannot pass.
    assert res["with_tool_choice"] == 2 and res["with_stop_sequences"] == 1
    assert res["params_keys_recorded"] == {"_other": 1, "max_tokens": 2, "model": 2,
                                           "output_config": 2, "stop_sequences": 1,
                                           "tool_choice": 2}
    assert res["output_config_keys"] == {"effort": 2, "format": 1}
    blob = json.dumps(res)
    for secret in ("SECRET-MODEL", "SECRET-STOP", "SECRET-ODD-KEY", "sess-secret-id",
                   str(tmp_path), "r1.jsonl"):
        assert secret not in blob, secret


def test_request_byte_cap_skips_a_file_and_counts_it(tmp_path):
    _write_requests(tmp_path)
    size = (tmp_path / "proj-r" / "r1.jsonl").stat().st_size
    res = cm.analyze_requests(str(tmp_path), since_days=365, max_files=10, max_bytes=size - 1)
    assert res["source"]["skipped_over_byte_cap"] == 1 and res["requests"] == 0


def test_main_prints_json_for_the_requests_subcommand(tmp_path, capsys):
    _write_requests(tmp_path)
    assert cm.main(["requests", "--root", str(tmp_path), "--since-days", "365"]) == 0
    assert json.loads(capsys.readouterr().out)["requests"] == 5


# ------------------------------------------------------------------------------ analyze_calls

def _call(out, cost, served="claude-opus-4-5", sub=False):
    c = ta.Call()
    c.out, c.cost, c.served, c.sub = out, cost, served, sub
    return c


def test_ledger_buckets_edges_unpriced_calls_and_shares():
    calls = [
        _call(8, (1.0, 0, 0, 0.5, 0)),                                 # edge: last of "0-8"
        _call(9, (2.0, 0, 0, 1.5, 0), served="claude-sonnet-4-5"),     # edge: first of "9-32"
        _call(2049, (0, 0, 0, 6.0, 0), sub=True),                      # first of ">2048"
        _call(100, None, served="claude-haiku-4-5"),                   # unpriced: no dollars
    ]
    r = cm.analyze_calls(calls)
    assert r["population"] == {"calls": 4, "priced_calls": 3, "unpriced_calls": 1}
    t = r["totals"]
    # Priced spend is the sum of cost[:4] (fresh, cache read, cache write, output):
    # (1.0 + 0.5) + (2.0 + 1.5) + 6.0 = 11.0, of which output is 0.5 + 1.5 + 6.0 = 8.0.
    assert t["spend_usd"] == 11.0 and t["out_usd"] == 8.0
    assert t["output_share_of_spend"] == round(8.0 / 11.0, 6)
    assert t["mean_out_tokens_per_call"] == 541.5 and t["median_out_tokens"] == 9
    assert t["p99_out_tokens"] == 2049
    rows = {x["out_tokens_per_call"]: x for x in r["by_output_size"]}
    assert list(rows) == ["0-8", "9-32", "33-128", "129-512", "513-2048", ">2048"]
    assert [rows[k]["calls"] for k in rows] == [1, 1, 1, 0, 0, 1]
    assert rows["33-128"]["out_usd"] == 0.0                              # the unpriced call
    assert rows["9-32"]["cumulative_spend_share"] == round((0.5 + 1.5) / 11.0, 6)
    assert rows[">2048"]["cumulative_calls_share"] == 1.0
    assert r["small_output_calls_by_model_family"] == {"opus": 1, "sonnet": 1, "haiku": 1}
    assert r["subagent_calls"] == 1


def test_ledger_with_no_calls_does_not_divide_by_zero():
    r = cm.analyze_calls([])
    assert r["totals"]["output_share_of_spend"] is None
    assert r["totals"]["median_out_tokens"] is None
    assert all(x["calls"] == 0 for x in r["by_output_size"])


def test_ledger_zero_output_call_lands_in_the_first_bucket():
    r = cm.analyze_calls([_call(0, (1.0, 0, 0, 0.0, 0))])
    assert r["by_output_size"][0]["out_tokens_per_call"] == "0-8"
    assert r["by_output_size"][0]["calls"] == 1
