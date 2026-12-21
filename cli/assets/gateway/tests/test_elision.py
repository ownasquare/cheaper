"""Layer 4, predictive tool-call elision: the SHADOW measurement at the gateway.

The gateway cannot skip a tool call, so what is pinned here is the measurement and its guards:

* A tool that is not on the read-only allowlist is never a candidate, and it invalidates every
  fingerprint before it (the gateway cannot see what a shell changed).
* A repeat with the same result is a correct prediction; a repeat with a different result is a MISS,
  which is the spec's false elision measured without eliding anything.
* Every request replays the whole history, so each tool_use_id is counted once.
* The 5 % trip needs a minimum sample, uses the miss rate, and once tripped it STAYS tripped.
* The state holds digests and counts, never text; a shadow row never changes the request and stores
  `tokens_avoided = 0`.

Mutation check: `scripts/elision_mutation_check.py` breaks each rule on purpose and requires a
named test to go red.
"""

import copy
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import elision  # noqa: E402
import layer_kit as lk  # noqa: E402
from elision import ElisionStore, POINTER_TOKENS  # noqa: E402

ENV = {"CHEAPER_LAYER_ELIDE": "shadow"}
TEXT = "def add(total, v):\n    return total + v\n" * 12     # a known token estimate
TOKENS = lk.est_tokens(len(TEXT))


@pytest.fixture(autouse=True)
def _layer_registered(monkeypatch):
    """`elide` is added to layer_kit.LAYERS by the registration commit; until then (and after) the
    tests see it as registered, so they never depend on which commit they run on."""
    if "elide" not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + ("elide",))


@pytest.fixture()
def st():
    return ElisionStore(salt=b"test-salt-0123456")


OPEN = {"role": "user", "content": "please look at the module and fix the bug"}
NEXT = [{"role": "assistant", "content": [{"type": "text", "text": "done"}]},
        {"role": "user", "content": "now do the next thing"}]


def A(*blocks):
    return {"role": "assistant", "content": list(blocks)}


def U(*blocks):
    return {"role": "user", "content": list(blocks)}


def tu(i, name, inp):
    return {"type": "tool_use", "id": i, "name": name, "input": inp}


def tr(i, content, err=False):
    d = {"type": "tool_result", "tool_use_id": i, "content": content}
    if err:
        d["is_error"] = True
    return d


def call(i, name, inp, content, err=False):
    return [A(tu(i, name, inp)), U(tr(i, content, err))]


def read(i, path="/w/a.py", content=TEXT, err=False):
    return call(i, "Read", {"file_path": path}, content, err)


def body(*parts):
    msgs = [OPEN]
    for p in parts:
        msgs.extend(p if isinstance(p, list) else [p])
    return {"model": "claude-x", "messages": msgs}


def tool(st, name="Read"):
    return st.snapshot()["tools"][name]


# --------------------------------------------------------------------------- the allowlist


def test_allowlist_is_the_read_only_tools_and_nothing_else():
    assert elision.READ_ONLY_ALLOWLIST == frozenset({"Read", "Glob", "Grep"})
    for t in ("Bash", "Edit", "Write", "NotebookEdit", "Task", "WebFetch", "WebSearch", "TodoWrite",
              "mcp__any__tool", ""):
        assert t not in elision.READ_ONLY_ALLOWLIST


def test_a_side_effect_tool_is_never_a_candidate(st):
    b = body(call("t1", "Bash", {"command": "ls"}, "same output"),
             call("t2", "Bash", {"command": "ls"}, "same output"))
    st.observe_body(b, session="s")
    snap = st.snapshot()
    assert snap["other_calls"] == {"Bash": 2}
    assert all(t["would_elide"] == 0 and t["strict_same"] == 0 for t in snap["tools"].values())
    key = st.conversation_key(b, "s")[0]
    assert st.predict(key, "Bash", {"command": "ls"}) == {"candidate": False, "reason": "not_allowlisted"}


