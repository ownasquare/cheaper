"""Layer 6 `cluster`: a shadow-only, text-free measurement library.

The properties that matter, each with a test that breaks without it:

  * no text enters the store (the stored BYTES are read, and every text column is checked
    against a fixed shape);
  * a signature is deterministic and ignores the words of the prompt;
  * a recurrence that chance explains is NOT reported as reuse, and a planted real structure is;
  * the observer returns the very object it was given in every mode, and fails closed;
  * the database file is mode 0600;
  * the numbers come out of hand-computed fixtures, with tokens and dollars as separate fields.
"""

from __future__ import annotations

import copy
import json
import os
import random
import re
import sqlite3
import stat
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import cluster_reuse as cr  # noqa: E402  (path added by conftest)
import layer_kit as lk  # noqa: E402
import task_class as tc  # noqa: E402

SENTINEL = "qzx-vortex-plinth-8842"
SHADOW = {"CHEAPER_LAYER_CLUSTER": "shadow"}
ON = {"CHEAPER_LAYER_CLUSTER": "on"}


@pytest.fixture(autouse=True)
def _layer_is_registered(monkeypatch):
    """`cluster` joins `layer_kit.LAYERS` in this change's last commit; the tests must hold
    whether or not it is already there."""
    if cr.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (cr.LAYER,))


def body(text="please fix the crash in my parser", *, tools=("Bash", "Read"), history=0, system=None):
    msgs = []
    for i in range(history):
        msgs.append({"role": "user", "content": "earlier question %d" % i})
        msgs.append({"role": "assistant", "content": [
            {"type": "text", "text": "ok"},
            {"type": "tool_use", "id": "t%d" % i, "name": "Read", "input": {"path": "x"}}]})
    msgs.append({"role": "user", "content": text})
    b = {"model": "claude-sonnet-5-5", "messages": msgs}
    if tools:
        b["tools"] = [{"name": t, "description": "d", "input_schema": {"type": "object"}} for t in tools]
    if system:
        b["system"] = system
    return b


def env_for(tmp_path, base=SHADOW):
    return {**base, "CHEAPER_CLUSTER_DB": str(tmp_path / "clusters.db")}


def clusterer(tmp_path):
    st = cr.ClusterStore(str(tmp_path / "clusters.db"))
    return cr.Clusterer(store_for=lambda env: st), st


# ---------------------------------------------------------------- the signature

def test_bucket_is_a_log2_count():
    assert [cr.bucket(n) for n in (-5, 0, 1, 2, 3, 4, 7, 8, 1000)] == [0, 0, 1, 2, 2, 3, 3, 4, 10]
    assert cr.bucket("junk") == 0 and cr.bucket(None) == 0


def test_the_signature_ignores_the_words_and_keeps_only_structure():
    a, _ = cr.structure_signature(body("fix the crash in alpha"), "s")
    b, _ = cr.structure_signature(body("fix the crash in omega"), "s")
    assert a.signals == b.signals                       # same class, size bucket, depth, tools
    assert a.task_class == tc.CODE_FIX
    c, _ = cr.structure_signature(body("explain what a monad is"), "s")
    assert c.task_class == tc.EXPLAIN and c.signals != a.signals


def test_a_signature_is_deterministic_and_the_salt_only_moves_the_toolset_hash():
    one, _ = cr.structure_signature(body(), "salt-a")
    again, _ = cr.structure_signature(copy.deepcopy(body()), "salt-a")
    other, _ = cr.structure_signature(body(), "salt-b")
    assert one == again
    assert one.signals[:4] == other.signals[:4] and one.toolset != other.toolset
    assert re.fullmatch(r"[0-9a-f]{8}", one.toolset)


def test_the_toolset_hash_ignores_declaration_order_and_notices_a_different_set():
    a, _ = cr.structure_signature(body(tools=("Bash", "Read")), "s")
    b, _ = cr.structure_signature(body(tools=("Read", "Bash")), "s")
    c, _ = cr.structure_signature(body(tools=("Bash", "Read", "Grep")), "s")
    assert a.toolset == b.toolset != c.toolset
    assert cr.structure_signature(body(tools=()), "s")[0].toolset == "-"


