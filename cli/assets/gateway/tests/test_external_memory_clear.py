"""external_memory: provider clearing. A cleared tool result is restored only when the clear pays for it."""

import pytest

import external_memory as em
from memory_fixtures import (EARLY, U, body, last_event, memory_block, register, run, tool_result, tool_use)


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    register(monkeypatch)
    yield
    em.reset_default_store()


def cleared_scenario(cleared_tokens, error_text="PermissionError: denied for deploy.sh"):
    """Six tool calls; with keep=3 the first three results are the ones the provider cleared."""
    msgs = [U("Please deploy with deploy.sh")]
    for i in range(1, 7):
        msgs += [tool_use(f"t{i}", "Bash", path="deploy.sh"),
                 tool_result(f"t{i}", error_text if i == 1 else "fine", is_error=(i == 1))]
    b = body([*msgs, U("retry deploy.sh")])
    st = em.RamStore()
    out, ctx, sink, _ = run(b, store=st)
    assert out is b                                            # nothing cleared yet: nothing hidden
    em.post_usage(ctx, {"usage_source": "body", "status": 200, "applied_edits": [
        {"type": "clear_tool_uses_20250919", "cleared_input_tokens": cleared_tokens, "cleared_tool_uses": 3}]})
    return b, st


def test_a_cleared_tool_result_is_restored_when_the_clear_pays_for_it():
    b, st = cleared_scenario(30_000)
    out, ctx, sink, _ = run(b, store=st)
    assert ctx.applied and "PermissionError: denied for deploy.sh" in memory_block(out)
    assert last_event(sink).detail["by_reason"] == {"cleared": 1}


def test_a_small_clear_cannot_pay_for_a_block_so_nothing_is_injected():
    b, st = cleared_scenario(100)
    out, ctx, sink, _ = run(b, store=st)
    assert out is b and last_event(sink).reason == "uneconomic"


def test_a_file_summary_is_never_hidden_by_a_clear_because_the_call_stays_visible():
    msgs = [U("start")]
    for i in range(1, 7):
        msgs += [tool_use(f"t{i}", "Read", file_path=f"src/f{i}.py"), tool_result(f"t{i}", "body")]
    b = body([*msgs, U("go")])
    st = em.RamStore()
    out, ctx, sink, _ = run(b, store=st)
    em.post_usage(ctx, {"usage_source": "body", "status": 200, "applied_edits": [
        {"type": "clear_tool_uses_20250919", "cleared_input_tokens": 30_000}]})
    out, ctx, sink, _ = run(b, store=st)
    assert out is b and last_event(sink).detail["hidden"] == 0


def test_affordable_block_tokens_is_the_per_call_margin_and_nothing_more():
    assert em.affordable_block_tokens(20_000, 0.05) == 500          # 0.5 * 20,000 * 0.05
    assert em.affordable_block_tokens(0, 0.05) == 0 and em.affordable_block_tokens(5_000, 0) == 0
    assert em.affordable_block_tokens(20_000, 0.1) == 1_000


def test_keep_is_read_from_the_requests_own_clear_edit():
    b = body([U("x")], context_management={"edits": [{"type": "clear_tool_uses_20250919",
                                                      "keep": {"type": "tool_uses", "value": 5}}]})
    assert em.trim_keep(b) == 5 and em.trim_keep(body([U("x")])) == em.DEFAULT_KEEP


def test_post_usage_learns_the_clear_only_from_a_usage_the_provider_reported():
    st = em.RamStore()
    out, ctx, sink, _ = run(body([*EARLY, U("go")]), store=st)
    state = st.state(ctx.key)
    em.post_usage(ctx, {"usage_source": "estimate", "applied_edits": [
        {"type": "clear_tool_uses_20250919", "cleared_input_tokens": 9_999}]})
    assert state.clearing_active is False
    em.post_usage(ctx, {"usage_source": "body", "status": 200, "applied_edits": [
        {"type": "clear_tool_uses_20250919", "cleared_input_tokens": 9_999}]}, sink=sink)
    assert state.clearing_active is True and state.cleared_tokens == 9_999
    em.post_usage(ctx, {"usage_source": "body", "status": 200, "applied_edits": []})
    assert state.clearing_active is False
    em.post_usage(None, {})                                             # a layer that was off: a no-op
