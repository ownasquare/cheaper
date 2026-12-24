"""decompose, first half: the splitter and the planner. No model is called here."""

import pytest

import decompose as dp
import layer_kit as lk

OPT = {"x-cheaper-decompose": "1"}
WINDOWS = {"cheap": 10_000, "mid": 100_000}
INSTR = "Please summarize this report:"


def paragraphs(n, words=100):
    return "\n\n".join(f"Paragraph {i}. " + "word " * words for i in range(n))


def task(payload, instr=INSTR):
    return {"model": "mid", "max_tokens": 800, "messages": [
        {"role": "user", "content": instr + "\n\n" + payload}]}


def plan(body, headers=OPT, **kw):
    kw.setdefault("windows", WINDOWS)
    return dp.plan_decomposition(body, cheap_model="cheap", mid_model="mid", headers=headers, **kw)


# ---- the splitter ----------------------------------------------------------------------

@pytest.mark.parametrize("name,text,max_chars", [
    ("diff", "".join(f"diff --git a/f{i} b/f{i}\n" + "+line of change\n" * 200 for i in range(6)), 7000),
    ("markdown", "".join(f"\n## Section {i}\n" + "text " * 500 for i in range(8)), 4000),
    ("code", "".join(f"\ndef fn{i}(x):\n" + "    y = x + 1\n" * 150 for i in range(8)), 3500),
    ("paragraphs", paragraphs(40, 80), 2200),
    ("sentences", "".join(f"Sentence number {i} is right here. " for i in range(600)), 1500),
    ("no whitespace", "a" * 5000, 1000),
    ("one long line with spaces", "word " * 3000, 999),
])
def test_chunks_are_lossless_and_never_exceed_the_limit(name, text, max_chars):
    chunks = dp.split_payload(text, max_chars)
    assert "".join(chunks) == text
    assert chunks and max(len(c) for c in chunks) <= max_chars
    if len(text) > max_chars:
        assert len(chunks) >= 2


def test_it_cuts_at_file_headers_when_it_can():
    text = "".join(f"diff --git a/f{i} b/f{i}\n" + "+line of change\n" * 200 for i in range(6))
    chunks = dp.split_payload(text, 7000)
    assert all(c.startswith("diff --git ") for c in chunks)


def test_it_cuts_at_headings_then_paragraphs_then_sentences():
    md = "".join(f"\n## Section {i}\n" + "text " * 500 for i in range(8))
    assert all(c.lstrip("\n").startswith("## Section") for c in dp.split_payload(md, 4000)[1:])
    chunks = dp.split_payload(paragraphs(40, 80), 2200)
    assert all(c.startswith("Paragraph ") for c in chunks)
    sent = "".join(f"Sentence number {i} is right here. " for i in range(600))
    chunks = dp.split_payload(sent, 1500)
    assert all(c.startswith("Sentence number ") for c in chunks)
    assert all(c.rstrip().endswith(".") for c in chunks)


def test_packing_is_greedy_so_chunks_are_nearly_full():
    chunks = dp.split_payload(paragraphs(40, 80), 2200)
    assert all(len(c) > 2200 - 520 for c in chunks[:-1])           # one paragraph is ~ 500 chars


def test_a_hard_cut_prefers_whitespace():
    chunks = dp.split_payload("word " * 3000, 999)
    assert all(c.endswith(" ") for c in chunks[:-1])
    assert dp.split_payload("a" * 5000, 1000) == ["a" * 1000] * 5


def test_small_empty_and_invalid_inputs():
    assert dp.split_payload("short", 100) == ["short"]
    assert dp.split_payload("", 100) == [""]
    with pytest.raises(ValueError):
        dp.split_payload("x", 0)


def test_split_task_separates_a_short_instruction_from_a_long_body():
    body = "x" * 3000
    assert dp.split_task(INSTR + "\n\n" + body) == (INSTR, body)
    assert dp.split_task(body) == ("", body)                               # no blank line
    assert dp.split_task("y" * 700 + "\n\n" + body)[0] == ""               # head too long
    assert dp.split_task(INSTR + "\n\nshort rest")[0] == ""                # rest not much longer
    assert dp.usable_tokens(10_000) == int((10_000 - 2000) * 0.9)


