#!/usr/bin/env python3
"""Made-up conversations for the lab (stdlib only). Every word is generated here from a seed; nothing is read.

Contract: specs/002-feature-evaluation/contracts/scorecard.md, "Made-up conversations". Notes:
docs/scorecard/lab-conversations.md.

`make(shape, seed, turns, tokens)` is a generator of requests. A request is
`{"path": ..., "headers": {...}, "body": {...}}`. Each next one is built from the provider's answer to the one before,
so the caller sends the answer back:

    gen = make("claude_main", seed=1)
    request = next(gen)
    request = gen.send(answer_of(status, raw))      # until StopIteration

`drive(gen, url)` does that against a server. The stand-in provider must be given this file's `responder`, or it never
asks for a tool: `StrictProvider(responder=workloads.responder)`.

The same seed gives the same bytes, given the same answers. A fresh StrictProvider gives the same answers again.
`python3 workloads.py [--full] [--seed N]` runs all nine shapes against the stand-in and fails on a refusal.
"""
from __future__ import annotations

import copy
import hashlib
import http.client
import json
import os
import random
import sys
import uuid

SHAPES = ("claude_main", "claude_agent", "claude_two_agents", "claude_compacted", "claude_late", "claude_small",
          "claude_check", "anthropic_plain", "openai_chat")
TURNS, TOKENS = 12, 32_000
FULL_TURNS, FULL_TOKENS = 40, 256_000

OPUS, SONNET, HAIKU = "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"
MADE_UP_KEY = "made-up-key"
# The fixed opening words of Claude Code's own first system block; the values after them are made up.
BILLING = "x-anthropic-billing-header: cc_version=0.0.0.lab; cc_entrypoint=cli;"
# Only values that Anthropic documents publicly. The last one pairs with the `safeguards` body field.
BETAS = ("interleaved-thinking-2025-05-14,context-management-2025-06-27,advanced-tool-use-2025-11-20,"
         "effort-2025-11-24,dangerous-tool-use-2026-09-03")
SAFEGUARDS = [{"type": "lab_made_up"}]          # the inner form is unverified; only "arrives as sent" matters

_WORDS = ("amber birch cobalt delta ember fjord garnet harbor indigo juniper kestrel lumen marble nickel onyx "
          "pebble quartz raven saffron teal umber violet walnut xenon yarrow zephyr").split()
_CLAUDE_TOOLS = ("Read", "Bash", "Grep", "Edit", "Write", "Glob", "Agent", "WebFetch", "WebSearch", "TodoWrite",
                 "NotebookEdit", "Skill", "ToolSearch", "TaskStop", "Monitor", "AskUserQuestion",
                 "mcp__lab__query", "mcp__lab__list", "mcp__lab__create", "mcp__lab__update")
_PLAIN_TOOLS = ("read_file", "run_command", "search_files", "edit_file")


# ---- generated content -------------------------------------------------------------------------
def _name(rng) -> str:
    return "%s_%s" % (rng.choice(_WORDS), rng.choice(_WORDS))


def _sentence(rng) -> str:
    return " ".join(rng.choice(_WORDS) for _ in range(rng.randint(6, 14))).capitalize() + "."


def _code(rng) -> str:
    fn, a, b = _name(rng), _name(rng), _name(rng)
    return ('def %s(%s, %s=None):\n    """%s"""\n\n    # %s\n    if %s is None:\n        %s = []\n'
            "    for item in %s:\n        %s.append(item * %d)    \n    return %s\n\n\n"
            % (fn, a, b, _sentence(rng), _sentence(rng), b, b, a, b, rng.randint(2, 99), b))


def _log(rng) -> str:
    line = "2030-01-%02dT%02d:%02d:%02dZ %s worker=%s %s\n" % (
        rng.randint(1, 28), rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59),
        rng.choice(("INFO", "WARN", "ERROR", "DEBUG")), rng.choice(_WORDS), _sentence(rng))
    return line * rng.choice((1, 1, 1, 5))


