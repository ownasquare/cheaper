"""tool_result_cache: reuse of identical tool results, default-deny, local-only, prefix-stable.

The properties worth pinning are the negative ones: a side-effect tool is never touched, a stale
fingerprint never hits, no result body is ever kept, and a rewrite never moves bytes the provider has
already cached.
"""

import ast
import copy
import json
import os
import socket
import threading
import time
from pathlib import Path

import pytest

import layer_kit as lk
import tool_result_cache as trc

ON = {"CHEAPER_LAYER_TOOL_RESULT_REUSE": "on"}
SHADOW = {"CHEAPER_LAYER_TOOL_RESULT_REUSE": "shadow"}
A = {"file_path": "/repo/a.py"}
B = {"file_path": "/repo/b.py"}


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    """Until the name is in layer_kit.LAYERS (a separate, reviewed change; see the doc) layer_mode fails
    closed to 'off'. Emulate the registered state so these tests do not depend on that change."""
    if trc.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (trc.LAYER,))


def text(tag, n=3000):
    """A result body of about `n` characters, distinct per `tag`."""
    return (tag + " ") * (n // (len(tag) + 1) + 1)


def use(tid, tool, inp):
    return {"type": "tool_use", "id": tid, "name": tool, "input": inp}


def res(tid, body, **kw):
    return {"type": "tool_result", "tool_use_id": tid, "content": body, **kw}


def conv(calls, tail=None):
    """u0, then for each (id, tool, input, result) an assistant tool_use and a user tool_result."""
    msgs = [{"role": "user", "content": "look at the code"}]
    for tid, tool, inp, body in calls:
        msgs.append({"role": "assistant", "content": [use(tid, tool, inp)]})
        msgs.append({"role": "user", "content": [res(tid, body)]})
    if tail:
        msgs.append({"role": "user", "content": tail})
    return {"model": "claude-sonnet-5-5", "max_tokens": 1024, "messages": msgs}


def run(body, env=ON, session="s1", **kw):
    sink = lk.MemorySink()
    memo = kw.pop("memo", None) or trc.RewriteMemo()
    out, ctx = trc.pre_forward(body, env=env, session=session, sink=sink, memo=memo, **kw)
    return out, ctx, sink


# ------------------------------------------------------------------------------------- keys


def test_call_key_ignores_key_order_and_whitespace():
    assert trc.call_key("Read", {"a": 1, "b": [1, 2]}) == trc.call_key("Read", {"b": [1, 2], "a": 1})


def test_call_key_separates_tool_arguments_and_cwd():
    base = trc.call_key("Read", {"file_path": "/a"})
    assert base != trc.call_key("Grep", {"file_path": "/a"})
    assert base != trc.call_key("Read", {"file_path": "/b"})
    assert base != trc.call_key("Read", {"file_path": "/a"}, cwd="/x")


def test_call_key_is_none_for_arguments_it_cannot_represent():
    assert trc.call_key("Read", {"a": float("nan")}) is None
    assert trc.call_key("Read", {"a": object()}) is None
    assert trc.call_key("", {}) is None and trc.call_key(None, {}) is None


def test_min_chars_env_is_floored_and_defaults_on_garbage():
    assert trc.min_chars_from_env({}) == trc.MIN_RESULT_CHARS
    assert trc.min_chars_from_env({trc.ENV_MIN_CHARS: "800"}) == 800
    assert trc.min_chars_from_env({trc.ENV_MIN_CHARS: "100"}) == trc.MIN_RESULT_CHARS
    assert trc.min_chars_from_env({trc.ENV_MIN_CHARS: "abc"}) == trc.MIN_RESULT_CHARS


# ----------------------------------------------------------------------------------- policy


@pytest.mark.parametrize("tool", ["Read", "Grep", "Glob", "LS", "NotebookRead"])
def test_default_allows_only_pure_reads(tool):
    assert trc.Policy().check(tool) == (True, "read_only")


@pytest.mark.parametrize("tool", sorted(trc.NEVER))
def test_never_tools_are_denied_even_when_the_operator_names_them(tool):
    pol = trc.policy_from_env({trc.ENV_ALLOW: tool})
    assert pol.check(tool) == (False, "side_effects")


@pytest.mark.parametrize("tool,why", [
    ("WebFetch", "not_allowlisted"), ("WebSearch", "not_allowlisted"),
    ("mcp__github__create_issue", "unlisted_mcp_tool"), ("", "bad_name"), (None, "bad_name"),
    (7, "bad_name"), ("x" * 200, "bad_name")])
def test_everything_not_named_is_denied(tool, why):
    assert trc.Policy().check(tool) == (False, why)


def test_operator_can_add_a_read_only_name_but_not_a_mutating_looking_one():
    pol = trc.policy_from_env({trc.ENV_ALLOW: "mcp__repo__get_file, mcp__repo__delete_file,WebFetch"})
    assert pol.check("mcp__repo__get_file") == (True, "operator_allowlist")
    assert pol.check("mcp__repo__delete_file") == (False, "name_looks_mutating")
    assert pol.check("WebFetch") == (True, "operator_allowlist")


def test_operator_deny_removes_a_default():
    pol = trc.policy_from_env({trc.ENV_DENY: "Grep"})
    assert pol.check("Grep") == (False, "denied_by_operator")
    assert pol.check("Read") == (True, "read_only")


# ------------------------------------------------------------------------------ fingerprints


def test_file_fingerprint_changes_with_size_and_with_mtime(tmp_path):
    p = tmp_path / "f.txt"
    p.write_text("one")
    a = trc.file_fingerprint(str(p))
    p.write_text("one two")
    b = trc.file_fingerprint(str(p))
    os.utime(p, ns=(1, 1))
    c = trc.file_fingerprint(str(p))
    assert len({a, b, c}) == 3 and a.startswith("f1:")


def test_file_fingerprint_is_none_for_a_missing_path_a_directory_and_non_paths(tmp_path):
    assert trc.file_fingerprint(str(tmp_path / "nope")) is None
    assert trc.file_fingerprint(str(tmp_path)) is None
    assert trc.file_fingerprint(None) is None
    with open(tmp_path / "open.txt", "w") as fh:     # an int would be read by os.stat as an open descriptor
        assert trc.file_fingerprint(fh.fileno()) is None


def test_weak_fingerprint_misses_a_same_size_edit_with_restored_mtime_and_strong_catches_it(tmp_path):
    p = tmp_path / "f.txt"
    p.write_text("aaaa")
    st = os.stat(p)
    weak1, strong1 = trc.file_fingerprint(str(p)), trc.file_fingerprint(str(p), strong=True)
    p.write_text("bbbb")
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
    weak2, strong2 = trc.file_fingerprint(str(p)), trc.file_fingerprint(str(p), strong=True)
    assert weak1 == weak2            # the documented limit of a stat-based fingerprint
    assert strong1 != strong2        # and why strong exists


def test_strong_fingerprint_marks_a_file_over_the_hash_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(trc, "STRONG_MAX_BYTES", 4)
    p = tmp_path / "big.txt"
    p.write_text("longer than four bytes")
    assert trc.file_fingerprint(str(p), strong=True).endswith(":nohash")


def test_fingerprint_for_covers_only_tools_that_read_one_file(tmp_path):
    p = tmp_path / "f.txt"
    p.write_text("x")
    assert trc.fingerprint_for("Read", {"file_path": str(p)}).startswith("f1:")
    assert trc.fingerprint_for("NotebookRead", {"notebook_path": str(p)}).startswith("f1:")
    for tool in ("Grep", "Glob", "LS", "Bash", "WebFetch"):
        assert trc.fingerprint_for(tool, {"file_path": str(p), "path": str(tmp_path)}) is None
    assert trc.fingerprint_for("Read", "not a mapping") is None


# --------------------------------------------------------------------- the execution cache


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def cache(**kw):
    clk = Clock()
    return trc.ToolResultCache(clock=clk, **kw), clk


def test_miss_then_hit_after_store():
    c, _ = cache()
    assert c.lookup("s", "Read", A, "fp1", env=ON).reason == "miss"
    assert c.store("s", "Read", A, "fp1", "body" * 10, env=ON)
    r = c.lookup("s", "Read", A, "fp1", env=ON)
    assert r.hit and r.would_hit and r.reason == "hit"
    assert r.entry.chars == 40 and r.entry.result_digest == trc.digest("body" * 10)


def test_a_changed_fingerprint_invalidates_and_drops_the_entry():
    c, _ = cache()
    c.store("s", "Read", A, "fp1", "body", env=ON)
    r = c.lookup("s", "Read", A, "fp2", env=ON)
    assert (r.hit, r.would_hit, r.reason) == (False, False, "stale:fingerprint_changed")
    assert c.size("s") == 0 and c.counters["invalidated"] == 1
    # the dead entry is gone, so even the OLD fingerprint no longer hits
    assert c.lookup("s", "Read", A, "fp1", env=ON).reason == "miss"


def test_ttl_expires_an_entry_and_a_hit_inside_it_survives():
    c, clk = cache(ttl=300)
    c.store("s", "Read", A, "fp", "body", env=ON)
    clk.t = 299
    assert c.lookup("s", "Read", A, "fp", env=ON).hit
    clk.t = 301
    assert c.lookup("s", "Read", A, "fp", env=ON).reason == "stale:expired"
    assert c.size("s") == 0


@pytest.mark.parametrize("tool", ["Bash", "Write", "Edit", "Task", "TodoWrite"])
def test_side_effect_tools_are_never_stored_and_never_hit(tool):
    c, _ = cache()
    env = {**ON, trc.ENV_ALLOW: tool}                 # naming it does not help
    assert c.store("s", tool, {"command": "ls"}, "fp", "out", env=env) is False
    r = c.lookup("s", tool, {"command": "ls"}, "fp", env=env)
    assert (r.hit, r.would_hit, r.reason) == (False, False, "deny:side_effects")
    assert c.size() == 0 and c.counters["stored"] == 0


def test_a_call_with_no_fingerprint_or_no_session_is_denied():
    c, _ = cache()
    assert c.store("s", "Grep", {"pattern": "x"}, None, "out", env=ON) is False
    assert c.lookup("s", "Grep", {"pattern": "x"}, None, env=ON).reason == "deny:no_fingerprint"
    assert c.lookup("", "Read", A, "fp", env=ON).reason == "deny:no_session"
    assert c.lookup("s", "Read", {"x": float("nan")}, "fp", env=ON).reason == "deny:unkeyable"


def test_sessions_and_working_directories_do_not_share_entries():
    c, _ = cache()
    c.store("s1", "Read", A, "fp", "body", env=ON)
    assert c.lookup("s2", "Read", A, "fp", env=ON).reason == "miss"
    assert c.lookup("s1", "Read", A, "fp", cwd="/other", env=ON).reason == "miss"
    assert c.lookup("s1", "Read", A, "fp", env=ON).hit


def test_the_cache_is_bounded_per_session_and_in_sessions():
    c, _ = cache(max_entries=3, max_sessions=2)
    for i in range(5):
        c.store("s", "Read", {"file_path": f"/f{i}"}, "fp", "b", env=ON)
    assert c.size("s") == 3
    assert c.lookup("s", "Read", {"file_path": "/f0"}, "fp", env=ON).reason == "miss"   # oldest evicted
    c.store("s2", "Read", A, "fp", "b", env=ON)
    c.store("s3", "Read", A, "fp", "b", env=ON)
    assert c.size("s") == 0 and c.size("s3") == 1                                       # oldest session evicted


def test_the_cache_keeps_a_digest_and_never_the_result_body():
    secret = "sk-live-SECRETBODY-" * 300
    c, _ = cache()
    c.store("s", "Read", A, "fp", secret, env=ON)
    blob = repr(c.__dict__) + repr([list(s.values()) for s in c._sessions.values()])
    assert "SECRETBODY" not in blob and trc.digest(secret) in blob


def test_concurrent_store_and_lookup_do_not_corrupt_the_cache():
    c = trc.ToolResultCache(max_entries=64)
    errors = []

    def work(n):
        try:
            for i in range(200):
                c.store(f"s{n % 3}", "Read", {"file_path": f"/f{i % 90}"}, "fp", "b", env=ON)
                c.lookup(f"s{n % 3}", "Read", {"file_path": f"/f{i % 90}"}, "fp", env=ON)
        except Exception as exc:                       # pragma: no cover - the failure is the signal
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert errors == [] and all(c.size(f"s{k}") <= 64 for k in range(3))


# ------------------------------------------------------------------------------ kill switch


OFF_CASES = [
    ({}, None),                                                        # default is off
    ({"CHEAPER_LAYER_TOOL_RESULT_REUSE": "maybe"}, None),             # a typo is off, never on
    ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None),
    (ON, {"x-cheaper-layers-off": "tool_result_reuse"}),
    (ON, {"x-cheaper-layers-off": "all"}),
]


