"""Layer: local test generation, a request answered without a provider call (spec section 5).

WHAT IT DOES
------------
Matches ONE narrow kind of last user turn and answers it with a locally generated text:
  equality_assert   "Write an assert that add(2, 3) equals 5"        -> `assert add(2, 3) == 5`
  boundary_values   "Boundary values for f(n: int) where 1 <= n <= 100" -> the six boundary ints
Everything else returns None, and the caller sends the request to the model as before.

WHAT IT IS, AND IS NOT
----------------------
It answers instead of the provider, so it is NOT a body stage and `apply_more` cannot host it. It is a
pure library: `answer()` returns a `LocalReply` or None and writes only through the injected
`record_event`. The handler hook that would call it belongs to the decide-path owner (board hard
rule 1); it ships as a patch plus cover note and is not applied. Full reasoning, the response shapes
and the accounting: docs/infra-savings/2026-12-21-local-test-gen.md.

SAFETY
------
* Whole-turn anchored grammar, at most MAX_PROMPT_CHARS, checked before any pattern runs.
* Literal-only arguments (ints, strs, bools, None, lists, tuples, dicts of them), parsed with `ast` and
  rebuilt with `ast.unparse`; no float, no name, no call. The user's own expected value is the oracle.
* Refuses on any doubt: tools, tool_result, thinking, stop_sequences, unknown request fields, history,
  a system prompt that is not a bare persona line, a max_tokens too small for the answer.
* Never raises. off: nothing runs and nothing is counted. shadow: counts only. on: answers.
* Counts and sizes only. No prompt text, answer text or argument value reaches a counter or an event.
"""

from __future__ import annotations

import ast
import json
import re
import secrets
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import layers

LAYER = "local_test_gen"
BASIS = "lower_bound_chars_div_4"
ANSWERED_BY_HEADER = "x-cheaper-answered-by"
MAX_PROMPT_CHARS = 400
MAX_NODES = 40
MAX_DEPTH = 4
MAX_INT = 10 ** 15
MAX_STR = 80
MAX_PARAMS = 4
STREAM_CHUNK = 80
ALLOWED_KEYS = frozenset({"model", "messages", "max_tokens", "stream", "system", "temperature",
                          "top_p", "top_k", "metadata"})
REASONS = ("shape", "too_long", "no_match", "history", "unknown_field", "system", "content_block",
           "tool_result", "generate", "max_tokens", "error")

COUNTERS = layers.Counters()


@dataclass(frozen=True)
class Spec:
    pattern: str                      # equality_assert | boundary_values
    style: str = "assert"             # assert | pytest | unittest
    func: str = ""                    # dotted call target, or the function named in a signature
    call_src: str = ""                # unparsed, literal-only call
    expected_src: str = ""            # unparsed literal
    params: tuple = ()                # boundary_values: ((name, lo, hi), ...)


# ----------------------------------------------------------------------------- literals


def _lit_ok(node: Any, budget: list, depth: int = 0) -> bool:
    """True when `node` is a literal this layer will print: int, str, bool, None, and lists, tuples
    and dicts of them. No float (a model would not use bare equality), no name, no call, no set."""
    budget[0] -= 1
    if budget[0] < 0 or depth > MAX_DEPTH:
        return False
    if isinstance(node, ast.Constant):
        v = node.value
        if v is None or isinstance(v, bool):
            return True
        if isinstance(v, int):
            return abs(v) <= MAX_INT
        if isinstance(v, str):
            return len(v) <= MAX_STR and all(c.isprintable() or c in "\n\t" for c in v)
        return False
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return (isinstance(node.operand, ast.Constant) and type(node.operand.value) is int
                and abs(node.operand.value) <= MAX_INT)
    if isinstance(node, (ast.List, ast.Tuple)):
        return all(_lit_ok(e, budget, depth + 1) for e in node.elts)
    if isinstance(node, ast.Dict):
        return all(k is not None and _lit_ok(k, budget, depth + 1) and _lit_ok(v, budget, depth + 1)
                   for k, v in zip(node.keys, node.values))
    return False


def _roundtrips(node: Any) -> bool:
    """The printed form parses back to the same tree: nothing was lost or reshaped in `unparse`."""
    try:
        again = ast.parse(ast.unparse(node), mode="eval").body
        return ast.dump(again) == ast.dump(node)
    except Exception:
        return False


