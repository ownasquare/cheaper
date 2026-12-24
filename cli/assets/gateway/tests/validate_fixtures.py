"""Streams and judges for the cheap_validate tests. Not a test module.

EVERYTHING HERE IS SYNTHETIC. A result built on these streams is a statement about the decision
core and the measurement code, never about real traffic: no real model produced these answers.
The numbers the tests pin (the fence closes at 504 characters, the sentinel fires at 703) were
read off the real `layers.ShadowSentinel`, not assumed.
"""

SENT = ("To normalise the list we first remove duplicates with a set and then sort the remaining "
        "values so the output is stable and easy to compare across runs of the program.")

INTRO = ("Here is how to normalise a list of values in Python. " + SENT +
         " The approach has three steps and each one is cheap to run on small inputs. "
         "First collect the values, then drop the duplicates, then sort what is left. "
         "The result keeps every distinct value exactly once and in ascending order.\n")

CODE = "\n```python\nvalues = sorted(set(values))\nprint(values)\n```\n"

# What a finished answer says after its code: the same words again, then a sign-off.
RESTATE = "In short, " + SENT + " " + SENT
SIGNOFF = " Let me know if you want a version that keeps the first occurrence order instead."

# A valid answer that is complete once its restating tail has been read. The sentinel fires at
# FIRE_CHAR (the closing fence at len(INTRO + CODE) plus its 200-character window).
FINISHED = INTRO + CODE + RESTATE + SIGNOFF
FENCE_END = len(INTRO + CODE)
FIRE_CHAR = FENCE_END + 199

# New material, none of it in the earlier text: what a valid answer says when it is NOT done.
NOVEL = ("Edge cases matter here. Mixed types such as numbers and strings cannot be compared in Python "
         "three, so a key function or a prior conversion is required. Unhashable items like lists also "
         "break set usage; use a tuple or a serialised form instead. Performance is linear for the set "
         "and n log n for the sort, which is fine until the input no longer fits in memory.")

# A long valid answer whose code block is followed by MORE content: the sentinel must not fire.
LONG_VALID = INTRO + CODE + NOVEL + " " + NOVEL.replace("Edge cases", "Further cases") + SIGNOFF

# The same answer that restates after its code, then goes on to a whole new section. A cancel at
# the fire point is correct by the two-signal rule and WRONG for the user: the measurement has to
# call it premature.
RESTATE_THEN_MORE = INTRO + CODE + RESTATE + " " + NOVEL + " " + NOVEL.replace("Edge cases", "Last cases")


# --- SSE events, shaped like the provider's (docs: message_start, blocks, message_delta, message_stop)

def _start(index, kind):
    return {"type": "content_block_start", "index": index, "content_block": {"type": kind}}


def _stop(index):
    return {"type": "content_block_stop", "index": index}


def _text(index, s):
    return {"type": "content_block_delta", "index": index, "delta": {"type": "text_delta", "text": s}}


def stream(text, *, chunk=37, thinking=False, tool_after=False, stop="end_turn", out_tokens=None):
    """The whole event list for one answer: optional thinking block first, the text split into
    `chunk`-character deltas, optionally a tool_use block after it, then the closing events."""
    ev = [{"type": "message_start", "message": {"id": "msg_fixture", "usage": {"input_tokens": 10,
                                                                               "output_tokens": 1}}}]
    i = 0
    if thinking:
        ev += [_start(0, "thinking"),
               {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "hm"}},
               _stop(0)]
        i = 1
    ev.append(_start(i, "text"))
    ev += [_text(i, text[k:k + chunk]) for k in range(0, len(text), chunk)]
    ev.append(_stop(i))
    if tool_after:
        ev += [_start(i + 1, "tool_use"),
               {"type": "content_block_delta", "index": i + 1,
                "delta": {"type": "input_json_delta", "partial_json": "{}"}}, _stop(i + 1)]
    delta = {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}}
    if out_tokens is not None:
        delta["usage"] = {"output_tokens": out_tokens}
    return ev + [delta, {"type": "message_stop"}]


def feed_until(target, events, chars):
    """Feed `events` to anything with `on_event` until at least `chars` of text have arrived.
    Returns the index of the next event, so a test can continue from there."""
    obs = getattr(target, "observer", target)
    for k, e in enumerate(events):
        if obs.chars >= chars:
            return k
        target.on_event(e)
    return len(events)


def body(question="Explain how to normalise a list of values", *, tools=False, stream_=True):
    b = {"model": "claude-opus-5-5", "stream": stream_, "max_tokens": 4096,
         "messages": [{"role": "user", "content": question}]}
    if tools:
        b["tools"] = [{"name": "Read", "description": "d", "input_schema": {"type": "object"}}]
    return b


# --- a judge with no network, and a run builder -----------------------------------------------

import asyncio  # noqa: E402

import cheap_validate as cv  # noqa: E402
import task_class as tc  # noqa: E402


class FakeJudge:
    """Answers from its own settings. Records every request so a test can see what it was given."""
    enabled = True
    needs_question = True

    def __init__(self, complete=True, valid=True, confidence=0.95, delay=0.0,
                 tin=2700, tout=12, cost=0.000276):
        self.complete, self.valid, self.confidence = complete, valid, confidence
        self.delay, self.tin, self.tout, self.cost = delay, tin, tout, cost
        self.calls = []

    async def verdict(self, req):
        self.calls.append(req)
        if self.delay:
            await asyncio.sleep(self.delay)
        return cv.JudgeVerdict(self.complete, self.valid, self.confidence, req.at_chars,
                               tokens_in=self.tin, tokens_out=self.tout,
                               latency_ms=self.delay * 1000.0, cost_usd=self.cost)


class SilentJudge:
    """A judge whose call always fails: it records the request and gives no verdict."""
    enabled = True
    needs_question = True

    def __init__(self):
        self.calls = []

    async def verdict(self, req):
        self.calls.append(req)
        return None


def make_run(question="Explain how to normalise a list of values", *, judge=None, tools=False,
             mode="shadow", cfg=None, out_rate=20.0):
    b = body(question, tools=tools)
    return cv.ValidateRun(mode=mode, cfg=cfg or cv.ValidateConfig(), task=tc.classify(b),
                          tools_offered=tools, thinking_requested=False, model="claude-opus-5-5",
                          judge=judge if judge is not None else FakeJudge(), question=question,
                          out_rate_per_mtok=out_rate)


def play(run, events):
    """Feed every event; after each one launch the judge if the run wants one and let it finish
    before the next event (a judge that answers instantly). Returns nothing; read `run`."""
    async def go():
        for e in events:
            run.on_event(e)
            t = run.launch()
            if t is not None:
                await t
    asyncio.run(go())
