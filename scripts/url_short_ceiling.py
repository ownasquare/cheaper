#!/usr/bin/env python3
"""url_short (list-expand set, layer 4), step zero: how much could replacing a repeated long URL save?

Reads only this repository (the committed tree and `git log -p`), never a transcript. Prints counts and sizes, never text.
Run from the repository root:  python3 scripts/url_short_ceiling.py [--json] [--rev <ref>]
The tree is read from git at `--rev` (default HEAD), not from the working directory, so a run is reproducible: the numbers
in the boundary doc name the commit they were measured on.

What it answers
  1. What share of the characters in this repo's text sits in a URL longer than 40 characters (the spec's floor)?
  2. How often does one such URL repeat inside one "request"? A request is the whole history the client resends,
     so the proxies are: one file (a single Read result), a bundle of 6 or 12 files (a short session of reads),
     a `git grep` result, and `git log -p`.
  3. After the legend and a definition are paid for, what is the NET saving, in estimated tokens?
  4. The same for a URL's directory prefix (`https://host/a/b/` of `https://host/a/b/leaf`), which is what a URL
     table would most plausibly hoist, because whole URLs rarely repeat.
  5. Analytically, how many times must one URL of a given length appear in one request before it pays?

The pricing is the one `substring_hoist` (PR #54) uses, so the two layers can be compared: 4 tokens per pointer,
5 per definition wrapper, 60 for one legend line per request. There is no tokenizer in the gateway, so every figure
is an estimate. The URL is credited at two chars/token ratios on purpose: 4.5 (what `substring_hoist` credits,
pessimistic) and 3.0 (URLs are full of unusual segments and tokenise worse than prose; optimistic, not measured).
The request size is counted at 3.5 chars/token, the gateway's own `layer_kit.est_tokens` ratio.
"""
from __future__ import annotations

import io
import json
import math
import random
import re
import subprocess
import sys
import tarfile
from collections import Counter

MIN_URL = 40                      # spec 4.3: a URL must be LONGER than this to be shortened
MIN_PREFIX = 32                   # substring_hoist's derived floor for a hoisted path-like unit
POINTER_TOK, DEF_TOK, LEGEND_TOK = 4, 5, 60
REQ_CPT = 3.5                     # layer_kit.est_tokens: int(chars / 3.5) + 1
CREDIT_CPT = (4.5, 3.0)           # pessimistic, optimistic
SEED = 20261221
DRAWS = 300
URL_RE = re.compile(r"https?://[^\s<>\"'`\\)\]}|]+")
TRAIL = ".,;:!?*_"
BREAKEVEN_LENGTHS = (41, 50, 60, 80, 100, 150)


def all_urls(text: str) -> list[str]:
    return [m.group(0).rstrip(TRAIL) for m in URL_RE.finditer(text)]


def urls_in(text: str) -> list[str]:
    """URLs longer than the spec's 40-character floor, in order of appearance."""
    return [u for u in all_urls(text) if len(u) > MIN_URL]


def prefixes_in(text: str) -> list[str]:
    """Directory prefixes (up to the last slash after the host) of every URL, at least MIN_PREFIX chars long."""
    out = []
    for u in all_urls(text):
        cut = u.rfind("/")
        if cut > u.find("//") + 1:
            p = u[:cut]
            if len(p) >= MIN_PREFIX:
                out.append(p)
    return out


def tok(chars: int, cpt: float) -> int:
    return int(math.ceil(chars / cpt))


def net_for_request(items: list[str], cpt: float) -> dict:
    """Net saving of the inline online dictionary over one request that contains `items` (in order).

    An item seen n times costs one definition wrapper and saves (tokens - pointer) per later use. The legend is paid
    once per request and only if at least one item is promoted. A request that does not net out stays literal.
    """
    counts = Counter(items)
    promoted = 0
    gross = 0
    for u, n in counts.items():
        if n < 2:
            continue
        per_use = tok(len(u), cpt) - POINTER_TOK
        if per_use <= 0:
            continue
        net0 = (n - 1) * per_use - DEF_TOK
        if net0 > 0:
            promoted += 1
            gross += net0
    net = gross - LEGEND_TOK if promoted else 0
    return {"promoted": promoted, "net": max(net, 0)}


def breakeven_uses(length: int, cpt: float) -> int | None:
    """Fewest total occurrences of ONE item of `length` chars that net a positive saving after the legend."""
    per_use = tok(length, cpt) - POINTER_TOK
    if per_use <= 0:
        return None
    n = 2
    while (n - 1) * per_use - DEF_TOK - LEGEND_TOK <= 0:
        n += 1
    return n


