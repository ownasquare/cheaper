"""path_norm: known-answer tests for the one rule left of spec section 4 (strip the leading
``./`` from the path field of find / grep -n output, with provenance).

Every expected value is written by hand from the rule, not copied from the module's output.
Each test names the line of path_norm.py it would catch (scripts/path_norm_mutants.py breaks
those lines one at a time and requires the named test to go red).
"""

from __future__ import annotations

import copy
import os
import subprocess

import pytest

import layer_kit as lk
import path_norm as pn

LONG = "./cli/assets/gateway/app/layer_kit.py"          # 38 chars, a nested path
STRIPPED = "cli/assets/gateway/app/layer_kit.py"


def _body(cmd, out, *, name="Bash", is_error=False, tid="t1", as_list=False, extra=None):
    content = [{"type": "text", "text": out}] if as_list else out
    block = {"type": "tool_result", "tool_use_id": tid, "content": content}
    if is_error:
        block["is_error"] = True
    block.update(extra or {})
    return {"model": "claude-opus-5-5", "messages": [
        {"role": "user", "content": "find ./cli/assets/gateway/app/layer_kit.py for me"},
        {"role": "assistant", "content": [{"type": "text", "text": "ok"},
                                          {"type": "tool_use", "id": tid, "name": name, "input": {"command": cmd}}]},
        {"role": "user", "content": [block]}]}


def _listing(n=5):
    return "".join(f"./cli/assets/gateway/app/mod_{i:02d}.py\n" for i in range(n))


def _result_text(body):
    c = body["messages"][2]["content"][0]["content"]
    return c if isinstance(c, str) else c[0]["text"]


# ---------------------------------------------------------------- the rule itself


def test_a_redundant_path_is_shortened_and_a_short_path_is_left_alone():          # spec 4.3
    assert pn.strip_lead_dot(LONG) == (STRIPPED, 1)
    assert pn.strip_lead_dot("./a/b.py") == ("./a/b.py", 0)


def test_the_twenty_character_floor_is_exact():                                    # MIN_PATH_CHARS
    p19 = "./" + "d" * 8 + "/" + "f" * 8
    p20 = "./" + "d" * 9 + "/" + "f" * 8
    assert (len(p19), len(p20)) == (19, 20)
    assert pn.strip_lead_dot(p19) == (p19, 0)
    assert pn.strip_lead_dot(p20) == (p20[2:], 1)


@pytest.mark.parametrize("path", [
    "./a_very_long_script_name_here.sh",               # no '/': in Bash 'name.sh' is a PATH lookup
    "./-option_like/aaaaaaaaaaaaaaaaaaaa.py",           # remainder would read as an option
    "./~tilde_like/aaaaaaaaaaaaaaaaaaaaaa.py",          # remainder would tilde-expand
    ".//double_slash/aaaaaaaaaaaaaaaaaaaa.py",          # remainder would become absolute
    "../parent/aaaaaaaaaaaaaaaaaaaaaaaaaaaa.py",         # '..' is never touched
    "cli/assets/gateway/app/layer_kit.py",              # nothing to strip
    "/abs/cli/assets/gateway/app/layer_kit.py",
])
def test_paths_that_must_keep_their_prefix(path):                                 # strip_lead_dot guards
    assert pn.strip_lead_dot(path) == (path, 0)


def test_only_r1_exists_other_dot_segments_are_left_as_written():                 # no R2/R3/R4
    assert pn.strip_lead_dot("./aaaaaaaaaa//bbbbbbbbbbbbbb/./c.py") == ("aaaaaaaaaa//bbbbbbbbbbbbbb/./c.py", 1)
    assert pn.strip_lead_dot("./aaaaaaaaaa/b\\c/dddddddddddddd.py") == ("aaaaaaaaaa/b\\c/dddddddddddddd.py", 1)
    assert pn.strip_lead_dot("././aaaaaaaaaa/bbbbbbbbbbbbbbbbb.py") == ("aaaaaaaaaa/bbbbbbbbbbbbbbbbb.py", 2)


def test_bash_runs_dot_slash_name_but_cannot_find_the_bare_name(tmp_path):         # why the no-'/' guard
    script = tmp_path / "run_me_with_a_long_name.sh"
    script.write_text("#!/bin/sh\nexit 0\n")
    script.chmod(0o755)
    env = {"PATH": "/usr/bin:/bin"}
    ok = subprocess.run(["sh", "-c", "./run_me_with_a_long_name.sh"], cwd=tmp_path, env=env)
    bare = subprocess.run(["sh", "-c", "run_me_with_a_long_name.sh"], cwd=tmp_path, env=env,
                          stderr=subprocess.DEVNULL)
    assert ok.returncode == 0 and bare.returncode != 0
    assert pn.strip_lead_dot("./run_me_with_a_long_name.sh")[1] == 0


