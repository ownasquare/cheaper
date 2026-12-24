#!/usr/bin/env python3
"""Sizes of tool_result blocks in Claude Code transcripts, for the nonllm_compress layer.

THIS IS A SANITIZER. It reads raw session JSONL (which holds tool output, so it may hold
anything) and emits ONLY counts, sizes and tool names. It keeps no text: a result's content
is measured with len() and dropped in the same expression; a tool input is reduced to a
digest to compare two calls; no path, session id, prompt or model output is stored or printed.
With --shorten the result text is held in memory for the length of ONE call to the layer's
text rules and only the two lengths survive. The test file plants canaries in every text
field and asserts none reaches the report, with and without --shorten.

QUESTION. Before building a layer that shortens large tool results, how much of what the
provider is billed for IS a large tool result, by tool? Each API call re-sends the whole
history, so a result added early is counted again on every later call; the share is taken
over calls, not over results.

WHAT IT CAN AND CANNOT SAY
  * sizes are CHARACTERS; tokens are chars / --chars-per-token (default 4.0, an estimate that
    under-counts code and logs, so it errs LOW for a saving).
  * the transcript keeps the ORIGINAL tool output. Claude Code may clear old results before it
    calls the API, so history_share is an UPPER bound on what the provider billed. Per call the
    history is capped at that call's reported prompt size.
  * a transcript cannot show whether the layer's model (the thinking prefix check) applies; it
    reports calls per model so the reader can classify them.
  * `reissue` is a PROXY for a model asking again: a later tool_use with the same name and
    input digest as an earlier one that had a large result. A legitimate re-run counts too.

Usage:  python3 scripts/tool_result_share.py [--root DIR] [--since-days N] [--max-files N]
                                             [--min-chars N] [--chars-per-token X]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from collections import defaultdict

DEFAULT_ROOT = os.path.expanduser("~/.claude/projects")
_MODEL_OK = re.compile(r"^claude-[a-z0-9.\-]{1,40}(?:\[1m\])?$")
KNOWN_TOOLS = frozenset({
    "Bash", "BashOutput", "KillShell", "Read", "Edit", "MultiEdit", "Write", "NotebookEdit", "Grep", "Glob",
    "LS", "WebFetch", "WebSearch", "Task", "Agent", "TodoWrite", "Skill", "ToolSearch", "Monitor",
    "AskUserQuestion", "SendMessage", "TaskStop", "TaskOutput", "CronCreate", "CronDelete", "CronList",
    "ListAgents", "ExitPlanMode", "EnterPlanMode", "EnterWorktree", "ExitWorktree", "StructuredOutput",
    "SubagentHandback", "ReadNotifications", "PushNotification", "RemoteTrigger", "ScheduleWakeup"})


def _name(n) -> str:
    """A tool name is echoed only when it is a known built-in; an MCP tool collapses to 'mcp'
    and anything else to 'other', so a name can never carry a stray string into the report."""
    if not isinstance(n, str):
        return "other"
    if n in KNOWN_TOOLS:
        return n
    return "mcp" if n.startswith("mcp__") else "other"


def result_chars(content) -> tuple[int, bool]:
    """(characters of text, has a non-text block). The text itself is never kept."""
    if isinstance(content, str):
        return len(content), False
    if not isinstance(content, list):
        return 0, False
    n, odd = 0, False
    for b in content:
        if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
            n += len(b["text"])
        else:
            odd = True
    return n, odd


def _digest(obj) -> str:
    s = json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.blake2b(s.encode("utf-8", "replace"), digest_size=6).hexdigest()


def _tok(usage: dict) -> int:
    u = usage if isinstance(usage, dict) else {}
    return sum(int(u.get(k) or 0) for k in
               ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
               if isinstance(u.get(k), int) and not isinstance(u.get(k), bool))


def new_agg() -> dict:
    return {"files": 0, "files_failed": 0, "lines": 0, "calls": 0, "prompt_tokens": 0,
            "history_large_tokens": 0,
            "chars_saved": 0, "history_saved_tokens": 0,
            "results": 0, "results_large": 0, "chars_all": 0, "chars_large": 0,
            "by_tool": defaultdict(lambda: defaultdict(float)),
            "by_model": defaultdict(lambda: defaultdict(float))}


def _joined_text(content):
    """The result's text, for one transient use. Never stored: the caller takes len() of what a
    shortener returns and drops both strings in the same statement."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b["text"] for b in content
                         if isinstance(b, dict) and isinstance(b.get("text"), str))
    return ""