def _parse_literal(src: str) -> Optional[str]:
    """`src` unparsed, when it is exactly one acceptable literal; else None."""
    try:
        node = ast.parse(src.strip(), mode="eval").body
    except Exception:
        return None
    if isinstance(node, ast.Tuple) and not src.strip().startswith("("):
        return None                   # "returns 5, 6" is ambiguous prose, not a tuple
    if not _lit_ok(node, [MAX_NODES]) or not _roundtrips(node):
        return None
    return ast.unparse(node)


def _parse_call(src: str) -> Optional[tuple]:
    """(dotted target, unparsed call) when `src` is one call of a plain name on literal arguments."""
    try:
        node = ast.parse(src.strip(), mode="eval").body
    except Exception:
        return None
    if not isinstance(node, ast.Call):
        return None
    parts, f = [], node.func
    while isinstance(f, ast.Attribute):
        parts.append(f.attr)
        f = f.value
    if not isinstance(f, ast.Name):
        return None
    parts.append(f.id)
    budget = [MAX_NODES]
    if any(isinstance(a, ast.Starred) or not _lit_ok(a, budget) for a in node.args):
        return None
    if any(k.arg is None or not _lit_ok(k.value, budget) for k in node.keywords):
        return None
    if not _roundtrips(node):
        return None
    return ".".join(reversed(parts)), ast.unparse(node)


# ------------------------------------------------------------------ pattern 1: equality

_INTRO = re.compile(
    r"^(?:please\s+)?(?:write|generate|give\s+me|create|make|show\s+me)(?:\s+me)?\s+"
    r"(?:an?\s+|one\s+)?(?:(?:simple|quick|basic|python)\s+)*"
    r"(?:(?P<fw>pytest|unittest)\s+)?(?:(?:unit|python)\s+)?"
    r"(?:assert(?:ion)?(?:\s+statement)?|test(?:\s+case)?)"
    r"(?:\s+(?:that|for|checking|verifying|asserting|which\s+(?:checks|verifies|asserts)"
    r"|to\s+(?:check|verify)))*\s+(?:that\s+)?", re.I)
_CALL_HEAD = re.compile(r"`?([A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)\(")
_RELATION = re.compile(
    r"^`?\s*(?:==|=>|->|(?:that\s+)?(?:equals?|is\s+equal\s+to|returns?|should\s+(?:return|equal)"
    r"|gives?|evaluates\s+to|results\s+in|is))\s*", re.I)
_TAIL = re.compile(r"(?:,?\s+please)?[\s.!?]*$", re.I)


def _balanced_end(s: str, start: int) -> int:
    """Index just past the `)` that closes the `(` at `start`, honouring quotes; -1 when none."""
    depth, quote, i = 0, "", start
    while i < len(s):
        c = s[i]
        if quote:
            if c == "\\":
                i += 1
            elif c == quote:
                quote = ""
        elif c in "'\"":
            quote = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                return i + 1 if c == ")" else -1
            if depth < 0:
                return -1
        i += 1
    return -1


def _detect_equality(t: str) -> Optional[Spec]:
    m = _INTRO.match(t)
    if not m:
        return None
    rest = t[m.end():]
    h = _CALL_HEAD.match(rest)
    if not h:
        return None
    end = _balanced_end(rest, h.end() - 1)
    if end < 0:
        return None
    call = _parse_call(rest[h.start(1):end])
    tail = rest[end:].lstrip("`")
    rel = _RELATION.match(tail)
    if call is None or not rel:
        return None
    exp_src = tail[rel.end():]
    if exp_src.startswith("`") and exp_src.endswith("`") and len(exp_src) > 1:
        exp_src = exp_src[1:-1]
    exp = _parse_literal(exp_src)
    if exp is None:
        return None
    style = (m.group("fw") or "assert").lower()
    return Spec("equality_assert", style, call[0], call[1], exp)


