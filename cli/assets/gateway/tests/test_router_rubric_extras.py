"""EXTRA rubric checks (renamed from test_router_rubric_parity.py, whose name `origin/dev` now owns).

Dev's test_router_rubric_parity.py is the rubric parity gate (all 19 examples). This file keeps only
what PR #2 added beyond it: the decide() source pin, the system-prompt check, the fence checks and
the per-term tightening checks. The original header follows.

Parity gate: the gateway's `decide()` against the complexity rubric it is documented by.

`cli/assets/plugin/skills/adaptive-model-router/references/complexity-rubric.md` is the
policy a model is told to apply; `router.py` is the regex cascade that decides the same
question for API traffic. They drifted because nothing compared them (the rubric's own
closing item 6). This file is that comparison.

THE SIXTEEN EXAMPLES. The rubric says "this file's 16 worked examples" without listing
them as one set. This file reads them as the ten tiered worked examples (4 Tier 1, 3
Tier 2, 3 Tier 3) plus the six ordinary requests in section 3's false-positive table
(each of which the rubric treats as Tier 1). That reading is the author's, not the
rubric's, and is the one assumption to check if the count is ever disputed.

HOW EACH EXAMPLE IS ASSERTED. `decide()` is called with an Opus-requesting caller so the
requested-model ceiling cannot cap the verdict (a Haiku caller would turn every Tier 2/3
answer into haiku and measure the ceiling instead of the cascade). `Decision` carries no
`hard` flag, so the flag is read from `_content_tier`, the same call `decide()` makes.

KNOWN DIVERGENCES ARE STRICT XFAILS, NOT WEAKENED EXPECTATIONS. Three examples do not
agree today (the slow-SQL example was a fourth until `origin/dev`'s own query-plan patterns
landed, at which point its strict xfail correctly failed and was removed). The rubric is not edited to match the code ("Do not fix this by weakening
the rubric"); each is a strict xfail that names the cause, so it is visible in every run
and turns RED the day a change fixes it, which forces the marker to be removed rather
than left to rot.
"""

import inspect
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import router as R  # noqa: E402
from router import RouterConfig, decide  # noqa: E402

CFG = RouterConfig()
OPUS_CALLER = "claude-opus-5"


def body(text, model=OPUS_CALLER, system=None):
    b = {"model": model, "messages": [{"role": "user", "content": text}]}
    if system is not None:
        b["system"] = system
    return b


def _x(reason):
    return pytest.mark.xfail(strict=True, reason=reason)


# (id, text, rubric tier, marks)
RUBRIC = [
    # --- Tier 1 -----------------------------------------------------------------
    ("t1-capital", "What's the capital of Australia?", "haiku", []),
    ("t1-formal", "Rewrite this sentence to sound more formal: the meeting is moved.",
     "haiku", []),
    ("t1-fibonacci", "Write a Python function that returns the nth Fibonacci number.",
     "haiku", []),
    ("t1-bullets", "Turn these bullet points into a short paragraph.", "haiku", []),
    # --- Tier 2 -----------------------------------------------------------------
    ("t2-pagination", "Add pagination to this REST endpoint and update the tests.",
     "sonnet", []),
    ("t2-summarize-notes",
     "Summarize these 6 meeting notes into themes with action items.", "sonnet",
     [_x("one moderate signal (/summar/) against min_moderate_signals=2: the cascade "
         "needs corroboration the rubric does not")]),
    ("t2-slow-sql", "Walk through why this SQL query is slow and suggest indexes.",
     "sonnet", []),
    # --- Tier 3 -----------------------------------------------------------------
    ("t3-deadlock",
     "Our service deadlocks under load maybe once a day — here are the logs and the "
     "thread code. Find it.", "opus",
     [_x("`\\bdeadlock\\b` does not match the plural verb 'deadlocks', and 'thread' is "
         "a single weak domain with no risk cue in range")]),
    ("t3-sharding",
     "Design the sharding and consistency model for this multi-region datastore.",
     "opus",
     [_x("'sharding' is one weak domain with no risk cue; design/trade-off requests "
         "have no pattern at all")]),
    ("t3-contract", "Is this contract clause enforceable and what are the risks?",
     "opus", []),
    # --- Section 3: ordinary English that must NOT escalate ----------------------
    ("fp-contract-doc", "Update the API contract doc for the new field.", "haiku", []),
    ("fp-architecture", "Explain the architecture of this file in two sentences.",
     "haiku", []),
    ("fp-cryptocurrency", "What does this cryptocurrency ticker symbol stand for?",
     "haiku", []),
    ("fp-sanitizer", "Add a sanitizer flag to the build script.", "haiku", []),
    ("fp-lock-file", "Where is the lock file for this package manager?", "haiku", []),
    ("fp-diagnose-test", "Diagnose why this unit test is flaky.", "haiku", []),
]


