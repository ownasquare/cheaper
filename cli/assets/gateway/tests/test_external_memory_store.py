"""external_memory: local only, nothing on disk unless the second switch is set, no text in events."""

import json
import os
import socket
import stat

import pytest

import external_memory as em
import layer_kit as lk
from memory_fixtures import (EARLY, ON, RATIO, U, body, compacted, last_event, memory_block, register, run)


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    register(monkeypatch)
    yield
    em.reset_default_store()


def test_the_ledger_row_is_spend_never_a_saving_and_no_text_leaves_the_store():
    canary = "CANARY-7731-never-print"
    st = em.RamStore()
    sink = lk.MemorySink()
    em.pre_forward(body([U(f"Never mention {canary} in docs/secret_plan.md"), {"role": "assistant", "content": "noted"},
                         U("go")]), env=ON, session="s", sink=sink, store=st, read_over_in=RATIO)
    out, ctx = em.pre_forward(compacted("edit docs/secret_plan.md"), env=ON, session="s", sink=sink,
                              store=st, read_over_in=RATIO)
    assert ctx.applied and canary in memory_block(out)                 # the text DID reach the request
    em.post_usage(ctx, {"usage_source": "body", "status": 200, "input_tokens": 10, "output_tokens": 5}, sink=sink)
    dump = json.dumps([e.to_dict() for e in sink.events])
    assert canary not in dump and "secret_plan" not in dump            # and nowhere else
    applied = [e for e in sink.events if e.action == "apply"][0]
    assert applied.est_tokens_avoided is None and applied.detail["tokens_spent_est"] > 0
    assert all(e.est_tokens_avoided is None for e in sink.events)
    obs = last_event(sink)
    assert obs.action == "observe" and obs.observed == {"input_tokens": 10, "output_tokens": 5}


def test_it_is_local_only_by_construction_and_by_behaviour(monkeypatch):
    src = open(em.__file__, encoding="utf-8").read()
    for token in ("import socket", "import httpx", "import urllib", "import requests", "aiohttp", "http.client",
                  "import subprocess", "import ssl"):
        assert token not in src, token

    def deny(*a, **k):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", deny)
    monkeypatch.setattr(socket, "create_connection", deny)
    st = em.RamStore()
    run(body([*EARLY, U("go on")]), store=st)
    out, ctx, sink, _ = run(compacted("update evict_lru in cache_prefix.py"), store=st)
    assert ctx.applied


def test_with_the_disk_switch_unset_nothing_is_ever_created(tmp_path):
    path = tmp_path / "sub" / "memory.db"
    env = {**ON, "CHEAPER_MEMORY_DB": str(path)}
    sink = lk.MemorySink()
    em.pre_forward(body([*EARLY, U("go on")]), env=env, session="s", sink=sink, read_over_in=RATIO)
    out, ctx = em.pre_forward(compacted("update evict_lru in cache_prefix.py"), env=env, session="s",
                              sink=sink, read_over_in=RATIO)
    assert ctx.applied                                                   # the default store really ran
    assert not path.exists() and not path.parent.exists()


@pytest.mark.parametrize("v", ["0", "", "no", "off", "false", "disk"])
def test_only_an_explicit_truthy_value_enables_the_disk(v):
    assert em.disk_enabled({"CHEAPER_MEMORY_DISK": v}) is False


def test_with_the_disk_switch_set_the_file_is_owner_only_and_survives_a_restart(tmp_path):
    path = tmp_path / "sub" / "memory.db"
    env = {**ON, "CHEAPER_MEMORY_DISK": "1", "CHEAPER_MEMORY_DB": str(path)}
    em.reset_default_store()
    sink = lk.MemorySink()
    em.pre_forward(body([*EARLY, U("go on")]), env=env, session="s", sink=sink, read_over_in=RATIO)
    assert path.exists()
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(path.parent).st_mode) & 0o077 == 0
    em.reset_default_store()                                             # "the gateway restarted"
    out, ctx = em.pre_forward(compacted("update evict_lru in cache_prefix.py"), env=env, session="s",
                              sink=sink, read_over_in=RATIO)
    assert ctx.applied and "I decided to use an LRU" in memory_block(out)
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600


def test_a_disk_failure_costs_nothing_but_the_copy(tmp_path):
    bad = em.DiskMirror(str(tmp_path))                                   # a directory is not a database
    st = em.RamStore(mirror=bad)
    run(body([*EARLY, U("go on")]), store=st)
    out, ctx, sink, _ = run(compacted("update evict_lru in cache_prefix.py"), store=st)
    assert ctx.applied and bad.errors > 0


def test_a_damaged_copy_is_replaced_once_and_refilled(tmp_path):
    path = tmp_path / "memory.db"
    path.write_bytes(b"this is not a database " * 200)
    mirror = em.DiskMirror(str(path))
    rec = em.Record("abc", em.DIRECTIVE, "Never touch billing.py.", ("billing.py",), 0, "fp")
    mirror.save("s:1", [rec])
    assert mirror.errors == 0 and mirror.load("s:1") == [rec]
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
