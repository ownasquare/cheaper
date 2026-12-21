#!/usr/bin/env python3
"""Mutation check for effort_downgrade.py.

Copies the gateway app, the one test file and conftest into a scratch tree, confirms the control run is green,
then breaks ONE line at a time and requires pytest to go red in a test whose name contains the stated word. A
mutant that survives means that line is not pinned. Run: python3 docs/infra-savings/2026-12-21-intern-set-effort-downgrade-mutation-check.py"""

import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
GW = os.path.join("cli", "assets", "gateway")
TESTS = [os.path.join(GW, "tests", n) for n in ("test_effort_downgrade.py", "test_effort_downgrade_ceiling.py")]
LIB = os.path.join(GW, "app", "effort_downgrade.py")
SCRIPT = os.path.join("scripts", "effort_downgrade_ceiling.py")

# (old text, new text, a word the killing test's name must contain)
MUTANTS = [
    ('requested is not None and policy != "constant"', "requested is not None and False", "present_field"),
    ('if sig["raised"]:', "if False:", "raised"),
    ('requested is not None and sig["varied"]', "requested is not None and False", "varied"),
    ("v is True and RANK[lvl] > worst]", "v is True]", "lowest_successful"),
    ("for lvl, v in cells if v is False), default=-1)", "for lvl, v in cells if False), default=-1)",
     "previously_successful"),
    ("return v if isinstance(v, bool) else None", "return bool(v)", "non_bool"),
    ("    if m not in PER_MESSAGE_MODELS:\n        return stay", "    if False:\n        return stay", "stand_down"),
    ("    if mid_tool_loop:\n        return stay", "    if False:\n        return stay", "stand_down"),
    ("    if thinking_off:\n        return stay", "    if False:\n        return stay", "stand_down"),
    ("    if client_per_message:\n        return stay", "    if False:\n        return stay", "stand_down"),
    ("    if not session:\n        return stay", "    if False:\n        return stay", "stand_down"),
    ("if task_class not in ELIGIBLE_CLASSES:", "if False:", "critical_and_unclassified"),
    ("    applied: bool = False                # always False", "    applied: bool = True                 # always False",
     "previously_successful"),
    ("action=action, applied=False,", "action=action, applied=True,", "shadow_records"),
    ("est_tokens_avoided=None, est_basis=None, observed=None,", "est_tokens_avoided=1, est_basis=None, observed=None,",
     "claims_no_saving"),
    ('if mode == "off" or family != "anthropic"', 'if family != "anthropic"', "off_is_the_default"),
    ('if names & {"all", "1", "true", "yes", LAYER}:', 'if names & {"all", "1", "true", "yes"}:', "resolve_mode"),
    ("while len(self._d) > self.maxlen:", "while len(self._d) > self.maxlen + 10:", "bounded"),
    ('if e is not None and now - e["t"] > self.ttl_s:', 'if e is not None and now - e["t"] > self.ttl_s * 1000:',
     "bounded"),
    ('signal = "raised" if RANK[level] > RANK[e["last"]] else "lowered"',
     'signal = "raised" if RANK[level] < RANK[e["last"]] else "lowered"', "raised"),
    ("effective = requested or DEFAULT_LEVEL[m]", 'effective = requested or "high"', "previously_successful"),
    ("below = LADDER[:RANK[effective]]", "below = LADDER[:RANK[effective] + 1]", "only_levels_below"),
    ('bump("field:absent" if asked is None else "field:present")', 'bump("field:present" if asked is None else "field:absent")',
     "counted"),
    ("    if requested is not None and requested not in RANK:\n        return stay", "    if False:\n        return stay",
     "unknown_level"),
    ("return None if v is None else str(v).strip().lower()", "return None if v is None else str(v).strip()",
     "top_level_output_config"),
    ('m = re.sub(r"\\[[^\\]]*\\]$", "", str(model or "").strip().lower())', 'm = str(model or "").strip().lower()',
     "canonical_model"),
    ('THINKING_PINNED = ("disabled", "between_tools")', 'THINKING_PINNED = ("disabled",)', "pinned_thinking"),
    ('m.get("role") == "system" and "output_config" in m', 'm.get("role") == "system"', "pinned_thinking"),
]

SCRIPT_MUTANTS = [
    ('row[2] += c.out * r["out"] / 1e6', 'row[2] += c.out * r["in"] / 1e6', "known_answer"),
    ("row[3] += msc.bill(ent, c.inn, c.cr, c.w5, c.w1, c.out)", "row[3] += msc.bill(ent, c.inn, c.cr, c.w5, c.w1, 0)",
     "known_answer"),
    ("row[1] += c.out", "row[1] += 0", "known_answer"),
    ("            if ent is None:\n                continue", "            if False:\n                continue", "unpriced"),
    ('"usd": round(q * total[2], 2)', '"usd": round(q * total[3], 2)', "hypothetical_bound"),
    ('"output_share": round(v[2] / v[3], 4) if v[3] else None}', '"output_share": round(v[2] / v[3], 4)}',
     "empty_population"),
]
ALL = [(LIB,) + m for m in MUTANTS] + [(SCRIPT,) + m for m in SCRIPT_MUTANTS]


def pytest_run(tree):
    env = dict(os.environ, CHEAPER_FEATURES_FILE="/nonexistent/features.json", PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rf", "--tb=no"] + TESTS,
                       cwd=tree, env=env, capture_output=True, text=True)
    failed = [ln.split()[1] for ln in p.stdout.splitlines() if ln.startswith("FAILED")]
    tail = [ln for ln in p.stdout.splitlines() if " passed" in ln or " failed" in ln or " error" in ln]
    return p.returncode, failed, (tail[-1] if tail else p.stdout[-200:])


def build_tree():
    tree = tempfile.mkdtemp(prefix="effort-downgrade-mut-")
    app = os.path.join(GW, "app")
    shutil.copytree(os.path.join(ROOT, app), os.path.join(tree, app), ignore=shutil.ignore_patterns("__pycache__"))
    os.makedirs(os.path.join(tree, GW, "tests"))
    for rel in TESTS + [os.path.join(GW, "tests", "conftest.py")]:
        shutil.copy(os.path.join(ROOT, rel), os.path.join(tree, rel))
    os.makedirs(os.path.join(tree, "scripts"))
    for n in ("effort_downgrade_ceiling.py", "model_switch_ceiling.py", "traffic_analysis.py"):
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
    for rel, old, new, word in ALL:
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
    print("mutants: killed %d of %d, survived %d" % (killed, len(ALL), survived))
    shutil.rmtree(tree, ignore_errors=True)
    return 0 if survived == 0 and rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