# ---- the planner -----------------------------------------------------------------------

def test_a_task_that_fits_mid_but_not_cheap_is_split():
    p = plan(task(paragraphs(120)))
    assert p.action == "split" and p.reason == "ok" and p.task_class == "summarize"
    assert p.instruction == INSTR and len(p.subtasks) >= 2
    assert "".join(s.text for s in p.subtasks) == paragraphs(120)
    assert [s.index for s in p.subtasks] == list(range(len(p.subtasks)))
    cheap_use = dp.usable_tokens(WINDOWS["cheap"])
    assert all(s.est_tokens <= cheap_use for s in p.subtasks)
    assert p.est_total_tokens > cheap_use and p.cheap_model == "cheap" and p.mid_model == "mid"


@pytest.mark.parametrize("mk,hdr,reason", [
    (lambda: task(paragraphs(120)), {}, "no_opt_in"),
    (lambda: task(paragraphs(120)), {**OPT, "x-cheaper-atomic": "1"}, "atomic_flag"),
    (lambda: {**task(paragraphs(120)), "stream": True}, OPT, "stream"),
    (lambda: {**task(paragraphs(120)), "tools": [{"name": "t"}]}, OPT, "has_tools"),
    (lambda: task(paragraphs(120), instr="Fix this crash:"), OPT, "atomic_class"),
    (lambda: task(paragraphs(120), instr="Write a function that parses this:"), OPT, "atomic_class"),
    (lambda: task(paragraphs(120), instr="Good morning"), OPT, "class"),
    (lambda: task(paragraphs(10)), OPT, "fits_cheap"),
    (lambda: task(paragraphs(700)), OPT, "too_big_for_mid"),
])
def test_it_stands_down_and_says_why(mk, hdr, reason):
    p = plan(mk(), headers=hdr)
    assert p.action == "none" and p.reason == reason and p.subtasks == ()


def test_multi_turn_tool_result_provider_shape_and_window_guards():
    two = task(paragraphs(120))
    two["messages"] = [{"role": "assistant", "content": "hi"}] + two["messages"]
    assert plan(two).reason == "not_single_plain_turn"
    tr = task(paragraphs(120))
    tr["messages"][0]["content"] = [{"type": "tool_result", "tool_use_id": "t", "content": "x"},
                                    {"type": "text", "text": "summarize"}]
    assert plan(tr).reason == "not_single_plain_turn"
    assert plan(task(paragraphs(120)), provider="openai").reason == "provider"
    assert plan({"model": "m"}).reason == "shape"
    assert plan(task(paragraphs(120)), windows={"cheap": 10_000}).reason == "window_unknown"
    assert plan(task(paragraphs(120)), windows={}).reason == "window_unknown"
    assert plan(task(paragraphs(120)), windows={"cheap": 2100, "mid": 100_000}).reason == "window_too_small"


def test_the_system_prompt_counts_toward_the_size():
    b = task(paragraphs(60))                      # ~8.8k tokens: over the 7,200 cheap limit
    assert plan(b).action == "split"
    b2 = task(paragraphs(60))
    b2["system"] = "s" * 300_000                  # pushes it past the mid window (88,200)
    assert plan(b2).reason == "too_big_for_mid"


def test_planning_a_megabyte_task_is_inside_the_latency_budget():
    big = task(paragraphs(2400, 100))
    assert len(big["messages"][0]["content"]) > 1_200_000
    times = []
    # 40 samples, so p95 is a percentile: under 20 it is the single slowest run
    for _ in range(40):
        with lk.timed() as t:
            p = plan(big, windows={"cheap": 10_000, "mid": 1_000_000})
        times.append(t.ms)
        assert p.action == "split" and len(p.subtasks) > 20
    assert len(times) == 40 and lk.p95(times) < lk.LATENCY_BUDGET_MS
