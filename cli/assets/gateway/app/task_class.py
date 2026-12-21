"""Task-class report for the six "more" token-saving layers.

The gateway has no task-class vocabulary of its own. `fingerprints_gemini.TASK_CLASSES`
(triage / implement / repo_iteration / plan / hard / orchestrate) is a routing taxonomy
for one vendor; the `decisions` table stores tier, model and reason, never a class. The
layers in this series need a different, coarser cut, so this module defines it WITHOUT
touching `router.py` or any `fingerprints_*` file (board hard rule 1).

    summarize  explain  review          safe to shorten or cascade
    code_fix   code_gen                 CORRECTNESS-CRITICAL: layers leave these alone
    default                             nothing matched; layers leave it alone

EVERY RESULT IS A REPORT, NEVER A VERDICT. It is a keyword heuristic over the last user
turn. It is built to fail toward the critical classes: the precedence below puts
code_fix and code_gen first, and pasted code or a stack trace in a "summarize this"
request will usually win a code class. A misclassification therefore costs a missed
saving, not a damaged answer. Tool results are never read: a tool-result echo is not
the user's words.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from layer_kit import last_user_text

SUMMARIZE = "summarize"
EXPLAIN = "explain"
REVIEW = "review"
CODE_FIX = "code_fix"
CODE_GEN = "code_gen"
DEFAULT = "default"

CLASSES = (SUMMARIZE, EXPLAIN, REVIEW, CODE_FIX, CODE_GEN)
CRITICAL = frozenset({CODE_FIX, CODE_GEN})

# Order IS the precedence: critical classes first.
_PATTERNS = (
    (CODE_FIX, re.compile(
        r"\b(fix(?:es|ed|ing)?|debug(?:ging)?|bugs?|broken|crash(?:es|ed|ing)?|"
        r"stack ?trace|traceback|exception|segfault|regress(?:ion|ed)|fail(?:s|ed|ing|ure)?|"
        r"doesn'?t work|not working|error)\b", re.I)),
    (CODE_GEN, re.compile(
        r"\b(write|implement|create|generate|scaffold|build|refactor|rewrite|port|add)\b"
        r"[^.\n]{0,60}\b(function|class|method|component|endpoint|script|module|tests?|code|"
        r"api|schema|query|migration|cli|hook)\b", re.I)),
    (REVIEW, re.compile(
        r"\b(review|audit|critique|look over|feedback on|assess)\b", re.I)),
    (SUMMARIZE, re.compile(
        r"\b(summari[sz]e|summary|tl;?dr|recap|condense|key points|abstract|digest)\b", re.I)),
    (EXPLAIN, re.compile(
        r"\b(explain|what (?:is|are|does)|how (?:does|do|is)|why (?:does|do|is)|describe|"
        r"walk me through|meaning of|difference between)\b", re.I)),
)

# Bound the work: the instruction is almost always at one end of the turn.
_HEAD = 4000
_TAIL = 2000


@dataclass(frozen=True)
class TaskClass:
    name: str
    atomic: bool                      # True when the work cannot be split sensibly
    confidence: float                 # 0.0 for default, 0.9 one class matched, 0.6 several
    signals: dict = field(default_factory=dict)   # class -> number of pattern hits


def classify_text(text: str) -> TaskClass:
    if not text:
        return TaskClass(DEFAULT, False, 0.0, {})
    if len(text) > _HEAD + _TAIL:
        text = text[:_HEAD] + "\n" + text[-_TAIL:]
    hits = {}
    for name, rgx in _PATTERNS:
        n = len(rgx.findall(text))
        if n:
            hits[name] = n
    if not hits:
        return TaskClass(DEFAULT, False, 0.0, {})
    chosen = next(name for name, _ in _PATTERNS if name in hits)
    conf = 0.9 if len(hits) == 1 else 0.6
    return TaskClass(chosen, chosen in CRITICAL, conf, hits)


def classify(body: dict) -> TaskClass:
    """Classify an Anthropic Messages body by its last user turn."""
    try:
        return classify_text(last_user_text(body))
    except Exception:
        # A classifier fault must never reach the request path.
        return TaskClass(DEFAULT, False, 0.0, {})
