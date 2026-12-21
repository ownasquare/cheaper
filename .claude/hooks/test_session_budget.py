#!/usr/bin/env python3
"""Tests for session_budget.py. The hook and CLI are run for real over stdin/argv, as Claude Code does.

Run (this Mac, because the process tests need its process table and lsof):
  python3 .claude/hooks/test_session_budget.py
The pure and hook tests use SESSION_BUDGET_FAKE_FOOTPRINT_GB, a test-only seam that skips libproc. The
process tests (macOS only) use real processes whose command line carries a unique token, so nothing
else on the machine can match them.
"""
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "session_budget.py")
sys.path.insert(0, HERE)
import session_budget as sb  # noqa: E402

START = {"tool_name": "mcp__ccd_session__start_session", "session_id": "s1",
         "tool_input": {"initiation": "user_asked", "prompt": "do the thing"}}


def slurp(path):
    with open(path) as fh:
        return fh.read()


class PureDecision(unittest.TestCase):
    def test_exact_fit_is_allowed_and_one_step_over_is_not(self):
        self.assertTrue(sb.decide(31.5, 0, 0.5, 32)["allow"])
        self.assertFalse(sb.decide(31.51, 0, 0.5, 32)["allow"])

    def test_reservations_count_against_the_room(self):
        self.assertFalse(sb.decide(30.0, 1.6, 0.5, 32)["allow"])
        self.assertTrue(sb.decide(30.0, 1.5, 0.5, 32)["allow"])

    def test_the_real_incident_is_far_over(self):
        d = sb.decide(55.8, 0, 0.5, 32)  # the 22:48 PT sample on 2026-12-20
        self.assertFalse(d["allow"])
        self.assertEqual(d["slots"], 0)
        self.assertLess(d["free_gb"], 0)

    def test_slots_is_whole_sessions_that_fit(self):
        self.assertEqual(sb.decide(20.0, 0, 0.5, 32)["slots"], 24)
        self.assertEqual(sb.decide(31.9, 0, 0.5, 32)["slots"], 0)


class HookBase(unittest.TestCase):
    def setUp(self):
        self.state = tempfile.mkdtemp()
        self.env = dict(os.environ, SESSION_BUDGET_STATE=self.state, SESSION_BUDGET_FAKE_FOOTPRINT_GB="20",
                        SESSION_BUDGET_GB="32", SESSION_BUDGET_COST_GB="0.5", SESSION_BUDGET_RESERVE_SECONDS="240")

    def run_script(self, args, stdin=None, **env):
        e = dict(self.env, **{k: str(v) for k, v in env.items()})
        return subprocess.run([sys.executable, SCRIPT, *args], input=stdin, capture_output=True, text=True, env=e)

    def hook(self, payload=None, **env):
        return self.run_script(["pre"], stdin=json.dumps(START if payload is None else payload), **env)

    def reserved(self, **env):
        return json.loads(self.run_script(["check", "--json"], **env).stdout)["reserved_gb"]


