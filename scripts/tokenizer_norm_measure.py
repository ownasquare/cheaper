#!/usr/bin/env python3
"""Offline measurement for `tokenizer_norm`: how many characters, bytes and (optionally) provider tokens each
whitespace rule removes from real text samples.

READ-ONLY and OFFLINE. It never runs inside the gateway. It reads the sample files you name, applies each rule
alone and all applicable rules together through the gateway's own `tokenizer_norm.normalize`, and prints one
table. It writes nothing, approves nothing, and prints no sample text.

TOKEN COUNTS
    --counter chars       (default) characters and UTF-8 bytes only. No key, no network. This is a ceiling on
                          what a rule could remove, not a token count.
    --counter anthropic   the provider's own `POST /v1/messages/count_tokens` for the before and the after of
                          every changed sample, on the model you name. Free per the docs ("Token counting is free
                          to use"), rate limited, and itself "an estimate". The key is read from
                          ANTHROPIC_API_KEY and is never printed. Counts differ by model generation (Claude 4.7 and
                          later use a newer tokenizer), so run it once per model you use.

WHAT TO DO WITH THE RESULT
    A rule is worth approving for a tokenizer id only if the counted tokens went DOWN over at least
    --min-samples changed samples and no sample got worse. The script prints the allowlist entry it would suggest.
    The owner decides and edits `cli/assets/gateway/app/tokenizer_norm_approved.json` by hand.

Usage:
    python3 scripts/tokenizer_norm_measure.py [--glob '*.md'] [--max-files N] [--json] <FILE-OR-DIR> ...
    ANTHROPIC_API_KEY=... python3 scripts/tokenizer_norm_measure.py --counter anthropic --model <MODEL-ID> <DIR>
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Callable, Iterable, Optional

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli", "assets", "gateway", "app"))

import tokenizer_norm as tn  # noqa: E402

API_VERSION = "2026-10-21"            # the version the token-counting docs page shows
DEFAULT_MIN_SAMPLES = 30
DEFAULT_MAX_CALLS = 4000


def read_samples(paths: Iterable[str], pattern: str = "*", max_files: int = 500) -> list:
    """Text of each readable UTF-8 file under `paths` (a file, or a directory searched recursively). Unreadable and
    non-text files are skipped. Never raises."""
    out: list = []
    for p in paths:
        names: list = []
        if os.path.isdir(p):
            for root, dirs, files in os.walk(p):
                dirs[:] = sorted(d for d in dirs if not d.startswith("."))
                names.extend(os.path.join(root, f) for f in sorted(files) if fnmatch.fnmatch(f, pattern))
        elif os.path.isfile(p):
            names.append(p)
        for n in names:
            if len(out) >= max_files:
                return out
            try:
                with open(n, encoding="utf-8") as fh:
                    text = fh.read()
            except (OSError, UnicodeDecodeError):
                continue
            if text.strip():
                out.append(text)
    return out


def variants() -> list:
    """(label, rules): every applicable rule alone, then all applicable together, then everything the shadow run counts."""
    v = [(r, (r,)) for r in tn.APPLICABLE]
    v.append(("all_applicable", tn.APPLICABLE))
    v.append(("all_candidates", tn.RULE_NAMES))
    return v


def measure(samples: list, count: Optional[Callable[[str], int]] = None, *, min_samples: int = DEFAULT_MIN_SAMPLES,
            max_calls: int = DEFAULT_MAX_CALLS) -> dict:
    """The report. `count(text) -> int` is the token counter, or None for characters and bytes only. Every figure is a
    sum over samples; `worse` is the number of samples whose counted tokens went UP."""
    rows: dict = {}
    calls = 0
    before_cache: dict = {}
    for label, rules in variants():
        row = {"rules": list(rules), "samples": len(samples), "changed": 0, "chars_removed": 0, "bytes_removed": 0,
               "tokens_before": None, "tokens_after": None, "tokens_delta": None, "worse": None,
               "counted": 0, "stopped": ""}
        if count is not None:
            row.update(tokens_before=0, tokens_after=0, tokens_delta=0, worse=0)
        for i, text in enumerate(samples):
            r = tn.normalize(text, rules)
            if not r.changed:
                continue
            row["changed"] += 1
            row["chars_removed"] += r.chars_removed
            row["bytes_removed"] += r.bytes_removed
            if count is None:
                continue
            if calls + (1 if i in before_cache else 2) > max_calls:
                row["stopped"] = "max_calls"
                break
            try:
                if i not in before_cache:
                    before_cache[i] = count(text)
                    calls += 1
                after = count(r.out)
                calls += 1
            except Exception as exc:                      # a failed call stops this variant, with the reason
                row["stopped"] = "error:" + type(exc).__name__
                break
            b = before_cache[i]
            row["counted"] += 1
            row["tokens_before"] += b
            row["tokens_after"] += after
            row["tokens_delta"] += after - b
            row["worse"] += int(after > b)
        rows[label] = row
    suggest = []
    if count is not None:
        for r in tn.APPLICABLE:
            row = rows[r]
            if (not row["stopped"] and row["counted"] >= min_samples and row["tokens_delta"] < 0
                    and row["worse"] == 0):
                suggest.append(r)
    return {"samples": len(samples), "calls": calls, "min_samples": min_samples, "rows": rows,
            "suggest": suggest, "counter": "provider" if count is not None else "chars"}


def anthropic_counter(model: str, key: str, base_url: str = "https://api.anthropic.com",
                      version: str = API_VERSION, timeout: float = 30.0) -> Callable[[str], int]:
    """`count(text)` through the provider's own endpoint. Raises on any HTTP or shape problem; never echoes the key."""
    url = base_url.rstrip("/") + "/v1/messages/count_tokens"

    def count(text: str) -> int:
        payload = json.dumps({"model": model, "messages": [{"role": "user", "content": text}]}).encode("utf-8")
        req = urllib.request.Request(url, data=payload, method="POST", headers={
            "content-type": "application/json", "x-api-key": key, "anthropic-version": version})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                doc = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise RuntimeError("count_tokens HTTP %d" % e.code) from None
        n = doc.get("input_tokens") if isinstance(doc, dict) else None
        if not isinstance(n, int) or isinstance(n, bool):
            raise RuntimeError("count_tokens returned no input_tokens")
        return n

    return count


