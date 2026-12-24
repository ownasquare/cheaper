"""Mutation check for var_elision: each mutant breaks one protection on purpose, and at least one case must go red.

A mutant that survives means a protection no test pins. The control (the unmutated source) must pass every case, and an
identity mutant must too, or "killed" would only mean "the harness cannot load a copy".
"""

import pathlib
import sys
import types

import pytest

import layer_kit as lk
import var_elision_cases as vc

SRC = (pathlib.Path(__file__).resolve().parent.parent / "app" / "var_elision.py").read_text(encoding="utf-8")

MUTANTS = [
    ("ignore_watermark", "if i < watermark or ref is None or ref.text != text:",
     "if ref is None or ref.text != text:"),
    ("no_reference_cap", "or ref.since >= MAX_ELISIONS_PER_REF:", "or False:"),
    ("no_reference_gap", "if i - ref.msg > MAX_REF_GAP or", "if False or"),
    ("elided_copy_becomes_reference", "                ref.since += 1",
     "                ref.since += 1\n                refs[fp] = _Ref(i, tid, text)"),
    ("volatile_text_ignored", "if VOLATILE_TOKEN in text or (vtools and", "if (vtools and"),
    ("unknown_tool_fails_open", "call is None or call[0].lower() in vtools", "call is not None and call[0].lower() in vtools"),
    ("errors_and_cache_control_elided", 'if blk.get("is_error") or "cache_control" in blk:', "if False:"),
    ("every_kind_elided", "if kind in kinds:", "if True:"),
    ("no_size_gate", "if omitted < MIN_BLOCK_TOKENS:", "if False:"),
    ("shadow_rewrites_the_body", 'apply_plan(body, plan) if (mode == "on" and plan.apply) else body',
     "apply_plan(body, plan) if plan.apply else body"),
    ("thinking_gate_removed", "elif (lk.has_thinking(body) or cp.has_thinking_blocks(body)) and not (", "elif False and not ("),
    ("thinking_never_sticky", "not (ext and sess is not None and sess.applied)", "not False"),
    ("context_management_ignored", 'if body.get("context_management"):', "if False:"),
    ("replay_counted_as_new", "i >= prev_n, call_key(call)))", "True, call_key(call)))"),
    ("marker_not_deterministic", 'f"{MARKER_STEM}{ref_id} above (', 'f"{MARKER_STEM}{ref_id}{time.time()} above ('),
    ("sessions_share_a_watermark", 'return f"{session}|{_hash(_dumps(msgs[0]), 6).hex()}"', "return session"),
    ("re_ask_inverted", 'b.get("input"))) in pending', 'b.get("input"))) not in pending'),
    ("input_mutated_in_place", 'blocks = list(m["content"])', 'blocks = m["content"]'),
    ("shorter_history_is_an_extension", "n >= snap[1] and _tail(msgs[snap[1] - 1]) == snap[2]", "_tail(msgs[snap[1] - 1]) == snap[2]"),
    ("watermark_moves_every_call", "return snap[0], snap[1], True, s", "return n - 1, snap[1], True, s"),
    ("deadline_never_checked", "if deadline_at is not None and sc.candidates % 32 == 0 and time.perf_counter() > deadline_at:", "if False:"),
    ("faults_reach_the_request", "except Exception as exc:                  # a layer fault must never reach the request",
     "except ZeroDivisionError as exc:                  # a layer fault must never reach the request"),
    ("no_session_gate_removed", 'if not session:\n        return Plan(False, "no_session")', "if False:\n        pass"),
]


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    if "var_elision" not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + ("var_elision",))


def load(src, name):
    mod = types.ModuleType(name)
    mod.__file__ = name
    sys.modules[name] = mod                      # dataclasses resolves string annotations through sys.modules
    try:
        exec(compile(src, name, "exec"), mod.__dict__)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return mod


def failing(mod):
    red = []
    for case in vc.CASES:
        try:
            case(mod)
        except Exception:                        # an assertion or a crash: either way the behaviour changed
            red.append(case.__name__)
    return red


def test_the_unmutated_source_passes_every_case():
    assert len(vc.CASES) >= 25
    assert failing(load(SRC, "var_elision_control")) == []


def test_an_identity_mutant_survives_so_a_kill_means_something():
    old = MUTANTS[0][1]
    assert failing(load(SRC.replace(old, old, 1), "var_elision_identity")) == []


@pytest.mark.parametrize("name,old,new", MUTANTS, ids=[m[0] for m in MUTANTS])
def test_mutant_is_killed(name, old, new):
    assert SRC.count(old) == 1, f"anchor for {name} must occur exactly once, found {SRC.count(old)}"
    red = failing(load(SRC.replace(old, new, 1), "var_elision_mut_" + name))
    assert red, f"mutant {name} survived: no case went red"