def test_depth_and_tool_use_buckets_count_the_history():
    s0, _ = cr.structure_signature(body(history=0), "s")
    s5, _ = cr.structure_signature(body(history=5), "s")
    assert (s0.depth_bucket, s0.tool_use_bucket) == (1, 0)
    assert (s5.depth_bucket, s5.tool_use_bucket) == (cr.bucket(11), cr.bucket(5))


def test_a_tool_hop_and_an_empty_turn_have_no_signature():
    hop = {"model": "m", "messages": [{"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t", "content": "output " + SENTINEL}]}]}
    assert cr.structure_signature(hop, "s") == (None, "tool_hop")
    assert cr.structure_signature(body("   "), "s") == (None, "no_text")
    assert cr.structure_signature("not a body", "s") == (None, "not_messages")


# ---------------------------------------------------------------- the privacy rule: no text in the store

def _all_bytes(path):
    out = b""
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(path + suffix):
            with open(path + suffix, "rb") as fh:
                out += fh.read()
    return out


def test_no_text_enters_the_store(tmp_path):
    c, st = clusterer(tmp_path)
    rich = body("please fix " + SENTINEL, tools=(SENTINEL + "-tool", "Read"), history=3,
                system="system prompt " + SENTINEL)
    rich["messages"][1]["content"][1]["input"] = {"command": "echo " + SENTINEL}
    for i in range(5):
        _, ctx = c.pre_forward(rich, headers=None, session="session-" + SENTINEL + str(i % 2),
                               env=SHADOW)
        assert ctx.action == "observe"
    assert st.flush()                                    # the writer thread has put every row on disk
    data = _all_bytes(st.path).lower()
    needle = SENTINEL.lower()
    assert len(data) > 1000                              # the file really was read
    # No window of the sentinel survives anywhere in the file, the write-ahead log included.
    for i in range(len(needle) - 5):
        assert needle[i:i + 6].encode() not in data, needle[i:i + 6]
    assert b"session-" not in data and b"please fix" not in data


def test_every_stored_value_has_a_fixed_shape(tmp_path):
    c, st = clusterer(tmp_path)
    for i in range(6):
        c.pre_forward(body("fix the bug %d" % i, tools=(SENTINEL, "Read")), session="s%d" % (i % 3), env=SHADOW)
    assert st.flush()
    with sqlite3.connect(st.path) as db:
        assert {r[1] for r in db.execute("PRAGMA table_info(obs)")} == {
            "id", "day", "sh", "tc", "lenb", "ctxb", "toolb", "tsh", "chars"}
        rows = db.execute("SELECT sh, tc, tsh FROM obs").fetchall()
        meta = db.execute("SELECT k, v FROM meta").fetchall()
    assert len(rows) == 6
    for sh, task, tsh in rows:
        assert re.fullmatch(r"[0-9a-f]{16}", sh)
        assert task in set(tc.CLASSES) | {tc.DEFAULT}
        assert re.fullmatch(r"[0-9a-f]{8}", tsh)
    assert [k for k, _ in meta] == ["salt"] and re.fullmatch(r"[0-9a-f]{32}", meta[0][1])


def test_two_prompts_of_one_class_and_length_leave_identical_rows_so_nothing_is_derived_from_the_words(tmp_path):
    c, st = clusterer(tmp_path)
    c.pre_forward(body("fix the crash in alpha"), session="s", env=SHADOW, now=1_800_000_000.0)
    c.pre_forward(body("fix the crash in omega"), session="s", env=SHADOW, now=1_800_000_000.0)
    assert st.flush()
    with sqlite3.connect(st.path) as db:
        rows = db.execute("SELECT day, sh, tc, lenb, ctxb, toolb, tsh, chars FROM obs").fetchall()
    assert len(rows) == 2 and rows[0] == rows[1]


def test_events_carry_counts_and_a_fixed_label_never_text(tmp_path):
    c, _ = clusterer(tmp_path)
    sink = lk.MemorySink()
    c.pre_forward(body("fix " + SENTINEL), session="s1", sink=sink, env=SHADOW)
    c.pre_forward(body("fix " + SENTINEL), session="s2", sink=sink, env=SHADOW)
    assert len(sink.events) == 2
    for ev in sink.events:
        assert ev.layer == "cluster" and ev.applied is False and ev.est_tokens_avoided is None
        assert SENTINEL not in json.dumps(ev.to_dict())
    assert [e.detail["queued"] for e in sink.events] == [True, True]


