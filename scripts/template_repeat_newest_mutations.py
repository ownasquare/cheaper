#!/usr/bin/env python3
"""Mutation check for scripts/template_repeat_newest.py: break the line a test reads and see the NAMED test go red.

Runs on a TEMPORARY COPY of the script and its test, so no tracked file is ever edited (an auto-committer could capture a
half-mutated tree). The baseline must be green first. Exit 1 if the baseline is red or any named test stays green.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TEST = os.path.join("cli", "assets", "gateway", "tests", "test_template_repeat_newest.py")
T = "test_"

MUTANTS = [
    ("two prior copies become one", "        if n >= 2:\n", "        if n >= 1:\n",
     [T + "an_exact_repeat_with_one_prior_copy_saves_nothing"]),
    ("the pointer is not charged", 'out["net_exact2"] += tok - POINTER', 'out["net_exact2"] += tok',
     [T + "an_exact_repeat_with_two_prior_copies_saves_the_block_minus_a_pointer"]),
    ("copies inside one item count once", "prior[b] = prior.get(b, 0) + 1", "prior[b] = 1",
     [T + "two_copies_inside_one_earlier_item_count_as_two"]),
    ("the 80-token floor is dropped", "MIN_BLOCK_TOK = bc.MIN_BLOCK_TOK", "MIN_BLOCK_TOK = 1",
     [T + "the_80_token_floor_is_inclusive_and_a_79_token_block_is_not_inspected"]),
    ("the near ratio is dropped", "NEAR_RATIO, NEAR_MAX_CHARS = 0.9, 6000", "NEAR_RATIO, NEAR_MAX_CHARS = 0.0, 6000",
     [T + "a_shared_head_alone_is_not_a_near_duplicate"]),
    ("the changed text is free", "bc.est(changed, cpt)", "0",
     [T + "a_changed_filling_is_near_not_exact_and_is_costed_as_a_delta"]),
    ("the history window is ignored", "items[max(0, i - k + 1):i] if k else items[:i]", "items[:i]",
     [T + "the_history_window_decides_how_many_prior_copies_a_turn_sees"]),
    ("the negative control repeats", "random.Random(t).choices(", "random.Random(0).choices(",
     [T + "the_negative_control_distinct_blocks_find_nothing_over_a_live_instrument"]),
    ("spec docs by name", "key=lambda p: (when[p], p)", "key=lambda p: p",
     [T + "spec_docs_are_read_in_the_order_they_were_added_not_by_name"]),
    ("the read share is 1", "READ_SHARE = 0.6884", "READ_SHARE = 1.0",
     [T + "the_ceiling_bound_is_the_repeat_share_times_the_read_share_of_spend"]),
]

def run(tmp: str) -> set[str]:
    p = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "--tb=no", "-rf", TEST],
                       cwd=tmp, capture_output=True, text=True)
    summary = [ln for ln in p.stdout.splitlines() if " passed" in ln or " failed" in ln or " error" in ln]
    print("   ", summary[-1:] or p.stdout[-300:] + p.stderr[-300:])
    return {ln.split("::")[-1].split(" ")[0] for ln in p.stdout.splitlines() if ln.startswith("FAILED")}


def main() -> int:
    bad = 0
    for label, old, new, named in [("BASELINE", None, None, [])] + MUTANTS:
        tmp = tempfile.mkdtemp(prefix="tn-mut-")
        try:
            os.makedirs(os.path.join(tmp, "scripts"))
            os.makedirs(os.path.dirname(os.path.join(tmp, TEST)))
            for f in ("template_repeat_newest.py", "boilerplate_repeat_ceiling.py"):
                shutil.copy(os.path.join(HERE, f), os.path.join(tmp, "scripts", f))
            shutil.copy(os.path.join(ROOT, TEST), os.path.join(tmp, TEST))
            if old is not None:
                path = os.path.join(tmp, "scripts", "template_repeat_newest.py")
                src = open(path).read()
                assert src.count(old) == 1, f"{label}: anchor found {src.count(old)} times"
                open(path, "w").write(src.replace(old, new))
            print(label)
            failed = run(tmp)
            ok = (not failed) if old is None else all(n in failed for n in named)
            print("   ", "OK" if ok else "NOT OK", "named red:", [n in failed for n in named], "total red:", len(failed))
            bad += 0 if ok else 1
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
