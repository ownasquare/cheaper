"""Phase A learning store: record-only. Deterministic, no network, no app import.

Every database in these tests lives in pytest's tmp_path and is selected by an explicit `env` dict, so
nothing here reads or writes the developer's real ~/.cheaper. Every emptiness assertion has a
non-empty companion: a scan that finds "no text stored" must also show it inspected stored rows.
"""

import json
import os
import sqlite3
import stat
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import learning_store as L  # noqa: E402

SECRET = "zebra-quartz-7731-private-sentence"


def env_for(tmp_path, mode="record"):
    return {L.ENV_MODE: mode, L.ENV_DB: str(tmp_path / "learning.db")}


def msgs(*texts):
    """Alternating user/assistant plain-text conversation ending on a user turn."""
    out = []
    for i, t in enumerate(texts):
        out.append({"role": "user", "content": t})
        if i < len(texts) - 1:
            out.append({"role": "assistant", "content": "ok"})
    return {"model": "claude-opus-5", "messages": out}


def observe(body, env, **kw):
    kw.setdefault("family", "anthropic")
    kw.setdefault("model", "claude-haiku-4-5")
    kw.setdefault("tier", "haiku")
    return L.observe_request(body, env=env, **kw)


# --- configuration: off by default, and off means no file ----------------------------------

@pytest.mark.parametrize("value,expected", [
    (None, "off"), ("", "off"), ("off", "off"), ("record", "record"), ("RECORD", "record"),
    ("  record ", "record"),
    # fail closed: a typo or a truthy-looking value is NOT record
    ("recrod", "off"), ("1", "off"), ("true", "off"), ("on", "off"), ("yes", "off"),
    ("records", "off"),
])
def test_mode_is_record_only_for_the_exact_word(value, expected):
    env = {} if value is None else {L.ENV_MODE: value}
    assert L.mode(env) == expected


def test_off_creates_no_file_and_no_directory(tmp_path):
    env = {L.ENV_MODE: "off", L.ENV_DB: str(tmp_path / "sub" / "learning.db")}
    done = observe(msgs("hello there my friend"), env)
    done({"status": 200})
    assert L.get_store(env) is None
    assert not (tmp_path / "sub").exists(), "off must not even create the parent directory"
    assert os.listdir(tmp_path) == []


def test_unset_mode_creates_nothing(tmp_path):
    env = {L.ENV_DB: str(tmp_path / "learning.db")}
    observe(msgs("hello there my friend"), env)({"status": 200})
    assert not (tmp_path / "learning.db").exists()


# --- turn identity -------------------------------------------------------------------------

def test_turn_index_counts_human_turns_not_tool_echoes():
    body = {"messages": [
        {"role": "user", "content": "first request please"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "x",
                                            "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1",
                                       "content": "out"}]},
        {"role": "assistant", "content": "done"},
        {"role": "user", "content": "second request please"},
    ]}
    f = L.turn_facts(body)
    assert f is not None and f.turn_idx == 1, f


def test_hops_and_tool_errors_are_read_from_the_tail_of_the_turn():
    body = {"messages": [
        {"role": "user", "content": "run the build and fix it"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "a", "name": "b",
                                            "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "a",
                                       "content": "boom", "is_error": True}]},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "c", "name": "b",
                                            "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "c",
                                       "content": "fine"}]},
    ]}
    f = L.turn_facts(body)
    assert f is not None
    assert (f.turn_idx, f.hops, f.tool_errors) == (0, 2, 1)


@pytest.mark.parametrize("body", [
    None, {}, {"messages": "nope"}, {"messages": []}, {"messages": [{"role": "assistant",
                                                                    "content": "hi"}]},
    {"messages": [{"role": "user", "content": "   "}]},
    {"messages": [{"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x"}]}]},
    {"messages": [None, 3, "x"]},
])
def test_a_body_with_no_human_text_has_no_facts(body):
    assert L.turn_facts(body) is None


def test_openai_shape_text_parts_and_tool_role_work():
    body = {"messages": [
        {"role": "user", "content": [{"type": "text", "text": "list the files please"}]},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "1"}]},
        {"role": "tool", "tool_call_id": "1", "content": "a.txt"},
    ]}
    f = L.turn_facts(body)
    assert f is not None and f.turn_idx == 0 and f.hops == 1


