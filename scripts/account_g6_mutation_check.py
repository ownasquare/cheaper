#!/usr/bin/env python3
"""Mutation check for G6 (`cli/assets/gateway/tests/test_no_account_in_gateway.py`).

A green scanner only means something if it can go red, and a scanner that fires on everything is as useless as
one that never fires. This breaks the scanner (and, for the tier check, the registry) ONE rule at a time in a
private copy of `cli/assets/gateway`, and requires the NAMED test to fail each time. A mutant the tests do not
catch is reported and makes the run exit 1.

  python3 scripts/account_g6_mutation_check.py [<repo root> [<mutant id prefix> ...]]

Needs an interpreter with pytest and the gateway's imports (default: the running interpreter; override with
PYTHON). The gateway pytest suite runs `--local` under heavy-run, because the remote hosts have no pytest:

  heavy-run.py --local --reason acct-g6 -- python3 scripts/account_g6_mutation_check.py

Per mutant it asserts, in the same step as the edit: the anchor occurs exactly once, and after the write the new
text is present and the old text is not. The CONTROL (no mutation) must pass first with a non-zero test count, or
every "caught" would only mean "the suite was already red".
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ARGS = sys.argv[1:]
ROOT = os.path.abspath(ARGS[0]) if ARGS else os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
IDS = ARGS[1:]
PYTHON = os.environ.get("PYTHON", sys.executable)
SRC = os.path.join(ROOT, "cli", "assets", "gateway")
T = "tests/test_no_account_in_gateway.py"
FEATURES = "app/features.py"

# (id, file inside gateway/, old, new, name of a test that MUST fail)
MUTANTS = [
    ("G1 the account-host pattern can never match", T,
     'r"account\\.cheaper\\.app"', 'r"account\\.cheaper\\.appx"',
     "test_the_planted_python_fixture_trips_every_pattern"),
    ("G2 tests are no longer out of scope", T,
     'rel.parts[0] == "tests"', 'rel.parts[0] == "no-such-dir"',
     "test_tests_are_out_of_scope_so_this_file_and_its_fixtures_cannot_trip_the_scan"),
    ("G3 the scan reads only app.py", T,
     'rel.parts[0] == "tests"', 'rel.as_posix() != "app/app.py"',
     "test_the_scan_is_not_vacuous_it_reads_the_python_and_the_served_pages"),
    ("G4 the device-token pattern can never match", T,
     'r"(?<![A-Za-z0-9])chd_"', 'r"(?<![A-Za-z0-9])chd_never"',
     "test_the_planted_python_fixture_trips_every_pattern"),
    ("G5 the route check ignores /me", T,
     "whoami|me|token", "whoami|token",
     "test_a_planted_account_route_is_flagged_and_known_good_routes_are_not"),
    ("G6 a served page is no longer checked for chd_", T,
     'for k in ("account_host", "device_token_prefix", "entitlement_file", "account_state_dir")}',
     'for k in ("account_host", "entitlement_file", "account_state_dir")}',
     "test_planted_violation_in_a_served_page_is_flagged"),
    ("G7 a loose word pattern creeps in", T,
     '    "account_slug": re.compile(r"cheaper-account"),\n',
     '    "account_slug": re.compile(r"cheaper-account"),\n    "loose": re.compile(r"\\baccount\\b"),\n',
     "test_the_clean_sample_has_no_hit_so_no_loose_word_pattern_has_crept_in"),
    ("G8 python files are not read", T,
     'if p.suffix == ".py":\n            patterns = PY_PATTERNS', 'if p.suffix == ".pyx":\n            patterns = PY_PATTERNS',
     "test_the_gateway_source_has_no_account_reference_and_the_counts_say_so"),
    ("G9 the registry grows a tier", FEATURES,
     "    tier: Optional[str] = None ", '    tier: Optional[str] = "free" ',
     "test_every_feature_tier_is_none_through_the_features_module"),
    ("G10 the import pattern is anchored wrong", T,
     r'r"^\s*(?:import|from)\s+account\b"', r'r"^\s*(?:import|from)\s+accounts\b"',
     "test_the_planted_python_fixture_trips_every_pattern"),
    ("G11 the scan hides real hits (counts forced to zero)", T,
     "    return {name: c.get(name, 0) for name in patterns}", "    return {name: 0 for name in patterns}",
     "test_the_planted_python_fixture_trips_every_pattern"),
]


def copy_gateway():
    d = tempfile.mkdtemp(prefix="acct-g6-mut-")
    dst = os.path.join(d, "gateway")
    shutil.copytree(SRC, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"))
    return d, dst


def run_tests(gw):
    env = dict(os.environ)
    env["CHEAPER_FEATURES_FILE"] = "/nonexistent/cheaper-features.json"
    env.pop("PYTHONPATH", None)
    cmd = [PYTHON, "-m", "pytest", T, "-q", "-rf", "-p", "no:cacheprovider", "--no-header"]
    p = subprocess.run(cmd, cwd=gw, env=env, capture_output=True, text=True, timeout=900)
    out = p.stdout + p.stderr
    failed = set(re.findall(r"^FAILED \S+::(\w+)", out, re.M))
    m = re.search(r"(\d+) passed", out)
    mf = re.search(r"(\d+) failed", out)
    return p.returncode, int(m.group(1)) if m else 0, int(mf.group(1)) if mf else 0, failed, out


def main():
    d, gw = copy_gateway()
    rc, passed, failed_n, _f, out = run_tests(gw)
    shutil.rmtree(d, ignore_errors=True)
    ok = rc == 0 and passed > 0 and failed_n == 0
    print(f"CONTROL: passed={passed} failed={failed_n} -> {'green' if ok else 'RED (stop: every kill would be meaningless)'}")
    if not ok:
        print(out[-3000:])
        return 1
    bad = 0
    rows = []
    for mid, rel, old, new, must in MUTANTS:
        if IDS and not any(mid.startswith(i) for i in IDS):
            continue
        d, gw = copy_gateway()
        path = os.path.join(gw, rel)
        src = open(path, encoding="utf-8").read()
        n = src.count(old)
        if n != 1:
            rows.append((mid, "ANCHOR", f"anchor occurs {n}x in {rel}"))
            bad += 1
            shutil.rmtree(d, ignore_errors=True)
            continue
        out_src = src.replace(old, new, 1)
        open(path, "w", encoding="utf-8").write(out_src)
        after = open(path, encoding="utf-8").read()
        landed = after != src and (new == "" or new in after) and (old in new or old not in after)
        if not landed:
            rows.append((mid, "NOEDIT", "the edit did not land"))
            bad += 1
            shutil.rmtree(d, ignore_errors=True)
            continue
        # features.py is imported by the test via the gateway's own app dir (conftest puts it on sys.path).
        rc, passed, failed_n, failed, out = run_tests(gw)
        shutil.rmtree(d, ignore_errors=True)
        killed = rc != 0 and must in failed
        if not killed:
            bad += 1
        rows.append((mid, "KILLED" if killed else "SURVIVED",
                     f"red: {must} (failed={sorted(failed)})" if killed else f"rc={rc} failed={sorted(failed)} wanted {must}"))
    for mid, verdict, detail in rows:
        print(f"{mid:62s} {verdict:9s} {detail}")
    print(f"\n{len(rows)} mutants, {sum(1 for r in rows if r[1] == 'KILLED')} killed, {bad} not killed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
