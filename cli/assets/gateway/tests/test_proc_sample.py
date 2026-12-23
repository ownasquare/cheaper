"""proc_sample (specs/002-feature-evaluation, T010): memory, CPU and start time of one process.

The live tests run on the computer they are on (macOS or Linux). The Linux reader is also run against made-up /proc
files and the Windows reader against made-up system calls, so both are exercised everywhere."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))
import proc_sample as PS  # noqa: E402

live = pytest.mark.skipif(sys.platform not in ("darwin", "linux"), reason="needs macOS or Linux")

# A child that does one thing each time a line arrives, and says when it is done.
CHILD = r"""
import sys, time
held = []
print("ready", flush=True)
for line in sys.stdin:
    if line.strip() == "grow":
        block = bytearray(100 * 1024 * 1024)
        for i in range(0, len(block), 4096):
            block[i] = (i // 4096) % 251 + 1
        held.append(block)
    elif line.strip() == "burn":
        end = time.process_time() + 1.0
        while time.process_time() < end:
            pass
    print("done", flush=True)
"""


@pytest.fixture()
def child():
    begun = time.time()
    p = subprocess.Popen([sys.executable, "-I", "-c", CHILD], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert p.stdout.readline().strip() == "ready"
        p.begun = begun
        yield p
    finally:
        p.kill()
        p.wait()
        p.stdin.close()
        p.stdout.close()


def ask(p, what):
    p.stdin.write(what + "\n")
    p.stdin.flush()
    assert p.stdout.readline().strip() == "done"


@live
def test_one_hundred_megabytes_allocated_shows_at_least_ninety_more(child):
    before = PS.sample(child.pid)["memory_mb"]
    ask(child, "grow")
    after = PS.sample(child.pid)["memory_mb"]
    assert before > 0 and after - before >= 90, (before, after)


@live
def test_one_second_of_work_shows_at_least_point_eight_seconds(child):
    before = PS.sample(child.pid)["cpu_s"]
    ask(child, "burn")
    spent = PS.sample(child.pid)["cpu_s"] - before
    assert 0.8 <= spent < 5, spent


@live
def test_the_start_time_is_within_two_seconds_of_when_the_test_began_it(child):
    got = PS.started(child.pid)
    assert isinstance(got, int) and abs(got - child.begun) <= 2, (got, child.begun)


@live
def test_a_process_that_is_gone_gives_null_and_never_zero():
    p = subprocess.Popen([sys.executable, "-I", "-c", "pass"])
    p.wait()
    assert PS.sample(p.pid) == {"memory_mb": None, "cpu_s": None} and PS.started(p.pid) is None


@pytest.mark.parametrize("pid", [0, -1, True, None, "1", 2 ** 31 - 1])
def test_a_pid_that_cannot_be_read_gives_null(pid):
    assert PS.sample(pid) == {"memory_mb": None, "cpu_s": None} and PS.started(pid) is None


@live
def test_sampling_starts_no_program(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("a program was started")

    for owner, name in ((subprocess, "Popen"), (os, "fork"), (os, "posix_spawn"), (os, "system"), (os, "popen")):
        monkeypatch.setattr(owner, name, refuse)
    monkeypatch.setattr(PS, "_backend", None)
    got = PS.sample(os.getpid())
    assert got["memory_mb"] > 0 and got["cpu_s"] > 0 and PS.started(os.getpid()) > 0
    assert PS.MEASURE == ("footprint" if sys.platform == "darwin" else "resident_less_shared")


def test_the_linux_reader_on_made_up_files(tmp_path):
    (tmp_path / "7").mkdir()
    after_name = ["S", "1"] + ["0"] * 9 + ["250", "50"] + ["0"] * 6 + ["1000"] + ["0"] * 20
    (tmp_path / "7" / "stat").write_text("7 (a name) with) brackets) " + " ".join(after_name))
    (tmp_path / "7" / "statm").write_text("9000 3000 440 1 0 200 0")
    (tmp_path / "stat").write_text("cpu 1 2 3\nbtime 1700000000\n")
    r = PS._Linux(proc_root=str(tmp_path), ticks=100, page=4096)
    assert r.sample(7) == {"memory_mb": 10.0, "cpu_s": 3.0}
    assert r.started(7) == 1700000010
    assert r.sample(8) == {"memory_mb": None, "cpu_s": None} and r.started(8) is None
    (tmp_path / "7" / "statm").write_text("0 0 0 0 0 0 0")          # a process that has ended but is not reaped
    assert r.sample(7)["memory_mb"] is None


class MadeUpWindows:
    def __init__(self, handle=5, private=3 * 1024 * 1024, times=(132223104000000000, 10_000_000, 5_000_000)):
        self.handle, self.private, self._times, self.closed = handle, private, times, []

    def open(self, pid):
        return self.handle

    def private_bytes(self, handle):
        return self.private

    def times(self, handle):
        return self._times

    def close(self, handle):
        self.closed.append(handle)


def test_the_windows_reader_with_made_up_system_calls():
    api = MadeUpWindows()
    r = PS._Windows(api)
    assert r.sample(9) == {"memory_mb": 3.0, "cpu_s": 1.5}
    assert r.started(9) == 1577836800                      # 2020-01-01 00:00:00 UTC in 100 ns units since 1601
    assert api.closed == [5, 5], "every handle that was opened is closed"
    assert PS._Windows(MadeUpWindows(handle=None)).sample(9) == {"memory_mb": None, "cpu_s": None}
    assert PS._Windows(MadeUpWindows(private=None, times=None)).sample(9) == {"memory_mb": None, "cpu_s": None}
    assert PS._Windows(MadeUpWindows(times=None)).started(9) is None


def test_an_import_loads_no_library():
    code = "import sys; sys.path.insert(0, %r); import proc_sample as p; sys.exit(0 if p._backend is None else 1)" % str(APP)
    assert subprocess.run([sys.executable, "-I", "-c", code], timeout=30).returncode == 0