def test_conversation_key_is_stable_across_turns_and_does_not_hold_the_text():
    a = L.turn_facts(msgs("Please summarise the quarterly report", "now translate it"))
    b = L.turn_facts(msgs("Please summarise the quarterly report", "something else entirely"))
    c = L.turn_facts(msgs("A different opening message altogether"))
    assert a.conv == b.conv != c.conv
    assert len(a.conv) == 16 and all(ch in "0123456789abcdef" for ch in a.conv)
    assert "summarise" not in a.conv and "report" not in a.conv


def test_the_same_opener_in_two_sessions_does_not_collide_and_the_session_is_not_stored(tmp_path):
    env = env_for(tmp_path)
    a = L.turn_facts(msgs("continue"), session="sess-A")
    b = L.turn_facts(msgs("continue"), session="sess-B")
    a2 = L.turn_facts(msgs("continue", "and then?"), session="sess-A")
    none1 = L.turn_facts(msgs("continue"))
    assert a.conv != b.conv and a.conv == a2.conv
    assert none1.conv != a.conv, "a session-less call must not reuse a keyed conversation"
    observe(msgs("continue"), env, session="sess-A")
    observe(msgs("continue"), env, session="sess-B")
    st = L.get_store(env)
    assert len(st.rows()) == 2, "two sessions, two rows"
    raw = open(tmp_path / "learning.db", "rb").read()
    assert b"sess-A" not in raw and b"sess-B" not in raw


def test_every_install_has_its_own_persistent_salt(tmp_path):
    a = L.LearningStore(str(tmp_path / "a.db"))
    b = L.LearningStore(str(tmp_path / "b.db"))
    assert len(a.salt) == 32 and all(c in "0123456789abcdef" for c in a.salt)
    assert a.salt != b.salt, "two installs must not share a salt"
    again = L.LearningStore(str(tmp_path / "a.db"))
    assert again.salt == a.salt, "reopening must not mint a new salt"
    a.purge(days=0, now=4e9)
    assert L.LearningStore(str(tmp_path / "a.db")).salt == a.salt, "purge must keep the salt"


def test_the_salt_changes_the_conversation_key_between_installs(tmp_path):
    opener = "continue with the migration of the billing tables please"
    ea = {L.ENV_MODE: "record", L.ENV_DB: str(tmp_path / "a.db")}
    eb = {L.ENV_MODE: "record", L.ENV_DB: str(tmp_path / "b.db")}
    observe(msgs(opener), ea)
    observe(msgs(opener), eb)
    ka = L.get_store(ea).rows()[0]["conv"]
    kb = L.get_store(eb).rows()[0]["conv"]
    unsalted = L.turn_facts(msgs(opener)).conv
    assert ka != kb, "the same opener must key differently on two installs"
    assert unsalted not in (ka, kb), "the key must not equal the unsalted dictionary hash"


def test_the_salt_is_stored_in_the_file_and_that_is_documented_not_hidden(tmp_path):
    """Honest limit: the salt sits beside the data it salts, so it stops cross-file matching and
    precomputed tables, NOT someone who holds this very file. The docstring must say so."""
    st = L.LearningStore(str(tmp_path / "a.db"))
    raw = b""
    for suffix in ("", "-wal"):                     # WAL mode keeps recent writes in the sidecar
        pth = str(tmp_path / "a.db") + suffix
        if os.path.exists(pth):
            raw += open(pth, "rb").read()
    assert st.salt.encode() in raw
    assert "DOES NOT" in L.LearningStore._load_salt.__doc__


def test_task_class_comes_from_the_existing_classifier():
    f = L.turn_facts(msgs("summarize this meeting transcript for me"))
    assert f is not None and f.task_class in ("summarize", "default", "unknown", "explain",
                                              "review", "code_fix", "code_gen")


# --- the sketch ----------------------------------------------------------------------------

REQ = "please refactor the payment module so the retry logic lives in one place and add tests"
REQ_AGAIN = "please refactor the payment module so the retry logic lives in one place and add tests"
REQ_TWEAK = "please refactor the payment module so the retry logic lives in one place, add tests too"
UNRELATED = "what is the capital of australia and how many people live there roughly today"


