#!/usr/bin/env python3
"""Mutation check for branch_prune: break ONE line at a time in a scratch copy and require the test
named for it to go red.

Each mutant is (label, anchor, replacement, test). The anchor must occur exactly once in
`app/branch_prune.py` and the replacement must be present afterwards, so a mutant that did not
land fails loudly instead of "surviving". The control run (no change) must be green. Nothing
here touches the working tree: the app directory and the test file are copied to a temp dir.

    python3 scripts/branch_prune_mutation_check.py          # exit 1 on a survivor or a bad control
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

GW = Path(__file__).resolve().parents[1] / "cli" / "assets" / "gateway"
PY = [sys.executable, "-m", "pytest", "tests/test_branch_prune.py", "-q", "-p", "no:cacheprovider",
      "--no-header", "-rf"]


def pytest_failures(tmp):
    try:
        p = subprocess.run(PY, cwd=tmp, capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return 124, ["<timeout>"], ["timeout"]
    failed = [ln.split("::", 1)[1].split(" ", 1)[0].split("[")[0]
              for ln in p.stdout.splitlines() if ln.startswith("FAILED")]
    return p.returncode, failed, p.stdout.strip().splitlines()[-1:] or [""]


def scratch():
    tmp = Path(tempfile.mkdtemp(prefix="bp-mutation-"))
    shutil.copytree(GW / "app", tmp / "app", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp / "tests").mkdir()
    for name in ("test_branch_prune.py", "conftest.py", "layer_fixtures.py"):
        shutil.copy(GW / "tests" / name, tmp / "tests" / name)
    return tmp


def main():
    code, failed, last = pytest_failures(scratch())
    print("control:", last[0])
    if code != 0:
        return 1
    bad = 0
    for label, anchor, new, test in MUTANTS:
        tmp = scratch()
        f = tmp / "app" / "branch_prune.py"
        src = f.read_text()
        assert src.count(anchor) == 1, f"{label}: anchor occurs {src.count(anchor)} times"
        f.write_text(src.replace(anchor, new))
        assert new in f.read_text() and anchor not in f.read_text().replace(new, ""), label
        code, failed, _ = pytest_failures(tmp)
        verdict = ("CAUGHT" if test in failed else "TIMEOUT" if "<timeout>" in failed
                   else "OTHER" if failed else "SURVIVED")
        bad += verdict != "CAUGHT"
        print(f"{verdict:8} {label:34} {test} {'' if verdict == 'CAUGHT' else failed[:2]}")
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{len(MUTANTS) - bad} of {len(MUTANTS)} caught by the named test")
    return 1 if bad else 0


THINK = "test_a_thinking_block_after_the_run_stands_everything_down"
PROT = "test_a_protected_round_survives_and_its_neighbours_go"
MUTANTS = [
    ("thinking: run before a block", "if r.reason is None and r.start <= last_think:",
     "if r.reason is None and False:", THINK),
    ("thinking: pinned decision recomputed", "pinned = any(d.start <= _last_thinking(msgs) for d in good)",
     "pinned = False", "test_a_pinned_decision_survives_a_cold_call"),
    ("recent tail", "elif r.reason is None and r.end > tail:", "elif r.reason is None and False:",
     "test_the_last_messages_are_never_dropped"),
    ("reference: any anchor keeps", "        if seen & live:", "        if False:",
     "test_a_run_a_later_edit_names_is_kept_and_the_rest_goes"),
    ("reference: a result counts",
     "            live |= _anchors(_authored_text(messages[j]))",
     "            live |= _anchors(_authored_text(messages[j]) + ' '.join(\n"
     "                _result_text(b) or '' for b in _blocks(messages[j])))",
     "test_a_later_tool_result_is_not_a_reference"),
    ("reference: keys count", "        parts.extend(_strings(b.get(\"input\")))",
     "        parts.append(json.dumps(b.get(\"input\"), sort_keys=True))",
     "test_a_tool_use_key_is_not_a_reference"),
    ("only read-only tools", "if any(b.get(\"name\") not in cfg.read_only_tools for b in uses):",
     "if False:", PROT),
    ("error: is_error flag", "        if r.get(\"is_error\"):", "        if False:", PROT),
    ("error: opening word", "    return bool(_ERR_HEAD.match(text[:400])) or \"Traceback (most recent call last)\" in text",
     "    return False", PROT),
    ("directive beside results", "    if others:", "    if False:", PROT),
    ("narration", "    if text_chars > cfg.max_assistant_text_chars:", "    if False:", PROT),
    ("open item", "    if open_item:", "    if False:", PROT),
    ("binary result", "    if any(t is None for t in texts):", "    if False:", PROT),
    ("client breakpoint",
     "    if _has_cache_control(a.get(\"content\")) or _has_cache_control(u.get(\"content\")):",
     "    if False:", PROT),
    ("net gain floor", "        if dropped - mt < cfg.min_net_tokens:", "        if False:",
     "test_a_run_too_small_to_pay_for_its_marker_is_kept"),
]

WARM = "test_a_first_sight_and_a_warm_call_without_a_memo_are_the_callers_own_body"
MUTANTS += [
    ("cold: any gap is cold", "    oc.cold = prev is not None and now - prev.last_seen > prev.lifetime_s",
     "    oc.cold = prev is not None", WARM),
    ("cold: ignore the 1h lifetime", "now - prev.last_seen > prev.lifetime_s",
     "now - prev.last_seen > float(cp.TTL_SECONDS)", "test_a_one_hour_entry_is_not_cold_after_five_minutes"),
    ("lifetime: never 1h", "    return LONG_LIFETIME_S if seen else float(cp.TTL_SECONDS)",
     "    return float(cp.TTL_SECONDS)", "test_a_one_hour_entry_is_not_cold_after_five_minutes"),
    ("warm is off by default", "allow_warm: bool = False", "allow_warm: bool = True", WARM),
    ("replay: digest unchecked", "and _digest(messages, d.start - 1, d.start + d.length) == d.digest)",
     "and True)", "test_a_client_that_changes_a_dropped_message_loses_the_decision_and_costs_one_rewrite"),
    ("digest: breakpoint kept", "for k, v in obj.items() if k != \"cache_control\"}", "for k, v in obj.items()}",
     "test_a_client_that_only_moves_its_breakpoint_does_not_break_the_replay"),
    ("marker before results", "new = [{\"type\": \"text\", \"text\": c}, blk] if isinstance(c, str) else list(c) + [blk]",
     "new = [{\"type\": \"text\", \"text\": c}, blk] if isinstance(c, str) else [blk] + list(c)",
     "test_a_marker_after_tool_results_keeps_results_first"),
    ("validator off", "            if got != expect or kinds != sorted(kinds, key=lambda k: k != \"tool_result\"):",
     "            if False:", "test_an_unmatched_pair_is_never_dropped_and_stands_the_layer_down"),
    ("output not validated", "    if not (_valid(msgs) and _valid(out_msgs)):", "    if False:",
     "test_an_unmatched_pair_is_never_dropped_and_stands_the_layer_down"),
    ("shadow changes the body", "    if oc.mode != \"on\":", "    if False:",
     "test_shadow_returns_the_same_object_untouched_and_writes_no_saving_row"),
    ("shadow decisions replayed", "        prev.decisions = []",  "        pass",
     "test_a_shadow_decision_is_never_replayed_once_the_layer_goes_on"),
    ("ledger: shadow row", "if oc is None or not oc.applied or not (oc.avoided_tokens or oc.spent_tokens):",
     "if oc is None or not (oc.avoided_tokens or oc.spent_tokens):",
     "test_shadow_returns_the_same_object_untouched_and_writes_no_saving_row"),
    ("ledger: cold token class", "oc.token_class, oc.basis = \"in_tok\", \"cold_write_avoided\"",
     "oc.token_class, oc.basis = \"cache_read\", \"cold_write_avoided\"",
     "test_a_cold_commit_logs_the_dropped_tokens_net_of_the_marker_as_fresh_input"),
    ("disable after one zero read", "if st.zero_streak >= 2 and not st.disabled:", "if st.zero_streak >= 9 and not st.disabled:",
     "test_two_replays_that_read_nothing_switch_the_session_off"),
    ("streak never resets", "st.zero_streak = st.zero_streak + 1 if rd == 0 else 0",
     "st.zero_streak = st.zero_streak + 1", "test_a_replay_that_reads_the_cache_resets_the_streak"),
    ("warm: no break-even", "return extra / (0.1 * d.net) <= cfg.warm_max_breakeven_calls, tail - d.net",
     "return True, tail - d.net", "test_a_warm_decision_needs_allow_warm_and_a_short_break_even"),
    ("regret never counted", "n += 1 if d.inputs & later else 0", "n += 0",
     "test_a_replay_counts_a_dropped_run_the_model_asked_for_again"),
    ("faults escape", "        except Exception as exc:", "        except _OverBudget as exc:",
     "test_a_fault_returns_the_callers_body_and_is_counted"),
    ("context_management ignored", "    if \"context_management\" in body:", "    if False:",
     "test_a_request_that_already_carries_context_management_is_left_alone"),
    ("literal header ignored",
     "    if str(lk.header(headers, LITERAL_HEADER) or \"\").strip().lower() in (\"1\", \"true\", \"yes\", \"on\", \"all\"):",
     "    if False:", "test_the_literal_marker_header_keeps_everything"),
    ("empty session accepted", "    if not session:", "    if False:", "test_an_empty_session_and_another_provider_stand_down"),
    ("budget ignored", "        if time.perf_counter() > deadline:", "        if False:",
     "test_a_call_past_its_time_budget_is_a_no_op_not_a_partial_edit"),
]

MUTANTS += [
    ("path regex is quadratic", '_PATH = re.compile(r"(?<![\\w.@~+\\-])[\\w.@~+\\-]+(?:/[\\w.@~+\\-]+)+")',
     '_PATH = re.compile(r"[\\w.@~+\\-]+(?:/[\\w.@~+\\-]+)+")',
     "test_a_long_unbroken_token_is_scanned_in_linear_time"),
    ("oversized result kept", "if any(t is not None and len(t) > cfg.max_result_chars for t in texts):",
     "if False:", "test_one_oversized_result_keeps_its_round"),
]

MUTANTS += [
    ("thinking request gets a decision", "can_plan = not lk.has_thinking(body)", "can_plan = True",
     "test_a_thinking_request_gets_no_new_decision"),
    ("replay reaches the tail", "d.start + d.length <= tail_limit", "d.start + d.length <= len(messages)",
     "test_a_replay_never_reaches_into_the_protected_tail"),
    ("memo keyed by session only", '    return session + "|" + _digest(body["messages"], 0, 1)', "    return session",
     "test_a_side_call_in_the_same_session_does_not_erase_the_memo"),
    ("stand-down keeps the old clock", "                st.last_seen = now", "                pass",
     "test_a_request_that_stood_down_still_refreshes_the_clock"),
    ("top-level 1h missed", '(isinstance(top, dict) and top.get("ttl") == "1h")', "False",
     "test_a_top_level_one_hour_breakpoint_is_a_one_hour_entry"),
    ("commit before apply", "    out_msgs = _apply(msgs, final)", "    st.decisions = final; out_msgs = _apply(msgs, final)",
     "test_a_failure_after_the_plan_leaves_no_decision_behind"),
    ("path punctuation kept", 'p = p.strip(".,;:+-~@")', "p = p",
     "test_paths_match_across_prose_punctuation_and_absolute_prefixes"),
    ("no relative suffix anchor", 'out.add("/".join(parts[-2:]))', "pass",
     "test_paths_match_across_prose_punctuation_and_absolute_prefixes"),
    ("stale figures after an abort", "oc.avoided_tokens = oc.spent_tokens = oc.rounds = oc.replayed = 0", "pass",
     "test_a_failure_after_the_plan_leaves_no_decision_behind"),
]

MUTANTS += [
    ("mode ignores the switches", "    mode = lk.layer_mode(LAYER, headers, env)", '    mode = "on"',
     "test_the_kill_switches_reach_the_layer"),
]


if __name__ == "__main__":
    sys.exit(main())
