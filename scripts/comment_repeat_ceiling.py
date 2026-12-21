#!/usr/bin/env python3
"""Ceiling for `comment_promote` (array-trunc set, spec 4): how often does one comment repeat
more than twice in a request-sized window of Python, and what would promoting it save?
Read-only, counts only (no comment text printed), stdlib only, `tokenize` for `#` comments.
CRITICAL_MARKERS is the closed marker list: an UPPER-CASE word at the very start of the comment.
Every number is also reported for ANY comment, so no result depends on this list."""
from __future__ import annotations

import argparse
import io
import json
import random
import re
import sys
import tokenize
from collections import Counter
from pathlib import Path

CRITICAL_MARKERS = ("IMPORTANT", "WARNING", "CRITICAL", "DO NOT", "NEVER", "MUST", "INVARIANT",
                    "SECURITY", "SAFETY")
_MARKED = re.compile(r"^(?:%s)\b" % "|".join(CRITICAL_MARKERS))
_SKIP = re.compile(r"^(?:!|-\*-|.*coding[:=])")
CHARS_PER_TOKEN = 3.5     # layer_kit.est_tokens basis (deliberately high); named in every report
POINTER_TOKENS = 4        # the reference left where a copy was removed
NOTE_TOKENS = 8           # framing of a note block that carries a comment once


def tokens(chars: int) -> int:
    return int(max(0, chars) / CHARS_PER_TOKEN) + 1


def is_marked(text: str) -> bool:
    return bool(_MARKED.match(text))


def file_counts(src: str):
    """(Counter of normalised comment text, chars) for one source; None when it will not lex."""
    out: Counter = Counter()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            text = " ".join(tok.string.lstrip("#").split()) if tok.type == tokenize.COMMENT else ""
            if text and not _SKIP.match(text):
                out[text] += 1
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None
    return out, len(src)

def _eligible(counts: Counter, only_marked: bool):
    for text, c in counts.items():
        if c >= 3 and (not only_marked or is_marked(text)):
            yield text, c, tokens(len(text) + 2)       # +2: the leading "# "


def saved_pointer(counts: Counter, only_marked: bool) -> int:
    """Prefix-causal form: copies 1 and 2 stay whole, copy k >= 3 becomes a pointer. Net tokens."""
    return sum((c - 2) * (t - POINTER_TOKENS) for _, c, t in _eligible(counts, only_marked)
               if t > POINTER_TOKENS)


def saved_note(counts: Counter, only_marked: bool) -> int:
    """The spec's form: one note carries the text, every copy becomes a pointer. The copy count is
    a property of the WHOLE request, so this is not prefix-causal: an upper bound, never a plan."""
    nets = ((c - 1) * t - NOTE_TOKENS - c * POINTER_TOKENS for _, c, t in _eligible(counts, only_marked))
    return sum(n for n in nets if n > 0)


def merge(files) -> tuple:
    total: Counter = Counter()
    chars = 0
    for counts, n in files:
        total.update(counts)
        chars += n
    return total, chars

def survey(windows) -> dict:
    """Each window is a list of per-file results. Counts and shares only; no comment text."""
    out = {"windows": len(windows)}
    for label, only in (("marked", True), ("any", False)):
        hit = ptr = note = toks = 0
        for w in windows:
            counts, chars = merge(w)
            p, n = saved_pointer(counts, only), saved_note(counts, only)
            hit += 1 if (p or n) else 0
            ptr, note, toks = ptr + p, note + n, toks + tokens(chars)
        out[label] = {"windows_with_a_saving": hit, "pointer_saved_tokens": ptr,
                      "note_saved_tokens": note, "window_tokens": toks,
                      "pointer_share": round(ptr / toks, 6) if toks else 0.0,
                      "note_share": round(note / toks, 6) if toks else 0.0}
    return out


def load(root: Path):
    files, dirs, bad = [], {}, 0
    for p in sorted(root.rglob("*.py")):
        try:
            r = file_counts(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            r = None
        if r is None:
            bad += 1
            continue
        files.append(r)
        dirs.setdefault(p.parent, []).append(r)
    return files, list(dirs.values()), bad

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="comment_promote ceiling over Python files")
    ap.add_argument("roots", nargs="+")
    ap.add_argument("--trials", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    report = {"basis": {"chars_per_token": CHARS_PER_TOKEN, "pointer_tokens": POINTER_TOKENS,
                        "note_tokens": NOTE_TOKENS, "markers": list(CRITICAL_MARKERS)}}
    for root in a.roots:
        files, dirs, bad = load(Path(root))
        if not files:
            print("no lexable .py files under", root, file=sys.stderr)
            return 2
        rng = random.Random(a.seed)
        wins = {"file": [[f] for f in files], "dir": dirs, "corpus": [files]}
        for k in (5, 10, 20):
            wins[f"random{k}"] = [rng.sample(files, min(k, len(files))) for _ in range(a.trials)]
        counts, chars = merge(files)
        marked_tokens = sum(n * tokens(len(t) + 2) for t, n in counts.items() if is_marked(t))
        report[root] = {"files": len(files), "unlexable": bad,
                        "comments": sum(counts.values()),
                        "marked_comments": sum(n for t, n in counts.items() if is_marked(t)),
                        # the most ANY repetition of marked comments could remove, windows aside
                        "marked_tokens": marked_tokens, "corpus_tokens": tokens(chars),
                        "marked_share": round(marked_tokens / tokens(chars), 8),
                        "windows": {k: survey(v) for k, v in wins.items()}}
    print(json.dumps(report, indent=1, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