def test_sketch_is_deterministic_and_the_right_size():
    assert L.sketch(REQ) == L.sketch(REQ)
    assert len(L.sketch(REQ)) == 4 * L.SKETCH_K
    assert L.sketch("") == b"\x00" * (4 * L.SKETCH_K)


def test_identical_turns_are_fully_similar_and_unrelated_turns_are_not():
    same = L.similarity(L.sketch(REQ), L.sketch(REQ_AGAIN))
    unrelated = L.similarity(L.sketch(REQ), L.sketch(UNRELATED))
    assert same == 1.0
    assert unrelated is not None and unrelated <= 0.25, unrelated


def test_a_light_edit_stays_much_closer_than_an_unrelated_turn():
    tweak = L.similarity(L.sketch(REQ), L.sketch(REQ_TWEAK))
    unrelated = L.similarity(L.sketch(REQ), L.sketch(UNRELATED))
    assert tweak is not None and unrelated is not None
    assert tweak > unrelated + 0.3, (tweak, unrelated)


def test_similarity_refuses_a_malformed_sketch():
    good = L.sketch(REQ)
    assert L.similarity(good, b"short") is None
    assert L.similarity(None, good) is None
    assert L.similarity(good, "x" * 64) is None


# --- recording -----------------------------------------------------------------------------

def test_a_turn_is_recorded_with_its_arm_and_nothing_derived_from_the_future(tmp_path):
    env = env_for(tmp_path)
    observe(msgs(REQ), env, model="claude-haiku-4-5", tier="haiku", effort="high")
    rows = L.get_store(env).rows()
    assert len(rows) == 1
    r = rows[0]
    assert (r["family"], r["model"], r["tier"], r["effort"], r["turn_idx"]) == \
        ("anthropic", "claude-haiku-4-5", "haiku", "high", 0)
    assert r["sim_next"] is None and r["status"] is None and r["arm"] is None


def test_a_passthrough_is_recorded_as_passthrough(tmp_path):
    env = env_for(tmp_path)
    observe(msgs(REQ), env, tier=None, model="gpt-4o")
    assert L.get_store(env).rows()[0]["tier"] == "passthrough"


def test_more_hops_of_the_same_turn_update_the_row_and_do_not_add_one(tmp_path):
    env = env_for(tmp_path)
    first = msgs(REQ)
    observe(first, env)
    looped = {"messages": first["messages"] + [
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": "n",
                                            "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t",
                                       "content": "x", "is_error": True}]}]}
    observe(looped, env)
    rows = L.get_store(env).rows()
    assert len(rows) == 1
    assert rows[0]["hops"] == 1 and rows[0]["tool_errors"] == 1


def test_the_next_turn_closes_the_previous_turns_similarity(tmp_path):
    env = env_for(tmp_path)
    observe(msgs(REQ), env)
    observe(msgs(REQ, REQ_TWEAK), env)
    rows = L.get_store(env).rows()
    assert [r["turn_idx"] for r in rows] == [0, 1]
    assert rows[0]["sim_next"] is not None and rows[0]["sim_next"] > 0.3
    assert rows[1]["sim_next"] is None, "the last turn has no successor yet"


def test_a_topic_change_gives_a_low_similarity(tmp_path):
    env = env_for(tmp_path)
    observe(msgs(REQ), env)
    observe(msgs(REQ, UNRELATED), env)
    assert L.get_store(env).rows()[0]["sim_next"] <= 0.25


def test_silence_is_censored_not_a_success(tmp_path):
    env = env_for(tmp_path)
    for i in range(3):
        observe(msgs(f"an independent conversation number {i} about something {i * 7}"), env)
    rep = L.get_store(env).report()
    assert rep["turns"] == 3 and rep["with_next_turn"] == 0
    assert rep["coverage"] == 0.0
    cells = rep["cells"]
    assert cells, "the report must list the cells it inspected"
    assert all(c["reask_rate"] is None for c in cells), cells
    assert all(c["reasked_at_tau"] == 0 for c in cells)


