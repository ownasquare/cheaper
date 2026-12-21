"""THE PARITY GATE: the complexity rubric vs `router.decide()`.

WHY THIS FILE EXISTS. `cli/assets/plugin/skills/adaptive-model-router/references/
complexity-rubric.md` is the policy a *model* is told to apply; `app/router.py` is the
regex cascade that decides the same question for API traffic. They are one product and
they had drifted for a long time, because nothing compared them (the rubric's own
section "Where this rubric and the shipped gateway DISAGREE", item 6). This file is that
comparison. Every worked example the rubric states, with the tier the rubric assigns it,
is run through the shipped router. If `decide()` drifts from the rubric again, a test here
goes red.

THE RUBRIC SAYS "16 WORKED EXAMPLES" BUT ENUMERATES 19. Counted from the file: 10 in the
three tier sections (4 Tier 1, 3 Tier 2, 3 Tier 3), 3 in the section-2 table (volume, a
code fence, a long system prompt) and 6 in the section-3 table (everyday English that
used to fire an opus pattern). All 19 are here -- dropping three to hit the number the
prose quotes would have meant choosing which ones to stop checking.

THE ONE PRINCIPLE UNDER ALL OF THEM: volume is not difficulty, COUPLING is. Decoupled
volume (reformat each line) stays Tier 1 however long it is; jointly constrained volume
is Tier 3. The cascade can see the first half (it ignores length and fences) and
CANNOT see the second half -- it has no notion of coupling, and the module docstring of
router.py measures it at AUC ~0.5 as a difficulty predictor. That is recorded below as a
strict xfail instead of being quietly left out.

KNOWN DISAGREEMENTS (NOW ONE) ARE `xfail(strict=True)`, NOT SKIPPED AND NOT WEAKENED. A case the
shipped cascade cannot yet answer the way the rubric does is marked with the reason it
cannot. Strict means the moment someone makes the router agree, that case XPASSes, the
run fails, and the marker has to be deleted -- so the list of known gaps can only shrink
on purpose and can never silently grow. "Fixing" a red case by editing the expected tier
to match the router is the failure this file exists to prevent: the rubric is the
policy, the router is the thing under test.

HOW A TIER IS READ. `decide()` is driven with a caller on the OPUS tier so the
requested-model ceiling can never cap a verdict: what comes back is the router's own
choice. `hard` (the auto-escalate flag that arms the quality floor) is read from
`_content_tier`, because `Decision` does not carry it.
"""

import itertools
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import pricing  # noqa: E402
import router as R  # noqa: E402
from router import RouterConfig, decide  # noqa: E402


def _body(text, model, system=None):
    b = {"model": model, "messages": [{"role": "user", "content": text}]}
    if system is not None:
        b["system"] = system
    return b


def _opus_caller(cfg):
    return cfg.models["opus"]


# A 6,250-char request that is pure decoupled volume: one independent operation per line.
_DECOUPLED_VOLUME = ("Reformat this list, one per line.\n"
                     + "\n".join(f"item {i}: apples and pears" for i in range(250)))
assert len(_DECOUPLED_VOLUME) >= 4000  # the rubric's point only holds if it is LONG

# case id -> why the shipped cascade cannot yet answer it the way the rubric does.
# One case is left, and it is left for good: the cascade routes on vocabulary, not structure.
# (Three more -- summarize with action items, "deadlocks", the sharding and consistency-model
# design request -- were closed by the patterns in fingerprints_claude.py; strict xfail forced
# their markers out the moment the router agreed.)
_GAPS = {
    "coupled-volume": (
        "rubric: jointly constrained volume is Tier 3 ('an omission anywhere corrupts "
        "the whole'). The cascade has no notion of coupling -- it routes on vocabulary, "
        "not structure (AUC ~0.5 as a difficulty predictor, see router.py's docstring)."),
}