def summarize(label: str, requests: list[tuple[int, list[str]]]) -> dict:
    """requests = [(chars, items_in_order)]"""
    row = {"set": label, "requests": len(requests)}
    tot_chars = sum(c for c, _ in requests)
    item_chars = sum(len(u) for _, us in requests for u in us)
    row["chars"] = tot_chars
    row["item_char_share_pct"] = round(100.0 * item_chars / tot_chars, 3) if tot_chars else 0.0
    row["requests_with_any_pct"] = round(100.0 * sum(1 for _, us in requests if us) / len(requests), 1)
    row["requests_with_a_repeat_pct"] = round(
        100.0 * sum(1 for _, us in requests if len(set(us)) < len(us)) / len(requests), 1)
    row["max_uses_of_one_item"] = max((max(Counter(us).values()) for _, us in requests if us), default=0)
    for cpt in CREDIT_CPT:
        nets = [net_for_request(us, cpt)["net"] for _, us in requests]
        req_tok = [c / REQ_CPT + 1 for c, _ in requests]
        paid = [n for n in nets if n > 0]
        row[f"cpt{cpt}"] = {
            "pays_pct": round(100.0 * len(paid) / len(requests), 1),
            "mean_net_tok": round(sum(nets) / len(nets), 2),
            "max_net_tok": max(nets),
            "share_of_request_pct": round(100.0 * sum(nets) / sum(req_tok), 4) if sum(req_tok) else 0.0,
        }
    return row