# --------------------------------------------------------------------------- the outcome


def test_a_repeat_with_the_same_result_is_counted_as_a_correct_prediction(st):
    st.observe_body(body(read("r1"), read("r2")), session="s")
    t = tool(st)
    assert (t["pairs"], t["first"], t["strict_same"], t["strict_changed"]) == (2, 1, 1, 0)
    assert t["would_elide"] == 1 and t["miss_rate"] == 0.0
    assert t["hyp_tokens_if_pointer"] == TOKENS - POINTER_TOKENS > 0
    assert t["intra_same"] == 1


def test_a_changed_result_is_a_miss_and_saves_nothing(st):
    st.observe_body(body(read("r1"), read("r2", content=TEXT + "# edited outside the session\n")),
                    session="s")
    t = tool(st)
    assert t["strict_changed"] == 1 and t["strict_same"] == 0
    assert t["would_elide"] == 1                       # it WOULD have elided, and been wrong
    assert t["hyp_tokens_if_pointer"] == 0 and t["miss_tokens"] > 0
    assert t["miss_rate"] == 1.0


def test_different_inputs_are_different_calls(st):
    st.observe_body(body(read("r1", path="/w/a.py"), read("r2", path="/w/b.py")), session="s")
    t = tool(st)
    assert t["first"] == 2 and t["strict_same"] == t["strict_changed"] == 0


def test_a_string_result_and_the_same_text_as_blocks_are_the_same_result(st):
    blocks = [{"type": "text", "text": TEXT, "cache_control": {"type": "ephemeral"}}]
    st.observe_body(body(read("r1"), read("r2", content=blocks)), session="s")
    assert tool(st)["strict_same"] == 1


def test_cache_control_markers_do_not_change_what_a_result_is(st):
    img = {"type": "image", "source": {"type": "base64", "data": "AAAA"}}
    plain = [{"type": "text", "text": TEXT}, img]
    marked = [{"type": "text", "text": TEXT, "cache_control": {"type": "ephemeral"}}, img]
    st.observe_body(body(read("r1", content=plain), read("r2", content=marked)), session="s")
    assert tool(st)["strict_same"] == 1 and tool(st)["strict_changed"] == 0


def test_an_error_result_is_never_stored_and_voids_the_last_good_one(st):
    st.observe_body(body(read("r1"), read("r2", content="boom", err=True), read("r3")), session="s")
    t = tool(st)
    assert t["errors"] == 1
    assert t["first"] == 2 and t["strict_same"] == 0     # r3 had no prior: the error voided r1


def test_intra_and_cross_turn_repeats_are_told_apart(st):
    st.observe_body(body(read("r1"), read("r2"), NEXT, read("r3")), session="s")
    t = tool(st)
    assert t["intra_same"] == 1 and t["cross_same"] == 1 and t["strict_same"] == 2


# --------------------------------------------------------------------------- invalidation


def test_any_other_tool_invalidates_every_earlier_fingerprint(st):
    st.observe_body(body(read("r1"), call("b1", "Bash", {"command": "sed -i s/a/b/ x"}, "ok"),
                         read("r2")), session="s")
    t = tool(st)
    assert t["strict_same"] == 0 and t["stale_same"] == 1 and t["would_elide"] == 0


def test_a_read_issued_beside_another_tool_is_skipped_and_not_stored(st):
    mixed = [A(tu("r1", "Read", {"file_path": "/w/a.py"}), tu("b1", "Bash", {"command": "make"})),
             U(tr("r1", TEXT), tr("b1", "built"))]
    st.observe_body(body(mixed, read("r2")), session="s")
    t = tool(st)
    assert t["same_turn_mutator"] == 1
    assert t["first"] == 1 and t["strict_same"] == 0     # the skipped read left nothing to match


# --------------------------------------------------------------------------- replay


