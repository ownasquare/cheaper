"""Seeded synthetic text builders for the baseline fixtures (stdlib only). Nothing here is private or real code."""
from __future__ import annotations

import json

NOUNS = ["ledger", "queue", "cache", "report", "invoice", "widget", "shard", "token", "parcel", "ticket", "route", "sensor"]
VERBS = ["compute", "collect", "merge", "refresh", "verify", "rotate", "archive", "balance"]
FILLERS = ["in order to", "due to the fact that", "at this point in time", "in the event that", "with regard to"]
URL = "https://example.org/docs/handbook/section/operations/appendix/2026/full-text-of-the-agreement"


def hexid(rng, n=8) -> str:
    return "".join(rng.choice("0123456789abcdef") for _ in range(n))


def make_log(rng, n_lines: int, job: str, reason: str) -> str:
    lines = []
    for i in range(n_lines):
        lines.append("2026-01-01 12:%02d:%02d INFO worker-%d processed batch %d of %s ok" %
                     (i // 60 % 60, i % 60, rng.randrange(8), i, rng.choice(NOUNS)))
    lines.insert(int(n_lines * 0.6), "2026-01-01 12:30:00 ERROR job %s failed: %s" % (job, reason))
    return "\n".join(lines) + "\n"


def make_status(rng, n_lines: int, checksum: str) -> str:
    body = ["status line %d: %s %s reported steady" % (i, rng.choice(VERBS), rng.choice(NOUNS)) for i in range(n_lines)]
    return "\n".join(body) + "\nchecksum: %s\n" % checksum


def make_code(rng) -> dict:
    fn = "total_%ss" % rng.choice(NOUNS)
    other = "mean_%s" % rng.choice(NOUNS)
    src = (
        '"""Helpers for the %s report."""\n'
        "import os\nimport sys\nimport json\n\n\n"
        "# This note explains the helper below at some length so that the comment is worth its tokens\n"
        "def %s(xs):\n"
        "    # accumulate every value here before returning the sum of them\n"
        "    acc = 0   # running sum\n\n\n"
        "    for i in range(1, len(xs)):   # walk the list\n"
        "        # add the next value\n"
        "        acc += xs[i]\n"
        "    return acc\n\n\n\n"
        "# Another remark that says nothing new but adds a few more tokens to the file\n"
        "def %s(xs):\n"
        "    # guard the empty case first\n"
        "    if not xs:\n"
        "        return 0.0\n"
        "    return %s(xs) / len(xs)\n" % (rng.choice(NOUNS), fn, other, fn))
    return {"fn": fn, "source": src, "old": "for i in range(1, len(xs)):", "new": "for i in range(len(xs)):"}


def make_policy(rng, n: int):
    """(document text, [(clause number, limit)]) with verbose phrases and one long URL in the text."""
    parts, facts = [], []
    for k in range(1, n + 1):
        limit = rng.randrange(11, 97)
        facts.append((k, str(limit)))
        parts.append("Clause %d. %s the user wishes to rely on this clause, and %s the review has finished, the limit for %s items "
                     "is %d. See %s for the full wording of the agreement." %
                     (k, rng.choice(FILLERS).capitalize(), rng.choice(FILLERS), rng.choice(NOUNS), limit, URL))
    return "\n\n".join(parts), facts


def make_rows(rng, n: int):
    rows = [{"id": i, "name": "%s%d" % (rng.choice(NOUNS), i), "status": rng.choice(["ok", "late", "held"]),
             "score": rng.randrange(10, 990), "owner": "team-%d" % rng.randrange(6)} for i in range(n)]
    target = rows[rng.randrange(n)]
    return json.dumps(rows), target
