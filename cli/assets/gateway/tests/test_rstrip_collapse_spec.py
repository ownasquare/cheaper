"""Spec conformance for rstrip_collapse (rstrip set, sections 1 and 8). Verdicts: the "Spec conformance" section of
docs/infra-savings/2026-12-21-rstrip-collapse.md. The layer is imported as the gateway registers it: nothing is
patched into `layer_kit.LAYERS`. Expected values come from executing the source, not from hand-written text."""
from __future__ import annotations

import ast
import copy
import json
import sqlite3
from pathlib import Path

import pytest

import features as F
import layer_kit as lk
import metrics
import more_layers as ml
import rstrip_collapse as m

ON = {"CHEAPER_LAYER_RSTRIP_COLLAPSE": "on"}
SHADOW = {"CHEAPER_LAYER_RSTRIP_COLLAPSE": "shadow"}
CHAIN = "x = 'ba  '.rstrip().rstrip('a').rstrip()\n"
SHORT = "x = 'ba  '.rstrip().rstrip()\n"
# The spec's trap: applied one at a time these give 'xa'; merged into one argument they would give 'x'.
TRAP = "x = 'xabb'.rstrip('a').rstrip('b').rstrip('q')\n"


@pytest.fixture(autouse=True)
def _fresh_memo():
    m.clear_memo()


def fence(code):
    return "```python\n" + code + "```\n"


def body_of(*texts, model="claude-sonnet-5-5"):
    return {"model": model, "max_tokens": 8,
            "messages": [{"role": "user", "content": [{"type": "text", "text": t} for t in texts]}]}


def value(src):
    ns: dict = {}
    exec(compile(src, "<case>", "exec"), ns)
    return ns["x"]


def test_the_layer_is_registered_and_wired_as_shipped():
    assert "rstrip_collapse" in lk.LAYERS
    assert F.BY_ID["rstrip_collapse"].wired is True
    assert lk.layer_mode("rstrip_collapse", env={}) == "off"


def test_a_chain_of_three_is_collapsed_and_a_chain_of_two_is_left_intact():
    out = m.transform_source(CHAIN)
    assert out.changed and value(out.text) == value(CHAIN) and "rstrip" not in out.text
    short = m.transform_source(SHORT)
    assert short.changed is False and short.text == SHORT


def test_links_with_different_arguments_are_evaluated_in_order_never_merged():
    out = m.transform_source(TRAP)
    assert out.changed and value(out.text) == value(TRAP) == "xa"
    assert "xabb".rstrip("abq") == "x" != value(out.text)


def test_identical_pure_arguments_on_a_name_collapse_to_one_call():
    out = m.transform_source("y = s.rstrip('z').rstrip('z').rstrip('z')\n")
    assert out.changed and out.text == "y = s.rstrip('z')\n"


@pytest.mark.parametrize("src", [
    "y = s.rstrip('a').rstrip('b').rstrip('q')\n",           # different arguments on a name
    "y = s.rstrip(f()).rstrip(f()).rstrip(f())\n",           # an argument that runs code is not pure
    "y = s.rstrip(c[0]).rstrip(c[0]).rstrip(c[0])\n",
])
def test_an_impure_argument_leaves_the_chain_alone(src):
    out = m.transform_source(src)
    assert out.changed is False and out.text == src and out.skipped.get("not_provable") == 1


@pytest.mark.parametrize("src", [
    "# keep\n" + CHAIN,
    "# keep the chain\n# as written\n" + CHAIN,
    CHAIN.rstrip("\n") + "  # keep\n",
    "def f():\n    # KEEP\n    return 'ba  '.rstrip().rstrip('a').rstrip()\n",
    "x = ('ba  '\n     .rstrip()  # keep\n     .rstrip('a')\n     .rstrip())\n",
])
def test_a_keep_comment_on_or_directly_above_the_chain_leaves_the_block_alone(src):
    out = m.transform_source(src)
    assert out.changed is False and out.text == src and out.skipped.get("keep") == 1


