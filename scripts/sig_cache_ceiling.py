#!/usr/bin/env python3
"""Ceiling measurement for the `sig_cache` layer (array-truncation set, spec section 2).

Question: inside ONE request, how often does the same Python function head occur twice, what share of the
request is that, and how much of it could be rewritten without risking the exact-match edit hazard?

Inputs are this repository's own tracked Python files and real `git` output (`git grep`, `git show`,
`git log -p`). No session transcript and no harness history is read (survey section 5). The request
"scenarios" are CONSTRUCTED from those real outputs in the shapes the harness tools print them, so
every number is a ceiling on fixtures, never a measurement of traffic.

Run from the repository root:  python3 scripts/sig_cache_ceiling.py [--json]
Stdlib only. Read-only: it runs `git` and writes nothing.
"""

from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import textwrap
import time
from collections import Counter, defaultdict

# --- the estimators -----------------------------------------------------------------------------
# layer_kit.est_tokens is 3.5 chars/token and is documented as deliberately HIGH. For a SAVING the
# conservative direction is the other one, so both are reported: HI counts more tokens per char
# (more saving), LO counts fewer. The truth is between them; no tokenizer exists in the gateway.
CPT_HI, CPT_LO = 3.5, 4.5


def tok_hi(s: str) -> int:
    return int(len(s) / CPT_HI) + 1


def tok_lo(s: str) -> int:
    return int(len(s) / CPT_LO) + 1


# The pointer that replaces a LATER occurrence. It must be plain text the model reads (no provider
# accepts a block by reference), name the function so a reader can find the head above, and say
# why. This is the literal text whose size is charged, not a guess at its size.
def pointer_for(name: str) -> str:
    return f"def {name}(...)  # signature as above"


LEGEND = "Note: a `# signature as above` line repeats the identical def line shown earlier in this conversation."

HEAD_RE = re.compile(r"^[ \t]*(?:async[ \t]+)?def[ \t]+([A-Za-z_]\w*)[ \t]*\(")
MAX_HEAD_LINES = 12


def run(*argv: str) -> str:
    return subprocess.run(argv, check=True, capture_output=True, text=True).stdout


# --- the head scanner (what a layer would do to a block) ------------------------------------------


def scan_heads(text: str) -> list[dict]:
    """Complete Python function heads in `text` (raw source lines, prefixes already stripped).

    A head is complete when `head + body` parses. That rejects the truncated heads git prints in a hunk
    header and a read that stops mid-signature. Returns name, the physical line span, the verbatim text,
    a whitespace-normalised text key and a semantic (AST) key."""
    lines = text.split("\n")
    out: list[dict] = []
    i = 0
    while i < len(lines):
        m = HEAD_RE.match(lines[i])
        if not m:
            i += 1
            continue
        found = None
        for k in range(1, MAX_HEAD_LINES + 1):
            cand = "\n".join(lines[i:i + k])
            try:
                tree = ast.parse(textwrap.dedent(cand) + "\n    pass\n")
            except SyntaxError:
                continue
            fn = tree.body[0] if tree.body else None
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                found = (k, cand, fn)
            break
        if found:
            k, cand, fn = found
            body_free = textwrap.dedent(cand)
            out.append({
                "name": fn.name, "lines": k, "text": cand,
                "tkey": " ".join(body_free.split()),
                "akey": (fn.name, ast.dump(fn.args), ast.dump(fn.returns) if fn.returns else "",
                         isinstance(fn, ast.AsyncFunctionDef)),
            })
            i += k
        else:
            i += 1
    return out


# --- the tool-result shapes (modelled on what the harness prints) --------------------------------


def fmt_read(path: str, src: str) -> str:
    """`cat -n` style: right-aligned line number, an arrow, the line."""
    return "\n".join(f"{n:>6}\u2192{ln}" for n, ln in enumerate(src.split("\n"), 1))


def strip_read(block: str) -> str:
    return "\n".join(re.sub(r"^\s*\d+[\u2192\t]", "", ln, count=1) for ln in block.split("\n"))


def strip_grep(block: str) -> str:
    return "\n".join(re.sub(r"^[^:\n]+:\d+:", "", ln, count=1) for ln in block.split("\n"))


def strip_diff(block: str) -> str:
    out = []
    for ln in block.split("\n"):
        if ln.startswith(("@@", "diff ", "index ", "--- ", "+++ ", "commit ", "new file", "deleted file")):
            continue
        if ln[:1] in (" ", "+", "-"):
            out.append(ln[1:])
        else:
            out.append(ln)
    return "\n".join(out)