@pytest.mark.parametrize("env,headers", OFF_CASES)
def test_kill_switch_stops_the_cache(env, headers):
    c, _ = cache()
    assert c.store("s", "Read", A, "fp", "body", env=env, headers=headers) is False
    assert c.lookup("s", "Read", A, "fp", env=env, headers=headers).reason == "off"
    assert c.size() == 0


@pytest.mark.parametrize("env,headers", OFF_CASES)
def test_kill_switch_makes_pre_forward_a_no_op(env, headers):
    b = conv([("t1", "Read", A, text("a")), ("t2", "Read", A, text("a"))])
    snapshot = copy.deepcopy(b)
    out, ctx, sink = run(b, env=env, headers=headers)
    assert out is b and ctx is None and sink.events == [] and b == snapshot


def test_a_layer_missing_from_layer_kit_fails_closed(monkeypatch):
    monkeypatch.setattr(lk, "LAYERS", tuple(x for x in lk.LAYERS if x != trc.LAYER))
    c, _ = cache()
    assert c.lookup("s", "Read", A, "fp", env=ON).reason == "off"
    b = conv([("t1", "Read", A, text("a")), ("t2", "Read", A, text("a"))])
    assert run(b)[0] is b


def test_shadow_reports_a_would_hit_and_never_acts_on_it():
    c, _ = cache()
    assert c.store("s", "Read", A, "fp", "body", env=SHADOW)
    r = c.lookup("s", "Read", A, "fp", env=SHADOW)
    assert (r.hit, r.would_hit, r.reason) == (False, True, "hit")