def test_the_database_file_is_0600_and_its_directory_0700(tmp_path):
    path = tmp_path / "sub" / "clusters.db"
    st = cr.ClusterStore(str(path))
    cr.Clusterer(store_for=lambda env: st).pre_forward(body(), session="s", env=SHADOW)
    assert st.flush()
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(path.parent).st_mode) == 0o700
    for suffix in ("-wal", "-shm"):
        if os.path.exists(str(path) + suffix):
            assert stat.S_IMODE(os.stat(str(path) + suffix).st_mode) == 0o600


def test_a_pre_existing_loose_file_is_tightened_to_0600(tmp_path):
    path = tmp_path / "clusters.db"
    path.write_bytes(b"")
    os.chmod(path, 0o644)
    cr.ClusterStore(str(path))
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_two_installs_have_different_salts_so_their_files_cannot_be_matched(tmp_path):
    a = cr.ClusterStore(str(tmp_path / "a.db"))
    b = cr.ClusterStore(str(tmp_path / "b.db"))
    assert a.salt != b.salt and a.session_hash("s") != b.session_hash("s")
    assert a.session_hash("s") == a.session_hash("s")


# ---------------------------------------------------------------- the observer

def test_off_is_the_default_and_creates_nothing(tmp_path):
    path = tmp_path / "never.db"
    sink = lk.MemorySink()
    b = body()
    out, ctx = cr.Clusterer().pre_forward(b, session="s", sink=sink,
                                          env={"CHEAPER_CLUSTER_DB": str(path)})
    assert out is b and ctx is None and not path.exists() and sink.events == []
    for env in ({"CHEAPER_LAYER_CLUSTER": "maybe"}, {"CHEAPER_LAYER_CLUSTER": "shadow",
                                                     "CHEAPER_LAYERS_DISABLE": "1"}):
        out, ctx = cr.Clusterer().pre_forward(b, session="s", env={**env, "CHEAPER_CLUSTER_DB": str(path)})
        assert ctx is None and not path.exists()


def test_the_per_request_kill_header_wins(tmp_path):
    out, ctx = cr.Clusterer().pre_forward(body(), session="s", headers={"x-cheaper-layers-off": "cluster"},
                                          env=env_for(tmp_path))
    assert ctx is None and not (tmp_path / "clusters.db").exists()


@pytest.mark.parametrize("mode_env", [SHADOW, ON])
def test_shadow_and_on_return_the_same_object_untouched(tmp_path, mode_env):
    c, _ = clusterer(tmp_path)
    b = body("fix the crash", history=2)
    snapshot = copy.deepcopy(b)
    out, ctx = c.pre_forward(b, session="s", env=mode_env)
    assert out is b and b == snapshot
    assert ctx.action == "observe" and ctx.reason == ("on_is_shadow" if mode_env is ON else "shadow")


def test_skips_are_counted_and_store_nothing(tmp_path):
    c, st = clusterer(tmp_path)
    sink = lk.MemorySink()
    hop = {"model": "m", "messages": [{"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t", "content": "x"}]}]}
    c.pre_forward(hop, session="s", sink=sink, env=SHADOW)
    c.pre_forward(body(), session="", sink=sink, env=SHADOW)
    c.pre_forward(body(), session="s", provider="openai", sink=sink, env=SHADOW)
    assert [e.reason for e in sink.events] == ["tool_hop", "no_session", "ineligible_provider"]
    assert all(e.action == "skip" for e in sink.events)
    assert st.observations() == []


def test_a_fault_never_reaches_the_request(tmp_path):
    class Broken:
        salt = "x"

        def submit(self, *a, **k):
            raise RuntimeError("disk on fire")

    sink = lk.MemorySink()
    b = body()
    out, ctx = cr.Clusterer(store_for=lambda env: Broken()).pre_forward(b, session="s", sink=sink, env=SHADOW)
    assert out is b and ctx.action == "skip" and ctx.reason == "error:RuntimeError"
    out, ctx = cr.Clusterer(store_for=lambda env: None).pre_forward(b, session="s", sink=sink, env=SHADOW)
    assert out is b and ctx.reason == "store_unavailable"

    def boom(env):
        raise OSError("no store")
    out, ctx = cr.Clusterer(store_for=boom).pre_forward(b, session="s", sink=sink, env=SHADOW)
    assert out is b and ctx.reason == "error:OSError"


def test_the_default_store_opens_from_the_env_path_and_is_reused(tmp_path):
    env = env_for(tmp_path)
    cr.pre_forward(body(), session="s1", env=env)
    cr.pre_forward(body(), session="s2", env=env)
    st = cr.get_store(env)
    assert st.flush() and st is cr.get_store(env) and len(st.observations()) == 2
    assert cr.get_store({"CHEAPER_CLUSTER_DB": "/nonexistent-root-dir/x/c.db"}) is None


def test_the_overhead_stays_far_under_the_200_ms_budget(tmp_path):
    c, _ = clusterer(tmp_path)
    big = body("fix the crash", history=150, system="s" * 20000)
    for m in big["messages"][:-1:2]:
        m["content"] = "q " * 1500
    sink = lk.MemorySink()
    for i in range(120):
        c.pre_forward(big, session="s%d" % (i % 7), sink=sink, env=SHADOW)
    times = [e.overhead_ms for e in sink.events]
    assert len(times) == 120 and all(isinstance(t, float) for t in times)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS / 4         # a quarter of the budget, on a 300-message body


def put(st, sig, session, now):
    """Write one observation the way the writer thread does, but on the calling thread."""
    st._insert([st._row(sig, session, now)], now)


def test_each_observation_is_a_row_keyed_by_a_salted_session_hash_in_arrival_order(tmp_path):
    _, st = clusterer(tmp_path)
    sig, _ = cr.structure_signature(body(), st.salt)
    put(st, sig, "a", 1000.0)
    put(st, sig, "a", 1001.0)
    put(st, sig, "b", 1002.0)
    obs = st.observations()
    assert [o.sess for o in obs] == [st.session_hash("a"), st.session_hash("a"), st.session_hash("b")]
    assert "a" not in {o.sess for o in obs} and "b" not in {o.sess for o in obs}   # never the session id
    assert [o.order for o in obs] == sorted(o.order for o in obs)


def test_retention_drops_old_days_and_keeps_new_ones(tmp_path):
    _, st = clusterer(tmp_path)
    sig, _ = cr.structure_signature(body(), st.salt)
    day = 86400.0
    put(st, sig, "a", 100 * day)
    put(st, sig, "b", 120 * day)
    assert st.purge(days=30, now=141 * day) == 1            # day 100 is older than 30 days at day 141
    assert len(st.observations()) == 1


def test_one_connection_serves_every_write_and_read(tmp_path, monkeypatch):
    """Measured: a connection per call cost p95 237 ms on a loaded external volume (docs section 6).
    The count is the disk-independent form of that fact."""
    opened = []
    real = sqlite3.connect

    def counting(*a, **k):
        opened.append(a[0])
        return real(*a, **k)

    monkeypatch.setattr(cr.sqlite3, "connect", counting)
    c, st = clusterer(tmp_path)
    for i in range(6):
        c.pre_forward(body("fix the crash %d" % i), session="s%d" % (i % 3), env=SHADOW)
    assert st.flush() and len(st.observations()) == 6
    assert len(opened) == 1, opened                         # the store's own, opened once
    st.close()
    c.pre_forward(body("fix again"), session="s9", env=SHADOW)    # a later call opens a fresh one
    assert st.flush() and len(st.observations()) == 7
    assert len(opened) == 2
    st.close()


def test_a_failed_write_is_rolled_back_so_the_kept_connection_stays_clean(tmp_path, monkeypatch):
    _, st = clusterer(tmp_path)
    sig, _ = cr.structure_signature(body(), st.salt)
    monkeypatch.setattr(cr, "RETENTION_DAYS", None)        # the purge step raises AFTER the insert
    with pytest.raises(TypeError):
        put(st, sig, "a", 1_800_000_000.0)                 # far enough from 0 that the purge step runs
    monkeypatch.setattr(cr, "RETENTION_DAYS", 30)
    assert st.observations() == []                         # the half-written row did not survive
    put(st, sig, "b", 1_800_000_001.0)
    assert len(st.observations()) == 1


