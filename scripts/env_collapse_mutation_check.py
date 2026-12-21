#!/usr/bin/env python3
"""Mutation check for app/env_collapse.py and scripts/env_collapse_ceiling.py. Each mutant breaks ONE line an assertion
reads, in a temporary copy, and the NAMED test must go red; a control run of the unmutated copy must be green first.
Run under heavy-run (it starts pytest once per mutant): python3 scripts/env_collapse_mutation_check.py
Exit 1 when a mutant survives, when its old text is not found exactly once, or when the control is red."""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB, CEIL, JS = "cli/assets/gateway/app/env_collapse.py", "scripts/env_collapse_ceiling.py", "scripts/env_collapse_js_scan.js"
T1, T2 = "cli/assets/gateway/tests/test_env_collapse.py", "cli/assets/gateway/tests/test_env_collapse_ceiling.py"
MUTANTS = [
    # (name, file, old text (once), new text, test that must go red)
    ("threshold of three becomes two", LIB, "MIN_USES = 3 ", "MIN_USES = 2 ", "test_the_spec_threshold_of_three"),
    ("a store counts as a lookup", LIB, "isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Load)",
     "isinstance(node, ast.Subscript)", "test_lookup_forms_and_their_keys"),
    ("writers are not recognised", LIB, '_WRITERS = {"putenv", "unsetenv", "setenv", "delenv"}', "_WRITERS = set()",
     "test_anything_that_could_write"),
    ("byte columns used as characters", LIB, 'len(line.encode("utf-8")[:col_bytes].decode("utf-8", "ignore"))',
     "col_bytes", "test_ast_columns_are_utf8_bytes"),
    ("a short-circuited operand counts as unconditional", LIB, "(isinstance(p, ast.BoolOp) and n is not p.values[0])",
     "(isinstance(p, ast.BoolOp) and False)", "test_a_first_use_that_may_not_run"),
    ("a name bound twice is trusted", LIB, "_bindings(fn).get(st.targets[0].id) == 1", "_bindings(fn).get(st.targets[0].id) >= 1",
     "test_a_name_bound_twice_is_not_trusted"),
    ("an inner scope is ignored", LIB, "if any(u.scope is not None for u in us):", "if False:", "test_each_refusal_is_named"),
    ("an f-string use is edited", LIB, "if any(u.in_fstring for u in us):", "if False:", "test_each_refusal_is_named"),
    ("indent is hard-coded", LIB, 'indent = line.encode("utf-8")[:st.col_offset].decode("utf-8", "ignore")',
     'indent = "    "', "test_the_new_line_keeps_the_files_own_indent"),
    ("line ending is hard-coded", LIB, 'nl = "\\r\\n" if line.endswith("\\r\\n") else "\\r" if line.endswith("\\r") else "\\n"',
     'nl = "\\n"', "test_the_new_line_keeps_the_files_own_indent"),
    ("the result is not re-checked", LIB, "if after.parse_failed or after.lookups != m.lookups - sum(len(g.uses) - 1 for g in ok):",
     "if False:", "test_a_collapse_that_does_not_parse"),
    ("numbered text is not skipped", LIB, "if numbered(code):", "if False:", "test_line_numbered_file_reads_are_skipped"),
    ("the per-layer header is ignored", LIB, '{"all", "1", "true", "yes", NAME}', '{"all", "1", "true", "yes"}',
     "test_off_by_default_and_every_kill_switch"),
    ("the disable-all variable is ignored", LIB, 'if str(e.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in lk._TRUTHY:',
     "if False:", "test_off_by_default_and_every_kill_switch"),
    ("the layer defaults on", LIB, 'e.get(lk.ENV_PREFIX + NAME.upper(), "off")', 'e.get(lk.ENV_PREFIX + NAME.upper(), "shadow")',
     "test_off_by_default_and_every_kill_switch"),
    ("call shapes are merged by key", LIB, "(u.form, u.key, ast.dump(u.node))", "(u.key,)", "test_different_call_shapes"),
    ("a non-literal default is accepted", LIB, "and not _const(first.node.args[1]):", "and False:", "test_each_refusal_is_named"),
    ("saved characters have the wrong sign", LIB, "m.saved_chars = -sum(", "m.saved_chars = sum(", "test_ok_new_line_inserts_one_line"),
    ("added lines are miscounted", LIB, "sum(1 for a, b, _t in edits if a == b)", "sum(1 for a, b, _t in edits if a != b)",
     "test_ok_new_line_inserts_one_line"),
    ("new-line cost drops the newline", CEIL, "chars_line = indent + len(name) + 3 + len(lookup) + 1",
     "chars_line = indent + len(name) + 3 + len(lookup)", "test_break_even_known_answers"),
    ("break-even starts too high", CEIL, "for k in range(2, 99) if k * per > cost", "for k in range(3, 99) if k * per > cost",
     "test_break_even_known_answers"),
    ("an empty corpus is quiet", CEIL, "        if required:\n", "        if False:\n", "test_blobs_reads_every_distinct_blob"),
    ("a failed git call is ignored", CEIL, "if p.returncode:", "if False:", "test_a_failed_git_call_is_loud"),
    ("duplicate texts are counted twice", CEIL, '        if h in seen:\n            r["dupes"] += 1\n            continue\n',
     '        if False:\n            r["dupes"] += 1\n            continue\n', "test_scan_counts_distinct_texts"),
    ("removed diff lines are read", CEIL, 'if not ln.startswith("-"))', "if True)", "test_hunks_count_identical_lookups"),
    ("one scope counts as cross-scope", CEIL, "len(c) >= 2:", "len(c) >= 1:", "test_scan_counts_distinct_texts"),
    ("the bracket spelling is not read", CEIL, "|process\\.env\\[\\s*['\\\"]([^'\\\"]+)['\\\"]\\s*\\]\")", "\")",
     "test_javascript_regex_count"),
    ("a process.env write counts as a read", JS, "(parent.type === 'AssignmentExpression' && parent.left === node) ||",
     "false ||", "test_javascript_by_acorn_separates_reads_from_writes"),
]


