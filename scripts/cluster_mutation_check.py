#!/usr/bin/env python3
"""Mutation check for layer 6 (`cluster`): break `cluster_reuse.py` on purpose, one line at a time,
and require the NAMED tests to go red.

A green suite proves little until it is shown to fail. Each mutant below edits exactly one
protective line (the chance control, the 0600 mode, the no-text rule, the same-object return, the
fail-closed handler ...) in a COPY of the gateway, so the tracked files are never touched, and
then runs the layer's own test file. A mutant is `caught` only when every test named for it fails.
The unmutated copy must pass first, so a failure is the mutation's and not the copy's.

Usage:  python3 scripts/cluster_mutation_check.py        (exit 0 only if every mutant is caught)
Run it through heavy-run (`--local`): it starts pytest once per mutant.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
APP = os.path.join("cli", "assets", "gateway", "app")
TESTS = os.path.join("cli", "assets", "gateway", "tests")
TARGET = os.path.join(APP, "cluster_reuse.py")
TEST_FILE = os.path.join(TESTS, "test_cluster_reuse.py")

GATE = "reported = bool(observed and excess >= min_excess and z >= z_min)"
SAME_SESSION_TESTS = ["test_cross_session_flags_by_hand",
                      "test_tokens_and_dollars_come_out_net_of_the_skeleton_and_as_separate_fields"]
NO_TEXT_TESTS = ["test_no_text_enters_the_store", "test_every_stored_value_has_a_fixed_shape"]

# (name, [(old, new)], [tests that must fail])
MUTANTS = [
    ("chance control removed", [("excess = observed - null_mean", "excess = observed - 0.0")],
     ["test_a_chance_level_match_is_not_reported_as_reuse",
      "test_a_dataset_where_every_call_recurs_is_still_chance_level_when_the_marginals_explain_it"]),
    ("z gate removed", [(GATE, "reported = bool(observed and excess >= min_excess)")],
     ["test_the_z_threshold_and_the_excess_floor_both_gate_the_report"]),
    ("excess floor removed", [(GATE, "reported = bool(observed and z >= z_min)")],
     ["test_the_z_threshold_and_the_excess_floor_both_gate_the_report"]),
    # Only the shape test can see this one: the byte search looks for 6-character windows of a planted
    # sentinel, and the first 8 characters of the sorted, joined names ("Read,qzx") hold just 3 of them.
    ("tool names stored in clear", [('toolset=_h(salt, "tools", names, 8) if names else "-",',
                                     'toolset=",".join(names)[:8] if names else "-",')],
     ["test_every_stored_value_has_a_fixed_shape"]),
    ("prompt text stored as the label", [("task_class=tc.classify(body).name,", "task_class=text[:12],")],
     NO_TEXT_TESTS),
    ("store file mode 0644", [("fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)",
                               "fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)"),
                              ("os.chmod(path, 0o600)", "os.chmod(path, 0o644)")],
     ["test_the_database_file_is_0600_and_its_directory_0700",
      "test_a_pre_existing_loose_file_is_tightened_to_0600"]),
    ("store directory mode 0755", [("os.makedirs(d, mode=0o700, exist_ok=True)",
                                    "os.makedirs(d, mode=0o755, exist_ok=True)")],
     ["test_the_database_file_is_0600_and_its_directory_0700"]),
    ("loose file not tightened", [("os.chmod(path, 0o600)", "pass")],
     ["test_a_pre_existing_loose_file_is_tightened_to_0600"]),
    ("shuffle seed from the clock", [("rng = random.Random(seed * 1000 + i)",
                                      "rng = random.Random(__import__('time').time_ns() + i)")],
     ["test_analysis_is_deterministic_and_independent_of_input_order"]),
    ("same-session repeat counted as reuse",
     [("out.append(bool(e is not None and (e[1] or e[0] != sess)))", "out.append(e is not None)")],
     SAME_SESSION_TESTS),
    ("skeleton tokens not subtracted",
     [("gross_tokens = sum(max(0, o.new_tokens - skeleton_tokens) for o in flagged)",
       "gross_tokens = sum(o.new_tokens for o in flagged)")],
     ["test_tokens_and_dollars_come_out_net_of_the_skeleton_and_as_separate_fields"]),
    ("observer returns a copy", [("return body, ClusterCtx(mode, action, reason)",
                                  "return dict(body), ClusterCtx(mode, action, reason)")],
     ["test_shadow_and_on_return_the_same_object_untouched", "test_a_fault_never_reaches_the_request"]),
    ("off mode still opens the store", [('if mode == "off":', "if False:")],
     ["test_off_is_the_default_and_creates_nothing"]),
    ("faults propagate", [("except Exception as exc:", "except KeyError as exc:")],
     ["test_a_fault_never_reaches_the_request"]),
    ("tool hop not skipped", [("if lk.last_user_has_tool_result(body):", "if False:")],
     ["test_a_tool_hop_and_an_empty_turn_have_no_signature", "test_skips_are_counted_and_store_nothing"]),
    ("no-session requests observed", [("elif not session:", "elif False:")],
     ["test_skips_are_counted_and_store_nothing"]),
    ("salt ignored", [("raw = (str(salt) +", 'raw = ("" +')],
     ["test_a_signature_is_deterministic_and_the_salt_only_moves_the_toolset_hash",
      "test_two_installs_have_different_salts_so_their_files_cannot_be_matched"]),
    ("other-session count inverted",
     [('"SELECT COALESCE(SUM(sh != ?), 0), COALESCE(SUM(sh = ?), 0) FROM obs "',
       '"SELECT COALESCE(SUM(sh = ?), 0), COALESCE(SUM(sh != ?), 0) FROM obs "')],
     ["test_a_second_session_sees_the_first_and_the_same_session_does_not_count_as_other",
      "test_events_carry_counts_and_a_fixed_label_never_text"]),
    ("retention ignored", [('n = c.execute("DELETE FROM obs WHERE day < ?", (today - days,)).rowcount',
                            'n = c.execute("DELETE FROM obs WHERE day < ?", (today - days - 10000,)).rowcount')],
     ["test_retention_drops_old_days_and_keeps_new_ones"]),
    ("event claims a saving", [("overhead_ms=t.ms, detail=detail))",
                                'overhead_ms=t.ms, detail=detail, est_tokens_avoided=5, est_basis="x"))')],
     ["test_events_carry_counts_and_a_fixed_label_never_text"]),
    ("event claims it applied", [("lk.emit(sink, lk.LayerEvent(LAYER, mode, action, False,",
                                  "lk.emit(sink, lk.LayerEvent(LAYER, mode, action, True,")],
     ["test_events_carry_counts_and_a_fixed_label_never_text"]),
    ("connection opened per call", [("if conn is None:", "if True:")],
     ["test_one_connection_serves_every_call_so_no_disk_flush_lands_on_the_request_path"]),
    ("failed write not rolled back", [("c.rollback()", "pass")],
     ["test_a_failed_observation_is_rolled_back_so_the_kept_connection_stays_clean"]),
    ("ceiling counts calls without a rewrite figure",
     [("both = [o for o in priced if o.rewrite_usd is not None]", "both = list(priced)")],
     ["test_the_ceiling_prices_only_the_calls_that_carry_both_figures"]),
    ("ceiling net adds the penalty", [("round(both_saved - both_penalty, 4)", "round(both_saved + both_penalty, 4)")],
     ["test_tokens_and_dollars_come_out_net_of_the_skeleton_and_as_separate_fields"]),
    ("request connection auto-checkpoints", [('conn.execute("PRAGMA wal_autocheckpoint=0")', "pass")],
     ["test_the_request_connection_never_checkpoints"]),
    ("no background checkpointer", [("if not self._ckpt_every or self._ckpt_every <= 0:", "if True:")],
     ["test_a_background_connection_flushes_the_log_into_the_database_file",
      "test_close_stops_the_checkpoint_thread_and_a_later_call_restarts_it"]),
    ("close leaves the checkpointer running", [("self._ckpt_stop.set()", "pass")],
     ["test_close_stops_the_checkpoint_thread_and_a_later_call_restarts_it"]),
]


def _copy_tree(dst):
    shutil.copytree(os.path.join(ROOT, APP), os.path.join(dst, APP),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    os.makedirs(os.path.join(dst, TESTS))
    for name in ("conftest.py", "test_cluster_reuse.py"):
        shutil.copy2(os.path.join(ROOT, TESTS, name), os.path.join(dst, TESTS, name))
    os.makedirs(os.path.join(dst, "scripts"))
    for name in ("cluster_measure.py", "traffic_analysis.py"):
        shutil.copy2(os.path.join(ROOT, "scripts", name), os.path.join(dst, "scripts", name))


def _run(dst):
    p = subprocess.run([sys.executable, "-m", "pytest", TEST_FILE, "-q", "--tb=no", "-rf",
                        "-p", "no:cacheprovider"], cwd=dst, capture_output=True, text=True, timeout=600)
    failed = set(re.findall(r"^FAILED \S+::(\w+)", p.stdout, re.M))
    tail = [ln for ln in p.stdout.splitlines() if re.search(r"\d+ (passed|failed)", ln)]
    return p.returncode, failed, (tail[-1] if tail else p.stdout[-200:] + p.stderr[-200:])


def main():
    dst = tempfile.mkdtemp(prefix="cluster-mutants-")
    try:
        _copy_tree(dst)
        path = os.path.join(dst, TARGET)
        with open(path, encoding="utf-8") as fh:
            original = fh.read()
        rc, failed, line = _run(dst)
        print("control (unmutated copy): %s" % line)
        if rc != 0 or failed:
            print("the unmutated copy does not pass; no mutant can be judged")
            return 2
        survivors = []
        for name, edits, expect in MUTANTS:
            src = original
            for old, new in edits:
                if src.count(old) != 1:
                    print("MUTANT %-38s cannot apply: %r occurs %d times" % (name, old[:50], src.count(old)))
                    return 2
                src = src.replace(old, new)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(src)
            rc, failed, line = _run(dst)
            missing = [t for t in expect if t not in failed]
            ok = rc != 0 and not missing
            print("%-6s %-38s %s%s" % ("caught" if ok else "ALIVE", name, line,
                                       "" if ok else "   did not fail: %s" % ", ".join(missing)))
            print("         failed: %s" % (", ".join(sorted(failed)) or "none"))
            if not ok:
                survivors.append(name)
        print("%d of %d mutants caught" % (len(MUTANTS) - len(survivors), len(MUTANTS)))
        return 1 if survivors else 0
    finally:
        shutil.rmtree(dst, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