def _diff(rng) -> str:
    path = "src/%s/%s.py" % (rng.choice(_WORDS), _name(rng))
    at = rng.randint(1, 400)
    return ("diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -%d,4 +%d,4 @@\n     %s = load()\n-    %s(%s)\n"
            "+    %s(%s, strict=True)\n     return %s\n" % (path, path, path, path, at, at, _name(rng), _name(rng),
                                                         _name(rng), _name(rng), _name(rng), _name(rng)))


def _json(rng) -> str:
    rows = [{"id": rng.randint(1, 10 ** 6), "name": _name(rng), "active": rng.random() < 0.5, "note": _sentence(rng),
             "tags": None} for _ in range(3)]
    return json.dumps({"items": rows, "next": None}, indent=2) + "\n"


def _search(rng) -> str:
    return "src/%s/%s.py:%d:    %s = %s(%s)\n" % (rng.choice(_WORDS), _name(rng), rng.randint(1, 900), _name(rng),
                                                  _name(rng), _name(rng))


_KINDS = (_code, _log, _diff, _json, _search)


def content(rng, chars: int, kind: int) -> str:
    """About `chars` characters of one kind: code, logs, diffs, JSON or search output."""
    make_one, out, size = _KINDS[kind % len(_KINDS)], [], 0
    while size < chars:
        piece = make_one(rng)
        out.append(piece)
        size += len(piece)
    return "".join(out)


def _tools(names, claude: bool) -> list:
    out = []
    for name in names:
        tool = {"name": name, "description": "Made-up lab tool %s. %s" % (
            name, " ".join(_sentence(random.Random("tool:%s:%d" % (name, i))) for i in range(5))),
            "input_schema": {"type": "object", "properties": {"target": {"type": "string"}}, "required": ["target"]}}
        if claude and name.startswith("mcp__"):
            tool["defer_loading"] = True
        out.append(tool)
    return out


def _hex(rng, n: int) -> str:
    return "%0*x" % (n, rng.getrandbits(4 * n))


def _uuid(rng) -> str:
    return str(uuid.UUID(int=rng.getrandbits(128), version=4))


# ---- what the stand-in answers -----------------------------------------------------------------
def responder(ctx) -> dict:
    """For FakeProvider and StrictProvider: a tool call when there are tools, text on every fourth turn."""
    tools = [t["name"] for t in ctx.body.get("tools") or [] if "name" in t]
    if not tools or ctx.turn % 4 == 3:
        return {"content": [{"type": "text", "text": "Done with step %d." % ctx.turn}], "stop_reason": "end_turn"}
    seen = hashlib.sha256(json.dumps(ctx.body.get("messages"), sort_keys=True).encode()).hexdigest()
    return {"content": [{"type": "tool_use", "id": "toolu_lab_" + seen[:20], "name": tools[ctx.turn % 4 % len(tools)],
                         "input": {"target": "src/step_%d.py" % ctx.turn}}], "stop_reason": "tool_use"}


# ---- the conversations -------------------------------------------------------------------------
def _claude_headers(session: str, agent: str = "") -> dict:
    h = {"x-api-key": MADE_UP_KEY, "content-type": "application/json", "accept": "application/json",
         "anthropic-version": "2023-06-01", "anthropic-beta": BETAS, "anthropic-dangerous-direct-browser-access": "true",
         "user-agent": "claude-cli/0.0.0 (lab)", "x-app": "cli", "x-claude-code-session-id": session,
         "x-stainless-arch": "lab", "x-stainless-lang": "js", "x-stainless-os": "lab",
         "x-stainless-package-version": "0.0.0", "x-stainless-retry-count": "0", "x-stainless-runtime": "node",
         "x-stainless-runtime-version": "v0.0.0", "x-stainless-timeout": "600"}
    if agent:
        h["x-claude-code-agent-id"] = agent
    return h


def _user_id(device: str, account: str, session: str, **extra) -> str:
    return json.dumps({"device_id": device, "account_uuid": account, "session_id": session, "cc_entrypoint": "cli", **extra},
                      separators=(",", ":"))


