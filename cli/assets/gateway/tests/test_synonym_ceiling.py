"""scripts/synonym_ceiling.py: the measurement behind docs/infra-savings/2026-12-21-dead-branch-set-synonym-compress.md.

The doc's verdict is a ZERO, and a zero is only evidence if the instrument could have counted. These tests
fix both directions: prose hits are counted, and every span a live layer must leave alone (fence, inline
code, quote, path, table) is not. They also pin that the tool prints counts only, never corpus text."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import tempfile
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[4] / "scripts" / "synonym_ceiling.py"
_spec = importlib.util.spec_from_file_location("synonym_ceiling", _SCRIPT)
sc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sc)

PHRASE = "in order to"


def _hits(text: str) -> int:
    return sc.measure([text], sc.STRICT)["hits"]


def test_prose_hit_is_counted_and_saves_the_phrase_minus_the_replacement():
    r = sc.measure([f"We act {PHRASE} win."], sc.STRICT)
    assert r["hits"] == 1
    assert r["chars_saved"] == len(PHRASE) - len("to")
    assert r["prose_chars"] > 0


def test_a_phrase_wrapped_across_two_lines_is_one_hit():
    assert _hits("We act in order\nto win.") == 1


def test_protected_spans_are_not_counted():
    protected = (
        f"```\n{PHRASE}\n```\n\n"            # fenced code
        f"    {PHRASE} indented code\n\n"    # indented code
        f"see `{PHRASE}` here\n\n"           # inline code
        f"say \"{PHRASE}\" here\n\n"         # quoted
        f"open /a/{PHRASE}/b here\n\n"       # a path
        f"| {PHRASE} | table |\n"            # a table row
    )
    assert _hits(protected) == 0
    assert _hits(protected + f"\n\nAnd {PHRASE} win.") == 1      # the control: the same text can count


def test_a_phrase_inside_a_longer_word_or_hyphen_chain_is_not_a_hit():
    assert _hits("an in-order-to-be thing and utilizer") == 0


def test_empty_input_does_not_divide_by_zero():
    r = sc.measure([""], sc.STRICT)
    assert r["hits"] == 0 and r["share_of_prose_chars"] is None


def test_every_table_row_shortens_the_text_and_names_its_source():
    phrases = [row[0] for row in sc.STRICT]
    assert len(phrases) == len(set(phrases)) >= 20
    for phrase, repl, rule, source in sc.STRICT:
        assert len(repl) < len(phrase), phrase
        assert rule in ("S", "U") and (source == "none" or source.startswith("gsa:")), phrase


def test_output_is_counts_only():
    sentinel = "zq-sentinel-line-must-never-be-printed"
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "a.md").write_text(f"{sentinel} {PHRASE} win.\n", encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            assert sc.main(["--corpus", f"c={d}/*.md"]) == 0
    out = buf.getvalue()
    assert sentinel not in out                      # no line of the corpus is ever printed
    assert json.loads(out)["c"]["strict"]["hits"] == 1
