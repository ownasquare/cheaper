"""Known-answer tests for ``scripts/field_prune_measure.py``.

The script answers two questions about predictive field pruning from this repo's own record: how big the
unreferenced part of a JSON tool result is, and how often a field the replay would prune is cited later.
A wrong number steers a build decision, so every expected value is built by hand from a fixture, and the
replay drives the real ``FieldPruner`` (its counters are the library's own).
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))

import field_prune as fp  # noqa: E402
import field_prune_measure as fm  # noqa: E402


def pair(k, v, first):
    return len(json.dumps(k)) + 1 + len(json.dumps(v, separators=(",", ":"))) + (0 if first else 1)


def test_unreferenced_bytes_matches_what_pruning_those_subtrees_actually_removes():
    o = {"a": 1, "b": {"c": "ccccc", "d": "ddddd"}, "e": "eeeee", "f": [{"g": 1, "h": "hhhhh"}],
         "x": {"y": "yyyyy", "z": "zzzzz"}}                      # x: a whole unreferenced subtree, counted once
    info = fp.flatten(o)
    hit = {("a",), ("b",), ("b", "c"), ("f",), ("f", "[]"), ("f", "[]", "g")}
    got = fm.unreferenced_bytes(info, hit)
    saved = len(json.dumps(o, separators=(",", ":"))) - len(json.dumps(
        fp.prune(o, {("b", "d"), ("e",), ("f", "[]", "h"), ("x",)}), separators=(",", ":")))
    assert abs(got - saved) <= 2 and got > 0          # a comma at an edge may be counted on either side
    assert fm.unreferenced_bytes(info, set(info)) == 0
    assert fm.unreferenced_bytes(info, set()) == sum(info[p].nbytes for p in info if len(p) == 1)


def test_structural_classes_add_up_and_name_each_field_by_what_it_is():
    o = {"url": "https://x.test/y", "avatar_url": "https://a.test/b", "id": 5, "node_id": "n1",
         "draft": False, "gone": None, "title": "hello world"}
    s = fm.structural(fp.flatten(o))
    want = {"url": pair("url", o["url"], True) + pair("avatar_url", o["avatar_url"], False),
            "identifier": pair("id", 5, False) + pair("node_id", "n1", False),
            "flag_or_null": pair("draft", False, False) + pair("gone", None, False),
            "content": pair("title", "hello world", False)}
    assert s == want and sum(s.values()) + 2 == len(json.dumps(o, separators=(",", ":")))


def test_needles_cite_a_pull_request_by_number_sha_and_branch_but_never_by_a_bare_number():
    o = fm.Obj("pr", "pr-18", "", {"number": 18, "merge_commit_sha": "b182224" + "0" * 33,
                                   "head": {"sha": "d4d24fa" + "1" * 33, "ref": "wt/sigterm-flake"}})
    text = "see PR #18, merged as b182224 (head d4d24fa on wt/sigterm-flake); not #180 and not 18 alone"
    hits = [m.group(0) for pat in fm.needles(o) for m in fm.re.finditer(pat, text)]
    assert sorted(hits) == sorted(["#18", "b182224", "d4d24fa", "wt/sigterm-flake"])
    assert fm.needles(fm.Obj("pr", "pr-1", "", {"number": 1, "head": {"ref": "short"}}))[:2] == [
        r"(?<![\w/])#1(?!\d)", r"pull/1(?!\d)"]


def test_citation_windows_are_bounded_merged_and_empty_when_nothing_cites_the_object():
    o = fm.Obj("pr", "pr-7", "", {"number": 7})
    corpus = "x" * 1000 + " #7 " + "y" * 30 + " #7 " + "z" * 1000
    text = fm.citation_text(o, corpus)
    assert text.count("#7") == 2 and "\n" not in text                      # two close hits merge into one window
    assert len(text) == 2 * fm.WINDOW_CHARS + len("#7 " + "y" * 30 + " #7")
    assert fm.citation_text(o, "nothing here cites it") == ""


def objs_n(n):
    return [fm.Obj("pr", f"pr-{i}", json.dumps({"number": i, "title": f"title{i}", "z": "zzzzzzzz"}),
                   {"number": i, "title": f"title{i}", "z": "zzzzzzzz"}) for i in range(1, n + 1)]


def corpus_n(n, z_in=None):
    out = []
    for i in range(1, n + 1):
        extra = " the z field was zzzzzzzz" if i == z_in else ""
        out.append(f"PR #{i} title{i} is called title.{extra}" + "." * 600)
    return "\n".join(out)


def test_the_replay_counts_one_late_reference_for_the_field_cited_after_it_was_pruned():
    rep = fm.replay(objs_n(6), corpus_n(6, z_in=5), scan_turns=1)
    # requests 4 and 5 prune z; at request 6 the cited z sits in the window, so nothing is pruned there
    assert rep["decisions"] == 6 and rep["decisions.learning"] == 3 and rep["decisions.would_prune"] == 2
    assert rep["decisions.no_prune"] == 1
    assert rep["late_ref.paths"] == 1 and rep["late_ref.decisions"] == 1
    assert rep["late_ref_by_path"] == [("z", 1)]
    assert rep["bytes.would_prune"] == 2 * pair("z", "zzzzzzzz", False)


def test_the_replay_counts_nothing_late_when_the_pruned_field_is_never_cited():
    rep = fm.replay(objs_n(6), corpus_n(6), scan_turns=1)
    assert rep["decisions.would_prune"] == 3 and "late_ref.paths" not in rep and rep["late_ref_by_path"] == []


def test_the_negative_control_follows_each_result_with_another_objects_citations():
    own = fm.replay(objs_n(6), corpus_n(6, z_in=5), scan_turns=1)
    ctl = fm.replay(objs_n(6), corpus_n(6, z_in=5), scan_turns=1, offset=3)
    assert own["late_ref.paths"] == 1 and "late_ref.paths" not in ctl       # text about another object cites nothing late
    assert ctl["decisions.would_prune"] >= 1                                 # and the control still prunes: it ran


def test_a_short_sha_and_a_date_quoted_in_part_are_misses_of_the_whole_value_proxy():
    sha, ts = "abcdef1" + "0" * 33, "2026-12-21T04:25:00Z"
    o = fm.Obj("pr", "pr-9", "", {"number": 9, "merge_commit_sha": sha, "merged_at": ts, "other": "unrelated-value"})
    row = fm.analyze(o, "PR #9 merged as abcdef1 on 2026-12-21 at 04:25Z")
    assert row["partial_quotes"] == {"sha7": 1, "iso_date": 1,
                                     "bytes": pair("merge_commit_sha", sha, False) + pair("merged_at", ts, False)}
    assert row["referenced_leaves"] == 1                                       # only `number` is referenced
    pq = fm.summarize([row])["pr"]["partial_quote_misses"]
    assert pq["sha7"] == 1 and pq["referenced_leaves"] == 1 and pq["sha7_floor_rate"] == 0.5   # 1 / (1 + 1)


def test_an_object_nothing_cites_is_left_out_of_the_share_not_counted_as_fully_unreferenced():
    cited, lonely = objs_n(2)[0], fm.Obj("pr", "pr-99", json.dumps({"number": 99, "k": "vvvvvvvv"}),
                                         {"number": 99, "k": "vvvvvvvv"})
    corpus = corpus_n(1)
    rows = [fm.analyze(cited, corpus), fm.analyze(lonely, corpus)]
    assert rows[0]["cited_chars"] > 0 and rows[1]["cited_chars"] == 0 and rows[1]["name_or_value"] is None
    s = fm.summarize(rows)["pr"]
    assert s["objects"] == 2 and s["cited"] == 1
    assert s["name_or_value_share_bytes_weighted"] == round(rows[0]["name_or_value"] / rows[0]["reser"], 4)


def test_the_variants_order_themselves_name_only_and_value_only_each_miss_what_the_other_finds():
    o = objs_n(1)[0]                       # {"number": 1, "title": "title1", "z": "zzzzzzzz"}
    row = fm.analyze(o, "PR #1 the title is fine; value zzzzzzzz")
    assert row["name_or_value"] == 0                                  # number by value, title by name, z by value
    assert row["name_only"] > 0 and row["value_only"] > 0 and row["name_only"] != row["value_only"]
    assert row["strict"] > 0 and row["strict"] >= row["name_or_value"]


def test_capture_writes_pull_requests_runs_and_check_lists_and_skips_missing_numbers(tmp_path):
    pr = {"number": 2, "merged": True, "merge_commit_sha": "abcdef1" + "0" * 33}

    def fetch(path):
        if path.endswith("/pulls/2"):
            return json.dumps(pr)
        if "/actions/runs?" in path:
            return json.dumps({"workflow_runs": [{"id": 111}, {"id": 222}]})
        if "/actions/runs/" in path or "/check-runs" in path:
            return json.dumps({"id": 1, "x": "y"})
        raise RuntimeError("not found")

    counts = fm.capture(tmp_path, "o/r", 3, 2, fetch=fetch)
    assert counts == {"pr": 1, "run": 2, "checks": 1}
    assert sorted(p.name for p in tmp_path.iterdir()) == ["checks-abcdef1.json", "pr-2.json", "run-111.json", "run-222.json"]


def test_repo_corpus_reads_docs_and_commit_bodies_from_git_objects(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True)

    git("init", "-q", "-b", "dev")
    git("config", "user.email", "t@example.test")
    git("config", "user.name", "t")
    git("config", "commit.gpgsign", "false")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_text("PR #7 merged as abcdef1\n")
    git("add", "docs/a.md")
    git("commit", "-q", "-m", "subject\n\nbody mentions #7 too")
    c = fm.repo_corpus(str(tmp_path), "dev")
    assert "PR #7 merged as abcdef1" in c and "body mentions #7 too" in c
    assert fm.repo_corpus(str(tmp_path), "no-such-ref").strip() == ""