def _gen_equality(s: Spec) -> str:
    singleton = {"None": "is None", "True": "is True", "False": "is False"}.get(s.expected_src)
    name = re.sub(r"[^a-z0-9_]", "_", s.func.lower().replace(".", "_"))
    if s.style == "unittest":
        body = (f"self.assertIsNone({s.call_src})" if s.expected_src == "None" else
                f"self.assertIs({s.call_src}, {s.expected_src})" if singleton else
                f"self.assertEqual({s.call_src}, {s.expected_src})")
        cls = "Test" + "".join(p.capitalize() for p in name.split("_") if p)
        return (f"import unittest\n\n\nclass {cls}(unittest.TestCase):\n    def test_{name}(self):\n"
                f"        {body}\n\n\nif __name__ == \"__main__\":\n    unittest.main()")
    line = f"assert {s.call_src} " + (singleton if singleton else f"== {s.expected_src}")
    if s.style == "pytest":
        return f"def test_{name}():\n    {line}"
    return line


# --------------------------------------------------------------- pattern 2: boundary values

_BOUNDARY = re.compile(
    r"^(?:please\s+)?(?:give\s+me|list|show\s+me|generate|what\s+are)\s+(?:the\s+)?boundary\s+"
    r"values?\s+(?:for|of)\s+`?(?:def\s+)?(?P<name>[A-Za-z_][A-Za-z0-9_]{0,40})"
    r"\((?P<params>[^()`]{1,120})\)(?:\s*->\s*int)?`?\s+(?:where|when|given|with|if)\s+"
    r"(?P<ranges>[^`]{1,160})$", re.I)
_PARAM = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]{0,30})\s*:\s*int\s*$")
_RANGE = re.compile(r"^\s*(-?\d{1,9})\s*<=\s*([A-Za-z_][A-Za-z0-9_]{0,30})\s*<=\s*(-?\d{1,9})\s*$")
_RANGE_SEP = re.compile(r"\s*(?:,|\band\b)\s*", re.I)


def _detect_boundary(t: str) -> Optional[Spec]:
    m = _BOUNDARY.match(t)
    if not m:
        return None
    names = []
    for raw in m.group("params").split(","):
        pm = _PARAM.match(raw)
        if not pm:
            return None
        names.append(pm.group(1))
    if not 0 < len(names) <= MAX_PARAMS or len(set(names)) != len(names):
        return None
    ranges = {}
    for raw in _RANGE_SEP.split(m.group("ranges").strip()):
        rm = _RANGE.match(raw)
        if not rm or rm.group(2) in ranges:
            return None
        lo, hi = int(rm.group(1)), int(rm.group(3))
        if lo > hi:
            return None
        ranges[rm.group(2)] = (lo, hi)
    if set(ranges) != set(names):
        return None
    return Spec("boundary_values", "assert", m.group("name"),
                params=tuple((n, *ranges[n]) for n in names))


def _gen_boundary(s: Spec) -> str:
    sig = ", ".join(f"{n}: int" for n, _, _ in s.params)
    cond = " and ".join(f"{lo} <= {n} <= {hi}" for n, lo, hi in s.params)
    lines = [f"# {s.func}({sig}), {cond}"]
    for n, lo, hi in s.params:
        vals = sorted({lo - 1, lo, lo + 1, hi - 1, hi, hi + 1})
        out = [v for v in vals if v < lo or v > hi]
        note = f"  # {' and '.join(str(v) for v in out)} are out of range" if out else ""
        lines.append(f"{n}_values = [{', '.join(str(v) for v in vals)}]{note}")
    return "\n".join(lines)


# ----------------------------------------------------------------------- detect, generate


def detect(text: Any) -> Optional[Spec]:
    """The pattern the whole of `text` is, or None. Reads nothing but `text`; pure."""
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_PROMPT_CHARS:
        return None
    t = _TAIL.sub("", text.strip())
    return _detect_equality(t) or _detect_boundary(t)


def generate(spec: Spec) -> Optional[str]:
    """The answer text for `spec` (a fenced Python block), or None when it does not check out."""
    try:
        code = _gen_equality(spec) if spec.pattern == "equality_assert" else _gen_boundary(spec)
        compile(code, "<local_test_gen>", "exec")
        return "```python\n" + code + "\n```"
    except Exception:
        return None


# ----------------------------------------------------------------------------- the gates

_PERSONA = re.compile(r"^you are an? [a-z ]{3,50}\.?$", re.I)
_FORMAT_WORDS = re.compile(r"\b(json|xml|yaml|csv|only|format|never|always|must|translat\w*|language|"
                           r"spanish|french|german|markdown|brief|concise)\b", re.I)


