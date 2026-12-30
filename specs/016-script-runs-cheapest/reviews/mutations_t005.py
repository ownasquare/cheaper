"""T005's three planted faults (tasks.md): each is put into the source, the named test runs, it must fail,
and the source is restored. The tests must pass first. Run from the repository root of a throwaway copy, with a
python that has pytest. `--check` only checks the anchors."""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path.cwd()
GATEWAY = ROOT / "cli/assets/gateway"
FEATURES = "cli/assets/gateway/app/features.py"
EXCEPTIONS = "docs/release/feature-exceptions.json"
OWN = "tests/test_script_runner_feature.py"
GATE = "tests/test_release_feature_gate.py"

# (name, file, from, to, test)
FAULTS = [
    ("no entry in feature-exceptions.json", EXCEPTIONS, '"id": "script_runner"', '"id": "script_runner_gone"', GATE),
    ("not listed as client side", FEATURES, '"mcp_diet", "rule_compact", "script_runner"})',
     '"mcp_diet", "rule_compact"})', OWN),
    ("not read as the hook reads it", FEATURES, '_HOOK_READ_SWITCHES = frozenset({"rule_compact", "script_runner"})',
     '_HOOK_READ_SWITCHES = frozenset({"rule_compact"})', OWN),
]


def run(tests):
    done = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", *tests], cwd=GATEWAY,
                          capture_output=True, text=True, timeout=900)
    lines = [x for x in done.stdout.splitlines() if x.startswith("FAILED") or " passed" in x or " failed" in x]
    return done.returncode, lines


def main():
    check = "--check" in sys.argv
    bad = 0
    if not check:
        code, lines = run([OWN, GATE])
        print(f"without a fault  exit {code}  {lines[-1:] }")
        if code != 0:
            print("stopped: the tests must pass first")
            return 1
    for name, file, old, new, test in FAULTS:
        path = ROOT / file
        source = path.read_text(encoding="utf-8")
        if source.count(old) != 1:
            print(f"ANCHOR   {name}")
            bad += 1
            continue
        if check:
            continue
        path.write_text(source.replace(old, new), encoding="utf-8")
        try:
            code, lines = run([test])
        finally:
            path.write_text(source, encoding="utf-8")
        killed = code == 1
        bad += not killed
        print(f"{'killed  ' if killed else 'SURVIVED'} {name}  exit {code}  {lines[:3]} {lines[-1:]}")
    print(f"faults {len(FAULTS)}, {'anchors missing' if check else 'not killed'} {bad}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