def build(tmp):
    shutil.copytree(os.path.join(ROOT, "cli/assets/gateway/app"), os.path.join(tmp, "cli/assets/gateway/app"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    for rel in (T1, T2, "cli/assets/gateway/tests/conftest.py", CEIL, JS):
        os.makedirs(os.path.join(tmp, os.path.dirname(rel)), exist_ok=True)
        shutil.copy(os.path.join(ROOT, rel), os.path.join(tmp, rel))
    subprocess.run(["git", "init", "-q"], cwd=tmp, check=True)


def pytest(tmp):
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", os.path.join(tmp, T1),
                           os.path.join(tmp, T2)], capture_output=True, text=True, cwd=tmp)


def run(tmp, rel, old, new, expect):
    path = os.path.join(tmp, rel)
    text = open(path, encoding="utf-8").read()
    if old:
        if text.count(old) != 1:
            return f"old text found {text.count(old)} times"
        open(path, "w", encoding="utf-8").write(text.replace(old, new))
    try:
        p = pytest(tmp)
    finally:
        open(path, "w", encoding="utf-8").write(text)
    if not old:
        return "green" if p.returncode == 0 else "control red:\n" + p.stdout[-800:]
    failed = [ln for ln in p.stdout.splitlines() if ln.startswith("FAILED") and f"::{expect}" in ln]
    return "killed" if p.returncode and failed else "SURVIVED"


def main():
    bad = []
    with tempfile.TemporaryDirectory() as tmp:
        build(tmp)
        control = run(tmp, LIB, "", "", "")
        print(f"control: {control}")
        bad += [] if control == "green" else ["control"]
        for name, rel, old, new, expect in MUTANTS:
            r = run(tmp, rel, old, new, expect)
            print(f"{r:9} {name}  -> {expect}")
            bad += [] if r == "killed" else [name]
    print(f"{len(MUTANTS) - len([b for b in bad if b != 'control'])} of {len(MUTANTS)} mutants killed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