def test_the_same_history_sent_twice_is_counted_once(st):
    b = body(read("r1"), read("r2"))
    assert st.observe_body(b, session="s") is not None
    before = json.dumps(st.snapshot(), sort_keys=True)
    assert st.observe_body(copy.deepcopy(b), session="s") is None      # nothing new
    assert json.dumps(st.snapshot(), sort_keys=True) == before


def test_a_growing_history_counts_only_the_new_pair(st):
    st.observe_body(body(read("r1"), read("r2")), session="s")
    obs = st.observe_body(body(read("r1"), read("r2"), read("r3")), session="s")
    assert obs["new_pairs"] == 1
    t = tool(st)
    assert t["pairs"] == 3 and t["strict_same"] == 2


def test_a_replayed_history_does_not_bump_the_epoch_again(st):
    hist = [read("r1"), call("b1", "Bash", {"command": "x"}, "ok"), read("r2")]
    st.observe_body(body(*hist), session="s")
    st.observe_body(copy.deepcopy(body(*hist)), session="s")
    st.observe_body(body(*hist, read("r3")), session="s")
    assert tool(st)["strict_same"] == 1      # r3 matches r2 (after the Bash); the replays added nothing


# --------------------------------------------------------------------------- the 5 % trip


def repeats(n, misses=0, prefix="f"):
    """`n` distinct files each read twice, the first `misses` of them with a different second
    result: n resolved candidates, `misses` of them wrong."""
    first = [read(f"{prefix}a{i}", path=f"/w/{prefix}{i}.py") for i in range(n)]
    second = [read(f"{prefix}b{i}", path=f"/w/{prefix}{i}.py",
                   content=(TEXT + "# changed\n") if i < misses else TEXT) for i in range(n)]
    return first + second


def test_exactly_five_percent_misses_does_not_trip(st):
    st.observe_body(body(*repeats(20, misses=1)), session="s")        # 1 / 20 = 5.0 %, not above 5 %
    assert tool(st)["resolved"] == 20 and tool(st)["tripped"] is False


def test_more_than_five_percent_misses_trips_the_tool(st):
    st.observe_body(body(*repeats(20, misses=2)), session="s")        # 10 %
    assert tool(st)["tripped"] is True and st.snapshot()["tripped"] == ["Read"]


def test_a_high_rate_below_the_minimum_sample_does_not_trip(st):
    st.observe_body(body(*repeats(elision.MIN_SAMPLE - 1, misses=elision.MIN_SAMPLE - 1)), session="s")
    t = tool(st)
    assert t["miss_rate"] == 1.0 and t["tripped"] is False


def test_a_tripped_tool_stays_tripped_and_stops_being_a_candidate(st):
    st.observe_body(body(*repeats(20, misses=4, prefix="x")), session="s")
    assert tool(st)["tripped"] is True
    would = tool(st)["would_elide"]
    for k in range(3):                                   # a long clean run drags the rate under 5 %
        st.observe_body(body(*repeats(30, prefix=f"y{k}")), session=f"s{k}")
    t = tool(st)
    assert t["miss_rate"] < elision.MAX_MISS_RATE        # the rate recovered ...
    assert t["tripped"] is True                          # ... the latch did not
    assert t["would_elide"] == would and t["suppressed"] > 0
    key = st.conversation_key(body(read("z")), "s0")[0]
    assert st.predict(key, "Read", {"file_path": "/w/y0.py"})["reason"] == "tripped"


def test_a_trip_is_per_tool(st):
    st.observe_body(body(*repeats(20, misses=10)), session="s")
    assert tool(st, "Read")["tripped"] is True and tool(st, "Grep")["tripped"] is False


# --------------------------------------------------------------------------- what is stored


CANARIES = ("CANARY-OPENER-7f3a", "CANARY-INPUT-91bc", "CANARY-RESULT-5d2e", "CANARY-SESSION-0a8f")


