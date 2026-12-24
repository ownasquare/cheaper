#!/usr/bin/env python3
"""Mutation check for `substring_hoist`: break ONE line at a time in a COPY and demand a NAMED test goes red.

A green suite proves only that the suite passes. Here each mutant removes or reverses one protection (the
message floor, the credential filter, the collision stop, the user-only rule, the quoted-zone default, the
cache_read valuation, the legend and pointer costs, shadow never changing a request, the spec's whole-request
floor that moves the cached prefix, the activation index, the duplicate-block rule, `cache_control`, the char
budget, the copied-pointer stop, the length floor, the PEM skip, trim, `x-cheaper-literal`) and the test written
for that protection must fail. A mutant that does not parse is INVALID, never a kill; a selection that is not
green on the unmutated copy is a broken instrument, so each selection is run unmutated first.

Works on a temp copy of `cli/assets/gateway/app` and the test file; the tree under review is never edited.
Run it through heavy-run (`--local`: the remote hosts have no pytest). It prints names and counts only.

    python3 scripts/substring_hoist_mutations.py [--list] [--only NAME]

Exit 0 only when every selection is green unmutated and every mutant is killed by an expected test.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATEWAY = os.path.normpath(os.path.join(HERE, "..", "cli", "assets", "gateway"))
MODULE = os.path.join("app", "substring_hoist.py")
TESTFILE = os.path.join("tests", "test_substring_hoist.py")

# (name, old text that must occur EXACTLY ONCE in the module, new text, expected test name fragments)
MUTANTS = [
    ("no_message_floor", "    if idx < MIN_MESSAGES or key in st.banned:", "    if key in st.banned:",
     ["no_promotion_happens_before_the_message_floor"]),
    ("secrets_not_checked", "    why = sensitive(text)", "    why = None",
     ["credential_shaped_or_private_repeat_gets_no_pointer"]),
    ("collision_ignored",
     '        if DELIM in s:\n            _stop(st, idx, "collision")\n            return blk\n'
     '        if ZONE_TEXT not in zones or blk.get("citations"):',
     '        if ZONE_TEXT not in zones or blk.get("citations"):',
     ["delimiter_in_the_clients_text_stops_the_rewrite"]),
    ("assistant_blocks_rewritten", 'if msg.get("role") != "user":', "if False:",
     ["only_user_text_and_tool_result_text_are_ever_rewritten"]),
    ("quoted_zone_on_by_default", "DEFAULT_ZONES = (ZONE_TEXT,)", "DEFAULT_ZONES = (ZONE_TEXT, ZONE_RESULT)",
     ["quoted_zone_is_untouched_unless_it_is_named"]),
    ("valued_as_fresh_input", 'token_class="cache_read", request_id=u.get("request_id"), session=ctx.session,',
     'token_class="in_tok", request_id=u.get("request_id"), session=ctx.session,',
     ["on_writes_one_ledger_row_valued_at_cache_read"]),
    ("legend_is_free", '        z["cost"] += LEGEND_TOK', '        z["cost"] += 0',
     ["net_tokens_match_an_independent_recount"]),
    ("pointer_is_free", "    return chars / SAVE_CPT - POINTER_TOK", "    return chars / SAVE_CPT",
     ["net_tokens_match_an_independent_recount"]),
    ("shadow_rewrites", 'if mode == "shadow":', "if False:",
     ["shadow_changes_nothing"]),
    ("whole_request_floor", "    if changed:\n        new_body = dict(body)",
     '    if changed and sum(z["gain"] - z["cost"] for z in st.zone.values()) >= 100:\n        new_body = dict(body)',
     ["resent_history_rewrites_to_the_same_bytes"]),
    ("activation_ignored", "if i < activation or not isinstance(msg, dict):", "if not isinstance(msg, dict):",
     ["switched_on_mid_stream_leaves_everything_already_sent_literal"]),
    ("duplicates_claimed", "if d in st.seen_results:", "if False:",
     ["whole_duplicate_tool_result_is_not_claimed"]),
    ("cache_control_dropped", 'return blk if new == s else {**blk, "text": new}',
     'return blk if new == s else {"type": "text", "text": new}',
     ["only_user_text_and_tool_result_text_are_ever_rewritten"]),
    ("no_char_budget", "if st.chars + len(text) > CHAR_BUDGET:", "if False:",
     ["char_budget_stops_the_rewrite"]),
    ("copied_pointer_unseen",
     '        if t == "tool_use" and _delim_in_json(blk.get("input")):\n            return True',
     "        if False:\n            return True",
     ["pointer_copied_into_a_tool_call_stops_the_rewrite"]),
    ("length_floor_removed", "MIN_LEN = int(math.ceil((MIN_GAIN_TOK + POINTER_TOK) * SAVE_CPT))", "MIN_LEN = 12",
     ["short_prefix_never_pays_for_its_pointer"]),
    ("pem_not_skipped", 'if "-----BEGIN" in text and _PEM_RE.search(text):', "if False:",
     ["pem_block_is_skipped_whole"]),
    ("trim_ignored", 'if isinstance(body.get("context_management"), dict):', "if False:",
     ["provider_side_clearing_drops_the_quoted_zone"]),
    ("literal_header_ignored", "elif lk.header(headers, HEADER_LITERAL) is not None:", "elif False:",
     ["kill_switches_each_turn_it_off"]),
]


def pytest_run(tree, expr=None):
    """(exit code, names of FAILED tests, number passed). Quiet output only: names and counts."""
    cmd = [sys.executable, "-m", "pytest", TESTFILE, "-q", "-p", "no:cacheprovider", "--tb=no", "-rf"]
    if expr:
        cmd += ["-k", expr]
    env = dict(os.environ, CHEAPER_FEATURES_FILE=os.path.join(tree, "absent", "features.json"))
    r = subprocess.run(cmd, cwd=tree, env=env, capture_output=True, text=True)
    out = r.stdout + r.stderr
    failed = re.findall(r"^FAILED \S+::(\S+)", out, flags=re.M)
    m = re.search(r"(\d+) passed", out)
    return r.returncode, failed, int(m.group(1)) if m else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--only")
    args = ap.parse_args(argv)
    if args.list:
        for name, _, _, exp in MUTANTS:
            print(f"{name:28} -> {', '.join(exp)}")
        return 0
    todo = [m for m in MUTANTS if not args.only or m[0] == args.only]
    if not todo:
        print("no such mutant")
        return 2
    tree = tempfile.mkdtemp(prefix="sh-mutants-")
    try:
        shutil.copytree(os.path.join(GATEWAY, "app"), os.path.join(tree, "app"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        os.makedirs(os.path.join(tree, "tests"))
        for f in ("conftest.py", "test_substring_hoist.py", "layer_fixtures.py"):
            shutil.copy(os.path.join(GATEWAY, "tests", f), os.path.join(tree, "tests", f))
        target = os.path.join(tree, MODULE)
        original = open(target, encoding="utf-8").read()
        bad = 0
        code, failed, passed = pytest_run(tree)
        print(f"unmutated copy: exit={code} passed={passed} failed={len(failed)}")
        if code != 0 or passed == 0:
            print("BROKEN INSTRUMENT: the unmutated copy is not green")
            return 1
        for name, old, new, expected in todo:
            if original.count(old) != 1:
                print(f"{name:28} INVALID: the old text occurs {original.count(old)} times, not once")
                bad += 1
                continue
            expr = " or ".join(expected)
            code, failed, passed = pytest_run(tree, expr)
            if code != 0 or passed == 0:
                print(f"{name:28} BROKEN SELECTION: not green unmutated (exit={code} passed={passed})")
                bad += 1
                continue
            try:
                open(target, "w", encoding="utf-8").write(original.replace(old, new))
                code, failed, passed = pytest_run(tree, expr)
            finally:
                open(target, "w", encoding="utf-8").write(original)
            killed = [t for t in failed if any(e in t for e in expected)]
            if code == 1 and killed:
                print(f"{name:28} KILLED by {len(killed)} test(s): {killed[0].split('[')[0]}")
            elif code not in (0, 1):
                print(f"{name:28} INVALID: pytest exit {code} (the mutant did not run)")
                bad += 1
            else:
                print(f"{name:28} SURVIVED: exit={code} failed={failed}")
                bad += 1
        print(f"mutants={len(todo)} problems={bad}")
        return 1 if bad else 0
    finally:
        shutil.rmtree(tree, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
