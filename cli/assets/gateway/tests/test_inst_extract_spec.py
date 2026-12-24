"""Spec conformance of `inst_extract` (lstrip set, sections 2 and 8). Pins the promises that
`test_repeat_hoist_layers.py` does not. Doc: docs/infra-savings/2026-12-21-inst-extract.md, "Spec conformance"."""
from __future__ import annotations

import ast
import copy
import inspect
import json

import inst_extract as ie
import layer_kit as lk
import more_layers
import repeat_detect as rd
from metrics import Metrics

KEY = "CHEAPER_LAYER_INST_EXTRACT"
SENTINEL = "zz_private_sentinel_ident"
MODEL = "claude-sonnet-4-5"
BODY = ("        %s = self.side * self.scale\n"
        "        return %s * %s * 2 + self.offset\n") % (SENTINEL, SENTINEL, SENTINEL)


def klass(name, body=BODY, deco=""):
    return "class %s:\n%s    def area(self):\n%s" % (name, deco, body)


def fence(src):
    return "```python\n" + src + "```\n"


def request(*texts):
    return {"model": MODEL, "max_tokens": 77, "thinking": {"type": "enabled", "budget_tokens": 1024},
            "tools": [{"name": "t", "input_schema": {"type": "object"}}],
            "messages": [{"role": "user", "content": t} for t in texts]}


def five():
    return fence("".join(klass("A%d" % i) for i in range(5)))


def big(n_blocks):
    one = "".join(
        "class C%d:\n    def m(self, x):\n        total = x + self.a * %d\n        for i in range(total):\n"
        "            total += i * self.b\n        return total\n" % (i, i % 7) for i in range(40))
    return "".join(fence(one.replace("class C", "class K%dC" % b)) for b in range(n_blocks))


def run_apply_more(body, mode, status=200, source="body"):
    ie.clear_memo()
    rows = []

    def record_event(layer, **kw):
        rows.append((layer, kw))

    out, _headers, done = more_layers.apply_more(body, {}, req_headers={}, session="", model=MODEL,
                                                 record_event=record_event, env={KEY: mode})
    done({"status": status, "usage_source": source, "request_id": "r1"})
    return out, rows


def test_the_pattern_key_groups_functions_exactly_as_the_shared_dump_does_and_leaves_the_tree_unchanged():
    bodies = ["return 1", "return 1.0", "return True", "return 0.0", "return -0.0", "return 'a'", "return b'a'",
              "return u'a'", "return None", "return ...", "return me.x", "return me.y", "return me", "return other",
              "return Box.k + me.x", "return Crate.k + me.x", "global g", "global h", "return {**me.x}",
              "return {1: me.x}", "return f'{me.x!r}'", "return [1, 2]", "return (1, 2)", "pass"]
    src = "".join("class %s:\n    def a(%s, other):\n        %s\n" % (c, r, b.replace("me", r).replace("Box", c))
                  for c, r in (("Box", "me"), ("Crate", "self")) for b in bodies)
    tree = ast.parse(src)
    before = ast.dump(tree)
    keys, dumps = [], []
    for cls, fn in rd._class_fns(tree):
        keys.append(ie._key(fn, cls.name, rd._recv(fn)))
        dumps.append(rd.dump(fn, cls.name, rd._recv(fn)))
    assert len(keys) == 2 * len(bodies) and 1 < len(set(dumps)) < len(dumps)
    assert [[a == b for b in keys] for a in keys] == [[a == b for b in dumps] for a in dumps]
    assert ast.dump(tree) == before