class HookTests(HookBase):
    def test_a_start_that_fits_passes_and_reserves(self):
        r = self.hook()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.reserved(), 0.5)

    def test_a_start_over_the_ceiling_is_blocked_with_the_reason(self):
        r = self.hook(SESSION_BUDGET_FAKE_FOOTPRINT_GB=55.8)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("Session start deferred by the memory budget", r.stderr)
        self.assertIn("32 GB ceiling", r.stderr)
        self.assertEqual(self.reserved(SESSION_BUDGET_FAKE_FOOTPRINT_GB=55.8), 0)

    def test_other_tools_are_never_touched(self):
        for tool in ("Bash", "Read", "mcp__ccd_session_mgmt__send_message", "mcp__ccd_session__list_start_targets"):
            r = self.hook({"tool_name": tool, "tool_input": {}}, SESSION_BUDGET_FAKE_FOOTPRINT_GB=55.8)
            self.assertEqual(r.returncode, 0, f"{tool}: {r.stderr}")
        self.assertEqual(self.reserved(), 0)

    def test_hand_off_starts_a_session_too(self):
        r = self.hook({"tool_name": "mcp__ccd_session__hand_off_to_session", "tool_input": {"title": "t"}},
                      SESSION_BUDGET_FAKE_FOOTPRINT_GB=55.8)
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_cards_start_nothing_and_pass_even_when_full(self):
        for init in ("offer", "own_initiative"):
            r = self.hook({"tool_name": "mcp__ccd_session__start_session", "tool_input": {"initiation": init}},
                          SESSION_BUDGET_FAKE_FOOTPRINT_GB=55.8)
            self.assertEqual(r.returncode, 0, f"{init}: {r.stderr}")
        self.assertEqual(self.reserved(SESSION_BUDGET_FAKE_FOOTPRINT_GB=55.8), 0)

    def test_starting_a_proposal_is_a_real_start(self):
        r = self.hook({"tool_name": "mcp__ccd_session__start_session",
                       "tool_input": {"initiation": "own_initiative", "proposal_id": "p1"}},
                      SESSION_BUDGET_FAKE_FOOTPRINT_GB=55.8)
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_a_burst_cannot_all_pass_before_the_first_one_has_grown(self):
        # 30 GB used, 32 GB ceiling, 0.5 GB per start: room for exactly 4. The footprint never moves
        # here, which is the real failure: forty starts in one minute before memory showed.
        codes = [self.hook(SESSION_BUDGET_FAKE_FOOTPRINT_GB=30.0).returncode for _ in range(10)]
        self.assertEqual(codes.count(0), 4, codes)
        self.assertEqual(codes.count(2), 6, codes)

    def test_parallel_starts_are_serialised_by_the_lock(self):
        with ThreadPoolExecutor(max_workers=16) as pool:
            codes = list(pool.map(lambda _: self.hook(SESSION_BUDGET_FAKE_FOOTPRINT_GB=30.0).returncode, range(16)))
        self.assertEqual(codes.count(0), 4, codes)
        self.assertEqual(codes.count(2), 12, codes)

    def test_reservations_expire_so_finished_starts_free_their_room(self):
        env = dict(SESSION_BUDGET_FAKE_FOOTPRINT_GB=31.5, SESSION_BUDGET_RESERVE_SECONDS=1)
        self.assertEqual(self.hook(**env).returncode, 0)
        self.assertEqual(self.hook(**env).returncode, 2)
        time.sleep(1.5)
        self.assertEqual(self.hook(**env).returncode, 0)

    def test_a_broken_probe_fails_open_and_says_so(self):
        r = self.run_script(["pre"], stdin="not json")
        self.assertEqual(r.returncode, 0)
        self.assertIn("could not measure, allowing", r.stderr)
        r = self.hook(SESSION_BUDGET_FAKE_FOOTPRINT_GB="garbage")
        self.assertEqual(r.returncode, 0)
        self.assertIn("could not measure, allowing", r.stderr)

    def test_decisions_are_logged(self):
        self.hook()
        self.hook(SESSION_BUDGET_FAKE_FOOTPRINT_GB=55.8)
        lines = [json.loads(x) for x in slurp(os.path.join(self.state, "events.log")).splitlines()]
        self.assertEqual([x["event"] for x in lines], ["allow", "deny"])


class CheckAndReserve(HookBase):
    def test_check_reports_how_many_more_sessions_fit(self):
        out = json.loads(self.run_script(["check", "--json"]).stdout)
        self.assertEqual((out["ok"], out["slots"], out["footprint_gb"], out["ceiling_gb"]), (True, 24, 20.0, 32.0))

    def test_reserve_is_all_or_nothing(self):
        full = dict(SESSION_BUDGET_FAKE_FOOTPRINT_GB=31.0)  # room for 2
        r = self.run_script(["reserve", "--count", "3"], **full)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual(self.reserved(**full), 0)
        r = self.run_script(["reserve", "--count", "2"], **full)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.reserved(**full), 1.0)

    def test_check_degrades_to_unmeasured_not_to_a_guess(self):
        r = self.run_script(["check", "--json"], SESSION_BUDGET_FAKE_FOOTPRINT_GB="garbage")
        out = json.loads(r.stdout)  # JSON, never a traceback
        self.assertEqual((out["ok"], out["slots"]), (False, None))
        self.assertEqual(r.returncode, 1)


@unittest.skipUnless(sys.platform == "darwin", "libproc is macOS-only")
class RealProbe(unittest.TestCase):
    def test_struct_layout_and_own_process(self):
        p = sb.Probe()
        me = p.proc(os.getpid())
        self.assertEqual(me.ppid, os.getppid())
        self.assertGreater(p.footprint(os.getpid()), 5 * 1024 * 1024)
        self.assertTrue(p.path(os.getpid()))

    def test_a_tree_includes_its_children(self):
        kid = subprocess.Popen(["sleep", "30"])
        try:
            snap = sb.snapshot(root_pid=os.getpid())
            self.assertGreaterEqual(snap["procs"], 2)
            self.assertGreater(snap["footprint_gb"], 0)
            self.assertIn("sleep", [n for n, _, _ in snap["by_name"]])
        finally:
            kid.kill()
            kid.wait()

    def test_the_apps_own_process_is_found_when_it_runs(self):
        try:
            snap = sb.snapshot()
        except sb.Unavailable:
            self.skipTest("the Claude desktop app is not running here")
        self.assertGreater(snap["footprint_gb"], 0.1)


