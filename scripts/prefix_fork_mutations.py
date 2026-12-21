#!/usr/bin/env python3
"""Mutation check for `prefix_fork`: break one line at a time and require the NAMED test to go red.

A green suite proves nothing until it can fail. This copies `cli/assets/gateway/app` and the
`prefix_fork` tests into a temp directory, runs the suite unmutated (the control: it must be
green), then for each mutant replaces one line in the TEMP copy (never in the repo), runs the
suite, and compares the failing test names with the one predicted for that mutant. A mutant that
leaves the suite green, or fails a different test, is reported and the exit code is 1.

Usage: python3 scripts/prefix_fork_mutations.py        (needs pytest; run it through heavy-run)
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATEWAY = os.path.join(HERE, "..", "cli", "assets", "gateway")
TEST = "test_prefix_fork.py"
T = "test_"

# (id, old text, new text, test that MUST fail, required). `required=False` is reported only.
MUTANTS = (
    ("ttl_boundary", "now - r.ts > TTL_S", "now - r.ts >= TTL_S",
     T + "a_peer_exactly_at_the_ttl_is_live_and_one_past_it_is_gone", True),
    ("availability_boundary", "if g >= AVAILABLE_AFTER_S]", "if g > AVAILABLE_AFTER_S]",
     T + "a_peer_younger_than_the_availability_guard_is_parallel_not_shared", True),
    ("own_repeat_dropped", "        if mine is not None:\n", "        if False:\n",
     T + "an_own_repeat_is_hoists_case_and_refreshes_the_ttl", True),
    ("body_copied", "return body, (Ctx(", "return dict(body), (Ctx(",
     T + "shadow_and_on_leave_the_body_untouched", True),
    ("fault_escapes", "except Exception as exc:", "except KeyboardInterrupt as exc:",
     T + "a_fault_is_swallowed_and_counted", True),
    ("heads_unbounded", "while len(self._heads) > self.max_heads:", "while False:",
     T + "the_registry_is_bounded_in_heads_and_in_parties", True),
    ("parties_unbounded", "while len(parties) > self.max_parties:", "while False:",
     T + "the_registry_is_bounded_in_heads_and_in_parties", True),
    ("any_marks_count", "if mine_marks & peer_marks:", "if mine_marks and peer_marks:",
     T + "marks_at_different_head_positions_are_a_layout_mismatch", True),
    ("client_breakpoints_ignored", "CLIENT_BP if cb > 0 else", "CLIENT_BP if cb > 99 else",
     T + "a_client_with_its_own_breakpoints_stands_down", True),
    ("gain_wrong", "HIT_GAIN = 0.9", "HIT_GAIN = 1.0",
     T + "the_net_estimate_is_a_ceiling_a_floor_and_a_break_even_never_a_guess", True),
    ("agent_not_in_party", 'sess + "|" + ag', "sess",
     T + "the_scope_comes_from_the_claude_code_headers_and_agents_are_distinct_parties", True),
    ("empty_scope_counts", "if not sess and not ag:", "if False:",
     T + "an_empty_scope_is_never_a_session", True),
    ("read_threshold", "HEAD_READ_FRAC = 0.8", "HEAD_READ_FRAC = 0.9",
     T + "the_provider_outcome_is_counted_against_the_head_size", True),
    ("tools_hash_is_head", "tools=_hex(an.digests[:n_tools], 6)", "tools=_hex(an.digests[:an.head_len], 6)",
     T + "the_tools_prefix_is_kept_apart_from_the_system", True),
    ("knobs_ignored", "if any(r.model == model for r in others.values()):", "if False:",
     T + "another_model_or_other_cache_knobs_are_not_shared", True),
    ("model_ignored", "return (OTHER_MODEL if others else FIRST), info", "return FIRST, info",
     T + "another_model_or_other_cache_knobs_are_not_shared", True),
    ("shadow_claims_a_saving", "reason=cls or reason,",
     'reason=cls or reason, est_tokens_avoided=1, est_basis="mutant",',
     T + "no_event_ever_claims_a_saving_in_shadow", True),
    ("whole_body_digested", 'head_body = {k: body[k] for k in ("tools", "system") if body.get(k)}',
     "head_body = dict(body)", T + "a_large_request_stays_far_inside_the_latency_budget", False),
)


def run_suite(root: str) -> tuple:
    """(returncode, passed count, set of failed test names) for the prefix_fork tests in `root`."""
    p = subprocess.run([sys.executable, "-m", "pytest", os.path.join(root, "tests", TEST), "-q",
                        "--tb=no", "-p", "no:cacheprovider", "-rf"],
                       capture_output=True, text=True, cwd=root, timeout=600)
    failed = set(re.findall(r"^FAILED \S+::(\w+)", p.stdout, re.M))
    m = re.search(r"(\d+) passed", p.stdout)
    return p.returncode, int(m.group(1)) if m else 0, failed


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="prefix-fork-mut-")
    try:
        root = os.path.join(tmp, "gw")
        shutil.copytree(os.path.join(GATEWAY, "app"), os.path.join(root, "app"),
                        ignore=shutil.ignore_patterns("__pycache__"))
        os.makedirs(os.path.join(root, "tests"))
        for f in (TEST, "layer_fixtures.py", "conftest.py"):
            shutil.copy(os.path.join(GATEWAY, "tests", f), os.path.join(root, "tests", f))
        target = os.path.join(root, "app", "prefix_fork.py")
        original = open(target, encoding="utf-8").read()
        rc, passed, failed = run_suite(root)
        print("control: rc=%s passed=%s failed=%s" % (rc, passed, sorted(failed)))
        if rc != 0 or not passed or failed:
            print("the unmutated suite is not green: no mutant can be judged")
            return 2
        bad = 0
        for mid, old, new, want, required in MUTANTS:
            assert original.count(old) == 1, "mutant %s: its line is not unique or is gone" % mid
            open(target, "w", encoding="utf-8").write(original.replace(old, new))
            rc, passed, failed = run_suite(root)
            ok = want in failed
            bad += 0 if ok or not required else 1
            print("%-26s %s  failed=%d  predicted=%s%s" % (
                mid, "CAUGHT  " if ok else "SURVIVED" if not failed else "WRONG   ", len(failed),
                want, "" if required else "  (informational)"))
        open(target, "w", encoding="utf-8").write(original)
        print("required mutants not caught by their predicted test: %d" % bad)
        return 1 if bad else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
