"""Pure text shortening for the `nonllm_compress` layer. No I/O, no clock, no state, no model.

THE ONE PROPERTY THAT MATTERS: the same text always gives the same bytes. A tool result is
re-sent by the client on every later turn, and the provider matches a byte-identical prefix
(and, on a thinking-checked model, checks the prefix itself). A shortening that depended on
the turn, the time, the load or what came next would change an earlier message every request.
`compress_text` is a function of its argument and the constants below, nothing else, and
`VERSION` is in the marker, so a change to the algorithm cannot be mistaken for the old one.

TECHNIQUE (the spec's "traditional" list, minus gzip, which a model cannot read):
  * lines: keep the first HEAD_LINES, the last TAIL_LINES, and up to MAX_SIGNAL_LINES lines
    from the middle that look like errors (extractive selection; errors before warnings, and
    when there are more errors than slots, the first and the last of them), in their original
    order, with a marker that says how much was left out and how many signal lines were kept;
  * few, long lines (minified JSON, one-line logs): keep the two ends by characters;
  * a single line over LINE_CAP is cut with a count of what was cut.
No structured-field extraction: it needs a schema per tool, and the layer has none.

Sizes are CHARACTERS over CHARS_PER_TOKEN. Four under-counts code and logs (three or fewer
characters per token), so for those a token figure errs LOW; it can err HIGH for output that is
mostly whitespace, dashes or table rules, which tokenize at more than four characters per token.
It is an estimate and is labelled as one wherever it is recorded.
"""

from __future__ import annotations

import re
from typing import Optional

VERSION = 1
CHARS_PER_TOKEN = 4
MIN_CHARS = 4000            # the spec's 1k-token floor, at four characters per token
HEAD_LINES = 40
TAIL_LINES = 40
MAX_SIGNAL_LINES = 40
LINE_CAP = 400
CHAR_HEAD = 2400
CHAR_TAIL = 1200
MIN_SAVING = 0.25           # keep the shortened text only if it is at least this much shorter

_STRONG = re.compile(
    r"\b(?:error|exception|traceback|fatal|panic|failed|failure|assert(?:ion)?)\b"
    r"|(?-i:[A-Za-z](?:Error|Exception)\b)|\bERR!"
    r"|^[ \t]*File \".+\", line \d+|^[ \t]*at .+:\d+|:\d+:\d+:[ \t]", re.I)
_WEAK = re.compile(r"\bwarn(?:ing)?\b", re.I)
_ADVICE = ("If running the same call again is safe, re-run it for the full output; "
           "otherwise run a narrower read-only command.")


def est_tokens(chars: int) -> int:
    """Estimate from a character count. An estimate, never a measurement."""
    return max(0, int(chars)) // CHARS_PER_TOKEN


def _clip(line: str) -> str:
    if len(line) <= LINE_CAP:
        return line
    return f"{line[:LINE_CAP]}...[+{len(line) - LINE_CAP} chars]"


def _signal(middle: list) -> tuple:
    """(kept lines in original order, how many signal lines the middle holds)."""
    strong = [(i, ln) for i, ln in enumerate(middle) if _STRONG.search(ln)]
    if len(strong) > MAX_SIGNAL_LINES:
        half = MAX_SIGNAL_LINES // 2
        kept = strong[:half] + strong[-(MAX_SIGNAL_LINES - half):]
        return [ln for _, ln in kept], len(strong)
    weak = [(i, ln) for i, ln in enumerate(middle) if not _STRONG.search(ln) and _WEAK.search(ln)]
    kept = sorted(strong + weak[:MAX_SIGNAL_LINES - len(strong)])
    return [ln for _, ln in kept], len(strong) + len(weak)


def compress_text(text: str) -> Optional[str]:
    """The shortened text, or None when the text is under MIN_CHARS or cannot be made
    MIN_SAVING shorter. Pure and deterministic."""
    if not isinstance(text, str) or len(text) < MIN_CHARS:
        return None
    lines = text.split("\n")
    n = len(lines)
    if n > HEAD_LINES + TAIL_LINES + 8:
        middle = lines[HEAD_LINES:n - TAIL_LINES]
        sig, total_sig = _signal(middle)
        marker = (f"[cheaper nonllm_compress v{VERSION}: {len(middle) - len(sig)} of {n} lines omitted; "
                  f"kept the first {HEAD_LINES}, the last {TAIL_LINES} and {len(sig)} of {total_sig} "
                  f"error-looking lines. {_ADVICE}]")
        kept = lines[:HEAD_LINES] + [marker] + sig + lines[n - TAIL_LINES:]
        out = "\n".join(_clip(ln) for ln in kept)
    else:
        omitted = len(text) - CHAR_HEAD - CHAR_TAIL
        if omitted <= 0:
            return None
        out = (text[:CHAR_HEAD]
               + f"\n[cheaper nonllm_compress v{VERSION}: {omitted} of {len(text)} characters omitted "
                 f"from the middle. {_ADVICE}]\n"
               + text[-CHAR_TAIL:])
    return out if len(out) <= len(text) * (1.0 - MIN_SAVING) else None