# (id, text, system, rubric_tier, rubric_hard)
# `rubric_hard` is True exactly when the rubric calls the request an auto-escalate
# category (Tier 3 correctness-critical) AND the cascade is expected to flag it.
_CASES = [
    # ---- Tier 1 -- Haiku (rubric, "Tier 1" worked examples) --------------------
    pytest.param("t1-capital", "What's the capital of Australia?", None, "haiku", False),
    pytest.param("t1-formal", "Rewrite this sentence to sound more formal: the thing broke.",
                 None, "haiku", False),
    pytest.param("t1-fibonacci",
                 "Write a Python function that returns the nth Fibonacci number.",
                 None, "haiku", False),
    pytest.param("t1-bullets", "Turn these bullet points into a short paragraph.",
                 None, "haiku", False),
    # ---- Tier 2 -- Sonnet -------------------------------------------------------
    pytest.param("t2-pagination",
                 "Add pagination to this REST endpoint and update the tests.",
                 None, "sonnet", False),
    pytest.param("t2-summarize",
                 "Summarize these 6 meeting notes into themes with action items.",
                 None, "sonnet", False),
    pytest.param("t2-sql-slow",
                 "Walk through why this SQL query is slow and suggest indexes.",
                 None, "sonnet", False),
    # ---- Tier 3 -- Opus ---------------------------------------------------------
    pytest.param("t3-deadlock",
                 "Our service deadlocks under load maybe once a day -- here are the logs "
                 "and the thread code. Find it.",
                 None, "opus", True),
    pytest.param("t3-sharding",
                 "Design the sharding and consistency model for this multi-region "
                 "datastore.",
                 None, "opus", True),
    pytest.param("t3-contract-clause",
                 "Is this contract clause enforceable and what are the risks?",
                 None, "opus", True),
    # ---- Section 2 -- volume and formatting are not difficulty -----------------
    pytest.param("s2-decoupled-volume", _DECOUPLED_VOLUME, None, "haiku", False),
    pytest.param("s2-typo-in-a-fence", "Fix this typo:\n```\nprint('helo')\n```",
                 None, "haiku", False),
    pytest.param("s2-hi-behind-a-long-system-prompt", "hi", "You are a careful agent. " * 200,
                 "haiku", False),
    # ---- Section 3 -- everyday English that used to fire an opus pattern -------
    pytest.param("s3-api-contract", "Update the API contract doc for the new field.",
                 None, "haiku", False),
    pytest.param("s3-architecture", "Explain the architecture of this file in two sentences.",
                 None, "haiku", False),
    pytest.param("s3-cryptocurrency", "What does this cryptocurrency ticker symbol stand for?",
                 None, "haiku", False),
    pytest.param("s3-sanitizer-flag", "Add a sanitizer flag to the build script.",
                 None, "haiku", False),
    pytest.param("s3-lock-file", "Where is the lock file for this package manager?",
                 None, "haiku", False),
    pytest.param("s3-diagnose-flaky", "Diagnose why this unit test is flaky.",
                 None, "haiku", False),
    # ---- The coupling half of the principle -------------------------------------
    pytest.param("coupled-volume",
                 "Here are nine chapters of a contract suite. Reconcile every defined term, "
                 "date and obligation across all of them and list each place two chapters "
                 "contradict each other. " + ("Clause text that depends on other clauses. " * 120),
                 None, "opus", True),
]


@pytest.mark.parametrize("case_id,text,system,rubric_tier,rubric_hard", _CASES)
def test_decide_returns_the_tier_the_rubric_assigns(request, case_id, text, system,
                                                    rubric_tier, rubric_hard):
    if case_id in _GAPS:
        request.applymarker(pytest.mark.xfail(strict=True, reason=_GAPS[case_id]))
    cfg = RouterConfig()
    d = decide(_body(text, _opus_caller(cfg), system), cfg)
    assert d.tier == rubric_tier, (
        f"[{case_id}] rubric says {rubric_tier}, decide() chose {d.tier}: {d.reason}")
    assert d.model == cfg.models[rubric_tier]


