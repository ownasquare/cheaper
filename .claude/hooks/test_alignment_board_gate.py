#!/usr/bin/env python3
"""Tests for alignment_board_gate.py. Runs the real script over stdin, as Claude Code does.

Run: python3 .claude/hooks/test_alignment_board_gate.py
Needs: origin/dev (or HEAD) to contain the board file, which it does once committed.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "alignment_board_gate.py")
REPO = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=HERE,
                      capture_output=True, text=True).stdout.strip()
BOARD = "docs/alignment/2026-12-20-thread-alignment-board.md"


def live_sha():
    r = subprocess.run(["git", "log", "-1", "--format=%H", "origin/dev", "--", BOARD],
                       cwd=REPO, capture_output=True, text=True)
    return r.stdout.strip()


class GateTests(unittest.TestCase):
    def setUp(self):
        self.state = tempfile.mkdtemp()
        self.env = dict(os.environ, ALIGNMENT_BOARD_STATE=self.state)

    def run_hook(self, mode, payload):
        # A camelCase-only sessionId must not be overwritten by a default session_id.
        if "session_id" not in payload and "sessionId" not in payload:
            payload["session_id"] = "sess-1"
        payload.setdefault("cwd", REPO)
        return subprocess.run([sys.executable, SCRIPT, mode], input=json.dumps(payload),
                              capture_output=True, text=True, env=self.env)

    def read_board(self, sid="sess-1"):
        return self.run_hook("post", {"session_id": sid, "tool_name": "Read",
                                      "tool_input": {"file_path": os.path.join(REPO, BOARD)}})

    def test_blocks_edit_before_any_read(self):
        r = self.run_hook("pre", {"tool_name": "Edit", "tool_input": {"file_path": "x"}})
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("has not read the board", r.stderr)

    def test_allows_edit_after_reading_current_board(self):
        self.assertTrue(live_sha(), "board must exist on origin/dev for this test")
        self.read_board()
        r = self.run_hook("pre", {"tool_name": "Edit", "tool_input": {"file_path": "x"}})
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_blocks_after_board_moves_on(self):
        self.read_board()
        with open(os.path.join(self.state, "sess-1.sha"), "w") as fh:
            fh.write("0" * 40 + "\n")  # a read of an older board commit
        r = self.run_hook("pre", {"tool_name": "Bash",
                                  "tool_input": {"command": "npm test"}})
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_read_only_tools_always_allowed(self):
        for tool in ("Read", "Grep", "Glob"):
            r = self.run_hook("pre", {"tool_name": tool, "tool_input": {}})
            self.assertEqual(r.returncode, 0, f"{tool}: {r.stderr}")

    def test_read_only_git_allowed_and_git_commit_blocked(self):
        ok = self.run_hook("pre", {"tool_name": "Bash",
                                   "tool_input": {"command": "git status -sb"}})
        self.assertEqual(ok.returncode, 0, ok.stderr)
        blocked = self.run_hook("pre", {"tool_name": "Bash",
                                        "tool_input": {"command": "git commit -m x"}})
        self.assertEqual(blocked.returncode, 2, blocked.stderr)

    def test_other_session_read_does_not_unblock_this_one(self):
        self.read_board(sid="sess-other")
        r = self.run_hook("pre", {"session_id": "sess-1", "tool_name": "Edit",
                                  "tool_input": {"file_path": "x"}})
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_post_ignores_reads_of_other_files(self):
        r = self.run_hook("post", {"tool_name": "Read",
                                   "tool_input": {"file_path": "/tmp/other.md"}})
        self.assertEqual(r.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.state, "sess-1.sha")))

    def test_session_id_wins_when_both_ids_are_present(self):
        self.read_board(sid="claude-sid")
        r = self.run_hook("pre", {"session_id": "claude-sid", "sessionId": "other",
                                  "tool_name": "Edit", "tool_input": {"file_path": "x"}})
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_grok_read_file_on_pre_records_and_unlocks_that_session(self):
        self.assertTrue(live_sha(), "board must exist on origin/dev for this test")
        board = os.path.join(REPO, BOARD)
        recorded = self.run_hook("pre", {
            "sessionId": "grok-1", "toolName": "read_file",
            "toolInput": {"target_file": board}})
        self.assertEqual(recorded.returncode, 0, recorded.stderr)
        state = os.path.join(self.state, "grok-1.sha")
        with open(state) as fh:
            self.assertEqual(fh.read().strip(), live_sha())
        ok = self.run_hook("pre", {
            "sessionId": "grok-1", "toolName": "search_replace",
            "toolInput": {"file_path": "x"}})
        self.assertEqual(ok.returncode, 0, ok.stderr)
        shell = self.run_hook("pre", {
            "sessionId": "grok-1", "toolName": "run_terminal_command",
            "toolInput": {"command": "python3 -c pass"}})
        self.assertEqual(shell.returncode, 0, shell.stderr)
        other = self.run_hook("pre", {
            "sessionId": "grok-2", "toolName": "search_replace",
            "toolInput": {"file_path": "x"}})
        self.assertEqual(other.returncode, 2, other.stderr)

    def test_grok_search_replace_blocked_before_read(self):
        r = self.run_hook("pre", {
            "sessionId": "grok-blocked", "toolName": "search_replace",
            "toolInput": {"file_path": "x"}})
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("has not read the board", r.stderr)

    def test_grok_read_only_tools_allowed_before_read(self):
        for tool in ("grep", "list_dir", "todo_write"):
            r = self.run_hook("pre", {"sessionId": "grok-ro", "toolName": tool,
                                      "toolInput": {}})
            self.assertEqual(r.returncode, 0, f"{tool}: {r.stderr}")

    def test_grok_read_only_git_allowed_and_commit_blocked(self):
        ok = self.run_hook("pre", {
            "sessionId": "grok-git", "toolName": "run_terminal_command",
            "toolInput": {"command": "git status -sb"}})
        self.assertEqual(ok.returncode, 0, ok.stderr)
        blocked = self.run_hook("pre", {
            "sessionId": "grok-git", "toolName": "run_terminal_cmd",
            "toolInput": {"command": "git commit -m x"}})
        self.assertEqual(blocked.returncode, 2, blocked.stderr)

    def test_grok_post_records_board_read_only(self):
        self.assertTrue(live_sha(), "board must exist on origin/dev for this test")
        r = self.run_hook("post", {
            "sessionId": "grok-post", "toolName": "read_file",
            "toolInput": {"target_file": os.path.join(REPO, BOARD)}})
        self.assertEqual(r.returncode, 0, r.stderr)
        with open(os.path.join(self.state, "grok-post.sha")) as fh:
            self.assertEqual(fh.read().strip(), live_sha())
        other = self.run_hook("post", {
            "sessionId": "grok-other-file", "toolName": "read_file",
            "toolInput": {"target_file": "/tmp/other.md"}})
        self.assertEqual(other.returncode, 0)
        self.assertFalse(os.path.exists(os.path.join(self.state, "grok-other-file.sha")))

    def test_grok_pre_read_of_other_file_does_not_record(self):
        r = self.run_hook("pre", {
            "sessionId": "grok-norecord", "toolName": "read_file",
            "toolInput": {"target_file": "/tmp/other.md"}})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.state, "grok-norecord.sha")))


if __name__ == "__main__":
    unittest.main()
