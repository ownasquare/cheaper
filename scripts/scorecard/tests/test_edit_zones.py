"""T015: planted features go through the same process, comparison and fresh-process check as real ones."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))
import edit_zones  # noqa: E402

APP = HERE.parents[3] / "cli" / "assets" / "gateway" / "app"

# Each plant changes exactly one zone. `state` is the process's own memory.
PLANT_SOURCE = '''
def system(body, state):
    body["system"] = list(body["system"]) + [{"type": "text", "text": "planted"}]
    return body

def tools(body, state):
    body["tools"][0]["description"] += " planted"
    return body

def history(body, state):
    if len(body["messages"]) > 1:
        body["messages"][0]["content"] = [{"type": "text", "text": "planted"}]
    return body

def _append(body, text):
    last = body["messages"][-1]
    content = last["content"]
    if isinstance(content, str):
        last["content"] = content + text
    else:
        content.append({"type": "text", "text": text})
    return body

def newest(body, state):
    return _append(body, "planted")

def params(body, state):
    body["max_tokens"] -= 1
    return body

def cache_marks(body, state):
    body["system"][0]["cache_control"] = {"type": "ephemeral"}
    return body

def remembers(body, state):
    state["seen"] = state.get("seen", 0) + 1
    return _append(body, "seen %d" % state["seen"])

def nothing(body, state):
    return body
'''


@pytest.fixture(scope="module")
def shapes():
    return {"claude_main": edit_zones.record("claude_main", turns=3, tokens=3000)}


@pytest.fixture(scope="module")
def plants(tmp_path_factory):
    path = tmp_path_factory.mktemp("plant") / "plants.py"
    path.write_text(PLANT_SOURCE, encoding="utf-8")
    return str(path)


def _plant(shapes, plants, name):
    return edit_zones.measure("", "off", "", shapes, plant=plants + ":" + name)


@pytest.mark.parametrize("zone", edit_zones.ZONES)
def test_each_planted_zone_is_recorded_alone_and_does_not_remember(shapes, plants, zone):
    got = _plant(shapes, plants, zone)
    assert got["not_measured"] == ""
    assert got["zones"] == [zone]
    assert got["edited"] >= 2 and got["requests"] == 3
    assert got["stateful"] is False


def test_a_planted_feature_that_remembers_is_stateful(shapes, plants):
    got = _plant(shapes, plants, "remembers")
    assert got["zones"] == ["newest"]
    assert got["stateful"] is True


def test_a_feature_that_does_nothing_is_listed_and_gets_no_row(shapes, plants):
    got = _plant(shapes, plants, "nothing")
    assert got["zones"] == [] and got["requests"] == 3
    rows = [{"id": "planted", "driven": True, "module_sha": "00000000"},
            {"id": "elsewhere", "driven": False, "module_sha": "00000000"},
            {"id": "broken", "driven": True, "module_sha": "00000000"}]
    measured = {"planted": got, "broken": {**got, "not_measured": "more.error"}}
    table = edit_zones.zone_file(rows, measured, "run")
    assert table == {}
    assert edit_zones.buckets(rows, measured, table) == {
        "rows": [], "never": ["planted"], "not_run": ["elsewhere"], "not_measured": ["broken"]}


def test_nothing_differs_with_every_feature_off(shapes):
    edit_zones.control(shapes)


def test_a_real_rewriter_is_seen_and_its_row_has_the_fields():
    """A request with a fence, which the lab's shapes do not hold: the control that rewriters are not invisible."""
    code = "```python\n# c\nvalue = 2 * 3 * 4  # note\n```\n"
    request = {"path": "/v1/messages", "headers": {"x-session-id": "s"},
               "body": {"model": "m", "max_tokens": 10, "messages": [{"role": "user", "content": "x\n" + code * 20}]}}
    rows = [r for r in edit_zones.registry() if r["id"] == "const_fold"]
    measured = edit_zones.run_all(rows, {"fenced": [request]}, jobs=1)
    table = edit_zones.zone_file(rows, measured, "r1")
    assert measured["const_fold"]["not_measured"] == ""
    assert sorted(table["const_fold"]) == ["module_sha", "run", "stateful", "zones"]
    assert table["const_fold"]["zones"] == ["newest"] and table["const_fold"]["stateful"] is False


def test_a_rewriter_quiet_on_the_lab_shapes_gets_a_row_from_its_variant(shapes):
    """`const_prop` looks for constants in fenced code, which only the conformance variant `constants` holds."""
    rows = [r for r in edit_zones.registry() if r["id"] == "const_prop"]
    assert edit_zones.zone_file(rows, edit_zones.run_all(rows, shapes, jobs=1), "r") == {}
    variants = edit_zones.variant_traffic({"const_prop"})
    assert {"common/thinking", "common/plain", "constants/thinking", "constants/plain"} <= set(variants)
    assert not any(ids is not None and "const_prop" not in ids for ids, _ in variants.values())
    measured = edit_zones.run_all(rows, shapes, variants=variants, jobs=1)
    table = edit_zones.zone_file(rows, measured, "r")
    assert "newest" in table["const_prop"]["zones"]
    assert measured["const_prop"]["requests"] == 3 + sum(len(requests) for _, requests in variants.values())


def test_a_cache_feature_is_told_what_the_cache_did():
    """Reporting an empty cache makes `hoist` switch itself off after three marks, and the count of edits is then
    the instrument's own doing."""
    chat = {"anthropic_plain": edit_zones.record("anthropic_plain", turns=8)}
    got = edit_zones.measure("hoist", "on", "CHEAPER_LAYER_HOIST", chat)
    assert got["zones"] == ["cache_marks"] and got["stateful"] is True
    assert got["edited"] == 7 and "skip:session_disabled" not in got["said"]


def test_the_digests_are_the_ones_the_conversation_plan_takes():
    """Another file or another hash would make every row read as changed."""
    import conversation_plan

    rows = [r for r in edit_zones.registry() if r["driven"] and r["id"] != "terminate_shadow" and r["module_sha"]]
    assert len(rows) > 200
    assert {r["id"]: r["module_sha"] for r in rows} == {r["id"]: conversation_plan._module_sha(r["id"]) for r in rows}


def test_diff_zones_appended_and_dropped_messages():
    base = {"messages": [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}]}
    more = {"messages": base["messages"] + [{"role": "user", "content": "c"}]}
    fewer = {"messages": base["messages"][1:]}
    assert edit_zones.diff_zones(base, more) == {"newest"}
    assert edit_zones.diff_zones(base, fewer) == {"history"}
    assert edit_zones.diff_zones(base, {"messages": [{"role": "user", "content": [{"type": "text", "text": "a"}]},
                                                    base["messages"][1]]}) == set()
    assert edit_zones.diff_zones(base, base, "x", "x,y") == {"params"}


def test_the_shipped_file_has_well_formed_rows():
    """Shape only. A changed module or a new feature is meant to read as byte-changing, so neither is pinned."""
    table = json.loads((APP / "edit_zones.json").read_text(encoding="utf-8"))
    assert len(table) >= 1
    for fid, row in table.items():
        assert not fid.startswith("planted")
        assert sorted(row) == ["module_sha", "run", "stateful", "zones"], fid
        assert row["zones"] and set(row["zones"]) <= set(edit_zones.ZONES), fid
        assert isinstance(row["stateful"], bool) and len(row["module_sha"]) == 8, fid