@pytest.mark.parametrize("case_id,text,system,rubric_tier,rubric_hard", _CASES)
def test_the_hard_flag_is_set_on_exactly_the_auto_escalate_cases(request, case_id, text,
                                                                 system, rubric_tier,
                                                                 rubric_hard):
    # Only a gap whose rubric verdict is HARD can fail this test; a gap that is a Tier 2
    # miss has a correct (False) flag, and a strict xfail on it would XPASS.
    if case_id in _GAPS and rubric_hard:
        request.applymarker(pytest.mark.xfail(strict=True, reason=_GAPS[case_id]))
    cfg = RouterConfig()
    tier, reason, hard = R._content_tier(R.routable_text(_body(text, "m", system)), cfg)
    assert hard is rubric_hard, f"[{case_id}] hard={hard} ({reason})"
    # `hard` and "opus" travel together for a content verdict: the flag arms the floor.
    assert (tier == "opus") is hard, f"[{case_id}] tier={tier} hard={hard}"


def test_the_parity_corpus_is_not_empty_and_covers_every_tier():
    """Non-empty companion for every parametrized assertion above: a mis-edited list
    would make them all pass over nothing."""
    ids = [p.values[0] for p in _CASES]
    tiers = {p.values[3] for p in _CASES}
    assert len(ids) == 20 and len(set(ids)) == 20, ids
    assert tiers == {"haiku", "sonnet", "opus"}


# ===========================================================================
# FIX 1 -- the hard classification is a FLOOR, and a floor is a veto, not a spend
# ===========================================================================

_HARD_TEXTS = ("Our service has a race condition, find it.",
               "prove that this loop terminates")


def test_the_hard_floor_is_never_pushed_below_the_requested_tier_and_never_spends_above_it():
    """Over every catalog id x min_tier x hard text x allow_upgrade (and two ids the
    catalog has never heard of): a hard request is either passed through untouched or
    served at the requested tier -- the requested-model ceiling and the dollar ceiling
    can never cut it lower, and with upgrades off it is never served higher either."""
    ids = sorted({m["id"] for m in pricing.CATALOG if m.get("id")}) + [
        "claude-tiny-9", "totally-unknown-model"]
    checked = 0
    for text, min_tier, upgrade, model_id in itertools.product(
            _HARD_TEXTS, R.TIERS, (False, True), ids):
        cfg = RouterConfig(min_tier=min_tier, allow_upgrade_above_requested=upgrade)
        b = _body(text, model_id)
        assert R._content_tier(text, cfg)[2] is True        # the input really is hard
        d = decide(b, cfg)
        checked += 1
        if d.tier is None:
            assert d.model == model_id, "a passthrough must keep the caller's own model"
            continue
        req = R.requested_tier(b, cfg)
        if req is not None:
            assert R._rank(d.tier) >= R._rank(req), (
                f"floor breached: {model_id} asked, {d.tier} served ({d.reason})")
            if not upgrade and R._rank(min_tier) <= R._rank(req):
                assert R._rank(d.tier) <= R._rank(req), (
                    f"spent above the ask: {model_id} -> {d.tier} ({d.reason})")
    assert checked >= 500, checked


def test_a_cheap_caller_with_hard_content_is_not_upgraded_unless_they_opt_in():
    cfg_off = RouterConfig()
    cfg_on = RouterConfig(allow_upgrade_above_requested=True)
    text = _HARD_TEXTS[0]
    haiku = cfg_off.models["haiku"]
    d_off = decide(_body(text, haiku), cfg_off)
    assert d_off.tier in (None, "haiku"), d_off              # veto, not a spend
    d_on = decide(_body(text, haiku), cfg_on)
    assert d_on.tier == "opus", d_on                          # explicit, informed opt-in