FIXTURE = textwrap.dedent("""
    import os, socket, sys, time
    pidfile, mode = sys.argv[1], sys.argv[2]
    if os.fork():
        os._exit(0)
    os.setsid()
    if os.fork():
        os._exit(0)
    if mode == "listen":
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(1)
    with open(pidfile, "w") as fh:
        fh.write(str(os.getpid()))
    time.sleep(300)
""")


@unittest.skipUnless(sys.platform == "darwin", "needs this Mac's process table and lsof")
class StaleHelpers(unittest.TestCase):
    def setUp(self):
        self.token = "sbfixture-" + uuid.uuid4().hex
        self.pids, self.popens = [], []
        comm = sb.Probe().proc(os.getpid()).comm
        self.env = dict(os.environ, SESSION_BUDGET_HELPERS=self.token, SESSION_BUDGET_CLIENT_COMMS=comm)

    def tearDown(self):
        for pid in self.pids:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        for p in self.popens:
            p.kill()
            p.wait()
            if p.stdin:
                p.stdin.close()

    def orphan(self, mode="plain", stdin=subprocess.DEVNULL):
        pidfile = tempfile.mktemp()
        p = subprocess.Popen([sys.executable, "-c", FIXTURE, pidfile, mode, self.token], stdin=stdin,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.popens.append(p)
        p.wait()
        for _ in range(100):
            if os.path.exists(pidfile) and slurp(pidfile).strip():
                break
            time.sleep(0.05)
        pid = int(slurp(pidfile))
        self.pids.append(pid)
        return pid

    def alive(self, pid):
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False

    def run_cli(self, *args):
        r = subprocess.run([sys.executable, SCRIPT, *args, "--json"], capture_output=True, text=True, env=self.env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return {row["pid"]: row for row in json.loads(r.stdout)}

    def test_only_the_provably_stale_helper_is_reaped(self):
        stale = self.orphan()
        listening = self.orphan("listen")
        attached = self.orphan(stdin=subprocess.PIPE)  # the test holds the write end: a live client
        self.popens[-1].stdin  # keep the write end open for the duration of the test
        parented = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)", self.token])
        self.popens.append(parented)
        self.pids.append(parented.pid)
        time.sleep(0.3)

        rows = self.run_cli("orphans", "--min-age-minutes", "0")
        self.assertEqual(rows[stale]["verdict"], "stale", rows)
        self.assertEqual(rows[listening]["verdict"], "kept: listens on a port", rows)
        self.assertEqual(rows[attached]["verdict"], "kept: its stdio pipe is held by a live session", rows)
        self.assertEqual(rows[parented.pid]["verdict"], "kept: has a live parent", rows)
        for pid in (stale, listening, attached, parented.pid):
            self.assertTrue(self.alive(pid), "the report alone must kill nothing")

        rows = self.run_cli("reap", "--apply", "--min-age-minutes", "0")
        self.assertEqual(rows[stale]["action"], "terminated", rows)
        self.assertFalse(self.alive(stale))
        for pid in (listening, attached, parented.pid):
            self.assertEqual(rows[pid]["action"], "kept", rows)
            self.assertTrue(self.alive(pid), f"{pid} must survive a reap")

    def test_a_young_orphan_is_kept(self):
        young = self.orphan()
        rows = self.run_cli("reap", "--apply", "--min-age-minutes", "60")
        self.assertIn("kept: orphaned under 60 min", rows[young]["verdict"])
        self.assertTrue(self.alive(young))

    def test_a_process_that_does_not_match_a_helper_pattern_is_never_listed(self):
        other = self.orphan()
        env = dict(self.env, SESSION_BUDGET_HELPERS="sbfixture-no-such-token-" + uuid.uuid4().hex)
        r = subprocess.run([sys.executable, SCRIPT, "reap", "--apply", "--json", "--min-age-minutes", "0"],
                           capture_output=True, text=True, env=env)
        self.assertEqual(json.loads(r.stdout), [])
        self.assertTrue(self.alive(other))


class Registration(unittest.TestCase):
    def test_the_start_gate_is_registered_for_both_session_starting_tools_and_nothing_else(self):
        cfg = json.loads(slurp(os.path.join(HERE, "..", "settings.json")))
        entries = [e for e in cfg["hooks"]["PreToolUse"]
                   if any("session_budget.py" in h["command"] and h["command"].rstrip().endswith(" pre") for h in e["hooks"])]
        self.assertEqual(len(entries), 1, "exactly one registration, or the gate has been reverted or doubled")
        for tool in ("mcp__ccd_session__start_session", "mcp__ccd_session__hand_off_to_session"):
            self.assertTrue(re.fullmatch(entries[0]["matcher"], tool), tool)
        for tool in ("Bash", "Read", "mcp__ccd_session_mgmt__send_message"):
            self.assertFalse(re.fullmatch(entries[0]["matcher"], tool), tool)


if __name__ == "__main__":
    unittest.main()
