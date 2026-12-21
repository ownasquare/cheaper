#!/usr/bin/env python3
"""Mutation check for cli/assets/gateway/app/prompt_compress.py.

For each mutation: break the exact line an assertion reads, run the test file, and require the NAMED test to go red.
The module is restored with `git checkout -- <path>` and `git diff --quiet` is asserted, so commit the module before
running this. Never uses `git stash`. Run it as ONE heavy-run job (it starts pytest itself):

  HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run /Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py \
    --local --reason prompt_compress-mutation-check -- /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 \
    scripts/prompt_compress_mutation_check.py

Exit 0 when the unmutated run is green and every mutation is caught by its named test; 1 otherwise.
"""
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
MOD = "cli/assets/gateway/app/prompt_compress.py"
TESTS = "cli/assets/gateway/tests/test_prompt_compress.py"

# (id, old text that must occur exactly once, replacement, test names that must fail)
MUTATIONS = [
    ("low_bound_inclusive", "max(recent) <= low", "max(recent) < low",
     ["test_a_score_exactly_at_the_low_bound_counts_as_low_and_one_above_breaks_the_run"]),
    ("min_turns_exact", "len(recent) >= min_turns and", "len(recent) > min_turns and",
     ["test_a_segment_is_stably_low_only_after_min_turns_low_turns_of_that_class", "test_nothing_is_marked_one_turn_early"]),
    ("declaration_ignored", "pinned or dig not in declared or not text.strip()", "pinned or not text.strip()",
     ["test_without_a_declaration_nothing_is_ever_marked_and_everything_is_required",
      "test_a_required_segment_is_never_scored_or_marked_even_at_zero_relevance"]),
    ("cache_control_ignored", 'text, pinned = b["text"], "cache_control" in b', 'text, pinned = b["text"], False',
     ["test_a_block_that_carries_cache_control_is_required_even_when_declared"]),
    ("required_still_scored", "        if required:\n", "        if False:\n",
     ["test_a_required_segment_is_never_scored_or_marked_even_at_zero_relevance"]),
    ("size_cap_ignored", "or not text.strip() or len(text) > MAX_JUDGE_CHARS", "or not text.strip()",
     ["test_a_string_system_is_one_segment_and_a_segment_over_the_size_cap_is_required"]),
    ("critical_class_judged", "    if cls.name in tc.CRITICAL:\n", "    if False:\n",
     ["test_every_skip_reason_judges_and_marks_nothing"]),
    ("first_call_pays_penalty", "if changed and not first_call:", "if changed:",
     ["test_a_seeded_tracker_on_a_first_call_is_a_pin_candidate_and_costs_nothing"]),
    ("horizon_inverted", "elif be is not None and be <= HORIZON_CALLS:", "elif be is not None and be >= HORIZON_CALLS:",
     ["test_a_big_unrelated_block_pays_back_inside_a_median_session_and_a_small_one_does_not"]),
    ("prefix_check_ignored", "    elif risk:\n", "    elif False:\n",
     ["test_a_switch_after_thinking_on_a_preserved_thinking_model_is_blocked_by_the_prefix_check"]),
    ("fable_read_price", '(re.compile(r"(?:fable|mythos)-5-[12](?!\\d)"), 0.025),',
     '(re.compile(r"(?:fable|mythos)-5-[12](?!\\d)"), 0.1),',
     ["test_the_read_multiplier_follows_the_providers_price_table"]),
    ("fable_400_softened", '|mythos-5-1(?!\\d)"), "400"),', '|mythos-5-1(?!\\d)"), "possible_400"),',
     ["test_a_changed_system_after_thinking_is_a_400_only_on_the_preserved_thinking_models"]),
    ("empty_turn_scores_zero", "    if not n:\n        return 100", "    if not n:\n        return 0",
     ["test_a_turn_with_nothing_to_judge_by_scores_100_so_the_answer_errs_toward_keeping"]),
    ("relevance_union", "len(turn_vocab & seg_vocab)", "len(turn_vocab | seg_vocab)",
     ["test_a_segment_about_the_turn_scores_high_and_an_unrelated_one_scores_zero"]),
    ("write_premium_dropped", "return steady * (w + (n_calls - 1) * r) / (n_calls * r)", "return steady",
     ["test_the_relayed_numbers_are_reproduced_from_the_step_one_figures"]),
    ("skipped_turn_resets_set", '            if p.reason == "ok":\n', "            if True:\n",
     ["test_a_skipped_turn_does_not_reset_the_remembered_set"]),
    ("harm_never_counted", "if score_by.get(d, 0) > LOW)", "if score_by.get(d, 0) > 100)",
     ["test_an_unchanged_set_is_held_and_a_reversal_pays_the_switch_again_and_shows_the_harm"]),
    ("disable_switch_ignored", '    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in _TRUTHY:\n        return "off"\n    kill',
     '    if False:\n        return "off"\n    kill', ["test_default_off_typo_off_and_the_three_switches"]),
    ("empty_tracker_dropped", "    trk = DEFAULT if tracker is None else tracker\n    with lk.timed() as t:",
     "    trk = tracker or DEFAULT\n    with lk.timed() as t:",
     ["test_an_empty_tracker_passed_in_is_used_and_not_replaced_by_the_shared_one"]),
    ("body_copied", "    return body, Ctx(mode, p, session)", "    return dict(body), Ctx(mode, p, session)",
     ["test_the_body_comes_back_as_the_same_object_and_unchanged_in_every_mode"]),
]


def run_tests() -> tuple:
    r = subprocess.run([sys.executable, "-m", "pytest", TESTS, "-q", "-p", "no:cacheprovider", "--no-header", "-rfE"],
                       cwd=ROOT, capture_output=True, text=True)
    failed = {re.sub(r"\[.*$", "", m.group(1)) for m in re.finditer(r"^(?:FAILED|ERROR) \S+::(\S+)", r.stdout, re.M)}
    return r.returncode, failed, r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""


def restore() -> None:
    subprocess.run(["git", "checkout", "--", MOD], cwd=ROOT, check=True)
    if subprocess.run(["git", "diff", "--quiet", "--", MOD], cwd=ROOT).returncode != 0:
        raise SystemExit("restore failed: the module differs from the index")


def main() -> int:
    if subprocess.run(["git", "diff", "--quiet", "--", MOD], cwd=ROOT).returncode != 0:
        print("commit the module first: it has uncommitted changes")
        return 1
    code, failed, tail = run_tests()
    print("unmutated: rc=%s failed=%d | %s" % (code, len(failed), tail))
    if code != 0:
        return 1
    src = (ROOT / MOD).read_text()
    bad = 0
    for mid, old, new, names in MUTATIONS:
        if src.count(old) != 1:
            print("%-26s SKIPPED: anchor occurs %d times (needs exactly 1)" % (mid, src.count(old)))
            bad += 1
            continue
        try:
            (ROOT / MOD).write_text(src.replace(old, new))
            code, failed, tail = run_tests()
        finally:
            restore()
        missing = [n for n in names if n not in failed]
        ok = code != 0 and not missing
        bad += 0 if ok else 1
        print("%-26s %s | failed names=%d | %s%s" % (mid, "CAUGHT" if ok else "SURVIVED/UNNAMED", len(failed), tail,
                                                    "" if ok else " | not red: " + ", ".join(missing)))
    print("mutations: %d, not caught by their named test: %d" % (len(MUTATIONS), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
