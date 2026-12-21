#!/usr/bin/env python3
"""Mutation check for `depth_limit`: break one line at a time and require a NAMED test to go red.

Each mutant is a literal replacement in a COPY of `cli/assets/gateway` (the real tree is never
touched). The replacement must match exactly once, so a refactor that moves the line fails loudly
instead of silently testing nothing. For each mutant pytest runs `test_depth_limit.py` in the copy and
the check passes only when the expected test is among the failures. A control run with no mutation
must be green first, or the table means nothing.

Usage: python3 scripts/depth_limit_mutations.py        (needs pytest, so run it through heavy-run --local)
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
MODULE = os.path.join("app", "depth_limit.py")
TESTS = os.path.join("tests", "test_depth_limit.py")

# (name, old line, new line, a test that must fail)
MUTANTS = [
    ("floor removed", "limit = max(floor, depth + slack)", "limit = depth + slack", "test_the_floor_holds"),
    ("ceiling off by one", "if self.depth + 1 <= self.limit:", "if self.depth + 1 < self.limit:",
     "test_the_floor_holds"),
    ("read-only gate removed", "if any(n not in READ_ONLY_TOOLS for n in names):",
     "if False and any(n not in READ_ONLY_TOOLS for n in names):", "test_only_read_only_tools"),
    ("open cap removed", "progress = min(raw, OPEN_CAP) if blocked else raw", "progress = raw",
     "test_an_error_or_an_open_item_blocks"),
    ("blocked verdict removed", 'if self.blocked:\n            return Verdict(False, "open_items")',
     'if False:\n            return Verdict(False, "open_items")', "test_an_error_or_an_open_item_blocks"),
    ("class not from the turn opener", "return tc.classify_text(turn.start_text).name", "return tc.DEFAULT",
     "test_mid_loop_classify"),
    ("verdict leaks the last result",
     "before = _advise(earlier, _window(earlier, extra=last), cls, floor_override, turn.calls - len(last.names))",
     "before = _advise(turn.rounds, _window(turn.rounds), cls, floor_override, turn.calls)",
     "test_the_last_round_is_judged"),
    ("override lowers the floor", "floor = max(FLOOR[cls], floor_override or 0)",
     "floor = floor_override or FLOOR[cls]", "test_an_override_below_the_class_floor"),
    ("body copied", "    return body, headers, _noop\n\n\ndef _observe",
     "    return dict(body), headers, _noop\n\n\ndef _observe", "test_the_body_and_headers_come_back_unchanged"),
    ("event claims it applied", "action=action, applied=False,", "action=action, applied=True,",
     "test_the_body_and_headers_come_back_unchanged"),
    ("negation ignored", "if m and not _NEGATION.search(text[max(0, m.start() - 12):m.start()]):", "if m:",
     "test_a_negated_completion_phrase"),
    ("stale and novel swapped", '("stale" if nov < NOVEL_LOW else "novel")', '("novel" if nov < NOVEL_LOW else "stale")',
     "test_the_last_round_is_judged"),
    ("image result read as zero",
     'nov = None if media and not "".join(texts).strip() else _novelty(texts, seen_lines, seen_whole)',
     "nov = _novelty(texts, seen_lines, seen_whole)", "test_an_image_only_result"),
    ("finished todo list ignored", "signals = min(2, done + (1 if todo_open == 0 else 0))",
     "signals = min(2, done)", "test_a_finished_todo_list"),
    ("would-be figure wrong", "result_chars // CHARS_PER_TOKEN_LOW", "result_chars // 3",
     "test_a_limit_change_and_a_would_reject"),
    ("mode ignored", "m = mode if mode is not None else lk.layer_mode(LAYER, req_headers, env)",
     'm = mode if mode is not None else "shadow"', "test_the_mode_comes_from_the_environment"),
    ("human message not required",
     'if isinstance(m, dict) and m.get("role") == "user" and not _has_tool_result(m):',
     'if isinstance(m, dict) and m.get("role") == "user":', "test_near_complete_task_rejects"),
]


def run_pytest(root):
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rf", "-p", "no:cacheprovider", "--tb=no", TESTS],
                       cwd=root, capture_output=True, text=True)
    failed = re.findall(r"^FAILED \S+::(\S+)", p.stdout, re.M)
    return p.returncode, failed, (p.stdout.strip().splitlines() or [""])[-1]


def main():
    work = tempfile.mkdtemp(prefix="depth-mut-")
    try:
        root = os.path.join(work, "gateway")
        shutil.copytree(GATEWAY, root)
        path = os.path.join(root, MODULE)
        src = open(path, encoding="utf-8").read()
        rc, _, tail = run_pytest(root)
        print("control: rc=%d %s" % (rc, tail))
        if rc != 0:
            return 2
        survived = 0
        for name, old, new, expect in MUTANTS:
            if src.count(old) != 1:
                print("MISSING  %-32s the line matched %d times" % (name, src.count(old)))
                survived += 1
                continue
            open(path, "w", encoding="utf-8").write(src.replace(old, new, 1))
            rc, failed, _ = run_pytest(root)
            hit = any(expect in f for f in failed)
            survived += 0 if hit else 1
            print("%-8s %-32s expects %-46s failed %d" % ("killed" if hit else "SURVIVED", name, expect, len(failed)))
        open(path, "w", encoding="utf-8").write(src)
        print("%d of %d mutants killed by their named test" % (len(MUTANTS) - survived, len(MUTANTS)))
        return 1 if survived else 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
