"""midstream_cap through the seam (`more_layers.apply_more`), with the REAL sentinel and the REAL ledger.

What these pin: the seam returns the caller's own body and headers; the row is written from the `usage`
dict `_forward` hands over; a sentinel run over a long valid answer says `no_fire`; the known limit of
the two-signal rule (a recap after the first code block fires it, which is why nothing here cuts); the
rows read back through `Metrics.layer_shadow_summary` and carry no saving; and the added work is small.
"""

import pytest

import layer_kit as lk
import layers
import midstream_cap as mc
import more_layers as ml
from metrics import Metrics

HDRS = {"x-api-key": "t"}
SHADOW = {"CHEAPER_LAYER_MIDSTREAM_CAP": "shadow"}
FIRE = {"status": "would_fire", "reason": "fence_closed_and_tail_stable", "fences": 2, "chars_total": 4000,
        "fire_char": 3200, "chars_after": 800, "tokens_after_est": 200, "output_tokens": 1000}
USAGE = {"status": 200, "usage_source": "body", "request_id": "req_1", "input_tokens": 50,
         "output_tokens": 1000, "cache_read": 0, "cache_create_5m": 0, "cache_create_1h": 0,
         "shadow_terminate": FIRE}


class Rows:
    def __init__(self):
        self.rows = []

    def __call__(self, layer, **kw):
        self.rows.append((layer, kw))


@pytest.fixture(autouse=True)
def fresh():
    ml.COUNTERS.reset()
    yield
    ml.COUNTERS.reset()


def body(text="Please summarize this report.", **kw):
    b = {"model": "claude-x", "max_tokens": 4096, "stream": True,
         "messages": [{"role": "user", "content": text}]}
    b.update(kw)
    return b


def call(b, env=SHADOW, headers=None):
    rows = Rows()
    out, h, done = ml.apply_more(b, HDRS, req_headers=headers or {}, session="s", model="m",
                                 record_event=rows, env=env)
    return out, h, done, rows


def mine():
    """This layer's counters only: other layers share `more_layers.COUNTERS`."""
    return {k: v for k, v in ml.COUNTERS.snapshot().items() if k.startswith("midstream_cap.")}


def test_shadow_returns_the_callers_own_body_and_headers_and_writes_one_zero_saving_row():
    b = body()
    out, h, done, rows = call(b)
    assert out is b and h is HDRS
    done(dict(USAGE))
    (layer, kw), = rows.rows
    assert layer == "midstream_cap" and kw["tokens_avoided"] == 0 and kw["basis"] == "shadow_estimate"
    assert mine() == {"midstream_cap.watch": 1, "midstream_cap.observe:would_fire": 1, "midstream_cap.recorded": 1}


def test_off_stays_the_shared_no_op_and_an_ineligible_request_writes_no_row():
    b = body()
    out, h, done, rows = call(b, env={})
    assert done is ml._noop and mine() == {}
    out, h, done, rows = call(body(tools=[{"name": "t", "input_schema": {"type": "object"}}]))
    done(dict(USAGE))
    assert rows.rows == [] and mine() == {"midstream_cap.skip:has_tools": 1}


