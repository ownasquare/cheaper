"""Tests for the pattern layer (`pattern_cache.py`): deterministic, in memory, SHADOW ONLY.

The first group pins the stripper: it keeps only shipped vocabulary words and placeholders, so a
secret, a path or an identifier cannot reach a skeleton. The second counts turns once. The third
covers modes. The last scans everything the layer holds or reports for planted canaries and proves
it writes no file, opens no socket and shares nothing.
"""

from __future__ import annotations

import ast
import copy
import json
import logging
import random
import re
from pathlib import Path

import pytest

import layer_kit as lk
import pattern_cache as pc

APP = Path(pc.__file__)
ENV = {"CHEAPER_LAYER_PATTERN": "shadow"}
OK_TOKENS = pc.VOCAB | set(pc.PLACEHOLDERS) | {"?"}
CANARIES = [
    "sk-ant-api03-CANARYSECRET123456", "AKIAIOSFODNN7CANARY1", "eyJhbGciOiJIUzI1NiJ9.CANARYPAYLOAD.CANARYSIG",
    "jane.canary@example.com", "/Users/canaryuser/secret-project/src/main.py",
    "3f2504e0-4f89-11d3-9a0c-0305e82c3301", "10.99.88.77", "Zebediah Canarino", "hunter2canary",
    "Q2FuYXJ5QmFzZTY0QmxvYg==", "cust_90210canary",
]


def runs(s):
    """Alphanumeric runs of 5 or more characters: the pieces of a canary worth looking for."""
    return {r.lower() for r in re.findall(r"[A-Za-z0-9]{5,}", s)}


def leaked(haystack, canaries=CANARIES):
    h = haystack.lower()
    return [c for c in canaries if c.lower() in h or any(r in h for r in runs(c))]


def table():
    return pc.PatternTable(salt=b"s" * 16)


def convo(*texts, errs=()):
    """A Messages body: each text is a human turn, separated by an assistant turn; `errs` lists the
    turn numbers whose assistant loop ended in an errored tool_result."""
    msgs = []
    for i, t in enumerate(texts):
        msgs.append({"role": "user", "content": t})
        if i in errs:
            msgs.append({"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": "Bash", "input": {}}]})
            msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t",
                                                      "content": "boom", "is_error": True}]})
        elif i < len(texts) - 1:
            msgs.append({"role": "assistant", "content": [{"type": "text", "text": "done"}]})
    return {"model": "claude-sonnet-5-5", "max_tokens": 1024, "messages": msgs}


def see(tb, body, session="s1", **kw):
    return pc.observe(body, session=session, env=kw.pop("env", ENV), table=tb, now=kw.pop("now", 1000.0), **kw)


VERBOSE = "could you please take a look at the failing test in src/a.py"
TERSE = "failing test in src/a.py"


# --- the stripper ----------------------------------------------------------------------------

def test_known_answer_filler_is_removed_and_counted():
    a = pc.strip("Could you please take a look at the failing test in src/billing/invoice.py and fix "
                 "the TypeError: 'NoneType' object is not subscriptable thanks")
    assert a.core == ("failing", "test", "in", "<PATH>", "and", "fix", "<ERR>")
    assert a.filler_chars == 40            # "could you please" 17, "take a look at" 15, two "the" 4 each
    b = pc.strip("fix the failing test in src/billing/invoice.py TypeError: 'NoneType' object is not subscriptable")
    assert b.core == ("fix", "failing", "test", "in", "<PATH>", "<ERR>") and b.filler_chars == 4
    assert a.total_chars == a.filler_chars + a.vocab_chars + a.slot_chars


def test_filler_only_variants_share_a_core_and_differ_in_filler():
    v, t = pc.strip(VERBOSE), pc.strip(TERSE)
    assert v.core == t.core == ("failing", "test", "in", "<PATH>")
    assert (v.filler_chars, t.filler_chars) == (36, 0)


@pytest.mark.parametrize("a,b", [
    ("do not touch the tests in src/a.py", "touch the tests in src/a.py"),
    ("move the file to src/a.py", "move the file from src/a.py"),
    ("fix only the tests in src/a.py", "fix the tests in src/a.py"),
    ("is the test failing in src/a.py?", "the test failing in src/a.py"),
    ("fix the error and the test in src/a.py", "fix the error or the test in src/a.py"),
    ("fix the test before src/a.py", "fix the test after src/a.py"),
])
def test_a_guard_word_or_a_question_mark_never_shares_a_core(a, b):
    assert pc.strip(a).core != pc.strip(b).core


