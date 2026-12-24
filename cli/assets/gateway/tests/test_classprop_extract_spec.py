"""Spec conformance of `classprop_extract` (rstrip set, sections 2, 7 and 8). Pins the promises that
`test_repeat_hoist_layers.py` does not. Doc: docs/infra-savings/2026-12-21-classprop-extract.md, "Spec conformance"."""
from __future__ import annotations

import inspect
import json

import classprop_extract as cp
import inst_extract as ie
import layer_kit as lk
import more_layers
from metrics import Metrics

KEY = "CHEAPER_LAYER_CLASSPROP_EXTRACT"
SENTINEL = "zz_private_sentinel_ident"
MODEL = "claude-sonnet-4-5"
N = cp.THRESHOLD + 2                      # copies sent: two past the number kept in full
BODY = ("        %s = str(self._label).strip()\n"
        "        return %s.title() if %s else 'unnamed'\n") % (SENTINEL, SENTINEL, SENTINEL)


def klass(name, body=BODY, deco="    @property\n", head="    def label(self):\n"):
    return "class %s:\n%s%s%s" % (name, deco, head, body)


def many(n=N, **kw):
    return "".join(klass("A%d" % i, **kw) for i in range(n))


def fence(src):
    return "```python\n" + src + "```\n"


def request(*texts):
    return {"model": MODEL, "max_tokens": 77, "messages": [{"role": "user", "content": t} for t in texts]}


def shortened(src):
    cp.clear_memo()
    return cp.transform_source(src)


def run_apply_more(body, mode):
    cp.clear_memo()
    rows = []
    out, _headers, done = more_layers.apply_more(
        body, {}, req_headers={}, session="", model=MODEL,
        record_event=lambda layer, **kw: rows.append((layer, kw)), env={KEY: mode})
    done({"status": 200, "usage_source": "body", "request_id": "r1"})
    return out, rows


def test_three_copies_are_untouched_and_the_fourth_is_shortened():
    assert cp.THRESHOLD == 3
    assert shortened(many(2)).edits == 0
    assert shortened(many(3)).edits == 0
    r = shortened(many(4))
    assert r.edits == 1 and r.text.startswith(many(3)) and "identical to A0.label above" in r.text


def test_a_unique_property_is_sent_in_full():
    src = "".join(klass("A%d" % i, body="        return self._a%d\n" % i) for i in range(N + 2))
    r = shortened(src)
    assert r.edits == 0 and r.text == src


def test_a_body_that_names_its_own_class_is_never_shortened():
    src = "".join(klass("A%d" % i, body="        return A%d.registry_of_names[self.identifier]\n" % i)
                  for i in range(N))
    r = shortened(src)
    assert r.edits == 0 and r.skipped.get("class_specific") == N


def test_a_body_using_super_or_a_private_name_is_never_shortened():
    for body in ("        return super().label.strip().title() + self.suffix\n",
                 "        return self.__private_label.strip().title() + self.suffix\n"):
        r = shortened(many(body=body))
        assert r.edits == 0 and r.skipped.get("class_specific") == N, body


def test_a_setter_pointer_says_which_accessor_it_points_at():
    body = ("        cleaned = str(value).strip().lower()\n"
            "        self._label = cleaned or 'unnamed'\n")
    r = shortened(many(body=body, deco="    @label.setter\n", head="    def label(self, value):\n"))
    assert r.edits == 2 and "identical to A0.label setter above" in r.text
    assert "identical to A0.label above" in shortened(many()).text


def test_the_original_block_stays_in_a_memory_only_cache():
    cp.clear_memo()
    src = many()
    out = cp.process_body(request(fence(src)))[0]["messages"][0]["content"]
    block = out[len("```python\n"):-len("```\n")]
    assert block != src and cp.original_of(block) == src
    assert cp.original_of(src) is None
    cp.clear_memo()
    assert cp.original_of(block) is None


def test_the_original_cache_is_bounded(monkeypatch):
    monkeypatch.setattr(cp, "ORIGINALS_MAX", 2)
    cp.clear_memo()
    outs = []
    for k in range(4):
        src = many(body=BODY + "        # v%d\n" % k).replace("'unnamed'", "'unnamed%d'" % k)
        outs.append(cp.process_body(request(fence(src)))[0]["messages"][0]["content"][len("```python\n"):-4])
    assert [cp.original_of(o) is not None for o in outs] == [False, False, True, True]


def test_the_callers_own_body_is_never_changed():
    body = request(fence(many()))
    before = json.dumps(body)
    out, _rows = run_apply_more(body, "on")
    assert out["messages"][0]["content"] != body["messages"][0]["content"] and json.dumps(body) == before


def test_an_applied_extraction_is_logged_under_this_layer_with_tokens_and_no_prompt_text():
    _out, rows = run_apply_more(request(fence(many())), "on")
    assert [layer for layer, _ in rows] == ["classprop_extract"]
    kw = rows[0][1]
    assert kw["tokens_avoided"] > 0 and kw["basis"] == "chars_over_3.5_no_tokenizer" and kw["detail"]["edits"] == 2
    assert SENTINEL not in json.dumps(rows, default=str)


def test_shadow_books_no_row_and_every_kill_switch_leaves_the_body():
    body = request(fence(many()))
    out, rows = run_apply_more(body, "shadow")
    assert out is body and rows == []
    for env, headers in (({KEY: "off"}, {}), ({KEY: "on", lk.ENV_DISABLE_ALL: "1"}, {}),
                         ({KEY: "on"}, {lk.KILL_HEADER: "classprop_extract"})):
        cp.clear_memo()
        out, ctx = cp.pre_forward(body, headers=headers, env=env)
        assert out is body and ctx is None, (env, headers)


def test_p95_added_latency_is_under_the_spec_200_ms():
    body = request("".join(fence("".join(
        "class K%dC%d:\n    @property\n    def m(self):\n        total = self.a * %d\n        for i in range(total):\n"
        "            total += i * self.b\n        return total\n" % (b, i, i % 7) for i in range(40)))
        for b in range(40)))
    assert len(body["messages"][0]["content"]) > ie.MAX_REQUEST_CHARS
    times = []
    # 40 samples, so p95 is a percentile: under 20 it is the single slowest run
    for _ in range(40):
        cp.clear_memo()                                   # a memo hit would time a dict lookup
        sink = lk.MemorySink()
        cp.pre_forward(body, sink=sink, env={KEY: "on"})
        assert sink.events[-1].action == "apply" and sink.events[-1].detail["skipped"].get("budget")
        times.append(sink.events[-1].overhead_ms)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS, sorted(times)


def test_the_detector_never_deep_copies(monkeypatch):
    import copy

    def boom(*a, **k):
        raise AssertionError("deepcopy")

    monkeypatch.setattr(copy, "deepcopy", boom)
    assert shortened(many()).edits == 2


def rewritten(src):
    return cp.process_body(request(fence(src)))[0]["messages"][0]["content"][len("```python\n"):-len("```\n")]


def test_two_blocks_with_one_rewrite_never_return_the_wrong_original():
    cp.clear_memo()
    first = many()
    head, sep, tail = first.rpartition("def label(self):\n")
    second = head + sep + tail.replace("\n", "\n        # only here\n", 1)   # between two statements: dropped
    a, b = rewritten(first), rewritten(second)
    assert a == b and first != second and cp.original_of(a) is None


def test_the_original_cache_is_bounded_by_characters(monkeypatch):
    cp.clear_memo()
    monkeypatch.setattr(cp.cl, "MEMO_CHARS", 10)
    assert cp.original_of(rewritten(many())) is None


def test_session_means_one_request_and_nothing_carries_to_the_next():
    cp.clear_memo()
    for n in range(8):
        _out, agg = cp.process_body(request(fence(klass("A%d" % n))))
        assert not agg.changed


def routing(m):
    """The routing summary without its chart block, which carries the wall clock."""
    return {k: v for k, v in m.summary().items() if k != "timeseries"}


def test_dollars_are_a_separate_field_and_never_enter_routing_savings(tmp_path):
    m = Metrics(str(tmp_path / "m.db"))
    before = routing(m)
    _out, rows = run_apply_more(request(fence(many())), "on")
    layer, kw = rows[0]
    assert m.record_layer_event(layer, **kw) is True
    agg = m.layer_summary()["layers"]["classprop_extract"]
    assert agg["tokens_avoided"] == kw["tokens_avoided"] and agg["dollars_avoided"] > 0
    assert routing(m) == before


def test_the_budget_cuts_in_request_order_and_never_changes_earlier_bytes(monkeypatch):
    first, late = fence(many()), fence(klass("Z"))
    monkeypatch.setattr(ie, "MAX_REQUEST_CHARS", len(first))
    cp.clear_memo()
    one = cp.process_body(request(first))[0]["messages"][0]["content"]
    cp.clear_memo()
    out, agg = cp.process_body(request(first, late))
    cp.clear_memo()
    assert agg.edits == 2 and agg.skipped.get("budget") == 1
    assert out["messages"][0]["content"] == one and out["messages"][1]["content"] == late


def test_only_message_text_changes_and_no_routing_module_is_imported():
    body = dict(request(fence(many())), tools=[{"name": "t", "input_schema": {"type": "object"}}])
    out, _rows = run_apply_more(body, "on")
    assert out["messages"][0]["content"] != body["messages"][0]["content"]
    for k in ("model", "max_tokens", "tools"):
        assert out[k] is body[k], k
    text = inspect.getsource(cp)
    assert "import router" not in text and "fingerprints" not in text and "import effort" not in text
