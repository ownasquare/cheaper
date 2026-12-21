"""template_select: the ledger row, the events, the latency bound and the guards on its own wording."""

import inspect
import json
import time

import cascade
import layer_kit as lk
import metrics
import output_budget
import pytest
import template_select as ts
import test_template_select_apply as A
from layer_fixtures import blk
from template_select_fixtures import HEAD_MEDIUM, HEAD_TEXT, make, trial

USAGE = {"status": 200, "usage_source": "body", "request_id": "req_1", "cache_create_5m": 0,
         "cache_create_1h": 0}
HEAD_EST = int((len(HEAD_TEXT) - len(HEAD_MEDIUM)) / 4.0)
TAIL_EST = int((len(A.HINT) - len(A.VARIANT)) / 4.0)


@pytest.fixture(autouse=True)
def fresh_counters():
    ts.COUNTERS.reset()
    yield
    ts.COUNTERS.reset()


def test_a_served_head_writes_one_cache_read_row_valued_as_an_estimate():
    h, rows, _ = A.handle()
    h.head(A.head_body())
    h.complete(USAGE)
    (layer, kw), = rows.rows
    assert layer == "template_select"
    assert kw["tokens_avoided"] == HEAD_EST and kw["tokens_spent"] == 0
    assert (kw["token_class"], kw["basis"]) == ("cache_read", ts.BASIS_HEAD)
    assert (kw["model"], kw["session"], kw["request_id"]) == (A.M, "s1", "req_1")
    assert kw["detail"]["served"][0][0:3] == ["system", kw["detail"]["served"][0][1], "medium"]
    assert ts.COUNTERS.snapshot()["template_select.recorded"] == 1


def test_a_served_tail_alone_is_valued_at_the_fresh_rate():
    h, rows, _ = A.handle()
    h.tail(A.tail_body())
    h.complete(USAGE)
    (_, kw), = rows.rows
    assert kw["tokens_avoided"] == TAIL_EST and (kw["token_class"], kw["basis"]) == ("in_tok", ts.BASIS_TAIL)
    assert ts.COUNTERS.snapshot()["tail.apply"] == 1


def test_head_and_tail_together_write_one_row_valued_on_the_head_and_say_what_was_left_out():
    h, rows, _ = A.handle()
    body = A.head_body(messages=[{"role": "user", "content": A.FIRST + "\n\n" + A.HINT}])
    out = h.tail(h.head(body))
    assert out["system"] == HEAD_MEDIUM and out["messages"][0]["content"].endswith(A.VARIANT)
    h.complete(USAGE)
    (_, kw), = rows.rows                                   # layer_events keeps one row per (request, layer)
    assert kw["tokens_avoided"] == HEAD_EST and kw["token_class"] == "cache_read"
    assert kw["detail"]["tail_not_in_row"] == TAIL_EST


@pytest.mark.parametrize("usage", [
    {**USAGE, "usage_source": "estimate"}, {**USAGE, "usage_source": None}, {**USAGE, "status": 500},
    {**USAGE, "status": 429}, None, "x", {}])
def test_unreported_or_failed_usage_writes_no_row(usage):
    h, rows, _ = A.handle()
    h.tail(A.tail_body())
    h.complete(usage)
    assert rows.rows == []
    assert ts.COUNTERS.snapshot().get("template_select.usage_unreported", 0) == 1


def test_nothing_served_writes_nothing():
    h, rows, _ = A.handle()
    h.tail(A.tail_body("no hint here"))
    h.complete(USAGE)
    assert rows.rows == [] and ts.COUNTERS.snapshot().get("template_select.usage_unreported", 0) == 0


def test_a_failing_ledger_write_never_reaches_the_request():
    def boom(*a, **k):
        raise RuntimeError("disk full")
    h, _, _ = A.handle(rows=boom)
    h.tail(A.tail_body())
    h.complete(USAGE)
    assert ts.COUNTERS.snapshot()["template_select.record_error"] == 1


def test_the_row_matches_what_the_metrics_writer_accepts():
    h, rows, _ = A.handle()
    h.tail(A.tail_body())
    h.complete(USAGE)
    (layer, kw), = rows.rows
    inspect.signature(metrics.Metrics.record_layer_event).bind(object(), layer, **kw)
    assert len(ts.BASIS_HEAD) <= 40 and len(ts.BASIS_TAIL) <= 40       # layer_events.basis is cut at 40


def test_the_savings_estimate_is_chars_over_four_not_the_kits_size_gate_estimate():
    h, _, sink = A.handle()
    h.tail(A.tail_body())
    ev = sink.events[0]
    removed = len(A.HINT) - len(A.VARIANT)
    assert ev.est_tokens_avoided == removed // 4 < lk.est_tokens(removed)
    assert ev.est_basis == ts.EST_BASIS_TAIL and ev.to_dict()["est_tokens_avoided"] == ev.est_tokens_avoided
    assert ev.observed is None                              # nothing provider-reported in an estimate


def test_the_builtin_wording_is_pinned_to_the_live_modules():
    for n in (50, 800, 8000):
        assert ts.BUILTIN_TAIL[0].full_fmt.replace("{target}", str(n)) == output_budget.hint_text(n)
    assert ts.BUILTIN_TAIL[1].full_fmt == cascade.CONFIDENCE_INSTRUCTION


def test_the_default_selector_reads_variants_and_counts_from_the_environment(tmp_path, monkeypatch):
    v = tmp_path / "v.json"
    v.write_text(json.dumps({"version": 1, "tail": [
        {"template": "budget_hint", "variants": {"short": {"text": "Brief: {target}.", "approved_by": "o"}}}]}))
    st = tmp_path / "st.json"
    trial(make()).save(str(st))
    monkeypatch.setenv(ts.VARIANTS_ENV, str(v))
    monkeypatch.setenv(ts.STATE_ENV, str(st))
    monkeypatch.setitem(ts._default, "sel", None)
    s = ts.default_selector()
    assert s.registry.has_variants(ts.SLOT_TAIL) and len(s.report()["cells"]) == 1
    assert ts.default_selector() is s


def test_the_whole_path_stays_far_inside_the_latency_budget_on_a_large_request():
    s = A.adopted()
    tools = [{"name": f"t{i}", "description": ("describe " * 300) + str(i),
              "input_schema": {"type": "object", "properties": {}}} for i in range(300)]
    body = A.head_body(system=[blk(HEAD_TEXT), blk("x" * 20000)], tools=tools + [A.lookup_tool()],
                       messages=[{"role": "user", "content": A.FIRST + "\n\n" + A.HINT}])
    times = []
    for i in range(60):
        t0 = time.perf_counter()
        h, _, _ = A.handle(s=s, session=f"sess{i}")
        out = h.tail(h.head(body))
        times.append((time.perf_counter() - t0) * 1000.0)
        assert out["system"][0]["text"] == HEAD_MEDIUM and out["messages"][0]["content"].endswith(A.VARIANT)
        assert out["tools"][-1]["description"] == A.TOOL_SHORT
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS
