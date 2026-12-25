"""cascade: cheap first, one tier up on low confidence, never on a request it could harm."""

import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest

import cascade as cs
import layer_kit as lk

ON = {"CHEAPER_LAYER_CASCADE": "on"}
SHADOW = {"CHEAPER_LAYER_CASCADE": "shadow"}
OPT = {"x-cheaper-cascade": "1"}
LADDER = ["cheap", "mid", "top"]


def body(text="Please summarize this report.", **kw):
    # thinking off: cascade stands down wherever a model may think over the sentence it adds (output_budget.thinking_skip)
    b = {"model": "top", "max_tokens": 1024, "thinking": {"type": "disabled"},
         "messages": [{"role": "user", "content": text}]}
    b.update(kw)
    return b


def resp(text, conf=None, model="cheap", stop="end_turn", out=100, inp=1000):
    t = text + (f"\n<confidence>{conf}</confidence>" if conf is not None else "")
    return {"id": "m", "type": "message", "role": "assistant", "model": model, "stop_reason": stop,
            "content": [{"type": "text", "text": t}], "usage": {"input_tokens": inp, "output_tokens": out}}


class Fake:
    """An injected `call`: returns scripted responses in order and records every body it saw."""

    def __init__(self, *responses):
        self.responses, self.bodies = list(responses), []

    async def __call__(self, b):
        self.bodies.append(b)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def run(b, fake, env=ON, headers=OPT, **kw):
    sink = lk.MemorySink()
    kw.setdefault("state", cs.CascadeState())
    res = asyncio.run(cs.run_cascade(b, call=fake, ladder=LADDER, baseline_model="top",
                                     headers=headers, env=env, sink=sink, session="s", **kw))
    return res, sink


# ---- the confidence tag ----------------------------------------------------------------

@pytest.mark.parametrize("raw,expect", [
    ("answer\n<confidence>0.85</confidence>", ("answer", 0.85)),
    ("answer <CONFIDENCE> 1 </CONFIDENCE>  \n", ("answer", 1.0)),
    ("a\n<confidence>0</confidence>", ("a", 0.0)),
    ("a <confidence>1.5</confidence>", ("a <confidence>1.5</confidence>", None)),
    ("<confidence>0.9</confidence> then more", ("<confidence>0.9</confidence> then more", None)),
    ("no tag", ("no tag", None)),
    ("", ("", None)),
])
def test_parse_confidence_only_a_trailing_in_range_tag_counts(raw, expect):
    assert cs.parse_confidence(raw) == expect


# ---- eligibility -----------------------------------------------------------------------

@pytest.mark.parametrize("mk,hdr,reason", [
    (lambda: body(), {}, "no_opt_in"),
    (lambda: body(), {"x-cheaper-cascade": "0"}, "no_opt_in"),
    (lambda: body(stream=True), OPT, "stream"),
    (lambda: body(tools=[{"name": "t"}]), OPT, "has_tools"),
    (lambda: body("Fix this crash"), OPT, "class"),
    (lambda: body("Write a function that sorts"), OPT, "class"),
    (lambda: body("Good morning"), OPT, "class"),
])
def test_ineligible_requests_are_untouched_and_nothing_is_called(mk, hdr, reason):
    fake = Fake()
    res, sink = run(mk(), fake, headers=hdr)
    assert res.response is None and res.action == "skip:" + reason and fake.bodies == []
    assert sink.events[0].action == "skip:" + reason


def test_provider_shape_tool_result_and_ladder_guards():
    fake = Fake()
    assert run(body(), fake, provider="openai")[0].action == "skip:provider"
    assert run({"model": "m"}, fake)[0].action == "skip:shape"
    tr = body()
    tr["messages"] = [{"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t", "content": "x"}, {"type": "text", "text": "summarize"}]}]
    assert run(tr, fake)[0].action == "skip:no_plain_user_turn"
    kw = dict(call=fake, baseline_model="top", headers=OPT, env=ON, state=cs.CascadeState())
    assert asyncio.run(cs.run_cascade(body(), ladder=["only"], **kw)).action == "skip:ladder_too_short"
    kw["baseline_model"] = "cheap"                      # the router already chose the cheapest rung
    assert asyncio.run(cs.run_cascade(body(), ladder=LADDER, **kw)).action == "skip:already_cheapest"
    assert fake.bodies == []


