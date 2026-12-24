"""nonllm_text.compress_text: pure, deterministic, and honest about what it leaves out."""

import time

import nonllm_text as nt
import pytest
from nonllm_fixtures import CANARY, big


def test_the_floor_is_one_thousand_tokens_at_four_characters_per_token():
    assert nt.MIN_CHARS // nt.CHARS_PER_TOKEN == 1000
    assert nt.compress_text("x\n" * 1999) is None, "3,998 characters: under the floor, whatever the saving"
    assert nt.compress_text("x\n" * 2000) is not None, "4,000 characters: at the floor"
    assert nt.compress_text(None) is None and nt.compress_text(12) is None


def test_the_same_text_gives_the_same_bytes_whatever_the_clock_or_the_call_count(monkeypatch):
    text = big(error_at=300)
    first = nt.compress_text(text)
    monkeypatch.setattr(time, "time", lambda: (_ for _ in ()).throw(AssertionError("read the clock")))
    monkeypatch.setattr(time, "perf_counter", lambda: (_ for _ in ()).throw(AssertionError("read the clock")))
    again = [nt.compress_text(text) for _ in range(5)]
    assert first is not None and all(a == first for a in again)


def test_keeps_head_tail_and_error_lines_and_says_what_it_left_out():
    text = big(error_at=300)
    out = nt.compress_text(text)
    lines = out.split("\n")
    assert lines[0] == text.split("\n")[0] and lines[-1] == text.split("\n")[-1]
    assert any(f"row 0300 ERROR" in ln and CANARY in ln for ln in lines), "the error line is kept"
    marker = next(ln for ln in lines if ln.startswith("[cheaper nonllm_compress"))
    assert f"v{nt.VERSION}" in marker and "of 600 lines" in marker and "1 of 1 error-looking" in marker
    assert "narrower read-only command" in marker and "only if" not in marker.lower()
    assert "519 of 600 lines omitted" in marker      # 520 middle lines minus the 1 error line kept
    assert len(out) <= len(text) * (1 - nt.MIN_SAVING)


def test_a_middle_line_that_is_not_an_error_is_dropped():
    out = nt.compress_text(big())
    assert "row 0300" not in out and "row 0000" in out and "row 0599" in out


def test_few_long_lines_keep_both_ends_by_characters():
    text = "A" * 3000 + "M" * 15000 + "Z" * 3000
    out = nt.compress_text(text)
    assert out.startswith("A" * nt.CHAR_HEAD) and out.endswith("Z" * nt.CHAR_TAIL)
    assert "characters omitted from the middle" in out and "M" not in out
    assert len(out) < len(text) * 0.5


def test_a_very_long_line_is_cut_and_the_cut_is_counted():
    lines = [f"l{i}" for i in range(120)]
    lines[5] = "q" * 900
    out = nt.compress_text("\n".join(lines) + "\n" + "pad " * 1200)
    assert out is not None and "q" * nt.LINE_CAP + "...[+500 chars]" in out


def test_no_result_is_returned_unless_it_is_at_least_a_quarter_shorter():
    text = "\n".join(f"{i:04d} padding padding padding padding pad" for i in range(100))   # ~4,500 chars
    assert len(text) >= nt.MIN_CHARS
    assert nt.compress_text(text) is None


def test_estimates_are_characters_over_four_and_never_negative():
    assert nt.est_tokens(4000) == 1000 and nt.est_tokens(3) == 0 and nt.est_tokens(-5) == 0


@pytest.mark.parametrize("n", [150, 2000])
def test_line_mode_makes_a_long_log_at_least_a_quarter_shorter(n):
    text = "\n".join(f"line {i} " + "w" * 60 for i in range(n))
    out = nt.compress_text(text)
    assert out is not None and len(out) <= len(text) * 0.75


def _marker(out):
    return next(ln for ln in out.split("\n") if ln.startswith("[cheaper nonllm_compress"))


def test_a_late_fatal_survives_sixty_early_warnings_and_the_marker_counts_what_it_dropped():
    body = [f"row {i:04d} filler filler filler filler" for i in range(800)]
    for k in range(60):
        body[100 + k] = f"w {k:04d} WARNING: deprecated thing {k}"
    body[700] = "FATAL: database migration failed"
    out = nt.compress_text("\n".join(body))
    assert "FATAL: database migration failed" in out
    assert "40 of 61 error-looking lines" in _marker(out), "the marker says some signal lines were dropped"


def test_more_errors_than_slots_keeps_the_first_and_the_last_in_their_original_order():
    body = [f"row {i:04d} filler filler filler filler" for i in range(900)]
    for k in range(100):
        body[100 + k * 5] = f"ERROR {k:03d} bad"
    errs = [ln for ln in nt.compress_text("\n".join(body)).split("\n") if ln.startswith("ERROR")]
    assert len(errs) == nt.MAX_SIGNAL_LINES == 40 and errs == sorted(errs)
    assert errs[0] == "ERROR 000 bad" and errs[19] == "ERROR 019 bad"
    assert errs[20] == "ERROR 080 bad" and errs[-1] == "ERROR 099 bad"
    assert "40 of 100 error-looking lines" in _marker(nt.compress_text("\n".join(body)))


def test_the_character_mode_marker_carries_the_same_advice():
    out = nt.compress_text("A" * 3000 + "M" * 15000 + "Z" * 3000)
    assert "narrower read-only command" in out


def test_exactly_the_first_forty_and_last_forty_lines_are_kept_whole():
    text = big()
    lines, out = text.split("\n"), nt.compress_text(text).split("\n")
    assert out[:40] == lines[:40] and out[-40:] == lines[-40:]


def test_a_log_of_eighty_eight_lines_is_cut_by_characters_and_eighty_nine_cannot_be_cut_enough():
    lines = [f"line {i:03d} " + "w" * 110 for i in range(88)]
    assert "characters omitted" in nt.compress_text("\n".join(lines))
    assert nt.compress_text("\n".join(lines + ["line 088 " + "w" * 110])) is None


def test_a_warning_before_an_error_keeps_their_original_order():
    body = [f"row {i:04d} filler filler filler filler" for i in range(600)]
    body[200], body[400] = "WARNING: slow", "ERROR: bad"
    out = nt.compress_text("\n".join(body))
    assert out.index("WARNING: slow") < out.index("ERROR: bad")


def test_the_character_mode_marker_says_how_many_characters_were_left_out():
    out = nt.compress_text("A" * 3000 + "M" * 15000 + "Z" * 3000)
    assert "17400 of 21000 characters omitted" in out


@pytest.mark.parametrize("line", [
    "Exception in thread main", "Traceback (most recent call last):", "panic: nil pointer",
    "assertion failed: x == y", "the build failure was total", '  File "app.py", line 3, in <module>',
    "    at Foo.bar (/src/foo.js:10:5)", "main.c:10:5: note: x", "TypeError: x is not a function",
    "java.lang.NullPointerException: x", "npm ERR! code 1", "step failed"])
def test_every_kind_of_error_looking_line_in_the_middle_is_kept(line):
    body = [f"row {i:04d} filler filler filler filler" for i in range(600)]
    body[300] = line
    assert line in nt.compress_text("\n".join(body)).split("\n")


@pytest.mark.parametrize("line", ["a horrible day", "the terror continues", "no problems at all"])
def test_ordinary_words_that_merely_contain_an_error_word_are_not_taken_for_errors(line):
    body = [f"row {i:04d} filler filler filler filler" for i in range(600)]
    body[300] = line
    assert line not in nt.compress_text("\n".join(body)).split("\n")
