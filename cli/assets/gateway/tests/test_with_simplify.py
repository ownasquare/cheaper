"""with_simplify against the owner's spec section 6, plus the rebinding cases the name proof alone misses.

The engine tests (test_const_branch_layers.py) cover the plain constant and non-constant forms, the 50-token floor,
shadow/on/off and the literal header."""
from __future__ import annotations

import pytest

import layer_kit as lk
import with_simplify as ws

PAD = "# " + "padding " * 40 + "\n"
NULL = "from contextlib import nullcontext\n"
USE = "def f(x):\n    with nullcontext():\n        y = x + 1\n    return y\n"
ATTR_USE = "def f(x):\n    with contextlib.nullcontext():\n        y = x + 1\n    return y\n"
ON = {"CHEAPER_LAYER_WITH_SIMPLIFY": "on"}
# A manager that swallows errors, so dropping the `with` would change behaviour.
SWALLOW = ("class _S:\n    def __enter__(self):\n        pass\n    def __exit__(self, *a):\n        return True\n")


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    if ws.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + (ws.LAYER,))
    ws.clear_memo()


@pytest.mark.parametrize("src", [
    NULL + "from mylib import *\n" + USE,
    "import contextlib\n" + SWALLOW + "contextlib.nullcontext = _S\n" + ATTR_USE,
    "import contextlib\ndel contextlib.nullcontext\n" + ATTR_USE,
    NULL + "import contextlib\ncontextlib.nullcontext = None\n" + USE,
])
def test_a_block_that_may_rebind_nullcontext_is_left_intact(src):
    r = ws.transform_source(PAD + src)
    assert r.changed is False and r.text == PAD + src, r.text
    assert r.skipped.get("unproven_name") == 1, r.skipped


@pytest.mark.parametrize("src", [NULL + USE, NULL + "from contextlib import *\n" + USE, "import contextlib\n" + ATTR_USE])
def test_a_proven_nullcontext_is_still_simplified(src):
    r = ws.transform_source(PAD + src)
    assert r.changed and r.edits == 1 and "with " not in r.text, (r.skipped, r.text)


def _body():
    text = "run this\n```python\n" + PAD + NULL + USE + "```\n"
    return {"model": "m", "max_tokens": 8, "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}]}


@pytest.mark.parametrize("headers,env", [
    ({"x-cheaper-layers-off": "with_simplify"}, ON),
    ({"x-cheaper-layers-off": "all"}, ON),
    (None, dict(ON, CHEAPER_LAYERS_DISABLE="1")),
])
def test_both_kill_switches_stop_the_layer(headers, env):
    body = _body()
    out, ctx = ws.pre_forward(body, headers=headers, env=env, sink=lk.MemorySink())
    assert out is body and ctx is None


def test_the_saving_is_logged_as_estimated_tokens_with_its_basis():
    body, sink = _body(), lk.MemorySink()
    out, ctx = ws.pre_forward(body, env=ON, sink=sink)
    removed = len(body["messages"][0]["content"][0]["text"]) - len(out["messages"][0]["content"][0]["text"])
    ev = sink.events[-1]
    assert ev.layer == "with_simplify" and ev.action == "apply" and ev.applied
    assert removed > 0 and ctx.result.chars_removed == removed
    assert ev.est_tokens_avoided == int(removed / 3.5) and ev.est_basis == "chars_over_3.5_no_tokenizer"
