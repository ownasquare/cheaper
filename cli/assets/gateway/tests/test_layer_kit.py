"""layer_kit: the kill switch, the event record and the body readers.

The kill switch is the one thing every layer shares, so it is tested exhaustively here
once: every layer, every mode, every way to turn it off, and the fail-closed reading of
a typo. Each layer's own test file then proves only that ITS entry points honour
`layer_mode`.
"""

import json

import pytest

import layer_kit as lk


class _Headers:
    """Starlette-style: case-insensitive get/items, no dict semantics."""

    def __init__(self, d):
        self._d = {k.lower(): v for k, v in d.items()}

    def get(self, k, default=None):
        return self._d.get(k.lower(), default)

    def items(self):
        return self._d.items()


def test_the_original_six_layers_keep_their_names_and_order_and_every_name_is_unique():
    assert lk.LAYERS[:6] == ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")
    assert "ast_diff" in lk.LAYERS            # later layers are appended after the first six, one name per line
    assert len(set(lk.LAYERS)) == len(lk.LAYERS)
    assert "tool_subset" in lk.LAYERS and "arg_elide" in lk.LAYERS
    assert "tool_subset" in lk.LAYERS
    assert "topp_adapt" in lk.LAYERS
    assert "prefix_fork" in lk.LAYERS
def test_the_original_six_layers_are_present_and_names_are_unique():
    assert set(lk.LAYERS) >= {"prefetch", "budget", "delta", "cascade", "hoist", "decompose"}
def test_the_original_six_layers_lead_and_every_name_is_unique():
    assert lk.LAYERS[:6] == ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")
    assert len(set(lk.LAYERS)) == len(lk.LAYERS)
def test_the_registered_layers_exactly():
    assert lk.LAYERS == ("prefetch", "budget", "delta", "cascade", "hoist", "decompose", "cluster")
    assert len(set(lk.LAYERS)) == 7
    assert len(set(lk.LAYERS)) == len(lk.LAYERS)
def test_six_layers_exactly():
    assert lk.LAYERS == ("prefetch", "budget", "delta", "cascade", "hoist", "decompose", "substring_hoist")
    assert len(set(lk.LAYERS)) == 7
def test_the_original_six_layers_lead_the_tuple_and_every_name_is_unique():
    # Registry-derived: each new layer appends its own name, so the tuple's length is not pinned.
    assert lk.LAYERS[:6] == ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")
    assert len(set(lk.LAYERS)) == len(lk.LAYERS)
    assert "parallelism_throttle" in lk.LAYERS
def test_the_original_six_layers_are_first_and_every_name_is_unique():
    assert lk.LAYERS[:6] == ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")
    assert len(set(lk.LAYERS)) == len(lk.LAYERS) >= 6
def test_the_original_six_layers_come_first_and_every_name_is_unique():
    assert lk.LAYERS[:6] == ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")
    assert "type_strip" in lk.LAYERS
    assert len(set(lk.LAYERS)) == len(lk.LAYERS)
def test_the_original_six_layers_lead_and_every_name_is_unique():
    assert lk.LAYERS[:6] == ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")
    assert len(set(lk.LAYERS)) == len(lk.LAYERS)
    assert "quota" in lk.LAYERS


@pytest.mark.parametrize("layer", lk.LAYERS)
def test_default_is_off_for_every_layer(layer):
    assert lk.layer_mode(layer, env={}) == "off"


@pytest.mark.parametrize("layer", lk.LAYERS)
@pytest.mark.parametrize("mode", ["off", "shadow", "on"])
def test_env_selects_the_mode(layer, mode):
    assert lk.layer_mode(layer, env={f"CHEAPER_LAYER_{layer.upper()}": mode}) == mode


@pytest.mark.parametrize("raw", ["ON", " Shadow ", "On"])
def test_env_value_is_case_and_space_insensitive(raw):
    assert lk.layer_mode("budget", env={"CHEAPER_LAYER_BUDGET": raw}) in ("on", "shadow")


@pytest.mark.parametrize("raw", ["", "yes", "enabled", "2", "onn", "true"])
def test_a_typo_is_off_never_on(raw):
    # Fail-closed: only the three documented words enable a layer.
    assert lk.layer_mode("budget", env={"CHEAPER_LAYER_BUDGET": raw}) == "off"


def test_unknown_layer_is_off():
    assert lk.layer_mode("routing", env={"CHEAPER_LAYER_ROUTING": "on"}) == "off"