def test_the_detector_never_deep_copies(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("deepcopy")

    monkeypatch.setattr(copy, "deepcopy", boom)
    ie.clear_memo()
    assert ie.transform_source("".join(klass("A%d" % i) for i in range(5))).edits == 2


def test_p95_added_latency_is_under_the_spec_200_ms():
    body = request(big(40))
    assert len(body["messages"][0]["content"]) > 200_000
    times = []
    # 40 samples, so p95 is a percentile: under 20 it is the single slowest run
    for _ in range(40):
        ie.clear_memo()                                   # a memo hit would time a dict lookup
        sink = lk.MemorySink()
        ie.pre_forward(body, sink=sink, env={KEY: "on"})
        assert sink.events[-1].action == "apply"
        times.append(sink.events[-1].overhead_ms)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS, sorted(times)


def test_the_budget_cuts_in_request_order_and_never_changes_earlier_bytes(monkeypatch):
    first, late = fence("".join(klass("A%d" % i) for i in range(5))), fence(klass("Z"))
    monkeypatch.setattr(ie, "MAX_REQUEST_CHARS", len(first))
    ie.clear_memo()
    one = ie.process_body(request(first))[0]["messages"][0]["content"]
    ie.clear_memo()
    out, agg = ie.process_body(request(first, late))
    ie.clear_memo()
    assert agg.edits == 2 and agg.skipped.get("budget") == 1
    assert out["messages"][0]["content"] == one and out["messages"][1]["content"] == late


def test_session_means_one_request_and_nothing_carries_to_the_next():
    ie.clear_memo()
    for n in range(8):
        _out, agg = ie.process_body(request(fence(klass("A%d" % n))))
        assert not agg.changed


def test_the_global_kill_switch_wins_over_on():
    body = request(five())
    out, ctx = ie.pre_forward(body, env={KEY: "on", lk.ENV_DISABLE_ALL: "1"})
    assert out is body and ctx is None


def test_a_decorated_method_with_equal_decorators_is_shortened_and_a_different_one_is_not():
    ie.clear_memo()
    same = "".join(klass("A%d" % i, deco="    @retry\n") for i in range(5))
    assert ie.transform_source(same).edits == 2
    mixed = "".join(klass("A%d" % i, deco="    @retry_%d\n" % i) for i in range(5))
    assert ie.transform_source(mixed).edits == 0


def test_only_message_text_changes_and_no_routing_module_is_imported():
    body = request(five())
    out, _rows = run_apply_more(body, "on")
    assert out["messages"][0]["content"] != body["messages"][0]["content"]
    for k in ("model", "max_tokens", "thinking", "tools"):
        assert out[k] is body[k], k
    for mod in (ie, rd):
        text = inspect.getsource(mod)
        assert "import router" not in text and "fingerprints" not in text and "import effort" not in text


def test_an_applied_extraction_is_logged_once_with_tokens_and_no_prompt_text():
    _out, rows = run_apply_more(request(five()), "on")
    assert [layer for layer, _ in rows] == ["inst_extract"]
    kw = rows[0][1]
    assert kw["tokens_avoided"] > 0 and kw["basis"] == "chars_over_3.5_no_tokenizer"
    assert kw["detail"]["edits"] == 2 and "dollars_avoided" not in kw
    assert SENTINEL not in json.dumps(rows, default=str)


def test_shadow_and_failed_calls_book_no_row():
    body = request(five())
    out, rows = run_apply_more(body, "shadow")
    assert out is body and rows == []
    assert run_apply_more(body, "on", status=500)[1] == []
    assert run_apply_more(body, "on", source="estimate")[1] == []


def test_the_events_carry_no_prompt_text():
    ie.clear_memo()
    sink = lk.MemorySink()
    for mode in ("shadow", "on"):
        ie.pre_forward(request(five()), sink=sink, env={KEY: mode})
    assert len(sink.events) == 2
    assert SENTINEL not in json.dumps([e.to_dict() for e in sink.events])


def test_dollars_are_a_separate_field_and_never_enter_routing_savings(tmp_path):
    m = Metrics(str(tmp_path / "m.db"))
    def routing():
        s = m.summary()
        s["timeseries"].pop("now")      # the clock at the read, not a routing figure
        return s

    before = routing()
    _out, rows = run_apply_more(request(five()), "on")
    layer, kw = rows[0]
    assert m.record_layer_event(layer, **kw) is True
    agg = m.layer_summary()["layers"]["inst_extract"]
    assert agg["tokens_avoided"] == kw["tokens_avoided"] and agg["dollars_avoided"] > 0
    assert routing() == before, "a layer row must not move the routing summary"
