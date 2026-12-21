"""decompose, second half: running a plan against a scripted fake model."""

import asyncio
import re

import decompose as dp
import layer_kit as lk

ON = {"CHEAPER_LAYER_DECOMPOSE": "on"}
SHADOW = {"CHEAPER_LAYER_DECOMPOSE": "shadow"}
OPT = {"x-cheaper-decompose": "1"}
WINDOWS = {"cheap": 10_000, "mid": 100_000}
INSTR = "Please summarize this report:"


def paragraphs(n, words=100):
    return "\n\n".join(f"Paragraph {i}. " + "word " * words for i in range(n))


def body(n=120, **kw):
    b = {"model": "mid", "max_tokens": 800,
         "messages": [{"role": "user", "content": INSTR + "\n\n" + paragraphs(n)}]}
    b.update(kw)
    return b


def reply(text, stop="end_turn", out=50, inp=900):
    return {"type": "message", "role": "assistant", "stop_reason": stop,
            "content": [{"type": "text", "text": text}], "usage": {"input_tokens": inp, "output_tokens": out}}


class Fake:
    """Answers a part call with 'result of part i' and a merge call with 'FINAL'. `fail` maps a
    part number to a list of bad replies to give first; `size` makes every part reply that long."""

    def __init__(self, fail=None, size=0, merge=None, delays=False):
        self.fail, self.size, self.merge, self.delays = dict(fail or {}), size, merge, delays
        self.calls = []

    async def __call__(self, b):
        self.calls.append(b)
        text = b["messages"][0]["content"]
        m = re.match(r"This is part (\d+) of (\d+)", text)
        if m is None:
            return self.merge if self.merge is not None else reply("FINAL")
        i, n = int(m.group(1)), int(m.group(2))
        if self.delays:
            await asyncio.sleep((n - i) * 0.01)               # later parts finish FIRST
        queue = self.fail.get(i)
        if queue:
            bad = queue.pop(0)
            if isinstance(bad, Exception):
                raise bad
            return bad
        return reply(f"result of part {i} " + "r" * self.size)


def run(b, fake, env=ON, headers=OPT, **kw):
    sink = lk.MemorySink()
    res = asyncio.run(dp.run_decomposition(b, call=fake, cheap_model="cheap", mid_model="mid",
                                           windows=kw.pop("windows", WINDOWS), headers=headers,
                                           env=env, sink=sink, session="s", **kw))
    return res, sink


def part_calls(fake):
    return [c for c in fake.calls if c["messages"][0]["content"].startswith("This is part")]


def test_every_piece_goes_to_the_cheap_model_then_one_merge_in_order():
    fake = Fake(delays=True)
    res, sink = run(body(), fake)
    parts = part_calls(fake)
    n = len(parts)
    assert res.action == "decompose" and res.response["content"][0]["text"] == "FINAL" and n >= 2
    assert len(fake.calls) == n + 1 and all(c["model"] == "cheap" for c in fake.calls)
    merge = fake.calls[-1]["messages"][0]["content"]
    assert merge.index("[Part 1]") < merge.index("[Part 2]")     # order by part, not by finish time
    assert INSTR in merge and "result of part 1" in merge and f"result of part {n}" in merge
    assert f"PART 1 of {n}" in parts[0]["messages"][0]["content"] or any(
        f"PART 1 of {n}" in c["messages"][0]["content"] for c in parts)
    ev = sink.events[0]
    assert ev.action == "decompose" and ev.applied and ev.detail["subtasks"] == n
    assert len(ev.observed["usages"]) == n + 1 and ev.est_tokens_avoided is None


def test_the_callers_body_is_not_mutated_and_the_system_prompt_is_forwarded():
    b = body(system="You are terse.")
    before = repr(b)
    fake = Fake()
    run(b, fake)
    assert repr(b) == before
    assert all(c.get("system") == "You are terse." for c in fake.calls)


def test_only_the_missing_piece_is_retried():
    bad = {"type": "message", "content": [], "stop_reason": "end_turn"}
    fake = Fake(fail={2: [bad]})
    res, sink = run(body(), fake)
    n = len(part_calls(fake)) - 1                                   # one extra call is the retry
    assert res.action == "decompose" and res.retries == 1
    p2 = [c for c in part_calls(fake) if c["messages"][0]["content"].startswith("This is part 2 ")]
    assert len(p2) == 2 and p2[0] == p2[1]                           # the same piece, sent again
    for i in range(1, n + 1):
        if i != 2:
            assert sum(c["messages"][0]["content"].startswith(f"This is part {i} ")
                       for c in part_calls(fake)) == 1
    assert sink.events[0].detail["retries"] == 1


