"""docstring_compress, scope: which blocks are read for editing and which are never touched."""

import pytest

import docstring_compress as dc
import layer_kit as lk
from docstring_fixtures import FILLER, PLAIN, PLAIN_BODY_LINE, PLAIN_FIRST, body, conv, listing, mod, result_text, tool_use

ON = {"CHEAPER_LAYER_DOCSTRING_COMPRESS": "on"}
SRC = mod(PLAIN)


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    if dc.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (dc.LAYER,))
    dc._SEEN.clear()


def run(b, env=ON, **kw):
    sink = lk.MemorySink()
    out, ctx = dc.pre_forward(b, env=env, sink=sink, memo=dc.Memo(), **kw)
    return out, ctx, sink


@pytest.mark.parametrize("path", ["/r/app/widgets.js", "/r/app/README.md"])
def test_a_read_of_a_non_python_file_is_not_touched(path):
    b = body(conv(SRC, path=path))
    out, _, sink = run(b)
    assert out is b and sink.by_layer(dc.LAYER)[0].detail["skips"] == {"no_py_hint": 1}


def test_a_pyi_file_and_a_bash_cat_of_a_py_file_count_as_python():
    out, _, _ = run(body(conv(SRC, path="/r/app/stubs.pyi")))
    assert PLAIN_BODY_LINE not in result_text(out)
    msgs = conv(SRC)
    msgs[1]["content"][1] = {"type": "tool_use", "id": "t1", "name": "Bash",
                             "input": {"command": "cat app/widgets.py"}}
    out, _, _ = run(body(msgs))
    assert PLAIN_BODY_LINE not in result_text(out)


def test_an_error_result_is_never_edited():
    msgs = conv(SRC)
    msgs[2]["content"][0]["is_error"] = True
    b = body(msgs)
    assert run(b)[0] is b


def test_assistant_text_is_never_edited():
    # one message only, so no block's window can hold the code and the plan alone decides
    b = body([{"role": "user", "content": "Fix it."},
              {"role": "assistant", "content": [{"type": "text", "text": "```python\n" + SRC + "\n```"}]}])
    assert run(b)[0] is b
    assert run(body([{"role": "assistant", "content": "```python\n" + SRC + "\n```"}]))[0]["messages"][0]["content"] \
        .count(PLAIN_BODY_LINE) == 1


def test_user_text_with_a_python_fence_is_compressed_and_the_rest_of_the_text_is_kept():
    text = "Here is the module, please look at it:\n```python\n" + SRC + "\n```\nthanks"
    out, _, _ = run(body([{"role": "user", "content": text}]))
    got = out["messages"][0]["content"]
    assert got.startswith("Here is the module") and got.endswith("\n```\nthanks")
    assert PLAIN_BODY_LINE not in got and PLAIN_FIRST in got
    b = body([{"role": "user", "content": "Here:\n```js\n" + SRC + "\n```\nthanks"}])
    assert run(b)[0] is b


def test_the_names_inside_a_pasted_fence_do_not_count_as_a_mention_but_prose_beside_it_does():
    fence = "```python\n" + SRC + "\n```\n"
    out, _, _ = run(body([{"role": "user", "content": "Look at this module:\n" + fence}]))
    assert PLAIN_BODY_LINE not in out["messages"][0]["content"]
    keep = body([{"role": "user", "content": "Why is render_widget slow? Here it is:\n" + fence}])
    assert run(keep)[0] is keep


def test_documentation_requests_leave_the_block_alone():
    b = body(conv(SRC, user="Please review the docstrings in this module."))
    out, _, sink = run(b)
    assert out is b and sink.by_layer(dc.LAYER)[0].detail["skips"] == {"doc_intent": 1}


def test_an_injected_system_reminder_does_not_count_as_the_users_intent():
    user = "Fix the layout bug.\n<system-reminder>Always review comments and docs.</system-reminder>"
    out, _, _ = run(body(conv(SRC, user=user)))
    assert PLAIN_BODY_LINE not in result_text(out)


def test_a_name_in_the_users_request_keeps_that_docstring():
    out, _, _ = run(body(conv(SRC, user="Fix render_widget so hidden nodes show.")))
    assert PLAIN_BODY_LINE in result_text(out)
    out, _, _ = run(body(conv(SRC, user="Fix the render and widget code path.")))
    assert PLAIN_BODY_LINE in result_text(out)


def test_a_name_in_a_tool_use_input_keeps_that_docstring_too():
    # A block's answer depends only on the messages at or before it, so the naming call has to come BEFORE the fetch.
    msgs = conv(SRC)
    msgs.insert(1, tool_use("t0", pattern="render_widget"))
    out, _, _ = run(body(msgs))
    assert PLAIN_BODY_LINE in result_text(out, msg=3)


def test_the_fetching_tool_use_is_a_fetch_not_a_mention_of_the_function():
    # `skip_id` leaves out the one call that fetched the block: its input names the file, not a mention.
    msgs = conv(SRC)
    msgs[1]["content"][1]["input"] = {"file_path": "/r/app/widgets.py", "note": "look at render_widget"}
    out, _, _ = run(body(msgs))
    assert PLAIN_BODY_LINE not in result_text(out)


MOD_SRC = ('"""Widget helpers for the layout code.\n\n' + "A long second paragraph of prose about layout. " * 12 +
           '\n"""\n\n' + FILLER)


def test_the_fetching_call_is_not_a_mention_of_the_module():
    # the Read call's path names `widgets`; that is how the file was fetched, not a mention of it
    out, _, _ = run(body(conv(MOD_SRC)))
    assert "[docstring trimmed" in result_text(out)
    kept = body(conv(MOD_SRC, user="Look at widgets please."))
    assert run(kept)[0] is kept


def _loop(first_user, rounds=8, src=SRC):
    msgs = [{"role": "user", "content": first_user}]
    for k in range(rounds):
        msgs += [{"role": "assistant", "content": [{"type": "tool_use", "id": f"u{k}", "name": "Read",
                                                    "input": {"file_path": f"/r/app/other{k}.py"}}]},
                 {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"u{k}", "content": "ok"}]}]
    msgs += [{"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "Read",
                                                "input": {"file_path": "/r/app/widgets.py"}}]},
             {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": listing(src)}]}]
    return body(msgs)


def test_the_request_many_rounds_back_still_counts():
    review = _loop("Please review the docstrings in this module.")
    out, _, sink = run(review)
    assert out is review and sink.by_layer(dc.LAYER)[0].detail["skips"] == {"doc_intent": 1}
    named = _loop("Fix render_widget so hidden nodes show.")
    assert run(named)[0] is named
    plain = _loop("Fix the layout bug.")
    assert PLAIN_BODY_LINE not in result_text(run(plain)[0], len(plain["messages"]) - 1)


def test_the_blocks_own_text_does_not_make_it_referenced():
    # the tool_result holds the name `render_widget` itself; that must not count as a mention
    out, _, _ = run(body(conv(SRC)))
    assert "render_widget" in result_text(out) and PLAIN_BODY_LINE not in result_text(out)
