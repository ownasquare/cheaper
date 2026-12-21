#!/usr/bin/env python3
"""Mutation check for scripts/entity_coref_ceiling.py. Each mutant breaks ONE line an assertion reads, on a
copy, and the named test must go red; a control run of the unmutated copy must be green first.
Run under heavy-run (it starts pytest once per mutant): python3 scripts/entity_coref_mutation_check.py
Exit 1 when a mutant survives, when its old text is not found exactly once, or when the control is red."""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = "scripts/entity_coref_ceiling.py"
TEST = "cli/assets/gateway/tests/test_entity_coref_ceiling.py"
POLICY, LEGEND = "test_policies_known_answers_without_a_legend", "test_the_legend_is_paid_once"
MUTANTS = [
    ("first tag moves one mention late", "if k >= m:", "if k > m:", POLICY),
    ("legend paid with no tag", 'out[f"m{m}"] -= legend if tagged[m] else 0.0', 'out[f"m{m}"] -= legend', LEGEND),
    ("lookahead policy keeps a losing unit", 'out["ideal"] = max(out["ideal"] - legend, 0.0)',
     'out["ideal"] = out["ideal"] - legend', LEGEND),
    ("lookahead policy keeps a losing path", 'out["ideal"] += max((k - 1) * w - d, 0)',
     'out["ideal"] += (k - 1) * w - d', POLICY),
    ("a failed git call is ignored", "if p.returncode:", "if False:", "test_a_failed_git_call_is_loud"),
    ("a URL counts as a path", r"(?<![\w./:~-])", r"(?<![\w.:~-])", "test_the_path_pattern_keeps"),
    ("directory variant aliases the whole path", 'p.rsplit("/", 1)[0] for p in found', "p for p in found",
     "test_the_directory_variant"),
    ("non-markdown blobs are read", 'path.endswith(".md")', "path.endswith('')", "test_docs_reads_every_markdown_blob"),
    ("read ratio wrong", "READ_RATIO = 0.1", "READ_RATIO = 0.5", "test_break_even_for_a_ten_token_path"),
    ("break-even threshold wrong", "(k - 1) * (c - a) > a + 2)}", "(k - 1) * (c - a) > a + 9)}",
     "test_break_even_for_a_ten_token_path"),
    ("sha not printed", 'print(f"sha {sha} ', 'print(f"ref {sha} ', "test_the_command_line_pins_the_sha"),
]


def run(old, new, expect):
    with tempfile.TemporaryDirectory() as tmp:
        for rel in (SRC, TEST):
            os.makedirs(os.path.join(tmp, os.path.dirname(rel)), exist_ok=True)
            shutil.copy(os.path.join(ROOT, rel), os.path.join(tmp, rel))
        if old:
            path = os.path.join(tmp, SRC)
            text = open(path, encoding="utf-8").read()
            if text.count(old) != 1:
                return f"old text found {text.count(old)} times"
            open(path, "w", encoding="utf-8").write(text.replace(old, new))
        p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", os.path.join(tmp, TEST)],
                           capture_output=True, text=True, cwd=tmp)
        if not old:
            return "green" if p.returncode == 0 else "control red:\n" + p.stdout[-600:]
        failed = [ln for ln in p.stdout.splitlines() if ln.startswith("FAILED") and f"::{expect}" in ln]
        return "killed" if p.returncode and failed else "SURVIVED"


def main():
    bad = []
    control = run("", "", "")
    print(f"control: {control}")
    bad += [] if control == "green" else ["control"]
    for name, old, new, expect in MUTANTS:
        r = run(old, new, expect)
        print(f"{r:9} {name}  -> {expect}")
        bad += [] if r == "killed" else [name]
    print(f"{len(MUTANTS) - len([b for b in bad if b != 'control'])} of {len(MUTANTS)} mutants killed")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
