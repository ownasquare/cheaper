#!/usr/bin/env python3
"""Red-green-red proof for the per-feature attribution capture, store, routes and hooks.

Each mutant breaks ONE line the capture depends on, then runs the test that names that behaviour. The test must go
red. A control run first proves the named tests are green on the untouched tree (a mutant "killed" against a tree whose
tests were already red would prove nothing). Every file is restored in a `finally` and checked by sha256 at the end.

It rewrites source files in place, so it refuses to run unless MUTATE_IN_SCRATCH=1 (a heavy-run staged copy, never the
shared checkout):

    MUTATE_IN_SCRATCH=1 python3 scripts/mutate_attribution_capture.py [--only M3,M5]

Exit 0 when the control is green and every mutant is killed; 1 otherwise. Docs: docs/attribution/2026-12-21-attribution-capture.md.
"""
import hashlib
import os
import subprocess
import sys

GW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli", "assets", "gateway")
CAP = "tests/test_attribution_capture.py::"
MUTANTS = [
    ("M1", "a booking layer's status/usage_source never reach its stage", "app/more_layers.py",
     'norm["status"], norm["usage_source"] = u.get("status"), u.get("usage_source")', "pass",
     "tests/test_attribution_booking.py::test_an_adopted_layer_that_applied_books_its_row_through_the_stage"),
    ("M2", "a switch change is never told to the evidence log", "app/features.py",
     "        _notify(feature_id, state, prev, source)\n", "        pass\n",
     CAP + "test_a_profile_switch_through_the_store_is_logged_as_a_profile_not_as_observed"),
    ("M3", "the evidence routes are not on the app", "app/app.py",
     "app.include_router(attribution_api.router)", "pass",
     "tests/test_attribution_api.py::test_the_routes_need_the_token"),
    ("M4", "a catalog layer's own fault is not noted", "app/layer_catalog.py",
     "_evidence(\"note_error\", lname)                            # a fault in the layer's own call",
     "pass                            # a fault in the layer's own call",
     CAP + "test_a_catalog_layer_that_faulted_is_an_error_for_that_layer_only"),
    ("M5", "the latency breaker stand-down is not noted", "app/layer_catalog.py",
     '_evidence("note_skip", (lname,), "layer_breaker")', "pass",
     CAP + "test_a_layer_the_latency_breaker_switched_off_is_a_recorded_stand_down_not_silence"),
    ("M6", "a noted fault is never written as outcome E", "app/attribution_writer.py",
     "        if fid in ctx.errors:", "        if False:",
     "tests/test_attribution_store.py::test_a_layer_that_faulted_is_written_as_outcome_E_and_another_layer_is_not_blamed"),
    ("M7", "the chat hash is never produced", "app/attribution.py",
     "    if not salt or not raw_session_id:", "    if True:",
     CAP + "test_the_chat_is_a_salted_hash_and_the_raw_id_is_never_stored"),
    ("M8", "a forgotten chat is not matched to its tombstone", "app/attribution_forget.py",
     "            chats[h] = t", "            pass",
     "tests/test_attribution_forget.py::test_a_forgotten_chat_leaves_exposure_and_the_ledger_and_the_drop_is_stated"),
    ("M9", "healthz never advertises the capability", "app/app.py",
     '"attribution": attribution.enabled(),', '"attribution": False,',
     "tests/test_attribution_api.py::test_healthz_advertises_the_capability"),
]


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def run(test):
    p = subprocess.run([sys.executable, "-m", "pytest", test, "-q", "-x", "-p", "no:cacheprovider", "--no-header",
                        "--tb=line", "-rf"], cwd=GW, capture_output=True, text=True)
    return p.returncode, p.stdout


def main(argv):
    if os.environ.get("MUTATE_IN_SCRATCH") != "1":
        print("refused: this rewrites source files in place; run it in a scratch copy with MUTATE_IN_SCRATCH=1")
        return 2
    only = None
    if "--only" in argv:
        only = argv[argv.index("--only") + 1].split(",")
    chosen = [m for m in MUTANTS if only is None or m[0] in only]
    files = sorted({m[2] for m in chosen})
    before = {f: sha(os.path.join(GW, f)) for f in files}
    bad = 0
    for mid, what, _f, _o, _n, test in chosen:
        rc, out = run(test)
        if rc != 0:
            print("CONTROL RED %s: %s\n%s" % (mid, test, out[-600:]))
            bad += 1
    if bad:
        print("control is not green: nothing below would prove anything")
        return 1
    print("control: %d named tests green" % len(chosen))
    survived = 0
    for mid, what, rel, old, new, test in chosen:
        path = os.path.join(GW, rel)
        with open(path, encoding="utf-8") as f:
            src = f.read()
        if src.count(old) != 1:
            print("%s  CANNOT APPLY (%d matches for the line) in %s" % (mid, src.count(old), rel))
            survived += 1
            continue
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(src.replace(old, new))
            rc, out = run(test)
        finally:
            with open(path, "w", encoding="utf-8") as f:
                f.write(src)
        killed = rc != 0 and test.split("::")[1] in out
        print("%s  %s  %s" % (mid, "killed  " if killed else "SURVIVED", what))
        if not killed:
            survived += 1
    after = {f: sha(os.path.join(GW, f)) for f in files}
    restored = before == after
    print("files restored byte for byte: %s" % restored)
    print("%d mutants, %d killed, %d not killed" % (len(chosen), len(chosen) - survived, survived))
    return 0 if (survived == 0 and restored) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