def render(report: dict, tokenizer: str) -> str:
    lines = ["tokenizer_norm measurement: %d samples, counter=%s%s" % (
        report["samples"], report["counter"], (", %d count_tokens calls" % report["calls"]) if report["calls"] else ""),
        "", "| variant | changed | chars removed | bytes removed | tokens before | tokens after | delta | worse |",
        "|---|---|---|---|---|---|---|---|"]
    for label, r in report["rows"].items():
        t = (lambda v: "-" if v is None else str(v))
        lines.append("| %s | %d | %d | %d | %s | %s | %s | %s |%s" % (
            label, r["changed"], r["chars_removed"], r["bytes_removed"], t(r["tokens_before"]), t(r["tokens_after"]),
            t(r["tokens_delta"]), t(r["worse"]), (" " + r["stopped"]) if r["stopped"] else ""))
    lines.append("")
    if report["counter"] == "chars":
        lines.append("Characters and bytes only: a ceiling on what a rule could remove, NOT a token count. Nothing to approve.")
    elif report["suggest"]:
        lines.append("Suggested allowlist entry (the owner decides; this script writes nothing):")
        lines.append(json.dumps({tokenizer: report["suggest"]}))
    else:
        lines.append("No rule cleared the bar (tokens down, no sample worse, at least %d changed samples). Approve nothing." %
                     report["min_samples"])
    return "\n".join(lines)


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--glob", default="*")
    ap.add_argument("--max-files", type=int, default=500)
    ap.add_argument("--counter", choices=("chars", "anthropic"), default="chars")
    ap.add_argument("--model", default="")
    ap.add_argument("--min-samples", type=int, default=DEFAULT_MIN_SAMPLES)
    ap.add_argument("--max-calls", type=int, default=DEFAULT_MAX_CALLS)
    ap.add_argument("--base-url", default=os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    count = None
    tid = "anthropic:unknown"
    if a.counter == "anthropic":
        key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not a.model or not key:
            print("--counter anthropic needs --model and ANTHROPIC_API_KEY in the environment", file=sys.stderr)
            return 2
        tid = tn.tokenizer_id("anthropic", a.model)
        if tid == "anthropic:unknown":
            print("cannot place that model id on a tokenizer; nothing could be approved for it", file=sys.stderr)
            return 2
        count = anthropic_counter(a.model, key, a.base_url)
    samples = read_samples(a.paths, a.glob, a.max_files)
    if not samples:
        print("no readable text samples under the given paths", file=sys.stderr)
        return 2
    report = measure(samples, count, min_samples=a.min_samples, max_calls=a.max_calls)
    report["tokenizer"] = tid
    print(json.dumps(report, indent=2, sort_keys=True) if a.json else render(report, tid))
    return 0


if __name__ == "__main__":
    sys.exit(main())