def test_off_shadow_and_every_kill_switch_call_nothing():
    for env, hdr in (({}, OPT), (SHADOW, OPT), ({"CHEAPER_LAYER_CASCADE": "yes"}, OPT),
                     ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, OPT),
                     (ON, {**OPT, "x-cheaper-layers-off": "cascade"}),
                     (ON, {**OPT, "x-cheaper-layers-off": "all"})):
        fake = Fake()
        res, sink = run(body(), fake, env=env, headers=hdr)
        assert res.response is None and fake.bodies == []
    res, sink = run(body(), Fake(), env=SHADOW)
    assert res.action == "shadow" and sink.events[0].action == "shadow" and not sink.events[0].applied


# ---- accept and escalate ---------------------------------------------------------------

def test_a_confident_cheap_answer_is_returned_with_the_tag_removed():
    b = body()
    before = json.dumps(b, sort_keys=True)
    fake = Fake(resp("The report says X.", 0.9))
    res, sink = run(b, fake)
    assert res.action == "accept" and res.escalated is False and res.confidence == 0.9
    assert res.response["content"][0]["text"] == "The report says X."
    assert len(fake.bodies) == 1 and fake.bodies[0]["model"] == "cheap"
    assert fake.bodies[0]["messages"][0]["content"].endswith(cs.CONFIDENCE_INSTRUCTION)
    assert json.dumps(b, sort_keys=True) == before                     # the caller's body is untouched
    assert sink.events[0].action == "accept" and sink.events[0].applied


def test_the_floor_is_inclusive_and_tunable_per_class():
    assert run(body(), Fake(resp("a", 0.7)))[0].action == "accept"
    assert run(body(), Fake(resp("a", 0.69), resp("b")))[0].action == "escalate"
    fake = Fake(resp("a", 0.5))
    assert run(body(), fake, floors={"summarize": 0.4})[0].action == "accept"


def test_a_low_confidence_answer_escalates_one_tier_with_the_draft_attached():
    fake = Fake(resp("weak draft", 0.3), resp("better answer", model="mid", out=200))
    res, sink = run(body(), fake)
    assert res.action == "escalate" and res.escalated and res.response["content"][0]["text"] == "better answer"
    second = fake.bodies[1]
    assert second["model"] == "mid"
    text = second["messages"][0]["content"]
    assert text.startswith("Please summarize this report.") and "weak draft" in text
    assert cs.CONFIDENCE_INSTRUCTION not in text and "<confidence>" not in text
    ev = sink.events[0]
    assert ev.action == "escalate" and ev.reason == "low_confidence" and ev.detail["escalated_to"] == "mid"
    assert ev.observed["cheap"]["output_tokens"] == 100 and ev.observed["final"]["output_tokens"] == 200


@pytest.mark.parametrize("first", [resp("no tag at all"), resp("cut off", 0.95, stop="max_tokens"),
                                   resp("", 0.95), resp("x <confidence>9</confidence>")])
def test_an_answer_that_cannot_be_checked_is_not_trusted(first):
    fake = Fake(first, resp("final", model="mid"))
    res, sink = run(body(), fake)
    assert res.action == "escalate" and sink.events[0].reason == "unverifiable"


# ---- failures never double-serve -------------------------------------------------------

def test_a_failed_or_error_cheap_call_returns_none_so_the_caller_serves_normally():
    res, sink = run(body(), Fake(RuntimeError("down")))
    assert res.response is None and res.action == "error:cheap_call"
    res, sink = run(body(), Fake({"type": "error", "error": {"type": "overloaded_error"}}))
    assert res.response is None and res.action == "error:cheap_response"


def test_a_failed_escalation_returns_none_and_never_the_doubted_draft():
    fake = Fake(resp("weak", 0.1), RuntimeError("down"))
    res, sink = run(body(), fake)
    assert res.response is None and res.action == "error:escalation_call" and res.escalated
    res, _ = run(body(), Fake(resp("weak", 0.1), {"content": []}))
    assert res.response is None and res.action == "error:escalation_empty"


# ---- the cost guard --------------------------------------------------------------------

PRICES = {"cheap": 1.0, "mid": 3.0, "top": 3.0}


def price(model, usage):
    return PRICES[model]


def test_costs_are_recorded_as_estimates_in_the_event_detail():
    res, sink = run(body(), Fake(resp("a", 0.9)), price_fn=price)
    assert res.cost_cascade == 1.0 and res.cost_baseline_est == 3.0
    res, sink = run(body(), Fake(resp("a", 0.1), resp("b", model="mid")), price_fn=price)
    assert res.cost_cascade == 4.0 and res.cost_baseline_est == 3.0
    assert sink.events[0].detail["cost_cascade"] == 4.0 and sink.events[0].est_tokens_avoided is None