def _text(text: str) -> dict:
    return {"type": "text", "text": text}


def _marked(messages: list) -> list:
    """The request's messages: one cache marker on the newest block, as Claude Code moves it. A system message that
    carries it is a block list; once the marker has moved on, it is a plain string."""
    out = copy.deepcopy(messages)
    last = out[-1]
    if isinstance(last["content"], str):
        last["content"] = [_text(last["content"])]
    last["content"][-1]["cache_control"] = {"type": "ephemeral"}
    return out


def _conversation(rng, turns: int, tokens: int, *, claude=True, session="", agent="", compact=False, late=False):
    """One Messages-format conversation of `turns` requests."""
    system_text = "You are a made-up lab assistant.\n" + content(rng, 6000, 0)
    tools = _tools(_CLAUDE_TOOLS if claude else _PLAIN_TOOLS, claude)
    earlier = turns // 2 if late else 0
    fixed = len(system_text) + len(json.dumps(tools))
    per = max(200, (tokens * 4 - fixed) // (turns + earlier))
    device, account = _hex(rng, 64), _uuid(rng)
    if claude:
        system = [_text(BILLING),
                  {**_text("You are a made-up lab agent."), "cache_control": {"type": "ephemeral"}},
                  {**_text(system_text), "cache_control": {"type": "ephemeral"}}]
        headers = _claude_headers(session, agent)
    else:
        system = system_text
        headers = {"x-api-key": MADE_UP_KEY, "content-type": "application/json", "anthropic-version": "2023-06-01"}

    def reminder():
        return {"role": "system", "content": "Made-up reminder. " + _sentence(rng), "output_config": {"effort": "medium"}}

    def opening(prefix: str):
        first = {"role": "user", "content": [_text(prefix), _text(content(rng, per, 0))]}
        return [first, reminder()] if claude else [first]

    messages = []
    for n in range(earlier):                   # answers the lab provider never made: no thinking blocks among them
        use = "toolu_hist_" + _hex(rng, 20)
        messages += [{"role": "user", "content": [_text("Earlier request %d. %s" % (n, _sentence(rng)))]},
                     {"role": "assistant", "content": [{"type": "tool_use", "id": use, "name": tools[0]["name"],
                                                        "input": {"target": "src/earlier_%d.py" % n}}]},
                     {"role": "user", "content": [{"type": "tool_result", "tool_use_id": use,
                                                   "content": content(rng, per, n)}]},
                     {"role": "assistant", "content": [_text("Earlier step %d done." % n)]}]
    messages += opening("Made-up task: " + _sentence(rng))

    for turn in range(turns):
        body = {"model": OPUS if claude else SONNET, "max_tokens": 32000, "stream": True,
                "system": copy.deepcopy(system), "tools": copy.deepcopy(tools),
                "messages": _marked(messages) if claude else copy.deepcopy(messages)}
        if claude:
            body.update({"metadata": {"user_id": _user_id(device, account, session)},
                         "thinking": {"type": "adaptive", "display": "summarized"},
                         "output_config": {"effort": "medium"},
                         "context_management": {"edits": [{"type": "clear_thinking_20251015", "keep": "all"}]},
                         "safeguards": copy.deepcopy(SAFEGUARDS)})
        answer = yield {"path": "/v1/messages?beta=true" if claude else "/v1/messages", "headers": dict(headers),
                        "body": body}
        if turn == turns - 1:
            return
        if answer is None:
            raise ValueError("send the provider's answer: each request is built from it")
        if compact and turn + 1 == turns // 2:
            # The first message changes, so every earlier message (and its thinking) goes.
            messages = opening("Made-up summary of the earlier work: " + " ".join(_sentence(rng) for _ in range(20)))
            continue
        messages.append({"role": "assistant", "content": copy.deepcopy(answer["content"])})
        uses = [b for b in answer["content"] if b.get("type") == "tool_use"]
        if uses:
            messages.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": b["id"], "content": content(rng, per, turn + i)}
                for i, b in enumerate(uses)]})
        else:
            messages.append({"role": "user", "content": [_text("Next: %s\n%s" % (_sentence(rng), content(rng, per, turn)))]})
        if claude and turn % 4 == 2:
            messages.append(reminder())


