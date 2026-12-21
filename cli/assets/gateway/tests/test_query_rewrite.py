"""query_rewrite.compress: what the compressor removes, and what it can never remove.

  survival     a file path, an error message and an explicit instruction come out byte-for-byte
  floor        under 200 tokens it does nothing
  fail closed  a rule that eats a negation, a modal, an ALL-CAPS word, a token or a protected line
               is caught by the independent check and the whole block is returned unchanged
"""

import re
import time

import pytest
import query_rewrite as qr
import rewrite_fixtures as rf
from rewrite_fixtures import chatty

PATH = "src/billing/invoice_totals.py:118"
ERROR = "TypeError: unsupported operand type(s) for +: 'int' and 'NoneType' when the cart is empty."
RULE = "You must NOT modify anything under tests/golden/ and do not rename the public function total_cents()."


def constrained():
    return "\n".join([
        f"Hi Claude, I was wondering if you could please look at {PATH} which basically fails.",
        f"The failure is: {ERROR}", RULE, chatty(1)])


def test_a_known_constraint_survives_the_rewrite():
    r = qr.compress(constrained())
    assert r.applied and r.reason == "ok" and r.chars_after < r.chars_before
    for must in (PATH, ERROR, RULE):
        assert must in r.text, must
    assert r.text.count("NOT") == 1 and r.text.count("do not") >= 1


def test_the_removed_filler_is_really_gone():
    r = qr.compress(constrained())
    for gone in ("I was wondering", "basically", "Hi Claude", "in order to", "really"):
        assert gone not in r.text, gone


def test_protected_regions_come_out_byte_for_byte():
    prot = ("```python\ndef f(x):\n    return   x  +  1   # please   keep  this\n```\n"
            "`very_basically_named()` and https://example.com/a/very/basically?q=1 and "
            "\"I was wondering if you could please\" are quoted.\n"
            "    indented   code   with   really   odd  spacing\n"
            '{"key": "very basically please"}\n'
            "| a | very | please |\n"
            "> quoted  material  please\n"
            "Traceback (most recent call last):\n"
            "ValueError: basically wrong  value\n")
    r = qr.compress(chatty(2) + "\n" + prot)
    assert r.applied
    for line in prot.rstrip("\n").split("\n"):
        assert line in r.text, line


def test_numbers_and_identifiers_survive():
    text = chatty(3) + "\nThe deadline is 2026-01-15, retry 3 times, port 8443, v2.4.1, ver_2 and getUser()."
    r = qr.compress(text)
    assert r.applied
    for tok in ("2026-01-15", "3 times", "8443", "v2.4.1", "ver_2", "getUser()"):
        assert tok in r.text, tok


@pytest.mark.parametrize("phrase", ["just", "only", "literally", "actually", "completely", "not", "never"])
def test_words_that_can_carry_a_constraint_are_never_removed(phrase):
    text = chatty(4) + f"\nDo {phrase} the one thing here and nothing beyond it, {phrase} that."
    r = qr.compress(text)
    assert r.applied and r.text.count(phrase) == text.count(phrase)


def test_code_in_a_prose_line_is_not_respaced():
    """Found on this repo's own docs: removing the space before punctuation turned `r.status !== 200` into
    `r.status!== 200` and `a ?? b` into `a ? b`; the survival check refused the whole block."""
    code = "Then check that r.status !== 200 and that a ?? b and !!flag and x , y hold."
    r = qr.compress(chatty(1) + "\n" + code)
    assert r.applied and r.reason == "ok" and code in r.text


def test_a_rule_that_enables_an_earlier_rule_needs_the_fixed_point_loop():
    text = chatty(2) + "\nCould you could you check the config twice."
    r = qr.compress(text)
    assert r.applied and "Check the config twice." in r.text and "ould you" not in r.text
    assert qr.compress(r.text).text == r.text


def test_a_block_under_200_tokens_is_left_alone():
    short = chatty(1, n=4)
    assert qr.est_tokens(len(short)) < qr.MIN_TOKENS
    r = qr.compress(short)
    assert not r.applied and r.reason == "too_short" and r.text == short


def test_the_floor_is_800_characters_and_an_estimate_not_a_tokenizer():
    assert qr.MIN_CHARS == 800 and qr.est_tokens(800) == 200 and qr.est_tokens(799) == 200
    at = ("Please " + "word " * 200)[:800]
    assert len(at) == 800 and qr.compress(at).reason != "too_short"
    assert qr.compress(at[:799]).reason == "too_short"


def test_compress_is_deterministic_and_idempotent():
    for text in (constrained(), chatty(5), chatty(6, n=20)):
        r = qr.compress(text)
        assert qr.compress(text).text == r.text and r.applied
        again = qr.compress(r.text)
        assert again.text == r.text and not again.applied


def test_a_tiny_saving_is_not_worth_a_decision():
    text = "x " * 400 + "please do it"
    r = qr.compress(text)
    assert not r.applied and r.reason == "negligible" and r.text == text


@pytest.mark.parametrize("v", [None, 5, [], {}, b"x", 1.5, object(), "a\x00" * 900])
def test_compress_takes_anything_without_raising(v):
    assert not qr.compress(v).applied


def _evil(monkeypatch, pattern, repl):
    monkeypatch.setattr(qr, "_RULES", [("evil", re.compile(pattern), lambda m: repl)])


@pytest.mark.parametrize("pattern,extra", [
    (r"\bnot\b", "Do not touch the config."),                # eats a negation
    (r"\bmust\b", "It must stay."),                          # eats a modal
    (r"\bNEVER\b", "NEVER delete it."),                      # lowers an ALL-CAPS word
])
def test_a_rule_that_changes_what_must_survive_is_rejected_whole(monkeypatch, pattern, extra):
    _evil(monkeypatch, pattern, "" if pattern != r"\bNEVER\b" else "never")
    text = chatty(1) + "\n" + extra
    r = qr.compress(text)
    assert not r.applied and r.reason == "invariant" and r.text == text


def test_the_same_machinery_accepts_a_harmless_rule(monkeypatch):
    _evil(monkeypatch, r"\bthe totals\b", "totals")      # the control: the check is not a blanket no
    r = qr.compress(chatty(1) + "\nKeep the totals.")
    assert r.applied and "Keep totals." in r.text


def test_an_altered_technical_token_is_rejected_whole(monkeypatch):
    real = qr._prose_pass
    monkeypatch.setattr(qr, "_prose_pass", lambda t, c: real(t, c).replace("invoice_totals.py", "invoice.py"))
    text = constrained()
    r = qr.compress(text)
    assert not r.applied and r.reason == "invariant" and r.text == text


def test_an_altered_protected_line_is_rejected_whole(monkeypatch):
    real = qr._prose_pass
    monkeypatch.setattr(qr, "_prose_pass", lambda t, c: real(t, c).replace("    return x", "    return y"))
    r = qr.compress(chatty(1) + "\n```\ndef f(x):\n    return x\n```")
    assert not r.applied and r.reason == "invariant"


def test_a_pathological_line_is_bounded():
    text = "hello there please do this " * 40 + "\n" + "x" * 150_000 + "\n" + "very good " * 50
    t0 = time.perf_counter()
    r = qr.compress(text)
    assert time.perf_counter() - t0 < 2.0 and "x" * 150_000 in r.text


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    rf.reset(monkeypatch)