# ===========================================================================
# FIX 2 -- the length rule measures the USER turn only
# ===========================================================================

def test_the_length_rule_measures_the_user_turn_only():
    cfg = RouterConfig()
    huge_system = "You are a careful agent. " * 400            # ~10,000 chars
    assert len(huge_system) >= 2 * cfg.long_request_chars
    msgs = [
        {"role": "user", "content": "earlier turn " * 400},    # long, but not the current turn
        {"role": "assistant", "content": "long assistant prose " * 400},
        # ONE lexical signal in the user turn. The long-request rule is a second signal,
        # so ONLY a router that measured the whole conversation would reach the 2-signal
        # sonnet band here -- one long signal on its own never moves the tier.
        {"role": "user", "content": "please refactor this"},
    ]
    b = {"model": _opus_caller(cfg), "system": huge_system, "messages": msgs}
    # POSITIVE CONTROL: the whole-conversation accessor WOULD cross the threshold, so this
    # test fails if anyone routes on it.
    assert len(R.extract_text(b)) >= cfg.long_request_chars
    assert R.routable_text(b) == "please refactor this"
    assert not any("long/dense" in s for s in R._moderate_signals(R.routable_text(b), cfg))
    d = decide(b, cfg)
    assert d.tier == "haiku", f"the length rule saw more than the user turn: {d.reason}"
    # And the rule itself still works on what the user typed (otherwise the above would
    # pass because the length rule had been deleted).
    long_user = {"model": _opus_caller(cfg), "messages": [
        {"role": "user", "content": "x " * cfg.long_request_chars}]}
    assert any("long/dense" in s
               for s in R._moderate_signals(R.routable_text(long_user), cfg))


# ===========================================================================
# FIX 3 -- there is no bare code-fence signal
# ===========================================================================

def test_a_code_fence_is_not_a_moderate_signal():
    cfg = RouterConfig()
    assert R._moderate_signals("```\nprint('hi')\n```", cfg) == []
    assert not hasattr(R, "_CODE_FENCE"), "the fence rule's constant came back"
    # A fence beside ONE real signal is still one signal -> haiku (it used to be two).
    assert R._content_tier("refactor this\n```\ncode\n```", cfg)[0] == "haiku"
    # POSITIVE CONTROL: two real signals still reach sonnet, fenced or not.
    assert R._content_tier("refactor this endpoint\n```\ncode\n```", cfg)[0] == "sonnet"


# ===========================================================================
# FIX 4 -- tightened domain words
# ===========================================================================

def _weak(text):
    """(group, pattern) for every weak-domain regex that matches `text`."""
    return [(g, r.pattern) for g, rs in R._WEAK_RES.items() for r in rs if r.search(text)]


def test_bare_sanitiz_is_weak_and_only_the_verb_with_an_object_is_strong():
    """origin/dev kept ONE strong form on purpose (fingerprints_claude.py): the VERB with a
    security OBJECT ("sanitize this input", "sanitize the query"), which is a security
    request whether or not a risk word appears. The bare stem is weak, and the noun
    ("sanitizer", an ASan build flag) never matches the verb form."""
    strong_with_stem = [p for p in R._STRONG_PATTERNS if "sanitiz" in p]
    assert len(strong_with_stem) == 1 and "(?:e|es|ed|ing)" in strong_with_stem[0], strong_with_stem
    assert any(g == "security" and p == r"\bsanitiz" for g, p in _weak("sanitize")), \
        "the bare stem must still be a WEAK security word"
    cfg = RouterConfig()
    # The rubric's own example: build tooling, not a security request.
    assert R._content_tier("Add a sanitizer flag to the build script.", cfg)[2] is False
    assert R._content_tier("build with the address sanitizer enabled", cfg)[2] is False
    # The verb with a security object, and the weak stem beside a risk cue, still escalate.
    assert R._content_tier("sanitize this input before it reaches the query", cfg)[2] is True
    assert R._content_tier("the sanitizer must prevent injection", cfg)[2] is True


