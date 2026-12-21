#!/usr/bin/env python3
"""Mutation check for `block_merge`: break one line the tests read, run the named tests, expect them red.

    python3 scripts/block_merge_mutation_check.py

Heavy (one pytest run per mutant): start it through heavy-run, never bare. Each mutant is applied to a COPY of the gateway
(app/ and tests/) in a temp folder, so the working tree is never touched. A control run with no mutation must be green
first, and each mutant's replacement must match exactly once, or the run stops (a mutant that changed nothing proves nothing).
Exit 0 only when the control is green and every mutant is killed by at least one of the tests named for it.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile

GATEWAY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli", "assets", "gateway")
SRC = "app/block_merge.py"

# (name, old, new, tests expected to go red: any one of them is enough)
MUTANTS = [
    ("cpl is one short", "            lo = mid\n        else:\n            hi = mid\n    return lo\n",
     "            lo = mid\n        else:\n            hi = mid\n    return lo - 1\n", ["test_two_blocks_with_a_long_shared_opening"]),
    ("label cost not charged", "(_p_tokens(prefix_chars) - LABEL_TOK)", "(_p_tokens(prefix_chars))",
     ["test_the_forty_token_floor", "test_the_label_is_charged"]),
    ("floor is exclusive", "if net >= MIN_NET_TOKENS:", "if net > MIN_NET_TOKENS:", ["test_the_forty_token_floor"]),
    ("prefix not cut at a line", "    return q + 1 if q >= 0 else 0\n", "    return upto\n",
     ["test_the_opening_is_cut_at_a_line_break"]),
    ("extra keys allowed", ' or not set(b) <= _PLAIN_KEYS:', ':', ["test_a_block_with_citations_or_extra_keys"]),
    ("cache_control not plain", '_PLAIN_KEYS = frozenset({"type", "text", "cache_control"})',
     '_PLAIN_KEYS = frozenset({"type", "text"})', ["test_cache_control_is_ignored"]),
    ("label lookalike planned", " or LABEL_RE.match(t):", ":", ["test_a_block_that_already_looks_like_the_label"]),
    ("tool results claimable", 'CLAIMABLE = ("user_text",)', 'CLAIMABLE = ("user_text", "tool_result_pair")',
     ["test_adjacent_tool_results_are_counted_apart"]),
    ("thinking ignored", "thinking = thinking or any(", "thinking = False and any(",
     ["test_a_thinking_block_in_history_blocks_the_claim"]),
    ("run keeps growing as net falls", " or _net(n + 1, p2) < net:", ":", ["test_a_run_grows_while_the_net_does_not_fall"]),
    ("a copy is returned", "        return body, plan\n    except Exception:", "        return dict(body), plan\n    except Exception:",
     ["test_the_request_is_never_changed_in_shadow_and_on_is_clamped"]),
    ("blocked request still claims", "plan.est_net_tokens > 0 else None", "plan.would_net_tokens > 0 else None",
     ["test_an_unclaimable_request_logs_a_skip"]),
    ("kill switch ignored", "m = lk.layer_mode(LAYER, headers, env) if mode is None else", "m = 'shadow' if mode is None else",
     ["test_default_is_off", "test_the_global_kill_switch_wins", "test_the_per_request_header_kills_only"]),
    ("memo unbounded", "while len(self._d) > self.cap:", "while len(self._d) > self.cap * 1000:", ["test_the_memo_is_bounded"]),
    ("pairs not counted", "            pairs += 1\n            counted = i\n", "            counted = i\n",
     ["test_unrelated_blocks_are_left_separate"]),
    ("a rescan counts a pair twice", "        if i > counted:\n            pairs += 1", "        if True:\n            pairs += 1",
     ["test_pairs_counts_each_adjacent_pair_once"]),
    ("truncated blocks counted identical", " and c < MAX_COMPARE_CHARS:", ":",
     ["test_identical_is_not_claimed_for_blocks_that_were_cut"]),
    ("the unusable tail ignored", "            if c - p >= MIN_PAIR_CHARS:", "            if p == 0 and c >= MIN_PAIR_CHARS:",
     ["test_shared_characters_after_the_last_shared_line_break"]),
    ("memo keeps huge sequences", "if len(res[0]) <= MEMO_MAX_RUNS:", "if True:",
     ["test_a_sequence_with_very_many_runs"]),
    ("memo key unsalted", "hashlib.blake2b(digest_size=12, key=_SALT)", "hashlib.blake2b(digest_size=12)",
     ["test_the_memo_key_is_salted"]),
    ("a thinking request is ignored", '(["thinking_requested"] if lk.has_thinking(body) else [])', "[]",
     ["test_thinking_requested_blocks_the_claim"]),
    ("assistant text claimable", 'CLAIMABLE = ("user_text",)', 'CLAIMABLE = ("user_text", "assistant_text")',
     ["test_assistant_and_system_text_are_counted_apart"]),
    ("exposure counted from message 0", "sum(msg_chars[min(r.msg for r in claim):])", "sum(msg_chars)",
     ["test_the_activation_exposure_counts"]),
]


def run_tests(root: str) -> set:
    """Names of the failing tests in `root`, or raises when the run did not execute (suites or tests == 0)."""
    p = subprocess.run([sys.executable, "-m", "pytest", "tests/test_block_merge.py", "-q", "-p", "no:cacheprovider",
                        "-rf", "--no-header"], cwd=root, capture_output=True, text=True)
    tail = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ""
    if not re.search(r"\d+ (passed|failed)", tail):
        raise RuntimeError("pytest did not run: %r" % tail)
    return set(re.findall(r"^FAILED \S+::(\S+)", p.stdout, re.M))


def main() -> int:
    bad = 0
    with tempfile.TemporaryDirectory(prefix="bm-mut-") as tmp:
        root = os.path.join(tmp, "cli", "assets", "gateway")          # the same layout: one test reads ../../../../scripts
        shutil.copytree(GATEWAY, root, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        os.makedirs(os.path.join(tmp, "scripts"))
        shutil.copy(os.path.join(os.path.dirname(os.path.abspath(__file__)), "block_merge_ceiling.py"),
                    os.path.join(tmp, "scripts", "block_merge_ceiling.py"))
        control = run_tests(root)
        print("control: %d failing" % len(control))
        if control:
            return 2
        path = os.path.join(root, SRC)
        pristine = open(path, encoding="utf-8").read()
        for name, old, new, expect in MUTANTS:
            if pristine.count(old) != 1:
                print("STOP %-34s the target matched %d times, not 1" % (name, pristine.count(old)))
                return 3
            open(path, "w", encoding="utf-8").write(pristine.replace(old, new))
            red = run_tests(root)
            hit = [t for t in red if any(e in t for e in expect)]
            print("%-8s %-34s red=%d  named=%s" % ("KILLED" if hit else "SURVIVED", name, len(red), sorted(hit)[:2]))
            bad += 0 if hit else 1
        open(path, "w", encoding="utf-8").write(pristine)
    print("%d of %d mutants killed" % (len(MUTANTS) - bad, len(MUTANTS)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
