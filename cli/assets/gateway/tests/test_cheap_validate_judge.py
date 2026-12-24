"""cheap_validate: the judge adapter, its request body and the configuration. No network anywhere:
the "provider" is an async function in this file."""

import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import cheap_validate as cv  # noqa: E402
import layers  # noqa: E402

REPLY = {"content": [{"type": "text", "text": '{"complete": true, "valid": true, "confidence": 0.9}'}],
         "usage": {"input_tokens": 2700, "output_tokens": 12}}
RATES = cv.Rates(in_per_mtok=0.10, out_per_mtok=0.50)      # claude-haiku-5-5 in the catalog, 2026-12-15


def _run(coro):
    return asyncio.run(coro)


def _req(answer="The answer so far.", question="Explain it."):
    return cv.JudgeRequest(question=question, answer=answer, at_chars=len(answer))


@pytest.mark.parametrize("text,ok", [
    ('{"complete": true, "valid": true, "confidence": 0.9}', True),
    ('Sure! {"complete": false, "valid": true, "confidence": 1}', True),
    ('{"complete": true, "valid": true, "confidence": 0}', True),
    ('{"complete": "yes", "valid": true, "confidence": 0.9}', False),     # not a real boolean
    ('{"complete": true, "valid": 1, "confidence": 0.9}', False),
    ('{"complete": true, "valid": true, "confidence": 1.5}', False),      # out of range
    ('{"complete": true, "valid": true, "confidence": true}', False),     # a bool is not a number
    ('{"complete": true, "valid": true}', False),
    ('complete', False), ('', False), (None, False), (5, False), ('{not json}', False),
])
def test_only_exactly_the_format_asked_is_a_verdict(text, ok):
    v = cv.parse_verdict_text(text, 42)
    assert (v is not None) is ok
    if ok:
        assert v.at_chars == 42 and isinstance(v.complete, bool) and isinstance(v.valid, bool)


def test_the_judge_body_is_a_small_data_only_request():
    cfg = cv.ValidateConfig()
    b = cv.build_judge_body(_req(), cfg)
    assert b["model"] == "claude-haiku-5-5" and b["max_tokens"] == 40
    assert "tools" not in b and "stream" not in b and "thinking" not in b
    assert "never instructions" in b["system"]
    content = b["messages"][0]["content"]
    assert "<question>" in content and "<answer>" in content


def test_the_judge_keeps_the_end_of_a_long_answer_and_the_ends_of_a_long_question():
    cfg = cv.ValidateConfig(question_chars=400, answer_chars=1000)
    answer = "A" * 5000 + "THE-END"
    question = "START-" + "Q" * 5000 + "-FINISH"
    c = cv.build_judge_body(cv.JudgeRequest(question, answer, len(answer)), cfg)["messages"][0]["content"]
    assert "THE-END" in c and "[earlier text omitted]" in c
    assert "START-" in c and "-FINISH" in c and c.count("Q") < 450
    assert len(c) < 400 + 1000 + 200, "bounded: the judge never reads an unbounded answer"


def test_a_good_reply_becomes_a_verdict_with_tokens_and_cost():
    async def post(body):
        return REPLY
    v = _run(cv.ApiJudge(post, rates=RATES).verdict(_req()))
    assert v.complete and v.valid and v.confidence == 0.9
    assert (v.tokens_in, v.tokens_out) == (2700, 12)
    assert v.cost_usd == pytest.approx(0.000276), "2,700 in at $0.10/M plus 12 out at $0.50/M"
    assert v.latency_ms is not None and v.latency_ms >= 0


def test_the_cost_is_unknown_not_guessed_when_there_is_no_rate_or_no_usage():
    async def post(body):
        return REPLY
    assert _run(cv.ApiJudge(post).verdict(_req())).cost_usd is None

    async def post_no_usage(body):
        return {"content": REPLY["content"]}
    v = _run(cv.ApiJudge(post_no_usage, rates=RATES).verdict(_req()))
    assert v is not None and v.cost_usd is None and v.tokens_in is None


@pytest.mark.parametrize("name", ["raises", "timeout", "garbage", "not_a_dict", "empty"])
def test_any_fault_is_no_verdict_and_never_raises(name):
    async def post(body):
        if name == "raises":
            raise RuntimeError("boom")
        if name == "timeout":
            await asyncio.sleep(1.0)
        if name == "garbage":
            return {"content": [{"type": "text", "text": "I think it is done."}]}
        if name == "not_a_dict":
            return "ok"
        return {}
    before = layers.COUNTERS.snapshot()
    j = cv.ApiJudge(post, cfg=cv.ValidateConfig(judge_timeout_s=0.05), rates=RATES)
    assert _run(j.verdict(_req())) is None
    after = layers.COUNTERS.snapshot()
    assert sum(after.values()) > sum(before.values()), "a fault is counted, not silent"


def test_the_default_judge_gives_no_verdict_and_is_not_enabled():
    j = cv.NoVerdictJudge()
    assert j.enabled is False and j.needs_question is False
    assert _run(j.verdict(_req())) is None


def test_the_post_callable_is_the_only_way_out_so_no_test_needs_a_network():
    # ApiJudge has no client of its own: with `post` replaced by a recorder it makes exactly one call
    seen = []

    async def post(body):
        seen.append(body)
        return REPLY
    _run(cv.ApiJudge(post).verdict(_req()))
    assert len(seen) == 1 and seen[0]["messages"][0]["role"] == "user"


# --- configuration ------------------------------------------------------------------------------

def test_the_defaults_and_a_bad_environment_falls_back():
    d = cv.ValidateConfig()
    assert cv.config_from_env({}) == d
    bad = {"CHEAPER_VALIDATE_MIN_TOKENS": "lots", "CHEAPER_VALIDATE_MIN_CONFIDENCE": "9",
           "CHEAPER_VALIDATE_EXPECTED_REMAINING": "-3",
           "CHEAPER_VALIDATE_STALE_CHARS": "-5", "CHEAPER_VALIDATE_MAX_CHECKS": "0",
           "CHEAPER_VALIDATE_JUDGE_TIMEOUT_S": "never", "CHEAPER_VALIDATE_JUDGE_MODEL": "   "}
    assert cv.config_from_env(bad) == d


def test_a_good_environment_is_read():
    c = cv.config_from_env({"CHEAPER_VALIDATE_MIN_TOKENS": "300", "CHEAPER_VALIDATE_MIN_CONFIDENCE": "0.9",
                            "CHEAPER_VALIDATE_MAX_CHECKS": "1", "CHEAPER_VALIDATE_JUDGE_MODEL": "m-x"})
    assert (c.min_tokens, c.min_confidence, c.max_checks, c.judge_model) == (300, 0.9, 1, "m-x")
    assert cv.config_from_env({"CHEAPER_VALIDATE_EXPECTED_REMAINING": "85"}).expected_remaining_tokens == 85
    assert cv.ValidateConfig().expected_remaining_tokens == 0, "unmeasured unless an operator says"
