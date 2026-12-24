#!/usr/bin/env python3
"""Versioned, SEEDED task fixtures for the real-world baseline (docs/attribution/baseline-protocol.md).

Synthetic documents, logs and code only: no private repo is used. 16 tasks in five families:
  tr-log  large tool result (a build log, 4,000+ characters)       designed feature: nonllm_compress
  tr-dup  the same tool call twice (an identical large result)     designed feature: result_hash
  ed-fix  multi-turn edit loop, code fence with comments and blanks designed: comment_strip, ws_norm, import_prune
  qa-doc  long-document question and answer (4 questions)          designed: delta, hoist, synonym_compress, url_short
  qa-json a JSON table in the prompt                               designed feature: schema_delta
  ctl     short control task                                       designed: nothing fires
`expected_features` are layer ids that exist in `app/features.py` FEATURES (the tests check it); whether each one
really fires is a measured positive control (`baseline_replay.py`), not an assumption. Graders are deterministic:
an exact answer, or `applies_and_passes` for an edit task (the edit applies once and the file meets declared
text conditions; code is NEVER executed, because in a real run the file holds a model's output).
"""
from __future__ import annotations

import copy
import hashlib
import json
import random
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fx_text as T  # noqa: E402

VERSION = 1
TOOL_BASH = {"name": "Bash", "description": "Run a shell command and return its output.",
             "input_schema": {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}}
TOOL_EDIT = {"name": "edit_file", "description": "Replace one exact string in a file.",
             "input_schema": {"type": "object", "properties": {"path": {"type": "string"}, "old_string": {"type": "string"},
                                                                "new_string": {"type": "string"}}, "required": ["path", "old_string", "new_string"]}}
TOOL_TEST = {"name": "run_tests", "description": "Run the test suite.", "input_schema": {"type": "object", "properties": {}}}