STRIP = {"read": strip_read, "grep": strip_grep, "diff": strip_diff}

# Which tool class a block comes from, and whether its text can be the BASIS OF AN EDIT. A harness edits by
# exact string match on text the model copied from a result; a shortened copy no longer matches. These are
# the classes this fixture set contains. `edit_basis` is a property of the tool class, decided in the doc,
# not measured here.
TOOL = {"read": ("Read", True), "grep": ("Grep", True), "diff": ("Bash:git diff|show|log -p", True)}


# --- scenario builders (constructed from real repo output) ---------------------------------------


def files() -> list[str]:
    return run("git", "ls-files", "*.py").split()


def blob(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def grep_defs(path: str) -> str:
    return run("git", "grep", "-n", "-E", r"^\s*(async )?def ", "--", path)


def show(sha: str, path: str) -> str:
    return run("git", "show", "--format=", "-U3", sha, "--", path)


def logp(path: str, n: int) -> str:
    return run("git", "log", f"-{n}", "-p", "--format=commit %h", "-U3", "--", path)


def build_scenarios() -> dict[str, list[tuple[str, str]]]:
    app = "cli/assets/gateway/app/"
    mods = [app + m for m in ("layers.py", "cache_prefix.py", "more_layers.py", "layer_kit.py", "hoist.py",
                              "delta_context.py", "output_budget.py", "prefetch.py")]
    sc: dict[str, list[tuple[str, str]]] = {}
    sc["S1 read two files, then grep their defs"] = [
        ("read", fmt_read(mods[0], blob(mods[0]))), ("read", fmt_read(mods[1], blob(mods[1]))),
        ("grep", grep_defs(mods[0])), ("grep", grep_defs(mods[1]))]
    sc["S2 read, edit, read again (whole file twice)"] = [
        ("read", fmt_read(mods[2], blob(mods[2]))), ("read", fmt_read(mods[2], blob(mods[2])))]
    sc["S3 read a file, then three diffs of it"] = [("read", fmt_read(mods[2], blob(mods[2])))]
    try:
        shas = run("git", "log", "-6", "--format=%h", "--", mods[2]).split()
        sc["S3 read a file, then three diffs of it"] += [("diff", show(s, mods[2])) for s in shas[:3]]
    except subprocess.CalledProcessError:
        pass
    sc["S4 log -p of one module (one block)"] = [("diff", logp(mods[1], 6))]
    s5: list[tuple[str, str]] = [("read", fmt_read(m, blob(m))) for m in mods]
    s5 += [("grep", grep_defs(m)) for m in mods[:3]]
    s5 += [("diff", logp(mods[0], 3)), ("diff", logp(mods[2], 3))]
    sc["S5 an 8-file session: 8 reads, 3 def greps, 2 log -p"] = s5
    return sc


# --- the measurement ------------------------------------------------------------------------------


def measure(blocks: list[tuple[str, str]]) -> dict:
    """First occurrence stays full; every later occurrence of the same head is a pointer. Occurrence order is
    the order in the request (prefix-causal: a block's result depends only on blocks before it)."""
    t_start = time.perf_counter()
    total_hi = sum(tok_hi(b) for _, b in blocks)
    total_lo = sum(tok_lo(b) for _, b in blocks)
    seen_t: set = set()
    seen_a: set = set()
    n_heads = n_rep_t = n_rep_a = 0
    gross_hi = gross_lo = ptr_hi = ptr_lo = 0
    net_hi = net_lo = 0
    min_net_hi = 0      # the same repeats with the SMALLEST pointer that still names the function: `def f(…)`
    lift_hi = 0
    multi_line_rep = 0
    by_tool: dict[str, list[int]] = defaultdict(lambda: [0, 0])  # tool -> [repeats, net_lo]
    for kind, block in blocks:
        for h in scan_heads(STRIP[kind](block)):
            n_heads += 1
            t_rep = h["tkey"] in seen_t
            a_rep = h["akey"] in seen_a
            if t_rep:
                n_rep_t += 1
                p = pointer_for(h["name"])
                g_hi, g_lo = tok_hi(h["text"]), tok_lo(h["text"])
                gross_hi += g_hi
                gross_lo += g_lo
                ptr_hi += tok_hi(p)
                ptr_lo += tok_lo(p)
                n_hi, n_lo = max(g_hi - tok_hi(p), 0), max(g_lo - tok_lo(p), 0)
                net_hi += n_hi
                net_lo += n_lo
                min_net_hi += max(g_hi - tok_hi(f"def {h['name']}(\u2026)"), 0)
                if h["lines"] > 1:
                    multi_line_rep += 1
                by_tool[TOOL[kind][0]][0] += 1
                by_tool[TOOL[kind][0]][1] += n_lo
            if a_rep and not t_rep:
                n_rep_a += 1
                lift_hi += tok_hi(h["text"])
            seen_t.add(h["tkey"])
            seen_a.add(h["akey"])
    legend_hi, legend_lo = tok_hi(LEGEND), tok_lo(LEGEND)
    net_after_legend_lo = net_lo - legend_lo if net_lo else 0
    net_after_legend_hi = net_hi - legend_hi if net_hi else 0
    return {
        "blocks": len(blocks), "measure_ms": round((time.perf_counter() - t_start) * 1000, 1), "tokens_hi": total_hi, "tokens_lo": total_lo, "heads": n_heads,
        "repeat_heads_text": n_rep_t, "repeat_heads_ast_only": n_rep_a, "multi_line_repeats": multi_line_rep,
        "gross_hi": gross_hi, "gross_lo": gross_lo, "pointer_hi": ptr_hi, "pointer_lo": ptr_lo,
        "net_hi": net_hi, "net_lo": net_lo, "min_pointer_net_hi": min_net_hi,
        "legend_hi": legend_hi, "legend_lo": legend_lo,
        "net_after_legend_hi": net_after_legend_hi, "net_after_legend_lo": net_after_legend_lo,
        "net_share_hi_pct": round(100 * net_after_legend_hi / total_hi, 3) if total_hi else 0.0,
        "net_share_lo_pct": round(100 * net_after_legend_lo / total_lo, 3) if total_lo else 0.0,
        "ast_only_lift_tokens_hi": lift_hi,
        "by_tool_repeats_and_net_lo": {k: v for k, v in by_tool.items()},
    }


def corpus() -> dict:
    """Every tracked Python file as one request: the loosest possible bound on repetition."""
    all_heads = []
    total_hi = total_lo = 0
    per_file_rep_tokens_lo = 0
    multi_line = 0
    for f in files():
        src = blob(f)
        total_hi += tok_hi(src)
        total_lo += tok_lo(src)
        seen = set()
        for h in scan_heads(src):
            all_heads.append(h)
            if h["lines"] > 1:
                multi_line += 1
            if h["tkey"] in seen:
                per_file_rep_tokens_lo += tok_lo(h["text"])
            seen.add(h["tkey"])
    cnt = Counter(h["tkey"] for h in all_heads)
    head_tokens_lo = sum(tok_lo(h["text"]) for h in all_heads)
    rep_lo = sum(tok_lo(h["text"]) for h in all_heads) - sum(
        tok_lo(next(h for h in all_heads if h["tkey"] == k)["text"]) for k in cnt)
    return {
        "files": len(files()), "tokens_hi": total_hi, "tokens_lo": total_lo, "heads": len(all_heads),
        "distinct_heads": len(cnt), "multi_line_heads": multi_line,
        "head_tokens_lo": head_tokens_lo,
        "head_share_of_source_lo_pct": round(100 * head_tokens_lo / total_lo, 2),
        "repeat_head_tokens_lo_all_one_request": rep_lo,
        "repeat_head_share_lo_pct": round(100 * rep_lo / total_lo, 3),
        "repeat_head_tokens_lo_within_a_file": per_file_rep_tokens_lo,
        "top_repeated_heads": [(k[:70], n) for k, n in cnt.most_common(6) if n > 1],
    }


def main() -> int:
    out = {"corpus": corpus(), "scenarios": {}}
    for name, blocks in build_scenarios().items():
        out["scenarios"][name] = measure(blocks)
    if "--json" in sys.argv:
        print(json.dumps(out, indent=2, sort_keys=True))
        return 0
    c = out["corpus"]
    print("CORPUS (all tracked .py as one request; the loosest bound)")
    for k, v in c.items():
        print(f"  {k}: {v}")
    print("\nSCENARIOS (constructed from real git output)")
    for name, m in out["scenarios"].items():
        print(f"\n{name}")
        for k, v in m.items():
            print(f"  {k}: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