def test_the_vocabulary_is_lowercase_ascii_and_the_three_roles_do_not_overlap():
    for w in pc.VOCAB:
        assert re.fullmatch(r"[a-z]{2,}", w) or w == "a", w          # the article is the one single letter
    assert not (pc.GUARD & pc.FILLER) and not (pc.GUARD & (pc.VERBS | pc.NOUNS))
    assert not (pc.FILLER & (pc.VERBS | pc.NOUNS))
    assert 150 <= len(pc.VOCAB) <= 500


def _random_text(rng):
    pool = (list(pc.VOCAB) + ["login", "payroll", "kubectl", "zebra", "x", "42", "3.14", "a/b/c.py", "`code`",
                              '"quoted secret"', "TypeError: bad", "café", "日本語", "<PATH>", "<w>", "\x00", "?"]
            + CANARIES)
    return " ".join(rng.choice(pool) for _ in range(rng.randint(1, 40)))


def test_every_token_of_every_skeleton_is_vocabulary_or_a_placeholder():
    rng, seen = random.Random(20261221), 0
    for _ in range(600):
        sk = pc.strip(_random_text(rng))
        if sk is None:
            continue
        seen += 1
        assert set(sk.core) <= OK_TOKENS and set(sk.tokens) <= OK_TOKENS, (sk.core, sk.tokens)
        assert len(sk.core) <= pc.MAX_CORE
    assert seen >= 300, "the property ran over a real sample, not an empty one"


@pytest.mark.parametrize("canary", CANARIES)
def test_a_planted_canary_never_survives_in_a_skeleton(canary):
    sk = pc.strip(f"please fix the failing test in {canary} and explain why it breaks")
    assert sk is not None and not leaked(" ".join(sk.core + sk.tokens), [canary])


def test_strip_is_deterministic_bounded_and_never_raises():
    t = "could you review the function in src/a.py and add a test"
    assert pc.strip(t) == pc.strip(t)
    big = pc.strip("fix the bug in src/a.py " * 50000)               # about 1.2 MB, cut before any regex
    assert big is not None and len(big.core) <= pc.MAX_CORE and big.total_chars <= pc.MAX_CHARS
    for junk in (None, 5, b"fix", [], "", "   ", "\x00" * 50, "日本語のテスト", "hello", "?"):
        assert pc.strip(junk) is None or isinstance(pc.strip(junk), pc.Skel)


# --- counting turns --------------------------------------------------------------------------

def test_a_turn_is_counted_once_however_often_the_client_resends_it():
    tb = table()
    b = convo("fix the bug in src/a.py", "explain the function in src/b.py", "add a test for the class in src/c.py")
    for _ in range(100):
        see(tb, b)
    assert tb.counters.snapshot()["turns_seen"] == 2          # the last two turns; the first is never reached
    see(tb, convo("fix the bug in src/a.py", "explain the function in src/b.py",
                  "add a test for the class in src/c.py", "remove the unused file in src/d.py"))
    assert tb.counters.snapshot()["turns_seen"] == 3 and tb.counters.snapshot().get("turns_short", 0) == 0


def test_known_answer_shadow_numbers_across_two_conversations():
    tb = table()
    see(tb, convo(TERSE, "explain the function in src/b.py"), session="s1")
    see(tb, convo(VERBOSE, "explain the function in src/b.py"), session="s2")
    c = tb.counters.snapshot()
    assert (c["turns_seen"], c["turns_stripped"], c["core_new"], c["core_repeat"]) == (4, 4, 2, 2)
    assert (c["core_repeat_cross_conv"], c["repeat_shorter_known"], c["repeat_not_shorter"]) == (2, 1, 1)
    assert (c["zero_filler_turns"], c["tok_save_zero_filler"], c["tok_save_known"]) == (1, 10, 10)
    assert (c["tok_total"], c["tok_filler"]) == (41, 12)
    s = pc.summary(tb)
    assert s["filler_fraction_of_typed_tokens"] == round(12 / 41, 4) and s["persisted"] is False
    json.dumps(s)