def test_the_request_path_never_waits_for_the_disk(tmp_path, monkeypatch):
    """Four synchronous designs each had a disk-bound tail (docs section 6: a connection per call,
    p95 237 ms; a kept connection, p99.9 2,360 ms; a checkpoint thread, p99 249 ms and a 1 GB log).
    This is the disk-independent form: stall the writer and the observer must not notice."""
    c, st = clusterer(tmp_path)
    real_insert = st._insert
    gate = threading.Event()

    def stalled(rows, now):
        gate.wait(0.3)
        return real_insert(rows, now)

    monkeypatch.setattr(st, "_insert", stalled)
    sink = lk.MemorySink()
    t0 = time.perf_counter()
    for i in range(20):
        c.pre_forward(body("fix the crash %d" % i), session="s%d" % (i % 5), sink=sink, env=SHADOW)
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.25, elapsed                         # a synchronous write would have waited 20 x 0.3 s
    assert len(sink.events) == 20 and all(e.detail["queued"] is True for e in sink.events)
    assert st.dropped == 0
    gate.set()
    assert st.flush(10) and len(st.observations()) == 20   # nothing is lost once the disk answers
    st.close()


def test_a_full_queue_drops_and_counts_and_never_blocks(tmp_path, monkeypatch):
    st = cr.ClusterStore(str(tmp_path / "c.db"), queue_max=3)
    c = cr.Clusterer(store_for=lambda env: st)
    real_insert = st._insert
    entered, release = threading.Event(), threading.Event()

    def stalled(rows, now):
        entered.set()
        release.wait(3)
        return real_insert(rows, now)

    monkeypatch.setattr(st, "_insert", stalled)
    sink = lk.MemorySink()
    c.pre_forward(body("fix 0"), session="s0", sink=sink, env=SHADOW)   # the writer takes this and stalls on it
    assert entered.wait(5)                                              # its batch is fixed now
    for i in range(1, 11):
        c.pre_forward(body("fix %d" % i), session="s%d" % i, sink=sink, env=SHADOW)
    assert st.dropped == 7                                              # 10 offered, 3 fit
    assert [e.reason for e in sink.events].count("queue_full") == 7
    assert sum(1 for e in sink.events if e.action == "observe") == 4    # the first plus the three that fit
    assert all(e.detail["queued"] is (e.action == "observe") for e in sink.events)
    release.set()
    assert st.flush(10) and len(st.observations()) == 4
    st.close()


def test_close_drains_and_stops_the_writer_and_a_later_submit_starts_a_new_one(tmp_path):
    c, st = clusterer(tmp_path)
    sig, _ = cr.structure_signature(body(), st.salt)
    assert st.submit(sig, "a", 1_800_000_000.0)
    first = st._writer
    st.close()
    assert not first.is_alive()
    assert len(st.observations()) == 1                     # close drained the queue before stopping
    assert st.submit(sig, "b", 1_800_000_001.0)
    assert st._writer is not first and st._writer.is_alive()
    assert st.flush(5) and len(st.observations()) == 2
    st.close()


# ---------------------------------------------------------------- the analysis, by hand

def O(order, sess, sig, size, new=None, usd=None, rewrite=None):
    return cr.Observation(sess=sess, order=float(order), signals=sig, size=size,
                          new_tokens=size if new is None else new, new_usd=usd, rewrite_usd=rewrite)


def test_cross_session_flags_by_hand():
    sigs = ["A", "A", "A", "B", "A", "B"]
    sess = ["s1", "s1", "s2", "s1", "s1", "s2"]
    # A: s1 (no), s1 again (no: same session), s2 (yes), then s1 again (yes: s2 has it);
    # B: s1 (no), s2 (yes)
    assert cr._cross_flags(sigs, sess) == [False, False, True, False, True, True]
    assert cr._within_count(sigs, sess) == 2                 # (s1, A) twice more, nothing else


