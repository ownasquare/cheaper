"""The lab's made-up conversations (specs/002-feature-evaluation, T009): same seed, same bytes; each shape has the
headers and parts listed; no text from outside the file; all nine pass the strict stand-in. Loopback only."""
from __future__ import annotations

import ast
import builtins
import hashlib
import json
import os
import random
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import strict_provider as SP  # noqa: E402
import workloads as W  # noqa: E402

TURNS, TOKENS = 8, 12_000
CLAUDE = tuple(s for s in W.SHAPES if s.startswith("claude_"))


def run(shape, seed=1, turns=TURNS, tokens=TOKENS):
    """(requests, answers, provider) of one chat against a fresh strict stand-in."""
    requests, answers = [], []
    with SP.StrictProvider(responder=W.responder) as provider:
        gen = W.make(shape, seed, turns, tokens)
        request = next(gen)
        while True:
            requests.append(request)
            answers.append(W.post(provider.url, request))
            try:
                request = gen.send(answers[-1])
            except StopIteration:
                return requests, answers, provider


@pytest.fixture(scope="module")
def runs():
    return {shape: run(shape) for shape in W.SHAPES}


def bytes_of(requests):
    return b"\n".join(r["path"].encode() + json.dumps(r["headers"]).encode() + W.wire(r) for r in requests)


def blocks(message):
    c = message.get("content")
    return c if isinstance(c, list) else []


def kinds(body):
    return {b.get("type") for m in body["messages"] for b in blocks(m)}


def markers(body):
    system = body["system"] if isinstance(body["system"], list) else []
    return [b for b in system + [b for m in body["messages"] for b in blocks(m)] if "cache_control" in b]


# ---- none refused ------------------------------------------------------------------------------
@pytest.mark.parametrize("shape", W.SHAPES)
def test_every_shape_passes_the_strict_provider(runs, shape):
    requests, answers, provider = runs[shape]
    expected = {"claude_small": 1, "claude_two_agents": 2 * TURNS}.get(shape, TURNS)
    assert len(requests) == len(answers) == len(provider.calls) == expected
    assert provider.refusals == [] and provider.dropped_blocks == []


@pytest.mark.parametrize("shape", ["claude_main", "claude_agent", "claude_two_agents", "claude_late", "claude_compacted"])
def test_signed_thinking_is_replayed_so_the_check_has_something_to_refuse(runs, shape):
    requests, _, provider = runs[shape]
    replayed = {b["signature"] for r in requests for m in r["body"]["messages"] for b in blocks(m)
                if b.get("type") == "thinking"}
    assert provider.issued and replayed and replayed <= set(provider.issued)


def test_one_changed_earlier_character_is_refused():
    with SP.StrictProvider(responder=W.responder) as provider:
        gen = W.make("claude_main", 1, 4, TOKENS)
        first = next(gen)
        second = gen.send(W.post(provider.url, first))
        second["body"]["messages"][0]["content"][0]["text"] += "x"
        with pytest.raises(W.Refused) as refused:
            W.post(provider.url, second)
        assert refused.value.message == SP.REFUSAL


# ---- same seed, same bytes ---------------------------------------------------------------------
@pytest.mark.parametrize("shape", W.SHAPES)
def test_same_seed_same_bytes_and_another_seed_other_bytes(runs, shape):
    assert bytes_of(run(shape)[0]) == bytes_of(runs[shape][0])
    assert bytes_of(run(shape, seed=2)[0]) != bytes_of(runs[shape][0])


def test_same_bytes_in_another_process_with_another_hash_seed():
    code = ("import hashlib,sys; sys.path[:0]=[%r,%r]; import test_workloads as T\n"
            "print(hashlib.sha256(b''.join(T.bytes_of(T.run(s,turns=4)[0]) for s in T.W.SHAPES)).hexdigest())"
            % (str(HERE), str(HERE.parent)))
    out = [subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120, check=True,
                          env={**os.environ, "PYTHONHASHSEED": n}).stdout.strip() for n in ("1", "2")]
    here = hashlib.sha256(b"".join(bytes_of(run(s, turns=4)[0]) for s in W.SHAPES)).hexdigest()
    assert out == [here, here]


