"""Pure text shortening for the `nonllm_compress` layer. No I/O, no clock, no state, no model.

THE ONE PROPERTY THAT MATTERS: the same text always gives the same bytes. A tool result is
re-sent by the client on every later turn, and the provider matches a byte-identical prefix
(and, on a thinking-checked model, checks the prefix itself). A shortening that depended on
the turn, the time, the load or what came next would change an earlier message every request.
`compress_text` is a function of its argument and the constants below, nothing else, and
`VERSION` is in the marker, so a change to the algorithm cannot be mistaken for the old one.

TECHNIQUE (the spec's "traditional" list, minus gzip, which a model cannot read):
  * lines: keep the first HEAD_LINES, the last TAIL_LINES, and up to MAX_SIGNAL_LINES lines
    from the middle that look like errors (extractive selection), with an explicit marker
    that says how much was left out and how to get it back;
  * few, long lines (minified JSON, one-line logs): keep the two ends by characters;
  * a single line over LINE_CAP is cut with a count of what was cut.
No structured-field extraction: it needs a schema per tool, and the layer has none.

Sizes are CHARACTERS over CHARS_PER_TOKEN. Four under-counts code and logs (they tokenize at
three or fewer), so a token figure built from it errs LOW, which is the safe direction for a
saving and the safe direction for a 1k-token floor (4,000 characters is at least 1,000 tokens).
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

_SIGNAL = re.compile(
    r"\b(?:error|exception|traceback|fatal|panic|failed|failure|assert(?:ion)?|warning)\b"
    r"|^\s*File \".+\", line \d+|^\s*at .+:\d+|:\d+:\d+:\s", re.I)


def est_tokens(chars: int) -> int:
    """Conservative token estimate from a character count. An estimate, never a measurement."""
    return max(0, int(chars)) // CHARS_PER_TOKEN


def _clip(line: str) -> str:
    if len(line) <= LINE_CAP:
        return line
    return f"{line[:LINE_CAP]}...[+{len(line) - LINE_CAP} chars]"


def compress_text(text: str) -> Optional[str]:
    """The shortened text, or None when the text is under MIN_CHARS or cannot be made
    MIN_SAVING shorter. Pure and deterministic."""
    if not isinstance(text, str) or len(text) < MIN_CHARS:
        return None
    lines = text.split("\n")
    n = len(lines)
    if n > HEAD_LINES + TAIL_LINES + 8:
        middle = lines[HEAD_LINES:n - TAIL_LINES]
        sig = [ln for ln in middle if _SIGNAL.search(ln)][:MAX_SIGNAL_LINES]
        omitted = len(middle) - len(sig)
        marker = (f"[cheaper nonllm_compress v{VERSION}: {omitted} of {n} lines omitted; kept the "
                  f"first {HEAD_LINES}, the last {TAIL_LINES} and {len(sig)} error-looking lines. "
                  "Re-run the same call for the full output.]")
        kept = lines[:HEAD_LINES] + [marker] + sig + lines[n - TAIL_LINES:]
        out = "\n".join(_clip(ln) for ln in kept)
    else:
        omitted = len(text) - CHAR_HEAD - CHAR_TAIL
        if omitted <= 0:
            return None
        out = (text[:CHAR_HEAD]
               + f"\n[cheaper nonllm_compress v{VERSION}: {omitted} of {len(text)} characters "
                 "omitted from the middle. Re-run the same call for the full output.]\n"
               + text[-CHAR_TAIL:])
    return out if len(out) <= len(text) * (1.0 - MIN_SAVING) else None
