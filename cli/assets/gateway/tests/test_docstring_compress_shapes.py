"""docstring_compress, shapes: every docstring form, and the two guarantees that make `on` safe.

1. The code is untouched: the AST with docstrings removed is equal before and after.
2. Extractive: every output line is an input line, except the marker and a synthesized closing quote.
"""

import ast

import pytest

import docstring_compress as dc
from docstring_fixtures import FILLER, PLAIN, listing, mod

BODY = ("    Walks the children depth first and emits one entry per node, skipping hidden\n"
        "    nodes. The order is stable across calls and does not depend on the dictionary\n"
        "    ordering of the attributes, which makes snapshots comparable between releases.\n")

SHAPES = {
    "class": 'class Tree:\n    """Hold the widget tree.\n\n' + BODY + '    """\n\n    x = 1\n',
    "method": 'class Tree:\n    x = 1\n\n    def walk(self):\n        """Walk the tree.\n\n' +
              BODY.replace("    Walks", "        Walks").replace("\n    ", "\n        ") +
              '        """\n        return 1\n',
    "async": 'async def fetch_all(urls):\n    """Fetch every url in order.\n\n' + BODY + '    """\n    return urls\n',
    "single_quotes": "def walk(n):\n    '''Walk the tree.\n\n" + BODY + "    '''\n    return n\n",
    "raw_prefix": 'def walk(n):\n    r"""Walk the tree.\n\n' + BODY + '    """\n    return n\n',
    "text_before_close": 'def walk(n):\n    """Walk the tree.\n\n' + BODY + '    Last line of prose."""\n    return n\n',
    "bare_open": 'def walk(n):\n    """\n    Walk the tree.\n\n' + BODY + '    """\n    return n\n',
    "only_a_docstring": 'def walk(n):\n    """Walk the tree.\n\n' + BODY + '    """\n',
    "nested": 'def outer():\n    def inner(n):\n        """Walk the tree.\n\n' +
              BODY.replace("\n    ", "\n        ").replace("    Walks", "        Walks") +
              '        """\n        return n\n    return inner\n',
    "module": '"""Widget helpers for the layout code.\n\n' + BODY + '"""\n\nX = 1\n',
    "crlf": 'def walk(n):\n    """Walk the tree.\n\n' + BODY + '    """\n    return n\n',
}


def sig(src):
    return dc.code_signature(ast.parse(src))


def strip_numbers(text):
    return "".join(ln.split("\t", 1)[1] if "\t" in ln else ln for ln in text.splitlines(True))


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_code_is_untouched_and_every_kept_line_is_an_input_line(name):
    src = mod(SHAPES[name])
    if name == "crlf":
        src = src.replace("\n", "\r\n")
    r = dc.compress_text(listing(src), frozenset(), "zzz_none")
    assert len(r.edits) == 1, (name, r.skip, r.outcomes)
    out = strip_numbers(r.text)
    assert sig(out.replace("\r\n", "\n")) == sig(src.replace("\r\n", "\n"))
    assert len(out) < len(src)
    own = set(src.splitlines())
    extra = [ln for ln in out.splitlines() if ln not in own]
    assert len(extra) <= 2 and all("[docstring trimmed" in x or x.strip() in ('"""', "'''") for x in extra), extra


def test_a_synthesized_closing_quote_only_when_the_last_line_had_text():
    own = dc.compress_text(listing(mod(PLAIN)), frozenset(), "zzz_none")
    texty = dc.compress_text(listing(mod(SHAPES["text_before_close"])), frozenset(), "zzz_none")
    assert own.edits[0].close is None and texty.edits[0].close == '"""'
    assert "Last line of prose" not in texty.text


def test_a_docstring_that_is_the_only_statement_stays_a_valid_function():
    r = dc.compress_text(listing(mod(SHAPES["only_a_docstring"])), frozenset(), "zzz_none")
    assert len(r.edits) == 1
    tree = ast.parse(strip_numbers(r.text))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "walk")
    assert ast.get_docstring(fn).startswith("Walk the tree.")


def test_a_single_line_docstring_and_a_one_paragraph_docstring_are_left_alone():
    one = 'def walk(n):\n    """Walk the tree."""\n    return n\n'
    para = 'def walk(n):\n    """Walk the tree and then, because the order matters to the\n    caller, hand back a list in the same order as the input."""\n    return n\n'
    for src in (one, para):
        r = dc.compress_text(listing(mod(src)), frozenset(), "zzz_none")
        assert r.edits == ()


def test_a_long_first_sentence_is_not_cut_in_the_middle():
    long_first = 'def walk(n):\n    """Walk\n    the\n    tree\n    in\n    order.\n\n' + BODY + '    """\n    return n\n'
    r = dc.compress_text(listing(mod(long_first)), frozenset(), "zzz_none")
    assert r.edits == () and r.outcomes[0][0] == "long_summary"


def test_an_abbreviation_does_not_end_the_first_sentence():
    src = 'def walk(n):\n    """Walk the tree, e.g.\n    breadth first.\n\n' + BODY + '    """\n    return n\n'
    r = dc.compress_text(listing(mod(src)), frozenset(), "zzz_none")
    assert len(r.edits) == 1 and "breadth first." in r.text


def test_a_fragment_that_does_not_parse_is_left_whole():
    frag = "".join("    " + ln for ln in (PLAIN + FILLER).splitlines(True))
    text = listing(frag, start=40)
    r = dc.compress_text(text, frozenset(), "zzz_none")
    assert r.edits == () and r.skip == "unparseable" and r.text == text


def test_size_gates_are_pure_and_leave_the_text_whole():
    small, big = "x = 1\n" * 10, "x = 1\n" * (dc.MAX_BLOCK_CHARS // 6 + 10)
    assert dc.compress_text(small).skip == "size" and dc.compress_text(big).skip == "size"


def test_a_lone_carriage_return_is_not_guessed_at():
    text = listing(mod(PLAIN)).replace("\n", "\r", 3)
    assert dc.compress_text(text, frozenset(), "zzz_none").skip in ("odd_newlines", "bad_numbering")


def test_a_guard_failure_leaves_the_text_whole(monkeypatch):
    monkeypatch.setattr(dc, "code_signature", lambda tree: str(id(tree)))
    text = listing(mod(PLAIN))
    r = dc.compress_text(text, frozenset(), "zzz_none")
    assert r.edits == () and r.skip == "ast_changed" and r.text == text


def test_an_edit_that_saves_too_little_is_not_made():
    small = ('def walk(n):\n    """Walk the tree.\n\n    Visits every node once and returns them.\n'
             '    The order is the order of the walk.\n    """\n    return n\n')
    r = dc.compress_text(listing(mod(small)), frozenset(), "zzz_none")
    assert r.edits == () and r.outcomes[0][0] == "too_small"
