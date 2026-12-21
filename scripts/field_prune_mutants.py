#!/usr/bin/env python3
"""Mutation check for field_prune.py and scripts/field_prune_measure.py.

For each mutant: copy the sources into a temp tree (never the working tree, so an auto-commit cannot capture a
broken line), break ONE line, run the owning test file, and require that the NAMED test goes red. A mutant whose
named test stays green is a survivor and exits 1. The baseline must be green first, or nothing is concluded.

Run it through heavy-run, one command, one queue wait:
    heavy-run.py --local --reason "field_prune mutation check" -- python3 scripts/field_prune_mutants.py
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LIB, MEAS = "cli/assets/gateway/app/field_prune.py", "scripts/field_prune_measure.py"
T_LIB, T_MEAS = "cli/assets/gateway/tests/test_field_prune.py", "cli/assets/gateway/tests/test_field_prune_measure.py"

# (id, file, anchor, replacement, owning test file, names that must go red)
MUTANTS = [
    # `if len(obs) < self.min_obs:` is NOT a mutant here: removing it survives, because the per-path count below it
    # (`n >= self.min_obs`) enforces the same bound, so it is an equivalent mutant. The count is what is mutated.
    ("L01 a path seen in too few results can be dead", LIB,
     "return {h for h, n in present.items() if n >= self.min_obs and h not in refd}, len(obs)",
     "return {h for h, n in present.items() if n >= 1 and h not in refd}, len(obs)", T_LIB,
     ["test_a_path_seen_in_fewer_than_min_obs_results_is_never_pruned"]),
    ("L02 required override ignored", LIB,
     "protected = {p for p in info if any(p[:i] in req_roots for i in range(1, len(p) + 1))}", "protected = set()", T_LIB,
     ["test_the_required_override_wins_by_argument_and_by_environment"]),
    ("L03 descendants not required dead", LIB, "and all(all_dead(q) for q in children.get(p, ()))", "and True", T_LIB,
     ["test_a_key_never_seen_before_is_never_pruned_and_pins_its_parent"]),
    ("L04 memo lookup off", LIB, "if key in self._memo:", "if False:", T_LIB,
     ["test_a_decision_is_taken_once_and_a_resend_returns_the_same_object"]),
    ("L05 results in history decided", LIB, "li = lk.last_user_index(body)",
     'li = max((i for i, m in enumerate(msgs) if isinstance(m, dict) and m.get("role") == "user" '
     'and isinstance(m.get("content"), list)), default=None)', T_LIB,
     ["test_a_result_first_seen_in_history_is_never_decided"]),
    ("L06 late reference never counted", LIB, "late = (d.pruned & new)", "late = (d.pruned - new)", T_LIB,
     ["test_a_pruned_path_the_model_later_references_is_counted_once_as_a_late_reference"]),
    ("L07 a bool always matches by value", LIB, "        if v is None or isinstance(v, bool):\n            return False",
     "        if v is None:\n            return False\n        if isinstance(v, bool):\n            return True", T_LIB,
     ["test_values_match_for_strings_and_numbers_but_never_for_bool_or_null"]),
    ("L08 short keys match by name", LIB, "if len(key) < MIN_NAME_LEN:", "if False:", T_LIB,
     ["test_a_short_key_is_never_matched_by_name_so_it_must_be_quoted_by_value"]),
    ("L09 error and status results decided", LIB,
     'if b.get("is_error") or b.get("toolset_name") or b.get("status"):', "if False:", T_LIB,
     ["test_results_that_are_not_plain_successful_json_objects_are_left_alone"]),
    ("L10 on not clamped", LIB, 'if m == "on":', "if False:", T_LIB, ["test_on_is_clamped_to_shadow_and_counted"]),
    ("L11 empty session accepted", LIB, "if not session:", "if False:", T_LIB,
     ["test_an_empty_session_a_foreign_shape_and_off_do_nothing_and_keep_nothing"]),
    ("L12 re-issue never counted", LIB, "if o.call and not o.reissued and _reissues(m, o.call):", "if False:", T_LIB,
     ["test_the_same_call_made_again_after_a_would_prune_decision_is_counted_as_a_reissue"]),
    ("L13 session bound off", LIB, "while len(self._sessions) > self.max_sessions:", "while False:", T_LIB,
     ["test_sessions_decisions_and_tools_are_bounded_and_evictions_are_counted"]),
    ("L14 digest not in the memo key", LIB, "key = (session, tid, dg)", 'key = (session, tid, "")', T_LIB,
     ["test_the_same_id_with_different_content_is_a_new_decision"]),
    ("L15 unobserved results count", LIB, "o.turns >= 1", "True", T_LIB,
     ["test_a_result_needs_a_following_assistant_turn_to_count_as_observed"]),
    ("L16 thinking text ignored", LIB, "out.append(th)", 'out.append("")', T_LIB,
     ["test_references_in_a_tool_use_input_and_in_thinking_text_count"]),
    ("L17 tool_use input ignored", LIB, 'out.append(_dumps(b.get("input")))', 'out.append("")', T_LIB,
     ["test_references_in_a_tool_use_input_and_in_thinking_text_count"]),
    ("L18 a referenced path can be dead", LIB, "n >= self.min_obs and h not in refd", "n >= self.min_obs", T_LIB,
     ["test_an_unused_field_is_omitted_and_a_used_field_is_kept"]),
    ("L19 an absent result ends its tracking", LIB, 'c.bump("obs.result_absent")',
     'o.turns = self.scan_turns; c.bump("obs.result_absent")', T_LIB,
     ["test_a_shorter_request_of_the_same_session_does_not_end_the_tracking_of_a_result"]),
    ("S01 unreferenced bytes counts a descendant twice", MEAS, "or any(p[:i] in roots for i in range(1, len(p))):", ":",
     T_MEAS, ["test_unreferenced_bytes_matches_what_pruning_those_subtrees_actually_removes"]),
    ("S02 no short-SHA needle for a pull request", MEAS,
     '                out.append(re.escape(sha[:7]))\n        ref = (d.get("head") or {}).get("ref")',
     '                pass\n        ref = (d.get("head") or {}).get("ref")', T_MEAS,
     ["test_needles_cite_a_pull_request_by_number_sha_and_branch_but_never_by_a_bare_number"]),
    ("S03 citation windows not merged", MEAS, "if merged and a <= merged[-1][1]:", "if False:", T_MEAS,
     ["test_citation_windows_are_bounded_merged_and_empty_when_nothing_cites_the_object"]),
    ("S04 control offset ignored", MEAS, "(i + offset) % n", "i", T_MEAS,
     ["test_the_negative_control_follows_each_result_with_another_objects_citations"]),
    ("S05 URL bytes filed as content", MEAS, 'out["url"] += pi.nbytes', 'out["content"] += pi.nbytes', T_MEAS,
     ["test_structural_classes_add_up_and_name_each_field_by_what_it_is"]),
    ("S07 referenced leaves never counted", MEAS,
     'res["referenced_leaves"] = sum(1 for p in hits["name_or_value"] if info[p].leaf) if cited else None',
     'res["referenced_leaves"] = 0 if cited else None', T_MEAS,
     ["test_a_short_sha_and_a_date_quoted_in_part_are_misses_of_the_whole_value_proxy"]),
    ("S06 short SHA never counted", MEAS, 'kind = "sha7" if _SHA7.fullmatch(v[:7]) and v[:7] in cited else \\',
     'kind = "sha7" if False else \\', T_MEAS,
     ["test_a_short_sha_and_a_date_quoted_in_part_are_misses_of_the_whole_value_proxy"]),
]


def run_pytest(root: Path, test_file: str) -> tuple:
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rf", test_file],
                       cwd=root, capture_output=True, text=True, timeout=300,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    failed = {re.split(r"[\[ ]", m.group(1))[0] for m in re.finditer(r"^FAILED \S+?::(\S+)", p.stdout, re.M)}
    summary = (p.stdout.strip().splitlines() or [""])[-1]
    run_pytest.last_output = p.stdout + p.stderr
    return p.returncode, failed, summary


run_pytest.last_output = ""


def main() -> int:
    repo = Path(__file__).resolve().parents[1]
    tmp = Path(tempfile.mkdtemp(prefix="fp-mutants-"))
    try:
        for d in ("cli/assets/gateway/app", "cli/assets/gateway/tests", "scripts"):
            shutil.copytree(repo / d, tmp / d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for t in (T_LIB, T_MEAS):
            rc, failed, summary = run_pytest(tmp, t)
            print(f"baseline {t.rsplit('/', 1)[1]}: {summary}")
            if rc != 0 or failed:
                print("BASELINE NOT GREEN, no mutant was run. Last 60 lines of pytest output:")
                print("\n".join(run_pytest.last_output.splitlines()[-60:]))
                return 2
        survivors, errors = 0, 0
        for mid, f, old, new, tf, expect in MUTANTS:
            path = tmp / f
            src = path.read_text()
            if src.count(old) != 1:
                print(f"{mid}: ANCHOR FOUND {src.count(old)} TIMES, not 1")
                errors += 1
                continue
            path.write_text(src.replace(old, new))
            try:
                rc, failed, summary = run_pytest(tmp, tf)
            finally:
                path.write_text(src)
            hit = [n for n in expect if n in failed]
            ok = len(hit) == len(expect)
            survivors += 0 if ok else 1
            print(f"{mid}: {'KILLED' if ok else 'SURVIVED'} by {sorted(failed) if failed else 'nothing'}  [{summary}]")
        print(f"{len(MUTANTS) - survivors - errors} of {len(MUTANTS)} killed by their named test, "
              f"{survivors} survived, {errors} anchor errors")
        return 1 if survivors or errors else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