def _two_agents(rng, turns: int, tokens: int, session: str):
    agents = []
    for n in range(2):
        own = random.Random(rng.getrandbits(64))
        agents.append(_conversation(own, turns, tokens, session=session, agent="agent-" + _hex(own, 16)))
    requests = [next(g) for g in agents]
    for turn in range(turns):
        for n, gen in enumerate(agents):
            answer = yield requests[n]
            try:
                requests[n] = gen.send(answer)
            except StopIteration:
                pass


def _small(rng, session: str):
    yield {"path": "/v1/messages?beta=true", "headers": _claude_headers(session), "body": {
        "model": HAIKU, "max_tokens": 512, "stream": True,
        "system": [_text(BILLING), _text("Give a short made-up title.")],
        "messages": [{"role": "user", "content": [_text(_sentence(rng))]}],
        "metadata": {"user_id": _user_id(_hex(rng, 64), _uuid(rng), session)}}}


def _checks(rng, turns: int, session: str):
    """Permission checks, each on its own. Every second one has `fallback_check` in `metadata.user_id`."""
    device, account = _hex(rng, 64), _uuid(rng)
    for n in range(turns):
        extra = {"fallback_check": True} if n % 2 else {}
        yield {"path": "/v1/messages?beta=true", "headers": _claude_headers(session), "body": {
            "model": SONNET, "max_tokens": 64, "stream": False, "system": [_text(BILLING)],
            "messages": [{"role": "user", "content": [_text("Is this made-up command safe? ls src/%s" % _name(rng))]}],
            "metadata": {"user_id": _user_id(device, account, session, **extra)}}}


