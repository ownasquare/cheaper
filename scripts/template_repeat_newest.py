#!/usr/bin/env python3
"""Does the NEWEST turn of a session repeat a block that an earlier turn already carried?

This is the measurement behind the `template_specialize` boundary doc
(docs/infra-savings/2026-12-21-intern-set-template-specialize.md). It builds NO layer and changes nothing. It reads this
repository's own text (docs at a git ref, `git log -p` patches), treats consecutive items as the turns of one pretend
session and, for each turn, asks of its blocks (paragraphs of 80+ estimated tokens) how many earlier copies the request
holds. It prints counts and sizes only, never a block's text, and reads no transcript and no harness history.

The spec (intern set, section 4.3) shortens a filled template only after it has appeared twice and sends a new filling in
full, so three kinds of newest block are told apart:

    exact, 1 prior copy     no saving is possible: the copy that would carry the label is the one being sent
    exact, 2+ prior copies  a pointer is legal; the marginal saving is T - POINTER (definition and legend were paid earlier)
    near, a changed filling the spec sends in full; counted APART as a delta slice, costed as pointer + wrapper + changed text

Label costs are `substring_hoist`'s (PR #54), imported from boilerplate_repeat_ceiling so both layers use one arithmetic.
Every figure is an ESTIMATE: the gateway has no tokenizer. Repo text is not agent traffic; the synthetic fixtures are labelled.
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import random
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boilerplate_repeat_ceiling as bc  # noqa: E402  (blocks, est, git, read_files, read_patches and the label costs)

POINTER = bc.POINTER
MIN_BLOCK_TOK = bc.MIN_BLOCK_TOK
WRAPPER = 6            # tokens a "same as block n, except ..." wrapper costs: this thread's estimate, unverified
NEAR_RATIO, NEAR_MAX_CHARS = 0.9, 6000
KEY = 64               # a near-duplicate shares its first or its last KEY characters with an earlier block
READ_SHARE = 0.6884    # cache reads' share of TOTAL spend, step-one traffic measurement section 3.2
MEAN_PROMPT = 339_466  # mean prompt tokens per call, same section

def _near(block: str, index: dict) -> int | None:
    """Changed characters of the closest earlier block that shares an end with `block` and is >= NEAR_RATIO similar."""
    if len(block) > NEAR_MAX_CHARS:
        return None
    best = None
    for e in index.get(("s", block[:KEY]), set()) | index.get(("e", block[-KEY:]), set()):
        if e == block or len(e) > NEAR_MAX_CHARS:
            continue
        sm = difflib.SequenceMatcher(None, e, block, autojunk=False)
        if min(sm.real_quick_ratio(), sm.quick_ratio(), sm.ratio()) < NEAR_RATIO:
            continue
        changed = sum(j2 - j1 for tag, _i1, _i2, j1, j2 in sm.get_opcodes() if tag != "equal")
        best = changed if best is None else min(best, changed)
    return best


def analyze(history: list[str], newest: str, cpt: float) -> dict:
    """Classify each 80+ token block of `newest` against the blocks of `history`. Counts and sizes only, never text."""
    prior: dict[str, int] = {}
    for t in history:
        for b in bc.blocks(t):
            if bc.est(len(b), cpt) >= MIN_BLOCK_TOK:
                prior[b] = prior.get(b, 0) + 1
    index: dict = {}
    for b in prior:
        index.setdefault(("s", b[:KEY]), set()).add(b)
        index.setdefault(("e", b[-KEY:]), set()).add(b)
    out = {"blocks": 0, "unique": 0, "exact1": 0, "exact2": 0, "near": 0, "tok_exact1": 0, "tok_exact2": 0,
           "net_exact2": 0, "net_near": 0,
           "tokens": bc.est(len(newest), cpt) + sum(bc.est(len(t), cpt) for t in history)}
    for b in bc.blocks(newest):
        tok = bc.est(len(b), cpt)
        if tok < MIN_BLOCK_TOK:
            continue
        out["blocks"] += 1
        n = prior.get(b, 0)
        if n >= 2:
            out["exact2"] += 1
            out["tok_exact2"] += tok
            out["net_exact2"] += tok - POINTER
        elif n == 1:
            out["exact1"] += 1
            out["tok_exact1"] += tok
        else:
            changed = _near(b, index)
            if changed is None:
                out["unique"] += 1
            else:
                out["near"] += 1
                out["net_near"] += max(0, tok - (POINTER + WRAPPER + bc.est(changed, cpt)))
    return out


def positions(items: list[str], k: int, cpt: float) -> list[dict]:
    """Every item after the first as the newest turn; its history is the previous k-1 items (every earlier item if k is 0)."""
    return [analyze(items[max(0, i - k + 1):i] if k else items[:i], items[i], cpt) for i in range(1, len(items))]


def summarize(label: str, rows: list[dict]) -> dict:
    """`inspected` is how many turns had at least one 80+ token block to classify: a zero count with inspected == 0 is a
    dead instrument, not a finding."""
    tok = sum(r["tokens"] for r in rows)
    return {"population": label, "positions": len(rows), "inspected": sum(1 for r in rows if r["blocks"]),
            "blocks": sum(r["blocks"] for r in rows), "unique": sum(r["unique"] for r in rows),
            "exact1": sum(r["exact1"] for r in rows), "exact2": sum(r["exact2"] for r in rows),
            "near": sum(r["near"] for r in rows), "exact2_turns": sum(1 for r in rows if r["exact2"]),
            "near_turns": sum(1 for r in rows if r["near"]), "request_tokens": tok,
            "net_exact2": sum(r["net_exact2"] for r in rows), "net_near": sum(r["net_near"] for r in rows),
            "share_exact2": round(sum(r["net_exact2"] for r in rows) / tok, 5) if tok else 0.0,
            "share_near": round(sum(r["net_near"] for r in rows) / tok, 5) if tok else 0.0}


def synthetic_session(turns: int, tok: int, mode: str) -> list[str]:
    """LABELLED SYNTHETIC, for 1 char per token (cpt=1.0). One item per turn: a short distinct user line plus one reminder
    block of exactly `tok` tokens. mode "same": byte-identical every turn; "slot": one 8-character slot changes every
    turn; "distinct": a different block every turn (the negative control, it must find nothing)."""
    out = []
    for t in range(turns):
        if mode == "distinct":      # unrelated pseudo-random text: no shared 64-character end, no similarity
            body = "".join(random.Random(t).choices("abcdefghijklmnopqrstuvwxyz ", k=tok - 1))
        else:
            slot = f"{t:08d}" if mode == "slot" else "00000000"
            body = "Reminder: " + "x" * 80 + " slot=" + slot + " " + "y" * 40
            body += "z" * (tok - 1 - len(body))
        out.append(f"Turn {t} asks about step {t * 7 + 3}.\n\n{body}")
    return out


def ceiling(repeat_tokens: int, prompt_tokens: int = MEAN_PROMPT) -> float:
    """A BOUND on the share of TOTAL spend saved if `repeat_tokens` of repeated text in a `prompt_tokens` prompt were all
    cache reads (READ_SHARE of spend) and the pointer were free. Not a forecast: nothing here measures real traffic."""
    return repeat_tokens / prompt_tokens * READ_SHARE


def read_added_order(repo: str, ref: str, pathspec: str, suffix: str) -> list[str]:
    """Blobs at `ref` whose path ends in `suffix`, oldest-added first (the order a session would have met them)."""
    when: dict[str, int] = {}
    stamp = 0
    for ln in bc.git(repo, "log", "--diff-filter=A", "--name-only", "--format=@%ct", ref, "--", pathspec).split("\n"):
        if ln.startswith("@"):
            stamp = int(ln[1:])
        elif ln.endswith(suffix):
            when[ln] = min(stamp, when.get(ln, stamp))
    out = []
    for p in sorted(when, key=lambda p: (when[p], p)):
        try:
            out.append(bc.git(repo, "show", f"{ref}:{p}"))
        except (subprocess.CalledProcessError, UnicodeDecodeError):
            pass
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--repo", default=".")
    ap.add_argument("--ref", default="origin/dev", help="commit to read blobs and history from")
    ap.add_argument("--patches", type=int, default=400)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    pops = {"docs/infra-savings (by name)": bc.read_files(a.repo, a.ref, ["docs/infra-savings/*.md"]),
            "spec docs (by date added)": read_added_order(a.repo, a.ref, "docs/infra-savings", "-spec.md"),
            "all docs": bc.read_files(a.repo, a.ref, ["docs/*.md"]),
            "gateway+cli source": bc.read_files(a.repo, a.ref, ["cli/assets/gateway/app/*.py", "cli/src/*.js"]),
            "git patches (oldest first)": list(reversed(bc.read_patches(a.repo, a.ref, a.patches)))}
    out = []
    for basis, cpt in bc.BASES.items():
        for name, items in pops.items():
            for k in (4, 8, 0):
                row = summarize(f"{name} k={k or 'all'}", positions(items, k, cpt))
                row.update(basis=basis, items=len(items))
                out.append(row)
    for mode in ("same", "slot", "distinct"):
        row = summarize(f"SYNTHETIC {mode} x12", positions(synthetic_session(12, 300, mode), 0, 1.0))
        row.update(basis="cpt1.0", items=12)
        out.append(row)
    if a.json:
        print(json.dumps(out, indent=1))
        return 0
    for r in out:
        print(f"{r['basis']:<6} {r['population']:<40} items={r['items']:<4} turns={r['positions']:<4} inspected={r['inspected']:<4} "
              f"blocks={r['blocks']:<4} exact1={r['exact1']:<3} exact2={r['exact2']:<3} near={r['near']:<3} "
              f"net2={r['net_exact2']:<6} netn={r['net_near']:<6} share2={r['share_exact2']:.5f} sharen={r['share_near']:.5f}")
    for rep in (500, 1500, 3000):
        print(f"bound: {rep} repeated reminder tokens in a {MEAN_PROMPT}-token prompt -> at most {ceiling(rep):.4%} of total spend")
    return 0


if __name__ == "__main__":
    sys.exit(main())
