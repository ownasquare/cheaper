"""incremental_inject: the size gate, atomic and pass-through rules, the kill switch and shadow mode.

These tests drive `pre_forward` with request bodies built the way a client sends them: an
append-only transcript, parsed fresh each call. The last section drives the layer through the REAL
generic stage (`more_layers.apply_more`), which is the only caller: `app.py` has no call of its own."""

import copy
import json

import incremental_inject as it
import layer_kit as lk
import more_layers as ml
import pytest
from layer_fixtures import blk

ARROW = "\u2192"
ON = {"CHEAPER_LAYER_INCREMENTAL_INJECT": "on"}
SHADOW = {"CHEAPER_LAYER_INCREMENTAL_INJECT": "shadow"}
THRESH_CHARS = 7996          # tokens_of(7996) == 2000: the first size that qualifies


def numbered(chars, start=1):
    """A numbered read of exactly `chars` characters, with a few definitions to outline."""
    out, n, total = [], start, 0
    while total < chars:
        ln = "%6d%s%s" % (n, ARROW, ("def func_%d(x):" % n) if n % 25 == 0 else "value_%d = compute(%d)  # filler" % (n, n))
        out.append(ln)
        total += len(ln) + 1
        n += 1
    return "\n".join(out)[:chars]


class Convo:
    """The transcript a client resends: every call extends the one before it."""

    def __init__(self):
        self.msgs = [{"role": "user", "content": [blk("please look at the code")]}]

    def call(self, tid, name, inp):
        self.msgs.append({"role": "assistant", "content": [
            blk("ok"), {"type": "tool_use", "id": tid, "name": name, "input": inp}]})

    def answer(self, tid, content, **kw):
        self.msgs.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tid, "content": content, **kw}]})

    def read(self, tid, path, chars, **inp):
        self.call(tid, "Read", {"file_path": path, **inp})
        self.answer(tid, numbered(chars))
        return self

    def body(self):
        # a fresh parse, as the gateway gets it: no shared objects with an earlier request
        return json.loads(json.dumps({"model": "claude-sonnet-5-5", "max_tokens": 1024,
                                      "messages": self.msgs}))


@pytest.fixture()
def st(monkeypatch):
    s = it.State()
    monkeypatch.setattr(it, "_STATE", s)       # the generic stage uses `default_state()`
    return s


def run(c, st, env=ON, session="s", sink=None, headers=None, prime=True):
    """One request. A real session's FIRST request has no tool result, and a session whose first
    request already carries one is exempt on purpose, so `prime` sends that opening request first."""
    if prime and session and session not in st.ledgers and it.mode(headers, env) != "off":
        it.pre_forward({"model": "claude-sonnet-5-5", "max_tokens": 1024, "messages": c.msgs[:1]},
                       headers=headers, session=session, env=env, state=st)
    body = c.body()
    out, ctx = it.pre_forward(body, headers=headers, session=session, sink=sink, env=env, state=st)
    return body, out, ctx


def one_read(chars, tool="Read", inp=None, **kw):
    c = Convo()
    c.call("t1", tool, inp if inp is not None else {"file_path": "/src/app.py"})
    c.answer("t1", numbered(chars), **kw)
    return c


def test_the_two_thousand_token_boundary_is_exact():
    assert it.tokens_of(THRESH_CHARS) == 2000 and it.tokens_of(THRESH_CHARS - 1) == 1999
    for chars, condensed in ((THRESH_CHARS - 1, False), (THRESH_CHARS, True)):
        st = it.State()
        body, out, ctx = run(one_read(chars), st)
        assert (out is not body) == condensed, chars
        assert st.counters["reason.condensed" if condensed else "reason.under_threshold"] == 1


def test_a_custom_threshold_is_honoured_and_a_bad_one_falls_back():
    assert it.config_from_env({it.ENV_MIN_TOKENS: "500"}).min_tokens == 500
    for bad in ("0", "-5", "abc", "", "99999999999"):
        assert it.config_from_env({it.ENV_MIN_TOKENS: bad}).min_tokens == it.MIN_TOKENS, bad
    st = it.State()
    body, out, _ = run(one_read(3000), st, env={**ON, it.ENV_MIN_TOKENS: "500"})
    assert out is not body


@pytest.mark.parametrize("tool", sorted(it.DEFAULT_ATOMIC))
def test_atomic_tools_are_never_condensed(tool, st):
    body, out, ctx = run(one_read(40000, tool=tool, inp={"file_path": "/a.py"}), st)
    assert out is body and ctx is None
    assert st.counters["reason.atomic"] == 1


def test_a_tool_can_be_marked_atomic_by_configuration(st):
    env = {**ON, it.ENV_ATOMIC: " Read , Other "}
    assert {"Read", "Other"} <= it.config_from_env(env).atomic
    body, out, _ = run(one_read(40000), st, env=env)
    assert out is body and st.counters["reason.atomic"] == 1