def test_the_rubric_set_is_sixteen_examples():
    assert len(RUBRIC) == 16


@pytest.mark.parametrize(
    "text,tier",
    [pytest.param(t, tier, id=i, marks=m) for i, t, tier, m in RUBRIC])
def test_decide_agrees_with_the_rubric(text, tier):
    d = decide(body(text), CFG)
    assert d.tier == tier, f"{d.tier!r} != rubric {tier!r}: {d.reason}"
    _t, reason, hard = R._content_tier(text, CFG)
    assert hard == (tier == "opus"), f"hard={hard} for rubric tier {tier}: {reason}"


# --- Fix 2: the routing input is the latest human turn, nothing wider -----------------

def test_decide_reads_only_routable_text():
    # Comments are stripped first: the pinning comment in decide() names `extract_text(`
    # on purpose, and a source pin must read code, not prose.
    code = "\n".join(line for line in inspect.getsource(R.decide).splitlines()
                     if not line.strip().startswith("#"))
    assert "routable_text(body)" in code
    assert "extract_text(" not in code, "decide() must not read the whole conversation"


def test_a_system_prompt_cannot_escalate_or_raise_the_floor():
    sys_prompt = "You must prevent every deadlock and SQL injection. " * 120
    d = decide(body("hi", model="claude-opus-5", system=sys_prompt), CFG)
    assert d.tier == "haiku", d.reason


# --- Fix 3: no code-fence signal ---------------------------------------------------

def test_the_code_fence_is_not_a_signal():
    assert not hasattr(R, "_CODE_FENCE")
    fenced = "Fix this typo:\n```\nteh\n```"
    assert "contains code block" not in " ".join(R._moderate_signals(fenced, CFG))
    # a fenced paste long enough to trip the length signal is ONE signal, so it stays cheap
    long_fenced = "```\n" + "x " * 2600 + "\n```"
    mod = R._moderate_signals(long_fenced, CFG)
    assert len(mod) == 1, mod
    assert R._content_tier(long_fenced, CFG)[0] == "haiku"


# --- Fix 4: tightened security / crypto patterns -----------------------------------

@pytest.mark.parametrize("text", [
    "We need to sanitize this input before it reaches the query",
    "Please sanitize the user data before storing it",
])
def test_sanitize_of_untrusted_input_stays_strong(text):
    assert R._content_tier(text, CFG)[2] is True, text


@pytest.mark.parametrize("text", [
    "Add a sanitizer flag to the build script.",
    "Enable the address sanitizers in CI.",
    "What does this cryptocurrency ticker stand for? Review it.",
    "Ask the contractor to review the invoice.",
    "The clock and the block both fail review.",
])
def test_ordinary_use_of_the_tightened_terms_does_not_escalate(text):
    tier, reason, hard = R._content_tier(text, CFG)
    assert hard is False, reason


@pytest.mark.parametrize("text", [
    "Audit the sanitizer for a bypass.",           # weak noun + risk cue
    "Review the crypto key rotation and make sure nothing leaks.",
    "Review the cryptography used for the session tokens.",
    "Check the sanitizer; the security review found a leak.",   # two domains
])
def test_the_tightened_terms_still_escalate_with_corroboration(text):
    assert R._content_tier(text, CFG)[2] is True, text


def test_contract_lock_and_diagnos_were_already_bounded():
    """Premise check for the request that asked for these boundaries: they already hold."""
    cfg = CFG
    for rgx in R._WEAK_RES["legal"]:
        if rgx.pattern == r"\bcontract\b":
            assert not rgx.search("the contractor signed")
    for rgx in R._WEAK_RES["concurrency"]:
        if rgx.pattern.startswith(r"\block"):
            assert not rgx.search("clock block unlock")
    assert R._WEAK_RES["medical"], "the medical group must not be empty"
    assert cfg is CFG


# --- Fix 5: query-plan / performance vocabulary -------------------------------------

@pytest.mark.parametrize("text", [
    "Explain the query plan for this report.",
    "Explain the execution plan.",
    "check index usage on the orders table",
    "look at the index scan",
    "there is a cache miss on every call",
    "audit cache invalidation",
    "this loop has an N+1 problem",
    "what is the p99 latency",
    "rerun the benchmark",
    "measure throughput",
])
def test_each_new_sonnet_pattern_fires(text):
    assert R._moderate_signals(text, CFG), text


def test_n_plus_one_is_literal_not_a_quantifier():
    assert not R._moderate_signals("the NN1 and N1 codes", CFG)
    assert R._moderate_signals("an N+1 query", CFG)


def test_new_patterns_need_corroboration_like_every_other_moderate_signal():
    assert R._content_tier("what is the latency", CFG)[0] == "haiku"
    assert R._content_tier("explain the query plan and the N+1 latency", CFG)[0] == "sonnet"
