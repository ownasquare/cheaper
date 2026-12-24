#!/usr/bin/env python3
"""Mutation check for packing.py: break one guard at a time, in a scratch copy, and require a named
test to go red.

Not a measure of the layer's value, only of whether the tests can fail. Each mutant replaces ONE
anchored text in a scratch copy of `packing.py` (the anchor must occur exactly once, and the new text
must be present afterwards, or the run stops: a mutant that did not apply would "survive" for the
wrong reason). The control, unmutated, must pass first. The real tree is never touched.

Usage:  python3 scripts/packing_mutants.py [--keep] [--only NAME]   (run it through heavy-run)
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, ".."))
GW = os.path.join(REPO, "cli", "assets", "gateway")
TESTS = ["tests/test_packing.py", "tests/test_packing_replay.py"]
SKIP_SLOW = "not overhead and not inside_the_budget"   # the two latency tests: slow, not what a guard mutant needs

_REORDER = '''    if isinstance(new.get("tools"), list):
        new["tools"] = list(reversed(new["tools"]))
    info = {"markers": st.markers, "retagged": st.changed}
'''
_SPACES = '''    if isinstance(new.get("messages"), list):
        new["messages"] = [
            ({**m, "content": [({**b, "text": b["text"].replace(" ", "")}
                                if isinstance(b, dict) and isinstance(b.get("text"), str) else b)
                               for b in m["content"]]}
             if isinstance(m, dict) and isinstance(m.get("content"), list) else m)
            for m in new["messages"]]
    info = {"markers": st.markers, "retagged": st.changed}
'''
_INFO = '    info = {"markers": st.markers, "retagged": st.changed}\n'

# (name, anchor, replacement)
MUTANTS = [
    ("reorders_tools", _INFO, _REORDER),
    ("strips_spaces_from_text", _INFO, _SPACES),
    ("unknown_cache_control_keys_allowed",
     'and set(cc) <= {"type", "ttl"} and cc.get("ttl") in (None, "5m", "1h"))',
     'and cc.get("ttl") in (None, "5m", "1h"))'),
    ("nested_markers_skipped", "if depth < 3 and isinstance(c, list):", "if depth < 0 and isinstance(c, list):"),
    ("top_level_ttl_not_retagged", 'elif top.get("ttl") != ttl:', "elif False:"),
    ("input_mutated_in_place", 'out = {**blk, "cache_control": {**cc, "ttl": ttl}}',
     'cc["ttl"] = ttl\n            out = blk'),
    ("slow_gate_inverted", "if gap_s < SLOW_GAP_S:", "if gap_s > SLOW_GAP_S:"),
    ("any_model_counts_as_having_a_1h_rate",
     'return bool(entry) and entry.get("cacheWrite1h") is not None and entry.get("cacheWrite") is not None',
     "return True"),
    ("unproven_dimension_accepted", "all(dim_state(t.family, d) in (FREE, CONDITIONAL) for d in t.dims)",
     "all(dim_state(t.family, d) in (FREE, CONDITIONAL, NOT_FREE, UNVERIFIED) for d in t.dims)"),
    ("kill_header_ignored", 'if names & {"all", "1", "true", "yes", LAYER}:', "if False:"),
    ("estimates_drive_the_selector",
     'verdicts[t.id] = compare(ctrl, window.arm(fam, t.id, now, policy.window_s, "observed"), policy)',
     'verdicts[t.id] = compare(ctrl, window.arm(fam, t.id, now, policy.window_s, "estimated"), policy)'),
    ("overconfident_comparison", 'kind = "better" if lo > policy.margin', 'kind = "better" if diff > policy.margin'),
    # The mirror of the line above, added with the test that pins both (`worse` rests on the UPPER bound).
    ("overconfident_worse_verdict", 'else "worse" if hi < -policy.margin', 'else "worse" if diff < -policy.margin'),
    ("exploration_cap_removed",
     'explore_fraction=min(MAX_EXPLORE, num("CHEAPER_PACKING_EXPLORE", 0.0, 0.0, 1.0)),',
     'explore_fraction=num("CHEAPER_PACKING_EXPLORE", 0.0, 0.0, 1.0),'),
    ("exploration_share_doubled",
     "< int(policy.explore_fraction * 10_000):", "< int(policy.explore_fraction * 20_000):"),
    ("entries_never_expire", "alive = [e for e in self.entries if ts - e[2] <= e[1]]",
     "alive = list(self.entries)"),
    ("a_read_does_not_restart_the_lifetime", "            best[2] = ts\n", "            pass\n"),
    ("hit_and_partial_swapped", 'return "hit" if w == 0 else "partial"', 'return "partial" if w == 0 else "hit"'),
    ("shadow_outcome_credited_to_the_challenger",
     'arm_t = ctx.template if ctx.mode == "on" else FALLBACK', "arm_t = ctx.template"),
    ("shadow_changes_the_request", 'if m == "on" and info["reason"] == "ok":', 'if info["reason"] == "ok":'),
    ("unknown_usage_treated_as_known", "known = None not in (cr, w5, w1, inn)", "known = True"),
    ("a_call_counts_as_a_session", "sk = self.session_key(o.session)", "sk = self.session_key(o.session + str(o.ts))"),
]


def _scratch_tree():
    """A scratch copy of just what the tests import: the gateway app and tests, and two scripts."""
    root = tempfile.mkdtemp(prefix="packing-mutants-")
    gw = os.path.join(root, "cli", "assets", "gateway")
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", "node_modules")
    shutil.copytree(os.path.join(GW, "app"), os.path.join(gw, "app"), ignore=ignore)
    shutil.copytree(os.path.join(GW, "tests"), os.path.join(gw, "tests"), ignore=ignore)
    os.makedirs(os.path.join(root, "scripts"))
    for name in ("packing_replay.py", "traffic_analysis.py"):
        shutil.copy(os.path.join(REPO, "scripts", name), os.path.join(root, "scripts", name))
    return root, gw


def _pytest(gw):
    p = subprocess.run([sys.executable, "-m", "pytest", *TESTS, "-q", "-x", "-p", "no:cacheprovider",
                        "-k", SKIP_SLOW, "-rf"], cwd=gw, capture_output=True, text=True)
    failed = [ln.strip() for ln in p.stdout.splitlines() if ln.startswith("FAILED")]
    last = [ln for ln in p.stdout.splitlines() if ln.strip()][-1:] or [""]
    return p.returncode, (failed[0][:160] if failed else ""), last[0].strip()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--keep", action="store_true")
    ap.add_argument("--only")
    a = ap.parse_args(argv)
    root, gw = _scratch_tree()
    target = os.path.join(gw, "app", "packing.py")
    original = open(target, encoding="utf-8").read()
    rows, ok = [], True
    try:
        rc, failed, last = _pytest(gw)
        print("control (unmutated): exit %d  %s" % (rc, last))
        if rc != 0:
            print("the control is not green, so no mutant result means anything:", failed)
            return 2
        for name, anchor, new in MUTANTS:
            if a.only and a.only != name:
                continue
            n = original.count(anchor)
            if n != 1:
                print("%-46s ANCHOR OCCURS %d TIMES, stopping" % (name, n))
                return 3
            mutated = original.replace(anchor, new)
            if mutated == original or new not in mutated:
                print("%-46s MUTATION DID NOT APPLY, stopping" % name)
                return 3
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(mutated)
            rc, failed, last = _pytest(gw)
            caught = rc == 1 and bool(failed)
            ok = ok and caught
            rows.append((name, caught))
            print("%-46s %s  %s" % (name, "CAUGHT  " if caught else "SURVIVED", failed or last))
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(original)
        print("caught %d of %d" % (sum(1 for _, c in rows if c), len(rows)))
    finally:
        if not a.keep:
            shutil.rmtree(root, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
