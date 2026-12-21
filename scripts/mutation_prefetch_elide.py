#!/usr/bin/env python3
"""Mutation check for cli/assets/gateway/app/prefetch_elide.py (intern set, layer 6).

For each mutant: copy the gateway `app` and `tests` folders once, replace ONE snippet of the module in the copy,
run tests/test_prefetch_elide.py there, and require that the named test is among the failures. The unmutated
copy must pass first. Nothing in the repository is edited; the copy is deleted at the end.

    python3 scripts/mutation_prefetch_elide.py          # needs pytest importable by this interpreter
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GW = os.path.join(ROOT, "cli", "assets", "gateway")
MOD = os.path.join("app", "prefetch_elide.py")
TEST = os.path.join("tests", "test_prefetch_elide.py")
FAILED = re.compile(r"^FAILED \S+::(test_\w+)", re.M)


def pytest(cwd):
    r = subprocess.run([sys.executable, "-m", "pytest", TEST, "-q", "-rf", "-p", "no:cacheprovider",
                        "--no-header"], cwd=cwd, capture_output=True, text=True, timeout=600)
    out = r.stdout + r.stderr
    summary = [ln for ln in out.splitlines() if re.search(r"\d+ (passed|failed|error)", ln)]
    return r.returncode, sorted(set(FAILED.findall(out))), (summary[-1] if summary else "no summary line")


def main():
    work = tempfile.mkdtemp(prefix="pe-mutants-")
    try:
        gw = os.path.join(work, "gw")
        shutil.copytree(GW, gw, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        path = os.path.join(gw, MOD)
        original = open(path, encoding="utf-8").read()
        code, failed, summary = pytest(gw)
        print("baseline:", summary)
        if code != 0 or failed or "passed" not in summary:
            print("BASELINE NOT GREEN: no mutant means anything")
            return 2
        survivors = 0
        for name, old, new, expect in MUTANTS:
            if original.count(old) != 1:
                print("ANCHOR %-34s found %d times, need exactly 1" % (name, original.count(old)))
                survivors += 1
                continue
            open(path, "w", encoding="utf-8").write(original.replace(old, new))
            code, failed, _ = pytest(gw)
            ok = expect in failed
            survivors += 0 if ok else 1
            print("%-6s %-34s expect %-62s failed %d" % ("KILLED" if ok else "ALIVE", name, expect, len(failed)))
        open(path, "w", encoding="utf-8").write(original)
        print("%d of %d mutants killed by the test named for them" % (len(MUTANTS) - survivors, len(MUTANTS)))
        return 1 if survivors else 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


T = {
    "edge": "test_a_rate_exactly_at_the_threshold_is_fetched_one_tenth_under_is_skipped",
    "floor": "test_below_the_evidence_floor_there_is_no_opinion",
    "explicit": "test_the_explicit_request_wins_at_zero_usage_and_leaves_no_trace",
    "unknown": "test_an_unknown_outcome_is_dropped_never_read_as_unused",
    "bool": "test_only_a_real_bool_is_an_outcome",
    "empty": "test_an_empty_session_is_never_pooled",
    "fifth": "test_every_fifth_would_be_skip_is_a_probe",
    "starve": "test_without_the_probe_a_skipped_tool_never_recovers_and_with_it_does",
    "clock": "test_a_recorded_outcome_restarts_the_probe_clock",
    "shadow": "test_shadow_never_skips_but_says_what_on_would_do",
    "unmatched": "test_demand_with_no_live_skip_pending_is_unmatched",
    "demand": "test_demand_after_a_live_skip_is_regret_and_counts_as_a_use",
    "share": "test_sessions_and_tools_do_not_share_a_window",
    "window": "test_the_window_forgets_in_both_directions",
    "memory": "test_memory_is_bounded_and_the_least_recently_used_session_goes_first",
    "names": "test_no_name_reaches_an_event_a_counter_or_a_repr",
    "salt": "test_digests_depend_on_the_salt_and_are_random_by_default",
    "event": "test_a_shadow_event_claims_nothing",
    "off": "test_off_does_no_work_and_keeps_no_state",
    "thr": "test_the_caller_can_pass_the_break_even_as_the_threshold",
    "fault": "test_a_fault_inside_the_tracker_never_reaches_the_caller",
    "be": "test_breakeven_known_answers",
    "mode": "test_resolve_mode_matches_layer_kit_for_a_registered_layer",
}

MUTANTS = [
    ("threshold made inclusive", "if rate >= thr:", "if rate > thr:", T["edge"]),
    ("evidence floor off by one", "if n < self.min_events:", "if n <= self.min_events:", T["floor"]),
    ("explicit request ignored", "if explicit:", "if False:", T["explicit"]),
    ("unknown outcome read as unused",
     '            if used is None:\n                self._bump("record.unknown")\n                return False\n',
     "            if used is None:\n                used = False\n", T["unknown"]),
    ("any value accepted as an outcome",
     '            if not isinstance(used, bool):\n                self._bump("record.rejected")\n'
     "                return False\n", "            used = bool(used)\n", T["bool"]),
    ("empty session pooled", "0 < len(s) <= MAX_ID_CHARS", "0 <= len(s) <= MAX_ID_CHARS", T["empty"]),
    ("probe disabled", "if self.probe_every and key.since % self.probe_every == 0:",
     "if False and key.since % self.probe_every == 0:", T["fifth"]),
    ("probe cadence off by one", "key.since % self.probe_every == 0",
     "(key.since - 1) % self.probe_every == 0", T["fifth"]),
    ("probe_every forced to zero", "self.probe_every = int(_clamp(probe_every, 0, 1000, PROBE_EVERY))",
     "self.probe_every = 0", T["starve"]),
    ("record keeps the probe clock", "key.win.append(used)\n                key.since = 0",
     "key.win.append(used)", T["clock"]),
    ("shadow returns skip", 'return Advice("skip" if mode == "on" else "fetch", "below_threshold"',
     'return Advice("skip", "below_threshold"', T["shadow"]),
    ("shadow arms the demand", 'key.skipped = mode == "on"', "key.skipped = True", T["unmatched"]),
    ("demand not counted as a use", "key.win.append(True)", "key.win.append(False)", T["demand"]),
]

MUTANTS += [
    ("sessions pooled", "sd, td = self._h(session), self._h(tool)", 'sd, td = self._h("s"), self._h(tool)', T["share"]),
    ("tools pooled", "sd, td = self._h(session), self._h(tool)", 'sd, td = self._h(session), self._h("t")', T["share"]),
    ("window unbounded", "self.win: deque = deque(maxlen=window)", "self.win: deque = deque()", T["window"]),
    ("sessions unbounded", "while len(self._sessions) > self.max_sessions:", "while False:", T["memory"]),
    ("newest session evicted", "self._sessions.popitem(last=False)", "self._sessions.popitem(last=True)", T["memory"]),
    ("a name leaks into the advice", "would_skip=True, tool_id=td, session_id=sd)",
     "would_skip=True, tool_id=tool, session_id=sd)", T["names"]),
    ("digest unsalted", "key=self._salt, ", "", T["salt"]),
    ("event says applied", "LAYER, mode, adv.action, False,", "LAYER, mode, adv.action, True,", T["event"]),
    ("hypothetical on every event", '(adv.would_skip or adv.action == "skip")', "True", T["event"]),
    ("off still decides", "if mode not in MODES:", "if False:", T["off"]),
]

MUTANTS += [
    ("threshold override ignored",
     "thr = self.threshold if threshold is None else _clamp(threshold, 0.0, 1.0, self.threshold)",
     "thr = self.threshold", T["thr"]),
    ("advice fault uncaught", "except Exception as exc:", "except ZeroDivisionError as exc:", T["fault"]),
    ("record fault uncaught",
     '        except Exception:\n            self._bump("error")\n            return False\n\n    def record_demand',
     '        except ZeroDivisionError:\n            self._bump("error")\n            return False\n\n'
     "    def record_demand", T["fault"]),
    ("break-even inverted", "return waste / (waste + gain) if", "return gain / (waste + gain) if", T["be"]),
    ("break-even ignores the prefix rate", "gain = read_rate * p + o * out_ratio", "gain = p + o * out_ratio", T["be"]),
    ("break-even accepts a bool", "if isinstance(x, bool) or not isinstance(x, (int, float))",
     "if not isinstance(x, (int, float))", T["be"]),
    ("disable switch ignored", 'if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in lk._TRUTHY:',
     "if False:", T["mode"]),
    ("kill header ignored", 'if names & {"all", "1", "true", "yes", LAYER}:', "if False:", T["mode"]),
    ("a typo in the mode passes", 'return raw if raw in lk.MODES else "off"', "return raw", T["mode"]),
]

if __name__ == "__main__":
    sys.exit(main())