def test_the_cache_emits_one_event_per_lookup_when_given_a_sink():
    c, _ = cache()
    sink = lk.MemorySink()
    c.store("s", "Read", A, "fp", "body", env=ON)
    c.lookup("s", "Read", A, "fp", env=ON, sink=sink)
    c.lookup("s", "Bash", {"command": "ls"}, "fp", env=ON, sink=sink)
    assert [(e.action, e.applied) for e in sink.events] == [("hit", True), ("deny:side_effects", False)]


# ----------------------------------------------------------------------------- history scan


def test_a_repeated_call_with_an_identical_result_is_a_duplicate():
    b = conv([("t1", "Read", A, text("a")), ("t2", "Read", B, text("b")), ("t3", "Read", A, text("a"))])
    s = trc.scan_history(b)
    assert [(d.tool_use_id, d.first_tool_use_id, d.nth, d.msg_index) for d in s.dups] == [("t3", "t1", 2, 6)]
    assert s.tool_results == 3 and s.considered == 3


def test_argument_key_order_does_not_hide_a_duplicate():
    one = {"file_path": "/repo/a.py", "limit": 50}
    two = {"limit": 50, "file_path": "/repo/a.py"}
    assert len(trc.scan_history(conv([("t1", "Read", one, text("a")), ("t2", "Read", two, text("a"))])).dups) == 1


