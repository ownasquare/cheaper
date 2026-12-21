#!/usr/bin/env python3
"""Read-only ceiling for entity aliasing, measured on this repo's own text at a pinned commit.

No request is read and nothing is stored. Three corpora stand in for the places a path can sit:
  docs   each docs/**/*.md blob, a proxy for user prose
  msgs   commit messages in windows of 25, a proxy for assistant narration
  diffs  `git log -p` in windows of 25, a proxy for tool_result text (the surface v1 must not touch)
Each unit is read as one session, and a `one` row joins a whole corpus into one session (an upper bound
on repeats). Cost model, in tokens: a path costs len/3.5+1 (layer_kit.est_tokens, deliberately high),
an alias costs --alias, and defining it in the same request costs --define more; --legend is paid once
per unit that aliases anything. Policies:
  ideal  tag a path only if it will repeat (needs the future, so it moves a cached prefix: unreachable)
  mN     tag at the Nth mention, whether or not a later one comes (depends on the past only: reachable)
Run: python3 scripts/entity_coref_ceiling.py [--ref REF] [--alias A] [--define D] [--legend L] [--dirs]
"""
import argparse
import collections
import re
import subprocess

PATH = re.compile(r"(?<![\w./:~-])(/?(?:[\w.@+-]+/)+[\w.@+-]*\.[A-Za-z][A-Za-z0-9]{0,5})(?![\w/])")
READ_RATIO = 0.1          # cache-read price over fresh price: a list-price assumption, not measured here
POLICIES = ("ideal", "m1", "m2", "m3", "m4")


def git(*args, stdin=None, raw=False):
    p = subprocess.run(["git", *args], input=stdin, capture_output=True)
    if p.returncode:
        raise SystemExit(f"git {' '.join(args[:3])} failed ({p.returncode}): {p.stderr.decode()[:200]}")
    return p.stdout if raw else p.stdout.decode("utf-8", "replace")


def toks(s):
    return len(s) / 3.5 + 1


def stats(text, a=2.0, d=4.0, legend=0.0, dirs=False):
    found = PATH.findall(text)
    c = collections.Counter(p.rsplit("/", 1)[0] for p in found if "/" in p.strip("/")) if dirs \
        else collections.Counter(found)
    out = dict(tokens=toks(text), mentions=sum(c.values()), distinct=len(c), **{n: 0.0 for n in POLICIES},
               **{f"k{i}": 0 for i in range(1, 5)})        # k1..k4: paths seen 1, 2, 3, 4-or-more times
    tagged = {m: False for m in range(1, 5)}
    for p, k in c.items():
        out[f"k{min(k, 4)}"] += 1
        w = max(toks(p) - a, 0)
        out["ideal"] += max((k - 1) * w - d, 0)
        for m in range(1, 5):
            if k >= m:
                out[f"m{m}"] += (k - m) * w - d      # a reachable policy pays d even if no later mention comes
                tagged[m] = True
    out["ideal"] = max(out["ideal"] - legend, 0.0)   # the lookahead policy skips a unit that cannot pay the legend
    for m in range(1, 5):                            # a reachable policy pays the legend when its first tag is emitted
        out[f"m{m}"] -= legend if tagged[m] else 0.0
    return out


def docs(sha):
    ents = [e.split("\t", 1) for e in git("ls-tree", "-r", "-z", sha, "--", "docs").split("\0") if e]
    shas = [meta.split()[2] for meta, path in ents if path.endswith(".md")]
    raw = git("cat-file", "--batch", stdin=("\n".join(shas) + "\n").encode(), raw=True)
    out, i = [], 0
    while i < len(raw):
        j = raw.index(b"\n", i)
        _, _, size = raw[i:j].split()
        out.append(raw[j + 1:j + 1 + int(size)].decode("utf-8", "replace"))
        i = j + 1 + int(size) + 1
    if len(out) != len(shas):
        raise SystemExit(f"cat-file returned {len(out)} blobs for {len(shas)} names")
    return out


def windows(items, n=25):
    return ["\n".join(items[i:i + n]) for i in range(0, len(items), n)]


def corpora(sha):
    msgs = [m for m in git("log", "--no-merges", "-n", "300", "--format=%B%x00", sha).split("\0") if m.strip()]
    diffs = [d for d in git("log", "--no-merges", "-p", "-n", "100", "--format=%x00", sha).split("\0") if d.strip()]
    return {"docs": docs(sha), "msgs": windows(msgs), "diffs": windows(diffs)}


def breakeven(c, a=2.0, r=READ_RATIO):
    """Mentions needed to net a saving, for a path of c tokens, as {name: mentions}."""
    def first(ok):
        k = 2
        while not ok(k) and k < 999:
            k += 1
        return k
    out = {"ideal": first(lambda k: (k - 1) * (c - a) > a + 2)}
    for m in (1, 2, 3):
        out[f"m{m}"] = first(lambda k, m=m: k >= m and (k - m) * (c - a) > a + 2)
    out["tail_tokens"] = first(lambda k: (k - 1) * (c - a) > c + a + 2)
    out["tail_dollars"] = first(lambda k: (k - 1) * (c - a) * r > c + a + 2)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="origin/dev")
    ap.add_argument("--alias", type=float, default=2.0)
    ap.add_argument("--define", type=float, default=4.0)
    ap.add_argument("--legend", type=float, default=0.0)
    ap.add_argument("--dirs", action="store_true", help="alias the directory part (the substring_hoist case)")
    args = ap.parse_args()
    sha = git("rev-parse", "--verify", args.ref + "^{commit}").strip()
    print(f"sha {sha} alias={args.alias} define={args.define} legend={args.legend} dirs={args.dirs}")
    for name, units in corpora(sha).items():
        for label, rows in (("each", [stats(u, args.alias, args.define, args.legend, args.dirs) for u in units]),
                            ("one", [stats("\n\n".join(units), args.alias, args.define, args.legend, args.dirs)])):
            t = {k: sum(r[k] for r in rows) for k in rows[0]}
            pct = "  ".join(f"{n}={100 * t[n] / t['tokens']:.2f}%" for n in POLICIES)
            print(f"{name:5} {label:4} units={len(rows):4} tokens={t['tokens']:>9,.0f} mentions={t['mentions']:>6} "
                  f"distinct={t['distinct']:>5} seen 1/2/3/4+={t['k1']}/{t['k2']}/{t['k3']}/{t['k4']}  net: {pct}")
    print("break-even mentions by path cost:", {c: breakeven(c, args.alias) for c in (6, 10, 13)})


if __name__ == "__main__":
    main()