def test_a_keep_marker_on_an_unrelated_statement_does_not_stop_the_fold():
    out = m.transform_source("# keep\ny = 1\n" + CHAIN)
    assert out.changed and value(out.text) == value(CHAIN)


def test_a_comment_inside_a_multi_line_chain_keeps_the_chain():
    src = "x = ('ba  '\n     .rstrip()  # why\n     .rstrip('a')\n     .rstrip())\n"
    out = m.transform_source(src)
    assert out.changed is False and out.text == src and out.skipped.get("comment") == 1


def test_a_comment_after_the_chain_does_not_stop_the_fold():
    out = m.transform_source(CHAIN.rstrip("\n") + "  # tail\n")
    assert out.changed and out.text.endswith("  # tail\n") and value(out.text) == value(CHAIN)


@pytest.mark.parametrize("src", [
    "x = f\"{'ba  '.rstrip().rstrip('a').rstrip()=}\"\n",
    "s = 'a '\nx = f'{s.rstrip().rstrip().rstrip()=}'\n",
    "x = f\"<{'ba  '.rstrip().rstrip('a').rstrip()}>\"\n",
])
def test_an_f_string_is_never_edited(src):
    out = m.transform_source(src)
    assert out.changed is False and out.text == src and out.skipped.get("fstring") == 1


def test_an_f_string_elsewhere_in_the_block_does_not_stop_the_fold():
    out = m.transform_source("y = f'{1}'\n" + CHAIN)
    assert out.changed and value(out.text) == value(CHAIN)


@pytest.mark.parametrize("env,headers", [
    ({}, None),
    ({"CHEAPER_LAYER_RSTRIP_COLLAPSE": "yes"}, None),
    (dict(ON, CHEAPER_LAYERS_DISABLE="1"), None),
    (ON, {"x-cheaper-layers-off": "rstrip_collapse"}),
    (ON, {"X-Cheaper-Layers-Off": "all"}),
])
def test_every_kill_switch_leaves_the_body_alone_and_records_nothing(env, headers):
    body, sink = body_of(fence(CHAIN)), lk.MemorySink()
    out, ctx = m.pre_forward(body, env=env, headers=headers, sink=sink)
    assert out is body and ctx is None and sink.events == []


def test_content_marked_as_needing_the_original_form_is_not_touched():
    body, sink = body_of(fence(CHAIN)), lk.MemorySink()
    out, ctx = m.pre_forward(body, env=ON, headers={"x-cheaper-literal": "1"}, sink=sink)
    assert out is body and ctx.applied is False and sink.events[0].reason == "literal"


@pytest.mark.parametrize("message", [
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": fence(CHAIN)}]},
    {"role": "assistant", "content": fence(CHAIN)},
    {"role": "user", "content": "```\n" + CHAIN + "```\n"},
])
def test_tool_results_assistant_turns_and_untagged_fences_are_never_read(message):
    body = {"model": "m", "max_tokens": 8, "messages": [message]}
    out, _ = m.pre_forward(body, env=ON)
    assert out is body


def test_the_callers_original_body_is_not_mutated():
    body = body_of(fence(CHAIN))
    before = copy.deepcopy(body)
    out, ctx = m.pre_forward(body, env=ON)
    assert ctx.applied and out != before and body == before


def test_no_prompt_text_reaches_the_event():
    sink = lk.MemorySink()
    _, ctx = m.pre_forward(body_of(fence("y = 'ZQCANARY'.rstrip().rstrip().rstrip()\n")), env=ON, sink=sink)
    assert ctx.applied and len(sink.events) == 1
    assert "ZQCANARY" not in json.dumps(sink.events[0].to_dict())


CHAIN_LINE = "v = s.rstrip().rstrip().rstrip()\n"


def big_block(i):
    return fence(CHAIN_LINE * 300 + "pad = 1\n" * 5500) + str(i)      # 900 calls in about 54,000 characters