def test_a_closed_turn_keeps_the_time_its_successor_first_arrived(tmp_path):
    """`ts_next` is when the next turn FIRST arrived (phase B measures re-ask latency from it).
    Later hops of that next turn recompute the same similarity, so only the timestamp can show
    whether a closed turn was wrongly re-closed."""
    env = env_for(tmp_path)
    t0 = 1_800_000_000.0
    observe(msgs(REQ), env, now=t0)
    observe(msgs(REQ, UNRELATED), env, now=t0 + 60)
    row = L.get_store(env).rows()[0]
    before, closed_at = row["sim_next"], row["ts_next"]
    assert before is not None and closed_at == t0 + 60
    observe(msgs(REQ, UNRELATED), env, now=t0 + 900)       # another hop of turn 1
    row = L.get_store(env).rows()[0]
    assert row["sim_next"] == before and row["ts_next"] == closed_at


def test_two_families_in_one_conversation_are_separate_rows(tmp_path):
    env = env_for(tmp_path)
    observe(msgs(REQ), env, family="anthropic")
    observe(msgs(REQ), env, family="openai", model="gpt-5.4")
    fams = sorted(r["family"] for r in L.get_store(env).rows())
    assert fams == ["anthropic", "openai"]


def test_on_complete_records_the_final_status(tmp_path):
    env = env_for(tmp_path)
    done = observe(msgs(REQ), env)
    done({"status": 429})
    assert L.get_store(env).rows()[0]["status"] == 429
    done({"status": 200})
    assert L.get_store(env).rows()[0]["status"] == 200


@pytest.mark.parametrize("usage", [None, {}, {"status": "x"}, "oops", 3, {"status": None}])
def test_on_complete_ignores_a_usage_it_cannot_read(tmp_path, usage):
    env = env_for(tmp_path)
    done = observe(msgs(REQ), env)
    done(usage)                                  # must not raise
    assert L.get_store(env).rows()[0]["status"] is None


# --- privacy -------------------------------------------------------------------------------

def test_no_prompt_text_session_or_key_reaches_the_database(tmp_path):
    env = env_for(tmp_path)
    body = {"model": "claude-opus-5", "system": "SYSTEM-" + SECRET, "messages": [
        {"role": "user", "content": SECRET + " and some more words to shingle over"},
        {"role": "assistant", "content": "ANSWER-" + SECRET},
        {"role": "user", "content": "follow up " + SECRET}]}
    observe(body, env, session="session-id-" + SECRET)(
        {"status": 200, "request_id": "req-" + SECRET})
    st = L.get_store(env)
    assert len(st.rows()) == 1                                 # non-empty companion
    raw = b""
    for suffix in ("", "-wal", "-shm"):
        p = str(tmp_path / "learning.db") + suffix
        if os.path.exists(p):
            raw += open(p, "rb").read()
    assert len(raw) > 0
    for needle in (SECRET, "zebra", "quartz", "SYSTEM-", "ANSWER-", "session-id-", "req-"):
        assert needle.encode() not in raw, needle


def test_the_database_file_is_owner_only(tmp_path):
    env = env_for(tmp_path)
    observe(msgs(REQ), env)
    mode = stat.S_IMODE(os.stat(tmp_path / "learning.db").st_mode)
    assert mode == 0o600, oct(mode)


def test_the_parent_directory_is_created_owner_only(tmp_path):
    env = {L.ENV_MODE: "record", L.ENV_DB: str(tmp_path / "fresh" / "learning.db")}
    observe(msgs(REQ), env)
    assert stat.S_IMODE(os.stat(tmp_path / "fresh").st_mode) == 0o700


# --- it can never break a request ----------------------------------------------------------

def test_an_unusable_database_path_degrades_to_a_noop(tmp_path):
    blocker = tmp_path / "blocker"
    blocker.write_text("i am a file, not a directory")
    env = {L.ENV_MODE: "record", L.ENV_DB: str(blocker / "learning.db")}
    done = observe(msgs(REQ), env)               # must not raise
    done({"status": 200})                        # nor this
    assert L.get_store(env) is None
    assert blocker.read_text() == "i am a file, not a directory"


@pytest.mark.parametrize("body", [None, 3, "x", {}, {"messages": None}, {"messages": [{"x": 1}]}])
def test_a_malformed_body_degrades_to_a_noop(tmp_path, body):
    env = env_for(tmp_path)
    observe(body, env)({"status": 200})
    st = L.get_store(env)
    assert st is not None and st.rows() == []


