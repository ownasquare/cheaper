#!/usr/bin/env python3
"""Mutation check for array_trunc: break ONE line the assertions read, require the NAMED test to go red.

Usage: python3 scripts/array_trunc_mutants.py         (exit 0 only if every mutant is killed by its named test)

It copies `cli/assets/gateway/app` and the test into a temp tree and runs pytest there once per mutant, so the
working tree is never touched. A control run on the unmutated copy must be green first: a mutant "killed" by a
suite that was already red proves nothing. An anchor that is not found exactly once fails the run (a mutation
that did not land would otherwise read as a surviving mutant, or worse, as a kill).
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GW = os.path.join(ROOT, "cli", "assets", "gateway")
SRC = "app/array_trunc.py"
TEST = "tests/test_array_trunc.py"
MARK = 'return json.dumps(MARKER.format(omitted=omitted, total=total))'
KEY = 'key = (hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest(), cfg.digest())'
HEADTAIL = "head_end, tail_start = first[h - 1][1], last[0][0]"
WALK_NAMES = "    names: dict = {}\n    out = None"
ALL_NAMES = ('    names: dict = {b["id"]: b["name"] for m in msgs if isinstance(m, dict) '
             'and isinstance(m.get("content"), list) for b in m["content"] if isinstance(b, dict) '
             'and b.get("type") == "tool_use"}\n    out = None')
BYTES = "test_the_kept_elements_are_byte_identical"

# (id, anchor, replacement, the test that must go red)
MUTANTS = [
    ("head_off_by_one", HEADTAIL, "head_end, tail_start = first[h - 2][1], last[0][0]", BYTES),
    ("tail_off_by_one", HEADTAIL, "head_end, tail_start = first[h - 1][1], last[1][0]", BYTES),
    ("no_saving_gate", "if saved < max(cfg.min_saved_chars, 4 * marker):", "if False:",
     "test_the_gate_is_saved_characters_not_the_element_count"),
    ("marker_may_eat_saving", "max(cfg.min_saved_chars, 4 * marker)", "cfg.min_saved_chars",
     "test_a_marker_cannot_eat_the_saving"),
    ("count_floor_dropped", "if total < max(cfg.min_elements, h + t + 2):", "if total < h + t + 2:",
     "test_the_count_floor_is_twelve"),
    ("default_allow_all", "return isinstance(name, str) and any(fnmatch.fnmatchcase(name, p) for p in patterns)",
     "return isinstance(name, str) and (not patterns or any(fnmatch.fnmatchcase(name, p) for p in patterns))",
     "test_nothing_is_admitted_by_default"),
    ("name_from_later_turn", WALK_NAMES, ALL_NAMES,
     "test_a_result_whose_tool_use_is_missing_or_only_in_a_later_turn_is_denied"),
    ("marker_not_json", MARK, "return MARKER.format(omitted=omitted, total=total)", BYTES),
    ("separator_rewritten", "out = text[:head_end] + sep + _marker_json(omitted, total) + sep + text[tail_start:]",
     'out = text[:head_end] + ", " + _marker_json(omitted, total) + ", " + text[tail_start:]',
     "test_the_separators_around_the_marker_are_the_input_s_own"),
    ("output_depends_on_state", MARK,
     'return json.dumps(MARKER.format(omitted=omitted, total=total) + " " * (len(_MEMO) % 3))',
     "test_the_output_is_a_pure_function_of_the_text_and_the_config"),
    ("shadow_applies", '    if mode != "on":\n        return None\n', "",
     "test_shadow_records_what_would_happen_and_changes_nothing"),
    ("errors_rewritten", 'if b.get("is_error"):', "if False:",
     "test_errors_and_results_with_a_non_text_block_are_left_alone"),
    ("thinking_stands_down", 's["seen"] += 1\n',
     's["seen"] += 1\n    if s["thinking_in_history"]:\n        return _skip(s, "thinking")\n',
     "test_a_thinking_block_before_a_result_does_not_make_the_layer_stand_down"),
    ("memo_ignores_config", KEY,
     'key = (hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest(), "0" * 16)',
     "test_one_text_under_two_configs_gets_two_answers_from_a_warm_memo"),
    ("wildcard_admitted", 'if p and len(p) <= 128 and p.strip("*?"):', "if p and len(p) <= 128:",
     "test_the_allowlist_comes_from_the_environment_and_a_bare_wildcard_is_dropped"),
    ("memo_stores_text", "return (total, head_end, sep, tail_start)",
     "return (total, head_end, sep + text[:40], tail_start)",
     "test_the_memo_holds_a_hash_and_integers_never_text"),
    ("trailing_garbage_ok",
     "return (total, first, list(last)) if _WS.match(text, j + 1).end() == n else None",
     "return (total, first, list(last))", "test_only_a_whole_text_array_is_read"),
    ("estimate_basis", "CHARS_PER_TOKEN_LOW = 4", "CHARS_PER_TOKEN_LOW = 1",
     "test_shadow_records_what_would_happen_and_changes_nothing"),
    ("block_keys_dropped",
     'return {**b, "content": [{**x, "text": r.text} if r.changed else x for x, r in zip(c, results)]}',
     'return {**b, "content": [{"type": "text", "text": r.text} if r.changed else x for x, r in zip(c, results)]}',
     "test_each_text_block_is_cut_and_the_rest_of_the_block_is_kept"),
    ("literal_names_ignored", "if name is not None and name in literal:", "if False:",
     "test_a_literal_mark_for_named_tools_keeps_only_those_whole"),
    ("literal_all_ignored", "if lit_all:", "if False:",
     "test_a_literal_mark_for_everything_keeps_every_result_whole"),
    ("input_mutated","out = list(msgs) if out is None else out", "out = msgs if out is None else out",
     "test_the_input_is_never_mutated_and_untouched_messages_are_the_same_objects"),
]

def pytest_failures(tree):
    env = dict(os.environ, CHEAPER_FEATURES_FILE=os.path.join(tree, "absent-features.json"))
    cmd = [sys.executable, "-m", "pytest", TEST, "-q", "-p", "no:cacheprovider", "--tb=no", "-rf"]
    p = subprocess.run(cmd, cwd=tree, env=env, capture_output=True, text=True)
    failed = set(re.findall(r"^FAILED tests/test_array_trunc\.py::(\w+)", p.stdout, re.M))
    tail = [ln for ln in p.stdout.splitlines() if ln.strip()][-1:]
    return p.returncode, failed, tail


def main():
    root = tempfile.mkdtemp(prefix="array-trunc-mut-")
    tree = os.path.join(root, "gateway")
    os.makedirs(os.path.join(tree, "tests"))
    shutil.copytree(os.path.join(GW, "app"), os.path.join(tree, "app"))
    for f in ("conftest.py", "test_array_trunc.py"):
        shutil.copy(os.path.join(GW, "tests", f), os.path.join(tree, "tests", f))
    src_path = os.path.join(tree, SRC)
    with open(src_path, encoding="utf-8") as fh:
        pristine = fh.read()
    survived, bad = [], []
    try:
        rc, failed, tail = pytest_failures(tree)
        print("control (unmutated): rc=%d failed=%d  %s" % (rc, len(failed), tail))
        if rc != 0:
            print("CONTROL IS RED: no mutant can be judged")
            return 2
        for mid, anchor, repl, named in MUTANTS:
            if pristine.count(anchor) != 1:
                print("%-24s ANCHOR FOUND %d TIMES" % (mid, pristine.count(anchor)))
                bad.append(mid)
                continue
            with open(src_path, "w", encoding="utf-8") as fh:
                fh.write(pristine.replace(anchor, repl))
            rc, failed, _ = pytest_failures(tree)
            hit = any(f == named or f.startswith(named) for f in failed)
            print("%-24s %-8s named=%s red=%d" % (mid, "KILLED" if hit else "SURVIVED", named, len(failed)))
            if not hit:
                survived.append(mid)
                print("    red instead: %s" % sorted(failed))
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("%d of %d mutants killed by their named test" % (len(MUTANTS) - len(survived) - len(bad), len(MUTANTS)))
    return 1 if (survived or bad) else 0


if __name__ == "__main__":
    sys.exit(main())
