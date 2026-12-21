"""query_rewrite: the same bytes on every later call. A moved prefix costs the whole prompt.

A turn is decided only while it is the tail of the request; later calls replay only what was
applied. Each test is one way that rule could break: a restart, a shadow-to-on flip, a literal
request, a layer switched on mid-session, a turn nobody decided.
"""

import json
import os
import re
import stat

import pytest
import query_rewrite as qr
import rewrite_fixtures as rf
from rewrite_fixtures import ON, SHADOW, asst, body, chatty, run, user


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    rf.reset(monkeypatch)


def test_a_later_call_replays_the_earlier_rewrite_byte_for_byte():
    u0, u1, u2 = chatty(1), chatty(2), "ok next"
    r1, _ = run(body(user(u0)))
    r2, c2 = run(body(user(u0), asst(), user(u1)))
    r3, c3 = run(body(user(u0), asst(), user(u1), asst(), user(u2)))
    assert r1["messages"][0] != user(u0)
    assert r2["messages"][0] == r1["messages"][0], "the replayed turn must equal what was sent"
    assert json.dumps(r3["messages"][:3]) == json.dumps(r2["messages"]), "the prefix must not move"
    assert [b.replay for b in c2.blocks] == [True, False] and [b.replay for b in c3.blocks] == [True, True]


def test_a_turn_with_turns_after_it_and_no_decision_is_never_rewritten():
    old, tail = user(chatty(1)), user(chatty(2))
    out, ctx = run(body(old, asst(), tail))      # the layer was off, or new, when `old` was the tail
    assert out["messages"][0] is old, "an undecided earlier turn would move the cached prefix"
    assert out["messages"][2] != tail and ctx.applied


def test_a_shadow_run_decides_nothing_and_flipping_to_on_leaves_history_alone():
    u0, u1 = user(chatty(1)), user(chatty(2))
    out, ctx = run(body(u0), env=SHADOW)
    assert out["messages"][0] is u0 and ctx.reason == "ok" and not ctx.applied and len(rf.MEMO) == 0
    out, ctx = run(body(u0, asst(), u1), env=ON)
    assert out["messages"][0] is u0 and out["messages"][2] != u1


def test_a_literal_request_in_the_middle_decides_nothing_and_later_calls_resume():
    u0, u1, u2 = user(chatty(1)), user(chatty(2)), user("go")
    r1, _ = run(body(u0))
    lit = body(u0, asst(), u1)
    out, ctx = run(lit, headers={"x-cheaper-literal": "1"})
    assert out is lit and ctx.reason == "literal"
    out, _ = run(body(u0, asst(), u1, asst(), u2))
    assert out["messages"][0] == r1["messages"][0], "the earlier decision is replayed"
    assert out["messages"][2] is u1, "the literal turn was never decided and is not tail now"


def test_the_literal_header_leaves_the_request_exactly_as_written():
    b = body(user(chatty(1)))
    out, ctx = run(b, headers={"x-cheaper-literal": "1"})
    assert out is b and not ctx.applied and len(rf.MEMO) == 0
    out, _ = run(b, headers={"X-Cheaper-Literal": "true"})
    assert out is b
    out, ctx = run(b)                              # the control: no header, same body, it IS rewritten
    assert out is not b and ctx.applied


@pytest.mark.parametrize("v", ["0", "false", "off", "no", ""])
def test_a_false_literal_header_is_not_literal(v):
    assert run(body(user(chatty(1))), headers={"x-cheaper-literal": v})[1].applied


def test_a_restart_replays_through_the_durable_memo_and_forgets_without_it(tmp_path):
    path = str(tmp_path / "memo")
    u0, u1 = user(chatty(1)), user(chatty(2))
    r1, _ = run(body(u0), memo=qr.Memo(path))
    restarted, _ = run(body(u0, asst(), u1), memo=qr.Memo(path))
    assert restarted["messages"][0] == r1["messages"][0]
    forgetful, _ = run(body(u0, asst(), u1), memo=qr.Memo())
    assert forgetful["messages"][0] is u0, "pinned: a memory-only memo forgets, so it must not be the default"


def test_the_default_memo_is_the_durable_one(tmp_path):
    default = rf.REAL_DEFAULT_MEMO
    path = str(tmp_path / "m")
    assert default({"CHEAPER_REWRITE_MEMO": path}).path == path
    qr.reset_default()
    assert default({"CHEAPER_REWRITE_MEMO": ""}).path is None
    qr.reset_default()
    assert default({}).path.endswith(os.path.join(".cheaper", "rewrite_memo"))


def test_an_empty_memo_is_still_the_callers_memo():
    """An empty Memo is falsy (it has a length). `memo or default` once swapped it for the file-backed
    process-wide one, so a caller's fresh memo was ignored and a real file was written."""
    m = qr.Memo()
    assert len(m) == 0 and not m
    out, ctx = run(body(user(chatty(1))), memo=m)    # reaching default_memo would raise (see reset)
    assert ctx.applied and len(m) == 1


def test_the_memo_file_holds_digests_only_and_is_private(tmp_path):
    path = str(tmp_path / "sub" / "memo")
    run(body(user("ZZ-SENTINEL-" + chatty(1))), memo=qr.Memo(path), session="sess-ZZ-SENTINEL")
    raw = open(path).read()
    assert "ZZ-SENTINEL" not in raw and "sess" not in raw and "report" not in raw
    rows = raw.split("\n")[:-1]
    assert len(rows) == 1 and re.fullmatch(r"[0-9a-f]{32}", rows[0])
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_an_unwritable_memo_never_fails_the_request(tmp_path):
    blocked = tmp_path / "file"
    blocked.write_text("x")
    m = qr.Memo(str(blocked / "memo"))             # its parent is a file
    out, ctx = run(body(user(chatty(1))), memo=m)
    assert ctx.applied and m.write_errors == 1 and ctx.durable is False


def test_a_corrupt_memo_file_is_ignored_not_fatal(tmp_path):
    p = tmp_path / "memo"
    p.write_bytes(b"\xff\xfe not hex \n" + b"a" * 32 + b"\n")
    m = qr.Memo(str(p))
    assert not m.has("c", "h")
    assert m.add("c", "h") and m.has("c", "h")


def test_the_memo_is_bounded():
    m = qr.Memo(max_entries=3)
    for i in range(10):
        m.add("c", str(i))
    assert len(m) == 3 and m.has("c", "9") and not m.has("c", "0")


def test_the_conversation_key_survives_cache_control_and_our_own_rewrite():
    plain = body(user(chatty(1)))
    marked = body({"role": "user", "content": [{"type": "text", "text": chatty(1),
                                                 "cache_control": {"type": "ephemeral"}}]}, asst())
    assert qr.conv_key(plain) == qr.conv_key(marked) and qr.conv_key(plain).startswith("f:")
    assert qr.conv_key(plain, "abc") == "s:abc" and qr.conv_key(body(asst())) == ""
    assert run(plain)[1].conv == qr.conv_key(plain)


def test_two_conversations_do_not_share_decisions():
    shared = chatty(7)
    run(body(user(shared)), session="A")
    other, _ = run(body(user(shared), asst(), user(chatty(8))), session="B")
    assert other["messages"][0]["content"][0]["text"] == shared, "B never decided it, so B never replays it"