# ----------------------------------------------------------------- one block


def test_a_find_listing_loses_its_dot_slash_and_nothing_else():
    new, strips, changed, removed = pn.rewrite_listing(_listing(5), "listing")
    assert new == "".join(f"cli/assets/gateway/app/mod_{i:02d}.py\n" for i in range(5))
    assert (strips, changed, removed) == (5, 5, 10)


def test_grep_hit_content_is_never_touched():                                      # the suffix is content
    line = './cli/assets/gateway/app/a.py:12:    p = "./x//y"  # see ./z\n'
    text = line + line.replace(":12:", ":13:")
    new, strips, changed, _ = pn.rewrite_listing(text, "hit")
    assert new.splitlines()[0] == 'cli/assets/gateway/app/a.py:12:    p = "./x//y"  # see ./z'
    assert (strips, changed) == (2, 2)


def test_the_block_gate_is_ninety_percent_of_non_empty_lines():                    # MIN_SHARE
    nine = _listing(9) + "a line of prose with spaces\n"                           # 9 / 10
    eight = _listing(8) + "prose one\nprose two\n"                                  # 8 / 10
    assert pn.rewrite_listing(nine, "listing") is not None
    assert pn.rewrite_listing(eight, "listing") is None
    assert pn.rewrite_listing(_listing(1), "listing") is None                        # MIN_LINES
    assert pn.rewrite_listing(_listing(5), "hit") is None                            # wrong kind


def test_a_block_over_the_size_cap_is_a_paste_and_is_skipped():                    # MAX_BLOCK_CHARS
    assert pn.rewrite_listing(_listing(5) + "x" * pn.MAX_BLOCK_CHARS, "listing") is None


# ------------------------------------------------------------------ provenance

ACCEPT = [
    ("find . -type f", "listing"), ("find . -name '*.py' | head -50", "listing"),
    ("/usr/bin/find cli -type f 2>/dev/null | sort | uniq", "listing"),
    ("grep -rn 'import' .", "hit"), ('grep -rn "a|b" . --include=*.py', "hit"), ("rg -n foo .", "hit"),
    ("grep -nr --include='*.js' foo . | tail -20", "hit"),
]
REJECT = [
    "cat paths.txt", "cat ./notes/files.txt | head", "find . -exec cat {} \\;", "find . -print0",
    "find . -printf '%p\\n'", "find . -exec cat {} +", "find . -execdir cat {} +",
    'find "$HOME" -type f', "find `pwd` -type f", "find . | xargs cat", "find . > out.txt", "find . 2>&1", "echo $(find .)",
    "grep -r foo .", "grep -rhn foo .", "grep -rcn foo .", "rg -nI foo .", "grep -rn foo . | cat",
    "cd cli && find .", "find . ; ls", "ls -R .", "git ls-files", "", "   ", "find\n.", None, 12,
]


@pytest.mark.parametrize("cmd,kind", ACCEPT)
def test_producers_that_may_be_rewritten(cmd, kind):                              # producer_kind
    assert pn.producer_kind(cmd) == kind


@pytest.mark.parametrize("cmd", REJECT)
def test_producers_that_must_not_be_rewritten(cmd):                               # producer_kind
    assert pn.producer_kind(cmd) is None


# --------------------------------------------------------------------- one request


def test_on_rewrites_the_result_and_touches_nothing_else():
    body = _body("find . -name '*.py'", _listing(5))
    before = copy.deepcopy(body)
    new, ev = pn.apply(body, "on")
    assert body == before                                            # the caller's object is never mutated
    assert _result_text(new) == "".join(f"cli/assets/gateway/app/mod_{i:02d}.py\n" for i in range(5))
    assert new["messages"][0] is body["messages"][0]
    assert new["messages"][1] is body["messages"][1]                 # the tool_use: same object, never written
    assert (ev.applied, ev.action, ev.est_tokens_avoided, ev.est_basis) == (True, "apply", 5, pn.EST_BASIS)
    assert ev.detail["chars_removed"] == 10 and ev.observed is None and ev.to_dict()["est_tokens_avoided"] == 5


def test_shadow_changes_nothing_and_says_what_on_would_do():
    body = _body("find . -name '*.py'", _listing(5))
    new, ev = pn.apply(body, "shadow")
    assert new is body and (ev.applied, ev.action, ev.est_tokens_avoided) == (False, "shadow", 5)


