"""task_class: a report, not a verdict. The tests pin the property the layers rely on:
the classifier fails toward the CRITICAL classes, so a wrong answer costs a missed
saving and never a damaged answer."""

import pytest

import task_class as tc


def _body(text, extra=None):
    content = [{"type": "text", "text": text}] + (extra or [])
    return {"model": "m", "messages": [{"role": "user", "content": content}]}


@pytest.mark.parametrize("text,expected", [
    ("Summarize this article in a few lines", tc.SUMMARIZE),
    ("tl;dr of the meeting notes please", tc.SUMMARIZE),
    ("Explain how a B-tree works", tc.EXPLAIN),
    ("What is a monad?", tc.EXPLAIN),
    ("Review this PR and give feedback", tc.REVIEW),
    ("Please audit the settings module", tc.REVIEW),
    ("Fix the failing test in auth.py", tc.CODE_FIX),
    ("This crashes with a traceback, help", tc.CODE_FIX),
    ("Write a function that parses ISO dates", tc.CODE_GEN),
    ("Implement a REST endpoint for orders", tc.CODE_GEN),
    ("Good morning", tc.DEFAULT),
    ("", tc.DEFAULT),
])
def test_table(text, expected):
    assert tc.classify(_body(text)).name == expected


def test_precedence_prefers_the_critical_class():
    # "explain this error" mentions both; the critical class must win.
    r = tc.classify(_body("Explain this error to me"))
    assert r.name == tc.CODE_FIX and r.atomic is True and r.confidence == 0.6
    assert set(r.signals) >= {tc.CODE_FIX, tc.EXPLAIN}


def test_review_of_a_diff_containing_fix_words_is_critical():
    r = tc.classify(_body("Review this diff:\n- bug fixed\n+ fixes the crash"))
    assert r.name == tc.CODE_FIX


def test_atomic_only_for_critical_classes():
    assert tc.CRITICAL == frozenset({tc.CODE_FIX, tc.CODE_GEN})
    assert tc.classify(_body("Summarize this")).atomic is False
    assert tc.classify(_body("Fix this bug")).atomic is True
    assert tc.classify(_body("Good morning")).atomic is False


def test_confidence_levels():
    assert tc.classify(_body("Summarize this")).confidence == 0.9
    assert tc.classify(_body("hello")).confidence == 0.0


def test_tool_result_text_is_never_read():
    body = _body("summarize the above", extra=[
        {"type": "tool_result", "tool_use_id": "t", "content": "FAIL error crash traceback fix"}])
    assert tc.classify(body).name == tc.SUMMARIZE


def test_only_the_last_user_turn_counts():
    body = {"model": "m", "messages": [
        {"role": "user", "content": "fix the crash"},
        {"role": "assistant", "content": "done"},
        {"role": "user", "content": "now summarize what changed"}]}
    assert tc.classify(body).name == tc.SUMMARIZE


def test_an_instruction_at_the_far_end_of_a_long_turn_is_still_found():
    filler = "lorem ipsum dolor sit amet " * 2000      # ~54k chars, no signal words
    assert tc.classify(_body(filler + "\nPlease summarize the above.")).name == tc.SUMMARIZE
    assert tc.classify(_body("Please summarize:\n" + filler)).name == tc.SUMMARIZE


def test_a_signal_buried_in_the_middle_of_a_huge_turn_is_ignored_by_design():
    # The head/tail bound keeps the cost flat. The middle is not read, so a huge paste
    # cannot flip the class; the result is the default, which every layer leaves alone.
    filler = "lorem ipsum dolor sit amet " * 4000
    middle = filler + " fix the crash " + filler
    assert tc.classify(_body(middle)).name == tc.DEFAULT


def test_classifier_never_raises_on_malformed_bodies():
    for bad in (None, {}, {"messages": None}, {"messages": [None]}, {"messages": "x"}):
        assert tc.classify(bad).name == tc.DEFAULT


def test_classify_text_default_and_nonempty_companion():
    assert len(tc.CLASSES) == 5          # an emptiness guard for the table above
    assert tc.classify_text("").name == tc.DEFAULT
