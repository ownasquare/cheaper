#!/usr/bin/env python3
"""Counts-only census of the user's own text, and the ceiling a rule-based rewrite could reach.

WHY THIS EXISTS. The query-rewrite layer (cli/assets/gateway/app/query_rewrite.py) shortens the user's
own text blocks. The gateway ledger (`~/.cheaper/events`, read by scripts/traffic_analysis.py) holds
TOKENS, never content, so it cannot say how many user turns are over the 200-token floor or how much
of them a compressor could remove. The only local record of that text is the Claude Code transcript.
This script is the one reader of it, and it is built to be one that cannot leak:

  * It reads each line, keeps only (a) the user-role text blocks that are the user's own words and
    (b) the provider-reported usage of each assistant call. It never parses a `tool_result`.
  * It runs the real `query_rewrite.compress` on each block, keeps NUMBERS (sizes, a reason, which
    rule fired) and throws the text away. Nothing it prints or writes contains a prompt, a path, a
    file name or a session id. tests/test_rewrite_ceiling.py plants a sentinel in a fixture and
    fails if it ever appears in the output.

WHAT IT REPORTS
  census        how many user text blocks, how many reach the 200-token floor, split into main
                thread and sub-agent prompts (agent-written prose is user-role text on the wire)
  compression   how much `compress` removes from those blocks, by reason and by rule
  value         the lifetime saving of the applied blocks in fresh-input-token equivalents: the
                removed tokens at the 5-minute write rate once, plus the read rate for every later
                call of the same thread (the prefix is re-read each call, 99.4% of later calls per
                the ledger), and that as a share of the same threads' whole input spend
  break-even    what one induced prefix miss costs against the lifetime saving of one rewritten turn

Token counts are chars/4 estimates (`query_rewrite.est_tokens`); the spend side is provider-reported.
A thread is one transcript file. A record seen in two files (a resumed session copies its history)
is counted once.

Usage:
    python3 scripts/rewrite_ceiling.py [--root DIR ...] [--since-days N] [--max-files N]
                                       [--json-out FILE] [--summary]
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))

import query_rewrite as qr  # noqa: E402

READ, WRITE_5M, WRITE_1H = qr.READ_RATE, qr.WRITE_5M_RATE, qr.WRITE_1H_RATE
MISS_FACTOR = WRITE_5M - READ          # one prefix miss: re-write instead of re-read


def default_root():
    return os.path.join(os.path.expanduser("~"), ".claude", "projects")


def iter_files(roots, since_days=None, max_files=None):
    """Every *.jsonl under the project folders, newest first. Paths are never printed."""
    cutoff = time.time() - since_days * 86400 if since_days else None
    out = []
    for root in roots:
        try:
            projects = [p.path for p in os.scandir(root) if p.is_dir()]
        except OSError:
            continue
        for proj in projects:
            for dp, _dn, fn in os.walk(proj):
                for f in fn:
                    if f.endswith(".jsonl"):
                        p = os.path.join(dp, f)
                        try:
                            m = os.path.getmtime(p)
                        except OSError:
                            continue
                        if cutoff is None or m >= cutoff:
                            out.append((m, p))
    out.sort(reverse=True)
    paths = [p for _m, p in out]
    return paths[:max_files] if max_files else paths


def _h(s):
    return hashlib.blake2b(s.encode("utf-8", "replace"), digest_size=8).digest()


def _prompt_tokens(usage):
    """(fresh, read, write5m, write1h) from one assistant usage object, or None."""
    if not isinstance(usage, dict):
        return None

    def n(v):
        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0

    cc = usage.get("cache_creation") if isinstance(usage.get("cache_creation"), dict) else {}
    w5, w1 = n(cc.get("ephemeral_5m_input_tokens")), n(cc.get("ephemeral_1h_input_tokens"))
    tot_w = n(usage.get("cache_creation_input_tokens"))
    if w5 + w1 == 0 and tot_w:
        w5 = tot_w                       # no TTL split: billed as 5-minute
    return n(usage.get("input_tokens")), n(usage.get("cache_read_input_tokens")), w5, w1


class Census:
    def __init__(self):
        self.files = self.parse_errors = self.dup_records = 0
        self.calls = 0
        self.spend = 0.0                         # input spend, fresh-input-token equivalents
        self.blocks = collections.Counter()      # all / ge_floor, by thread kind
        self.human_tokens = collections.Counter()
        self.reasons = collections.Counter()
        self.reasons_by_kind = collections.Counter()
        self.invariant_rules = collections.Counter()
        self.rules = collections.Counter()
        self.before = collections.Counter()      # est tokens before / after, by kind, applied only
        self.after = collections.Counter()
        self.value = collections.Counter()       # lifetime value, by kind
        self.value_unchecked = collections.Counter()   # the same, for blocks the survival check refused
        self.unchecked_n = collections.Counter()
        self.unchecked_before = collections.Counter()
        self.unchecked_after = collections.Counter()
        self.applied = collections.Counter()
        self.prefix_sum = 0.0
        self.prefix_n = 0
        self.sizes = []                          # est tokens of each >= floor block
        self.saved_frac = []                     # saved fraction of each applied block
        self.later_calls = []
        self.seen_u = set()
        self.seen_m = set()

    def scan(self, path):
        self.files += 1
        calls, pending, blocks = 0, [], []
        try:
            fh = open(path, "rb")
        except OSError:
            return
        with fh:
            for raw in fh:
                is_a = b'"type":"assistant"' in raw
                is_u = (not is_a) and b'"type":"user"' in raw
                if not (is_a or is_u):
                    continue
                if is_u and (b'"tool_result"' in raw or b'"toolUseResult"' in raw):
                    continue                           # never parsed: file reads and command output
                try:
                    o = json.loads(raw)
                except ValueError:
                    self.parse_errors += 1
                    continue
                if not isinstance(o, dict):
                    continue
                m = o.get("message")
                if not isinstance(m, dict):
                    continue
                if is_a:
                    mid = m.get("id")
                    pt = _prompt_tokens(m.get("usage"))
                    if not isinstance(mid, str) or pt is None:
                        continue
                    k = _h(mid)
                    if k in self.seen_m:
                        self.dup_records += 1
                        continue
                    self.seen_m.add(k)
                    fresh, rd, w5, w1 = pt
                    calls += 1
                    self.calls += 1
                    self.spend += fresh + READ * rd + WRITE_5M * w5 + WRITE_1H * w1
                    prompt = fresh + rd + w5 + w1
                    for b in pending:
                        b["prefix"] = prompt
                    pending = []
                    continue
                if o.get("isMeta"):
                    continue
                uid = o.get("uuid")
                if isinstance(uid, str):
                    k = _h(uid)
                    if k in self.seen_u:
                        self.dup_records += 1
                        continue
                    self.seen_u.add(k)
                kind = "sub" if o.get("isSidechain") else "main"
                for _j, text in qr.user_text_blocks({"role": "user", "content": m.get("content")}):
                    self.blocks[kind + ".all"] += 1
                    self.human_tokens[kind + ".all"] += qr.est_tokens(len(text))
                    if len(text) < qr.MIN_CHARS:
                        continue
                    self.blocks[kind + ".ge_floor"] += 1
                    r = qr.compress(text)
                    label = r.reason + (":" + r.fact if r.fact else "")
                    self.reasons[label] += 1
                    self.reasons_by_kind[kind + " " + label] += 1
                    if r.reason == "invariant":
                        self.invariant_rules.update(r.rules)     # which rules were running when it failed
                    self.sizes.append(r.tokens_before)
                    self.human_tokens[kind + ".ge_floor"] += r.tokens_before
                    unchecked = False
                    if r.reason == "invariant":
                        # What the rules WOULD have removed with the survival check off: an upper
                        # bound on the compressor, not something that can ship.
                        r, unchecked = _without_checks(text), True
                        if not r.applied:
                            continue
                        self.unchecked_n[kind] += 1
                        self.unchecked_before[kind] += r.tokens_before
                        self.unchecked_after[kind] += r.tokens_after
                    elif not r.applied:
                        continue
                    else:
                        self.rules.update(r.rules)
                        self.applied[kind] += 1
                        self.before[kind] += r.tokens_before
                        self.after[kind] += r.tokens_after
                        self.saved_frac.append((r.tokens_before - r.tokens_after) / max(1, r.tokens_before))
                    b = {"kind": kind, "saved": r.tokens_before - r.tokens_after,
                         "calls_before": calls, "prefix": None, "unchecked": unchecked}
                    blocks.append(b)
                    pending.append(b)
        for b in blocks:
            later = calls - b["calls_before"]
            v = b["saved"] * (WRITE_5M + READ * later)
            if b["unchecked"]:
                self.value_unchecked[b["kind"]] += v
                continue
            self.later_calls.append(later)
            self.value[b["kind"]] += v
            if b["prefix"]:
                self.prefix_sum += b["prefix"]
                self.prefix_n += 1


def _without_checks(text):
    """`compress` with its survival check switched off, for the upper bound only."""
    real = qr._facts
    qr._facts = lambda _t: ()
    try:
        return qr.compress(text)
    finally:
        qr._facts = real


def _pct(vals, p):
    if not vals:
        return None
    s = sorted(vals)
    return s[max(0, min(len(s) - 1, math.ceil(p / 100.0 * len(s)) - 1))]


def _r(x, d=4):
    return None if x is None else round(x, d)


def report(c):
    n_applied = sum(c.applied.values())
    value = sum(c.value.values())
    mean_val = value / n_applied if n_applied else None
    mean_prefix = c.prefix_sum / c.prefix_n if c.prefix_n else None
    miss = MISS_FACTOR * mean_prefix if mean_prefix else None
    return {
        "method": "counts only; chars/4 token estimates; value in fresh-input-token equivalents",
        "rules_version": qr.VERSION, "floor_tokens": qr.MIN_TOKENS,
        "source": {"files": c.files, "parse_errors": c.parse_errors,
                   "duplicate_records_skipped": c.dup_records, "calls": c.calls},
        "census": {
            "text_blocks": {k: c.blocks[k] for k in sorted(c.blocks)},
            "text_tokens_est": {k: c.human_tokens[k] for k in sorted(c.human_tokens)},
            "ge_floor_block_tokens": {"p50": _pct(c.sizes, 50), "p90": _pct(c.sizes, 90),
                                      "p99": _pct(c.sizes, 99), "max": max(c.sizes) if c.sizes else None},
        },
        "compression": {
            "ge_floor_blocks": len(c.sizes), "applied_blocks": n_applied,
            "reasons": dict(c.reasons), "reasons_by_thread_kind": dict(c.reasons_by_kind),
            "rules_running_when_the_check_refused": dict(c.invariant_rules.most_common(15)),
            "tokens_before_applied": dict(c.before), "tokens_after_applied": dict(c.after),
            "saved_fraction_of_applied": {"p50": _r(_pct(c.saved_frac, 50)), "p90": _r(_pct(c.saved_frac, 90))},
            "saved_fraction_of_all_ge_floor_text": _r(
                (sum(c.before.values()) - sum(c.after.values())) / max(1, sum(
                    v for k, v in c.human_tokens.items() if k.endswith(".ge_floor")))),
            "rules": dict(c.rules.most_common(15)),
        },
        "value": {
            "lifetime_equiv_tokens": {k: round(v) for k, v in c.value.items()},
            "total_input_spend_equiv_tokens": round(c.spend),
            "share_of_input_spend": _r(value / c.spend if c.spend else None, 6),
            "later_calls_per_applied_block": {"p50": _pct(c.later_calls, 50), "p90": _pct(c.later_calls, 90)},
        },
        "unchecked_upper_bound": {
            "note": "blocks the survival check refused, compressed with it off: a ceiling on the rules, not shippable",
            "refused_blocks": sum(v for k, v in c.reasons.items() if k.startswith("invariant")),
            "would_save_blocks": dict(c.unchecked_n),
            "tokens_before": dict(c.unchecked_before), "tokens_after": dict(c.unchecked_after),
            "lifetime_equiv_tokens": {k: round(v) for k, v in c.value_unchecked.items()},
            "share_of_input_spend": _r(sum(c.value_unchecked.values()) / c.spend if c.spend else None, 6),
        },
        "break_even": {
            "mean_prefix_tokens_at_applied_blocks": _r(mean_prefix, 0),
            "one_prefix_miss_cost_equiv_tokens": _r(miss, 0),
            "mean_lifetime_value_per_applied_block": _r(mean_val, 1),
            "applied_blocks_cancelled_by_one_miss": _r(miss / mean_val if (miss and mean_val) else None, 0),
        },
    }


def render_summary(r):
    s, cen, cmp_, v, be = r["source"], r["census"], r["compression"], r["value"], r["break_even"]
    return "\n".join([
        "files %s, calls %s, parse errors %s, duplicate records skipped %s" % (
            s["files"], s["calls"], s["parse_errors"], s["duplicate_records_skipped"]),
        "user text blocks %s" % cen["text_blocks"],
        ">= floor: %s blocks; applied %s; reasons %s" % (
            cmp_["ge_floor_blocks"], cmp_["applied_blocks"], cmp_["reasons"]),
        "saved fraction: of applied blocks p50 %s p90 %s; of all >= floor text %s" % (
            cmp_["saved_fraction_of_applied"]["p50"], cmp_["saved_fraction_of_applied"]["p90"],
            cmp_["saved_fraction_of_all_ge_floor_text"]),
        "lifetime value %s equiv tokens = %s of input spend (%s)" % (
            sum(v["lifetime_equiv_tokens"].values()), v["share_of_input_spend"], v["total_input_spend_equiv_tokens"]),
        "unchecked upper bound: %s blocks refused by the check, %s would save, %s tokens -> %s, %s of input spend" % (
            r["unchecked_upper_bound"]["refused_blocks"], r["unchecked_upper_bound"]["would_save_blocks"],
            r["unchecked_upper_bound"]["tokens_before"], r["unchecked_upper_bound"]["tokens_after"],
            r["unchecked_upper_bound"]["share_of_input_spend"]),
        "one prefix miss ~ %s equiv tokens = %s applied blocks (mean value %s, mean prefix %s)" % (
            be["one_prefix_miss_cost_equiv_tokens"], be["applied_blocks_cancelled_by_one_miss"],
            be["mean_lifetime_value_per_applied_block"], be["mean_prefix_tokens_at_applied_blocks"]),
    ])


def analyze(roots=None, since_days=None, max_files=None):
    c = Census()
    for p in iter_files(roots or [default_root()], since_days, max_files):
        c.scan(p)
    return report(c)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", action="append", default=None)
    ap.add_argument("--since-days", type=int, default=None)
    ap.add_argument("--max-files", type=int, default=None)
    ap.add_argument("--json-out", default=None)
    ap.add_argument("--summary", action="store_true")
    a = ap.parse_args(argv)
    r = analyze(a.root, a.since_days, a.max_files)
    text = json.dumps(r, indent=2, sort_keys=True)
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
    print(render_summary(r) if a.summary else text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
