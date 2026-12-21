#!/usr/bin/env python3
"""Mutation check for scripts/format_collapse_ceiling.py.

Breaks ONE line of a scratch copy at a time and runs test_format_collapse_ceiling.py against it. A mutant is
KILLED when one of the tests it names goes red. A mutant marked equivalent must SURVIVE (the reason is written next
to it). The control run (no change) must be green with a non-zero test count.

    python3 scripts/format_collapse_mutation_check.py [--only NAME] [--list]

Standard library only; pytest runs as a subprocess in a scratch tree, so the real tree is never touched. Run it
through heavy-run (it is a test run): heavy-run.py --local --reason <why> -- python3 scripts/...
Exit 0 only when the control is green, every non-equivalent mutant is killed and every equivalent one survives.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "cli" / "assets" / "gateway" / "app"
TESTS = ROOT / "cli" / "assets" / "gateway" / "tests"
SCRIPTS = ("fmt_simplify_ceiling.py", "format_collapse_ceiling.py")
TARGET = "format_collapse_ceiling.py"
T = "test_format_collapse_ceiling.py"

# (name, old text (must occur exactly once), new text, test-name substrings one of which must fail; None = equivalent)
MUTANTS = [
    ("min_chain_two", "MIN_CHAIN = 3  # spec", "MIN_CHAIN = 2  # spec", ["test_a_two_link_chain_is_context"]),
    ("length_two_credited", "    if n >= MIN_CHAIN:", "    if n >= 2:", ["test_a_two_link_chain_is_context"]),
    ("stages_applied_outermost_first", "    for kind, nd in reversed(links):", "    for kind, nd in links:",
     ["test_a_three_link_call_chain", "test_a_repeated_percent_chain"]),
    ("each_link_its_own_site", "skip.update(id(n) for _k, n in links)", "skip.update([])",
     ["test_a_three_link_call_chain"]),
    ("percent_link_labelled_format", 'out.append(("percent", cur))', 'out.append(("format", cur))',
     ["test_a_repeated_percent_chain", "test_a_chain_that_mixes"]),
    ("mixed_kind_lost", 'else "mixed_chain"', 'else "call_chain"', ["test_a_chain_that_mixes"]),
    ("non_string_base_folded", "    if not (isinstance(base, ast.Constant) and isinstance(base.value, str)):",
     "    if False:", ["test_a_percent_chain_on_a_name"]),
    ("result_cap_raised", "\n        if not isinstance(val, str) or len(val) > MAX_RESULT:",
     "\n        if not isinstance(val, str) or len(val) > 10 ** 9:", ["test_chains_that_cannot_be_evaluated"]),
    ("attribute_fields_allowed", "or fs._simple_fields(val) is None:", "or False:",
     ["test_chains_that_cannot_be_evaluated"]),
    # equivalent: the result cap rejects the same chain after building it; the guard only avoids the allocation
    ("width_guard_dropped", "    if _WIDE.search(val):", "    if False:", None),
    # equivalent: a starred argument is not a literal, so the all-literal test below it rejects the same chains
    ("starred_check_dropped", "    if any(isinstance(a, ast.Starred) for a in args) or any(k.arg is None for k in kws):",
     "    if False:", None),
]
MUTANTS += [
    ("gain_sign_flipped", 'return est_tokens(len(site["old"])) - est_tokens(len(site["new"]))',
     'return est_tokens(len(site["new"])) - est_tokens(len(site["old"]))', ["test_a_three_link_call_chain", "test_a_two_link"]),
    ("growth_credited_as_saved", 'r["saved_3p"] += max(0, g)', 'r["saved_3p"] += abs(g)', ["test_a_fold_that_grows"]),
    ("growth_not_recorded", 'r["spent_3p"] += max(0, -g)', 'r["spent_3p"] += 0', ["test_a_fold_that_grows"]),
    ("dedupe_ignored", 'if dedupe and (s["kind"], s["old"]) in seen:', "if False:",
     ["test_measure_counts_a_site_once"]),
    ("unparsed_not_counted", 'out["unparsed"] += 1', 'out["unparsed"] += 0', ["test_unparsable_and_undecodable"]),
    ("threshold_repo_eleven", 'return t["net_3p"] >= 10', 'return t["net_3p"] >= 11', ["test_the_build_threshold"]),
    ("threshold_share_raised", '100.0 * t["saved_3p"] / m["tokens"] >= 0.01', '100.0 * t["saved_3p"] / m["tokens"] >= 0.5',
     ["test_the_build_threshold"]),
    ("history_takes_every_blob", 'if path.endswith(".py"):', "if True:", ["test_history_sources_reads"]),
    ("run_span_starts_late", "res, old = val, _span(lines, prev, last)", "res, old = val, _span(lines, first, last)",
     ["test_three_consecutive_reassignments"]),
    ("run_new_text_unspaced", 'new=f"{name} = {res!r}" if res is not None else None',
     'new=f"{name}={res!r}" if res is not None else None', ["test_three_consecutive_reassignments"]),
    ("run_of_two_at_list_end", "\n    if cur and len(cur[1]) >= MIN_CHAIN:", "\n    if cur and len(cur[1]) >= 2:",
     ["test_two_reassignments"]),
    ("run_of_two_mid_list", "        else:\n            if cur and len(cur[1]) >= MIN_CHAIN:",
     "        else:\n            if cur and len(cur[1]) >= 2:", ["test_two_reassignments"]),
    ("gap_that_reads_the_name_ignored", "if n != name and n in used:", "if False:", ["test_a_gapped_run_is_only"]),
    ("self_reference_allowed", "        if name in _names(*parts):", "        if False:", ["test_two_reassignments"]),
    ("percent_assign_not_a_run", "isinstance(stmt.op, ast.Mod)", "isinstance(stmt.op, ast.Add)",
     ["test_a_percent_assign_run"]),
    ("ast_unparse_used", "old = old if old is not None else _span(lines, first, last)",
     "old = ast.unparse(first) if old is None else old", ["test_the_script_itself_never_calls_ast_unparse"]),
]


def scratch(mutated):
    """A scratch tree with the app, the conftest, this test and the two scripts it imports."""
    tmp = Path(tempfile.mkdtemp(prefix="fmtcollapse-mut-"))
    gw = tmp / "cli" / "assets" / "gateway"
    shutil.copytree(APP, gw / "app", ignore=shutil.ignore_patterns("__pycache__"))
    (gw / "tests").mkdir()
    for n in ("conftest.py", T):
        shutil.copy(TESTS / n, gw / "tests" / n)
    (tmp / "scripts").mkdir()
    for n in SCRIPTS:
        shutil.copy(ROOT / "scripts" / n, tmp / "scripts" / n)
    if mutated is not None:
        (tmp / "scripts" / TARGET).write_text(mutated, encoding="utf-8")
    return tmp


def run_pytest(tmp):
    """(return code, tests passed, names of failed tests, the raw output)."""
    test = str(tmp / "cli" / "assets" / "gateway" / "tests" / T)
    cmd = [sys.executable, "-m", "pytest", test, "-q", "-p", "no:cacheprovider", "-rf", "--no-header"]
    env = dict(os.environ, CHEAPER_FEATURES_FILE=str(tmp / "absent-features.json"), PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run(cmd, cwd=str(tmp), env=env, capture_output=True, text=True, timeout=900)
    out = p.stdout + p.stderr
    m = re.search(r"(\d+) passed", out)
    return p.returncode, int(m.group(1)) if m else 0, re.findall(r"^FAILED \S*?::(\S+)", out, re.M), out


def judge(expect, rc, failed):
    """(status text, is a problem, counts as killed)."""
    if expect is None:
        return ("SURVIVED (equivalent, as expected)", False, False) if rc == 0 else ("FAILED but marked equivalent", True, False)
    hit = [f for f in failed if any(e in f for e in expect)]
    if hit:
        return "killed by %s (+%d other)" % (hit[0].split("[")[0], len(failed) - len(hit)), False, True
    if failed:
        return "killed, but NOT by a named test: %s" % failed[:3], True, False
    return ("ERROR rc=%d with no failed test" % rc, True, False) if rc else ("SURVIVED", True, False)


def main(argv):
    if "--list" in argv:
        print("\n".join(m[0] for m in MUTANTS))
        return 0
    only = argv[argv.index("--only") + 1] if "--only" in argv else None
    src = (ROOT / "scripts" / TARGET).read_text(encoding="utf-8")
    tmp = scratch(None)
    rc, passed, failed, out = run_pytest(tmp)
    shutil.rmtree(tmp, ignore_errors=True)
    print("control: rc=%d passed=%d failed=%s" % (rc, passed, failed), flush=True)
    if rc != 0 or passed == 0 or failed:
        print(out[-3000:])
        return 1
    problems, killed, equiv = [], 0, 0
    for name, old, new, expect in MUTANTS:
        if only and name != only:
            continue
        if src.count(old) != 1:
            print("BAD MUTANT %s: its anchor occurs %d times" % (name, src.count(old)))
            problems.append(name)
            continue
        mutated = src.replace(old, new)
        try:
            compile(mutated, TARGET, "exec")
        except SyntaxError as e:
            print("BAD MUTANT %s: %s" % (name, e))
            problems.append(name)
            continue
        tmp = scratch(mutated)
        rc, _passed, failed, _out = run_pytest(tmp)
        shutil.rmtree(tmp, ignore_errors=True)
        status, bad, dead = judge(expect, rc, failed)
        killed += dead
        equiv += expect is None and not bad
        if bad:
            problems.append(name)
        print("%-34s %s" % (name, status), flush=True)
    total = sum(1 for m in MUTANTS if m[3] is not None and (not only or m[0] == only))
    print("mutants killed %d of %d; equivalent mutants that survived as expected %d; problems: %s"
          % (killed, total, equiv, problems or "none"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