def test_a_raise_a_max_tokens_reply_and_an_error_body_are_all_retried():
    for bad in (RuntimeError("down"), reply("cut off", stop="max_tokens"),
                {"type": "error", "error": {"type": "overloaded_error"}}):
        fake = Fake(fail={1: [bad]})
        res, _ = run(body(), fake)
        assert res.action == "decompose" and res.retries == 1
        assert fake.calls[-1]["messages"][0]["content"].startswith("This is part") is False
    two = Fake(fail={1: [RuntimeError("down"), reply("cut off", stop="max_tokens")]})
    res, _ = run(body(), two)
    assert res.action == "decompose" and res.retries == dp.MAX_RETRIES == 2   # the last allowed try wins


def test_a_piece_that_keeps_failing_abandons_the_whole_attempt_and_never_merges():
    bad = {"type": "message", "content": [], "stop_reason": "end_turn"}
    fake = Fake(fail={2: [bad, bad, bad, bad]})
    res, sink = run(body(), fake)
    assert res.response is None and res.action == "error:piece_failed" and res.retries == dp.MAX_RETRIES
    assert not any(not c["messages"][0]["content"].startswith("This is part") for c in fake.calls)
    assert sink.events[0].action == "error:piece_failed" and not sink.events[0].applied


def test_a_failed_merge_returns_none():
    res, _ = run(body(), Fake(merge={"type": "message", "content": [], "stop_reason": "end_turn"}))
    assert res.response is None and res.action == "error:merge_failed"


def test_a_merge_too_big_for_the_cheap_window_goes_to_the_mid_model():
    fake = Fake(size=30_000)                                         # ~ 3 x 30k chars of results
    res, _ = run(body(), fake)
    assert res.action == "decompose" and fake.calls[-1]["model"] == "mid"
    assert sum(c["model"] == "cheap" for c in fake.calls) == len(fake.calls) - 1


def test_a_merge_too_big_even_for_mid_is_abandoned():
    res, sink = run(body(), Fake(size=130_000), windows={"cheap": 10_000, "mid": 100_000})
    assert res.response is None and res.action == "error:merge_too_big"


def test_off_shadow_opt_in_and_kill_switches_call_nothing():
    for env, hdr in (({}, OPT), (SHADOW, OPT), ({"CHEAPER_LAYER_DECOMPOSE": "yes"}, OPT),
                     ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, OPT),
                     (ON, {**OPT, "x-cheaper-layers-off": "decompose"}),
                     (ON, {**OPT, "x-cheaper-layers-off": "all"}), (ON, {}), (ON, {**OPT, "x-cheaper-atomic": "1"})):
        fake = Fake()
        res, _ = run(body(), fake, env=env, headers=hdr)
        assert res.response is None and fake.calls == []
    res, sink = run(body(), Fake(), env=SHADOW)
    assert res.action == "shadow" and sink.events[0].action == "shadow" and sink.events[0].detail["subtasks"] >= 2


def test_ineligible_requests_are_skipped_with_a_reason_on_the_event():
    res, sink = run(body(10), Fake())
    assert res.action == "skip:fits_cheap" and sink.events[0].reason == "fits_cheap"
    res, sink = run(body(stream=True), Fake())
    assert res.action == "skip:stream"


def test_costs_are_priced_estimates_and_never_a_token_figure():
    def price(model, usage):
        return {"cheap": 1.0, "mid": 5.0}[model]
    fake = Fake()
    res, sink = run(body(), fake, price_fn=price)
    n = len(part_calls(fake))
    assert res.cost_decomposed == float(n + 1) and res.cost_baseline_est == 5.0
    ev = sink.events[0]
    assert ev.detail["cost_decomposed"] == float(n + 1) and ev.est_tokens_avoided is None
    res, _ = run(body(), Fake(), price_fn=lambda m, u: None)
    assert res.cost_decomposed is None and res.cost_baseline_est is None
    res, _ = run(body(), Fake(), price_fn=lambda m, u: 1 / 0)
    assert res.action == "decompose" and res.cost_decomposed is None


def test_no_header_value_is_stored_or_emitted():
    hdr = {**OPT, "authorization": "Bearer SECRET-caller-token", "x-api-key": "sk-SECRET-key"}
    res, sink = run(body(), Fake(), headers=hdr)
    blob = repr([e.to_dict() for e in sink.events]) + repr(res.usages)
    assert "SECRET-caller-token" not in blob and "sk-SECRET-key" not in blob