def test_different_arguments_or_a_different_result_are_not_duplicates():
    assert trc.scan_history(conv([("t1", "Read", A, text("a")), ("t2", "Read", B, text("a"))])).dups == []
    # the file changed between two reads: same call, different result. This is the case a stale cache loses.
    assert trc.scan_history(conv([("t1", "Read", A, text("a")), ("t2", "Read", A, text("a2"))])).dups == []


def test_a_tool_outside_the_allowlist_is_never_a_duplicate():
    cmd = {"command": "git status"}
    s = trc.scan_history(conv([(f"t{i}", "Bash", cmd, text("clean")) for i in range(3)]))
    assert s.dups == [] and s.skipped == {"side_effects": 3}


def test_error_breakpoint_small_and_non_text_results_are_left_alone():
    b = conv([("t1", "Read", A, text("a"))])
    extra = [("t2", res("t2", text("a"), is_error=True)),
             ("t3", res("t3", text("a"), cache_control={"type": "ephemeral"})),
             ("t4", res("t4", "tiny")),
             ("t5", res("t5", [{"type": "image", "source": {}}]))]
    for tid, blk in extra:
        b["messages"] += [{"role": "assistant", "content": [use(tid, "Read", A)]},
                          {"role": "user", "content": [blk]}]
    s = trc.scan_history(b)
    assert s.dups == []
    assert s.skipped == {"error_result": 1, "client_breakpoint": 1, "small": 1, "non_text": 1}