@dataclass(frozen=True)
class Plan:
    answer: Optional[str]
    pattern: Optional[str]
    reason: str                       # "ok" or one of REASONS
    in_chars: int = 0
    out_chars: int = 0
    stream: bool = False
    model: str = ""


def _persona_ok(s: Any) -> bool:
    return (isinstance(s, str) and len(s.strip()) <= 80 and bool(_PERSONA.match(s.strip()))
            and not _FORMAT_WORDS.search(s))


def _system_ok(system: Any) -> bool:
    """No system prompt, or one bare persona line. Anything longer may carry a format rule."""
    if system is None or system == "" or system == []:
        return True
    if isinstance(system, list):
        return (len(system) == 1 and isinstance(system[0], dict) and system[0].get("type") == "text"
                and _persona_ok(system[0].get("text")))
    return _persona_ok(system)


def _content_ok(content: Any) -> bool:
    """One string, or one plain text block. An image, document or tool block is not a plain ask."""
    if isinstance(content, str):
        return True
    return (isinstance(content, list) and len(content) == 1 and isinstance(content[0], dict)
            and content[0].get("type") == "text" and set(content[0]) <= {"type", "text", "cache_control"})


def plan(body: Any) -> Plan:
    """Decide for ONE request. Detection reads the last user turn only; every other check is an
    eligibility gate, and a gate that doubts refuses. Pure: no I/O, no counters, never raises."""
    try:
        if not lk.is_anthropic_messages(body):
            return Plan(None, None, "shape")
        text = lk.last_user_text(body)
        if len(text) > MAX_PROMPT_CHARS:
            return Plan(None, None, "too_long")
        spec = detect(text)
        if spec is None:
            return Plan(None, None, "no_match")
        pat = spec.pattern

        def refuse(reason: str) -> Plan:
            return Plan(None, pat, reason)

        if lk.last_user_has_tool_result(body):
            return refuse("tool_result")
        if set(body) - ALLOWED_KEYS:
            return refuse("unknown_field")          # tools, thinking, stop_sequences, output_config...
        if body.get("stream") not in (None, True, False):
            return refuse("shape")
        msgs = body["messages"]
        if len(msgs) != 1 or not isinstance(msgs[0], dict) or msgs[0].get("role") != "user":
            return refuse("history")
        if not _content_ok(msgs[0].get("content")):
            return refuse("content_block")
        if not _system_ok(body.get("system")):
            return refuse("system")
        answer = generate(spec)
        if answer is None:
            return refuse("generate")
        mt = body.get("max_tokens")
        if isinstance(mt, bool) or not isinstance(mt, int) or mt < lk.est_tokens(len(answer)):
            return refuse("max_tokens")             # a model would have been cut short here
        return Plan(answer, pat, "ok", len(text), len(answer), bool(body.get("stream")), body["model"])
    except Exception:
        return Plan(None, None, "error")


# ------------------------------------------------------------------------- wire shapes
# The Messages API shapes, from Anthropic's "Streaming messages" page (see the feasibility doc, section 3).
# One text block, end_turn, never a tool_use. `usage` is an ESTIMATE, sent to the caller only.


@dataclass(frozen=True)
class LocalReply:
    status: int
    media_type: str
    headers: dict
    content: bytes
    pattern: str
    stream: bool
    est_in_tokens: int
    est_out_tokens: int
    tokens_avoided: int               # a lower bound, basis BASIS; never a measurement


def _usage(in_tok: int, out_tok: int) -> dict:
    return {"input_tokens": in_tok, "output_tokens": out_tok,
            "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}


def build_message(text: str, model: str, in_tok: int, out_tok: int, msg_id: str) -> dict:
    return {"id": msg_id, "type": "message", "role": "assistant", "model": model,
            "content": [{"type": "text", "text": text}], "stop_reason": "end_turn",
            "stop_sequence": None, "usage": _usage(in_tok, out_tok)}


def _sse(event: str, data: dict) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data, separators=(',', ':'))}\n\n".encode("utf-8")