def test_a_class_whose_cascade_costs_over_130_percent_of_baseline_switches_off():
    state = cs.CascadeState()
    for i in range(19):
        run(body(), Fake(resp("a", 0.1), resp("b", model="mid")), price_fn=price, state=state)
    assert state.disabled == set()                               # window not yet full
    run(body(), Fake(resp("a", 0.1), resp("b", model="mid")), price_fn=price, state=state)
    assert state.disabled == {"summarize"} and abs(state.ratio("summarize") - 4 / 3) < 1e-9
    fake = Fake()
    res, sink = run(body(), fake, state=state)
    assert res.action == "skip:class_disabled" and fake.bodies == []
    res, _ = run(body("Explain how a B-tree works"), Fake(resp("a", 0.9)), state=state)
    assert res.action == "accept"                                # another class is unaffected
    state.reset()
    assert run(body(), Fake(resp("a", 0.9)), state=state)[0].action == "accept"


def test_a_mostly_accepted_class_stays_on():
    state = cs.CascadeState()
    for i in range(20):
        r = Fake(resp("a", 0.9)) if i % 4 else Fake(resp("a", 0.1), resp("b", model="mid"))
        run(body(), r, price_fn=price, state=state)
    assert state.disabled == set() and state.ratio("summarize") < 1.0


def test_without_a_price_function_the_guard_cannot_run_and_says_so():
    state = cs.CascadeState()
    for i in range(25):
        run(body(), Fake(resp("a", 0.1), resp("b", model="mid")), state=state)
    assert state.disabled == set() and state.unpriced == 25 and state.ratio("summarize") is None


def test_a_price_function_that_raises_is_treated_as_unpriced():
    def boom(model, usage):
        raise KeyError(model)
    res, _ = run(body(), Fake(resp("a", 0.9)), price_fn=boom)
    assert res.action == "accept" and res.cost_cascade is None


# ---- credentials and cost --------------------------------------------------------------

def test_no_header_value_is_stored_or_emitted():
    hdr = {**OPT, "authorization": "Bearer SECRET-caller-token", "x-api-key": "sk-SECRET-key"}
    res, sink = run(body(), Fake(resp("a", 0.9)), headers=hdr)
    blob = repr([e.to_dict() for e in sink.events]) + repr(res)
    assert "SECRET-caller-token" not in blob and "sk-SECRET-key" not in blob


def test_planning_overhead_on_a_large_prompt_is_inside_the_budget():
    big = body("Please summarize this: " + "lorem ipsum " * 90000)
    times = []
    for _ in range(9):
        res, sink = run(big, Fake(resp("a", 0.9)))
        times.append(sink.events[0].overhead_ms)
    assert len(times) == 9 and lk.p95(times) < lk.LATENCY_BUDGET_MS


# ---- a sentence the client never resends must not sit in front of a signed thinking block ----

def test_a_thinking_conversation_is_still_accepted_on_the_turn_after_a_cascade():
    """Against the strict stand-in: the client resends its own turn, without the sentence cascade added to it."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts" / "scorecard"))
    import strict_provider as SP

    def answer(ctx):
        return {"content": [{"type": "text", "text": "Yes.\n<confidence>0.95</confidence>"}], "stop_reason": "end_turn"}
    provider = SP.StrictProvider(responder=answer).start()
    try:
        def send(b):
            return httpx.post(provider.url + "/v1/messages", json=b, timeout=30.0, headers={
                "x-api-key": "lab-not-a-key", "anthropic-version": "2023-06-01"})

        async def call(b):
            return send(b).json()

        first = body(model="claude-haiku-4-5", thinking={"type": "enabled", "budget_tokens": 1024})
        res = asyncio.run(cs.run_cascade(first, call=call, ladder=["claude-haiku-4-5", "claude-sonnet-4-5"],
                                         baseline_model="claude-sonnet-4-5", headers=OPT, env=ON,
                                         state=cs.CascadeState()))
        reply = res.response or send(first).json()         # a stand-down means the caller sends its own request
        assert reply["content"][0]["type"] == "thinking"   # or there would be nothing for the provider to check
        second = {**first, "messages": first["messages"] + [
            {"role": "assistant", "content": reply["content"]}, {"role": "user", "content": "And 11?"}]}
        got = send(second)
        assert (got.status_code, provider.refusals) == (200, [])
        assert res.action == "skip:thinking"
    finally:
        provider.stop()
