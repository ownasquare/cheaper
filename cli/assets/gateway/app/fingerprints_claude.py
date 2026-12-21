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
    # Inflected forms of deadlock, beside the original rather than widening it: `\bdeadlock\b`
    # cannot match "deadlocks" or "deadlocked", and the rubric's own Tier-3 example is "Our
    # service deadlocks under load" (references/complexity-rubric.md).
    r"\bdeadlock(?:s|ed|ing)\b",
    r"\baba problem\b", r"\block[- ]free\b", r"\bmemory[- ]order",
    # security
    r"\bsql injection\b", r"\bxss\b", r"\bcsrf\b", r"\bvulnerab", r"\bexploit\b",
    # `\bsanitiz` USED TO BE HERE and is now a WEAK security word (see WEAK_GROUPS): "add a
    # sanitizer flag to the build script" is build tooling, and a stem that matches
    # sanitize / sanitizer / sanitization is not "unambiguous". The security meaning
    # survives -- "sanitize" beside a risk cue ("... to prevent injection") or a second
    # independent domain still escalates (rubric, section 3).
    # The VERB with a security OBJECT stays unambiguous, and is the only form kept strong:
    # "sanitize this input before it reaches the query" is a security request whether or
    # not a risk word appears, while the noun "sanitizer" (ASan/UBSan builds) never matches
    # `sanitiz(?:e|es|ed|ing)`. test_router.py pins the first, the rubric corpus the second.
    r"\bsanitiz(?:e|es|ed|ing)\b[^.?!\n]{0,30}\b(?:inputs?|user|untrusted|quer(?:y|ies)|html|sql|data)\b",
    # verification
    r"\bprove that\b", r"\bprovably\b", r"\bformal(?:ly)? (?:correct|verif)",
    # irreversible / high-stakes
    r"\bproduction outage\b", r"\birreversible\b", r"\bdistributed system",
    r"\bdosage\b",
    # A multiword distributed-systems term, which is the STRONG bar (nobody writes it in
    # passing). Rubric Tier 3: "Design the sharding and consistency model for this multi-region
    # datastore" -- `sharding` alone is one weak domain with no risk cue.
    r"\bconsistency model\b",
]

WEAK_GROUPS = {
    "concurrency": [r"\bconcurren(?:t|cy)\b", r"\bthread(?:s|ing|-safe)?\b",
                    r"\block(?:s|ing)?\b", r"\batomic(?:s|ity)?\b"],
    # `crypto` had no trailing boundary and matched the PREFIX of "cryptocurrency" / "cryptos";
    # the tail is now closed (crypto, cryptography, cryptographic, cryptographically).
    "security": [r"\bsecurity\b", r"\bcrypto(?:graphy|graphic|graphically)?\b",
                 r"\bauth(?:entication|orization)\b", r"\bsanitiz"],
    "verification": [r"\bproof\b", r"\binvariant\b"],
    "legal": [r"\blegal(?:ly)?\b", r"\bcontract\b", r"\bliab(?:le|ility)\b", r"\bregulat"],
    "money": [r"\bfinanc(?:e|ial)\b", r"\btax(?:es|ation)?\b"],
    # `diagnos` was a bare stem that is also the engineering verb ("diagnose why this unit
    # test is flaky") and "diagnostic"; only the clinical forms remain, with a boundary.
    "medical": [r"\bmedical\b", r"\bdiagnos(?:is|es|ed)\b"],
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
    r"\baction items?\b",
    r"\bsummar(?:ize|y)\b", r"\banalyz", r"\bdebug\b", r"\bwrite tests?\b",
    r"\bunit test", r"\bintegrat(?:e|ion)\b", r"\balgorithm\b", r"\boptimi[sz]e\b",
    # Query-plan / performance analysis (rubric section 1: "the one genuine cascade
    # miss"). MODERATE signals like every entry here: one alone still routes haiku, and it
    # takes `min_moderate_signals` (2) to reach sonnet -- so the rubric's own example
    # ("why this SQL query is slow and suggest indexes") needs BOTH its halves to match,
    # which is why the first two entries are shaped around that sentence's two ideas.
    r"\b(?:query|execution|access) plan\b|\bexplain analyze\b|\bslow (?:sql |database |db )?quer(?:y|ies)\b|\bquer(?:y|ies)\b[^.?!\n]{0,40}\bslow(?:er|ly)?\b",
    r"\b(?:suggest|recommend|add|create|missing|need)\w*\s+(?:\w+\s+){0,2}ind(?:ex|exes|ices)\b(?!\.\w)|\bind(?:ex|exes|ices) (?:usage|scan|seek)s?\b",
    r"\bn\s?\+\s?1\b|\bn plus one\b",
    r"\bcache (?:invalidation|stampede|misses|miss|hit rate)\b|\binvalidat\w* (?:the |a |our )?cach(?:e|es)\b",
    r"\b(?:latency|throughput|benchmark(?:s|ing|ed)?)\b",
]

# Multi-step / dense signals that nudge from haiku up to sonnet.
MULTISTEP_PATTERNS = [
    r"\bstep \d\b", r"\bfirst,.*then\b", r"\band then\b", r"\bafterwards?\b",
]
