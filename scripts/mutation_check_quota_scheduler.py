#!/usr/bin/env python3
"""Mutation check for cli/assets/gateway/app/quota_scheduler.py.

Copies the gateway's app/ and tests/ into a temp directory (the working tree is never touched), runs
`tests/test_quota_scheduler.py` once unmutated as the control, then applies one mutant at a time to the
COPY and requires the named test to go red. A mutant that leaves the suite green, or that fails some
other test but not the named one, SURVIVED and the script exits 1. Every mutant's anchor must occur
exactly once, or the script stops (an anchor that matches nothing would be a mutant never applied).

Usage:  QUOTA_PYTHON=<python with pytest, fastapi, httpx> python3 scripts/mutation_check_quota_scheduler.py
Run it through heavy-run --local. Prints counts and test names only.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GATEWAY = os.path.join(HERE, "..", "cli", "assets", "gateway")
PY = os.environ.get("QUOTA_PYTHON", sys.executable)
MOD = "app/quota_scheduler.py"
GRID = "test_urgent_is_never_delayed_and_neither_is_an_interactive_request_over_the_whole_grid"

# (id, anchor, replacement, the test that must go red)
MUTANTS = [
    ("and_to_or", "if self._r_streak >= self.confirm and c_now:", "if self._r_streak >= self.confirm or c_now:",
     "test_repetition_alone_does_not_abort"),
    ("urgent_may_be_delayed", "if cls == CLASS_BACKGROUND and not urgent:", "if cls == CLASS_BACKGROUND:", GRID),
    ("interactive_may_be_delayed", "if cls == CLASS_BACKGROUND and not urgent:", "if not urgent:", GRID),
    ("unknown_is_acted_on", "if not isinstance(headroom, Headroom) or not headroom.known:",
     "if not isinstance(headroom, Headroom):", "test_unknown_headroom_is_never_low_and_never_full"),
    ("stale_reading_kept", "if hr is None or now > hr.valid_until:", "if hr is None:",
     "test_a_reading_expires_at_its_reset_and_at_the_max_age"),
    ("allow_list_widened", "for name in RATE_HEADERS:", 'for name in (*RATE_HEADERS, "x-api-key"):',
     "test_extract_keeps_only_the_allow_list_and_clips_long_values"),
    ("tool_use_not_skipped", 'self.skip = self.skip or "tool_use"', "pass",
     "test_a_tool_use_stream_is_skipped_and_never_aborted"),
    ("no_confirmation", "confirm: int = 2,", "confirm: int = 1,",
     "test_a_block_repeated_only_at_the_very_end_is_not_cut_but_a_continuing_loop_is"),
    ("no_signoff_overlap", "_SIGNOFF_OVERLAP = 48", "_SIGNOFF_OVERLAP = 0",
     "test_a_sign_off_split_across_chunks_is_still_seen"),
    ("soft_stop_stacks", "if SOFT_STOP_STEM in text or budget_stem in text:", "if SOFT_STOP_STEM in text:",
     "test_the_soft_stop_never_stacks_with_the_budget_hint_or_with_itself"),
    ("soft_stop_on_tools", '    if lk.has_tools(body):\n        return SoftStopPlan(False, "has_tools")',
     '    if False:\n        return SoftStopPlan(False, "has_tools")',
     "test_soft_stop_skips_exactly_where_the_budget_layer_skips"),
    ("row_claims_a_saving", "record_event(LAYER, tokens_avoided=0,", "record_event(LAYER, tokens_avoided=1,",
     "test_a_row_is_written_only_when_there_is_something_to_say"),
    ("on_acts_on_delay", 'if mode == "on" and dec.action == "soft_stop":', 'if mode == "on" and dec.action != "none":',
     "test_on_never_acts_on_delay_or_downgrade_it_needs_the_handler_for_those"),
    ("shadow_changes_the_body", 'if mode == "on" and dec.action == "soft_stop":',
     'if mode != "off" and dec.action == "soft_stop":',
     "test_shadow_records_the_decision_and_never_changes_the_request"),
    ("429_without_headers_unknown", "if best is None and ra is None and code != 429:",
     "if best is None and ra is None:", "test_a_429_with_no_headers_is_exhausted_not_unknown"),
    ("retry_after_not_exhaustion", "(self.retry_after_s or 0.0) > 0.0", "False",
     "test_retry_after_as_seconds_and_as_an_http_date"),
    ("router_imported", "import output_budget\n", "import output_budget\nimport router\n",
     "test_it_imports_nothing_from_the_router_the_fingerprints_the_store_or_the_metrics"),
    ("watch_ignores_tool_block", "                watch.note_unsafe_block()\n", "                pass\n",
     "test_watch_event_turns_sse_events_into_a_verdict_and_skips_a_tool_use_block"),
    ("feed_ignores_the_switch",
     'if isinstance(usage, dict) and lk.layer_mode(LAYER, request_headers, env) != "off":',
     "if isinstance(usage, dict):",
     "test_the_handler_feed_is_a_no_op_while_off_and_copies_only_the_allow_list_when_on"),
]


def pytest_failures(root):
    r = subprocess.run([PY, "-m", "pytest", "tests/test_quota_scheduler.py", "-q", "-p", "no:cacheprovider",
                        "-rf", "--no-header"], cwd=root, capture_output=True, text=True)
    names = set(re.findall(r"^FAILED \S+?::(\w+)", r.stdout, re.M))
    summary = [l for l in r.stdout.splitlines() if re.search(r"\b(passed|failed|error)", l)][-1:]
    return r.returncode, names, summary


def main():
    tmp = tempfile.mkdtemp(prefix="quota-mutation-")
    try:
        root = os.path.join(tmp, "gateway")
        shutil.copytree(os.path.join(GATEWAY, "app"), os.path.join(root, "app"))
        shutil.copytree(os.path.join(GATEWAY, "tests"), os.path.join(root, "tests"))
        src = open(os.path.join(root, MOD), encoding="utf-8").read()
        rc, names, summ = pytest_failures(root)
        print("control (unmutated):", summ, "exit", rc)
        if rc != 0 or not summ:
            print("CONTROL IS NOT GREEN: the instrument is broken, no mutant result means anything")
            return 2
        survivors = 0
        for mid, old, new, must in MUTANTS:
            n = src.count(old)
            if n != 1:
                print(f"{mid}: ANCHOR OCCURS {n} TIMES, expected 1")
                return 3
            open(os.path.join(root, MOD), "w", encoding="utf-8").write(src.replace(old, new))
            rc, names, summ = pytest_failures(root)
            caught = rc != 0 and must in names
            survivors += 0 if caught else 1
            print(f"{mid:30s} {'CAUGHT' if caught else 'SURVIVED'}  named test red: {must in names}  "
                  f"tests red: {len(names)}")
        open(os.path.join(root, MOD), "w", encoding="utf-8").write(src)
        print(f"{len(MUTANTS) - survivors} of {len(MUTANTS)} mutants caught by their named test")
        return 1 if survivors else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
