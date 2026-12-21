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
    assert f"v{nt.VERSION}" in marker and "600 lines" in marker and "Re-run the same call" in marker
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


@pytest.mark.parametrize("n", [89, 150, 2000])
def test_output_never_longer_than_input_for_line_mode(n):
    text = "\n".join(f"line {i} " + "w" * 60 for i in range(n))
    out = nt.compress_text(text)
    assert out is None or len(out) < len(text)