def test_a_fault_in_the_pre_hook_is_counted_and_never_reaches_the_request(monkeypatch):
    monkeypatch.setattr(mc, "pre_forward", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    b = body()
    out, h, done, rows = call(b)
    assert out is b and h is HDRS
    assert ml.COUNTERS.snapshot().get("more.error") == 1
    done(dict(USAGE))                                  # no context: nothing recorded, nothing raised
    assert rows.rows == []


@pytest.mark.parametrize("change", [{"usage_source": "estimate"}, {"status": 529}])
def test_unreported_usage_writes_nothing(change):
    _, _, done, rows = call(body())
    done({**USAGE, **change})
    assert rows.rows == [] and ml.COUNTERS.snapshot().get("more.usage_unreported") == 1


def test_it_is_handed_the_original_body_not_the_one_a_budget_hint_rewrote(monkeypatch):
    seen, real = [], mc.pre_forward
    monkeypatch.setattr(mc, "pre_forward", lambda b, **kw: (seen.append(b), real(b, **kw))[1])
    b = body(model="claude-haiku-4-5")          # `budget` stands down on a model that can think unasked
    out, h, done, rows = call(b, env={**SHADOW, "CHEAPER_LAYER_BUDGET": "on"})
    assert out is not b and "Keep your answer concise" in out["messages"][0]["content"]      # budget acted
    assert len(seen) == 1 and seen[0] is b                                                 # and we did not see it
    done(dict(USAGE))
    assert rows.rows[0][1]["detail"]["task_class"] == "summarize"


def test_a_later_layer_failing_cannot_skip_this_row(monkeypatch):
    monkeypatch.setattr(ml.hoist, "post_usage", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    _, _, done, rows = call(body(), env={**SHADOW, "CHEAPER_LAYER_HOIST": "shadow"})
    done(dict(USAGE))
    assert [r[0] for r in rows.rows] == ["midstream_cap"]
    assert ml.COUNTERS.snapshot().get("more.record_error") == 1


def stream(text, size=17):
    s = layers.ShadowSentinel()
    for i in range(0, len(text), size):
        s.feed(text[i:i + size])
    s.mark_complete()
    return s.result(output_tokens=len(text) // 4)


def distinct(start, n):
    """n words that occur nowhere else, so every word trigram of the result is new."""
    return " ".join(f"tok{start + i}z" for i in range(n))


def test_a_long_valid_answer_with_new_content_after_every_code_block_is_not_flagged():
    fence = "```"
    text = (distinct(0, 400) + f"\n{fence}py\nx = 1\n{fence}\n" + distinct(400, 400)
            + f"\n{fence}py\ny = 2\n{fence}\n" + distinct(800, 300))
    assert len(text) > 8000 and text.count(fence) == 4
    r = stream(text)
    assert r["status"] == "no_fire" and r["fire_char"] is None
    _, _, done, rows = call(body())
    done({**USAGE, "shadow_terminate": r})
    assert rows.rows[0][1]["detail"]["status"] == "no_fire"      # recorded as a non-event, never a cut


def test_a_valid_answer_whose_tail_half_repeats_earlier_words_but_adds_new_facts_is_not_flagged():
    fence = "```"
    head = distinct(0, 300) + f"\n{fence}py\nx = 1\n{fence}\n"
    tail = " ".join(f"tok{i}z" for i in range(40, 50)) + " " + distinct(1000, 15) + " " + distinct(2000, 200)
    text = head + tail
    cand = text.rindex(fence) + 3                       # the same 200-character window the sentinel judges
    assert 0.25 < layers._novelty(text[cand:cand + 200], text[:cand]) < 0.9
    r = stream(text)
    assert r["status"] == "no_fire" and r["fire_char"] is None


def test_known_limit_a_recap_after_the_first_code_block_fires_the_rule_so_nothing_here_may_cut():
    fence, recap = "```", "the function add takes two numbers and returns their sum. " * 6
    text = recap + f"\n{fence}py\ndef add(a, b): return a + b\n{fence}\n" + recap + distinct(0, 200)
    r = stream(text)
    assert r["status"] == "would_fire" and r["chars_after"] > 500        # valid new sections follow the fire point


def test_rows_read_back_through_the_shadow_summary_and_carry_no_saving(tmp_path):
    m = Metrics(str(tmp_path / "metrics.db"))
    ctx = mc.pre_forward(body(), env=SHADOW, session="s")
    mc.post_usage(ctx, USAGE, record_event=m.record_layer_event, model="claude-opus-4-8", request_id="req_9")
    s = m.layer_shadow_summary("midstream_cap")
    assert s["streams"] == s["analysed"] == s["would_fire"] == 1 and s["tokens_after_est"] == 200
    row = m.layer_summary()["layers"]["midstream_cap"]
    assert row["events"] == 1 and row["tokens_avoided"] == 0 and row["dollars_avoided"] is None


def test_the_added_work_is_a_small_fraction_of_the_latency_budget():
    b = body("Please summarize this report. " + "word " * 1200)
    times = []
    for _ in range(300):
        with lk.timed() as t:
            mc.plan_cap(b)
        times.append(t.ms)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS / 10
    sink = lk.MemorySink()
    mc.pre_forward(b, sink=sink, env=SHADOW)
    assert sink.events[0].overhead_ms is not None and sink.events[0].overhead_ms < lk.LATENCY_BUDGET_MS
    ctx = mc.pre_forward(b, env=SHADOW)
    times = []
    for _ in range(300):
        with lk.timed() as t:
            mc.post_usage(ctx, {"shadow_terminate": FIRE}, record_event=Rows(), model="m", request_id="r")
        times.append(t.ms)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS / 10