def _chat(rng, turns: int, tokens: int):
    """Chat completions. The stand-in only answers "OK" here, so the tool calls are made up on this side."""
    system = "You are a made-up lab assistant.\n" + content(rng, 6000, 0)
    tools = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                               "parameters": t["input_schema"]}} for t in _tools(_PLAIN_TOOLS, False)]
    per = max(200, (tokens * 4 - len(system) - len(json.dumps(tools))) // turns)
    messages = [{"role": "system", "content": system},
                {"role": "user", "content": "Made-up task: %s\n%s" % (_sentence(rng), content(rng, per, 0))}]
    for turn in range(turns):
        answer = yield {"path": "/v1/chat/completions",
                        "headers": {"authorization": "Bearer " + MADE_UP_KEY, "content-type": "application/json"},
                        "body": {"model": SONNET, "stream": False, "tools": copy.deepcopy(tools),
                                 "messages": copy.deepcopy(messages)}}
        if turn == turns - 1:
            return
        if answer is None:
            raise ValueError("send the provider's answer: each request is built from it")
        if turn % 2:
            messages += [{"role": "assistant", "content": answer["content"]},
                         {"role": "user", "content": "Next: %s\n%s" % (_sentence(rng), content(rng, per, turn))}]
        else:
            call = "call_lab_" + _hex(rng, 20)
            messages += [{"role": "assistant", "content": answer["content"], "tool_calls": [
                {"id": call, "type": "function", "function": {"name": _PLAIN_TOOLS[turn % len(_PLAIN_TOOLS)],
                                                             "arguments": json.dumps({"target": _name(rng)})}}]},
                {"role": "tool", "tool_call_id": call, "content": content(rng, per, turn)}]


def make(shape: str, seed: int, turns: int = TURNS, tokens: int = TOKENS):
    """The requests of one made-up chat. `tokens` is the rough size (4 characters each) of its last request.
    `claude_two_agents` has `turns` requests per agent; `claude_small` has one; `claude_check` has `turns` checks."""
    if shape not in SHAPES:
        raise ValueError("shape is one of %s" % ", ".join(SHAPES))
    if turns < 1:
        raise ValueError("turns is 1 or more")
    rng = random.Random("%s:%d" % (shape, seed))
    session = _uuid(rng)
    if shape == "claude_two_agents":
        return _two_agents(rng, turns, tokens, session)
    if shape == "claude_small":
        return _small(rng, session)
    if shape == "claude_check":
        return _checks(rng, turns, session)
    if shape == "openai_chat":
        return _chat(rng, turns, tokens)
    agent = "agent-" + _hex(rng, 16) if shape == "claude_agent" else ""
    return _conversation(rng, turns, tokens, claude=shape != "anthropic_plain", session=session, agent=agent,
                         compact=shape == "claude_compacted", late=shape == "claude_late")


# ---- sending -----------------------------------------------------------------------------------
def wire(request: dict) -> bytes:
    """The body as it is sent."""
    return json.dumps(request["body"], separators=(",", ":")).encode()


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__("%d %s" % (status, message))
        self.status, self.message = status, message


def answer_of(status: int, raw: bytes) -> dict:
    """What a client keeps of a response, plain or streamed, in either format. Raises `Refused` unless it is 200."""
    if status != 200:
        try:
            message = json.loads(raw)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            message = "unreadable error"
        raise Refused(status, message)
    if raw.lstrip().startswith(b"{"):
        out = json.loads(raw)
        return out["choices"][0]["message"] if "choices" in out else out
    blocks, stop = [], None
    for line in raw.decode().splitlines():
        if not line.startswith("data: ") or line == "data: [DONE]":
            continue
        event = json.loads(line[6:])
        kind = event.get("type")
        if kind == "content_block_start":
            blocks.append(dict(event["content_block"]))
        elif kind == "content_block_delta":
            delta = event["delta"]
            if delta["type"] == "input_json_delta":
                blocks[-1]["input"] = json.loads(delta["partial_json"])
            else:
                key = delta["type"][:-len("_delta")]
                blocks[-1][key] = blocks[-1].get(key, "") + delta[key]
        elif kind == "message_delta":
            stop = event["delta"].get("stop_reason")
    if stop is None:
        raise Refused(status, "the stream ended early")
    return {"role": "assistant", "content": blocks, "stop_reason": stop}


def post(url: str, request: dict, timeout: float = 120.0) -> dict:
    """Send one request to `url` (http://host:port) and return the answer."""
    host, port = url.split("//", 1)[1].rstrip("/").split(":")
    conn = http.client.HTTPConnection(host, int(port), timeout=timeout)
    try:
        conn.request("POST", request["path"], body=wire(request), headers=request["headers"])
        response = conn.getresponse()
        return answer_of(response.status, response.read())
    finally:
        conn.close()


def drive(requests, url: str) -> int:
    """Send a whole chat to `url`, each answer fed back. Returns the number of requests sent."""
    sent, request = 0, next(requests)
    while True:
        answer = post(url, request)
        sent += 1
        try:
            request = requests.send(answer)
        except StopIteration:
            return sent


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description="Run all nine shapes against the strict stand-in provider.")
    parser.add_argument("--full", action="store_true", help="%d turns at %d tokens" % (FULL_TURNS, FULL_TOKENS))
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import strict_provider
    turns, tokens = (FULL_TURNS, FULL_TOKENS) if args.full else (TURNS, TOKENS)
    failed = 0
    for shape in SHAPES:
        with strict_provider.StrictProvider(responder=responder) as provider:
            try:
                sent, error = drive(make(shape, args.seed, turns, tokens), provider.url), ""
            except Refused as exc:
                sent, error = len(provider.calls), str(exc)
            failed += bool(error or provider.refusals or provider.dropped_blocks)
            print("%-18s requests=%d refusals=%d dropped=%d %s"
                  % (shape, sent, len(provider.refusals), len(provider.dropped_blocks), error))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