def shortener():
    """The layer's own text shortener and full-fidelity list, imported lazily (--shorten only)."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "..", "cli", "assets", "gateway", "app"))
    import nonllm_compress
    import nonllm_text
    return nonllm_text.compress_text, frozenset(nonllm_compress.FULL_FIDELITY)


def scan_file(path: str, agg: dict, *, min_chars: int, cpt: float, shorten=None) -> None:
    uses: dict = {}           # tool_use id -> (name, digest)
    seen_calls: set = set()
    large_hist: list = []     # (tool, est tokens, digest key) of large results so far
    large_key: dict = {}      # (name, digest) -> index into large_hist, not yet re-issued
    thinking = False
    agg["files"] += 1
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            agg["lines"] += 1
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict):
                continue
            if o.get("isCompactSummary") or o.get("subtype") == "compact_boundary":
                large_hist, large_key, thinking = [], {}, False
                continue
            m = o.get("message")
            if not isinstance(m, dict):
                continue
            c = m.get("content")
            blocks = c if isinstance(c, list) else []
            if o.get("type") == "assistant":
                for b in blocks:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") in ("thinking", "redacted_thinking"):
                        thinking = True
                    if b.get("type") == "tool_use":
                        nm, dg = _name(b.get("name")), _digest(b.get("input"))
                        if isinstance(b.get("id"), str):
                            uses[b["id"]] = (nm, dg)
                        if (nm, dg) in large_key:        # asked again after a large result
                            agg["by_tool"][nm]["reissued"] += 1
                            large_key.pop((nm, dg))
                mid = m.get("id")
                if isinstance(mid, str) and mid and mid not in seen_calls and isinstance(m.get("usage"), dict):
                    seen_calls.add(mid)
                    p = _tok(m["usage"])
                    if p <= 0:
                        continue
                    h = sum(t for _, t, _s in large_hist)
                    hs = sum(s for _, _t, s in large_hist)
                    f = min(1.0, p / h) if h else 0.0
                    agg["calls"] += 1
                    agg["prompt_tokens"] += p
                    agg["history_large_tokens"] += h * f
                    agg["history_saved_tokens"] += hs * f
                    mod = str(m.get("model") or "unknown")[:48]
                    mod = mod if _MODEL_OK.match(mod) else "other"
                    bm = agg["by_model"][mod]
                    bm["calls"] += 1
                    bm["prompt_tokens"] += p
                    bm["history_large_tokens"] += h * f
                    bm["calls_with_thinking_in_history"] += 1 if thinking else 0
                    for tool, t, s in large_hist:
                        agg["by_tool"][tool]["history_large_tokens"] += t * f
                        if s:
                            agg["by_tool"][tool]["history_saved_tokens"] += s * f
            elif o.get("type") == "user":
                for b in blocks:
                    if not (isinstance(b, dict) and b.get("type") == "tool_result"):
                        continue
                    n, odd = result_chars(b.get("content"))
                    tu = b.get("tool_use_id")
                    nm, dg = uses.get(tu, ("unknown", None)) if isinstance(tu, str) else ("unknown", None)
                    t = agg["by_tool"][nm]
                    t["results"] += 1
                    t["chars"] += n
                    agg["results"] += 1
                    agg["chars_all"] += n
                    if n >= min_chars and not odd:
                        est = n / cpt
                        t["results_large"] += 1
                        t["chars_large"] += n
                        agg["results_large"] += 1
                        agg["chars_large"] += n
                        saved = 0
                        if shorten is not None and nm not in shorten[1] and not b.get("is_error"):
                            txt = _joined_text(b.get("content"))
                            out = shorten[0](txt)
                            saved = (len(txt) - len(out)) if out else 0
                            del txt, out                  # dropped here; only the length survives
                        t["chars_saved"] += saved
                        agg["chars_saved"] += saved
                        large_hist.append((nm, est, saved / cpt))
                        if dg:
                            large_key[(nm, dg)] = len(large_hist) - 1


def find_files(root: str, since_days: float, max_files: int) -> list:
    cutoff = time.time() - since_days * 86400
    out = []
    for d, dirs, files in os.walk(root):
        if d[len(root):].count(os.sep) >= 5:
            dirs[:] = []                       # do not descend any further
            continue
        for f in files:
            if f.endswith(".jsonl"):
                p = os.path.join(d, f)
                try:
                    st = os.stat(p)
                except OSError:
                    continue
                if st.st_mtime >= cutoff:
                    out.append((st.st_mtime, p))
    out.sort(reverse=True)
    return [p for _, p in out[:max_files]]


def report(agg: dict, cpt: float) -> dict:
    P = agg["prompt_tokens"] or 0
    tools = {}
    for k, v in agg["by_tool"].items():
        tools[k] = {kk: round(vv, 1) for kk, vv in v.items()}
        if v.get("results_large"):
            tools[k]["reissue_rate_of_large"] = round(v.get("reissued", 0) / v["results_large"], 4)
    return {"files": agg["files"], "files_failed": agg["files_failed"], "lines": agg["lines"],
            "calls": agg["calls"],
            "chars_per_token": cpt, "prompt_tokens": P,
            "history_large_tokens_upper_bound": round(agg["history_large_tokens"]),
            "history_share_upper_bound": round(agg["history_large_tokens"] / P, 4) if P else None,
            "chars_saved_by_layer_text_rules": agg["chars_saved"],
            "history_saved_tokens_upper_bound": round(agg["history_saved_tokens"]),
            "history_saved_share_upper_bound": round(agg["history_saved_tokens"] / P, 4) if P else None,
            "results": agg["results"], "results_large": agg["results_large"],
            "chars_all": agg["chars_all"], "chars_large": agg["chars_large"],
            "large_char_share": round(agg["chars_large"] / agg["chars_all"], 4) if agg["chars_all"] else None,
            "by_tool": dict(sorted(tools.items(), key=lambda kv: -kv[1].get("history_large_tokens", 0))),
            "by_model": {k: {kk: round(vv) for kk, vv in v.items()} for k, v in agg["by_model"].items()}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", default=DEFAULT_ROOT)
    ap.add_argument("--since-days", type=float, default=14)
    ap.add_argument("--max-files", type=int, default=300)
    ap.add_argument("--min-chars", type=int, default=4000)
    ap.add_argument("--chars-per-token", type=float, default=4.0)
    ap.add_argument("--shorten", action="store_true",
                    help="also run the nonllm_compress text rules on each large result, in memory, "
                         "and report only how many characters they would remove")
    a = ap.parse_args(argv)
    agg = new_agg()
    sh = shortener() if a.shorten else None
    for p in find_files(a.root, a.since_days, a.max_files):
        try:
            scan_file(p, agg, min_chars=a.min_chars, cpt=a.chars_per_token, shorten=sh)
        except (OSError, ValueError, TypeError, RecursionError, MemoryError):
            agg["files_failed"] += 1           # counted; the error text (it names a path) is dropped
    json.dump(report(agg, a.chars_per_token), sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
