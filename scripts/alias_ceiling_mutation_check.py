"""Mutation check for scripts/alias_ceiling.py: break one line at a time, run the named test file, and
require at least one test to go red. Usage: python3 scripts/alias_ceiling_mutation_check.py <worktree>. Prints counts
and test names only. It copies the tests and the script to a temp tree, so the worktree is never modified."""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = sys.argv[1]
SCRIPT = os.path.join(ROOT, "scripts", "alias_ceiling.py")
TESTS = os.path.join(ROOT, "cli", "assets", "gateway", "tests")
APP = os.path.join(ROOT, "cli", "assets", "gateway", "app")

MUTANTS = [
    ("q_module_newline_dropped", 'return "", f"import {c[\'real\']} as {alias}\\n"',
     'return "", f"import {c[\'real\']} as {alias}"'),
    ("accept_negative_gain", "if gain > 1e-9 and (best is None or gain > best[0]):",
     "if best is None or gain > best[0]:"),
    ("shadow_check_off", '"shadowed" if b in shadow', '"shadowed" if False'),
    ("string_ref_check_off", 'else "string_ref" if b in refs else None)', "else None)"),
    ("guarded_check_off", '"guarded" if any(e[2] for e in entries)', '"guarded" if False'),
    ("init_file_check_off", '"init_file" if is_init', '"init_file" if False'),
    ("window_boundary", "if node.end_lineno is None or node.end_lineno > n:",
     "if node.end_lineno is None or node.end_lineno >= n:"),
    ("expand_sign_flipped", 'd["added_characters"] = uses * (len(target) - len(alias))',
     'd["added_characters"] = uses * (len(alias) - len(target))'),
    ("pieces_divisor", "math.ceil(len(t) / 5)", "math.ceil(len(t) / 6)"),
    ("touched_drops_import_lines", '            touched.update(c["imp_lines"])', "            pass"),
    ("q_any_in_sound", 'SOUND = frozenset({"R_plain", "R_from", "R_realias", "Q_module"})',
     'SOUND = frozenset({"R_plain", "R_from", "R_realias", "Q_module", "Q_any"})'),
    ("p_edit_formula", "return 1.0 - (1.0 - frac) ** k", "return frac * k"),
    ("history_ignored", "    if not history:\n", "    if True:\n"),
    ("unguarded_collisions_all", "sum(1 for e in coll if not any(x[2] for x in e))",
     "sum(1 for e in coll if not all(x[2] for x in e))"),
    ("expand_chars_formula", 'len(mine) * (len(b) - len(exp)) + len(" as ") + len(b)',
     "len(mine) * (len(b) - len(exp))"),
    ("realias_bonus_dropped", 'return c["written"], alias', 'return "", alias'),
    ("q_any_never_detected", 'cls = "Q_module" if real and stdlib_module(real) else "Q_any"',
     'cls = "Q_module"'),
    ("prefix_starts_at_one", "for d in range(2, len(parts or ())):", "for d in range(1, len(parts or ())):"),
    ("ref_string_cap", "{0,79}", "{0,199}"),
]


def tree(tmp, script_text):
    for sub, files in (("cli/assets/gateway/tests", [(TESTS, "conftest.py"), (TESTS, "test_alias_ceiling.py")]),
                       ("cli/assets/gateway/app", [(APP, "layer_kit.py")])):
        os.makedirs(os.path.join(tmp, sub), exist_ok=True)
        for d, f in files:
            shutil.copy(os.path.join(d, f), os.path.join(tmp, sub, f))
    os.makedirs(os.path.join(tmp, "scripts"), exist_ok=True)
    with open(os.path.join(tmp, "scripts", "alias_ceiling.py"), "w", encoding="utf-8") as fh:
        fh.write(script_text)


def run(tmp):
    t = os.path.join(tmp, "cli", "assets", "gateway", "tests", "test_alias_ceiling.py")
    r = subprocess.run([sys.executable, "-m", "pytest", t, "-q", "-p", "no:cacheprovider", "-rf", "--no-header"],
                       capture_output=True, text=True, cwd=tmp)
    failed = sorted({ln.split("::", 1)[1].split(" ")[0] for ln in r.stdout.splitlines() if ln.startswith("FAILED ")})
    summary = [ln for ln in r.stdout.splitlines() if " passed" in ln or " failed" in ln or " error" in ln][-1:]
    return failed, (summary[0] if summary else r.stdout[-300:])


orig = open(SCRIPT, encoding="utf-8").read()
survived = 0
with tempfile.TemporaryDirectory(prefix="alias-mut-") as tmp:
    tree(tmp, orig)
    failed, summary = run(tmp)
    print("BASELINE:", summary)
    if failed or "passed" not in summary:
        print("baseline is not clean, stopping:", failed)
        sys.exit(2)
    for name, old, new in MUTANTS:
        n = orig.count(old)
        if n != 1:
            print(f"BAD MUTANT {name}: the anchor matches {n} times, not 1")
            survived += 1
            continue
        tree(tmp, orig.replace(old, new))
        failed, summary = run(tmp)
        if failed:
            print(f"KILLED   {name:30s} -> {', '.join(failed)}")
        else:
            print(f"SURVIVED {name:30s} ({summary})")
            survived += 1
print(f"mutants {len(MUTANTS)}, survived or bad {survived}")
sys.exit(1 if survived else 0)
