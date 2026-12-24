#!/usr/bin/env python3
"""Mutation check for ``early_exit.py`` and ``early_exit_analysis.py``.

For each mutant: copy ``cli/assets/gateway`` and ``scripts`` into a scratch directory, assert the
anchor text occurs EXACTLY ONCE, replace it, assert the new text is present and the old is gone,
then run the two test files there. A mutant is CAUGHT when pytest fails; the first failing test is
printed beside the one predicted, because a mutant caught by an unrelated test says the predicted
test does not guard that line. The control (no mutation) must pass first.

    python3 scripts/early_exit_mutants.py            (needs pytest; run through heavy-run --local)
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
LIB = "cli/assets/gateway/app/early_exit.py"
ANA = "scripts/early_exit_analysis.py"
TESTS = ["cli/assets/gateway/tests/test_early_exit.py",
         "cli/assets/gateway/tests/test_early_exit_analysis.py"]

# (name, file, anchor, replacement, the test predicted to catch it)
MUTANTS = [
    ("one low step advises", LIB, "ADVISE_AFTER = 2 ", "ADVISE_AFTER = 1 ", "test_one_low_step_is_not_enough"),
    ("novelty test inverted", LIB, "novel < max(floor, ratio * cost if cost else 0) and not fell",
     "novel >= max(floor, ratio * cost if cost else 0) and not fell", "test_a_still_productive_loop"),
    ("full-completion marker ignored", LIB, 'if marker in ("1", "true", "yes", "on"):', "if False:",
     "test_the_full_completion_marker"),
    ("every result counts as new", LIB, "if d not in self.seen)", "if True)", "test_a_long_result_that_repeats"),
    ("a falling open count ignored", LIB, "and not fell\n", "and not False\n", "test_a_falling_open_count"),
    ("cost term dropped", LIB, "max(floor, ratio * cost if cost else 0)", "floor", "test_the_cost_of_a_step"),
    ("completion phrase ignored", LIB, "if raw.done and raw.read_only and not open_now and not any(", "if False and not any(",
     "test_a_completion_phrase"),
    ("completion phrase beats an open item", LIB, "raw.done and raw.read_only and not open_now and", "raw.done and raw.read_only and",
     "test_a_completion_phrase"),
    ("critical class not skipped", LIB, "if self.skip_critical and loop.cls in tc.CRITICAL:", "if False:",
     "test_a_turn_that_opens_with_a_correctness_critical"),
    ("body copied", LIB, "        return body, ctx\n\n    def post_usage",
     "        return (dict(body) if isinstance(body, dict) else body), ctx\n\n    def post_usage",
     "test_the_body_is_never_changed"),
    ("shadow estimate booked as a saving", LIB, "dict(tokens_avoided=0,",
     "dict(tokens_avoided=ev.est_tokens_avoided or 0,", "test_a_shadow_row_cannot_be_priced"),
    ("advising request not counted as after", LIB, "ctx.depth >= loop.advised_at", "ctx.depth > loop.advised_at",
     "test_what_follows_the_advice"),
    ("sessions never evicted", LIB, "while len(self._loops) > self.max_sessions:", "while False:",
     "test_state_is_bounded"),
    ("digests never evicted", LIB, "while len(self.seen) > MAX_DIGESTS:", "while False:", "test_state_is_bounded"),
    ("costs never evicted", LIB, "while len(loop.costs) > MAX_COSTS:", "while False:", "test_state_is_bounded"),
    ("process-seeded hash", LIB, 'return hashlib.blake2b(text.encode("utf-8", "replace"), digest_size=8).hexdigest()',
     'return "%016x" % (hash(text) & 0xFFFFFFFFFFFFFFFF)', "test_the_same_requests_give_the_same_events"),
    ("an estimate taken as a cost", LIB, 'usage.get("usage_source") != "body"', "False",
     "test_step_cost_weights_and_refuses"),
    ("cost matched to the wrong round", LIB, "loop.costs.get(n - 1)", "loop.costs.get(n)",
     "test_the_cost_of_a_step"),
    ("off still records", LIB, '        if mode == "off":\n            return body, None\n', "",
     "test_off_returns_the_body"),
    ("a fault is not swallowed", LIB, "except Exception as exc:                 # a layer fault",
     "except ZeroDivisionError as exc:                 # a layer fault", "test_a_fault_is_swallowed"),
    ("no end record", LIB, "if loop is None or loop.advised_at is None or loop.ended:", "if True:",
     "test_what_follows_the_advice"),
    ("end record written twice", LIB, "        loop.ended = True\n        COUNTERS.bump", "        COUNTERS.bump",
     "test_the_end_record_is_written_once"),
    ("turn state not kept per turn", LIB, "loop = self._loops.get((session, key))", "loop = self._loops.get((session, 'x'))",
     "test_two_loops_sharing_a_session"),
    ("a write round can be low", LIB, "low = raw.read_only and novel <", "low = novel <",
     "test_a_run_of_successful_writes"),
    ("max instead of mean", LIB, "int(sum(self.costs.values()) / len(self.costs))", "max(self.costs.values())",
     "test_the_estimate_is_the_mean"),
]

MUTANTS += [
    ("a step at the floor counts as low", ANA, "None if v is None else v < floor", "None if v is None else v <= floor",
     "test_a_step_exactly_at_the_floor"),
    ("a shrinking prompt does not end a run", ANA, "elif c.tin < prev.tin:", "elif False:",
     "test_a_shrinking_prompt_ends_a_run"),
    ("gap read in the wrong unit", ANA, "(c.ts - prev.ts) / 1000.0 > gap_s", "(c.ts - prev.ts) / 100.0 > gap_s",
     "test_a_gap_over_the_limit"),
    ("main thread and sub-agents pooled", ANA, "by[(c.sess, bool(c.sub))].append(c)", "by[c.sess].append(c)",
     "test_main_thread_and_sub_agent_calls_never_share"),
    ("net signal not floored at zero", ANA, "max(0, growth - run[k - 1][1])", "growth - run[k - 1][1]",
     "test_run_and_percentile_summary"),
    ("lookahead window ignored", ANA, "for i in later[:lookahead]", "for i in later",
     "test_the_lookahead_window_is_exact"),
    ("the two-lows-before count loses a term", ANA, "if k >= 3 and low_flags[k - 2] and low_flags[k - 1]:",
     "if k >= 3 and low_flags[k - 1]:", "test_two_lows_before_means_both"),
    ("the last exit wins, not the first", ANA, "if exit_at is None and k >= 2 and low_flags[k - 1]",
     "if k >= 2 and low_flags[k - 1]", "test_growth_signal_known_answer"),
    ("an exit at the run's end not counted", ANA, "exits_at_end += 1\n            continue",
     "exits_at_end += 0\n            continue", "test_an_exit_with_no_step_after_it"),
]
MUTANTS.append(
    ("cache exposure counted as spend", ANA, "None if c.cost is None else sum(c.cost[:4])",
     "None if c.cost is None else sum(c.cost)", "test_a_gap_over_the_limit"))


def apply(path, anchor, repl):
    s = open(path, encoding="utf-8").read()
    n = s.count(anchor)
    assert n == 1, "anchor occurs %d times (want 1): %r" % (n, anchor[:70])
    t = s.replace(anchor, repl)
    assert t != s, "the mutation changed nothing"
    assert (repl in t) and (anchor in repl or anchor not in t), "the mutation did not land"
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(t)


def stage(dst):
    ign = shutil.ignore_patterns("__pycache__", ".pytest_cache")
    shutil.copytree(os.path.join(ROOT, "cli/assets/gateway"), os.path.join(dst, "cli/assets/gateway"), ignore=ign)
    shutil.copytree(os.path.join(ROOT, "scripts"), os.path.join(dst, "scripts"), ignore=ign)


def run_tests(dst):
    env = dict(os.environ, CHEAPER_FEATURES_FILE=os.path.join(dst, "no-such-features.json"))
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rf", *TESTS],
                       cwd=dst, env=env, capture_output=True, text=True, timeout=900)
    failed = re.findall(r"^FAILED \S+?::(\S+)", p.stdout, re.M)
    lines = [ln for ln in p.stdout.splitlines() if ln.strip()]
    return p.returncode, failed, (lines[-1] if lines else "(no output)")


def main():
    caught = predicted_hit = 0
    with tempfile.TemporaryDirectory(prefix="ee-mutants-") as tmp:
        ctl = os.path.join(tmp, "control")
        stage(ctl)
        rc, failed, summary = run_tests(ctl)
        print("control: rc=%s | %s" % (rc, summary), flush=True)
        if rc != 0:
            print("the unmutated control fails; no mutant result means anything:", failed)
            return 2
        shutil.rmtree(ctl)
        for i, (name, rel, anchor, repl, predicted) in enumerate(MUTANTS):
            d = os.path.join(tmp, "m%d" % i)
            stage(d)
            apply(os.path.join(d, rel), anchor, repl)
            rc, failed, summary = run_tests(d)
            ok = rc != 0
            hit = any(predicted in f for f in failed)
            caught += ok
            predicted_hit += ok and hit
            print("%-2d %-42s %s | first failing: %s | predicted %s: %s" % (
                i + 1, name, "CAUGHT" if ok else "SURVIVED", failed[0] if failed else "-", predicted,
                "yes" if hit else "no"), flush=True)
            shutil.rmtree(d)
    print("caught %d of %d; the predicted test was among the failures in %d" % (
        caught, len(MUTANTS), predicted_hit))
    return 0 if caught == len(MUTANTS) else 1


if __name__ == "__main__":
    sys.exit(main())