def test_tokens_and_dollars_come_out_net_of_the_skeleton_and_as_separate_fields():
    obs = [O(1, "s1", "A", 100, usd=1.0, rewrite=0.5), O(2, "s1", "A", 100),
           O(3, "s2", "A", 100, usd=1.0, rewrite=0.5), O(4, "s3", "A", 20, usd=0.2, rewrite=0.1),
           O(5, "s1", "B", 500)]
    r = cr.analyze(obs, shuffles=0, min_calls=1, min_excess=0, z_min=-1e9, skeleton_tokens=24)
    # flagged: the third (100 tokens) and the fourth (20 tokens); the second is the same session
    assert r["recurrence"]["cross_session_observed"] == 2
    assert r["gross"]["tokens_net_of_skeleton"] == 76               # 100-24; 20 is below the skeleton
    assert r["gross"]["tokens_by_skeleton_size"] == {"12": 88 + 8, "24": 76, "48": 52}
    assert r["reuse_reported"] is True
    assert r["tokens_avoided"] == 76
    assert r["dollars_avoided"] == pytest.approx(0.76)               # 76 * (1.0 / 100); the 20-token call nets 0
    assert r["rewrite_penalty_dollars"] == pytest.approx(0.6)        # priced apart, never netted into dollars_avoided
    g = r["gross"]["if_every_recurrence_were_real"]                  # the ceiling, both ways, by hand
    assert g["calls_with_both_figures"] == 2
    assert g["dollars_saved_on_the_turn"] == pytest.approx(0.76)     # 1.0/100*76 + 0.2/20*0
    assert g["rewrite_penalty_dollars"] == pytest.approx(0.6)        # 0.5 + 0.1
    assert g["net_dollars"] == pytest.approx(0.16)                   # 0.76 - 0.6; the small call is a net loss


def test_the_ceiling_prices_only_the_calls_that_carry_both_figures():
    obs = [O(1, "s1", "A", 100), O(2, "s2", "A", 100, usd=1.0), O(3, "s3", "A", 100, usd=1.0, rewrite=0.5)]
    r = cr.analyze(obs, shuffles=0, min_calls=1, min_excess=0, z_min=-1e9)
    g = r["gross"]["if_every_recurrence_were_real"]
    assert r["gross"]["priced_flagged_calls"] == 2 and g["calls_with_both_figures"] == 1
    assert g["dollars_saved_on_the_turn"] == pytest.approx(0.76) and g["net_dollars"] == pytest.approx(0.26)
    none = cr.analyze([O(1, "s1", "A", 100), O(2, "s2", "A", 100)], shuffles=0, min_calls=1,
                      min_excess=0, z_min=-1e9)["gross"]["if_every_recurrence_were_real"]
    assert none == {"calls_with_both_figures": 0, "dollars_saved_on_the_turn": None,
                    "rewrite_penalty_dollars": None, "net_dollars": None}


def test_an_unpriced_call_leaves_dollars_unknown_not_zero():
    obs = [O(1, "s1", "A", 100), O(2, "s2", "A", 100)]
    r = cr.analyze(obs, shuffles=0, min_calls=1, min_excess=0, z_min=-1e9)
    assert r["tokens_avoided"] == 76 and r["dollars_avoided"] is None
    assert r["rewrite_penalty_dollars"] is None


def test_too_few_observations_report_nothing():
    r = cr.analyze([O(i, "s%d" % (i % 3), "A", 100) for i in range(50)])
    assert r["reuse_reported"] is False and r["tokens_avoided"] == 0 and "insufficient" in r["verdict"]


# ---------------------------------------------------------------- the chance control

def synth_independent(n=900, seed=7):
    """Every signal drawn on its own: there is no structure beyond the marginals."""
    rng = random.Random(seed)
    out = []
    for i in range(n):
        sig = (rng.choice(["a", "b", "c", "d", "e"]), rng.randrange(8), rng.randrange(6),
               rng.randrange(4), rng.choice(["x", "y"]))
        out.append(O(i, "s%d" % rng.randrange(40), sig, 100 + rng.randrange(400), usd=0.01))
    return out


def synth_planted(n=900, seed=7):
    """Six task shapes, each a fixed vector across all five signals, recurring over 40 sessions."""
    rng = random.Random(seed)
    shapes = [("a", 1, 1, 1, "x"), ("b", 2, 2, 2, "y"), ("c", 3, 3, 3, "z"),
              ("d", 4, 4, 0, "w"), ("e", 5, 5, 1, "v"), ("f", 6, 0, 2, "u")]
    return [O(i, "s%d" % rng.randrange(40), rng.choice(shapes), 100 + rng.randrange(400), usd=0.01)
            for i in range(n)]


def test_a_chance_level_match_is_not_reported_as_reuse():
    r = cr.analyze(synth_independent())
    assert r["recurrence"]["cross_session_observed"] > 100              # it DOES recur ...
    assert r["reuse_reported"] is False                                  # ... and chance explains it
    assert r["tokens_avoided"] == 0 and r["dollars_avoided"] == 0.0
    assert "chance-level" in r["verdict"]
    assert r["recurrence"]["z"] < cr.Z_MIN