# ---- no text from outside the file -------------------------------------------------------------
def test_generation_reads_no_file_and_no_environment(monkeypatch):
    answer = {"content": [{"type": "text", "text": "ok"}]}

    def generate():
        out = []
        for shape in W.SHAPES:
            gen = W.make(shape, 5, 4, TOKENS)
            out.append(next(gen))
            try:
                while True:
                    out.append(gen.send(dict(answer)))
            except StopIteration:
                pass
        return bytes_of(out)

    plain = generate()

    def refuse(*a, **k):
        raise AssertionError("workloads read something from outside")

    with monkeypatch.context() as m:
        m.setattr(builtins, "open", refuse)
        m.setattr(os, "environ", {})
        m.setattr(os, "getcwd", refuse)
        assert generate() == plain


def test_the_module_imports_only_what_cannot_bring_text_in():
    tree = ast.parse((HERE.parent / "workloads.py").read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module)
    assert names == {"__future__", "copy", "hashlib", "http.client", "json", "os", "random", "sys", "uuid", "argparse",
                     "strict_provider"}
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == "open"]


# ---- headers and parts, shape by shape ---------------------------------------------------------
@pytest.mark.parametrize("shape", CLAUDE)
def test_claude_shapes_carry_claude_codes_own_headers_and_first_block(runs, shape):
    for r in runs[shape][0]:
        h, body = r["headers"], r["body"]
        assert r["path"] == "/v1/messages?beta=true"
        for name in ("anthropic-version", "anthropic-beta", "x-app", "user-agent", "x-claude-code-session-id"):
            assert h[name]
        assert body["system"][0] == {"type": "text", "text": W.BILLING}
        assert W.BILLING.startswith("x-anthropic-billing-header:")
        user = json.loads(body["metadata"]["user_id"])
        assert {"device_id", "account_uuid", "session_id", "cc_entrypoint"} <= set(user)
        assert user["session_id"] == h["x-claude-code-session-id"]
        assert ("x-claude-code-agent-id" in h) == (shape in ("claude_agent", "claude_two_agents"))


@pytest.mark.parametrize("shape", ["claude_main", "claude_agent", "claude_two_agents", "claude_compacted", "claude_late"])
def test_working_chats_have_the_listed_parts(runs, shape):
    requests = runs[shape][0]
    assert requests
    for r in requests:
        body = r["body"]
        assert body["stream"] is True and len(body["tools"]) == 20
        assert body["thinking"] and body["safeguards"] == W.SAFEGUARDS
        assert "dangerous-tool-use-2026-09-03" in r["headers"]["anthropic-beta"]
        assert 1 <= len(markers(body)) <= 4
        assert "cache_control" in body["messages"][-1]["content"][-1]
    everything = set().union(*(kinds(r["body"]) for r in requests))
    assert {"text", "thinking", "tool_use", "tool_result"} <= everything
    systems = [i for i, m in enumerate(requests[-1]["body"]["messages"]) if m["role"] == "system"]
    assert systems and systems[-1] > 0


def test_messages_already_sent_stay_as_they_were(runs):
    requests = runs["claude_main"][0]

    def plain(body):
        return [SP.digest({**m, "content": SP._blocks(m["content"])}) for m in body["messages"]]

    assert len(requests) > 1
    for before, after in zip(requests, requests[1:]):
        assert plain(after["body"])[:len(before["body"]["messages"])] == plain(before["body"])


def test_two_agents_take_turns_in_one_session(runs):
    requests = runs["claude_two_agents"][0]
    agents = [r["headers"]["x-claude-code-agent-id"] for r in requests]
    assert len(set(agents)) == 2 and agents == agents[:2] * TURNS
    assert len({r["headers"]["x-claude-code-session-id"] for r in requests}) == 1
    assert requests[0]["body"]["messages"] != requests[1]["body"]["messages"]


