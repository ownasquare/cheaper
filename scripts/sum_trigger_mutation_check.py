#!/usr/bin/env python3
"""Mutation check for cli/assets/gateway/app/sum_trigger.py.

Breaks ONE line of a scratch copy at a time and runs test_sum_trigger.py against it. A mutant is KILLED when at
least one of the tests it names goes red. A mutant marked equivalent must SURVIVE (it changes no behaviour, and
the reason is written next to it). The control run (no change) must be green with a non-zero test count.

    python3 scripts/sum_trigger_mutation_check.py [--only NAME] [--list]

Standard library only; pytest runs as a subprocess in a scratch tree, so the real tree is never touched. Run it
through heavy-run (it is a test run): heavy-run.py --local --reason <token> -- python3 scripts/...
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
TARGET = "sum_trigger.py"
T = "test_sum_trigger.py"

TUP = 'if b.kind not in ("user_text", "assistant_text", "tool_use")'
REQ = "test_a_required_or_exempt_block_is_never_eligible_and_says_why"
REF = "test_what_counts_as_a_reference"
SWITCH = ["test_the_global_switch_and_the_header_win", "test_layer_mode_agrees_with_layer_kit"]
EXTRACT = "test_anchors_are_paths_file_names_and_code_like_names"

# (name, old text (must occur exactly once), new text, test-name substrings one of which must fail; None = equivalent)
MUTANTS = [
    ("cpr_divisor", "cpr = round(tok / (1 + refs), 2)", "cpr = round(tok / max(refs, 1), 2)",
     ["test_cost_per_reference_is_tokens_over_one_plus_references"]),
    ("threshold_exclusive", "elig = cpr >= cfg.threshold", "elig = cpr > cfg.threshold",
     ["test_the_threshold_is_inclusive"]),
    ("young_too_early", "if age < cfg.window:", "if age < cfg.window - 1:",
     ["test_a_block_needs_a_full_window_before_it_can_be_eligible"]),
    ("young_too_late", "if age < cfg.window:", "if age <= cfg.window:",
     ["test_a_block_needs_a_full_window_before_it_can_be_eligible"]),
    ("window_edge_inclusive", "or now - b.step >= cfg.window:", "or now - b.step > cfg.window:",
     ["test_the_window_edge"]),
    ("window_ignored", "or now - b.step >= cfg.window:", "or False:",
     ["test_the_window_edge", "test_only_references_inside_the_window"]),
    ("tool_result_counts", TUP, TUP[:-1] + ', "tool_result")', [REF]),
    ("tool_use_ignored", TUP, 'if b.kind not in ("user_text", "assistant_text")', [REF]),
    ("user_text_ignored", TUP, 'if b.kind not in ("assistant_text", "tool_use")', [REF]),
    ("assistant_text_ignored", TUP, 'if b.kind not in ("user_text", "tool_use")', [REF]),
    ("weak_name_counts", "if s >= cfg.ref_weight)", "if s > 0)", ["test_one_weak_shared_name"]),
    ("common_anchor_kept", "if c > cfg.df_max_share * n}", "if c > n * 2}", ["test_an_anchor_in_most_blocks"]),
    ("common_anchor_always_dropped", "if n < cfg.df_min_blocks:", "if False:",
     ["test_cost_per_reference_is_tokens_over_one_plus_references", REF]),
    ("blind_block_scored", "if an[k]:", "if True:", ["test_a_block_with_no_name_in_it_is_blind"]),
    ("literal_ignored", '    if literal:\n        return "literal"', '    if False:\n        return "literal"',
     ["test_the_literal_header_marks_the_whole_request_required"]),
    ("first_user_ignored", "if b.mi == first_user:", "if False:", [REQ]),
    ("user_text_candidate", 'if b.kind == "user_text":', "if False:", [REQ]),
    ("error_result_ignored", "if b.err:", "if False:", [REQ]),
    ("cache_breakpoint_ignored", 'if "cache_control" in b and not blk.exempt:', "if False:", [REQ]),
    ("binary_part_ignored", '"binary" if other else ""', '""', [REQ]),
    ("too_small_ignored", "if tokens < cfg.min_tokens:", "if False:",
     ["test_a_big_barely_referenced_block_is_marked_and_a_small_one_is_not"]),
    ("rank_by_position", "key=lambda s: (-s.cost_per_ref, -s.tokens, s.msg, s.blk)", "key=lambda s: (s.msg, s.blk)",
     ["test_ranking_is_cost_per_reference_then_tokens_then_position"]),
    ("rank_tie_reversed", "key=lambda s: (-s.cost_per_ref, -s.tokens, s.msg, s.blk)",
     "key=lambda s: (-s.cost_per_ref, -s.tokens, -s.msg, s.blk)",
     ["test_ranking_is_cost_per_reference_then_tokens_then_position"]),
    ("pool_counts_everything", "sum(s.tokens for s in scores), sum(s.tokens for s in ranked),",
     "sum(s.tokens for s in scores), sum(s.tokens for s in scores),",
     ["test_a_big_barely_referenced_block_is_marked_and_a_small_one_is_not"]),
    ("ceiling_ignores_summary", "sum(s.tokens - min(s.tokens, cfg.summary_target) for s in ranked)",
     "sum(s.tokens for s in ranked)", ["test_a_big_barely_referenced_block_is_marked_and_a_small_one_is_not"]),
    ("tokens_are_characters", "tok, age = lk.est_tokens(len(b.text)), now - b.step",
     "tok, age = len(b.text), now - b.step", ["test_cost_per_reference_is_tokens_over_one_plus_references"]),
    ("foreign_bad_answer_accepted", 'row[3] = "no_refs_info"', "row[5] = 0", ["test_a_foreign_tracker_that_answers_badly"]),
    ("foreign_bool_accepted", "isinstance(v, int) and not isinstance(v, bool) and v >= 0", "isinstance(v, int) and v >= 0",
     ["test_a_foreign_tracker_that_answers_badly"]),
    ("foreign_negative_accepted", "isinstance(v, int) and not isinstance(v, bool) and v >= 0",
     "isinstance(v, int) and not isinstance(v, bool)", ["test_a_foreign_tracker_that_answers_badly"]),
    ("empty_memo_skipped", "MEMO if memo is None else memo,", "memo or MEMO,",
     ["test_an_empty_memo_that_is_passed_in_is_the_one_used"]),
    ("fault_name_lost", 'return TriggerPlan(aborted="error:" + type(exc).__name__)', 'return TriggerPlan(aborted="error")',
     ["test_a_foreign_tracker_that_raises"]),
    ("shape_check_dropped", 'if not lk.is_anthropic_messages(body):\n        return TriggerPlan(aborted="shape")',
     'if False:\n        return TriggerPlan(aborted="shape")', ["test_garbage_in_gives_a_plan_never_an_exception"]),
    ("off_still_analyses", '        if mode == "off":\n            return None', '        if False:\n            return None',
     ["test_off_returns_before_any_analysis"]),
    ("event_marked_applied", "lk.LayerEvent(LAYER, mode, action, False, session=session, reason=reason,",
     "lk.LayerEvent(LAYER, mode, action, True, session=session, reason=reason,",
     ["test_shadow_and_on_record_one_event_and_never_touch_the_body"]),
    ("literal_header_inverted", 'str(lk.header(headers, LITERAL_HEADER) or "").strip().lower() in _TRUE',
     'str(lk.header(headers, LITERAL_HEADER) or "").strip().lower() not in _TRUE',
     ["test_the_literal_header_makes_every_block_required_through_observe"]),
    ("kill_header_name_ignored", 'if names & {"all", "1", "true", "yes", LAYER}:', 'if names & {"all", "1", "true", "yes"}:', SWITCH),
    ("typo_is_on", 'return raw if raw in lk.MODES else "off"', 'return raw if raw else "off"', ["test_a_typo_is_off_never_on"]),
    ("disable_all_ignored", "in lk._TRUTHY:", "in ():", SWITCH),
    ("scan_limit_ignored", "for run in _RUN.findall(text[:scan]):", "for run in _RUN.findall(text):", [EXTRACT, "test_the_extractor_caps"]),
    ("anchor_cap_ignored", "if cap and len(out) > cap:", "if False:", ["test_the_extractor_caps"]),
    ("camel_case_ignored", "or _INNER_CAP.search(part) or (", "or (", [EXTRACT]),
    ("weight_ignores_length", "return (1.0 if len(part) >= 10 else 0.5) if shaped else 0.0",
     "return 1.0 if shaped else 0.0", [EXTRACT, "test_one_weak_shared_name"]),
    ("basename_dropped", "out[base] = 1.0", "pass", [EXTRACT]),
    # EQUIVALENT mutants: they must SURVIVE, and the reason is the point.
    ("equiv_self_reference", "if j > mi:", "if j >= mi:", None),     # a block old enough (age >= window) has no source of its own message inside the window
    ("equiv_plain_word_guard", "if part.islower() and part.isalpha():\n        return 0.0", "if False:\n        return 0.0", None),   # a plain word is never `shaped` anyway
]


def scratch(mutated):
    """A scratch tree with the app, the conftest and this test; `mutated` replaces sum_trigger.py when given."""
    tmp = Path(tempfile.mkdtemp(prefix="sumtrig-mut-"))
    shutil.copytree(APP, tmp / "app", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp / "tests").mkdir()
    for n in ("conftest.py", T):
        shutil.copy(TESTS / n, tmp / "tests" / n)
    if mutated is not None:
        (tmp / "app" / TARGET).write_text(mutated, encoding="utf-8")
    return tmp


def run_pytest(tmp, skip_latency):
    """(return code, tests passed, names of failed tests, the raw output)."""
    test = str(tmp / "tests" / T)
    cmd = [sys.executable, "-m", "pytest", test, "-q", "-p", "no:cacheprovider", "-rf", "--no-header"]
    if skip_latency:
        cmd += ["--deselect", test + "::test_p95_overhead_is_far_under_the_200ms_budget_on_a_long_session"]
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
    src = (APP / TARGET).read_text(encoding="utf-8")
    tmp = scratch(None)
    rc, passed, failed, out = run_pytest(tmp, False)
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
        rc, _passed, failed, _out = run_pytest(tmp, True)
        shutil.rmtree(tmp, ignore_errors=True)
        status, bad, dead = judge(expect, rc, failed)
        killed += dead
        equiv += expect is None and not bad
        if bad:
            problems.append(name)
        print("%-30s %s" % (name, status), flush=True)
    total = sum(1 for m in MUTANTS if m[3] is not None and (not only or m[0] == only))
    print("mutants killed %d of %d; equivalent mutants that survived as expected %d; problems: %s"
          % (killed, total, equiv, problems or "none"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
