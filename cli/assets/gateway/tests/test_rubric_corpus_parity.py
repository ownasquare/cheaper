"""Fix 6: ONE worked-example corpus, asserted against BOTH the rubric and the cascade.

The rubric (`cli/assets/plugin/skills/adaptive-model-router/references/complexity-rubric.md`)
and the regex cascade in router.py are one product with two policies, and they drifted
because nothing compared them. This file is that comparison.

The corpus is the doc's 16 worked examples (10 tier examples + the 6 "ordinary engineering
English" false-positive rows) plus the two "size / fence" rows from its section 2. Every row
carries an `anchor`: a literal substring that MUST appear in the rubric file, so the corpus
cannot silently drift away from the document it claims to mirror.

WHAT IS ASSERTED. `_content_tier` (the cascade in isolation, before any ceiling -- the
doc's own unit of comparison) is run on each row and compared with the tier the rubric
declares. The disagreements are PINNED in KNOWN_DIVERGENCES, with the reason, rather than
forced green: a classifier measured at AUC ~0.5 (router.py header) is not going to agree
with a human rubric on everything, and the honest figure is 13/16 on the doc's examples.
If a pattern change closes one the test fails and the entry is deleted; if it opens one the
test fails and a human decides whether the rubric or the cascade is wrong.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import router as R  # noqa: E402
from router import RouterConfig, decide  # noqa: E402

RUBRIC = os.path.normpath(os.path.join(
    os.path.dirname(__file__), "..", "..", "plugin", "skills", "adaptive-model-router",
    "references", "complexity-rubric.md"))

# (id, group, anchor-in-rubric, concrete text, tier the rubric declares)
CORPUS = [
    ("t1-capital", "t1", "What's the capital of Australia?",
     "What's the capital of Australia?", "haiku"),
    ("t1-formal", "t1", "Rewrite this sentence to sound more formal",
     "Rewrite this sentence to sound more formal: the meeting is at noon.", "haiku"),
    ("t1-fib", "t1", "Write a Python function that returns the nth Fibonacci number.",
     "Write a Python function that returns the nth Fibonacci number.", "haiku"),
    ("t1-bullets", "t1", "Turn these bullet points into a short paragraph.",
     "Turn these bullet points into a short paragraph.", "haiku"),
    ("t2-paginate", "t2", "Add pagination to this REST endpoint and update the tests.",
     "Add pagination to this REST endpoint and update the tests.", "sonnet"),
    ("t2-summarize", "t2", "Summarize these 6 meeting notes into themes with action items.",
     "Summarize these 6 meeting notes into themes with action items.", "sonnet"),
    ("t2-slow-sql", "t2", "Walk through why this SQL query is slow and suggest indexes.",
     "Walk through why this SQL query is slow and suggest indexes.", "sonnet"),
    ("t3-deadlock", "t3", "Our service deadlocks under load maybe once a day",
     "Our service deadlocks under load maybe once a day -- here are the logs and the "
     "thread code. Find it.", "opus"),
    ("t3-sharding", "t3", "Design the sharding and consistency model for this multi-region datastore.",
     "Design the sharding and consistency model for this multi-region datastore.", "opus"),
    ("t3-contract", "t3", "Is this contract clause enforceable and what are the risks?",
     "Is this contract clause enforceable and what are the risks?", "opus"),
    ("fp-contract", "fp", "Update the API contract doc for the new field.",
     "Update the API contract doc for the new field.", "haiku"),
    ("fp-architecture", "fp", "Explain the architecture of this file in two sentences.",
     "Explain the architecture of this file in two sentences.", "haiku"),
    ("fp-crypto", "fp", "What does this cryptocurrency ticker symbol stand for?",
     "What does this cryptocurrency ticker symbol stand for?", "haiku"),
    ("fp-sanitizer", "fp", "Add a sanitizer flag to the build script.",
     "Add a sanitizer flag to the build script.", "haiku"),
    ("fp-lock", "fp", "Where is the lock file for this package manager?",
     "Where is the lock file for this package manager?", "haiku"),
    ("fp-diagnose", "fp", "Diagnose why this unit test is flaky.",
     "Diagnose why this unit test is flaky.", "haiku"),
    # section 2 (size and fences): decoupled volume and formatting are Tier 1
    ("s2-long-reformat", "s2", "6,250-char \"reformat this list, one per line\"",
     "Reformat this list, one per line.\n" + "item\n" * 1250, "haiku"),
    ("s2-fenced-typo", "s2", "one-typo fix wrapped in a code fence",
     "fix the typo:\n```\nprnit('x')\n```", "haiku"),
]

# Disagreements between the cascade and the rubric that are KNOWN and DELIBERATE-OR-OPEN.
#
# EMPTY NOW. It held three rows, each pinned with its reason, which is how they stayed visible:
#   t2-summarize  one moderate signal (`summar`) against min_moderate_signals=2 -- closed by the
#                 sonnet pattern `\baction items?\b`, the second signal the sentence carries
#                 (the band itself is untouched: lowering it was measured anti-predictive);
#   t3-deadlock   `\bdeadlock\b` missed the plural the rubric's own example uses -- closed by
#                 `\bdeadlock(?:s|ed|ing)\b` beside the original;
#   t3-sharding   'sharding' is one weak domain with no risk cue -- closed by the multiword strong
#                 term `\bconsistency model\b`.
# The tests below still compare the cascade with the rubric row by row, so a NEW disagreement
# fails here exactly as these three did.
KNOWN_DIVERGENCES = {}


def _rubric_text():
    with open(RUBRIC, encoding="utf-8") as fh:
        return " ".join(fh.read().split())


def test_the_corpus_is_the_rubrics_16_worked_examples_plus_the_section_2_rows():
    groups = [c[1] for c in CORPUS]
    assert len([g for g in groups if g in ("t1", "t2", "t3", "fp")]) == 16
    assert groups.count("s2") == 2
    assert len({c[0] for c in CORPUS}) == len(CORPUS), "ids are unique"


@pytest.mark.parametrize("row", CORPUS, ids=[c[0] for c in CORPUS])
def test_every_corpus_row_is_anchored_in_the_rubric_file(row):
    assert os.path.exists(RUBRIC), RUBRIC
    assert " ".join(row[2].split()) in _rubric_text(), row[0]


def test_the_cascade_disagrees_with_the_rubric_on_exactly_the_known_rows():
    cfg = RouterConfig()
    got = {c[0]: R._content_tier(c[3], cfg)[0] for c in CORPUS}
    assert len(got) == len(CORPUS) >= 18
    diverge = {c[0] for c in CORPUS if got[c[0]] != c[4]}
    assert diverge == set(KNOWN_DIVERGENCES), (
        f"divergences changed: now {sorted(diverge)} (pinned {sorted(KNOWN_DIVERGENCES)})")
    # agreement on the doc's own 16 examples, as a number a reader can quote
    sixteen = [c for c in CORPUS if c[1] != "s2"]
    agree = sum(1 for c in sixteen if got[c[0]] == c[4])
    assert (agree, len(sixteen)) == (16, 16)


def test_the_codex_fingerprint_agrees_with_the_rubric_on_the_same_rows():
    cfg = RouterConfig()
    got = {c[0]: R._content_tier(c[3], cfg, R._CODEX_FP)[0] for c in CORPUS}
    assert {c[0] for c in CORPUS if got[c[0]] != c[4]} == set(KNOWN_DIVERGENCES)


# --- the fixes this file exists to pin -------------------------------------------------

def test_the_false_positive_rows_are_not_auto_escalated():
    cfg = RouterConfig()
    rows = [c for c in CORPUS if c[1] == "fp"]
    assert len(rows) == 6
    for c in rows:
        tier, reason, hard = R._content_tier(c[3], cfg)
        assert hard is False and tier == "haiku", (c[0], reason)


def test_a_code_fence_is_not_a_difficulty_signal():
    cfg = RouterConfig()
    assert not any("code block" in s for s in R._moderate_signals("```\nx\n```", cfg))
    assert R._moderate_signals("fix the typo:\n```\nprnit('x')\n```", cfg) == []
    # long AND fenced is ONE signal (length), not two
    assert R._content_tier("```\n" + "x" * 5000 + "\n```", cfg)[0] == "haiku"
    # long AND a lexical task signal are two independent signals
    assert R._content_tier("refactor this\n" + "x" * 5000, cfg)[0] == "sonnet"


def test_the_length_rule_measures_the_user_turn_only():
    cfg = RouterConfig()
    b = {"model": "claude-opus-5", "system": "You are a harness. " * 400,
         "messages": [{"role": "user", "content": "hi"}]}
    assert len(b["system"]) > cfg.long_request_chars
    assert decide(b, cfg).tier == "haiku"


def test_sanitiz_is_weak_not_strong_and_still_escalates_with_a_risk_cue():
    cfg = RouterConfig()
    assert r"\bsanitiz" not in R._STRONG_PATTERNS          # the bare stem is not unambiguous
    assert any(p.startswith(r"\bsanitiz(?:e|es|ed|ing)") for p in R._STRONG_PATTERNS)
    # the verb + security object is still strong with no risk word anywhere
    assert R._content_tier("we need to sanitize this input before it reaches the query",
                           RouterConfig())[2] is True
    assert any("sanitiz" in p for p in R._WEAK_GROUPS["security"])
    assert R._content_tier("Add a sanitizer flag to the build script.", cfg)[2] is False
    tier, reason, hard = R._content_tier("Sanitize user input to prevent injection.", cfg)
    assert hard is True and tier == "opus", reason
    tier, reason, hard = R._content_tier(
        "Check the sanitizer and the lock handling together.", cfg)
    assert hard is True, reason   # security + concurrency: two independent domains
    # ...whereas two words from ONE domain are one signal and escalate nothing
    assert R._content_tier("Check the sanitizer and the authentication code.", cfg)[2] is False


def test_crypto_and_diagnos_boundaries():
    cfg = RouterConfig()
    crypto = [r for r in R._WEAK_RES["security"] if "crypto" in r.pattern][0]
    assert not crypto.search("cryptocurrency") and not crypto.search("cryptos")
    for ok in ("crypto", "cryptography", "cryptographic"):
        assert crypto.search(ok), ok
    diag = R._WEAK_RES["medical"][1]
    assert not diag.search("diagnose why this fails") and not diag.search("diagnostic output")
    for ok in ("diagnosis", "diagnoses", "diagnosed"):
        assert diag.search(ok), ok
    assert R._content_tier("Review the diagnosis in this medical record.", cfg)[2] is True


@pytest.mark.parametrize("text", [
    "Walk through why this SQL query is slow and suggest indexes. Also explain the query plan.",
    "Fix the N+1 query.", "Explain analyze this statement.", "Fix the cache invalidation bug.",
    "Reduce latency.", "Measure throughput.", "Write a benchmark.",
])
def test_each_perf_pattern_fires_as_a_moderate_signal(text):
    assert len(R._moderate_signals(text, RouterConfig())) >= 1, text


def test_perf_patterns_are_moderate_one_alone_does_not_reach_sonnet():
    cfg = RouterConfig()
    assert R._content_tier("Reduce latency.", cfg)[0] == "haiku"
    # one PATTERN is one signal however many of its words match (latency + benchmark share one)
    assert R._content_tier("Reduce latency and write a benchmark.", cfg)[0] == "haiku"
    assert R._content_tier("Reduce latency and fix the N+1 query.", cfg)[0] == "sonnet"
    # 'add index.html' is not an index suggestion
    assert R._moderate_signals("add index.html to the folder", cfg) == []