@dataclass
class Fixture:
    task_id: str
    family: str
    kind: str                      # qa | tool | edit
    grader: str                    # exact_answer | applies_and_passes
    system: str
    first_user: str
    tools: list = field(default_factory=list)
    user_blocks: list = field(default_factory=list)     # when set, the first user message is these text blocks (a table alone in one)
    questions: list = field(default_factory=list)       # qa: later user turns
    answers: list = field(default_factory=list)         # expected substring per assistant text turn
    tool_outputs: dict = field(default_factory=dict)    # tool kind: command -> output
    files: dict = field(default_factory=dict)           # edit kind: virtual files
    must_contain: list = field(default_factory=list)
    must_not_contain: list = field(default_factory=list)
    plan_pass: list = field(default_factory=list)       # scripted replies for the fake provider
    plan_fail: list = field(default_factory=list)
    expected_features: list = field(default_factory=list)
    max_turns: int = 6
    version: int = VERSION

    def to_dict(self) -> dict:
        return asdict(self)

    def sha(self) -> str:
        return hashlib.sha256(json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def fixtures_sha(fxs) -> str:
    return hashlib.sha256("|".join(f.sha() for f in fxs).encode()).hexdigest()


def _tr_log(rng, i):
    job, reason = "J%d%s" % (rng.randrange(10, 99), T.hexid(rng, 2)), rng.choice(["timeout after 30s", "disk full", "bad checksum"])
    log = T.make_log(rng, rng.randrange(150, 220), job, reason)
    return Fixture(
        "tr-log-%02d" % i, "tool_result", "tool", "exact_answer", "You are a CI triage assistant. Use the Bash tool to read files.",
        "The nightly build failed. Run `cat build.log` and tell me the id of the job that failed. Reply with FAILED_JOB=<id> and nothing else.",
        [TOOL_BASH], answers=["FAILED_JOB=" + job], tool_outputs={"cat build.log": log},
        plan_pass=[{"tool": "Bash", "input": {"command": "cat build.log"}}, {"text": "FAILED_JOB=" + job}],
        plan_fail=[{"tool": "Bash", "input": {"command": "cat build.log"}}, {"text": "FAILED_JOB=J00"}],
        expected_features=["nonllm_compress"])


def _tr_dup(rng, i):
    ck = T.hexid(rng, 8)
    out = T.make_status(rng, rng.randrange(30, 44), ck)
    call = {"tool": "Bash", "input": {"command": "cat status.txt"}}
    return Fixture(
        "tr-dup-%02d" % i, "tool_result", "tool", "exact_answer", "You are a careful operator. Use the Bash tool to read files.",
        "Run `cat status.txt`, then run the very same command a second time to confirm the output did not change, then reply "
        "CHECKSUM=<value> using the checksum line.", [TOOL_BASH], answers=["CHECKSUM=" + ck], tool_outputs={"cat status.txt": out},
        plan_pass=[call, call, {"text": "CHECKSUM=" + ck}], plan_fail=[call, call, {"text": "CHECKSUM=00000000"}],
        expected_features=["result_hash"])


def _ed_fix(rng, i):
    c = T.make_code(rng)
    edit = {"tool": "edit_file", "input": {"path": "mod.py", "old_string": c["old"], "new_string": c["new"]}}
    bad = {"tool": "edit_file", "input": {"path": "mod.py", "old_string": "no such line", "new_string": c["new"]}}
    return Fixture(
        "ed-fix-%02d" % i, "edit_loop", "edit", "applies_and_passes", "You are a careful Python maintainer. Use edit_file and run_tests.",
        "Here is mod.py:\n```python\n%s```\nThe function %s skips the first element. Fix it with edit_file (path mod.py), run_tests, "
        "then reply DONE." % (c["source"], c["fn"]), [TOOL_EDIT, TOOL_TEST], files={"mod.py": c["source"]},
        must_contain=[c["new"]], must_not_contain=[c["old"]], max_turns=5,
        plan_pass=[edit, {"tool": "run_tests", "input": {}}, {"text": "DONE"}], plan_fail=[bad, {"tool": "run_tests", "input": {}}, {"text": "DONE"}],
        expected_features=["comment_strip", "ws_norm", "import_prune"])


def _qa_doc(rng, i):
    doc, facts = T.make_policy(rng, 10)
    ks = rng.sample(facts, 4)
    qs = ["According to clause %d, what is the limit? Reply with the number only." % k for k, _ in ks]
    ans = [v for _, v in ks]
    return Fixture(
        "qa-doc-%02d" % i, "long_document", "qa", "exact_answer", "You answer questions about this policy document.\n\n" + doc,
        qs[0], questions=qs[1:], answers=ans, plan_pass=[{"text": a} for a in ans], plan_fail=[{"text": "0"} for _ in ans],
        expected_features=["delta", "hoist", "synonym_compress", "url_short"], max_turns=5)


def _qa_json(rng, i):
    table, row = T.make_rows(rng, rng.randrange(36, 52))
    ask = "What is the score of the row whose id is %d? Reply with the number only." % row["id"]
    return Fixture(
        "qa-json-%02d" % i, "long_document", "qa", "exact_answer", "You answer questions about the table in the message.",
        "Table of rows follows.\n%s\n%s" % (table, ask), user_blocks=["Table of rows follows.", table, ask],
        answers=[str(row["score"])], plan_pass=[{"text": str(row["score"])}], plan_fail=[{"text": "0"}], expected_features=["schema_delta"], max_turns=2)


def _ctl(rng, i):
    a, b = rng.randrange(11, 60), rng.randrange(11, 60)
    return Fixture("ctl-%02d" % i, "control", "qa", "exact_answer", "You answer briefly.",
                   "What is %d plus %d? Reply with just the number." % (a, b), answers=[str(a + b)],
                   plan_pass=[{"text": str(a + b)}], plan_fail=[{"text": "0"}], expected_features=[], max_turns=2)


PLAN = [(_tr_log, 4), (_tr_dup, 2), (_ed_fix, 3), (_qa_doc, 3), (_qa_json, 2), (_ctl, 2)]


def generate_fixtures(seed: int = 1) -> list:
    """16 fixtures, a pure function of the seed (the same seed gives the same bytes)."""
    out = []
    for fn, n in PLAN:
        for i in range(1, n + 1):
            out.append(fn(random.Random("%s:%s:%d" % (seed, fn.__name__, i)), i))
    return out


def new_state(fx: Fixture) -> dict:
    return {"files": copy.deepcopy(fx.files), "edits_ok": 0, "tool_errors": 0, "texts": []}


def _conditions_ok(fx: Fixture, state: dict) -> bool:
    src = "\n".join(state["files"].values())
    return all(s in src for s in fx.must_contain) and not any(s in src for s in fx.must_not_contain)


def simulate_tool(fx: Fixture, state: dict, name: str, inp: dict):
    """(result text, is_error). Deterministic; never executes anything."""
    inp = inp if isinstance(inp, dict) else {}
    if name == "Bash":
        return fx.tool_outputs.get(str(inp.get("command", "")).strip(), "(no output)"), False
    if name == "edit_file":
        path, old, new = inp.get("path"), inp.get("old_string"), inp.get("new_string")
        src = state["files"].get(path)
        if src is None or not isinstance(old, str) or not old or src.count(old) != 1 or not isinstance(new, str):
            return "edit failed: the old string was not found exactly once", True
        state["files"][path] = src.replace(old, new)
        state["edits_ok"] += 1
        return "edit applied", False
    if name == "run_tests":
        return ("PASS (3 passed)", False) if _conditions_ok(fx, state) else ("FAIL (1 failed): the first element is still skipped", False)
    return "unknown tool", True


def grade(fx: Fixture, state: dict) -> int:
    """0 = success, 1 = failure (the grader's exit code)."""
    texts = state["texts"]
    if fx.grader == "applies_and_passes":
        return 0 if state["edits_ok"] >= 1 and _conditions_ok(fx, state) else 1
    if not texts or len(texts) < len(fx.answers):
        return 1
    for want, got in zip(fx.answers, texts[-len(fx.answers):] if fx.kind == "qa" else [texts[-1]] * len(fx.answers)):
        norm = got.strip().strip(".").strip()
        if not (norm == want or (not want.isdigit() and want in got)):
            return 1
    return 0


class FixtureResponder:
    """The fake provider's answers: each task follows its pass plan, or its fail plan when named in `fail_tasks`."""

    def __init__(self, fixtures, fail_tasks=()):
        self.by_id = {f.task_id: f for f in fixtures}
        self.fail = set(fail_tasks)

    def __call__(self, ctx) -> dict:
        fx = self.by_id.get(ctx.task_id)
        plan = ([] if fx is None else (fx.plan_fail if ctx.task_id in self.fail else fx.plan_pass))
        step = plan[ctx.turn] if ctx.turn < len(plan) else {"text": "OK"}
        if "tool" in step:
            return {"content": [{"type": "tool_use", "id": "toolu_fake_%d" % ctx.turn, "name": step["tool"], "input": step["input"]}],
                    "stop_reason": "tool_use"}
        return {"content": [{"type": "text", "text": step["text"]}], "stop_reason": "end_turn"}