def build_sse(text: str, model: str, in_tok: int, out_tok: int, msg_id: str) -> bytes:
    """The documented event order: message_start, content_block_start, ping, text deltas,
    content_block_stop, message_delta (cumulative output_tokens), message_stop."""
    start = {"id": msg_id, "type": "message", "role": "assistant", "content": [], "model": model,
             "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": in_tok, "output_tokens": 1}}
    out = [_sse("message_start", {"type": "message_start", "message": start}),
           _sse("content_block_start", {"type": "content_block_start", "index": 0,
                                        "content_block": {"type": "text", "text": ""}}),
           _sse("ping", {"type": "ping"})]
    for i in range(0, len(text), STREAM_CHUNK):
        out.append(_sse("content_block_delta", {"type": "content_block_delta", "index": 0,
                                                "delta": {"type": "text_delta", "text": text[i:i + STREAM_CHUNK]}}))
    out += [_sse("content_block_stop", {"type": "content_block_stop", "index": 0}),
            _sse("message_delta", {"type": "message_delta",
                                   "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                                   "usage": {"output_tokens": out_tok}}),
            _sse("message_stop", {"type": "message_stop"})]
    return b"".join(out)


def build_reply(p: Plan, msg_id: Optional[str] = None) -> LocalReply:
    """A `LocalReply` for an answerable plan. The model id is the one the caller asked for."""
    mid = msg_id or "msg_" + secrets.token_hex(12)
    in_tok, out_tok = lk.est_tokens(p.in_chars), lk.est_tokens(p.out_chars)
    headers = {ANSWERED_BY_HEADER: LAYER, "x-cheaper-usage": "estimated", "cache-control": "no-cache"}
    if p.stream:
        media, content = "text/event-stream", build_sse(p.answer, p.model, in_tok, out_tok, mid)
    else:
        media = "application/json"
        content = json.dumps(build_message(p.answer, p.model, in_tok, out_tok, mid)).encode("utf-8")
    return LocalReply(200, media, headers, content, p.pattern or "", p.stream, in_tok, out_tok,
                      p.in_chars // 4 + p.out_chars // 4)


def _record(record_event: Optional[Callable], r: LocalReply, session: str, ctr: Any) -> None:
    """One layer_events row: calls_avoided is exact; tokens_avoided is a lower bound; no model, so
    dollars stay NULL (unknown). Counts and sizes only in `detail`."""
    if record_event is None:
        return
    try:
        record_event(LAYER, tokens_avoided=r.tokens_avoided, tokens_spent=0, calls_avoided=1,
                     model=None, token_class="in_tok", request_id=None, session=session, basis=BASIS,
                     detail={"pattern": r.pattern, "est_in_tokens": r.est_in_tokens,
                             "est_out_tokens": r.est_out_tokens, "stream": r.stream})
        ctr.bump(f"{LAYER}.recorded")
    except Exception:
        ctr.bump(f"{LAYER}.record_error")


def answer(body: Any, *, req_headers: Any = None, session: str = "", record_event: Optional[Callable] = None,
           family: str = "anthropic", env: Optional[Mapping[str, str]] = None, counters: Any = None,
           msg_id: Optional[str] = None) -> Optional[LocalReply]:
    """The single entry point. A `LocalReply` when mode is `on` and the request qualifies; None for
    everything else, and then the caller proceeds exactly as before. off: nothing runs, nothing is
    counted. shadow: counts `examined`, `matched.<pattern>`, `would_answer`, `refused.<reason>` only."""
    ctr = COUNTERS if counters is None else counters
    try:
        if family != "anthropic" or not isinstance(body, dict):
            return None
        mode = lk.layer_mode(LAYER, req_headers, env)
        if mode == "off":
            return None
        p = plan(body)
        ctr.bump(f"{LAYER}.examined")
        if p.pattern:
            ctr.bump(f"{LAYER}.matched.{p.pattern}")
        if p.answer is None:
            ctr.bump(f"{LAYER}.refused.{p.reason}")
            return None
        ctr.bump(f"{LAYER}.would_answer")
        if mode != "on":
            return None
        reply = build_reply(p, msg_id)
        ctr.bump(f"{LAYER}.answered")
        _record(record_event, reply, session, ctr)
        return reply
    except Exception:
        try:
            ctr.bump(f"{LAYER}.error")
        except Exception:
            pass
        return None

