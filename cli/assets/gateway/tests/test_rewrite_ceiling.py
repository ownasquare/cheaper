"""Known-answer tests for ``scripts/rewrite_ceiling.py``.

The script is the only reader of the Claude Code transcript that the rewrite layer's feasibility
numbers come from. Two things must hold, and each has a test that would fail without it:

  1. It NEVER emits what it read. A sentinel planted in a user prompt, in a tool result, in a
     path-like token and in a session id must not appear in the JSON, the summary or stdout.
  2. Its numbers are right, computed here BY HAND from the fixture, not from the script.

Fixture, one thread plus a resumed copy of its first record:

    u1   the user's prompt: N lines "Please check item i of the configuration carefully." The only
         change `compress` makes is dropping "Please " (7 chars) from each line, so the saving is
         known without running it.
    a1   a call: fresh 10, read 0, 5m write 1000      -> 10 + 1.25*1000                = 1260
    tr   a tool result carrying the sentinel          -> never parsed, never counted
    a2   a call: fresh 5, read 1000, 5m write 100     -> 5 + 0.1*1000 + 1.25*100       = 230
    a2'  the same message id again                    -> counted once
    m    an isMeta record and a system-reminder block -> not the user's words
    s    a short prompt                               -> counted as a block, below the floor
"""

from __future__ import annotations

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import query_rewrite as qr  # noqa: E402  (path added by conftest)
import rewrite_ceiling as rc  # noqa: E402

SENTINEL = "ZZ-SENTINEL-PRIVATE-7731"
N = 20


def _line(**o):
    return json.dumps(o, separators=(",", ":"))


def _prompt():
    lines = [f"Please check item {i} of the configuration carefully." for i in range(N)]
    return "\n".join(lines) + "\nsee /srv/" + SENTINEL + "/x.py"


def _usage(fresh, read, w5):
    return {"input_tokens": fresh, "cache_read_input_tokens": read, "output_tokens": 9,
            "cache_creation_input_tokens": w5,
            "cache_creation": {"ephemeral_5m_input_tokens": w5, "ephemeral_1h_input_tokens": 0}}


def _records():
    u1 = _line(type="user", uuid="u1", isSidechain=False, sessionId="sess-" + SENTINEL,
               message={"role": "user", "content": [{"type": "text", "text": _prompt()}]})
    a1 = _line(type="assistant", isSidechain=False,
               message={"id": "msg_1", "role": "assistant", "usage": _usage(10, 0, 1000),
                        "content": [{"type": "text", "text": "ok"}]})
    tr = _line(type="user", uuid="u2", isSidechain=False, toolUseResult={"x": SENTINEL},
               message={"role": "user", "content": [
                   {"type": "tool_result", "tool_use_id": "t", "content": SENTINEL * 80}]})
    a2 = _line(type="assistant", isSidechain=False,
               message={"id": "msg_2", "role": "assistant", "usage": _usage(5, 1000, 100),
                        "content": [{"type": "text", "text": "ok"}]})
    meta = _line(type="user", uuid="u3", isMeta=True, isSidechain=False,
                 message={"role": "user", "content": [{"type": "text", "text": SENTINEL * 200}]})
    rem = _line(type="user", uuid="u4", isSidechain=False, message={"role": "user", "content": [
        {"type": "text", "text": "<system-reminder>" + SENTINEL * 200 + "</system-reminder>"}]})
    short = _line(type="user", uuid="u5", isSidechain=False,
                  message={"role": "user", "content": "Please look at this."})
    return [u1, a1, tr, a2, a2, meta, rem, short]


@pytest.fixture()
def root(tmp_path):
    proj = tmp_path / "projects" / "-home-proj"
    proj.mkdir(parents=True)
    (proj / "s1.jsonl").write_text("\n".join(_records()) + "\n", encoding="utf-8")
    # a resumed session copies the first record: it must be counted once, not twice
    (proj / "s2.jsonl").write_text(_records()[0] + "\n", encoding="utf-8")
    os.utime(proj / "s2.jsonl", (1_000_000, 1_000_000))      # older: scanned second, the copy loses
    return str(tmp_path / "projects")


def test_counts_are_the_hand_computed_ones(root):
    r = rc.analyze([root])
    before = len("\n".join(_prompt().split("\n")))
    saved = (before + 3) // 4 - (before - 7 * N + 3) // 4
    assert r["source"]["files"] == 2
    assert r["source"]["calls"] == 2                      # msg_2 twice counts once
    assert r["source"]["duplicate_records_skipped"] == 2  # msg_2 again, u1 in the resumed copy
    assert r["census"]["text_blocks"] == {"main.all": 2, "main.ge_floor": 1}
    assert r["compression"]["ge_floor_blocks"] == 1
    assert r["compression"]["applied_blocks"] == 1
    assert r["compression"]["tokens_before_applied"] == {"main": (before + 3) // 4}
    assert r["compression"]["tokens_after_applied"] == {"main": (before - 7 * N + 3) // 4}
    assert r["value"]["total_input_spend_equiv_tokens"] == round(1260 + 230)
    # the block came before both calls: its removed tokens are written once, then read twice
    assert r["value"]["lifetime_equiv_tokens"] == {"main": round(saved * (1.25 + 0.1 * 2))}
    assert r["break_even"]["mean_prefix_tokens_at_applied_blocks"] == 1010   # the first call's prompt


def test_nothing_it_read_is_in_what_it_wrote(root, tmp_path, capsys):
    out = tmp_path / "ceiling.json"
    assert rc.main(["--root", root, "--json-out", str(out)]) == 0
    stdout = capsys.readouterr().out
    assert rc.main(["--root", root, "--summary"]) == 0
    stdout += capsys.readouterr().out
    written = out.read_text(encoding="utf-8")
    for blob in (stdout, written):
        assert blob.strip(), "an empty output would pass the checks below for nothing"
        assert SENTINEL not in blob
        assert "sess-" not in blob and "projects" not in blob and "s1.jsonl" not in blob
        assert "/srv/" not in blob and "-home-proj" not in blob


def test_only_numbers_and_fixed_labels_come_out(root):
    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                assert isinstance(k, str) and len(k) < 80
                yield from walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                yield from walk(v)
        else:
            yield x
    leaves = list(walk(rc.analyze([root])))
    assert len(leaves) > 20
    for v in leaves:
        assert v is None or isinstance(v, (int, float, bool)) or (isinstance(v, str) and len(v) < 120)


def test_a_missing_root_is_an_empty_report_not_an_error(tmp_path):
    r = rc.analyze([str(tmp_path / "nope")])
    assert r["source"]["files"] == 0 and r["census"]["text_blocks"] == {}
    assert r["value"]["share_of_input_spend"] is None


def test_a_torn_line_is_counted_not_fatal(tmp_path):
    proj = tmp_path / "p" / "q"
    proj.mkdir(parents=True)
    (proj / "x.jsonl").write_text(_records()[0] + "\n" + '{"type":"user","message":{"role"' + "\n",
                                  encoding="utf-8")
    r = rc.analyze([str(tmp_path / "p")])
    assert r["source"]["parse_errors"] == 1 and r["compression"]["applied_blocks"] == 1


def test_the_rewrite_module_it_measures_is_the_shipped_one():
    assert rc.qr is qr
