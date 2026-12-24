"""valid_extract lane audit: what the shared engine tests (test_repeat_hoist_layers.py) do not cover."""
from __future__ import annotations

import more_layers
import valid_extract as ve

ON = {"CHEAPER_LAYER_VALID_EXTRACT": "on"}
MSG = "the computed value must match the expected value for the tenant and the run"


def guard(i, comment="", msg=MSG):
    return ("def check%d(x):\n    if not isinstance(x, int):\n        raise TypeError(\n            \"%s\",%s\n"
            "        )\n    return x\n" % (i, msg, "  # " + comment if comment else ""))


def source(n, comment=False, msg=MSG):
    return "".join(guard(i, "reason %d" % i if comment else "", msg) for i in range(n))


def test_a_later_copy_with_its_own_comment_is_sent_in_full():
    src = source(5, comment=True)
    r = ve.transform_source(src)
    assert r.changed is False and r.text == src
    assert r.skipped.get("measured_repeat") == 2


def test_only_the_uncommented_later_copy_is_shortened():
    src = source(3) + guard(3, "ticket 41") + guard(4)
    r = ve.transform_source(src)
    assert r.edits == 1 and "# ticket 41" in r.text
    assert r.text.count("identical guard to") == 1


def test_a_hash_inside_the_message_is_not_a_comment():
    r = ve.transform_source(source(5, msg="item #7: " + MSG))
    assert r.edits == 2


def test_nothing_is_shortened_until_the_fourth_copy():
    assert ve.transform_source(source(3)).changed is False
    assert ve.transform_source(source(4)).edits == 1


def _run(env):
    rows = []
    body = {"model": "claude-sonnet-5", "max_tokens": 8,
            "messages": [{"role": "user", "content": "```python\n" + source(6) + "```\n"}]}
    ve.clear_memo()
    out, _, done = more_layers.apply_more(
        body, {}, req_headers={}, session="s", model="claude-sonnet-5",
        record_event=lambda layer, **kw: rows.append((layer, kw)), env=env)
    done({"status": 200, "usage_source": "body", "request_id": "r1"})
    return body, out, [kw for layer, kw in rows if layer == "valid_extract"]


def test_on_books_estimated_tokens_in_its_own_row_after_a_successful_call():
    body, out, rows = _run(ON)
    assert out["messages"][0]["content"] != body["messages"][0]["content"]
    assert len(rows) == 1 and rows[0]["tokens_avoided"] > 0 and rows[0]["token_class"] == "in_tok"


def test_shadow_and_the_disable_all_switch_book_nothing():
    for env in ({"CHEAPER_LAYER_VALID_EXTRACT": "shadow"}, {**ON, "CHEAPER_LAYERS_DISABLE": "1"}):
        body, out, rows = _run(env)
        assert out is body and rows == []