def test_one_layer_on_does_not_enable_another():
    env = {"CHEAPER_LAYER_BUDGET": "on"}
    assert lk.layer_mode("budget", env=env) == "on"
    assert all(lk.layer_mode(x, env=env) == "off" for x in lk.LAYERS if x != "budget")


@pytest.mark.parametrize("flag", ["1", "true", "YES", "on"])
def test_global_disable_beats_every_layer(flag):
    env = {f"CHEAPER_LAYER_{x.upper()}": "on" for x in lk.LAYERS}
    env["CHEAPER_LAYERS_DISABLE"] = flag
    assert all(lk.layer_mode(x, env=env) == "off" for x in lk.LAYERS)


def test_global_disable_zero_does_not_disable():
    env = {"CHEAPER_LAYER_BUDGET": "on", "CHEAPER_LAYERS_DISABLE": "0"}
    assert lk.layer_mode("budget", env=env) == "on"


def test_per_request_header_kills_all():
    env = {f"CHEAPER_LAYER_{x.upper()}": "on" for x in lk.LAYERS}
    h = {"x-cheaper-layers-off": "all"}
    assert all(lk.layer_mode(x, headers=h, env=env) == "off" for x in lk.LAYERS)


def test_per_request_header_kills_only_the_named_layers():
    env = {f"CHEAPER_LAYER_{x.upper()}": "on" for x in lk.LAYERS}
    h = {"x-cheaper-layers-off": "budget, hoist"}
    got = {x: lk.layer_mode(x, headers=h, env=env) for x in lk.LAYERS}
    assert got["budget"] == "off" and got["hoist"] == "off"
    assert [x for x, m in got.items() if m == "on"] == [x for x in lk.LAYERS if x not in ("budget", "hoist")]
    assert [x for x, m in got.items() if m == "off"] == ["budget", "hoist"]
    on = {x for x, m in got.items() if m == "on"}
    assert on == set(lk.LAYERS) - {"budget", "hoist"}                       # every layer the header did not name
    assert {"prefetch", "delta", "cascade", "decompose"} <= on
    on = {x for x, m in got.items() if m == "on"}
    assert on >= {"prefetch", "delta", "cascade", "decompose"} and not on & {"budget", "hoist"}
    assert [x for x, m in got.items() if m == "on"] == ["prefetch", "delta", "cascade", "decompose", "cluster"]
    assert [x for x, m in got.items() if m == "on"] == [
        "prefetch", "delta", "cascade", "decompose", "substring_hoist"]
    on = {x for x, m in got.items() if m == "on"}
    assert on >= {"prefetch", "delta", "cascade", "decompose"} and not on & {"budget", "hoist"}


def test_header_name_is_case_insensitive_with_a_starlette_style_object():
    env = {"CHEAPER_LAYER_DELTA": "on"}
    h = _Headers({"X-Cheaper-Layers-Off": "delta"})
    assert lk.layer_mode("delta", headers=h, env=env) == "off"


def test_header_with_empty_value_kills_nothing():
    env = {"CHEAPER_LAYER_DELTA": "on"}
    assert lk.layer_mode("delta", headers={"x-cheaper-layers-off": " , "}, env=env) == "on"


def test_header_cannot_turn_a_layer_on():
    assert lk.layer_mode("delta", headers={"x-cheaper-layers-off": "none"}, env={}) == "off"


def test_the_kill_header_is_not_forwarded_upstream():
    # app.py's _FWD_EXACT / _FWD_PREFIXES allowlist is what keeps our x-cheaper-* headers
    # off the provider. If someone ever adds the prefix, the kill header would leak.
    import app as gw
    assert not any(lk.KILL_HEADER.startswith(p) for p in gw._FWD_PREFIXES)
    assert lk.KILL_HEADER not in gw._FWD_EXACT


def test_event_estimate_without_basis_is_dropped():
    ev = lk.LayerEvent("budget", "on", "apply", True, est_tokens_avoided=500)
    assert ev.to_dict()["est_tokens_avoided"] is None
    ev2 = lk.LayerEvent("budget", "on", "apply", True, est_tokens_avoided=500, est_basis="x")
    assert ev2.to_dict()["est_tokens_avoided"] == 500


def test_memory_sink_collects_by_layer():
    s = lk.MemorySink()
    lk.emit(s, lk.LayerEvent("budget", "on", "apply", True))
    lk.emit(s, lk.LayerEvent("hoist", "shadow", "shadow", False))
    assert len(s.events) == 2 and len(s.by_layer("hoist")) == 1


