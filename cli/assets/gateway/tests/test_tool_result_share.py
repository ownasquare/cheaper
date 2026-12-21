"""scripts/tool_result_share.py is a sanitizer: sizes and names out, no text, ever."""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "scripts"))

import tool_result_share as trs  # noqa: E402

CANARY = "SECRET-CANARY-4417"
USAGE = {"input_tokens": 100, "cache_read_input_tokens": 9000, "cache_creation_input_tokens": 0,
         "output_tokens": 5}


def asst(mid, *blocks, model="claude-sonnet-5-5"):
    return {"type": "assistant", "message": {"id": mid, "model": model, "usage": dict(USAGE),
                                             "content": list(blocks)}}


def use(tid, name, inp):
    return {"type": "tool_use", "id": tid, "name": name, "input": inp}


def res(tid, text, **kw):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tid, "content": text, **kw}]}}


def write(tmp_path, rows, name="s.jsonl"):
    p = tmp_path / name
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return str(p)


def scan(path, **kw):
    agg = trs.new_agg()
    trs.scan_file(path, agg, min_chars=kw.get("min_chars", 4000), cpt=4.0)
    return trs.report(agg, 4.0)


def test_nothing_from_a_transcript_survives_into_the_report_not_text_not_input_not_path(tmp_path):
    big = f"{CANARY} " + "x" * 5000
    rows = [asst("m1", {"type": "thinking", "thinking": CANARY, "signature": CANARY},
                 use("t1", "Bash", {"command": f"echo {CANARY}"}), use("t2", f"weird name {CANARY}", {})),
            res("t1", big), res("t2", [{"type": "text", "text": big}]),
            asst("m2", {"type": "text", "text": CANARY}), {"type": "summary", "summary": CANARY, "cwd": CANARY}]
    out = json.dumps(trs.report(_agg(write(tmp_path, rows)), 4.0)) + str(tmp_path)
    assert CANARY not in out.replace(str(tmp_path), "") and "weird name" not in out
    assert "other" in out, "an odd tool name is reported as 'other', not echoed"


def _agg(path):
    agg = trs.new_agg()
    trs.scan_file(path, agg, min_chars=4000, cpt=4.0)
    return agg


def test_sizes_counts_and_the_history_cap_are_right(tmp_path):
    rows = [asst("m1", use("t1", "Bash", {"c": 1})), res("t1", "y" * 8000),
            asst("m1", {"type": "text", "text": "same message id again: not a second call"}),
            asst("m2", use("t2", "Bash", {"c": 2})), res("t2", "short")]
    r = scan(write(tmp_path, rows))
    assert r["calls"] == 2 and r["results"] == 2 and r["results_large"] == 1 and r["chars_large"] == 8000
    assert r["prompt_tokens"] == 2 * 9100
    assert r["history_large_tokens_upper_bound"] == 2000          # only m2 sees the 8,000-char result
    assert r["by_tool"]["Bash"]["results_large"] == 1 and r["by_model"]["claude-sonnet-5-5"]["calls"] == 2


def test_the_history_never_exceeds_a_calls_own_prompt_size(tmp_path):
    rows = [asst("m1", use("t1", "Bash", {})), res("t1", "y" * 4_000_000), asst("m2", {"type": "text", "text": "x"})]
    r = scan(write(tmp_path, rows))
    assert r["history_large_tokens_upper_bound"] <= r["prompt_tokens"] and r["history_share_upper_bound"] <= 1.0


def test_a_compaction_line_resets_the_history_and_a_result_with_an_image_is_not_large(tmp_path):
    rows = [asst("m1", use("t1", "Bash", {})), res("t1", "y" * 8000), {"type": "user", "isCompactSummary": True},
            asst("m2", {"type": "text", "text": "x"}),
            asst("m3", use("t3", "Bash", {})),
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t3", "content": [
                {"type": "text", "text": "z" * 9000}, {"type": "image", "source": {}}]}]}},
            asst("m4", {"type": "text", "text": "x"})]
    r = scan(write(tmp_path, rows))
    assert r["history_large_tokens_upper_bound"] == 0 and r["results_large"] == 1


def test_a_repeated_call_after_a_large_result_is_counted_once_as_a_reissue(tmp_path):
    rows = [asst("m1", use("t1", "Bash", {"command": "a"})), res("t1", "y" * 6000),
            asst("m2", use("t2", "Bash", {"command": "a"})), res("t2", "y" * 6000),
            asst("m3", use("t3", "Bash", {"command": "a"})), res("t3", "short")]
    r = scan(write(tmp_path, rows))
    assert r["by_tool"]["Bash"]["reissued"] == 2 and r["by_tool"]["Bash"]["reissue_rate_of_large"] == 1.0


def test_bad_lines_and_files_with_no_calls_are_survived(tmp_path):
    p = tmp_path / "bad.jsonl"
    p.write_text("not json\n[]\n{}\n" + json.dumps(res("t9", "x")) + "\n", encoding="utf-8")
    r = scan(str(p))
    assert r["calls"] == 0 and r["history_share_upper_bound"] is None


def test_find_files_only_returns_recent_jsonl_files_newest_first(tmp_path):
    a, b = tmp_path / "a.jsonl", tmp_path / "b.jsonl"
    a.write_text("{}\n")
    b.write_text("{}\n")
    (tmp_path / "c.txt").write_text("x")
    os.utime(a, (1, 1))
    got = trs.find_files(str(tmp_path), since_days=1, max_files=10)
    assert got == [str(b)]


def _shorten_agg(path):
    agg = trs.new_agg()
    trs.scan_file(path, agg, min_chars=4000, cpt=4.0, shorten=trs.shortener())
    return agg


def test_shorten_mode_reports_only_lengths_skips_full_fidelity_tools_and_leaks_nothing(tmp_path):
    log = "\n".join(f"row {i:04d} filler filler filler" for i in range(600)) + f"\nERROR {CANARY}"
    rows = [asst("m1", use("t1", "Bash", {"c": 1}), use("t2", "Read", {"p": "f"})),
            res("t1", log), res("t2", log), asst("m2", {"type": "text", "text": "x"})]
    r = trs.report(_shorten_agg(write(tmp_path, rows)), 4.0)
    assert CANARY not in json.dumps(r)
    assert r["by_tool"]["Bash"]["chars_saved"] > 0 and r["by_tool"]["Read"]["chars_saved"] == 0
    assert 0 < r["history_saved_tokens_upper_bound"] < r["history_large_tokens_upper_bound"]


def test_without_shorten_nothing_is_saved_and_the_text_is_never_read_for_it(tmp_path):
    rows = [asst("m1", use("t1", "Bash", {})), res("t1", "y\n" * 5000), asst("m2", {"type": "text", "text": "x"})]
    r = scan(write(tmp_path, rows))
    assert r["chars_saved_by_layer_text_rules"] == 0 and r["history_saved_tokens_upper_bound"] == 0