@pytest.mark.parametrize("mode", ["off", "", "bogus", None, 1])
def test_any_other_mode_is_a_no_op_with_no_event(mode):
    body = _body("find . -name '*.py'", _listing(5))
    assert pn.apply(body, mode) == (body, None)


def test_a_cat_of_a_file_of_paths_is_content_and_is_never_rewritten():           # the provenance gate
    text = _listing(5)
    body = _body("cat paths.txt", text)
    new, ev = pn.apply(body, "on")
    assert new is body and ev.action == "skip:nothing_to_strip" and ev.detail["skipped"] == {"producer": 1}
    assert pn.rewrite_listing(text, "listing")[0].splitlines()[0] != text.splitlines()[0]   # the control


@pytest.mark.parametrize("name,is_error,tid", [("Read", False, "t1"), ("Bash", True, "t1"), ("Bash", False, "other")])
def test_results_that_must_stay_untouched(name, is_error, tid):
    body = _body("find . -name x", _listing(5), name=name, is_error=is_error)
    body["messages"][2]["content"][0]["tool_use_id"] = tid
    assert pn.apply(body, "on")[0] is body


def test_list_content_keeps_other_parts_and_cache_control():
    body = _body("find . -name x", _listing(5), as_list=True, extra={"cache_control": {"type": "ephemeral"}})
    img = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}
    body["messages"][2]["content"][0]["content"].append(img)
    new, _ = pn.apply(body, "on")
    blk = new["messages"][2]["content"][0]
    assert blk["cache_control"] == {"type": "ephemeral"} and blk["content"][1] is img
    assert blk["content"][0]["text"].startswith("cli/assets/gateway/app/mod_00.py")


def test_apply_twice_is_apply_once():
    once, _ = pn.apply(_body("find . -name x", _listing(5)), "on")
    twice, ev = pn.apply(once, "on")
    assert twice is once and ev.est_tokens_avoided is None


def test_the_same_history_rewrites_to_the_same_bytes_every_turn():              # prefix stability
    b1 = _body("find . -name x", _listing(5))
    b2 = copy.deepcopy(b1)
    b2["messages"] += [{"role": "assistant", "content": "done"}, {"role": "user", "content": "thanks"}]
    r1, r2 = pn.apply(b1, "on")[0], pn.apply(b2, "on")[0]
    assert r2["messages"][:3] == r1["messages"][:3]


def test_edit_built_from_the_rewritten_grep_text_still_matches_the_real_file(tmp_path):   # real grep, no mock
    d = tmp_path / "aaaaaaaaaaaa"
    d.mkdir()
    (d / "bbbbbbbbbbbbbb.py").write_text('import os\nx = "./y"  # ./z\n')
    out = subprocess.run(["grep", "-rn", "x =", "."], cwd=tmp_path, capture_output=True, text=True).stdout
    assert out.startswith("./aaaaaaaaaaaa/bbbbbbbbbbbbbb.py:2:")
    new, ev = pn.apply(_body("grep -rn 'x =' .", out + out.replace(":2:", ":3:")), "on")
    path, n, content = _result_text(new).splitlines()[0].split(":", 2)
    assert (path, n) == ("aaaaaaaaaaaa/bbbbbbbbbbbbbb.py", "2") and ev.applied
    assert content == (d / "bbbbbbbbbbbbbb.py").read_text().splitlines()[1]    # old_string source is intact
    assert os.path.samefile(tmp_path / path, tmp_path / "." / path)


def test_a_real_find_listing_resolves_to_the_same_files(tmp_path):
    for sub in ("aaaaaaaaaaaa", "cccccccccccc"):
        (tmp_path / sub).mkdir()
        (tmp_path / sub / "bbbbbbbbbbbbbb.py").write_text(sub)
    out = subprocess.run(["find", ".", "-type", "f"], cwd=tmp_path, capture_output=True, text=True).stdout
    new, _ = pn.apply(_body("find . -type f", out), "on")
    old_l, new_l = out.splitlines(), _result_text(new).splitlines()
    assert len(old_l) == len(new_l) == 2 and all(a != b for a, b in zip(old_l, new_l))
    assert all(os.path.samefile(tmp_path / a, tmp_path / b) for a, b in zip(old_l, new_l))


# ------------------------------------------------------------------------ the memo


def test_memo_hits_on_the_second_turn_and_equals_a_recompute():
    memo = pn.Memo()
    a = pn.cached_rewrite(_listing(5), "listing", memo)
    b = pn.cached_rewrite(_listing(5), "listing", memo)
    assert a == b == pn.rewrite_listing(_listing(5), "listing") and (memo.hits, memo.misses) == (1, 1)
    assert pn.cached_rewrite("prose\nmore prose\n", "listing", memo) is None      # a miss is memoized too
    assert pn.cached_rewrite("prose\nmore prose\n", "listing", memo) is None and memo.hits == 2


