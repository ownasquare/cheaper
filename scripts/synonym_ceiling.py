#!/usr/bin/env python3
"""Ceiling for the `synonym_compress` layer: how much prose a phrase table could touch.

Prints COUNTS ONLY (characters, hits, shares, phrase names). It never prints a line of the corpus,
so it is safe to point at private text (the owner's resident instruction files, a commit history).
Doc: docs/infra-savings/2026-12-21-dead-branch-set-synonym-compress.md.

    scripts/synonym_ceiling.py --corpus docs='docs/**/*.md' --gitlog 400 [--gsa <table.md>]

PROSE means text outside fenced and indented code, tables, quotes, diffs, inline code, URLs, paths,
quoted strings and any token that holds a digit or internal punctuation. Those are exactly the spans a
live layer must leave alone, so they are out of the denominator too. Tokens are estimated as chars/4
(no tokenizer exists in the gateway); the SHARE is chars over chars, so it does not depend on that.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys

# (phrase, replacement, rule, source). Rule S = fixed multi-word phrase with one drop-in
# replacement in every grammatical context; U = single word with a one-to-one inflection.
# `gsa:` rows were read in GSA/plainlanguage.gov `_pages/guidelines/words/use-simple-words-phrases.md`
# (fetched 2026-12-21); `none` rows rest on the rule alone and are on the doc's NOT-verified list.
STRICT = (
    ("in order to", "to", "S", "gsa:in order to>to"),
    ("in an effort to", "to", "S", "gsa:in an effort to>to"),
    ("prior to", "before", "S", "gsa:prior to>before"),
    ("for a period of", "for", "S", "gsa:for a period of>for"),
    ("with the exception of", "except for", "S", "gsa:with the exception of>except for"),
    ("until such time as", "until", "S", "gsa:until such time as>until"),
    ("is applicable to", "applies to", "S", "gsa:is applicable to>applies to"),
    ("has a requirement for", "needs", "S", "gsa:has a requirement for>needs"),
    ("in the near future", "soon", "S", "gsa:in the near future>shortly, soon"),
    ("at the present time", "now", "S", "gsa:at the present time>at present, now"),
    ("with reference to", "about", "S", "gsa:with reference to>about"),
    ("set forth in", "in", "S", "gsa:set forth in>in"),
    ("due to the fact that", "because", "S", "gsa:due to the fact that>due to, since"),
    ("in the event that", "if", "S", "none"),
    ("at this point in time", "now", "S", "none"),
    ("is able to", "can", "S", "none"),
    ("are able to", "can", "S", "none"),
    ("each and every", "every", "S", "none"),
    ("make use of", "use", "S", "none"),
    ("utilize", "use", "U", "gsa:utilize>use"),
    ("utilizes", "uses", "U", "gsa:utilize>use"),
    ("utilized", "used", "U", "gsa:utilize>use"),
    ("utilizing", "using", "U", "gsa:utilize>use"),
)
_FENCE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")
_PROTECT = re.compile(r"^(?:[ ]{4,}|\t)\S|^\s*\||^\s*>|^(?:@@|diff |\+\+\+ |--- )|^\s*\$ |^\s*[\[\]{}]"
                      r"|^\s*\"[^\"]+\"\s*:|\S{100,}")
_MASK = re.compile("|".join((
    r"`[^`\n]+`", r"https?://\S+|www\.\S+", r"(?:~|\.{1,2})/\S+", r"/[\w.@+-]+(?:/[\w.@+-]*)+",
    r"\"[^\"\n]{2,400}\"|\u201c[^\u201d\n]{2,400}\u201d", r"(?<![\w])'[^'\n]{3,200}'(?![\w])",
    r"\S{0,80}\w[./\\:@#=_-]+\w\S{0,80}", r"\S{0,80}\d\S{0,80}")))


def paragraphs(text: str) -> list:
    """Prose paragraphs of `text`: protected lines dropped, masked spans blanked, wraps joined."""
    out, cur, fence = [], [], None
    for line in text.split("\n"):
        m = _FENCE.match(line)
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence):
                fence = None
            continue
        if m:
            fence = m.group(1)
            continue
        if not line.strip() or _PROTECT.search(line):
            if cur:
                out.append(" ".join(cur))
                cur = []
            continue
        cur.append(_MASK.sub("\x00", line).strip())
    if cur:
        out.append(" ".join(cur))
    return out


def compile_table(rows) -> list:
    pats = []
    for phrase, repl, *_ in rows:
        body = r"\s+".join(re.escape(w) for w in phrase.split())
        pats.append((phrase, repl, re.compile(r"(?<![\w'\u2019-])" + body + r"(?![\w'\u2019-])", re.I)))
    return pats


def measure(texts, rows) -> dict:
    pats, hits, saved, prose, words = compile_table(rows), {}, 0, 0, 0
    for text in texts:
        for para in paragraphs(text):
            prose += len(para.replace("\x00", ""))
            words += len(re.findall(r"[A-Za-z]+", para))
            for phrase, repl, rx in pats:
                for m in rx.finditer(para):
                    hits[phrase] = hits.get(phrase, 0) + 1
                    saved += len(m.group(0)) - len(repl)
    n = sum(hits.values())
    return {"prose_chars": prose, "prose_words": words, "hits": n, "chars_saved": saved,
            "share_of_prose_chars": round(saved / prose, 6) if prose else None,
            "hits_per_1000_words": round(1000 * n / words, 3) if words else None,
            "top": sorted(hits.items(), key=lambda kv: -kv[1])[:8]}


def gsa_rows(path: str) -> list:
    """Every multi-word row of the GSA table, replaced by its first alternative ('' for omit)."""
    rows = []
    for line in open(path, encoding="utf-8"):
        c = [x.strip().strip("*").strip() for x in line.strip().strip("|").split("|")]
        if "|" in line and len(c) >= 2 and len(c[0].split()) >= 2 and c[0] != "Don\u2019t say":
            first = c[1].split(",")[0].strip()
            rows.append((c[0], "" if first.startswith("(omit") else first, "G", "gsa"))
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--corpus", action="append", default=[], metavar="LABEL=GLOB")
    ap.add_argument("--gitlog", type=int, default=0, help="also measure the last N commit messages")
    ap.add_argument("--gsa", help="path to the GSA table markdown for the upper-bound tier")
    a = ap.parse_args(argv)
    corpora = {}
    for spec in a.corpus:
        label, _, pat = spec.partition("=")
        files = sorted(glob.glob(os.path.expanduser(pat), recursive=True))
        corpora[label] = [open(f, encoding="utf-8", errors="replace").read() for f in files if os.path.isfile(f)]
    if a.gitlog:
        log = subprocess.run(["git", "log", f"-n{a.gitlog}", "--format=%B%x00"], capture_output=True,
                             text=True, check=True).stdout
        corpora["gitlog"] = [c for c in log.split("\x00") if c.strip()]
    result = {}
    for label, texts in corpora.items():
        res = {"files": len(texts), "strict": measure(texts, STRICT)}
        if a.gsa:
            res["gsa_upper_bound"] = measure(texts, gsa_rows(a.gsa))
        result[label] = res
    json.dump(result, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