def test_outcomes_are_labelled_when_the_next_turn_arrives_and_silence_is_not_success():
    tb = table()
    see(tb, convo("fix the bug in src/a.py"))
    assert not [k for k in tb.counters.snapshot() if k.startswith("outcome.")]
    see(tb, convo("fix the bug in src/a.py", "explain the function in src/b.py"))
    see(tb, convo("add a test for the class in src/c.py", "add a test for the class in src/c.py please"), session="s2")
    see(tb, convo("remove the unused file in src/d.py", "explain the method in src/e.py", errs=(0,)), session="s3")
    c = tb.counters.snapshot()
    assert (c["outcome.moved_on"], c["outcome.reasked"], c["outcome.failed"]) == (1, 1, 1)


def test_a_non_2xx_status_makes_the_turn_failed_when_the_next_one_arrives():
    tb = table()
    done = see(tb, convo("fix the bug in src/a.py"))
    done({"status": 500})
    done({"status": 200})
    see(tb, convo("fix the bug in src/a.py", "explain the function in src/b.py"))
    c = tb.counters.snapshot()
    assert c["status.non2xx"] == 1 and c["outcome.failed"] == 1 and "outcome.moved_on" not in c


def _five(tb, n):
    for i in range(n):
        see(tb, convo("fix the bug in src/a.py", "explain the function in src/b.py"), session=f"conv{i}")


def test_a_core_is_usable_only_after_five_conversations_that_moved_on():
    tb = table()
    _five(tb, 4)
    assert not any(r["usable"] for r in pc.report(tb))
    _five(tb, 5)
    rows = [r for r in pc.report(tb) if r["moved_on"] == 5]
    assert len(rows) == 1 and rows[0]["usable"] and rows[0]["conversations"] == 5
    assert pc.summary(tb)["usable_cores"] == 1


def test_the_advisory_labels_are_fixed_words_never_request_text():
    tb = table()
    see(tb, convo("fix the bug in src/a.py"), tier=CANARIES[0], effort="high")
    see(tb, convo("fix the bug in src/b.py"), session="x", tier="sonnet", effort=CANARIES[1])
    see(tb, convo("fix the bug in src/c.py"), session="y", model="claude-sonnet-5-5")
    (row,) = pc.report(tb)
    assert row["advisory_tier"] == {"other": 1, "sonnet": 1, "claude-sonnet-5-5": 1}
    assert row["advisory_effort"] == {"high": 1, "other": 2}
    assert not leaked(repr(pc.report(tb)))


def test_memory_is_bounded_and_an_old_core_is_forgotten(monkeypatch):
    monkeypatch.setattr(pc, "MAX_ENTRIES", 5)
    monkeypatch.setattr(pc, "MAX_SEEN", 10)
    tb = table()
    verbs, nouns = sorted(pc.VERBS)[:6], sorted(pc.NOUNS)[:6]
    for i, (v, n) in enumerate((v, n) for v in verbs for n in nouns):
        see(tb, convo(f"{v} the {n} in src/a.py"), session=f"c{i}")
    assert len(tb.entries) <= 5 and len(tb.seen) <= 10
    tb2 = table()
    see(tb2, convo(TERSE), now=1000.0)
    see(tb2, convo(TERSE), session="s2", now=1000.0 + pc.TTL_S + 1)
    assert tb2.counters.snapshot()["core_new"] == 2


# --- modes ------------------------------------------------------------------------------------

def test_off_is_the_default_and_does_no_work(monkeypatch):
    monkeypatch.setattr(pc.PatternTable, "observe_body", lambda *a, **k: pytest.fail("work done while off"))
    tb = table()
    b = convo(VERBOSE, TERSE)
    assert see(tb, b, env={}) is pc._noop and see(tb, b, env={"CHEAPER_LAYER_PATTERN": "maybe"}) is pc._noop
    assert tb.counters.snapshot() == {} and not tb.entries and not tb.seen


