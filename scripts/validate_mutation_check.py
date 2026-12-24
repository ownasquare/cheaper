#!/usr/bin/env python3
"""Mutation check for cheap_validate (layer 3): break one line at a time, require a red test.

For each mutant it copies the gateway app and the cheap_validate tests into a temporary tree,
asserts the anchor text occurs EXACTLY ONCE, writes the change, asserts the new text is present
and the old text is gone (a script that prints "done" is an acknowledgement, not an effect),
runs pytest on the validate tests and requires at least one failure. A pristine control run must
pass first. Exit 0 only when the control passes and every mutant is killed.

    python3 scripts/validate_mutation_check.py [--only NAME] [--keep]

The repository is never modified. Run it through heavy-run --local (it starts pytest ~25 times).
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
GW = os.path.join(ROOT, "cli", "assets", "gateway")
TESTS = ["tests/test_cheap_validate.py", "tests/test_cheap_validate_judge.py", "tests/test_cheap_validate_run.py",
         "tests/test_cheap_validate_cost.py", "tests/test_cheap_validate_metrics.py"]
SUPPORT = ["tests/conftest.py", "tests/validate_fixtures.py"]
TARGET = "app/cheap_validate.py"

# (name, anchor that must occur exactly once, replacement)
MUTANTS = [
    ("one signal is enough", "if s_ok and j_ok:", "if s_ok or j_ok:"),
    ("tools offered no longer blocks", 'if sig.tools_offered:\n        return "tools_offered"',
     'if False:\n        return "tools_offered"'),
    ("unknown tools flag no longer blocks", "if sig.tools_offered is None:", "if False:"),
    ("any open block may be cut", "if sig.open_block not in SAFE_OPEN_BLOCKS:", "if False:"),
    ("a seen tool block no longer blocks", "if sig.saw_non_text:", "if False:"),
    ("high stakes no longer blocks", 'if is_high_stakes(task):\n        return "high_stakes_class"',
     'if False:\n        return "high_stakes_class"'),
    ("an unknown class counts as eligible", "return not (isinstance(name, str) and name in ELIGIBLE_CLASSES)",
     "return name in HIGH_STAKES_CLASSES"),
    ("no sentinel counts as a green signal", "if not isinstance(sig, SentinelSignal) or not sig.present:",
     "if not isinstance(sig, SentinelSignal):"),
    ("unknown block state no longer blocks", "if not sig.block_state_known:", "if False:"),
    ("an open code fence no longer blocks", "if partial_text.count(FENCE) % 2:", "if False:"),
    ("too early no longer blocks", "if tokens < cfg.min_tokens:", "if False:"),
    ("a stale sentinel still counts", "if 0 <= after <= cfg.stale_chars:", "if 0 <= after:"),
    ("a verdict before the fire point still counts",
     "elif isinstance(sig.fire_char, int) and latest.at_chars < sig.fire_char:", "elif False:"),
    ("low confidence still counts", "elif not (isinstance(latest.confidence, (int, float)) and latest.confidence >= cfg.min_confidence):",
     "elif False:"),
    ("a tool block start is not recorded", "self.saw_non_text = True\n                    if len(",
     "pass\n                    if len("),
    ("a block stop does not close the block", 'self._open.pop(obj.get("index"), None)', "pass"),
    ("the shadow row books the hypothetical tokens", "return dict(tokens_avoided=0, tokens_spent=spent, model=model, request_id=request_id,",
     'return dict(tokens_avoided=int(outcome.get("tokens_after_est") or 0), tokens_spent=spent, model=model, request_id=request_id,'),
    ("a tool_use after the cut is not premature", "tool_after = any(c >= cut.chars for c in non_text_chars)", "tool_after = False"),
    ("the judge is paid for on a stream that cannot cancel",
     "if _blocking_reason(text, self.task, self.observer.tokens_est(), sig, self.cfg):\n                return False",
     "if False:\n                return False"),
    ("the default judge is enabled", '"""The default. It never gives a verdict, so an unwired layer can never cancel."""\n    enabled = False',
     '"""The default. It never gives a verdict, so an unwired layer can never cancel."""\n    enabled = True'),
    ("a shadow run is asked to cancel", 'return self.mode == "on" and self.cut is not None', "return self.cut is not None"),
    ("the shadow detail carries answer text", "chars_after=len(after), tokens_after_est=tokens_after,",
     "chars_after=len(after), tokens_after_est=tokens_after, tail=after[:80],"),
    ("the retry budget is ignored", "if self.checks_started >= self.cfg.max_checks:", "if False:"),
    ("a real verdict is re-asked", "return _latest_verdict(self.verdicts) is None", "return True"),
    ("the break-even forgets the wait", "return tokens_during_judge + (judge_usd / confirm_rate", "return 0 + (judge_usd / confirm_rate"),
    ("a cut that never reached the client is credited", 'if mode == "on" and outcome.get("status") == "cancelled":',
     'if mode == "on" and outcome.get("status") in ("cancelled", "would_cancel"):'),
    ("a cancel is never recorded as sent", "            self.cancel_sent = True\n", "            pass\n"),
    ("a cut stream is credited with a made-up remainder", '"avoided_est": self.cfg.expected_remaining_tokens or None}',
     '"avoided_est": self.cfg.expected_remaining_tokens or 123}'),
    ("the synthetic ending forgets to stop the block", '{"type": "content_block_stop", "index": int(index)},\n        {"type": "message_delta"',
     '{"type": "message_delta"'),
]


def run_tests(tree: str):
    p = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", "-x", "-rf", *TESTS],
                       cwd=os.path.join(tree, "cli", "assets", "gateway"), capture_output=True, text=True)
    out = p.stdout + p.stderr
    failed = re.findall(r"^FAILED (\S+)", out, re.M)
    tail = [l for l in out.splitlines() if re.search(r"\d+ (passed|failed|error)", l)]
    return p.returncode, failed, (tail[-1].strip() if tail else out.strip().splitlines()[-1:] or ["no output"])


def build_tree() -> str:
    tree = tempfile.mkdtemp(prefix="validate-mutants-")
    gw = os.path.join(tree, "cli", "assets", "gateway")
    shutil.copytree(os.path.join(GW, "app"), os.path.join(gw, "app"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    os.makedirs(os.path.join(gw, "tests"))
    for rel in TESTS + SUPPORT:
        shutil.copy(os.path.join(GW, rel), os.path.join(gw, rel))
    os.makedirs(os.path.join(tree, "scripts"))
    shutil.copy(os.path.join(ROOT, "scripts", "validate_cost_model.py"), os.path.join(tree, "scripts"))
    return tree


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", default=None, help="run only the mutant whose name contains this text")
    ap.add_argument("--keep", action="store_true", help="keep the temporary tree")
    a = ap.parse_args(argv)
    tree = build_tree()
    target = os.path.join(tree, "cli", "assets", "gateway", TARGET)
    pristine = open(target, encoding="utf-8").read()
    rc, _failed, tail = run_tests(tree)
    print("control (pristine): exit %d, %s" % (rc, tail))
    if rc != 0:
        print("the pristine tests do not pass, so no mutant result means anything")
        return 2
    bad = 0
    chosen = [m for m in MUTANTS if not a.only or a.only in m[0]]
    for name, old, new in chosen:
        n = pristine.count(old)
        if n != 1:
            print("ANCHOR  %-52s anchor occurs %d times (needs exactly 1)" % (name, n))
            bad += 1
            continue
        mutated = pristine.replace(old, new)
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(mutated)
        landed = open(target, encoding="utf-8").read()
        if new not in landed or landed.count(old) != 0 and old not in new:
            print("NOLAND  %-52s the change is not in the file" % name)
            bad += 1
            continue
        rc, failed, tail = run_tests(tree)
        if rc == 0:
            print("SURVIVED %-51s %s" % (name, tail))
            bad += 1
        else:
            print("killed  %-52s by %s" % (name, failed[0].split("::")[-1] if failed else "(collection error)"))
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(pristine)
    rc, _failed, tail = run_tests(tree)
    print("control after restore: exit %d, %s" % (rc, tail))
    if not a.keep:
        shutil.rmtree(tree, ignore_errors=True)
    print("%d mutants, %d not killed" % (len(chosen), bad))
    return 0 if bad == 0 and rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