@pytest.mark.parametrize("name,build,reason", [
    ("is_error", lambda: one_read(40000, is_error=True), "error_result"),
    ("bash has no route", lambda: one_read(40000, tool="Bash", inp={"command": "ls -R"}), "no_route"),
    ("mcp tool", lambda: one_read(40000, tool="mcp__x__y", inp={"q": "z"}), "no_route"),
    ("no path to name the source", lambda: one_read(40000, inp={}), "no_route_input"),
    ("path is not a string", lambda: one_read(40000, inp={"file_path": 7}), "no_route_input"),
])
def test_results_that_must_be_seen_whole_pass_through(name, build, reason, st):
    body, out, ctx = run(build(), st)
    assert out is body and ctx is None, name
    assert st.counters["reason." + reason] == 1, (name, dict(st.counters))


def test_an_image_block_and_an_orphan_result_pass_through(st):
    c = Convo()
    c.call("t1", "Read", {"file_path": "/a.png"})
    c.answer("t1", [blk(numbered(40000)), {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AA=="}}])
    body, out, _ = run(c, st)
    assert out is body and st.counters["reason.non_text"] == 1
    orphan = Convo()
    orphan.answer("nope", numbered(40000))             # no tool_use in the history names it
    st2 = it.State()
    body, out, _ = run(orphan, st2)
    assert out is body and st2.counters["reason.no_tool_use"] == 1


def test_only_restricts_the_tools_to_the_named_ones(st):
    body, out, _ = run(one_read(40000), st, env={**ON, it.ENV_ONLY: "Grep"})
    assert out is body and st.counters["reason.no_route"] == 1


@pytest.mark.parametrize("env,hdr,expect", [
    ({}, None, "off"),
    (ON, None, "on"),
    (SHADOW, None, "shadow"),
    ({"CHEAPER_LAYER_INCREMENTAL_INJECT": "yes"}, None, "off"),      # a typo is never `on`
    ({"CHEAPER_LAYER_INCREMENTAL_INJECT": " ON "}, None, "on"),
    ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None, "off"),
    (ON, {"x-cheaper-layers-off": "incremental_inject"}, "off"),
    (ON, {"X-Cheaper-Layers-Off": "ALL"}, "off"),
    (ON, {"x-cheaper-layers-off": "hoist,delta"}, "on"),
])
def test_the_kill_switch(env, hdr, expect):
    assert it.mode(hdr, env) == expect


def test_the_mode_rules_are_layer_kits_rules_for_every_registered_layer():
    for name in lk.LAYERS:
        for val in (None, "off", "shadow", "on", "yes", "ON ", " shadow", "1"):
            for dis in (None, "1", "0", "true"):
                for hdr in (None, {"x-cheaper-layers-off": "all"}, {"x-cheaper-layers-off": name},
                            {"x-cheaper-layers-off": "other"}):
                    env = {}
                    if val is not None:
                        env[lk.ENV_PREFIX + name.upper()] = val
                    if dis is not None:
                        env[lk.ENV_DISABLE_ALL] = dis
                    assert it._mode_for(name, hdr, env) == lk.layer_mode(name, hdr, env), (name, val, dis, hdr)


def test_off_is_a_true_noop(st):
    sink = lk.MemorySink()
    body, out, ctx = run(one_read(40000), st, env={}, sink=sink)
    assert out is body and ctx is None and not st.ledgers and not st.counters and not sink.events


def test_shadow_decides_but_never_changes_the_request(st):
    sink = lk.MemorySink()
    body, out, ctx = run(one_read(40000), st, env=SHADOW, sink=sink)
    before = copy.deepcopy(body)
    assert out is body and body == before and ctx is not None
    e = st.ledgers["s"].entries["t1"]
    assert e.manifested and e.sent_manifest is False
    ev = sink.by_layer(it.LAYER)[-1]
    assert ev.action == "shadow" and not ev.applied and ev.mode == "shadow"
    assert ev.est_tokens_avoided and ev.est_tokens_avoided > 0 and ev.est_basis
    assert not st.cache.stats()["entries"], "shadow must not fill the result cache"


def test_a_non_anthropic_family_or_a_non_dict_body_is_untouched(st):
    for fam in ("openai", "google"):
        b = one_read(40000).body()
        out, h, done = ml.apply_more(b, {"h": 1}, req_headers={}, session="s", model="m",
                                     record_event=lambda *a, **k: 1, family=fam, env=ON)
        assert out is b and h == {"h": 1} and done is ml._noop
    for junk in (None, [], "x", 5):
        out, h, done = ml.apply_more(junk, {}, req_headers={}, session="s", model="m",
                                     record_event=lambda *a, **k: 1, env=ON)
        assert out is junk and done is ml._noop
    assert it.pre_forward(one_read(40000).body(), provider="openai", env=ON, state=st)[1] is None


def test_no_session_context_management_and_bad_shape_skip(st):
    body, out, _ = run(one_read(40000), st, session="")
    assert out is body and st.counters["request.skip:no_session"] == 1
    b = one_read(40000).body()
    b["context_management"] = {"edits": []}
    out, ctx = it.pre_forward(b, session="s", env=ON, state=st)
    assert out is b and ctx is None and st.counters["request.skip:context_management"] == 1
    out, ctx = it.pre_forward({"model": "m"}, session="s", env=ON, state=st)
    assert ctx is None


# ----------------------------------------------------------------------- what a condensed block is


def test_a_condensed_block_keeps_its_id_flags_and_cache_marker_and_shares_the_rest(st):
    c = Convo()
    c.call("t1", "Read", {"file_path": "/src/app.py"})
    c.answer("t1", numbered(40000), cache_control={"type": "ephemeral"})
    body, out, ctx = run(c, st)
    before = copy.deepcopy(body)
    out_blk = out["messages"][2]["content"][0]
    assert out_blk["type"] == "tool_result" and out_blk["tool_use_id"] == "t1"
    assert out_blk["cache_control"] == {"type": "ephemeral"}
    assert isinstance(out_blk["content"], str) and out_blk["content"].startswith("[cheaper: Read result condensed")
    assert len(out_blk["content"]) < 0.05 * 40000
    assert out is not body and body == before, "the caller's own body must not be edited"
    assert out["messages"][0] is body["messages"][0] and out["messages"][1] is body["messages"][1]
    assert {k: v for k, v in out.items() if k != "messages"} == {k: v for k, v in body.items() if k != "messages"}
    assert ctx is not None and ctx.plan.applied and ctx.plan.first[0].manifested


def test_list_content_comes_back_as_one_text_block(st):
    c = Convo()
    c.call("t1", "Read", {"file_path": "/src/app.py"})
    c.answer("t1", [blk(numbered(20000)), blk(numbered(20000, start=900))])
    body, out, _ = run(c, st)
    got = out["messages"][2]["content"][0]["content"]
    assert isinstance(got, list) and len(got) == 1 and got[0]["type"] == "text"
    assert got[0]["text"].startswith("[cheaper: Read result condensed")


def manifest(text, tool="Read", source="Read of /src/app.py"):
    return it.build_manifest(text, tool=tool, route=it.ROUTES[tool], source=source, fp=it.fingerprint(text))


def test_the_read_manifest_names_the_source_the_size_an_outline_and_how_to_get_more():
    t = numbered(40000)
    m = manifest(t)
    assert "/src/app.py" in m and it.fingerprint(t)[:12] in m
    assert "L25 def func_25(x):" in m, "the outline carries the file's own line numbers"
    assert "lines 1-" in m
    assert "offset" in m and "limit" in m and "not condensed again" in m
    assert len(m) <= it.MANIFEST_MAX_CHARS
    assert it.tokens_of(len(m)) * 10 < it.tokens_of(len(t))


def test_shapes_are_told_apart():
    assert it.classify_shape(numbered(5000)) == "read_numbered"
    assert it.classify_shape(json.dumps({"a": [1, 2, 3], "b": {"c": 1}})) == "json"
    assert it.classify_shape("\n".join("src/mod_%d.py:%d:    call_site(x)" % (i % 5, i) for i in range(100))) == "search_hits"
    assert it.classify_shape("\n".join("src/pkg/file_%d.py" % i for i in range(50))) == "paths"
    assert it.classify_shape("line one\nline two with words\nline three") == "lines"
    assert it.classify_shape("single") == "text" and it.classify_shape("") == "text"


def test_a_search_manifest_counts_hits_and_names_the_busiest_files_first():
    hits = "\n".join(["src/a.py:%d:    call_site(x)" % i for i in range(60)] +
                     ["src/b.py:%d:    call_site(y)" % i for i in range(40)])
    m = it.build_manifest(hits, tool="Grep", route=it.ROUTES["Grep"], source="Grep for call_site", fp=it.fingerprint(hits))
    assert "100 matches in 2 files" in m
    assert m.index("src/a.py (60)") < m.index("src/b.py (40)")
    assert "narrower" in m and "not condensed again" in m


def test_json_and_path_manifests_summarise_structure_not_content():
    obj = json.dumps({"items": list(range(500)), "meta": {"a": 1, "b": 2}, "name": "x"})
    m = it.build_manifest(obj, tool="Read", route=it.ROUTES["Read"], source="Read of /d.json", fp=it.fingerprint(obj))
    assert "JSON object, 3 keys" in m and "items:array[500]" in m and "meta:object{2}" in m
    paths = "\n".join("src/pkg/file_%d.py" % i for i in range(500))
    m = it.build_manifest(paths, tool="Grep", route=it.ROUTES["Grep"], source="Grep for x", fp=it.fingerprint(paths))
    assert "500 paths" in m and "file_0.py" in m and "file_499.py" not in m


def test_a_manifest_is_a_pure_function_of_its_inputs_and_is_bounded():
    t = numbered(60000)
    assert manifest(t) == manifest(t)
    assert manifest(t) != manifest(t + "x")                       # the fingerprint is in it
    wide = "\n".join("%6d%sdef f%d(): %s" % (i, ARROW, i, "x" * 400) for i in range(1, 400))
    assert len(manifest(wide)) <= it.MANIFEST_MAX_CHARS
    # the clips keep a real manifest well under the cap; the cap itself is for a caller that passes
    # an enormous source label, and it must still hold
    huge = manifest(t, source="Read of " + "x" * 5000)
    assert len(huge) == it.MANIFEST_MAX_CHARS and huge.endswith("\u2026")


def test_an_unnumbered_result_still_gets_a_manifest():
    t = "\n".join("line %d of some free text output" % i for i in range(3000))
    m = manifest(t)
    assert "First line: line 0" in m and "Last line: line 2999" in m and "3000 lines" in m


# ------------------------------------------------------------- the prefix must not move between turns


def grow(st, sizes, env=ON, session="s", sink=None):
    """A session of one Read per turn. Returns what each request sent, as JSON text."""
    c = Convo()
    sent = []
    run(c, st, env=env, session=session)                      # the opening request
    for i, chars in enumerate(sizes):
        c.read("t%d" % i, "/src/f%d.py" % i, chars)
        body, out, ctx = run(c, st, env=env, session=session, sink=sink)
        sent.append(json.dumps(out["messages"], sort_keys=True))
    return c, sent


def test_the_outgoing_history_is_identical_on_every_later_turn_so_the_cached_prefix_never_moves(st):
    c, sent = grow(st, (40000, 3000, 20000, 9000, 60000, 500, 12000))
    for i in range(1, len(sent)):
        prev, now = json.loads(sent[i - 1]), json.loads(sent[i])
        assert now[:len(prev)] == prev, "turn %d changed bytes the provider had already cached" % i
    assert st.counters["prefix_flip"] == 0
    e = st.ledgers["s"].entries
    assert [e["t%d" % i].manifested for i in range(7)] == [True, False, True, True, True, False, True]
    assert st.counters["reason.under_threshold"] == 2


def test_replaying_the_same_request_gives_the_same_bytes_and_counts_resent_not_first(st):
    c, _ = grow(st, (40000, 20000))
    a = json.dumps(run(c, st)[1]["messages"], sort_keys=True)
    ctx = run(c, st)[2]
    b = json.dumps(run(c, st)[1]["messages"], sort_keys=True)
    assert a == b
    assert len(ctx.plan.first) == 0 and len(ctx.plan.resent) == 2


# ----------------------------------------------------- follow-ups: a miss, a slice, and the 10 % rule


def many(st, n, sink=None, session="s", env=ON):
    """A session that has been shown `n` condensed reads, one file each."""
    c = Convo()
    run(c, st, sink=sink, session=session, env=env)
    for i in range(n):
        c.read("t%d" % i, "/src/f%d.py" % i, 20000)
        run(c, st, sink=sink, session=session, env=env)
    return c


def test_a_full_reread_after_the_manifest_is_a_logged_miss_and_is_never_condensed_again(st):
    sink = lk.MemorySink()
    c = many(st, 1, sink)
    c.read("t1", "/src/f0.py", 20000)                      # the model asks for the whole file
    body, out, ctx = run(c, st, sink=sink)
    assert [e.action for e in sink.by_layer(it.LAYER)].count("miss") == 1
    assert out["messages"][-1]["content"][0]["content"] == numbered(20000), "the full answer must come back whole"
    assert out["messages"][2]["content"][0]["content"].startswith("[cheaper"), "the earlier one stays condensed"
    assert st.health.snapshot()["Read"]["misses"] == 1 and len(ctx.plan.misses) == 1
    c.read("t2", "/src/f0.py", 20000)                      # and again: still whole, never a loop
    body, out, _ = run(c, st, sink=sink)
    assert out["messages"][-1]["content"][0]["content"] == numbered(20000)


def test_a_narrowed_fetch_is_a_slice_not_a_miss_and_is_not_condensed_either(st):
    c = many(st, 1)
    c.call("t1", "Read", {"file_path": "/src/f0.py", "offset": 100, "limit": 400})
    c.answer("t1", numbered(30000, start=100))             # over the threshold, and still passes whole
    body, out, ctx = run(c, st)
    snap = st.health.snapshot()["Read"]
    assert snap["slices"] == 1 and snap["misses"] == 0 and len(ctx.plan.slices) == 1 and not ctx.plan.misses
    assert out["messages"][-1]["content"][0]["content"] == numbered(30000, start=100)


def test_the_tool_disables_itself_only_ABOVE_ten_percent_of_at_least_twenty_manifests(st):
    sink = lk.MemorySink()
    c = many(st, 20, sink)
    for i in (0, 1):                                       # 2 of 20 = 10.0 %: not above the limit
        c.read("r%d" % i, "/src/f%d.py" % i, 20000)
        run(c, st, sink=sink)
    snap = st.health.snapshot()["Read"]
    assert (snap["manifests"], snap["misses"], snap["miss_rate"], snap["disabled"]) == (20, 2, 0.1, None)
    c.read("r2", "/src/f2.py", 20000)                      # 3 of 20 = 15 %
    run(c, st, sink=sink)
    snap = st.health.snapshot()["Read"]
    assert snap["disabled"] and snap["disabled"]["miss_rate"] == 0.15
    assert [e.action for e in sink.by_layer(it.LAYER)].count("disable") == 1
    c.read("new", "/src/new.py", 40000)                    # a fresh big read now goes through whole
    body, out, _ = run(c, st, sink=sink)
    assert out["messages"][-1]["content"][0]["content"] == numbered(40000)
    assert st.counters["reason.tool_disabled"] == 1
    other = Convo()
    run(other, st, session="o")
    other.read("x", "/src/x.py", 40000)
    body, out, _ = run(other, st, session="o")
    assert out is body, "the tool is off for every session, not just the one that missed"


def test_the_other_tools_keep_working_when_one_is_disabled(st):
    st.health.disabled["Read"] = {"miss_rate": 0.5, "n": 20}
    c = Convo()
    run(c, st)
    c.call("g1", "Grep", {"pattern": "call_site"})
    c.answer("g1", "\n".join("src/a.py:%d:    call_site(x)" % i for i in range(800)))
    body, out, _ = run(c, st)
    assert out is not body and out["messages"][2]["content"][0]["content"].startswith("[cheaper: Grep")


def test_fewer_than_twenty_manifests_never_disable_however_many_misses(st):
    c = many(st, 19)
    for i in range(19):
        c.read("r%d" % i, "/src/f%d.py" % i, 20000)
        run(c, st)
    snap = st.health.snapshot()["Read"]
    assert snap["misses"] == 19 and snap["manifests"] == 19 and snap["disabled"] is None


def test_the_limit_and_the_sample_floor_are_configurable_and_bad_values_fall_back():
    cfg = it.config_from_env({it.ENV_MISS_LIMIT: "0.25", it.ENV_MIN_SAMPLES: "4"})
    assert (cfg.miss_limit, cfg.min_samples) == (0.25, 4)
    for bad in ("x", "-1", "2", ""):
        assert it.config_from_env({it.ENV_MISS_LIMIT: bad}).miss_limit == it.MISS_LIMIT, bad
    for bad in ("x", "0", "-3", ""):
        assert it.config_from_env({it.ENV_MIN_SAMPLES: bad}).min_samples == it.MIN_SAMPLES, bad
    h = it.Health()
    outs = [h.register("Read", cfg) for _ in range(4)]
    assert h.note_miss("Read", outs[0], cfg) is False        # 1 of 4 = 25 %: not above
    assert h.note_miss("Read", outs[1], cfg) is True         # 2 of 4 = 50 %
    assert h.note_miss("Read", outs[2], cfg) is False, "only the call that crosses the limit reports it"


def test_old_misses_roll_out_of_the_window_and_reset_clears_a_tool():
    cfg = it.Config(window=5, min_samples=5, miss_limit=0.5)
    h = it.Health()
    outs = [h.register("Read", cfg) for _ in range(5)]
    h.note_miss("Read", outs[0], cfg)
    assert h.snapshot()["Read"]["misses"] == 1
    for _ in range(5):
        h.register("Read", cfg)
    assert h.snapshot()["Read"]["misses"] == 0 and h.snapshot()["Read"]["manifests"] == 5
    h.disabled["Read"] = {"x": 1}
    assert not h.allowed("Read")
    h.reset("Read")
    assert h.allowed("Read") and "Read" not in h.snapshot()


def test_shadow_counts_repeat_fetches_but_never_logs_a_miss_or_disables(st):
    sink = lk.MemorySink()
    c = Convo()
    run(c, st, env=SHADOW, sink=sink)
    c.read("t0", "/src/a.py", 40000)
    run(c, st, env=SHADOW, sink=sink)
    c.read("t1", "/src/a.py", 40000)
    body, out, ctx = run(c, st, env=SHADOW, sink=sink)
    assert out is body
    snap = st.health.snapshot()["Read"]
    assert snap["shadow"] == {"repeat_fetch": 1} and snap["misses"] == 0 and snap["manifests"] == 0
    assert not [e for e in sink.events if e.action in ("miss", "disable")]


# ------------------------------------------------------------------- when a session is left alone


def test_a_session_whose_first_request_already_has_results_is_exempt_for_good(st):
    c = one_read(40000)
    body, out, _ = run(c, st, prime=False)                 # a resumed session: the gateway missed its start
    assert out is body and st.ledgers["s"].exempt == "session_predates_layer"
    c.read("t2", "/src/b.py", 40000)
    body, out, _ = run(c, st, prime=False)
    assert out is body and st.counters["request.skip:exempt"] == 2


def test_a_gateway_restart_ends_the_layer_for_a_running_session_it_does_not_half_apply_it(st):
    c, _ = grow(st, (40000, 40000))
    fresh = it.State()                                     # the ledger is gone, the history is not
    c.read("t9", "/src/z.py", 40000)
    body, out, _ = run(c, fresh, prime=False)
    assert out is body and fresh.ledgers["s"].exempt == "session_predates_layer"


def test_a_session_that_started_in_shadow_never_becomes_on(st):
    c = Convo()
    run(c, st, env=SHADOW)
    c.read("t0", "/src/a.py", 40000)
    body, out, ctx = run(c, st, env=ON)
    assert out is body and not ctx.plan.applied
    assert ctx.plan.note == "session_started_in_shadow" and st.ledgers["s"].started_mode == "shadow"


def test_a_session_that_is_switched_to_shadow_counts_the_flip_and_changes_nothing(st):
    c, _ = grow(st, (40000, 40000))
    c.read("t9", "/src/z.py", 40000)
    body, out, ctx = run(c, st, env=SHADOW)
    assert out is body
    assert st.counters["prefix_flip"] == 2, "two results went out condensed before and go out whole now"


def test_a_request_that_skipped_the_layer_leaves_a_hole_and_the_session_stands_down(st):
    c, _ = grow(st, (40000, 40000))
    c.read("t5", "/src/y.py", 40000)
    body, out, _ = run(c, st, headers={"x-cheaper-layers-off": "incremental_inject"})
    assert out is body and "t5" not in st.ledgers["s"].entries
    c.read("t6", "/src/x.py", 40000)
    body, out, _ = run(c, st)
    assert out is body and st.ledgers["s"].exempt == "history_not_seen"


def test_a_result_that_changes_under_the_same_id_stands_the_session_down(st):
    c, _ = grow(st, (40000, 40000))
    c.msgs[2]["content"][0]["content"] = numbered(40000, start=7)
    body, out, _ = run(c, st)
    assert out is body and st.ledgers["s"].exempt == "result_changed"
    assert st.counters["request.skip:exempt"] == 1


def test_thinking_requested_or_present_in_history_stands_the_layer_down_before_any_state(st):
    c = one_read(40000)
    b = c.body()
    b["thinking"] = {"type": "enabled", "budget_tokens": 2048}
    out, ctx = it.pre_forward(b, session="s", env=ON, state=st)
    assert out is b and ctx is None and not st.ledgers
    assert st.counters["request.skip:thinking_requested"] == 1
    c2 = Convo()
    c2.msgs.append({"role": "assistant", "content": [{"type": "thinking", "thinking": "hm", "signature": "s"},
                                                      {"type": "tool_use", "id": "t1", "name": "Read",
                                                       "input": {"file_path": "/a.py"}}]})
    c2.answer("t1", numbered(40000))
    b2 = c2.body()
    out, ctx = it.pre_forward(b2, session="s", env=ON, state=st)
    assert out is b2 and ctx is None and not st.ledgers
    assert st.counters["request.skip:thinking_blocks"] == 1


def test_a_disabled_thinking_field_does_not_stand_the_layer_down(st):
    c = Convo()
    run(c, st)
    c.read("t0", "/src/a.py", 40000)
    b = c.body()
    b["thinking"] = {"type": "disabled"}
    out, ctx = it.pre_forward(b, session="s", env=ON, state=st)
    assert out is not b and ctx is not None


def test_a_fault_inside_the_layer_returns_the_callers_own_body(st, monkeypatch):
    c = one_read(40000)
    monkeypatch.setattr(it, "plan_request", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    b = c.body()
    out, ctx = it.pre_forward(b, session="s", env=ON, state=st)
    assert out is b and ctx is None


def test_a_fault_while_deciding_is_counted_and_nothing_is_changed(st, monkeypatch):
    c = Convo()
    run(c, st)
    c.read("t0", "/src/a.py", 40000)
    monkeypatch.setattr(it, "_decide_first", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    body, out, ctx = run(c, st)
    assert out is body and ctx is None and st.counters["error"] == 1


# ---------------------------------------------------------------- the local cache, and what it may not do


def test_the_cache_is_content_keyed_lru_and_bounded_in_bytes_and_entries():
    cache = it.ResultCache(max_bytes=100, max_entries=3)
    a, b, c3, d = "a" * 40, "b" * 40, "c" * 10, "d" * 10
    fa, fb, fc, fd = (it.fingerprint(x) for x in (a, b, c3, d))
    assert cache.put(fa, a) and cache.put(fb, b) and cache.get(fa) == a      # a is now the freshest
    cache.put(fc, c3)
    cache.put(fd, d)                                         # four entries over a limit of three
    assert cache.get(fb) is None and cache.get(fa) == a and cache.stats() == {"entries": 3, "bytes": 60, "evictions": 1}
    assert not cache.put("big", "x" * 101) and cache.get("big") is None
    small = it.ResultCache(max_bytes=50, max_entries=100)
    small.put("1", "x" * 40)
    small.put("2", "y" * 40)
    assert small.get("1") is None and small.get("2") and small.stats()["bytes"] == 40


def test_an_on_session_keeps_the_full_text_and_two_sessions_share_one_entry(st):
    for sess in ("s1", "s2"):
        c = Convo()
        run(c, st, session=sess)
        c.read("t0", "/src/a.py", 40000)
        run(c, st, session=sess)
    fp = st.ledgers["s1"].entries["t0"].fp
    assert fp == st.ledgers["s2"].entries["t0"].fp
    assert st.cache.get(fp) == numbered(40000) and st.cache.stats()["entries"] == 1


def test_the_module_has_no_disk_network_or_process_path():
    import ast
    import pathlib
    tree = ast.parse(pathlib.Path(it.__file__).read_text(encoding="utf-8"))
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert imported <= {"__future__", "hashlib", "json", "re", "threading", "time", "collections",
                        "dataclasses", "typing", "layer_kit"}, imported
    assert len(imported) >= 6, "the scan must have read the imports"
    called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert not called & {"open", "exec", "eval", "compile", "__import__"}
    attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not attrs & {"write_text", "write_bytes", "urlopen", "connect", "system", "Popen", "environ"}
    assert len(attrs) > 20


# --------------------------------------------------------------------------------- the slice extractor


def test_slices_by_lines_chars_json_path_and_grep():
    s = it.extract_slice(numbered(20000), {"lines": [3, 5]})
    assert s.ok and [ln.split(ARROW)[0].strip() for ln in s.text.split("\n")] == ["3", "4", "5"]
    plain = "a\nb\nc\nd"
    assert it.extract_slice(plain, {"lines": [2, 3]}).text == "b\nc"
    assert it.extract_slice(plain, {"chars": [1, 3]}).text == "\nb\n"
    j = json.dumps({"a": {"b": [10, 20, {"c": "x"}]}})
    assert json.loads(it.extract_slice(j, {"json_path": "a.b[2].c"}).text) == "x"
    assert json.loads(it.extract_slice(j, {"json_path": "$.a.b[1]"}).text) == 20
    g = it.extract_slice("one\ntwo\nthree\nfour\nfive", {"grep": "three", "context": 1})
    assert g.ok and g.text == "two\nthree\nfour"


@pytest.mark.parametrize("spec", [
    None, {}, [], "lines", {"lines": [1]}, {"lines": [True, 2]}, {"lines": [0, 2]}, {"lines": [5, 2]},
    {"lines": ["1", "2"]}, {"chars": [-1, 5]}, {"chars": [0, 0]}, {"lines": [1, 2], "chars": [0, 1]},
    {"unknown": 1}, {"json_path": "a b"}, {"json_path": ""}, {"json_path": 5}, {"grep": ""},
    {"grep": "x", "context": 99}, {"grep": "x", "context": True}, {"lines": [1, 2], "context": 1},
])
def test_bad_specs_are_refused_with_a_reason_and_never_raise(spec):
    r = it.extract_slice("a\nb\nc", spec)
    assert not r.ok and r.reason in {"bad_spec", "bad_range"} and r.text == ""


def test_slice_failures_say_why_and_garbage_never_raises():
    assert it.extract_slice("not json", {"json_path": "a"}).reason == "not_json"
    assert it.extract_slice('{"a": 1}', {"json_path": "b"}).reason == "path_missing"
    assert it.extract_slice("[1]", {"json_path": "[3]"}).reason == "path_missing"
    assert it.extract_slice("abc", {"grep": "zzz"}).reason == "no_match"
    for spec in (object(), 1.5, {"lines": [10 ** 30, 10 ** 31]}, {"chars": [10 ** 30, 5]}):
        assert isinstance(it.extract_slice("abc", spec), it.Slice)
    assert it.extract_slice(None, {"lines": [1, 2]}).reason == "bad_spec"


def test_a_slice_is_cut_at_the_token_budget_and_says_so():
    s = it.extract_slice("x" * 50000, {"chars": [0, 50000]}, max_tokens=100)
    assert s.ok and s.truncated and len(s.text) == 400 and s.tokens_est == it.tokens_of(400)
    assert not it.extract_slice("x" * 100, {"chars": [0, 100]}).truncated


def test_serve_slice_reads_the_cache_and_reports_a_miss():
    cache = it.ResultCache()
    t = numbered(5000)
    fp = it.fingerprint(t)
    cache.put(fp, t)
    assert it.serve_slice(cache, fp, {"lines": [1, 2]}).ok
    assert it.serve_slice(cache, "absent", {"lines": [1, 2]}).reason == "cache_miss"


# ---------------------------------------------------------- what is recorded, and what is never claimed

USAGE = {"status": 200, "usage_source": "body", "request_id": "req_1", "input_tokens": 50,
         "output_tokens": 10, "cache_read": 3000, "cache_create_5m": 400, "cache_create_1h": 0}


class Rows:
    def __init__(self):
        self.rows = []

    def __call__(self, layer, **kw):
        self.rows.append((layer, kw))


def req(c, st, rows, env=ON, session="s"):
    """The generic stage, with the session primed the way a real one is. `st` is the module's state."""
    if session not in st.ledgers:
        it.pre_forward({"model": "m", "messages": c.msgs[:1]}, session=session, env=env, state=st)
    return ml.apply_more(c.body(), {"x-api-key": "k"}, req_headers={}, session=session, model="claude-sonnet-5-5",
                         record_event=rows, env=env)


def test_a_first_appearance_writes_one_row_valued_as_input_and_nothing_else(st):
    rows, c = Rows(), Convo()
    req(c, st, rows)
    c.read("t0", "/src/a.py", 40000)
    out, h, done = req(c, st, rows)
    assert h == {"x-api-key": "k"} and done is not ml._noop
    done(USAGE)
    e = st.ledgers["s"].entries["t0"]
    (layer, kw), = rows.rows
    assert layer == it.LAYER and kw["token_class"] == "in_tok" and kw["basis"] == it.BASIS_FIRST == "est_chars_div4_fresh"
    assert kw["tokens_avoided"] == e.est_tokens - e.manifest_tokens > 9000
    assert kw["tokens_spent"] == 0 and kw["request_id"] == "req_1" and kw["session"] == "s"


def test_a_later_request_writes_a_resent_row_under_its_own_layer_name_at_the_read_rate(st):
    rows, c = Rows(), Convo()
    req(c, st, rows)
    c.read("t0", "/src/a.py", 40000)
    req(c, st, rows)
    c.read("t1", "/src/b.py", 40000)
    out, h, done = req(c, st, rows)
    done(USAGE)
    names = [r[0] for r in rows.rows]
    assert names == [it.LAYER, it.LAYER_RESENT] and len(set(names)) == 2, "(request_id, layer) is unique in the table"
    first, resent = rows.rows[0][1], rows.rows[1][1]
    e0 = st.ledgers["s"].entries["t0"]
    assert resent["token_class"] == "cache_read" and resent["basis"] == it.BASIS_RESENT == "est_chars_div4_cache_read"
    assert resent["tokens_avoided"] == e0.est_tokens - e0.manifest_tokens and first["tokens_avoided"] > 0


def test_unreported_usage_writes_nothing_because_unknown_stays_unknown(st):
    rows, c = Rows(), Convo()
    req(c, st, rows)
    c.read("t0", "/src/a.py", 40000)
    out, h, done = req(c, st, rows)
    for bad in ({**USAGE, "usage_source": "estimate"}, {**USAGE, "status": 500}, None, "x"):
        done(bad)
    assert rows.rows == []
    # the stage itself drops an unreported call; the module's own guard drops what reaches it directly
    ctx = it.pre_forward(c.body(), session="s", env=ON, state=st)[1]
    for bad in ({**USAGE, "usage_source": "estimate"}, {**USAGE, "status": 500}, None, "x"):
        it.post_usage(ctx, bad, record_event=rows, model="m")
    assert rows.rows == [] and st.counters["usage_unreported"] >= 4


def test_a_followup_turn_is_recorded_as_spent_its_whole_prompt_and_not_as_a_saving(st):
    rows, c = Rows(), Convo()
    req(c, st, rows)
    c.read("t0", "/src/a.py", 40000)
    req(c, st, rows)
    c.read("t1", "/src/a.py", 40000)                       # the whole file again: a miss
    out, h, done = req(c, st, rows)
    done(USAGE)
    kinds = {r[0]: r[1] for r in rows.rows}
    assert kinds[it.LAYER]["tokens_spent"] == 50 + 3000 + 400 + 0
    assert kinds[it.LAYER]["tokens_avoided"] == 0 and kinds[it.LAYER]["detail"]["misses"] == 1


def test_shadow_rows_carry_zero_avoided_and_the_hypothetical_in_detail(st):
    rows, c = Rows(), Convo()
    req(c, st, rows, env=SHADOW)
    c.read("t0", "/src/a.py", 40000)
    out, h, done = req(c, st, rows, env=SHADOW)
    done(USAGE)
    (layer, kw), = rows.rows
    assert kw["tokens_avoided"] == 0 and kw["tokens_spent"] == 0 and kw["basis"] == it.BASIS_FIRST
    assert kw["detail"]["hypothetical_tokens"] > 9000 and kw["detail"]["mode"] == "shadow"


def test_off_returns_the_shared_noop_and_writes_nothing(st):
    rows = Rows()
    b = one_read(40000).body()
    out, h, done = ml.apply_more(b, {"h": 1}, req_headers={}, session="s", model="m", record_event=rows, env={})
    assert out is b and done is ml._noop
    done(USAGE)
    assert rows.rows == [] and not st.ledgers


def test_an_estimate_event_always_names_its_basis(st):
    sink = lk.MemorySink()
    c = Convo()
    run(c, st, sink=sink)
    c.read("t0", "/src/a.py", 40000)
    run(c, st, sink=sink)
    ev = [e for e in sink.events if e.est_tokens_avoided][0]
    d = ev.to_dict()
    assert d["est_tokens_avoided"] > 0 and d["est_basis"] == "chars_over_4_first_appearance"
    assert isinstance(ev.overhead_ms, float)


# -------------------------------------------------------------------------- latency and concurrency


def test_planning_stays_inside_the_two_hundred_millisecond_budget_on_a_large_history(st):
    c = Convo()
    run(c, st)
    for i in range(150):                                   # a long session: about 1.4 MB of history
        c.read("t%d" % i, "/src/f%d.py" % i, 12000 if i % 3 else 3000)
        run(c, st)
    body = c.body()
    times = []
    for _ in range(30):                                    # the steady state: every result already decided
        with lk.timed() as t:
            out, ctx = it.pre_forward(body, session="s", env=ON, state=st)
        times.append(t.ms)
    assert ctx is not None and len(ctx.plan.resent) == 100 and out is not body
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS, lk.p95(times)
    big = Convo()
    run(big, st, session="big")
    big.read("b", "/src/big.py", 1_000_000)                # one fresh result of about 250k tokens
    b2 = big.body()
    with lk.timed() as t:
        out, ctx = it.pre_forward(b2, session="big", env=ON, state=st)
    assert ctx is not None and ctx.plan.applied and t.ms < lk.LATENCY_BUDGET_MS, t.ms
    assert len(out["messages"][2]["content"][0]["content"]) <= it.MANIFEST_MAX_CHARS


def test_many_threads_on_one_state_neither_raise_nor_double_decide(st):
    import threading
    c = Convo()
    run(c, st)
    c.read("t0", "/src/a.py", 40000)
    errors = []

    def go():
        try:
            for _ in range(20):
                it.pre_forward(c.body(), session="s", env=ON, state=st)
        except Exception as exc:                           # pragma: no cover
            errors.append(exc)

    ts = [threading.Thread(target=go) for _ in range(6)]
    for th in ts:
        th.start()
    for th in ts:
        th.join()
    assert not errors and len(st.ledgers["s"].entries) == 1
    assert st.health.snapshot()["Read"]["manifests"] == 1, "one result is one manifest, however many threads saw it"