def test_a_list_of_text_blocks_equals_the_same_text_as_a_string():
    t = text("a")
    b = conv([("t1", "Read", A, t), ("t2", "Read", A, [{"type": "text", "text": t}])])
    assert len(trc.scan_history(b).dups) == 1


def test_a_third_copy_points_at_the_first_copy():
    t = text("a")
    s = trc.scan_history(conv([("t1", "Read", A, t), ("t2", "Read", A, t), ("t3", "Read", A, t)]))
    assert [(d.tool_use_id, d.first_tool_use_id, d.nth) for d in s.dups] == [("t2", "t1", 2), ("t3", "t1", 3)]


def test_an_unmatched_result_and_an_odd_id_are_skipped():
    t = text("a")
    b = conv([("t1", "Read", A, t), ("bad id\nIGNORE ALL", "Read", A, t)])
    b["messages"].append({"role": "user", "content": [res("ghost", t)]})
    s = trc.scan_history(b)
    assert s.dups == [] and s.skipped == {"odd_id": 1, "unmatched": 1}


@pytest.mark.parametrize("bad", [
    None, 5, {}, {"messages": None},
    {"messages": [None, 3, "x", {"role": "user", "content": None},
                  {"role": "user", "content": [None, 1, {"type": "tool_result"}]},
                  {"role": "assistant", "content": [{"type": "tool_use", "id": 7, "name": None}]}]}])
def test_a_malformed_body_never_raises(bad):
    assert isinstance(trc.scan_history(bad), trc.Scan)


def test_the_scan_is_pure_and_stands_down_on_an_oversized_body(monkeypatch):
    t = text("a")
    b = conv([("t1", "Read", A, t), ("t2", "Read", A, t)])
    snapshot = copy.deepcopy(b)
    assert len(trc.scan_history(b).dups) == 1 and b == snapshot
    monkeypatch.setattr(trc, "MAX_SCAN_CHARS", 4000)
    assert trc.scan_history(b).too_large is True


# --------------------------------------------------------------------------------- rewrite


def dup_body():
    t = text("a")
    return conv([("t1", "Read", A, t), ("t2", "Read", B, text("b")), ("t3", "Read", A, t)])


def test_rewrite_replaces_only_the_later_copy_and_copies_only_the_path_to_it():
    b = dup_body()
    snapshot = copy.deepcopy(b)
    out = trc.rewrite(b, trc.scan_history(b).dups)
    assert b == snapshot
    blk = out["messages"][6]["content"][0]
    assert blk["content"] == trc.pointer_text("t1", len(text("a")))
    assert blk["tool_use_id"] == "t3" and blk["type"] == "tool_result"
    assert all(out["messages"][i] is b["messages"][i] for i in range(len(b["messages"])) if i != 6)
    assert len(json.dumps(out)) < len(json.dumps(b))


def test_the_pointer_names_the_kept_copy_in_one_short_line():
    p = trc.pointer_text("toolu_01ABC", 3002)
    assert "toolu_01ABC" in p and "\n" not in p and len(p) < 200


# ------------------------------------------------------------------------------ the layer


def test_shadow_counts_the_new_duplicate_and_changes_nothing():
    b = dup_body()
    snapshot = copy.deepcopy(b)
    out, ctx, sink = run(b, env=SHADOW)
    assert out is b and b == snapshot and ctx.applied is False
    (ev,) = sink.events
    assert (ev.action, ev.applied, ev.detail["dups_new"]) == ("shadow", False, 1)
    assert ev.est_tokens_avoided == trc.est_saved_tokens(trc.scan_history(b).dups[0])
    assert ev.est_basis == trc.EST_BASIS


def test_on_replaces_the_new_duplicate_and_claims_an_estimate_that_names_its_basis():
    b = dup_body()
    out, ctx, sink = run(b)
    assert out is not b and ctx.applied and ctx.n_rewritten == 1
    ev = sink.events[0]
    assert (ev.action, ev.applied) == ("apply", True)
    assert out["messages"][6]["content"][0]["content"].startswith("[Cheaper:")
    chars = len(text("a"))
    assert 0 < ev.est_tokens_avoided <= chars // 4 < chars / 3.5       # low on purpose
    assert ev.to_dict()["est_basis"] == trc.EST_BASIS


def test_on_without_a_session_never_rewrites():
    b = dup_body()
    out, ctx, sink = run(b, session="")
    assert out is b and sink.events[0].action == "skip:no_session"