@pytest.mark.parametrize("env,headers,key", [
    ({"CHEAPER_LAYER_PATTERN": "shadow", "CHEAPER_LAYERS_DISABLE": "1"}, None, None),
    (ENV, {"x-cheaper-layers-off": "pattern"}, None),
    (ENV, {"x-cheaper-layers-off": "all"}, None),
    (ENV, {"x-cheaper-literal": "1"}, "skip.literal"),
])
def test_the_kill_switches_and_the_literal_marker_skip_the_layer(env, headers, key):
    tb = table()
    see(tb, convo(VERBOSE, TERSE), env=env, req_headers=headers)
    c = tb.counters.snapshot()
    assert c == ({key: 1} if key else {}) and not tb.entries and not tb.seen


@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_a_request_is_never_changed_and_on_acts_as_shadow(mode):
    tb = table()
    b = convo(VERBOSE, TERSE, "fix the bug in src/a.py")
    b["system"], b["tools"] = [{"type": "text", "text": "be brief"}], [{"name": "Bash"}]
    before, hdr = copy.deepcopy(b), {"x-api-key": "k"}
    done = see(tb, b, env={"CHEAPER_LAYER_PATTERN": mode}, req_headers=hdr)
    done({"status": 200})
    assert b == before and hdr == {"x-api-key": "k"} and callable(done)
    c = tb.counters.snapshot()
    assert c["turns_seen"] == 2 and c.get("on_clamped", 0) == (1 if mode == "on" else 0)


def test_only_the_messages_shape_of_the_anthropic_family_is_read():
    tb = table()
    see(tb, convo(VERBOSE, TERSE), family="openai")
    see(tb, "not a body")
    assert tb.counters.snapshot() == {"skip.family": 2}


@pytest.mark.parametrize("bad", [None, 5, [], {}, {"messages": None}, {"messages": [None, 3, "x", {"role": "user"}]},
                                 {"messages": [{"role": "user", "content": [None, 5, {"type": "text", "text": None}]}]}])
def test_garbage_never_raises_and_counts_nothing(bad):
    tb = table()
    see(tb, bad)(None)
    assert not tb.entries


def test_a_harness_block_and_a_tool_result_are_not_a_human_turn_and_are_never_read():
    tb = table()
    body = {"model": "m", "messages": [
        {"role": "user", "content": [{"type": "text", "text": "<system-reminder>" + CANARIES[0] + "</system-reminder>"},
                                     {"type": "text", "text": "fix the bug in src/a.py"}]},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": "Read", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": CANARIES[1]}]},
        {"role": "user", "content": [{"type": "text", "text": "<command-name>/x</command-name> " + CANARIES[2]}]}]}
    see(tb, body)
    assert tb.counters.snapshot()["turns_seen"] == 1 and not leaked(repr(vars(tb)))


def test_a_fault_is_counted_by_class_and_its_message_is_dropped(monkeypatch, caplog):
    class Weird(Exception):
        pass
    tb = table()
    for exc, key in ((RuntimeError(CANARIES[0]), "error.RuntimeError"), (Weird(CANARIES[1]), "error.other")):
        monkeypatch.setattr(pc.PatternTable, "observe_body", lambda *a, _e=exc, **k: (_ for _ in ()).throw(_e))
        with caplog.at_level(logging.DEBUG):
            assert see(tb, convo(VERBOSE, TERSE)) is pc._noop
        assert tb.counters.snapshot()[key] == 1
    assert not leaked(repr(tb.counters.snapshot()) + caplog.text)


# --- leakage, persistence, network, sharing ---------------------------------------------------

def _hold_everything(tb):
    return "\n".join([repr(tb.counters.snapshot()), repr(pc.summary(tb)), repr(pc.report(tb)),
                      repr(list(tb.hits)), repr(list(tb.entries)), repr(list(tb.seen.items())),
                      repr([{s: getattr(e, s) for s in e.__slots__} for e in tb.entries.values()])])


