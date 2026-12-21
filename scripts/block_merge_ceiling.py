#!/usr/bin/env python3
"""Ceiling for `block_merge` on FIXTURES, never on traffic. Read-only; stdlib only; prints counts, sizes and file names.

    python3 scripts/block_merge_ceiling.py fixtures
    python3 scripts/block_merge_ceiling.py census <GIT-DIR> <REF>

`fixtures`: shaped text fed to the library as adjacent user text blocks (two are synthetic, three are this repo's own
command output or docs arranged as blocks). `census`: treat each directory's files, in name order, as adjacent blocks
(the first 3000 characters of each) and count how often neighbours open with the same lines. That is the base rate of a
shared opening among sibling text, not among a harness's request blocks: whether adjacent text blocks of one message ever
share an opening in real traffic is NOT measured here, and no transcript or harness history is read.
Claims are estimates: 4.5 chars/token credited, labels charged at 3.0 (see `block_merge.BASIS`).
"""

from __future__ import annotations

import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli", "assets", "gateway", "app"))

import block_merge as bm  # noqa: E402
import layer_kit as lk  # noqa: E402

HEAD = 3000
SIBLING_DIRS = 8


def _git(gitdir: str, *args: str) -> str:
    return subprocess.run(["git", "-C", gitdir, *args], capture_output=True, text=True, check=True).stdout


def _plan(texts: list):
    body = {"model": "claude-sonnet-5-5", "messages": [{"role": "user", "content": [
        {"type": "text", "text": t} for t in texts]}]}
    return bm.plan_body(body)


def _row(name: str, texts: list) -> str:
    plan = _plan(texts)
    z = plan.zones["user_text"]
    chars = sum(map(len, texts))
    return "| %s | %d | %d | %d | %d | %d | %.1f%% |" % (
        name, len(texts), z.pairs, z.runs, plan.would_net_tokens, lk.est_tokens(chars),
        100.0 * plan.would_net_tokens / max(1, lk.est_tokens(chars)))


def fixtures(gitdir: str) -> None:
    hdr = "".join("Shared opening line %02d, written long enough to matter here\n" % i for i in range(12))
    rows = [
        ("SYNTHETIC: 2 blocks, 12 shared lines", [hdr + "alpha\n", hdr + "beta\n"]),
        ("SYNTHETIC: 5 blocks, 12 shared lines", [hdr + "block %d\n" % i for i in range(5)]),
        ("SYNTHETIC: 4 reminder wrappers", ["<system-reminder>\n%s\n</system-reminder>\n" % ("topic %d " % i * 30)
                                           for i in range(4)]),
    ]
    log = _git(gitdir, "log", "-n", "12", "--stat", "--format=commit %H%n%an%n%s%n")
    rows.append(("REPO: git log --stat, one block per commit", [c for c in ("commit " + s for s in log.split("commit ")[1:])]))
    grep = _git(gitdir, "grep", "-n", "layer_kit", "HEAD", "--", "cli/assets/gateway/app").splitlines()
    by_file: dict = {}
    for ln in grep:
        by_file.setdefault(ln.split(":")[1], []).append(ln)
    rows.append(("REPO: git grep -n, one block per file", ["\n".join(v) + "\n" for v in by_file.values()]))
    docs = sorted(f for f in _git(gitdir, "ls-tree", "--name-only", "HEAD", "docs/infra-savings/").split() if f.endswith(".md"))
    heads = [_git(gitdir, "show", "HEAD:" + f)[:HEAD] for f in docs[:12]]
    rows.append(("REPO: heads of 12 adjacent docs/infra-savings docs", heads))
    print("| fixture | blocks | pairs compared | runs | est net tokens | est tokens in message | share |")
    print("|---|---|---|---|---|---|---|")
    for name, texts in rows:
        print(_row(name, texts))
    print("\nFIXTURES, NOT TRAFFIC. Basis:", bm.BASIS, "| label", bm.LABEL_TOK, "tokens | floor", bm.MIN_NET_TOKENS)


def census(gitdir: str, ref: str) -> None:
    files = [f for f in _git(gitdir, "ls-tree", "-r", "--name-only", ref).split("\n") if f]
    by_dir: dict = {}
    for f in files:
        by_dir.setdefault(os.path.dirname(f), []).append(f)
    tot_pairs = tot_runs = tot_net = tot_chars = dirs = 0
    best: list = []
    for d, fs in sorted(by_dir.items()):
        texts, names = [], []
        for f in sorted(fs):
            try:
                t = _git(gitdir, "show", "%s:%s" % (ref, f))[:HEAD]
            except Exception:
                continue
            if t.strip() and "\x00" not in t:
                texts.append(t)
                names.append(f)
        if len(texts) < 2:
            continue
        dirs += 1
        plan = _plan(texts)
        z = plan.zones["user_text"]
        tot_pairs += z.pairs
        tot_runs += z.runs
        tot_net += plan.would_net_tokens
        tot_chars += sum(map(len, texts))
        for r in plan.runs:
            best.append((r.net_tokens, names[r.start], r.blocks, r.prefix_lines))
    print("directories with >= 2 text files: %d | adjacent pairs compared: %d | runs over the floor: %d" % (dirs, tot_pairs, tot_runs))
    print("est net tokens: %d of %d est tokens in the first %d chars of each file (%.2f%%)" % (
        tot_net, lk.est_tokens(tot_chars), HEAD, 100.0 * tot_net / max(1, lk.est_tokens(tot_chars))))
    for net, name, n, lines in sorted(best, reverse=True)[:8]:
        print("  net %4d tokens  %d files from %s  %d shared lines" % (net, n, name, lines))
    print("\nA CENSUS OF SIBLING FILES, NOT TRAFFIC. Basis:", bm.BASIS)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    gd = sys.argv[2] if len(sys.argv) > 2 else "."
    if mode == "fixtures":
        fixtures(gd)
    elif mode == "census" and len(sys.argv) == 4:
        census(gd, sys.argv[3])
    else:
        sys.exit(__doc__)