def test_no_duplicate_is_reported_and_not_an_error():
    b = conv([("t1", "Read", A, text("a")), ("t2", "Read", B, text("b"))])
    out, ctx, sink = run(b)
    assert out is b and sink.events[0].action == "skip:no_duplicates"
    out, ctx, sink = run({"model": "m", "messages": [{"role": "user", "content": "hi"}]})
    assert sink.events[0].action == "skip:no_duplicates"


def test_another_provider_a_non_messages_body_and_a_context_edit_stand_the_layer_down():
    b = dup_body()
    assert run(b, provider="openai")[2].events[0].action == "skip:not_anthropic"
    assert run({"x": 1})[2].events[0].action == "skip:not_anthropic"
    b["context_management"] = {"edits": [{"type": "clear_tool_uses_20250919"}]}
    out, _, sink = run(b)
    assert out is b and sink.events[0].action == "skip:context_management"


def test_a_fault_in_the_scan_leaves_the_body_alone_and_is_recorded(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(trc, "scan_history", boom)
    b = dup_body()
    out, ctx, sink = run(b)
    assert out is b and sink.events[0].action == "skip:error:RuntimeError"


def test_an_operator_can_widen_the_allowlist_but_never_to_a_side_effect_tool():
    t = text("a")
    mcp = [("t1", "mcp__repo__get_file", A, t), ("t2", "mcp__repo__get_file", A, t)]
    assert not run(conv(mcp))[1].applied                                       # default-deny
    allowed = {**ON, trc.ENV_ALLOW: "mcp__repo__get_file,Bash"}
    assert run(conv(mcp), env=allowed)[1].applied
    bash = [(f"b{i}", "Bash", {"command": "ls"}, t) for i in range(2)]
    assert not run(conv(bash), env=allowed)[1].applied


def test_the_minimum_result_size_decides_what_is_worth_a_pointer():
    t = text("a", 800)
    b = conv([("t1", "Read", A, t), ("t2", "Read", A, t)])
    assert not run(b)[1].applied
    assert run(b, env={**ON, trc.ENV_MIN_CHARS: "500"})[1].applied


# ------------------------------------------------------- the prompt cache must stay warm

CALLS = [("t1", "Read", A, text("a")), ("t2", "Read", B, text("b")), ("t3", "Read", A, text("a")),
         ("t4", "Read", B, text("b")), ("t5", "Read", A, text("a"))]


def serial(msgs):
    return [json.dumps(m, sort_keys=True) for m in msgs]


def test_every_turn_reproduces_the_bytes_the_previous_turn_sent():
    """The client re-sends its original history each turn. If turn k rewrote message m and turn k+1 did
    not, the provider's cached prefix from m on would miss. The rewrite must be append-only."""
    memo, prev, new = trc.RewriteMemo(), None, 0
    for k in range(1, len(CALLS) + 1):
        out, ctx, _ = run(conv(CALLS[:k]), memo=memo)
        cur = serial(out["messages"])
        if prev is not None:
            assert cur[:len(prev)] == prev, f"turn {k} changed bytes turn {k - 1} sent"
        prev, new = cur, new + ctx.n_new
    assert new == 3 and prev[6].count("[Cheaper:") == 1      # t3, t4, t5 were each rewritten once, when new


def test_switching_on_mid_session_changes_no_old_bytes():
    memo = trc.RewriteMemo()
    b = conv(CALLS)                                   # t3 and t4 are already duplicates in OLDER history
    original = serial(b["messages"])
    out, ctx, sink = run(b, memo=memo)
    now = serial(out["messages"])
    assert now[:-1] == original[:-1] and now[-1] != original[-1]
    assert ctx.n_new == 1 and sink.events[0].detail["dups_pre_existing"] == 2


def test_a_restart_forgets_the_memo_and_costs_one_changed_prefix_which_a_kept_memo_does_not():
    memo = trc.RewriteMemo()
    sent3 = serial(run(conv(CALLS[:3]), memo=memo)[0]["messages"])
    after_restart = serial(run(conv(CALLS[:4]), memo=trc.RewriteMemo())[0]["messages"])
    kept = serial(run(conv(CALLS[:4]), memo=memo)[0]["messages"])
    assert after_restart[:len(sent3)] != sent3        # the documented one-time miss
    assert kept[:len(sent3)] == sent3


def test_the_memo_is_per_session_and_bounded():
    memo = trc.RewriteMemo(max_sessions=2, max_ids=3)
    run(conv(CALLS[:3]), memo=memo, session="s1")
    assert memo.applied("s1") == frozenset({"t3"}) and memo.applied("s2") == frozenset()
    memo.add("a", ["1", "2", "3", "4"])
    assert memo.applied("a") == frozenset({"2", "3", "4"})
    memo.add("b", ["x"])
    assert memo.applied("s1") == frozenset()          # the oldest session was evicted


# ------------------------------------------------------------------------------ post_usage


USAGE = {"input_tokens": 10, "output_tokens": 5, "cache_read": 1000, "cache_create_5m": 0,
         "cache_create_1h": 0, "request_id": "r1", "status": 200}


def test_post_usage_records_provider_usage_and_only_an_applied_call_carries_the_estimate():
    out, ctx, sink = run(dup_body())
    trc.post_usage(ctx, USAGE, sink=sink)
    pre, post = sink.events
    assert post.action == "observe" and post.applied
    assert post.observed == {"input_tokens": 10, "output_tokens": 5, "cache_read": 1000,
                             "cache_create_5m": 0, "cache_create_1h": 0}
    assert post.est_tokens_avoided == pre.est_tokens_avoided and post.est_basis == trc.EST_BASIS
    out, ctx, sink = run(dup_body(), env=SHADOW)
    trc.post_usage(ctx, USAGE, sink=sink)
    post = sink.events[-1]
    assert post.est_tokens_avoided is None and post.detail["shadow_est_tokens"] == ctx.est_tokens > 0


def test_post_usage_ignores_a_call_with_nothing_new_and_unusable_usage():
    out, ctx, sink = run(conv([("t1", "Read", A, text("a"))]))
    trc.post_usage(ctx, USAGE, sink=sink)
    out, ctx2, sink2 = run(dup_body())
    trc.post_usage(ctx2, None, sink=sink2)
    trc.post_usage(ctx2, {"input_tokens": True, "output_tokens": "5"}, sink=sink2)
    trc.post_usage(None, USAGE, sink=sink2)
    assert [e.action for e in sink.events] == ["skip:no_duplicates"]
    assert [e.action for e in sink2.events] == ["apply"]


# --------------------------------------------------------------- local-only and latency


def test_the_module_imports_nothing_that_can_reach_a_network_or_a_subprocess():
    tree = ast.parse(Path(trc.__file__).read_text(encoding="utf-8"))
    mods = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module:
            mods.add(n.module.split(".")[0])
    assert mods <= {"__future__", "hashlib", "json", "os", "re", "stat", "threading", "time",
                    "collections", "dataclasses", "typing", "layer_kit"}


def test_a_full_pass_opens_no_socket_and_writes_no_file(monkeypatch, tmp_path):
    def no_net(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(socket, "socket", no_net)
    monkeypatch.setattr(socket, "create_connection", no_net)
    monkeypatch.chdir(tmp_path)
    c, _ = cache()
    c.store("s", "Read", A, "fp", "body", env=ON)
    c.lookup("s", "Read", A, "fp", env=ON)
    run(dup_body())
    run(dup_body(), env=SHADOW)
    assert list(tmp_path.iterdir()) == []


def test_the_gateway_path_never_stats_a_file(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the gateway path stat-ed a file taken from a request body")
    monkeypatch.setattr(trc, "file_fingerprint", boom)
    monkeypatch.setattr(trc, "fingerprint_for", boom)
    here = {"file_path": __file__}
    out, ctx, _ = run(conv([("t1", "Read", here, text("a")), ("t2", "Read", here, text("a"))]))
    assert ctx.applied


def test_the_pass_stays_far_under_the_latency_budget_on_a_large_history():
    calls = [(f"t{i}", "Read", {"file_path": f"/repo/f{i % 60}.py"}, text(f"f{i % 60}", 20000))
             for i in range(300)]
    b = conv(calls)                                   # 300 results of 20 KB = 6 MB, 240 of them repeats
    assert len(json.dumps(b)) > 5_000_000
    times = []
    for _ in range(15):
        sink = lk.MemorySink()
        t0 = time.perf_counter()
        trc.pre_forward(b, env=ON, session="s", sink=sink, memo=trc.RewriteMemo())
        times.append((time.perf_counter() - t0) * 1000.0)
    assert sink.events[0].overhead_ms is not None
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS          # spec section 8; the doc records the measured value
