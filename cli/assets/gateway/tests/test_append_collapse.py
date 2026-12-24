"""append_collapse against the concat-set spec, section 4: the cases it must leave alone, its kill switches, its
attribution and its latency bound. The shared collapse, short-run and `# keep` cases are in test_seq_fold_layers.py."""
from __future__ import annotations

import pytest

import append_collapse as ac
import layer_kit as lk
import more_layers as ml

RUN = "xs = []\nxs.append(1)\nxs.append(2)\nxs.append(3)\n"
ON = {"CHEAPER_LAYER_APPEND_COLLAPSE": "on"}
BODY = {"model": "m", "max_tokens": 8,
        "messages": [{"role": "user", "content": [{"type": "text", "text": "```python\n" + RUN + "```\n"}]}]}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("CHEAPER_FEATURES_FILE", str(tmp_path / "absent.json"))
    ac.clear_memo()
    ml.COUNTERS.reset()
    yield
    ml.COUNTERS.reset()


def test_the_name_is_registered_and_the_run_becomes_one_literal():
    assert "append_collapse" in lk.LAYERS
    assert ac.transform_source(RUN).text == "xs = [1, 2, 3]\n"


@pytest.mark.parametrize("src", [
    "xs = []\nxs.append(y)\nxs.append(y)\nxs.append(y)\n",                     # value is not a literal
    "xs = []\nxs.append(1)\nxs.append(y)\nxs.append(3)\n",                     # impure value splits the run
    "xs = []\nxs.append(xs)\nxs.append(xs)\nxs.append(xs)\n",                  # self reference
    "xs = []\nys = xs\nxs.append(1)\nxs.append(2)\nxs.append(3)\n",            # alias between bind and calls
    "xs = ys = []\nxs.append(1)\nxs.append(2)\nxs.append(3)\n",                # two names, one list
    "xs = make()\nxs.append(1)\nxs.append(2)\nxs.append(3)\n",                 # not a fresh literal
    "list = tuple\nxs = list()\nxs.append(1)\nxs.append(2)\nxs.append(3)\n",   # constructor rebound
    "self.xs = []\nself.xs.append(1)\nself.xs.append(2)\nself.xs.append(3)\n",  # receiver is not a plain name
    "xs = []\nfor i in range(3):\n    xs.append(1)\n    xs.append(2)\n    xs.append(3)\n",  # built in a loop
])
def test_code_it_must_not_change_is_left_alone(src):
    r = ac.transform_source(src)
    assert r.changed is False and r.text == src


@pytest.mark.parametrize("headers,env", [
    ({}, {**ON, "CHEAPER_LAYERS_DISABLE": "1"}),
    ({"x-cheaper-layers-off": "append_collapse"}, ON),
    ({"x-cheaper-layers-off": "all"}, ON),
    ({"x-cheaper-literal": "1"}, ON),
    ({}, {"CHEAPER_LAYER_APPEND_COLLAPSE": "off"}),
])
def test_every_kill_switch_returns_the_callers_body(headers, env):
    out, ctx = ac.pre_forward(BODY, headers=headers, env=env)
    assert out is BODY
    assert ac.pre_forward(BODY, env=ON)[0] is not BODY      # the control: without the switch it rewrites


def test_the_saving_is_booked_under_its_own_name_after_a_successful_call():
    rows = []
    _, _, done = ml.apply_more(BODY, {"x-api-key": "t"}, req_headers={}, session="s", model="m",
                               record_event=lambda layer, **kw: rows.append((layer, kw)), env=ON)
    assert rows == []                                        # nothing is booked before the call returns
    done({"status": 200, "usage_source": "body", "request_id": "r", "input_tokens": 5, "output_tokens": 1})
    assert [layer for layer, _ in rows] == ["append_collapse"]
    assert rows[0][1]["tokens_avoided"] > 0 and rows[0][1]["token_class"] == "in_tok"


def _block(runs):
    return "".join("x%d = []\nx%d.append(1)\nx%d.append(2)\nx%d.append(3)\n" % (i, i, i, i) for i in range(runs))


def test_a_block_past_the_cost_bound_is_left_whole():
    n = 1
    while (n + 1) * len(_block(n + 1)) <= ac.MAX_FOLD_COST:
        n += 1
    assert n >= 10 and len(_block(n + 1)) < 60_000           # under the engine's own size cap, so ours decides
    assert ac.transform_source(_block(n)).edits == n
    past = ac.transform_source(_block(n + 1))
    assert past.changed is False and past.text == _block(n + 1) and past.skipped == {"too_costly": 1}
