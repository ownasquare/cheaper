#!/usr/bin/env python3
"""Mutation check for `incremental_inject`: break one guard at a time, see the NAMED test go red.

For each mutant it copies the gateway's `app/` directory and three test files into a scratch tree, applies one text
replacement to `incremental_inject.py` (asserted to occur exactly once and to change the file), runs
`test_incremental_inject.py` under pytest there, and requires the NAMED test to be among the failures. The control
(no mutation) must be green with enough tests run first. Bytecode is neither written nor read: two mutants of the same
source size written in the same second would otherwise share a `.pyc` and one would be measured against the other.

Run through heavy-run, `--local` (it needs pytest, which the remote hosts lack):
    python3 scripts/incremental_inject_mutations.py            # run the check
    python3 scripts/incremental_inject_mutations.py --list     # only print each mutant and its anchor count
Exit 0 only if the control is green and every mutant is killed by its named test.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
GATEWAY = os.path.join(ROOT, "cli", "assets", "gateway")
MODULE = os.path.join(GATEWAY, "app", "incremental_inject.py")
TEST_FILES = ("conftest.py", "layer_fixtures.py", "test_incremental_inject.py")
MIN_CONTROL_PASSED = 90

# (name, old text, new text, the test that must fail). Test names are base names: a parametrized id is stripped.
MUTANTS = [
    ("size gate: 2k is exclusive", "if est < cfg.min_tokens:", "if est <= cfg.min_tokens:",
     "test_the_two_thousand_token_boundary_is_exact"),
    ("atomic tools are condensed", "if tool in cfg.atomic:", "if False:",
     "test_a_tool_can_be_marked_atomic_by_configuration"),
    ("a tool without a route is condensed", "if route is None or (cfg.only is not None and tool not in cfg.only):",
     "if False:", "test_only_restricts_the_tools_to_the_named_ones"),
    ("an error result is condensed", 'if b.get("is_error") or why or tid not in uses', "if why or tid not in uses",
     "test_results_that_must_be_seen_whole_pass_through"),
    ("a refetch is not pinned", "if prior is not None:", "if False:",
     "test_a_full_reread_after_the_manifest_is_a_logged_miss_and_is_never_condensed_again"),
    ("the 10 % limit is inclusive", "m / n > cfg.miss_limit", "m / n >= cfg.miss_limit",
     "test_the_tool_disables_itself_only_ABOVE_ten_percent_of_at_least_twenty_manifests"),
    ("the sample floor is exclusive", "n >= cfg.min_samples and", "n > cfg.min_samples and",
     "test_the_tool_disables_itself_only_ABOVE_ten_percent_of_at_least_twenty_manifests"),
    ("a disabled tool is still condensed", "if not st.health.allowed(tool):", "if False:",
     "test_the_tool_disables_itself_only_ABOVE_ten_percent_of_at_least_twenty_manifests"),
    ("the kill header is ignored", 'if names & {"all", "1", "true", "yes", layer}:', "if False:",
     "test_the_kill_switch"),
    ("a typo means on", 'return raw if raw in lk.MODES else "off"\n\n\ndef mode(',
     'return raw if raw else "off"\n\n\ndef mode(', "test_the_kill_switch"),
    ("CHEAPER_LAYERS_DISABLE is ignored",
     'if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in lk._TRUTHY:\n        return "off"\n    kill',
     'if False:\n        return "off"\n    kill', "test_the_kill_switch"),
    ("shadow rewrites the request", "                if on:\n                    nb = dict(b)",
     "                if True:\n                    nb = dict(b)", "test_shadow_decides_but_never_changes_the_request"),
    ("history is not replayed", "if not e.manifested:\n                    continue",
     "if not e.manifested or e not in plan.first:\n                    continue",
     "test_a_full_reread_after_the_manifest_is_a_logged_miss_and_is_never_condensed_again"),
    ("a resumed session is not exempt", "if created and present:", "if False and present:",
     "test_a_session_whose_first_request_already_has_results_is_exempt_for_good"),
    ("an unseen history result is decided late", "if mi != last_user:", "if False:",
     "test_a_request_that_skipped_the_layer_leaves_a_hole_and_the_session_stands_down"),
    ("thinking requested is ignored", "if lk.has_thinking(body):", "if False:",
     "test_thinking_requested_or_present_in_history_stands_the_layer_down_before_any_state"),
    ("thinking in history is ignored", "if _thinking_in_history(msgs):", "if False:",
     "test_thinking_requested_or_present_in_history_stands_the_layer_down_before_any_state"),
    ("the full text is not cached", "        st.cache.put(fp, text)", "        pass",
     "test_an_on_session_keeps_the_full_text_and_two_sessions_share_one_entry"),
    ("a follow-up turn is not spent", "spent = total_in if followups and applied else 0", "spent = 0",
     "test_a_followup_turn_is_recorded_as_spent_its_whole_prompt_and_not_as_a_saving"),
    ("a shadow row claims a saving", "tokens_avoided=first if applied else 0", "tokens_avoided=first",
     "test_shadow_rows_carry_zero_avoided_and_the_hypothetical_in_detail"),
    ("the resent row shares the layer name", "record_event(LAYER_RESENT,", "record_event(LAYER,",
     "test_a_later_request_writes_a_resent_row_under_its_own_layer_name_at_the_read_rate"),
    ("context_management is stacked", 'if isinstance(body.get("context_management"), dict):', "if False:",
     "test_no_session_context_management_and_bad_shape_skip"),
    ("no session is accepted", '        if not session:\n            plan.skip = "no_session"',
     '        if False:\n            plan.skip = "no_session"', "test_no_session_context_management_and_bad_shape_skip"),
    ("an image result is condensed", 'return "", "non_text"', "continue",
     "test_an_image_block_and_an_orphan_result_pass_through"),
    ("a reversed line range is accepted", "if a < 1 or b < a:", "if a < 1:",
     "test_bad_specs_are_refused_with_a_reason_and_never_raise"),
    ("a slice is not truncated", "        trunc = len(out) > cap", "        trunc = False",
     "test_a_slice_is_cut_at_the_token_budget_and_says_so"),
    ("the cache is FIFO not LRU", "                self._d.move_to_end(fp)", "                pass",
     "test_the_cache_is_content_keyed_lru_and_bounded_in_bytes_and_entries"),
    ("a manifest is unbounded",
     'return out if len(out) <= MANIFEST_MAX_CHARS else out[: MANIFEST_MAX_CHARS - 1] + "\\u2026"', "return out",
     "test_a_manifest_is_a_pure_function_of_its_inputs_and_is_bounded"),
    ("a switch to shadow does not count the flip",
     "                    if e.sent_manifest:\n                        plan.flips += 1",
     "                    if False:\n                        plan.flips += 1",
     "test_a_session_that_is_switched_to_shadow_counts_the_flip_and_changes_nothing"),
    ("a narrowed fetch is a miss", "narrowed = _narrowed(route, inp, porig) and fp != pfp", "narrowed = False",
     "test_a_narrowed_fetch_is_a_slice_not_a_miss_and_is_not_condensed_either"),
]


def base_names(output: str) -> set:
    """The failing test functions in a pytest `-rf` summary, parametrized ids stripped."""
    return {re.sub(r"\[.*$", "", n) for n in re.findall(r"^FAILED [^:\s]+::(\S+)", output, re.M)}


def run_tests(root: str):
    cmd = [sys.executable, "-B", "-m", "pytest", os.path.join(root, "tests", "test_incremental_inject.py"), "-q",
           "-p", "no:cacheprovider", "-rf", "--no-header"]
    for d, _, _ in os.walk(root):
        if os.path.basename(d) == "__pycache__":
            shutil.rmtree(d, ignore_errors=True)
    p = subprocess.run(cmd, capture_output=True, text=True, cwd=root, timeout=900,
                       env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    out = p.stdout + p.stderr
    m = re.search(r"(\d+) passed", out)
    return p.returncode, int(m.group(1)) if m else 0, base_names(out), out


def main(argv) -> int:
    text = open(MODULE, encoding="utf-8").read()
    if "--list" in argv:
        for name, old, new, test in MUTANTS:
            print("%d  %-48s %s" % (text.count(old), name, test))
        return 0
    tmp = tempfile.mkdtemp(prefix="inject-mut-")
    root = os.path.join(tmp, "gateway")
    shutil.copytree(os.path.join(GATEWAY, "app"), os.path.join(root, "app"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    os.makedirs(os.path.join(root, "tests"))
    for f in TEST_FILES:
        shutil.copy(os.path.join(GATEWAY, "tests", f), os.path.join(root, "tests", f))
    target = os.path.join(root, "app", "incremental_inject.py")
    rc, passed, failed, out = run_tests(root)
    print("CONTROL rc=%d passed=%d failed=%s" % (rc, passed, sorted(failed)))
    if rc != 0 or passed < MIN_CONTROL_PASSED:
        print(out[-3000:])
        return 2
    bad = []
    for name, old, new, test in MUTANTS:
        if text.count(old) != 1 or old == new:
            print("ANCHOR-ERROR  %-48s occurs %d times" % (name, text.count(old)))
            bad.append(name)
            continue
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(text.replace(old, new))
        rc, passed, failed, out = run_tests(root)
        killed = test in failed
        print("%-8s %-48s named test %s; %d failing" % ("KILLED" if killed else "SURVIVED", name,
                                                         "red" if killed else "GREEN", len(failed)))
        if not killed:
            bad.append(name)
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(text)
    rc, passed, failed, out = run_tests(root)
    print("RESTORED rc=%d passed=%d" % (rc, passed))
    print("SUMMARY mutants=%d killed=%d not_killed=%s" % (len(MUTANTS), len(MUTANTS) - len(bad), bad))
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if not bad and rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