def test_emit_swallows_a_sink_that_raises():
    class Boom:
        def record(self, ev):
            raise RuntimeError("disk full")

    lk.emit(Boom(), lk.LayerEvent("budget", "on", "apply", True))   # must not raise
    lk.emit(None, lk.LayerEvent("budget", "on", "apply", True))


def test_jsonl_sink_writes_valid_lines_and_counts_failures(tmp_path):
    p = tmp_path / "layers.jsonl"
    s = lk.JsonlSink(str(p))
    s.record(lk.LayerEvent("budget", "on", "apply", True, session="s1"))
    s.record(lk.LayerEvent("hoist", "shadow", "shadow", False))
    rows = [json.loads(x) for x in p.read_text().splitlines()]
    assert [r["layer"] for r in rows] == ["budget", "hoist"] and rows[0]["session"] == "s1"
    bad = lk.JsonlSink(str(tmp_path / "no" / "such" / "dir" / "x.jsonl"))
    bad.record(lk.LayerEvent("budget", "on", "apply", True))
    assert bad.errors == 1


def test_p95_and_timer():
    assert lk.p95([]) is None
    assert lk.p95(range(1, 101)) == 95
    with lk.timed() as t:
        pass
    assert t.ms >= 0.0


@pytest.mark.parametrize("th,expected", [
    (None, False), ({}, False), ({"type": "disabled"}, False),
    ({"type": "enabled", "budget_tokens": 2000}, True),
    ({"type": "adaptive"}, True),
])
def test_has_thinking(th, expected):
    body = {"model": "m", "messages": []}
    if th is not None:
        body["thinking"] = th
    assert lk.has_thinking(body) is expected


def test_last_user_text_reads_text_blocks_and_ignores_tool_results():
    body = {"model": "m", "messages": [
        {"role": "user", "content": "first"},
        {"role": "assistant", "content": "ok"},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t", "content": "FIX ERROR crash"},
            {"type": "text", "text": "summarize that"}]}]}
    assert lk.last_user_text(body) == "summarize that"
    assert lk.last_user_has_tool_result(body) is True
    assert lk.last_user_index(body) == 2


def test_body_readers_survive_malformed_input():
    assert lk.last_user_text({"messages": None}) == ""
    assert lk.last_user_index({"messages": [None, 3]}) is None
    assert lk.content_text(7) == ""
    assert lk.is_anthropic_messages({"model": "m", "messages": []}) is True
    assert lk.is_anthropic_messages({"messages": []}) is False
    assert lk.is_anthropic_messages(None) is False


def test_append_to_last_user_copies_only_the_path_and_handles_both_content_shapes():
    body = {"model": "m", "system": "S", "messages": [
        {"role": "user", "content": "first"}, {"role": "assistant", "content": "ok"},
        {"role": "user", "content": "last"}]}
    out = lk.append_to_last_user(body, "HINT")
    assert out["messages"][2]["content"] == "last\n\nHINT" and body["messages"][2]["content"] == "last"
    assert out["messages"][0] is body["messages"][0] and out["system"] is body["system"]
    body["messages"][2]["content"] = [{"type": "text", "text": "last"}]
    out = lk.append_to_last_user(body, "HINT")
    assert out["messages"][2]["content"][-1] == {"type": "text", "text": "HINT"}
    assert len(body["messages"][2]["content"]) == 1


def test_append_to_last_user_refuses_what_it_cannot_place():
    assert lk.append_to_last_user({"messages": []}, "x") is None
    assert lk.append_to_last_user({"messages": [{"role": "assistant", "content": "a"}]}, "x") is None
    assert lk.append_to_last_user({"messages": [{"role": "user", "content": None}]}, "x") is None


def test_message_text_reads_response_text_blocks_only():
    resp = {"content": [{"type": "thinking", "thinking": "t"}, {"type": "text", "text": "a"},
                        {"type": "tool_use", "id": "x", "name": "n", "input": {}},
                        {"type": "text", "text": "b"}]}
    assert lk.message_text(resp) == "a\nb"
    assert lk.message_text(None) == "" and lk.message_text({"content": 5}) == ""


def test_est_tokens_is_monotonic_and_never_zero():
    assert lk.est_tokens(0) >= 1
    assert lk.est_tokens(3500) < lk.est_tokens(7000)