def git(*args: str) -> str:
    # explicit UTF-8: the repo's docs are not ASCII, and a Windows runner's locale code page would raise on them
    return subprocess.run(["git", *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          check=True).stdout


PR_PREFIX = "https://github.com/ownasquare/cheaper/pull"      # 42 characters


def listing_fixture(n: int, prefix: str = PR_PREFIX) -> str:
    """SYNTHETIC, not a measurement of traffic: the shape of a `gh pr list` result, one `#N title url` line per item.

    Every URL in it is unique, so a whole-URL table finds nothing; they all share one directory prefix.
    """
    return "\n".join(f"#{i:<3} fix the thing number {i:<3} {prefix}/{i}" for i in range(1, n + 1))


REV = "HEAD"                      # the committed tree that is measured; `--rev <ref>` names another, so a run reproduces
_FIXTURES: dict[str, tuple[str, str]] = {}


def fixture_texts(texts: dict[str, str] | None = None) -> tuple[str, str]:
    """(what `git grep -n https?://` would print for REV, `git log -p -n 40` of REV), computed once per REV.

    The grep text is built from the files read at REV, in `git grep` format (`path:line:text`), so it needs no
    working tree and is the same on every machine.
    """
    if REV not in _FIXTURES:
        src = texts if texts is not None else load_texts(REV)
        grep = "\n".join(f"{n}:{i}:{line}" for n in sorted(src) for i, line in enumerate(src[n].split("\n"), 1)
                         if "http://" in line or "https://" in line)
        try:
            log = git("log", "-p", "-n", "40", "--no-color", REV)
        except subprocess.CalledProcessError:
            log = ""
        _FIXTURES[REV] = (grep, log)
    return _FIXTURES[REV]


GREP_PREFIX = re.compile(r"^[^:]+:\d+:")
DIFF_MARK = re.compile(r"^[+\- ]")


def line_cover(text: str, mode: str = "plain") -> dict:
    """Of the occurrences of a repeated long URL, how many sit on a line that itself repeats exactly?

    A URL on a repeated line is already claimed by a whole-line unit (`substring_hoist` takes lines of 48+ characters),
    so a URL-specific unit adds nothing there. `mode` says what to strip first so that the same text at two places is
    the same line: "grep" drops the `path:line:` prefix, "diff" drops the leading `+`, `-` or space of a diff.
    """
    def norm(line: str) -> str:
        if mode == "grep":
            line = GREP_PREFIX.sub("", line, count=1)
        elif mode == "diff":
            line = DIFF_MARK.sub("", line, count=1)
        return line.strip()

    lines = text.splitlines()
    line_counts = Counter(norm(s) for s in lines)
    occ = [(url, line_counts[norm(s)] >= 2) for s in lines for url in urls_in(s)]
    url_counts = Counter(url for url, _ in occ)
    repeated = [on_repeated for url, on_repeated in occ if url_counts[url] >= 2]
    return {"url_occurrences": len(occ), "of_repeated_urls": len(repeated), "on_a_repeated_line": sum(repeated)}


def request_sets(texts: dict[str, str], extract) -> list[dict]:
    names = sorted(texts)
    docs = [n for n in names if n.startswith("docs/")]
    code = [n for n in names if not n.startswith("docs/")]
    per_file = {n: (len(texts[n]), extract(texts[n])) for n in names}
    rows = [summarize("one file (a single Read), all tracked text files", [per_file[n] for n in names]),
            summarize("one file, docs/ only", [per_file[n] for n in docs]),
            summarize("one file, everything outside docs/", [per_file[n] for n in code])]
    rng = random.Random(SEED)
    for label, pool in (("all", names), ("docs/", docs)):
        for k in (6, 12):
            reqs = []
            for _ in range(DRAWS):
                pick = rng.sample(pool, k)
                reqs.append((sum(per_file[n][0] for n in pick), [u for n in pick for u in per_file[n][1]]))
            rows.append(summarize(f"bundle of {k} files from {label} ({DRAWS} draws, seed {SEED})", reqs))
    grep, log = fixture_texts()
    rows.append(summarize("`git grep -n https?://` as one result (biased, URL-only)", [(len(grep), extract(grep))]))
    if log:
        rows.append(summarize("`git log -p -n 40` as one result", [(len(log), extract(log))]))
    return rows


def load_texts(rev: str = "HEAD") -> dict[str, str]:
    """Every text file of the committed tree at `rev` (binary and non-UTF-8 files are skipped), via `git archive`."""
    raw = subprocess.run(["git", "archive", "--format=tar", rev], capture_output=True, check=True).stdout
    texts: dict[str, str] = {}
    with tarfile.open(fileobj=io.BytesIO(raw)) as tf:
        for m in tf.getmembers():
            if not m.isfile():
                continue
            data = tf.extractfile(m).read()
            if b"\0" in data:
                continue
            try:
                texts[m.name] = data.decode("utf-8")
            except UnicodeDecodeError:
                continue
    return texts


def corpus_summary(texts: dict[str, str]) -> dict:
    per = {n: urls_in(t) for n, t in texts.items()}
    allu = [u for us in per.values() for u in us]
    uniq = Counter(allu)
    files_per = Counter(u for us in per.values() for u in set(us))
    lens = sorted(len(u) for u in allu)
    return {
        "tracked_text_files": len(texts),
        "corpus_chars": sum(len(t) for t in texts.values()),
        "long_url_occurrences": len(allu),
        "long_url_unique": len(uniq),
        "long_url_unique_in_2plus_files": sum(1 for c in files_per.values() if c >= 2),
        "long_url_len_median": lens[len(lens) // 2] if lens else 0,
        "long_url_len_p95": lens[int(len(lens) * 0.95)] if lens else 0,
        "long_url_len_max": lens[-1] if lens else 0,
        "files_with_any_long_url": sum(1 for us in per.values() if us),
        "files_with_a_repeat_inside": sum(1 for us in per.values() if len(set(us)) < len(us)),
    }


def main() -> int:
    global REV
    if "--rev" in sys.argv:
        REV = sys.argv[sys.argv.index("--rev") + 1]
    texts = load_texts(REV)
    grep_text, log_text = fixture_texts(texts)
    out = {
        "rev": git("rev-parse", "--short", REV).strip(),
        "corpus": corpus_summary(texts),
        "line_cover": {"git_grep": line_cover(grep_text, "grep"), "git_log_p": line_cover(log_text, "diff")},
        "synthetic_listing": {
            str(n): {"whole_url": summarize(f"SYNTHETIC listing of {n} PR urls, whole URLs",
                                            [(len(listing_fixture(n)), urls_in(listing_fixture(n)))]),
                     "directory_prefix": summarize(f"SYNTHETIC listing of {n} PR urls, directory prefix",
                                                   [(len(listing_fixture(n)), prefixes_in(listing_fixture(n)))])}
            for n in (10, 30, 100)},
        "whole_url": request_sets(texts, urls_in),
        "url_directory_prefix": request_sets(texts, prefixes_in),
        "breakeven_uses": {str(n): {f"cpt{c}": breakeven_uses(n, c) for c in CREDIT_CPT} for n in BREAKEVEN_LENGTHS},
    }
    if "--json" in sys.argv:
        print(json.dumps(out, indent=1))
        return 0
    print(f"committed tree at {out['rev']} (`git log -p` fixture is the 40 commits up to it); corpus:",
          json.dumps(out["corpus"]))
    for part in ("whole_url", "url_directory_prefix"):
        print(f"\n##### {part}")
        for r in out[part]:
            print(f"\n{r['set']}: requests={r['requests']} chars={r['chars']} item char share={r['item_char_share_pct']}% "
                  f"any={r['requests_with_any_pct']}% with-a-repeat={r['requests_with_a_repeat_pct']}% "
                  f"max-uses-of-one={r['max_uses_of_one_item']}")
            for cpt in CREDIT_CPT:
                c = r[f"cpt{cpt}"]
                print(f"   credit {cpt} chars/token: pays in {c['pays_pct']}% of requests, mean net {c['mean_net_tok']} tok, "
                      f"max {c['max_net_tok']} tok, {c['share_of_request_pct']}% of request tokens")
    print("\n##### repeated long URLs that sit on a line which itself repeats (a line unit already claims them)")
    for name, v in out["line_cover"].items():
        print(f"   {name}: {v}")
    print("\n##### SYNTHETIC (labelled, not traffic): a listing of N PR urls that share one 42-character directory prefix")
    for n, v in out["synthetic_listing"].items():
        for part, r in v.items():
            print(f"   n={n:>3} {part}: " + ", ".join(
                f"credit {c}: net {r['cpt' + str(c)]['max_net_tok']} tok = {r['cpt' + str(c)]['share_of_request_pct']}% of the listing"
                for c in CREDIT_CPT))
    print("\n##### occurrences of ONE url of a given length needed to net a positive saving (legend and definition paid)")
    for n, v in out["breakeven_uses"].items():
        print(f"   {n:>4} chars: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
