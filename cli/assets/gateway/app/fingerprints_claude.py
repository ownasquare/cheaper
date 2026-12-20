"""Claude (Anthropic) fingerprints: the vocabulary the routing cascade matches on.

MOVED VERBATIM out of router.py (nothing here was edited by the move), so that a second
vendor can carry its own vocabulary beside it (`fingerprints_codex.py`) without router.py
growing a second copy of the same block comments. router.py re-exports every name below
under its old private spelling (`_STRONG_PATTERNS`, `_WEAK_GROUPS`, ...) because
`cli/scripts/check-policy-parity.js` introspects those names off the imported `router`
module, and the pattern tests do too.

Pure data: no imports of anything but the standard library, no network, no behaviour.
The machinery that USES these lists (co-occurrence window, thresholds, floor) stays in
router.py and is vendor-agnostic.
"""

from __future__ import annotations

VENDOR = "anthropic"

# --- Category signals -------------------------------------------------------
# Word-boundary regexes so "auth" doesn't fire on "author", etc.
#
# FIRST-MATCH-WINS IS GONE, and tightening the patterns is NOT the fix. Measured on the
# author's real traffic: dropping the four most-suspected patterns
# (contract/lock/financial/architecture) recovered 1.28% of spend, because
# `_content_tier` returned on the FIRST match and escalated traffic matched several
# patterns at once -- the false positives were mutually REDUNDANT, which made every
# individual pattern look free to keep and the whole set impossible to tune. Reaching
# 31.6% needed 17 of 39 patterns deleted.
#
# So the patterns are split by how much weight one match can carry:
#
#   STRONG -- multiword or unambiguous technical terms. One match is enough. These are
#   the terms whose incidental rate is near zero: nobody writes "SQL injection" or "ABA
#   problem" in passing.
#
#   WEAK -- bare domain words with measured incidental rates of 80-96% (proof 96.0%,
#   thread 89.4%, diagnos 86.8%, security 80.2%). One match means almost nothing. They
#   escalate only with corroboration: either K independent DOMAINS fire, or the word
#   appears within `cooccurrence_window` characters of a risk cue (the "domain noun +
#   risk verb" shape). A bare word on its own no longer escalates anything.
#
# Grouping is by domain so that "thread" + "lock" (both concurrency) counts ONCE, not
# twice -- corroboration has to be independent to mean anything.
STRONG_PATTERNS = [
    # concurrency
    r"\brace condition\b", r"\bdeadlock\b", r"\bmutex\b", r"\bsemaphore\b",
    r"\baba problem\b", r"\block[- ]free\b", r"\bmemory[- ]order",
    # security
    r"\bsql injection\b", r"\bxss\b", r"\bcsrf\b", r"\bvulnerab", r"\bexploit\b",
    r"\bsanitiz",
    # verification
    r"\bprove that\b", r"\bprovably\b", r"\bformal(?:ly)? (?:correct|verif)",
    # irreversible / high-stakes
    r"\bproduction outage\b", r"\birreversible\b", r"\bdistributed system",
    r"\bdosage\b",
]

WEAK_GROUPS = {
    "concurrency": [r"\bconcurren(?:t|cy)\b", r"\bthread(?:s|ing|-safe)?\b",
                    r"\block(?:s|ing)?\b", r"\batomic(?:s|ity)?\b"],
    "security": [r"\bsecurity\b", r"\bcrypto(?:graph)?",
                 r"\bauth(?:entication|orization)\b"],
    "verification": [r"\bproof\b", r"\binvariant\b"],
    "legal": [r"\blegal(?:ly)?\b", r"\bcontract\b", r"\bliab(?:le|ility)\b", r"\bregulat"],
    "money": [r"\bfinanc(?:e|ial)\b", r"\btax(?:es|ation)?\b"],
    "medical": [r"\bmedical\b", r"\bdiagnos"],
    "architecture": [r"\barchitect(?:ure|ing)?\b", r"\bconsensus\b", r"\bsharding\b"],
}

# The "risk verb" half of the co-occurrence rule: what someone is DOING to the domain
# noun that makes being wrong expensive.
RISK_CUE_PATTERN = (
    r"\b(?:audit|review|safe|unsafe|secure|insecure|correct|incorrect|verify|"
    r"guarantee|ensure|prevent|harden|threat|attack|breach|corrupt|leak|bypass|"
    r"race|fail|break|bug|risk|violat|compliance|exploit|inject|escalat|privileg)\w*"
)

SONNET_PATTERNS = [
    r"\brefactor\b", r"\bimplement\b", r"\bpaginat", r"\bendpoint\b", r"\bmigrat",
    r"\bsummar(?:ize|y)\b", r"\banalyz", r"\bdebug\b", r"\bwrite tests?\b",
    r"\bunit test", r"\bintegrat(?:e|ion)\b", r"\balgorithm\b", r"\boptimi[sz]e\b",
]

# Multi-step / dense signals that nudge from haiku up to sonnet.
MULTISTEP_PATTERNS = [
    r"\bstep \d\b", r"\bfirst,.*then\b", r"\band then\b", r"\bafterwards?\b",
]
