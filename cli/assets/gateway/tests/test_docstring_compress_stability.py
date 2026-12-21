"""docstring_compress, prefix stability: a client re-sends its history every turn, and the provider's
cached prefix only survives if an earlier block comes out byte-identical every time.

The decision for a block may depend on messages[0..i] and on nothing else: not on later turns,
not on how old the block is, not on whether the memo remembers it."""

import pytest

import docstring_compress as dc
import layer_kit as lk
from docstring_fixtures import PLAIN, PLAIN_BODY_LINE, body, conv, dump, listing, mod, result_text

ON = {"CHEAPER_LAYER_DOCSTRING_COMPRESS": "on"}
SRC = mod(PLAIN)


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    if dc.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (dc.LAYER,))
    dc._SEEN.clear()


def run(b, memo=None):
    memo = dc.Memo() if memo is None else memo
    return dc.pre_forward(b, env=ON, sink=lk.MemorySink(), memo=memo)[0]


def pairs(n):
    out = []
    for k in range(n):
        out += [{"role": "assistant", "content": [{"type": "text", "text": f"step {k}"}]},
                {"role": "user", "content": f"go on {k}"}]
    return out


def later(msgs):
    return msgs + [{"role": "assistant", "content": [{"type": "text", "text": "Done."}]},
                   {"role": "user", "content": "Now fix render_widget please."},
                   {"role": "assistant", "content": [{"type": "tool_use", "id": "t2", "name": "Read",
                                                      "input": {"file_path": "/r/app/widgets.py"}}]},
                   {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t2",
                                                 "content": listing(SRC)}]}]


def test_a_later_mention_never_changes_an_earlier_block():
    alone = run(body(conv(SRC)))
    full = run(body(later(conv(SRC))))
    assert dump(alone["messages"]) == dump(full["messages"][:3])
    assert PLAIN_BODY_LINE not in result_text(full, 2)          # compressed, although turn 4 names it
    assert PLAIN_BODY_LINE in result_text(full, 6)              # the second read follows the mention: kept


def test_appending_turns_never_moves_an_earlier_block():
    base = later(conv(SRC))
    want = dump(run(body(base))["messages"])
    for n in (1, 3, 12, 40):
        got = run(body(base + pairs(n)))["messages"][: len(base)]
        assert dump(got) == want, n


def test_there_is_no_age_rule_the_block_is_the_same_on_its_first_and_its_hundredth_turn():
    seen = {dump(run(body(conv(SRC) + pairs(n)))["messages"][:3]) for n in (0, 1, 9, 60)}
    assert len(seen) == 1


def test_the_memo_only_saves_work_cold_warm_and_evicted_agree():
    b = body(later(conv(SRC)))
    memo = dc.Memo()
    cold, warm, tiny = run(b, memo), run(b, memo), run(b, dc.Memo(max_chars=1))
    assert dump(cold) == dump(warm) == dump(tiny) and len(memo) >= 2


def test_two_copies_of_one_file_at_different_positions_each_follow_their_own_window():
    out = run(body(later(conv(SRC))))
    assert result_text(out, 2) != result_text(out, 6)


def test_a_restart_cannot_change_a_result(monkeypatch):
    b = body(later(conv(SRC)))
    before = dump(run(b))
    monkeypatch.setattr(dc, "MEMO", dc.Memo())
    assert dump(run(b)) == before