def test_memo_key_includes_the_wanted_kind():
    memo = pn.Memo()
    assert pn.cached_rewrite(_listing(5), "listing", memo) is not None
    assert pn.cached_rewrite(_listing(5), "hit", memo) is None      # the same text, another producer kind


def test_memo_is_bounded_by_entries_and_by_characters():
    by_count = pn.Memo(max_entries=3)
    for i in range(10):
        pn.cached_rewrite(_listing(5) + f"./cli/assets/gateway/app/x_{i}.py\n", "listing", by_count)
    assert len(by_count._d) == 3
    by_size = pn.Memo(max_chars=400)
    for i in range(10):
        pn.cached_rewrite(_listing(5) + f"./cli/assets/gateway/app/x_{i}.py\n", "listing", by_size)
    assert 0 < by_size._chars <= 400


# ------------------------------------------------------------------ never raise, sink


@pytest.mark.parametrize("body", [
    None, 7, "x", [], {}, {"messages": None}, {"messages": [None, 3, "x"]},
    {"messages": [{"role": "user", "content": [{"type": "tool_result"}]}]},
    {"messages": [{"role": "assistant", "content": [{"type": "tool_use", "name": "Bash", "id": [], "input": 7}]},
                  {"role": "user", "content": [{"type": "tool_result", "tool_use_id": [1], "content": 5}]}]},
])
def test_garbage_in_leaves_the_callers_object_alone(body):
    for mode in ("shadow", "on"):
        assert pn.apply(body, mode)[0] is body


def test_an_event_reaches_the_sink_and_a_broken_sink_cannot_break_the_request():
    sink = lk.MemorySink()
    pn.apply(_body("find . -name x", _listing(5)), "on", sink=sink)
    assert [e.layer for e in sink.events] == ["path_norm"]

    class Broken:
        def record(self, ev):
            raise RuntimeError("disk full")

    new, ev = pn.apply(_body("find . -name x", _listing(5)), "on", sink=Broken())
    assert ev.applied


# --------------------------------------------------------------------- kill switches


def test_registered_and_off_by_default():
    assert pn.LAYER in lk.LAYERS and lk.layer_mode(pn.LAYER, env={}) == "off"


@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_env_switch(mode):                                    # CHEAPER_LAYER_PATH_NORM
    assert lk.layer_mode(pn.LAYER, env={"CHEAPER_LAYER_PATH_NORM": mode}) == mode


def test_disable_all_and_the_request_header_beat_the_env():
    env = {"CHEAPER_LAYER_PATH_NORM": "on"}
    assert lk.layer_mode(pn.LAYER, env=dict(env, CHEAPER_LAYERS_DISABLE="1")) == "off"
    assert lk.layer_mode(pn.LAYER, {"x-cheaper-layers-off": "path_norm"}, env) == "off"
    assert lk.layer_mode(pn.LAYER, {"x-cheaper-layers-off": "all"}, env) == "off"
    assert lk.layer_mode(pn.LAYER, {"x-cheaper-layers-off": "hoist"}, env) == "on"
    assert lk.layer_mode(pn.LAYER, env={"CHEAPER_LAYER_PATH_NORM": "yes please"}) == "off"   # a typo is off


# ------------------------------------------------------------------------- latency


def _big(blocks=12, lines=3500):
    """12 DISTINCT blocks of 3,500 paths (about 190k characters each, under the 200k cap): identical
    blocks would let the memo answer all but one and make the timing look better than it is."""
    msgs = [{"role": "user", "content": "list everything"},
            {"role": "assistant", "content": [{"type": "tool_use", "id": f"t{i}", "name": "Bash",
                                               "input": {"command": "find . -type f"}} for i in range(blocks)]}]
    texts = ["".join(f"./cli/assets/gateway/app/b{i:02d}/dir_{j:04d}/file_{j:05d}.py\n" for j in range(lines))
             for i in range(blocks)]
    msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": texts[i]}
                                             for i in range(blocks)]})
    return {"messages": msgs}


def test_cold_p95_is_far_under_the_200_ms_budget_on_a_huge_history():
    body, times = _big(), []
    # 40 samples, so p95 is a percentile: under 20 it is the single slowest run
    for _ in range(40):
        with lk.timed() as t:
            new, st = pn.transform(body, "on", memo=pn.Memo())     # a cold memo each time
        times.append(t.ms)
    assert st["changed_blocks"] == 12 and st["paths"] == 12 * 3500 and st["skipped"] == {}
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS, lk.p95(times)