def test_a_dataset_where_every_call_recurs_is_still_chance_level_when_the_marginals_explain_it():
    obs = [O(i, "s%d" % (i % 30), ("a", 1, 1, 1, "x"), 100 + i % 50, usd=0.01) for i in range(600)]
    r = cr.analyze(obs)
    assert r["recurrence"]["cross_session_observed"] >= 560
    assert r["recurrence"]["excess"] == 0 and r["reuse_reported"] is False
    assert r["tokens_avoided"] == 0


def test_a_planted_structure_across_sessions_is_detected():
    r = cr.analyze(synth_planted())
    assert r["recurrence"]["z"] > 50 and r["reuse_reported"] is True
    assert 0.8 < r["recurrence"]["excess"] / r["recurrence"]["cross_session_observed"] <= 1.0
    assert r["tokens_avoided"] > 0 and r["dollars_avoided"] > 0
    assert r["concentration"]["distinct_signatures"] == 6
    assert r["concentration"]["share_in_signatures_spanning_3_or_more_sessions"] == 1.0
    assert "CEILING" in r["verdict"]


def test_the_z_threshold_and_the_excess_floor_both_gate_the_report():
    obs = synth_planted()
    assert cr.analyze(obs)["reuse_reported"] is True
    low_z = cr.analyze(obs, z_min=1e6)                                  # the planted z is about 130
    assert low_z["reuse_reported"] is False and low_z["tokens_avoided"] == 0
    assert cr.analyze(obs, min_excess=10 ** 6)["reuse_reported"] is False   # a floor above any excess


def test_the_shifted_size_control_finds_real_repeats_and_ignores_coincidence():
    # 60 repeats of one exact size across sessions, on top of sizes spaced wider than any offset
    obs = [O(i, "s%d" % i, "A", 1000 + 200 * i) for i in range(300)]
    obs += [O(1000 + i, "r%d" % i, "A", 500000) for i in range(60)]
    sc = cr.size_control(["A"] * len(obs), [o.sess for o in obs], [o.size for o in obs])
    assert sc["matches_at_zero"] == 59 and sc["excess"] >= 58 and sc["z"] > 3
    rng = random.Random(3)
    rnd = [O(i, "s%d" % rng.randrange(50), "A", rng.randrange(2000, 20000)) for i in range(900)]
    sc2 = cr.size_control(["A"] * 900, [o.sess for o in rnd], [o.size for o in rnd])
    assert sc2["z"] < 3 and abs(sc2["excess"]) < 5 * max(sc2["baseline_sd"], 1)


def test_analysis_is_deterministic_and_independent_of_input_order():
    obs = synth_planted(400, seed=11)
    a = cr.analyze(obs)
    b = cr.analyze(list(reversed(obs)))
    c = cr.analyze(obs)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True) == json.dumps(c, sort_keys=True)
    sigs, sess = [o.signals for o in obs], [o.sess for o in obs]
    assert cr.permutation_null(sigs, sess) == cr.permutation_null(sigs, sess)
    assert cr.permutation_null(sigs, sess, seed=1) != cr.permutation_null(sigs, sess, seed=2) \
        or len(set(cr.permutation_null(sigs, sess))) == 1


def test_a_store_round_trips_into_the_same_analysis(tmp_path):
    c, st = clusterer(tmp_path)
    for i in range(300):
        c.pre_forward(body("fix the crash %d" % i, history=i % 3), session="s%d" % (i % 25), env=SHADOW)
    assert st.flush(10)
    obs = st.observations()
    assert len(obs) == 300 and all(len(o.signals) == len(cr.SIGNALS) for o in obs)
    r = cr.analyze(obs)
    assert r["calls"] == 300 and r["sessions"] == 25
    assert r["dollars_avoided"] is None                      # the live store carries no price: unknown stays unknown


# ---------------------------------------------------------------- the ledger script

