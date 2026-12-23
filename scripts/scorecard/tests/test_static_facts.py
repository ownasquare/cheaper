"""static_facts (specs/002-feature-evaluation, T048): the facts of every feature from the code alone."""
from __future__ import annotations

import ast
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import static_facts as S  # noqa: E402

# research.md section 3: the ten modules that stand down when a thinking block is present.
TEN = {"block_merge", "branch_prune", "context_pack", "diff_context", "error_template", "external_memory",
       "importance_prune", "incremental_inject", "nonllm_compress", "result_hash"}


@pytest.fixture(scope="module")
def data():
    return S.facts()


def rows(data):
    out = data["features"]
    assert len(out) >= 300, "the registry was really read"
    return out


def test_every_registered_feature_has_one_row_with_kind_family_wired_and_dimension_11(data):
    import features
    got = rows(data)
    assert [r["id"] for r in got] == [f.id for f in features.FEATURES] and len({r["id"] for r in got}) == len(got)
    for r, f in zip(got, features.FEATURES):
        assert r["kind"] in ("saver", "observer") and r["family"] == f.group and r["wired"] == f.wired, r["id"]
        assert r["module"], (r["id"], "no module file found")
        d = r["dimension_11"]
        assert d["state"] == ("fail" if d["missing"] else "pass")
    assert {r["kind"] for r in got} == {"saver", "observer"}


def test_the_unwired_and_the_ones_without_a_facts_row_are_listed_exactly(data):
    import features
    import layer_class
    got = rows(data)
    unwired = {r["id"] for r in got if not r["wired"]}
    assert len(unwired) == 19 and unwired == {f.id for f in features.FEATURES if not f.wired}
    none = {r["id"] for r in got if not r["facts_row"]}
    assert none and none == {f.id for f in features.FEATURES} - set(layer_class.CLASS)


def test_the_ten_of_the_research_stand_down_on_thinking_blocks_and_one_more_is_named(data):
    found = {r["module"] for r in rows(data) if r["thinking_stand_down"]}
    assert TEN <= found, sorted(TEN - found)
    assert found - TEN == {"tool_diet"}, "a new name here is a finding for research.md, not something to tune away"


def test_no_feature_has_a_command_line_switch_today(data):
    assert data["surfaces"]["cli_files"] > 20 and data["surfaces"]["cli_switch"] is False
    assert data["surfaces"]["dashboard_switch"] is True
    assert all("command_line_switch" in r["dimension_11"]["missing"] for r in rows(data))


# ---- the reader, on planted modules ---------------------------------------------------------------

def plant(tmp_path, **modules):
    for name, src in modules.items():
        (tmp_path / f"{name}.py").write_text(textwrap.dedent(src))
    return tmp_path


DIRECT = """
    def gate(body):
        if any(b.get("type") in ("thinking", "redacted_thinking") for b in body):
            return "thinking_blocks"
"""
DELEGATED = """
    import direct as d
    def pre_forward(body):
        reason = "provider" if not body else d.gate(body)
"""
ENGINE = """
    import direct as d
    _layer = d.ToyLayer("x")
"""
COMMENT_ONLY = '''
    """Never touches a redacted_thinking block; thinking_blocks is only mentioned here."""
    # reason = "thinking_blocks"
    def pre_forward(body):
        plan.reason = "no_session"
'''
ASKED_ONLY = """
    def gate(body):
        if body.get("thinking") or "redacted_thinking" in body:
            return "thinking_requested"
"""
SILENT = """
    def pre_forward(body):
        return body, None
"""


def test_the_thinking_detector_on_direct_delegated_comment_only_and_asked_only_modules(tmp_path):
    app = plant(tmp_path, direct=DIRECT, delegated=DELEGATED, engine=ENGINE, comment=COMMENT_ONLY, asked=ASKED_ONLY,
                silent=SILENT)
    verdict = {m: S.stands_down_on_thinking(S.module_facts(app, m))
               for m in ("direct", "delegated", "engine", "comment", "asked", "silent")}
    assert verdict == {"direct": True, "delegated": True, "engine": True, "comment": False, "asked": False, "silent": False}
    assert S.module_facts(app, "delegated")["reasons"] >= {"provider", "thinking_blocks"}
    assert S.module_facts(app, "comment")["reasons"] == {"no_session"}
    assert S.module_facts(app, "silent")["reasons"] == set()


@pytest.mark.parametrize("source, code", [
    ('plan.skip = "a_one"', "a_one"), ('Plan(reason="a_two")', "a_two"), ('blocked.append("a_three")', "a_three"),
    ('x = "skip:a_four"', "a_four"), ('return_value = _blocked("a_five")', "a_five"),
    ('reason = "a_six" if x else "ok"', "a_six"),
])
def test_each_place_a_reason_code_is_put(source, code):
    assert S.reason_codes(ast.parse(source)) == {code}


@dataclass
class Row:
    label: str = "Name"
    summary: str = "What it does."
    wired: bool = True
    live: bool = True


FULL = {"cli_switch": True, "dashboard_switch": True, "dashboard_state": True, "dashboard_why": {"not_wired", "needs_restart"}}


def test_dimension_11_passes_when_everything_is_there_and_names_each_thing_that_is_not():
    assert S.dimension_11(Row(), {"why"}, FULL) == []
    assert S.dimension_11(Row(label=" "), {"why"}, FULL) == ["name"]
    assert S.dimension_11(Row(summary=""), {"why"}, FULL) == ["description"]
    assert S.dimension_11(Row(), set(), FULL) == ["idle_reason"]
    assert S.dimension_11(Row(), {"why"}, {**FULL, "cli_switch": False}) == ["command_line_switch"]
    assert S.dimension_11(Row(), {"why"}, {**FULL, "dashboard_state": False}) == ["visible_state"]
    assert S.dimension_11(Row(wired=False), set(), FULL) == ["dashboard_switch"]
    assert S.dimension_11(Row(live=False), set(), {**FULL, "dashboard_why": set()}) == ["idle_reason", "dashboard_switch"]


def test_the_switch_detector_sees_a_planted_command_line_switch_and_not_the_profile_route(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "bin").mkdir()
    (tmp_path / "src" / "profile.js").write_text("const P = '/api/v1/features/profile';\n")
    assert S.surfaces(tmp_path)["cli_switch"] is False
    (tmp_path / "src" / "switch.js").write_text("put('/api/v1/features/' + id)\n")
    assert S.surfaces(tmp_path)["cli_switch"] is True


def test_the_written_document_carries_counts_and_no_prose_from_the_registry(data):
    import features
    text = S.render(data, "abc1234", "2030-01-02")
    assert "`abc1234`" in text and "Features: %d;" % len(rows(data)) in text
    assert all(f"| `{f.id}` |" in text for f in features.FEATURES)
    assert not any(f.summary in text or f.proof in text for f in features.FEATURES)