def test_a_failing_write_never_propagates(tmp_path, monkeypatch):
    env = env_for(tmp_path)
    observe(msgs(REQ), env)                       # open the store first
    st = L.get_store(env)

    def boom(*a, **k):
        raise sqlite3.OperationalError("database is locked")
    monkeypatch.setattr(st, "note_turn", boom)
    monkeypatch.setattr(st, "set_status", boom)
    done = observe(msgs(REQ, UNRELATED), env)     # must not raise
    done({"status": 200})                         # nor this


# --- retention -----------------------------------------------------------------------------

def test_purge_removes_only_rows_older_than_the_window(tmp_path):
    env = env_for(tmp_path)
    now = 1_800_000_000.0
    observe(msgs("an old conversation about gardening and soil"), env, now=now - 40 * 86400)
    st = L.get_store(env)
    st._last_purge = 1e18        # switch the opportunistic purge off: this test calls purge()
    observe(msgs("a recent conversation about databases and indexes"), env, now=now - 2 * 86400)
    assert len(st.rows()) == 2
    assert st.purge(now=now) >= 1
    left = st.rows()
    assert len(left) == 1 and left[0]["ts"] == now - 2 * 86400


def test_old_rows_are_dropped_opportunistically_on_a_later_write(tmp_path):
    env = env_for(tmp_path)
    now = 1_800_000_000.0
    observe(msgs("ancient conversation number one about trains"), env, now=now - 60 * 86400)
    observe(msgs("fresh conversation about boats and ropes"), env, now=now)
    assert [r["ts"] for r in L.get_store(env).rows()] == [now]


# --- the report ----------------------------------------------------------------------------

def test_report_counts_a_reask_and_a_move_on_separately(tmp_path):
    env = env_for(tmp_path)
    observe(msgs(REQ), env)
    observe(msgs(REQ, REQ_AGAIN), env)             # re-asked, identical
    opening = "a totally different opening about birds and their songs today"
    observe(msgs(opening), env)
    observe(msgs(opening, "now something unrelated like compiling kernels from source code"), env)
    rep = L.get_store(env).report(tau=0.8)
    assert rep["turns"] == 4 and rep["with_next_turn"] == 2
    assert rep["coverage"] == 0.5
    hist = rep["similarity_histogram_0_to_1_in_fifths"]
    assert sum(hist) == 2 and hist[4] == 1 and hist[0] + hist[1] >= 1
    cell_total = sum(c["with_next_turn"] for c in rep["cells"])
    assert cell_total == 2
    assert sum(c["reasked_at_tau"] for c in rep["cells"]) == 1
    assert "NOT validated" in rep["note"]


def test_report_on_an_empty_store_is_honest(tmp_path):
    env = env_for(tmp_path)
    observe(None, env)
    rep = L.get_store(env).report()
    assert rep["turns"] == 0 and rep["coverage"] is None and rep["cells"] == []


# --- command line --------------------------------------------------------------------------

def test_cli_status_never_creates_the_database(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv(L.ENV_DB, str(tmp_path / "learning.db"))
    monkeypatch.delenv(L.ENV_MODE, raising=False)
    assert L._main(["status"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["mode"] == "off" and out["exists"] is False
    assert not (tmp_path / "learning.db").exists()


def test_cli_report_on_a_missing_database_is_an_error_not_a_creation(tmp_path, capsys,
                                                                       monkeypatch):
    monkeypatch.setenv(L.ENV_DB, str(tmp_path / "learning.db"))
    assert L._main(["report"]) == 1
    assert not (tmp_path / "learning.db").exists()


def test_cli_report_and_purge_work_on_an_existing_database(tmp_path, capsys, monkeypatch):
    env = env_for(tmp_path)
    observe(msgs(REQ), env)
    monkeypatch.setenv(L.ENV_DB, env[L.ENV_DB])
    assert L._main(["report"]) == 0
    assert json.loads(capsys.readouterr().out)["turns"] == 1
    assert L._main(["purge"]) == 0
    assert json.loads(capsys.readouterr().out)["retention_days"] == L.RETENTION_DAYS
    assert L._main(["bogus"]) == 2
