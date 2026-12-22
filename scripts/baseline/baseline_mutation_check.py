#!/usr/bin/env python3
"""Red-green-red for the baseline harness (stdlib driver; run it THROUGH heavy-run, it starts pytest).

1. GREEN: the named tests pass on the real tree.
2. RED: for each planted defect it copies scripts/baseline to a temp directory, edits the COPY, points the test file at it with
   BASELINE_SCRIPTS_DIR, and requires every named test to FAIL (a collection error or a missing test does not count).
The defects are the spend fences, the manifest freeze, the cap, the ceiling, the sandbox home, the cold nonce, the shadow arm, the
Latin square, the fake cache, the positive control and the key never stored. `--check-anchors` only verifies each edit applies once.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
GATEWAY = HERE.parents[1] / "cli" / "assets" / "gateway"
TEST = "tests/test_baseline_runner.py"

# (id, file, old, new, [named tests that must go red])
MUTATIONS = [
    ("loopback-check", "baseline_fences.py", "    if is_loopback(url):\n        return False\n", "    if True:\n        return False\n",
     ["test_check_upstream_refuses_non_loopback_unless_flags_and_explicit", "test_cli_refuses_a_non_loopback_upstream_and_opens_no_socket"]),
    ("connection-guard", "baseline_fences.py", "    if host not in LOOPBACK and not allow_remote:\n", "    if False:\n",
     ["test_connection_for_opens_no_socket_for_a_non_loopback_host"]),
    ("confirm-flag", "baseline_fences.py", "    if not confirm_spend:\n        raise Refused(", "    if False:\n        raise Refused(",
     ["test_cli_without_the_spend_flags_exits_2_and_writes_nothing"]),
    ("cap-at-80", "baseline_fences.py", "        return self.spent >= ABORT_FRACTION * self.cap", "        return False",
     ["test_cap_guard_trips_at_80_percent", "test_the_cap_aborts_at_80_percent_and_a_rerun_sends_nothing"]),
    ("call-ceiling", "baseline_exec.py", "            if self.calls_made >= self.max_calls:\n", "            if False:\n",
     ["test_the_call_ceiling_stops_before_the_extra_call"]),
    ("manifest-freeze", "baseline_manifest.py", "        if old != sha:", "        if False:",
     ["test_a_changed_manifest_is_refused_and_the_frozen_one_is_untouched", "test_a_changed_manifest_exits_2_and_adds_nothing_to_the_bundle"]),
    ("shadow-as-on", "baseline_sandbox.py", '        env[ENV_PREFIX + f.upper()] = "shadow"', '        env[ENV_PREFIX + f.upper()] = "on"',
     ["test_s_k_body_is_byte_equal_to_a1_and_f_k_differs"]),
    ("system-nonce", "baseline_driver.py", '    system = ("[run:%s]\\n" % nonce if nonce else "") + fx.system', "    system = fx.system",
     ["test_stateful_layers_fire_through_a_sandbox_gateway_and_runs_stay_cold", "test_the_cold_nonce_opens_the_system_prompt_and_not_the_first_user_message"]),
    ("latin-square", "baseline_plan.py", "[base[(i + b) % n] for i in range(n)]", "[base[i] for i in range(n)]",
     ["test_arm_order_is_reproducible_from_the_seed_and_a_latin_square"]),
    ("real-home", "baseline_sandbox.py", '"HOME": os.path.join(root, "home")', '"HOME": os.path.expanduser("~")',
     ["test_sandbox_env_never_contains_the_real_home_or_an_ambient_cheaper_variable"]),
    ("fake-cache-read", "fake_provider.py", "                read = keys[hit_at][1]", "                read = 0",
     ["test_fake_provider_cache_split_known_answer"]),
    ("positive-control", "baseline_replay.py", '            if not res["fires"]:\n                rec["fails_positive_control"].append(fid)\n', "            pass\n",
     ["test_positive_control_reports_a_feature_that_does_not_fire"]),
    ("key-stored", "baseline_exec.py", '"cold_nonce": nonce,', '"cold_nonce": self.key,',
     ["test_the_bundle_matches_schema_v1_and_holds_no_content"]),
    # the design critic's changes (docs/attribution/baseline-protocol.md, "Critic changes")
    ("cache-share-check", "baseline_summary.py", '"instrument_invalid": d > tol,', '"instrument_invalid": False,',
     ["test_the_a1_a2_cache_read_share_check_marks_the_instrument_invalid"]),
    ("incomplete-block", "baseline_summary.py", "set(arms) == set(arm_names) and ", "",
     ["test_intention_to_treat_keeps_every_started_run_and_drops_an_incomplete_block_whole"]),
    ("rerun-guard", "baseline_summary.py", '    return row.get("exit_status") == "error" and str(row.get("stop_reason", "")).split("error:", 1)[-1] in RERUN_CODES',
     "    return True", ["test_a_rerun_is_allowed_only_for_a_listed_infrastructure_code", "test_a_rerun_appends_a_new_row_and_the_original_stays"]),
    ("register-working-copy", "baseline_register.py", '    shown = _git(root, "show", "HEAD:" + rel)', '    shown = type("S", (), {"stdout": p.read_text()})()',
     ["test_the_register_is_verified_with_git_not_trusted"]),
    ("register-membership", "baseline_register.py", "    if manifest_sha not in listed:", "    if False:",
     ["test_the_register_is_verified_with_git_not_trusted"]),
    ("register-required", "baseline_runner.py", "        REG.check_register(msha, a.register)               # git-verified", "        pass                                               # git-verified",
     ["test_a_real_run_is_refused_without_a_committed_register_entry_and_opens_no_socket"]),
    ("one-key-per-arm", "baseline_exec.py", 'self.keys.get(spec["arm"], self.key)', "self.key",
     ["test_one_provider_key_per_arm_end_to_end"]),
    ("keys-distinct", "baseline_runner.py", "        if len(set(names.values())) != len(names) or len(set(keys.values())) != len(keys):", "        if False:",
     ["test_a_real_run_needs_one_distinct_key_per_arm"]),
    ("meter-fails-open", "baseline_prices.py", "    if usd is not None:\n        return usd, False\n", "    return usd or 0.0, False\n",
     ["test_the_meter_fails_closed_on_an_unknown_rate"]),
    ("unmetered-tolerated", "baseline_exec.py", "        if res.status == 200 and not res.usage_present:", "        if False:",
     ["test_an_answer_with_no_usage_aborts_the_plan_instead_of_costing_zero"]),
    ("kill-projected-spend", "baseline_exec.py", '            if r["spent"] + r["last"] * max(0, r["max_turns"] - r["turns"]) > self.max_run_usd:', "            if False:",
     ["test_a_run_is_killed_on_projected_spend_and_the_plan_goes_on"]),
    ("kill-wall-clock", "baseline_exec.py", '            if time.time() - r["t0"] > self.max_run_seconds:', "            if False:",
     ["test_a_run_is_killed_on_wall_clock_before_the_next_call"]),
]


def pytest_cmd(names):
    return [sys.executable, "-m", "pytest", TEST, "-k", " or ".join(names), "-q", "-p", "no:cacheprovider", "--no-header", "-rf"]


def run(names, scripts_dir):
    env = {**os.environ, "BASELINE_SCRIPTS_DIR": str(scripts_dir), "BASELINE_APP_DIR": str(GATEWAY / "app"), "CHEAPER_FEATURES_FILE": "/nonexistent/cheaper-features.json"}
    cp = subprocess.run(pytest_cmd(names), cwd=str(GATEWAY), env=env, capture_output=True, text=True)
    return cp.returncode, cp.stdout + cp.stderr


def apply(root: Path, fname: str, old: str, new: str) -> None:
    p = root / fname
    s = p.read_text()
    if s.count(old) != 1:
        raise SystemExit("anchor not found exactly once in %s: %r (found %d)" % (fname, old[:60], s.count(old)))
    p.write_text(s.replace(old, new))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check-anchors", action="store_true")
    ap.add_argument("--only", help="comma list of mutation ids")
    a = ap.parse_args(argv)
    chosen = [m for m in MUTATIONS if not a.only or m[0] in a.only.split(",")]
    for _id, f, old, new, _t in chosen:
        with tempfile.TemporaryDirectory() as td:
            shutil.copytree(HERE, Path(td) / "b", ignore=shutil.ignore_patterns("__pycache__"))
            apply(Path(td) / "b", f, old, new)
    if a.check_anchors:
        print("anchors ok: %d mutations" % len(chosen))
        return 0
    all_names = sorted({n for m in chosen for n in m[4]})
    rc, out = run(all_names, HERE)
    print("GREEN on the real tree: %s" % ("yes" if rc == 0 else "NO"), flush=True)
    if rc != 0:
        print(out[-3000:])
        return 1
    with tempfile.TemporaryDirectory() as td:                      # the same tests on an UNEDITED copy: proves a red is not the copy breaking
        root = Path(td) / "b"
        shutil.copytree(HERE, root, ignore=shutil.ignore_patterns("__pycache__"))
        rc, out = run(all_names, root)
    print("GREEN on an unedited copy: %s" % ("yes" if rc == 0 else "NO"), flush=True)
    if rc != 0:
        print(out[-3000:])
        return 1
    bad = []
    for _id, f, old, new, names in chosen:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "b"
            shutil.copytree(HERE, root, ignore=shutil.ignore_patterns("__pycache__"))
            apply(root, f, old, new)
            rc, out = run(names, root)
        failed = set(re.findall(r"FAILED [^\s]*::(\w+)", out))
        red = [n for n in names if n in failed]
        ok = rc != 0 and len(red) == len(names)
        print("%-22s %s  red: %s" % (_id, "RED (good)" if ok else "NOT RED", ",".join(red) or "-"), flush=True)
        if not ok:
            bad.append(_id)
            print(out[-1500:])
    print("mutations that stayed green: %s" % (bad or "none"))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