@pytest.mark.parametrize("block", [
    CHAIN_LINE * 300,                                    # over the call budget only
    CHAIN_LINE + "pad = 1\n" * 7000,                     # over the character budget only
])
def test_each_request_budget_stops_the_second_block(block):
    first, second = fence(block) + "a", fence(block) + "b"
    out, ctx = m.pre_forward(body_of(first, second), env=ON)
    blocks = out["messages"][0]["content"]
    assert blocks[0]["text"] != first and blocks[1]["text"] == second
    assert ctx.result.skipped.get("request_budget") == 1


def test_one_request_scans_a_bounded_amount_and_an_appended_turn_keeps_the_earlier_bytes():
    first = body_of(big_block(0), big_block(1))
    out, ctx = m.pre_forward(first, env=ON)
    blocks = out["messages"][0]["content"]
    assert blocks[0]["text"] != big_block(0) and blocks[1]["text"] == big_block(1)
    assert ctx.result.skipped.get("request_budget") == 1
    out2, _ = m.pre_forward(body_of(big_block(0), big_block(1), fence(CHAIN)), env=ON)
    blocks2 = out2["messages"][0]["content"]
    assert blocks2[:2] == blocks[:2] and blocks2[2]["text"] != fence(CHAIN)   # a small later block still fits


def test_a_direct_process_text_call_has_no_request_budget():
    m.pre_forward(body_of(big_block(0), big_block(1)), env=ON)
    assert m.process_text(big_block(2)).changed


def test_a_cold_request_of_900k_characters_adds_less_than_200_ms_at_p95():
    body = body_of(*[big_block(i) for i in range(16)])
    times = []
    # 40 samples, so p95 is a percentile: under 20 it is the single slowest run
    for _ in range(40):
        m.clear_memo()
        with lk.timed() as t:
            _, ctx = m.pre_forward(body, env=ON)
        times.append(t.ms)
        assert ctx.result.edits == 300                   # the scanned block was really rewritten
    assert len(json.dumps(body)) > 900_000 and lk.p95(times) < lk.LATENCY_BUDGET_MS


def run_stage(tmp_path, env, status=200):
    ledger = metrics.Metrics(str(tmp_path / "ledger.db"))
    body = body_of(fence(CHAIN))
    out, _, done = ml.apply_more(body, {}, req_headers={}, session="s1", model=body["model"],
                                 record_event=ledger.record_layer_event, env=env)
    done({"status": status, "usage_source": "body", "request_id": "r1", "input_tokens": 9, "output_tokens": 2})
    with sqlite3.connect(tmp_path / "ledger.db") as c:
        rows = c.execute("SELECT layer, tokens_avoided, dollars_avoided, detail FROM layer_events").fetchall()
        routing = c.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
    return body, out, rows, routing


def test_an_applied_collapse_is_logged_with_tokens_and_dollars_apart_from_routing(tmp_path):
    body, out, rows, routing = run_stage(tmp_path, ON)
    assert out != body and len(rows) == 1 and routing == 0
    layer, tokens, dollars, detail = rows[0]
    assert layer == "rstrip_collapse" and tokens > 0 and dollars > 0 and dollars != tokens
    assert set(json.loads(detail)) == {"edits", "chars_removed"}           # counts only, no text


@pytest.mark.parametrize("env,status", [(SHADOW, 200), (ON, 500)])
def test_a_shadow_run_and_a_failed_call_log_no_saving(tmp_path, env, status):
    _, _, rows, _ = run_stage(tmp_path, env, status)
    assert rows == []


def test_the_layer_imports_nothing_from_routing_and_nothing_that_leaves_the_machine():
    app = Path(m.__file__).parent
    allowed = {"__future__", "ast", "io", "threading", "tokenize", "re", "typing", "hashlib", "collections",
               "dataclasses", "chain_fold", "code_layer", "layer_kit"}
    seen = set()
    for name in ("rstrip_collapse.py", "chain_fold.py", "code_layer.py"):
        for node in ast.walk(ast.parse((app / name).read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                seen |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom):
                seen.add((node.module or "").split(".")[0])
    assert "chain_fold" in seen and seen <= allowed, seen - allowed
