#!/usr/bin/env python3
"""Mutation check for model_switch.py and scripts/model_switch_ceiling.py.

Copies the app, the two test files, conftest and the two scripts into a scratch tree, confirms the control run is
green, then breaks ONE line at a time and requires pytest to go red. A mutant that survives means the line is not
pinned. Run from anywhere: python3 docs/infra-savings/2026-12-21-fragment-set-model-switch-mutation-check.py"""

import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
GW = os.path.join("cli", "assets", "gateway")
TESTS = [os.path.join(GW, "tests", n) for n in ("test_model_switch.py", "test_model_switch_ceiling.py")]
LIB = os.path.join(GW, "app", "model_switch.py")
SCRIPT = os.path.join("scripts", "model_switch_ceiling.py")

# (file, old text, new text, a word the killing test's name must contain)
MUTANTS = [
    (LIB, "g = turn_cost(target, sh, rates_fn, rewrite=t == 0, out_mult=out_mult)",
     "g = turn_cost(target, sh, rates_fn, rewrite=False, out_mult=out_mult)", "known_answer"),
    (LIB, "cold = gap_s is not None and gap_s > ttl_for(prev)", "cold = gap_s is not None and gap_s >= ttl_for(prev)",
     "lifetime"),
    (LIB, "if be is None and acc > _EPS:", "if be is None and acc >= 0:", "break_even"),
    (LIB, '((s.ctx - w) * r["cacheRead"])', '((s.ctx - w) * r["in"])', "known_answer"),
    (LIB, "if task_class in tc.CRITICAL:", "if False:", "stand_down"),
    (LIB, "return v if isinstance(v, bool) else None", "return bool(v)", "evidence"),
    (LIB, "    if mid_tool_loop:\n        return stay", "    if False:\n        return stay", "stand_down"),
    (LIB, "    applied: bool = False\n\n    def detail", "    applied: bool = True\n\n    def detail", "stand_down"),
    (LIB, 'if names & {"all", "1", "true", "yes", LAYER}:', 'if names & {"all", "1", "true", "yes"}:', "fallback"),
    (LIB, "eco.ratio >= multiple", "eco.ratio >= 0", "stand_down"),
    (LIB, "and expected_turns >= 1 else None", "and expected_turns >= 1 else 10", "stand_down"),
    (LIB, "        return f in _READS[t]", "        return True", "reasoning"),
    (LIB, 'if mode not in ("shadow", "on"):', 'if mode not in ("shadow", "on", "off"):', "off"),
    (LIB, "action=action, applied=False,", "action=action, applied=True,", "shadow"),
    (LIB, "while len(self._d) > self.maxlen:", "while len(self._d) > self.maxlen + 10:", "tracker"),
    (LIB, "if now - hit[0] > self.ttl_s:", "if now - hit[0] > self.ttl_s * 1000:", "tracker"),
    (LIB, "ok = status is None or (isinstance(status, int) and 200 <= status < 300)", "ok = True", "usage"),
    (LIB, "if _canon(prev_model) != _canon(model):", "if False:", "router_flip"),
    (LIB, "len(sheets) > 2", "False", "cliff"),
]

MUTANTS += [
    (SCRIPT, "rows[j].base - rows[j].cf if rows[j].down else 0.0", "rows[j].base - rows[j].sw if rows[j].down else 0.0",
     "brute_force"),
    (SCRIPT, "r.cf = bill(ent_t, c.inn, c.cr, c.w5, c.w1, c.out, 0.0, out_mult)",
     "r.cf = bill(ent, c.inn, c.cr, c.w5, c.w1, c.out, 0.0, out_mult)", "prices_a_call"),
    (SCRIPT, "penalty = 0.0 if cold else prev.sw - prev.cf", "penalty = 0.0", "horizon_is_too_short"),
    (SCRIPT, "return ca / cb if cb else 0.0", "return 1.0", "each_rule"),
    (SCRIPT, "if prev is not None and prev.served != c.served:", "if False:", "router_switches"),
    (SCRIPT, '"lost_money": sum(1 for g in got if g < 0)', '"lost_money": sum(1 for g in got if g > 0)', "fold"),
]


def pytest_run(tree):
    env = dict(os.environ, CHEAPER_FEATURES_FILE="/nonexistent/features.json", PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rf", "--tb=no"] + TESTS,
                       cwd=tree, env=env, capture_output=True, text=True)
    failed = [ln.split()[1] for ln in p.stdout.splitlines() if ln.startswith("FAILED")]
    tail = [ln for ln in p.stdout.splitlines() if " passed" in ln or " failed" in ln or " error" in ln]
    return p.returncode, failed, (tail[-1] if tail else p.stdout[-200:])


def build_tree():
    tree = tempfile.mkdtemp(prefix="model-switch-mut-")
    app = os.path.join(GW, "app")
    shutil.copytree(os.path.join(ROOT, app), os.path.join(tree, app), ignore=shutil.ignore_patterns("__pycache__"))
    os.makedirs(os.path.join(tree, GW, "tests"))
    for rel in TESTS + [os.path.join(GW, "tests", "conftest.py")]:
        shutil.copy(os.path.join(ROOT, rel), os.path.join(tree, rel))
    os.makedirs(os.path.join(tree, "scripts"))
    for n in ("model_switch_ceiling.py", "traffic_analysis.py"):
        shutil.copy(os.path.join(ROOT, "scripts", n), os.path.join(tree, "scripts", n))
    return tree


def main():
    tree = build_tree()
    rc, failed, tail = pytest_run(tree)
    print("control: rc=%s %s" % (rc, tail))
    if rc != 0:
        print("the control is red, so no mutant result means anything:", failed[:5])
        return 2
    survived = killed = 0
    for rel, old, new, word in MUTANTS:
        path = os.path.join(tree, rel)
        src = open(path, encoding="utf-8").read()
        if src.count(old) != 1:
            print("ANCHOR NOT UNIQUE (%d): %s" % (src.count(old), old[:60]))
            survived += 1
            continue
        open(path, "w", encoding="utf-8").write(src.replace(old, new))
        rc, failed, _ = pytest_run(tree)
        open(path, "w", encoding="utf-8").write(src)
        hit = [n.split("::")[-1] for n in failed if word in n]
        if rc != 0 and hit:
            killed += 1
            print("KILLED   %-26s by %s" % (word, hit[0][:70]))
        else:
            survived += 1
            print("SURVIVED %-26s rc=%s failed=%s :: %s" % (word, rc, [n.split("::")[-1][:40] for n in failed[:2]], old[:50]))
    rc, _, tail = pytest_run(tree)
    print("control after restore: rc=%s %s" % (rc, tail))
    print("mutants: killed %d of %d, survived %d" % (killed, len(MUTANTS), survived))
    shutil.rmtree(tree, ignore_errors=True)
    return 0 if survived == 0 and rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
