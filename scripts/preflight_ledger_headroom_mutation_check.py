#!/usr/bin/env python3
"""Mutation check for preflight_ledger_headroom: break ONE line at a time in a scratch copy and require
the test named for it to go red.

Each mutant is (label, anchor, replacement, test). The anchor must occur exactly once in
`scripts/preflight_ledger_headroom.py` and the replacement must be present afterwards, so a mutant that did
not land fails loudly instead of "surviving". The control run (no change) must be green. Nothing here
touches the working tree: the script, its reader and the gateway app are copied to a temp dir.

    python3 scripts/preflight_ledger_headroom_mutation_check.py      # exit 1 on a survivor or a bad control
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GW = ROOT / "cli" / "assets" / "gateway"
TEST = "tests/test_preflight_ledger_headroom.py"
PY = [sys.executable, "-m", "pytest", TEST, "-q", "-p", "no:cacheprovider", "--no-header", "-rf"]


def pytest_failures(tmp):
    try:
        p = subprocess.run(PY, cwd=tmp / "cli" / "assets" / "gateway", capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return 124, ["<timeout>"], ["timeout"]
    failed = [ln.split("::", 1)[1].split(" ", 1)[0].split("[")[0]
              for ln in p.stdout.splitlines() if ln.startswith("FAILED")]
    return p.returncode, failed, p.stdout.strip().splitlines()[-1:] or [""]


def scratch():
    tmp = Path(tempfile.mkdtemp(prefix="pcal-mutation-"))
    (tmp / "scripts").mkdir()
    for name in ("preflight_ledger_headroom.py", "traffic_analysis.py"):
        shutil.copy(ROOT / "scripts" / name, tmp / "scripts" / name)
    gw = tmp / "cli" / "assets" / "gateway"
    shutil.copytree(GW / "app", gw / "app", ignore=shutil.ignore_patterns("__pycache__"))
    (gw / "tests").mkdir()
    for name in ("test_preflight_ledger_headroom.py", "conftest.py"):
        shutil.copy(GW / "tests" / name, gw / "tests" / name)
    return tmp


def main():
    code, failed, last = pytest_failures(scratch())
    print("control:", last[0])
    if code != 0:
        return 1
    bad = 0
    for label, anchor, new, test in MUTANTS:
        tmp = scratch()
        f = tmp / "scripts" / "preflight_ledger_headroom.py"
        src = f.read_text()
        assert src.count(anchor) == 1, f"{label}: anchor occurs {src.count(anchor)} times"
        f.write_text(src.replace(anchor, new))
        assert new in f.read_text(), label
        code, failed, _ = pytest_failures(tmp)
        verdict = ("CAUGHT" if test in failed else "TIMEOUT" if "<timeout>" in failed
                   else "OTHER" if failed else "SURVIVED")
        bad += verdict != "CAUGHT"
        print(f"{verdict:8} {label:34} {test} {'' if verdict == 'CAUGHT' else failed[:2]}")
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{len(MUTANTS) - bad} of {len(MUTANTS)} caught by the named test")
    return 1 if bad else 0


WIN = "test_the_window_fractions_and_overs_are_the_hand_computed_ones"
SOFT = "test_the_soft_limit_shares_and_the_estimate_sensitivity_are_hand_computed"
NAMED = "test_a_window_is_named_never_guessed_for_a_family"
MUTANTS = [
    ("one-million window value",
     "return 1_000_000 if m in W_1M else 200_000 if m in W_200K else None",
     "return 2_000_000 if m in W_1M else 200_000 if m in W_200K else None", WIN),
    ("window guessed for an unnamed id",
     "return 1_000_000 if m in W_1M else 200_000 if m in W_200K else None",
     "return 1_000_000 if m in W_1M else 200_000 if m in W_200K else 1_000_000", NAMED),
    ("over: exactly the window counts", "sum(1 for t, w in win if t > w)", "sum(1 for t, w in win if t >= w)", WIN),
    ("fractions list", "FIT_FRACTIONS = (0.75, 0.90, 0.95)", "FIT_FRACTIONS = (0.75, 0.80, 0.95)", WIN),
    ("over soft: exactly the limit counts", 'st["over_soft_limit"] = sum(1 for t, lm in lim if t > lm)',
     'st["over_soft_limit"] = sum(1 for t, lm in lim if t >= lm)', SOFT),
    ("sensitivity: exactly the limit fires", "sum(1 for t, lm in lim if f * t > lm)",
     "sum(1 for t, lm in lim if f * t >= lm)", SOFT),
    ("sensitivity: factor ignored", "sum(1 for t, lm in lim if f * t > lm)", "sum(1 for t, lm in lim if t > lm)", SOFT),
    ("fit gate at 80 percent", "if f * t >= 0.9 * w)", "if f * t >= 0.8 * w)", SOFT),
    ("date suffix kept", 'r"(\\[[^\\]]*\\]|-20\\d{6}|-latest)$"', 'r"(\\[[^\\]]*\\]|-latest)$"',
     "test_canonical_strips_a_date_and_the_one_million_marker"),
    ("family never read", 'return m.group(1) if m else "other"', 'return "other"',
     "test_the_family_is_read_from_the_model_name"),
    ("non-2xx not reported", 'excluded.get("non_2xx", 0)', "0",
     "test_the_population_drops_codex_and_a_500_and_leaks_no_session_id"),
    ("unmapped models not listed", "for c in calls if documented_window(c.served) is None)", "for c in calls if False)", NAMED),
]


if __name__ == "__main__":
    sys.exit(main())
