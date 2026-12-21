#!/usr/bin/env python3
"""Ceiling for `substring_hoist` on FIXTURES built from this repository's own text. READ-ONLY.

WHAT THIS IS. The same pass the gateway would run (`substring_hoist.plan_rewrite`), applied to sessions built from
`git grep`, `git log --stat`, `cat -n` of a few gateway files and design-doc prose (REAL text), plus a `pytest -v`
shaped run and a repeated reminder (SYNTHETIC, labelled). It shows what the mechanism can do on text shaped like an
agent session. IT IS NOT A TRAFFIC MEASUREMENT: how often real tool results carry a long absolute path prefix, and how
often boilerplate repeats, is unknown until the layer runs in `shadow` and its counts-only rows are read
(`substring_hoist.fold_shadow_details`). No session transcript or harness history is read, by design.

THE TWO ZONES ARE REPORTED APART. `tool_result` is the QUOTED zone (the model copies paths from it into tool calls, and a
pointer copied into a tool call is a broken path), so it is measured and not claimed. `text` is user prose. Whole
duplicate tool results are reported apart too: tool-result reuse owns them.

Token figures are ESTIMATES (no tokenizer in the tree): savings credit the literal at 4.5 chars/token, a pointer costs
4 tokens, a definition 5, the legend 60. The denominator is chars/3.5, so shares err toward LARGER requests.

    python3 scripts/substring_hoist_ceiling.py [--json]
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.normpath(os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(REPO, "cli", "assets", "gateway", "app"))
import substring_hoist as sh  # noqa: E402

MID_CPT = 3.5
REMINDER = ("<system-reminder>\nThe task tools haven't been used recently. If you're working on tasks that would "
            "benefit from tracking progress, consider using the task list tool to add new tasks and to update task "
            "status. Also consider cleaning up the task list if it has become stale. Only use this if relevant to the "
            "current work. This is just a gentle reminder - ignore if not applicable.\n</system-reminder>")


def git(*args):
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, timeout=60).stdout


def tool_pair(i, name, out):
    return [{"role": "assistant", "content": [{"type": "text", "text": f"Step {i}."},
                                              {"type": "tool_use", "id": f"t{i}", "name": name, "input": {}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": out}]}]


def absolutize(text, root):
    """Prefix every line that starts with a repo-relative path with `root`, as tools that print absolute paths do."""
    return re.sub(r"(?m)^(?=(?:cli|docs|scripts)/)", root.rstrip("/") + "/", text)


def chunks(text, n):
    ls = text.splitlines()
    return ["\n".join(ls[i:i + n]) for i in range(0, len(ls), n)]


def session(first, outs, name="Bash"):
    msgs = [{"role": "user", "content": first}]
    for i, o in enumerate(outs):
        msgs += tool_pair(i, name, o)
    return msgs


def fx_grep(root=None):
    out = git("grep", "-n", "-E", "def |class ", "--", "cli/assets/gateway/app")
    return session("Find the layer definitions.", [absolutize(c, root) if root else c for c in chunks(out, 70)[:14]], "Grep")


def fx_log():
    return session("Summarize recent changes.", chunks(git("log", "--stat", "-12", "--format=commit %h %s"), 50)[:12])


def fx_cat():
    outs = []
    for f in ("layers.py", "more_layers.py", "layer_kit.py", "hoist.py", "output_budget.py", "more_layers.py"):
        with open(os.path.join(REPO, "cli", "assets", "gateway", "app", f), encoding="utf-8") as fh:
            outs.append("\n".join(f"{i + 1:6}\t{ln}" for i, ln in enumerate(fh.read().splitlines())))
    return session("Review the layer seam.", outs, "Read")


def fx_prose():
    path = os.path.join(REPO, "docs", "infra-savings", "2026-12-21-ast-diff-set-survey.md")
    with open(path, encoding="utf-8") as fh:
        paras = fh.read().split("\n\n")[:40]
    return [{"role": "user" if i % 2 == 0 else "assistant", "content": [{"type": "text", "text": p}]}
            for i, p in enumerate(paras)]


def fx_tests(names=None):
    names = names or [n for n in git("ls-files", "cli/assets/gateway/tests").split() if "/test_" in n][:30]
    run = "\n".join(f"{n}::{t} PASSED" for n in names for t in ("test_one", "test_two", "test_three"))
    return session("Run the gateway tests.", [run + f"\n=== run {r} ===" if r else run for r in range(8)])


def fx_reminder():
    msgs = []
    for i in range(24):
        extra = ("\n\n" + REMINDER) if i % 4 == 0 else ""
        msgs.append({"role": "user", "content": [{"type": "text", "text": f"turn {i}: continue with item {i}.{extra}"}]})
        msgs.append({"role": "assistant", "content": [{"type": "text", "text": f"Done with item {i}."}]})
    return msgs


def measure(msgs):
    body = {"model": "claude-sonnet-5-5", "max_tokens": 1024, "messages": msgs}
    chars = sum(len(t) for m in msgs for t in _texts(m))
    t0 = time.perf_counter()
    full = sh.plan_rewrite(body, zones=sh.ALL_ZONES)
    ms = (time.perf_counter() - t0) * 1000
    only = sh.plan_rewrite(body, zones=(sh.ZONE_TEXT,))
    base = chars / MID_CPT
    return {"request_tok": round(base), "pass_ms": round(ms, 1), "entries": full.entries,
            "text": _zone(only.zones[sh.ZONE_TEXT], base),
            "tool_result_added": round(full.net_tok - only.net_tok), "net_all_tok": full.net_tok,
            "share_all": round(100 * full.net_tok / base, 2) if base else 0.0,
            "dup_blocks_tok_not_claimed": round(full.dup_tok)}


def _zone(z, base):
    net = z["gain"] - z["cost"]
    return {"uses": z["uses"], "defs": z["defs"], "net_tok": round(net), "share": round(100 * net / base, 2) if base else 0.0}


def _texts(m):
    c = m["content"]
    if isinstance(c, str):
        return [c]
    out = []
    for b in c:
        if b.get("type") == "text":
            out.append(b["text"])
        elif b.get("type") == "tool_result":
            out.append(b["content"] if isinstance(b["content"], str) else "")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = git("rev-parse", "--show-toplevel").strip()
    rows = [("grep, repo-relative paths", "real", fx_grep()),
            (f"grep, absolute paths (root is {len(root)} chars)", "real+root", fx_grep(root)),
            ("git log --stat", "real", fx_log()),
            ("cat -n, one file read twice", "real", fx_cat()),
            ("design-doc prose (control)", "real", fx_prose()),
            ("pytest -v lines", "SYNTHETIC", fx_tests()),
            ("repeated reminder, every 4th turn", "SYNTHETIC", fx_reminder())]
    res = [{"fixture": n, "kind": k, **measure(m)} for n, k, m in rows]
    if args.json:
        print(json.dumps(res, indent=1))
        return 0
    print(f"{'fixture':46} {'kind':10} {'req tok':>8} {'text net':>9} {'+tool_result':>13} {'share':>6} {'dup(not claimed)':>17} {'ms':>6}")
    for r in res:
        print(f"{r['fixture']:46} {r['kind']:10} {r['request_tok']:8} {r['text']['net_tok']:9} "
              f"{r['tool_result_added']:13} {r['share_all']:5}% {r['dup_blocks_tok_not_claimed']:17} {r['pass_ms']:6}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