@pytest.mark.parametrize("text", [
    "the contractor arrives at noon", "contractors", "what time is it on the clock",
    "block the request", "unlock the door", "my locker combination", "blocking calls",
    "cryptocurrency", "cryptos", "a cryptographer", "diagnose the flaky test",
    "a diagnostic printout", "diagnosing the leak",
])
def test_the_tightened_words_cannot_fire_inside_longer_words(text):
    hits = [(g, p) for g, p in _weak(text) if any(
        stem in p for stem in ("contract", "lock", "crypto", "diagnos"))]
    assert hits == [], f"{text!r} still matches {hits}"


@pytest.mark.parametrize("text,stem", [
    ("a contract", "contract"), ("the lock", "lock"), ("locking", "lock"),
    ("crypto", "crypto"), ("cryptography", "crypto"), ("cryptographic", "crypto"),
    ("cryptographically secure", "crypto"),
    ("the diagnosis", "diagnos"), ("two diagnoses", "diagnos"), ("was diagnosed", "diagnos"),
])
def test_the_tightened_words_still_fire_on_their_own_meaning(text, stem):
    """POSITIVE CONTROL for the test above: without it, deleting the patterns would pass."""
    assert any(stem in p for _g, p in _weak(text)), text


# ===========================================================================
# FIX 5 -- query-plan / performance vocabulary is a sonnet signal
# ===========================================================================

_NEW_SONNET = [
    "explain the query plan", "explain the execution plan", "explain the access plan",
    "index usage", "index scan", "index seek", "index scans",
    "cache hit rate", "cache miss", "cache misses", "cache invalidation",
    "N+1", "n plus one", "latency", "throughput", "benchmark", "benchmarks",
]


@pytest.mark.parametrize("text", _NEW_SONNET)
def test_each_new_pattern_is_one_moderate_signal(text):
    cfg = RouterConfig()
    sigs = R._moderate_signals(text, cfg)
    assert len(sigs) == 1, (text, sigs)
    assert R._content_tier(text, cfg)[0] == "haiku"           # one signal is not the band


def test_two_new_signals_reach_sonnet_and_do_not_flag_hard():
    cfg = RouterConfig()
    tier, reason, hard = R._content_tier(
        "explain the query plan, then compare cache misses against the latency", cfg)
    assert (tier, hard) == ("sonnet", False), reason


@pytest.mark.parametrize("text", [
    "explain the meeting plan", "the index of the book", "a cache of weapons",
    "n plus two", "n+2", "latencyx", "benchmarkable",
])
def test_the_new_patterns_do_not_fire_on_look_alikes(text):
    assert R._moderate_signals(text, RouterConfig()) == [], text


# ===========================================================================
# The three patterns that closed the remaining rubric cases
# ===========================================================================

@pytest.mark.parametrize("text,hard", [
    ("our service deadlocks under load", True),
    ("the lock deadlocked and then recovered", True),
    ("we keep deadlocking in prod", True),
    ("a deadlock", True),                       # the original spelling is untouched
    ("design the sharding and consistency model", True),
    ("a deadline is coming", False),
    ("a consistency check", False),
    ("the model is consistent", False),
])
def test_deadlock_inflections_and_consistency_model_are_strong(text, hard):
    assert R._content_tier(text, RouterConfig())[2] is hard, text


@pytest.mark.parametrize("text", ["action item", "action items"])
def test_action_items_is_one_moderate_signal(text):
    cfg = RouterConfig()
    assert len(R._moderate_signals(text, cfg)) == 1, text
    assert R._content_tier(text, cfg)[0] == "haiku"        # one signal is not the band


@pytest.mark.parametrize("text", ["an action figure", "take action now", "action"])
def test_action_items_does_not_fire_on_look_alikes(text):
    assert R._moderate_signals(text, RouterConfig()) == [], text

