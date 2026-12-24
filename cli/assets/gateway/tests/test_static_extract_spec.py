"""Join-collapse set, spec section 2 (`static_extract`) checked against what is built.

The spec says: a static method repeated across classes, three or more times, is shortened; a unique one is sent in
full; extractions are logged with tokens saved; a kill switch exists. As built, `static_extract` covers MODULE-LEVEL
functions and `staticmethod_extract` covers `@staticmethod` (one definition is never claimed by two layers). The two
xfail tests are the open gaps; see docs/infra-savings/2026-12-21-static-extract.md, "Conformance".
"""
from __future__ import annotations

import pytest

import code_layer as cl
import layer_kit as lk
import more_layers as ml
import static_extract
import staticmethod_extract

ENV = "CHEAPER_LAYER_STATIC_EXTRACT"
FN = ('def slugify(text, sep="-"):\n    words = [w for w in text.lower().split() if w.isalnum()]\n'
      '    return sep.join(words)\n')
STATIC = ('class S@@:\n    @staticmethod\n    def parse(raw):\n        parts = raw.strip().split(",")\n'
          '        return [p.strip() for p in parts if p.strip()]\n')
UNIQUE_STATIC = STATIC.replace('split(",")', 'split(",@@")')


def body(sources):
    return {"model": "claude-sonnet-4-6", "max_tokens": 8, "messages": [
        {"role": "user", "content": [{"type": "text", "text": "```python\n%s```\n" % s}]} for s in sources]}


def sources(template, n):
    return [template.replace("@@", str(i)) for i in range(n)]


def sent(out):
    return [cl._FENCE.search(m["content"][0]["text"]).group("code") for m in out["messages"]]


@pytest.mark.xfail(strict=True, reason="spec 2 names static_extract; static methods are staticmethod_extract's")
def test_spec_static_extract_shortens_a_repeated_static_method():
    _, agg = static_extract.process_body(body(sources(STATIC, 5)))
    assert agg.edits == 2


def test_a_repeated_static_method_is_shortened_by_staticmethod_extract_only():
    srcs = sources(STATIC, 5)
    out, agg = staticmethod_extract.process_body(body(srcs))
    assert agg.edits == 2 and sent(out)[:3] == srcs[:3]
    assert all("identical to S0.parse above" in s for s in sent(out)[3:])
    original = body(srcs)
    out, agg = static_extract.process_body(original)
    assert out is original and agg.edits == 0 and agg.blocks == 5, "read, and claimed by one layer only"


def test_a_unique_static_method_is_sent_in_full():
    srcs = sources(UNIQUE_STATIC, 6)
    original = body(srcs)
    out, agg = staticmethod_extract.process_body(original)
    assert out is original and agg.edits == 0 and agg.blocks == 6
    assert sent(out) == srcs and all("return [p.strip()" in s for s in srcs)


def test_a_repeated_module_function_is_shortened_from_the_fourth_copy_and_a_unique_one_is_not():
    original = body([FN] * 3)
    out, agg = static_extract.process_body(original)
    assert out is original and agg.edits == 0 and agg.blocks == 3
    out, agg = static_extract.process_body(body([FN] * 4))
    assert agg.edits == 1 and sent(out)[:3] == [FN] * 3
    assert sent(out)[3] == 'def slugify(text, sep="-"):\n    ...  # identical to slugify above\n'
    unique = [FN.replace("slugify", "slugify%d" % i) for i in range(5)]
    original = body(unique)
    out, agg = static_extract.process_body(original)
    assert out is original and agg.edits == 0 and agg.blocks == 5 and sent(out) == unique


@pytest.mark.parametrize("env,headers", [
    ({}, None),
    ({ENV: "off"}, None),
    ({ENV: "on", "CHEAPER_LAYERS_DISABLE": "1"}, None),
    ({ENV: "on"}, {"x-cheaper-layers-off": "static_extract"}),
    ({ENV: "on"}, {"x-cheaper-layers-off": "all"}),
])
def test_every_kill_switch_leaves_the_callers_body(env, headers):
    original, sink = body([FN] * 5), lk.MemorySink()
    out, ctx = static_extract.pre_forward(original, headers=headers, sink=sink, env=env)
    assert out is original and ctx is None and not sink.events
    out, ctx = static_extract.pre_forward(original, sink=sink, env={ENV: "on"})
    assert ctx.applied and out != original, "positive control: the same body does change when on"


@pytest.mark.parametrize("mode,changes,booked", [("on", True, 1), ("shadow", False, 0), ("off", False, 0)])
def test_the_gateway_stage_books_tokens_saved_only_when_it_applied_and_records_no_text(mode, changes, booked):
    original, rows = body([FN] * 5), []
    out, _, done = ml.apply_more(original, {}, req_headers={}, session="", model=original["model"],
                                 record_event=lambda layer, **kw: rows.append((layer, kw)), env={ENV: mode})
    assert (out is not original) is changes and not rows, "nothing is booked before the call succeeds"
    done({"input_tokens": 10, "output_tokens": 1, "status": 200, "usage_source": "body"})
    assert len(rows) == booked
    for layer, kw in rows:
        assert layer == "static_extract" and kw["tokens_avoided"] > 0 and kw["basis"] == cl.BASIS
        assert "isalnum" not in repr(kw), "counts and sizes only, never prompt text"


@pytest.mark.xfail(strict=True, reason="repeat_hoist labels by bare name: the pointer can name a redefined function")
def test_the_pointer_is_not_written_after_the_name_was_redefined():
    other = FN.replace("lower()", "upper()")
    out, _ = static_extract.process_body(body([FN, FN, FN, other, FN]))
    assert sent(out)[3] == other
    assert sent(out)[4] == FN, "'identical to slugify above' would now point at the upper() version"
