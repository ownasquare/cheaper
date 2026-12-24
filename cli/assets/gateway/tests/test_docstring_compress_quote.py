"""docstring_compress, quote-back: how often a later tool_use quotes text that only the original has.

The premise check (survey 4.1) is that the model cannot fetch the original, so a dropped docstring
line inside an Edit's `old_string` would fail on disk. The scan counts that, in shadow and on."""

import pytest

import docstring_compress as dc
import layer_kit as lk
from docstring_fixtures import PLAIN, body, conv, mod, tool_use

ON = {"CHEAPER_LAYER_DOCSTRING_COMPRESS": "on"}
SHADOW = {"CHEAPER_LAYER_DOCSTRING_COMPRESS": "shadow"}
SRC = mod(PLAIN)
DROPPED = "nodes. The walk order is stable across calls and does not depend on the"
KEPT = "def helper_10(x):\n    return x + 10"


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    if dc.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (dc.LAYER,))
    dc._SEEN.clear()


def edit_conv(**inp):
    return body(conv(SRC) + [tool_use("u1", file_path="/r/app/widgets.py", **inp),
                             {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "u1",
                                                           "content": "ok"}]}])


def scan(b, env=ON, session="s1"):
    sink = lk.MemorySink()
    _, ctx = dc.pre_forward(b, env=env, sink=sink, memo=dc.Memo(), session=session)
    return ctx.quote, sink


def test_a_dropped_line_in_an_anchor_key_is_the_failure_case():
    q, sink = scan(edit_conv(old_string="    " + DROPPED + "\n    x", new_string="y"))
    assert q == {"tool_use": 1, "quote_any": 1, "quote_dropped": 1, "quote_anchor": 1}
    ev = [e for e in sink.events if e.action == "quote_scan"][0]
    assert ev.detail == q and DROPPED not in repr(ev.detail)


def test_a_dropped_line_outside_an_anchor_key_is_a_hit_but_not_an_anchor_hit():
    q, _ = scan(edit_conv(old_string="unrelated old text here", new_string=DROPPED))
    assert q == {"tool_use": 1, "quote_any": 1, "quote_dropped": 1, "quote_anchor": 0}


def test_quoting_a_kept_line_is_any_but_not_dropped():
    q, _ = scan(edit_conv(old_string=KEPT, new_string="y"))
    assert q == {"tool_use": 1, "quote_any": 1, "quote_dropped": 0, "quote_anchor": 0}


def test_quoting_nothing_and_quoting_short_lines_count_only_as_a_tool_use():
    for old in ("something entirely different from the file", '"""', "x"):
        dc._SEEN.clear()
        q, _ = scan(edit_conv(old_string=old, new_string="y"))
        assert q == {"tool_use": 1, "quote_any": 0, "quote_dropped": 0, "quote_anchor": 0}, old


def test_shadow_counts_exactly_what_on_counts():
    b = edit_conv(old_string=DROPPED, new_string="y")
    on, _ = scan(b, ON)
    dc._SEEN.clear()
    shadow, _ = scan(b, SHADOW)
    assert on == shadow and shadow["quote_dropped"] == 1


def test_a_tool_use_is_counted_once_per_session_however_often_history_is_resent():
    b = edit_conv(old_string=DROPPED, new_string="y")
    assert scan(b)[0]["tool_use"] == 1
    assert scan(b)[0]["tool_use"] == 0                      # the same history again
    assert scan(b, session="other")[0]["tool_use"] == 1


def test_a_tool_use_before_the_block_is_not_counted():
    b = edit_conv(old_string=DROPPED, new_string="y")
    q, _ = scan(b)
    assert q["tool_use"] == 1                               # the Read that fetched it is earlier


def test_only_digests_of_lines_are_held_never_their_text():
    b = body(conv(SRC))
    import hashlib  # noqa: F401  (the digest is blake2b; the text must not be recoverable from the result)
    key = None
    memo = dc.Memo()
    dc.pre_forward(b, env=ON, sink=lk.MemorySink(), memo=memo)
    res = next(iter(memo._d.values()))
    assert res.dropped_only and all(isinstance(x, bytes) and len(x) == 8 for x in res.dropped_only | res.kept)
    assert DROPPED.encode() not in b"".join(res.dropped_only | res.kept)
