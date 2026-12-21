#!/usr/bin/env python3
"""Mutation check for cli/assets/gateway/app/importance_prune.py.

Breaks ONE line of a scratch copy at a time and runs test_importance_prune.py against it. A mutant is KILLED
when at least one of the tests it names goes red. A mutant marked equivalent must SURVIVE (it changes no
behaviour, and the reason is written next to it). The control run (no change) must be green with a non-zero
test count. The scorer, the keep-set, the cold-cache gate, the replay and the transcript validator are all
broken on purpose below.

    python3 scripts/importance_prune_mutation_check.py [--only NAME] [--list]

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
TARGET = "importance_prune.py"
T = "test_importance_prune.py"

VALID = "test_each_way_a_transcript_can_be_invalid_is_named"
PROP = "test_pruning_never_breaks_tool_pairing"
SHADOW = "test_shadow_decides_and_remembers"
REASONS = "test_each_reason_to_prune_nothing_is_named"
ESTIMATE = "test_the_net_estimate_weights"

# (name, old text (must occur exactly once), new text, test-name substrings one of which must fail; None = equivalent)
MUTANTS = [
    # -- the scorer ----------------------------------------------------------------------------------------
    ("score_exclusive", "        elif ex.score >= cfg.threshold:", "        elif ex.score > cfg.threshold:",
     ["test_the_threshold_is_inclusive"]),
    ("overlap_inverted", "for t in query if t in ex_words) / den", "for t in query if t not in ex_words) / den",
     ["test_a_rare_shared_word_outweighs", "test_an_unmarked_exchange_that_shares"]),
    ("idf_flat", "    return math.log(1.0 + n / max(1, df))", "    return 1.0", ["test_a_rare_shared_word_outweighs"]),
    ("error_weight_ignored", "        s += w.error", "        s += 0.0", ["test_an_error_result_raises"]),
    ("open_weight_ignored", "        s += w.open_task", "        s += 0.0", ["test_an_open_task_raises"]),
    ("error_flag_ignored", "ex.has_error = is_err or bool(_ERROR.search(_clip(blob)))", "ex.has_error = False",
     ["test_an_error_result_raises"]),
    ("query_reads_tool_results", 'for p in _texts(m, human=(m.get("role") == "user")):', "for p in _texts(m):",
     ["test_the_request_is_read_from_the_human_turn"]),
    # -- the keep-set --------------------------------------------------------------------------------------
    ("keep_first_ignored", "        if idx == 0 and cfg.keep_first:", "        if False:",
     ["test_the_first_exchange_the_recent_ones"]),
    ("recent_floor_dropped", "len(hist) - max(1, cfg.keep_recent))", "len(hist) - cfg.keep_recent)",
     ["test_the_exchange_right_before_the_current_request"]),
    ("recent_off_by_one", "        elif idx >= recent_from:", "        elif idx > recent_from:",
     ["test_the_first_exchange_the_recent_ones"]),
    ("directive_ignored", "        elif ex.directive:", "        elif False:",
     ["test_a_buried_directive_with_no_word_in_common"]),
    ("decision_ignored", "        elif ex.decision:", "        elif False:", ["test_a_recorded_decision_is_kept"]),
    ("human_path_ignored", '        elif cfg.keep_paths == "human" and ex.human_path:', "        elif False:",
     ["test_a_file_path_in_the_human_turn"]),
    ("any_path_ignored", '        elif cfg.keep_paths == "any" and ex.any_path:', "        elif False:",
     ["test_a_path_in_a_tool_result_alone"]),
    ("result_clip_ignored", "    if len(text) <= RESULT_HEAD + RESULT_TAIL:\n        return text",
     "    if True:\n        return text", ["test_a_tool_result_is_read_at_its_two_ends_only"]),
    # -- exchanges, validation, applying -------------------------------------------------------------------
    ("human_is_everything",
     '    return not any(isinstance(b, dict) and b.get("type") == "tool_result"\n                   for b in _blocks(msg.get("content")))',
     "    return True", ["test_exchanges_start_at_human_turns", PROP]),
    ("alternation_unchecked", '        if role == prev:\n            return "alternation"',
     '        if False:\n            return "alternation"', [VALID]),
    ("orphan_use_unchecked",
     '            if set(_ids(messages[i + 1], "tool_result")) != set(uses):\n                return "orphan_tool_use"',
     '            if False:\n                return "orphan_tool_use"', [VALID]),
    ("orphan_result_unchecked",
     '            if i == 0 or set(results) != set(_ids(messages[i - 1], "tool_use")):\n                return "orphan_tool_result"',
     '            if False:\n                return "orphan_tool_result"', [VALID]),
    ("drop_off_by_one", "        drop.update(range(r.msg_start, r.msg_end + 1))", "        drop.update(range(r.msg_start, r.msg_end))",
     [PROP, "test_the_digest_is_a_deterministic_extract"]),
    ("digest_not_prepended", '            m = {**m, "content": [{"type": "text", "text": d}] + rest}', "            m = m",
     ["test_the_digest_is_a_deterministic_extract"]),
    ("validate_output_skipped", "    if validate_messages(new) is not None or new[-1] is not messages[-1]:", "    if False:",
     ["test_a_pruned_list_that_fails_validation"]),
    ("replay_validate_skipped", "        if validate_messages(new_msgs) is not None or new_msgs[-1] is not msgs[-1]:",
     "        if False:", ["test_a_replay_that_would_break_the_transcript"]),
    ("too_small_ignored", "    if est_tokens_from_chars(sum(i.chars for i in infos)) < cfg.min_history_tokens:", "    if False:", [REASONS]),
    ("min_saving_ignored", "    if not runs or removed_tok - digest_tok < cfg.min_saving_tokens:", "    if not runs:", [REASONS]),
    ("query_floor_ignored",
     '    if len(query) < cfg.min_query_words:\n        return Plan("query_too_short", counts={"exchanges": len(infos)})',
     '    if False:\n        return Plan("query_too_short", counts={"exchanges": len(infos)})', [REASONS]),
    # -- the cold-cache gate and the stand-downs -----------------------------------------------------------
    ("cold_inclusive", "        cold = st is not None and gap > ttl + cfg.cold_margin_s",
     "        cold = st is not None and gap >= ttl + cfg.cold_margin_s", ["test_a_call_is_cold_only_past"]),
    ("margin_ignored", "        cold = st is not None and gap > ttl + cfg.cold_margin_s",
     "        cold = st is not None and gap > ttl", ["test_a_call_is_cold_only_past"]),
    ("always_cold", "        cold = st is not None and gap > ttl + cfg.cold_margin_s", "        cold = st is not None",
     ["test_the_first_request_is_first_sight", "test_a_call_is_cold_only_past"]),
    ("ttl_forgotten", "        ttl = max(cache_ttl(body), st.ttl) if st else cache_ttl(body)", "        ttl = cache_ttl(body)",
     ["test_a_one_hour_cache_control"]),
    ("thinking_ignored", "        if lk.has_thinking(body):", "        if False:", ["test_a_request_that_asks_for_thinking_or_carries"]),
    ("thinking_history_ignored", "        if has_thinking_in_history(msgs):", "        if False:",
     ["test_a_history_with_a_thinking_or_compaction_block"]),
    ("compaction_ignored", "        if has_unsafe_block(msgs):", "        if False:",
     ["test_a_history_with_a_thinking_or_compaction_block"]),
    ("clearing_edit_ignored", '        if isinstance(body.get("context_management"), dict):', "        if False:",
     ["test_a_request_that_asks_for_thinking_or_carries"]),
    ("literal_ignored", '.strip().lower() in ("1", "true", "yes"):', ".strip().lower() in ():",
     ["test_a_literal_request_is_untouched"]),
    ("literal_clock_not_moved", "            self.tracker.put(key, ConvState(now, ttl, (), 0))", "            pass",
     ["test_a_literal_request_is_untouched"]),
    ("first_sight_ignored", '        if st is None:\n            return body, {"reason": "first_sight"}, none, 0',
     '        if False:\n            return body, {"reason": "first_sight"}, none, 0', ["test_the_first_request_is_first_sight"]),
    ("conv_key_session_only", '    return session + "|" + msgs_hash(messages[:1])', "    return session",
     ["test_two_conversations_in_one_session"]),
    # -- the memo and the replay ---------------------------------------------------------------------------
    ("shadow_memo_replayed_live", '            if mode == "on" and not st.applied:', "            if False:",
     ["test_a_prune_decided_in_shadow_is_not_replayed_live"]),
    ("replay_ignored", "        if st.runs and not cold:", "        if False:",
     ["test_a_warm_request_replays", "test_a_replayed_prune_keeps_the_pruned_prefix", SHADOW]),
    ("memo_hash_ignored", "        if msgs_hash(messages[r.msg_start:r.msg_end + 1]) != r.msg_hash:\n            return False",
     "        if False:\n            return False", ["test_a_history_that_changed_under_the_memo"]),
    ("restore_ignored", "        if back >= cfg.restore_overlap:", "        if False:", ["test_a_request_that_is_about_what_was_dropped"]),
    ("cache_control_in_hash",
     '        return {k: _canon(v, depth + 1) for k, v in obj.items() if k != "cache_control"}',
     "        return {k: _canon(v, depth + 1) for k, v in obj.items() if True}",
     ["test_a_warm_request_replays", "test_a_replayed_prune_keeps_the_pruned_prefix"]),
    ("shadow_applies_a_decision", '        if mode == "on":\n            nb = dict(body)\n            nb["messages"] = new_msgs\n            return nb, info, plan.runs, plan.n_docs',
     '        if mode != "off":\n            nb = dict(body)\n            nb["messages"] = new_msgs\n            return nb, info, plan.runs, plan.n_docs', [SHADOW]),
    ("shadow_applies_a_replay", '        if mode == "on":\n            nb = dict(body)\n            nb["messages"] = new_msgs\n            return nb, info, runs, st.n_docs',
     '        if mode != "off":\n            nb = dict(body)\n            nb["messages"] = new_msgs\n            return nb, info, runs, st.n_docs', [SHADOW]),
    # -- the accounting ------------------------------------------------------------------------------------
    ("write_weight_flat", "weight = 2.0 if (c1 or 0) > (c5 or 0)", "weight = 1.25 if (c1 or 0) > (c5 or 0)", [ESTIMATE]),
    ("read_weight_flat", "        weight = 0.1 if (rd or 0) > 0 else 1.0", "        weight = 1.0 if (rd or 0) > 0 else 1.0", [ESTIMATE]),
    ("bool_usage_accepted", "        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None",
     "        return v if isinstance(v, int) and v >= 0 else None", ["test_an_unreported_or_malformed_usage"]),
    ("shadow_claims_a_saving", "est_tokens_avoided=est if ctx.applied else None,", "est_tokens_avoided=est,",
     ["test_post_usage_records_an_estimate_only"]),
    # -- EQUIVALENT mutants: they must SURVIVE, and the reason is the point --------------------------------
    # validate_messages already requires strict alternation, so an exchange that is not the last always ends
    # on an assistant message: this check can never fire.
    ("equiv_segment_end_check", '        if k + 1 < len(starts) and messages[e].get("role") != "assistant":\n            return None',
     "        if False:\n            return None", None),
    # a cap on how many words one exchange keeps; no fixture comes near it.
    ("equiv_word_cap", "            if len(ws) < MAX_TOKENS_PER_EXCHANGE:", "            if True:", None),
]


def scratch(mutated):
    """A scratch tree with the app, the conftest and this test; `mutated` replaces the target when given."""
    tmp = Path(tempfile.mkdtemp(prefix="impprune-mut-"))
    shutil.copytree(APP, tmp / "app", ignore=shutil.ignore_patterns("__pycache__"))
    (tmp / "tests").mkdir()
    for n in ("conftest.py", T):
        shutil.copy(TESTS / n, tmp / "tests" / n)
    if mutated is not None:
        (tmp / "app" / TARGET).write_text(mutated, encoding="utf-8")
    return tmp


def run_pytest(tmp):
    """(return code, tests passed, names of failed tests, the raw output)."""
    cmd = [sys.executable, "-m", "pytest", str(tmp / "tests" / T), "-q", "-p", "no:cacheprovider", "-rf", "--no-header"]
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
        print("%-30s %s" % (name, status), flush=True)
    total = sum(1 for m in MUTANTS if m[3] is not None and (not only or m[0] == only))
    print("mutants killed %d of %d; equivalent mutants that survived as expected %d; problems: %s"
          % (killed, total, equiv, problems or "none"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