def test_compacted_changes_the_first_message_half_way(runs):
    requests = runs["claude_compacted"][0]
    firsts = [json.dumps(r["body"]["messages"][0]["content"][0]["text"]) for r in requests]
    changes = [i for i in range(1, len(firsts)) if firsts[i] != firsts[i - 1]]
    assert changes == [TURNS // 2]
    assert "thinking" not in kinds(requests[TURNS // 2]["body"])


def test_late_starts_with_answers_and_without_unissued_thinking(runs):
    first = runs["claude_late"][0][0]["body"]
    assert sum(m["role"] == "assistant" for m in first["messages"]) >= 2
    assert {"tool_use", "tool_result"} <= kinds(first) and "thinking" not in kinds(first)


def test_small_is_one_short_request_without_tools(runs):
    requests = runs["claude_small"][0]
    assert len(requests) == 1 and "tools" not in requests[0]["body"] and len(W.wire(requests[0])) < 2_000


def test_check_has_only_the_first_block_and_half_have_fallback_check(runs):
    requests = runs["claude_check"][0]
    for r in requests:
        assert "tools" not in r["body"] and len(r["body"]["system"]) == 1
        assert not markers(r["body"])
    has = ["fallback_check" in json.loads(r["body"]["metadata"]["user_id"]) for r in requests]
    assert has == [False, True] * (TURNS // 2)


def test_plain_has_no_claude_headers_and_no_cache_markers(runs):
    requests = runs["anthropic_plain"][0]
    for r in requests:
        assert set(r["headers"]) == {"x-api-key", "content-type", "anthropic-version"}
        assert r["path"] == "/v1/messages"
        assert "cache_control" not in json.dumps(r["body"]) and W.BILLING not in json.dumps(r["body"])
        assert not {"metadata", "safeguards", "thinking"} & set(r["body"])
        assert all(m["role"] != "system" for m in r["body"]["messages"])
    assert {"tool_use", "tool_result"} <= kinds(requests[-1]["body"])


def test_openai_chat_is_the_chat_format(runs):
    requests = runs["openai_chat"][0]
    for r in requests:
        assert r["path"] == "/v1/chat/completions" and r["headers"]["authorization"].startswith("Bearer ")
        assert r["body"]["tools"][0]["type"] == "function" and r["body"]["messages"][0]["role"] == "system"
    last = requests[-1]["body"]["messages"]
    called = [c["id"] for m in last for c in m.get("tool_calls", [])]
    assert called and called == [m["tool_call_id"] for m in last if m["role"] == "tool"]


# ---- size and arguments ------------------------------------------------------------------------
@pytest.mark.parametrize("shape", ["claude_main", "anthropic_plain", "openai_chat"])
def test_the_last_request_is_about_the_asked_size(shape):
    requests = run(shape, turns=12, tokens=W.TOKENS)[0]
    assert 0.75 * W.TOKENS <= len(W.wire(requests[-1])) / 4 <= 1.35 * W.TOKENS


def test_every_kind_of_content_is_generated():
    text = [W.content(random.Random(1), 500, k) for k in range(5)]
    assert text[0].startswith("def ") and " worker=" in text[1] and text[2].startswith("diff --git")
    assert json.loads(text[3].split("\n}\n")[0] + "\n}")["items"] and ".py:" in text[4]
    assert (W.TURNS, W.TOKENS, W.FULL_TURNS, W.FULL_TOKENS) == (12, 32_000, 40, 256_000)


def test_a_next_request_needs_the_answer_and_a_wrong_shape_is_refused():
    gen = W.make("claude_main", 1, 3, TOKENS)
    next(gen)
    with pytest.raises(ValueError):
        next(gen)
    for bad in ({"shape": "codex", "seed": 1}, {"shape": "claude_main", "seed": 1, "turns": 0}):
        with pytest.raises(ValueError):
            W.make(**bad)