def test_the_state_holds_no_text(st):
    msgs = [{"role": "user", "content": CANARIES[0] + " fix it"},
            *call("t1", "Read", {"file_path": "/w/" + CANARIES[1]}, CANARIES[2] * 40),
            *call("t2", "Read", {"file_path": "/w/" + CANARIES[1]}, CANARIES[2] * 40),
            *call("t3", "mcp__srv__x", {"q": CANARIES[1]}, CANARIES[2])]
    obs = st.observe_body({"model": "m", "messages": msgs}, session=CANARIES[3])
    detail = json.dumps(elision._row_detail(obs))
    state = repr([(k, list(v.seen), list(v.fp.items())) for k, v in st.convs.items()])
    dumps = state + json.dumps(st.snapshot()) + detail + repr(st.other)
    for c in CANARIES:
        assert c not in dumps, c
    assert not re.search(r"\b[0-9a-f]{16}\b", detail)       # no digest leaves the process in a row


def test_a_tool_name_is_kept_only_as_a_bounded_safe_label(st):
    st.observe_body(body(call("t1", "mcp__a b/c\n" + "x" * 500, {}, "r")), session="s")
    (name,) = st.snapshot()["other_calls"]
    assert len(name) <= elision.MAX_NAME_CHARS and re.fullmatch(r"[A-Za-z0-9_.:\-]+", name)


def test_the_digests_depend_on_a_per_process_salt():
    a, b = ElisionStore(salt=b"a" * 16), ElisionStore(salt=b"b" * 16)
    assert a.conversation_key(body(), "s")[0] != b.conversation_key(body(), "s")[0]
    assert ElisionStore().salt != ElisionStore().salt


# --------------------------------------------------------------------------- naming a conversation


def test_the_same_opener_under_two_sessions_is_two_conversations(st):
    st.observe_body(body(read("r1")), session="s1")
    st.observe_body(body(read("r2")), session="s2")
    assert tool(st)["first"] == 2 and tool(st)["strict_same"] == 0


def test_two_openers_never_share_fingerprints(st):
    b2 = body(read("r2"))
    b2["messages"][0] = {"role": "user", "content": "a completely different request"}
    st.observe_body(body(read("r1")), session="")
    st.observe_body(b2, session="")
    assert tool(st)["first"] == 2


def test_no_session_id_falls_back_to_the_opener_and_says_so(st):
    assert st.observe_body(body(read("r1")), session="")["keyed"] == "opener"
    assert st.observe_body(body(read("r1")), session="abc")["keyed"] == "session"


def test_a_body_with_no_human_text_is_not_observed(st):
    assert st.observe_body({"messages": [U(tr("t", "x"))]}, session="s") is None
    assert st.observe_body({"messages": []}, session="s") is None


# --------------------------------------------------------------------------- bounded memory


def test_conversations_are_bounded(st, monkeypatch):
    monkeypatch.setattr(elision, "MAX_CONVS", 3)
    for i in range(6):
        st.observe_body(body(read(f"r{i}")), session=f"s{i}")
    assert len(st.convs) == 3


def test_fingerprints_and_seen_ids_are_bounded(st, monkeypatch):
    monkeypatch.setattr(elision, "MAX_FINGERPRINTS", 5)
    monkeypatch.setattr(elision, "MAX_SEEN_IDS", 7)
    st.observe_body(body(*[read(f"r{i}", path=f"/w/{i}") for i in range(12)]), session="s")
    (conv,) = st.convs.values()
    assert len(conv.fp) <= 5 and len(conv.seen) <= 7


def test_distinct_tool_names_are_bounded(st, monkeypatch):
    monkeypatch.setattr(elision, "MAX_TOOL_NAMES", 3)
    st.observe_body(body(*[call(f"t{i}", f"tool{i}", {}, "r") for i in range(8)]), session="s")
    other = st.snapshot()["other_calls"]
    assert len(other) == 4 and other["(other)"] == 5

# <<CONT>>