def test_no_planted_canary_is_in_anything_the_layer_holds_reports_or_logs(caplog):
    tb = table()
    with caplog.at_level(logging.DEBUG):
        for i, c in enumerate(CANARIES):
            body = convo(f"please fix the failing test in {c} and explain why", f"could you review {c} now",
                         errs=(0,) if i % 2 else ())
            body["system"] = [{"type": "text", "text": c}]
            body["tools"] = [{"name": "Read", "description": c}]
            body["messages"].insert(1, {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "q",
                                                                   "content": c}]})
            see(tb, body, session=c, tier=c, effort=c)({"status": 500, "note": c})
    blob = _hold_everything(tb) + caplog.text
    assert tb.counters.snapshot()["turns_stripped"] >= 10, "the scan ran over real state"
    assert not leaked(blob), leaked(blob)
    assert leaked("x " + CANARIES[0] + " y"), "positive control: the scan can see a canary"


def test_the_layer_writes_no_file_even_when_on(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    before = sorted(p.name for p in tmp_path.rglob("*"))
    tb = table()
    for mode in ("shadow", "on"):
        see(tb, convo(VERBOSE, TERSE), env={"CHEAPER_LAYER_PATTERN": mode}, session=mode)({"status": 200})
    pc.summary(tb), pc.report(tb)
    assert sorted(p.name for p in tmp_path.rglob("*")) == before


def _imports(tree):
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            out.add((n.module or "").split(".")[0])
    return out


def _names(tree):
    """Identifiers and string constants that are not docstrings."""
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef)) and n.body
            and isinstance(n.body[0], ast.Expr) and isinstance(getattr(n.body[0], "value", None), ast.Constant)}
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            out.append(n.id)
        elif isinstance(n, ast.Attribute):
            out.append(n.attr)
        elif isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            out.append(n.name)
        elif isinstance(n, ast.arg):
            out.append(n.arg)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs:
            out.append(n.value)
    return out


def test_the_module_imports_only_what_it_needs_and_none_of_it_can_reach_a_disk_or_a_network():
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    assert _imports(tree) <= {"__future__", "hashlib", "os", "re", "threading", "time", "collections", "dataclasses",
                              "typing", "layer_kit", "learning_store", "task_class"}
    attrs = lambda mod: {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)       # noqa: E731
                         and isinstance(n.value, ast.Name) and n.value.id == mod}
    assert attrs("os") == {"urandom"} and attrs("time") == {"time"}
    assert attrs("ls") <= {"sketch", "similarity", "DEFAULT_REASK_SIM"}, "no LearningStore, no database"
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                and (getattr(n.func, "id", "") == "open" or getattr(n.func, "attr", "") == "open")]


def test_there_is_no_shared_mode_no_export_and_no_persistence_in_the_code():
    banned = ("share", "upload", "remote", "sync", "export", "socket", "sqlite", "pickle", "shelve")
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    hits = [n for n in _names(tree) if any(b in n.lower() for b in banned)]
    assert not hits, hits
    assert len(_names(tree)) > 200, "the scan inspected real names"
    assert "def _names" in Path(__file__).read_text(encoding="utf-8")


def test_the_advisory_counts_are_read_only_by_the_report():
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    readers = {f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef)
               and any(isinstance(n, ast.Attribute) and n.attr in ("adv_tier", "adv_effort")
                       and isinstance(n.ctx, ast.Load) for n in ast.walk(f))}
    assert readers <= {"note", "report"}, readers
    banned_imports = {"router", "app", "metrics", "store"} | {f"fingerprints_{v}" for v in
                                                              ("claude", "codex", "gemini", "kimi", "qwen")}
    assert not (_imports(tree) & banned_imports)


def test_the_added_time_stays_far_inside_the_budget_on_a_long_history():
    tb = table()
    texts = [f"fix the bug in src/m{i}.py and explain the function" for i in range(300)]
    for k in range(30):
        see(tb, convo(*texts, f"add a test for the class in src/n{k}.py"), now=1000.0 + k)
    p95 = lk.p95(list(tb.latency_ms))
    assert len(tb.latency_ms) == 30 and p95 is not None and p95 < lk.LATENCY_BUDGET_MS
    assert pc.summary(tb)["latency_ms_p95"] == p95


def test_the_table_keys_are_salted_blake2b_not_builtin_hash():
    a, b, c = (pc.PatternTable(salt=s * 16) for s in (b"a", b"b", b"a"))
    for t in (a, b, c):
        see(t, convo(TERSE))
    assert list(a.entries) != list(b.entries)
    assert list(a.entries) == list(c.entries) and all(len(k) == 32 for k in a.entries)
