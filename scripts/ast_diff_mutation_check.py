#!/usr/bin/env python3
"""Mutation check for `ast_diff`: break one line at a time and require the named test to go red.

A green suite proves little until it is shown that it can fail. This script copies the gateway
(`cli/assets/gateway`) into a temporary directory, so the working tree is never touched, applies ONE
mutation to the copy's `app/ast_diff.py`, runs `tests/test_ast_diff.py` there and reads which tests
failed. A mutation is CAUGHT when at least one test fails and the test named for it is among them.
The unmutated copy is run first as the positive control: if it does not pass, nothing below means
anything.

Run it through heavy-run (about 10 seconds a mutation):
    python3 heavy-run.py --local --reason "ast_diff mutation check" -- python3 scripts/ast_diff_mutation_check.py

Exit 0 only when the control passes and every mutation is caught.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GATEWAY = ROOT / "cli" / "assets" / "gateway"
TARGET = "app/ast_diff.py"
TEST = "tests/test_ast_diff.py"

# (id, what it breaks, exact text in ast_diff.py (must occur once), replacement, a test that must fail)
MUTATIONS = [
    ("M01", "same key counts as unchanged whatever the text",
     "and bv.code[b.start:b.end] == nv.code[s.start:s.end])", "and True)",
     "test_a_comment_only_edit_is_a_change_because_unchanged_means_identical_bytes"),
    ("M02", "the lossless guard is removed",
     "if reconstruct(base_text, text) != block_text:", "if False:",
     "test_a_lossy_view_is_refused_by_the_guard"),
    ("M03", "the 300-token floor is removed",
     "if base is None or len(text) < MIN_BLOCK_CHARS:", "if base is None:",
     "test_the_floor_under_300_tokens_is_what_refuses_a_block_that_the_gain_gate_would_take"),
    ("M04", "a reduced block becomes the next base (a chain)",
     "wire[h] = (True, mi)", "wire[h] = (True, mi); latest_full[path] = (text, h, tid)",
     "test_the_base_is_the_latest_block_shown_in_full_and_a_reduced_block_is_never_a_base"),
    ("M05", "the caller's own message list is edited in place",
     'msgs = list(body["messages"])\n    for mi in sorted', 'msgs = body["messages"]\n    for mi in sorted',
     "test_on_rewrites_the_reread_and_never_touches_the_callers_body"),
    ("M06", "shadow applies the rewrite",
     'if mode == "on" and reps:', "if reps:",
     "test_shadow_never_changes_the_request_and_says_what_it_would_save"),
    ("M07", "context_management no longer stands the layer down",
     'if isinstance(body.get("context_management"), dict):', "if False:",
     "test_context_management_on_the_body_stands_the_layer_down"),
    ("M08", "an error result is treated as code",
     'not b.get("is_error") and ', "",
     "test_only_a_file_read_of_a_py_file_with_a_matching_tool_use_is_touched"),
    ("M09", "the timed-out pair is not remembered",
     "_PINNED.add(key)", "pass",
     "test_the_time_backstop_is_a_no_op_and_is_remembered_so_the_block_cannot_flip_later"),
    ("M10", "cache_control is dropped from a replaced block",
     "content[r.blk] = blk ",
     'content[r.blk] = {"type": blk["type"], "tool_use_id": blk["tool_use_id"], "content": blk["content"]} ',
     "test_a_cache_control_key_and_a_list_content_form_survive_the_rewrite"),
    ("M11", "the row is valued at the fresh-input rate",
     'token_class="cache_read"', 'token_class="in_tok"',
     "test_on_writes_one_row_valued_at_the_cache_read_rate_and_it_holds_no_text"),
    ("M12", "any file extension is accepted",
     '.endswith(".py")', '.endswith("")',
     "test_only_a_file_read_of_a_py_file_with_a_matching_tool_use_is_touched"),
    ("M13", "x-cheaper-literal is ignored",
     "if literal_requested(headers):", "if False:",
     "test_every_kill_switch_and_the_literal_marker_leave_the_request_alone"),
    ("M14", "the tail after the numbered lines is dropped",
     "+ list(nv.tail))", ")",
     "test_an_identical_reread_becomes_one_marker_and_keeps_the_tail"),
    ("M15", "the gain gate is removed",
     "if saved // CHARS_PER_TOKEN < MIN_GAIN_TOKENS or saved < MIN_GAIN_RATIO * len(block_text):",
     "if False:",
     "test_a_small_gain_is_not_taken"),
    ("M16", "a flipped block is never seen as a prefix move",
     "if h in before and before[h][0] != cur[h][0]]", "if False]",
     "test_a_warm_prefix_that_moves_is_charged_as_tokens_spent_and_a_cold_one_is_not"),
    ("M17", "a cold cache is charged as a prefix move",
     "if now - ts > CACHE_TTL_S:", "if False:",
     "test_a_warm_prefix_that_moves_is_charged_as_tokens_spent_and_a_cold_one_is_not"),
    ("M18", "an unseen session is guessed as no move",
     'return 0, "unknown" if reduced_any else "none"\n    ts, n_prev', 'return 0, "none"\n    ts, n_prev',
     "test_an_unseen_session_or_no_session_says_unknown_instead_of_guessing"),
]


def run_tests(gw: Path) -> tuple:
    """(exit code, sorted failing test names, summary line) for the copy at `gw`."""
    p = subprocess.run(
        [sys.executable, "-m", "pytest", str(gw / TEST), "-q", "--no-header", "-p", "no:cacheprovider", "-rf"],
        capture_output=True, text=True, cwd=str(gw), timeout=600)
    out = p.stdout + p.stderr
    failed = sorted(set(re.findall(r"^FAILED \S*?::(\w+)", out, flags=re.M)))
    last = [ln for ln in out.strip().split("\n") if ln.strip()][-1:] or [""]
    return p.returncode, failed, last[0]


def main() -> int:
    src = (GATEWAY / TARGET).read_text(encoding="utf-8")
    bad = [m[0] for m in MUTATIONS if src.count(m[2]) != 1]
    if bad:
        print(f"anchors that do not occur exactly once in {TARGET}: {bad}")
        return 2
    caught = 0
    with tempfile.TemporaryDirectory(prefix="ast-diff-mut-") as tmp:
        gw = Path(tmp) / "gateway"
        shutil.copytree(GATEWAY, gw, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        code, failed, last = run_tests(gw)
        print(f"control (unmutated): exit {code}, {last}")
        if code != 0 or failed:
            print("the control does not pass: stop, the table below would mean nothing")
            return 1
        for mid, what, old, new, expect in MUTATIONS:
            (gw / TARGET).write_text(src.replace(old, new), encoding="utf-8")
            code, failed, last = run_tests(gw)
            ok = code != 0 and expect in failed
            caught += ok
            print(f"{mid} {'CAUGHT  ' if ok else 'SURVIVED' if code == 0 else 'WRONG   '} {what}: "
                  f"{len(failed)} failed, names {expect!r} {'in' if expect in failed else 'NOT in'} them")
            if not ok:
                print(f"      last line: {last}; failed: {failed[:6]}")
        (gw / TARGET).write_text(src, encoding="utf-8")
        code, failed, last = run_tests(gw)
        print(f"restored copy: exit {code}, {last}")
        if code != 0:
            return 1
    print(f"{caught} of {len(MUTATIONS)} mutations caught by the test named for each")
    return 0 if caught == len(MUTATIONS) else 1


if __name__ == "__main__":
    sys.exit(main())