def test_measure_runs_on_a_store_directory_prints_shares_and_never_a_session_id(tmp_path):
    import cluster_measure as cm

    d = tmp_path / "events"
    d.mkdir()
    rows = []
    for i in range(260):
        rows.append({"v": 1, "id": "rid:%d" % i, "rev": 1, "w": "cli", "prov": "transcript", "usrc": "body",
                     "sess": "sess-secret-%02d" % (i % 13), "sessions": ["sess-secret-%02d" % (i % 13)],
                     "ts": 1_787_000_000_000 + i * 1000, "tzo": 0, "pday": "2026-08-15",
                     "harness": "claude-code", "sub": bool(i % 2), "served": "claude-opus-4-5",
                     "in": 40, "out": 30 + i % 5, "cr": 5000, "c5": 100 + (i % 7) * 40, "c1": 0, "cu": 0,
                     "speed": None, "svc": "standard", "status": 200, "ctier": "haiku" if i % 3 else "opus"})
    (d / "2026-08.testinst.cli.jsonl").write_bytes(("".join(json.dumps(r) + "\n" for r in rows)).encode())
    res = cm.measure(str(d), since="2026-08-01")
    text = json.dumps(res)
    assert "sess-secret" not in text and "rid:" not in text            # counts and shares only
    assert res["calls"] == 260 and res["source"]["folded_rows"] == 260
    pt = res["population_totals"]
    c = res["gross"]["if_every_recurrence_were_real"]
    assert c["calls_with_both_figures"] == res["gross"]["flagged_calls"] > 0
    spend_share = pt["ceiling_saving_share_of_spend"]
    assert 0 < spend_share < pt["new_token_share_of_spend"]            # the saving is a part of the new-token pool
    assert pt["ceiling_cache_miss_share_of_saving"] == round(
        c["rewrite_penalty_dollars"] / c["dollars_saved_on_the_turn"], 4)
    # net = saved - penalty, so its share of spend is the saving's share times (1 - the miss share)
    assert abs(pt["ceiling_net_share_of_spend"]
               - spend_share * (1 - pt["ceiling_cache_miss_share_of_saving"])) < 3e-4
    assert "upper bound" in pt["ceiling_reading"]
    assert isinstance(res["reuse_reported"], bool)


def test_the_latency_probe_reports_its_fields_drops_nothing_when_paced_and_cleans_up(tmp_path):
    import cluster_latency_probe as lp

    res = lp.measure({"here": str(tmp_path)}, burst=300, paced=40, paced_gap=0.0)
    fields = {"p50_ms", "p95_ms", "p99_ms", "p999_ms", "max_ms", "dropped", "rows_stored", "flush_s",
              "wal_bytes_at_end", "layer_kit_overhead_p95_ms_first_2000", "store_open_ms_once", "drained"}
    for key in ("here_burst", "here_paced"):
        assert fields <= set(res[key]), key
        assert res[key]["drained"] is True and res[key]["write_errors"] == 0
        assert res[key]["rows_stored"] + res[key]["dropped"] == res[key]["calls"]   # every call is accounted for
    assert res["here_paced"]["dropped"] == 0 and res["here_paced"]["rows_stored"] == 40
    assert res["here_burst"]["p95_ms"] < lk.LATENCY_BUDGET_MS
    assert list(tmp_path.iterdir()) == []                  # its scratch directories are removed


def test_the_ledger_script_uses_the_step_one_population_and_signals():
    import collections

    import cluster_measure as cm
    import traffic_analysis as ta

    def row(i, sess, **kw):
        r = {"v": 1, "id": "rid:%d" % i, "rev": 1, "w": "cli", "prov": "transcript", "usrc": "body",
             "sess": sess, "sessions": [sess], "ts": 1_787_000_000_000 + i * 1000, "tzo": 0,
             "pday": "2026-08-15", "harness": "claude-code", "sub": False, "served": "claude-opus-4-5",
             "in": 40, "out": 30, "cr": 5000, "c5": 100, "c1": 0, "cu": 0, "speed": None,
             "svc": "standard", "status": 200, "ctier": "haiku"}
        r.update(kw)
        return r
    rows = [row(1, "s1"), row(2, "s2", sub=True, ctier="opus"), row(3, "s3", harness="codex"),
            row(4, "s4", usrc="estimate"), row(5, "s5", status=500), row(6, "")]
    expected = len(ta._build_calls(rows, "2026-08-01", collections.Counter()))
    obs, tot = cm.build_observations(rows, "2026-08-01")
    assert tot["calls"] == expected == 3                       # s1, s2 and the session-less row
    assert len(obs) == 2                                       # the row with no session cannot be ordered
    assert obs[0].signals == ("haiku", "main", cr.bucket(140), cr.bucket(30))
    assert obs[1].signals[:2] == ("opus", "sub")
    assert obs[0].new_tokens == obs[0].size == 140            # fresh input plus cache writes
