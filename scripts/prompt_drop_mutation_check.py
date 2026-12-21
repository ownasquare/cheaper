#!/usr/bin/env python3
"""Mutation check for prompt_drop.py: break one guard at a time, in a scratch copy, and require the NAMED test to go red.

Each mutant is (name, anchor, replacement, test expected to fail). The anchor must occur exactly once in the module,
or the run stops: an anchor that matched nothing would "pass" a mutant that was never applied. The control (no
mutation) must be green first. Nothing in the repo is edited: the app and tests folders are copied to a temporary
directory and every mutant runs there. This checks the tests, not the layer's value.

Usage: python3 scripts/prompt_drop_mutation_check.py [--runner SCRIPT]   (run it through heavy-run; needs pytest)
--runner swaps the pytest command for a script (absolute, or relative to scripts/) that prints
`FAIL <test name>` per failing test and exits non-zero on any.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GW = os.path.join(HERE, "..", "cli", "assets", "gateway")
MOD = os.path.join("app", "prompt_drop.py")
T = "test_"

MUTANTS = [
    ("tail_merge_removed", "    if len(cuts) > 1 and len(text) - cuts[-1] < min_chars:\n        cuts.pop()",
     "    if False:\n        cuts.pop()", T + "a_short_tail_is_merged_too"),
    ("fence_ignored", "        elif fence is None:\n            if _TAG_CLOSE.match(bare):",
     "        elif True:\n            if _TAG_CLOSE.match(bare):", T + "a_heading_inside_a_fenced_code_block_is_not_a_split"),
    ("nested_tag_splits", "                if depth == 0 and pos > 0:\n                    offs.append(pos)\n                depth += 1",
     "                if pos > 0:\n                    offs.append(pos)\n                depth += 1",
     T + "top_level_xml_sections_split_and_nested_ones_do_not"),
]

MUTANTS += [
    ("min_chars_off_by_one", "        if o - cuts[-1] >= min_chars:", "        if o - cuts[-1] > min_chars:",
     T + "a_section_of_exactly_min_chars_closes_its_piece_and_one_char_less_does_not"),
    ("generic_words_kept", "if df[w] <= DF_MAX", "if True", T + "generic_words_are_not_distinctive_and_each_theme_is"),
    ("terms_unbounded", "[:MAX_TERMS]", "", T + "terms_are_lowercase_bounded_and_letters_only"),
    ("terms_not_lowercased", "{w.lower() for w in _WORD.findall(text)}", "{w for w in _WORD.findall(text)}",
     T + "terms_are_lowercase_bounded_and_letters_only"),
    ("cache_anchor_ignored", 'out.append((i, b["text"], "cache_control" in b))', 'out.append((i, b["text"], False))',
     T + "a_string_system_is_one_block_and_a_list_keeps_its_block_indexes"),
    ("memo_unbounded", "while len(_MEMO) > _MEMO_MAX:", "while False:", T + "the_segment_memo_is_bounded"),
    ("tool_call_unread", '        elif b.get("type") == "tool_use":', "        elif False:",
     T + "turn_text_is_the_last_user_text_and_the_last_assistant_text_and_tool_call"),
    ("mode_accepts_any_value", "return raw if raw in lk.MODES else OFF", "return raw",
     T + "the_mode_is_the_layer_kit_mode_before_and_after_the_layer_is_registered"),
]

MUTANTS += [
    ("wilson_zero_n_is_safe", "    if n <= 0:\n        return 1.0\n    p = min", "    if n <= 0:\n        return 0.0\n    p = min",
     T + "wilson_upper_is_one_without_sessions_and_shrinks_with_evidence"),
    ("min_sessions_floored", "return int(math.ceil(z * z * (1.0 / max_rate - 1.0)))",
     "return int(z * z * (1.0 / max_rate - 1.0))", T + "two_percent_needs_133_silent_sessions_and_not_one_fewer"),
    ("gain_drops_a_read", "return d * (write + (calls - 1) * read)", "return d * (write + calls * read)",
     T + "session_gain_is_the_write_not_made_plus_a_read_not_made_per_later_call"),
    ("penalty_uses_write_only", "return max(0.0, prefix_tokens) * (write - read)", "return max(0.0, prefix_tokens) * write",
     T + "switch_penalty_is_the_prefix_written_instead_of_read"),
    ("breakeven_keeps_the_dropped_tokens", "max(0.0, prefix_tokens - d) * (write - read) / (d * read)",
     "max(0.0, prefix_tokens) * (write - read) / (d * read)", T + "switch_breakeven_calls_known_answers"),
    ("flip_counts_one_read_too_many", "return d * (write + (k - 2) * read) - prefix_tokens * (write - read)",
     "return d * (write + (k - 1) * read) - prefix_tokens * (write - read)",
     T + "flip_net_is_the_saving_until_the_restore_minus_the_rewrite"),
    ("restore_before_call_two", "    k = max(2, int(restore_call))", "    k = int(restore_call)",
     T + "flip_net_is_the_saving_until_the_restore_minus_the_rewrite"),
    ("flip_probability_wrong_denominator", "    return g / (g - f)", "    return g / (g + f)",
     T + "max_flip_probability_known_answer_and_edges"),
]

MUTANTS += [
    ("window_unchecked", "if dq is None or len(dq) < self.window:", "if dq is None or len(dq) < 1:",
     T + "zero_relevance_is_unknown_until_a_full_window_and_then_true_for_a_silent_segment"),
    ("any_instead_of_all", "return all(x < MIN_HITS for x in dq)", "return any(x < MIN_HITS for x in dq)",
     T + "a_relevant_turn_inside_the_window_blocks_and_ages_out_of_it"),
    ("default_overwrites_class", "            if cls != tc.DEFAULT:\n                st.last_cls = cls",
     "            if True:\n                st.last_cls = cls",
     T + "a_tool_result_turn_keeps_the_class_of_the_last_human_turn_and_a_default_human_turn_stays_default"),
    ("human_default_inherits", "        if has_text or not session:\n            return cls", "        if not session:\n            return cls",
     T + "a_tool_result_turn_keeps_the_class_of_the_last_human_turn_and_a_default_human_turn_stays_default"),
    ("relevance_counted_twice", "if sc >= MIN_HITS and d not in st.ever:", "if sc >= MIN_HITS:",
     T + "only_mature_sessions_seen_from_their_start_feed_the_cross_session_counts"),
    ("mid_conversation_counted", "                if st.early:\n                    c = self._cls.setdefault(st.first, [0, 0, 0])",
     "                if True:\n                    c = self._cls.setdefault(st.first, [0, 0, 0])",
     T + "only_mature_sessions_seen_from_their_start_feed_the_cross_session_counts"),
    ("critical_start_is_a_flip", "cls in tc.CRITICAL and st.first not in tc.CRITICAL and not st.flipped",
     "cls in tc.CRITICAL and not st.flipped",
     T + "a_critical_turn_after_a_shortenable_start_is_one_flip_counted_when_mature"),
    ("keys_unbounded", "                    if len(st.keys) >= MAX_KEYS:\n                        continue",
     "                    if False:\n                        continue",
     T + "a_system_with_more_segments_than_the_cap_tracks_only_the_cap"),
    ("sessions_unbounded", "while len(self._s) > self.max_sessions:", "while False:",
     T + "sessions_are_bounded_and_the_oldest_is_forgotten"),
    ("evidence_table_unbounded", "while len(self._agg) > MAX_AGG:", "while False:",
     T + "the_cross_session_table_is_bounded"),
]

MUTANTS += [
    ("cache_anchor_droppable", "        if s.cached:", "        if False:",
     T + "a_segment_in_a_block_the_client_anchored_is_never_a_candidate"),
    ("class_guard_removed", '    if cls not in ELIGIBLE:\n        return Plan(verdict="skip:class", **base)',
     '    if False:\n        return Plan(verdict="skip:class", **base)', T + "critical_and_default_classes_are_never_shortened"),
    ("thinking_ignored", "    if cp.has_thinking_blocks(body):", "    if False:",
     T + "after_a_thinking_block_a_change_is_blocked_by_the_provider_prefix_check"),
    ("pin_without_evidence", "ok = [c for c in cands if c.upper <= MAX_REL_RATE]", "ok = [c for c in cands]",
     T + "a_pin_on_the_first_call_needs_133_silent_sessions_and_not_one_fewer"),
    ("unknown_window_counts_as_silent", "ok = [c for c in cands if c.zero_window is True]",
     "ok = [c for c in cands if c.zero_window is not False]", T + "an_undersized_window_holds"),
    ("breakeven_boundary", "pays = be is not None and remaining >= be", "pays = be is not None and remaining > be",
     T + "the_switch_verdict_follows_the_break_even_against_the_calls_left"),
    ("empty_tracker_replaced", "tr = TRACKER if tracker is None else tracker", "tr = tracker or TRACKER",
     T + "an_empty_tracker_passed_in_is_used_and_not_replaced_by_the_shared_one"),
    ("sessionless_tracked", '        if not session:\n            return _done(Plan(md, "skip:no_session"))',
     '        if False:\n            return _done(Plan(md, "skip:no_session"))', T + "a_plan_names_why_it_skipped"),
    ("off_not_honoured", '    if md == OFF:\n        return Plan(OFF, "off")', '    if False:\n        return Plan(OFF, "off")',
     T + "off_is_the_default_and_touches_nothing"),
    ("literal_ignored", 'if str(lk.header(headers, LITERAL_HEADER) or "").strip().lower() in _TRUTHY:', "if False:",
     T + "a_plan_names_why_it_skipped"),
    ("digest_cut_short", "d = str(item).strip().lower()[:12]", "d = str(item).strip().lower()[:11]",
     T + "declared_digests_come_from_the_argument_and_the_header_and_ignore_junk"),
    ("whole_block_proposal", "if len(kept) == len(spans) or not out.strip() or len(out) >= len(block_text):",
     "if len(kept) == len(spans) or len(out) >= len(block_text):", T + "a_proposal_removes_the_named_sections_and_nothing_else"),
    ("draft_approves_itself", '"approved_by": ""}}}', '"approved_by": "auto"}}}',
     T + "a_draft_is_not_served_and_an_approved_copy_is_accepted_by_the_real_registry"),
    ("mid_conversation_session_counted", "early=first_call)", "early=True)",
     T + "a_session_first_seen_mid_conversation_never_feeds_the_evidence"),
]


def run_tests(root):
    runner = sys.argv[sys.argv.index("--runner") + 1] if "--runner" in sys.argv else ""
    runner = runner if (not runner or os.path.isabs(runner)) else os.path.join(HERE, runner)
    cmd = ([sys.executable, runner] if runner else
           [sys.executable, "-m", "pytest", "tests/test_prompt_drop.py", "-q", "-p", "no:cacheprovider", "-rf"])
    scratch = dict(os.environ, CHEAPER_FEATURES_FILE="/nonexistent/features.json")
    p = subprocess.run(cmd, cwd=root, env=scratch, capture_output=True, text=True, timeout=900)
    failed = set(re.findall(r"^FAILED \S*::(\w+)", p.stdout, re.M)) | set(re.findall(r"^FAIL (\w+)", p.stdout, re.M))
    return p.returncode, failed, p.stdout + p.stderr


def main():
    tmp = tempfile.mkdtemp(prefix="pd-mut-")
    root = os.path.join(tmp, "gateway")
    shutil.copytree(GW, root, ignore=shutil.ignore_patterns("__pycache__", "node_modules", ".pytest_cache"))
    mod = os.path.join(root, MOD)
    original = open(mod, encoding="utf-8").read()
    rc, failed, out = run_tests(root)
    print("control: exit %d, failed %s" % (rc, sorted(failed)), flush=True)
    if rc != 0:
        print(out[-1500:])
        return 2
    caught = 0
    survivors = []
    try:
        for name, anchor, repl, expect in MUTANTS:
            assert original.count(anchor) == 1, "%s: the anchor occurs %d times" % (name, original.count(anchor))
            mutated = original.replace(anchor, repl)
            assert mutated != original and (repl in mutated or repl == ""), name
            with open(mod, "w", encoding="utf-8") as fh:
                fh.write(mutated)
            rc, failed, out = run_tests(root)
            with open(mod, "w", encoding="utf-8") as fh:
                fh.write(original)
            hit = rc != 0 and expect in failed
            caught += 1 if hit else 0
            if not hit:
                survivors.append(name)
            print("%s %s  expected %s  (%d failed)" % ("CAUGHT  " if hit else "SURVIVED", name, expect, len(failed)),
                  flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("%d of %d mutants turned their named test red" % (caught, len(MUTANTS)))
    if survivors:
        print("survivors:", ", ".join(survivors))
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
