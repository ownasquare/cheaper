"""dup_line: collapse a run of identical consecutive lines to the first line plus a count.

WHAT IT DOES
------------
A run of three or more consecutive lines that are byte-identical, and at least 10 characters
long once trimmed, becomes the first line of the run and one marker line:

    [previous line repeated 41 more times]

Two identical lines stay as they are. The collapse is LOSSLESS: the first line plus the count
rebuild the run exactly (`expand`), so nothing has to be kept anywhere for "the original". The
count is "more times", the wording Python's own traceback marker uses for the same thing.

THE RUN-FINDER IS PUBLIC. `find_runs(lines, key=...)` is the one place that defines "a run".
`tool_compress` imports it for logs and must not carry a second copy.

DECISIONS (each is a test in tests/test_dup_line.py)
----------------------------------------------------
* A line that is too short (a closing brace, a blank, anything under 10 characters after
  trimming) is never collapsed AND ends a run. Treating it as transparent would delete it:
  `A } A } A` would become "A x3" and the braces would be gone. Blank lines belong to `ws_norm`.
* Lines are compared exactly: indentation and trailing whitespace are content. A CR at the end
  of a line is part of that line, so a CRLF block collapses and keeps its CRLF.
* Read-tool output carries a line-number prefix (`   12→text`, or `cat -n`'s `12<TAB>text`), so
  identical source lines are never identical as printed. The finder compares the text AFTER the
  prefix (`number_key`). A block that is numbered is a FILE READ, which a harness edits by exact
  match on text the model copied from it, so the default is to leave it alone
  (`numbered="skip"`) and only count what it holds. `"keep"` collapses it anyway, keeping the
  first line's own number and never renumbering: the lines below keep the numbers they have in
  the file, and the gap is the count.
* Fenced code is skipped unless the fence is labelled as output (`LOG_FENCES`); an unlabelled
  fence is skipped. Whatever sits inside a skipped fence is never touched.
* A block that already holds a marker line (ours, or Python's `[Previous line repeated N more
  times]`, matched case-insensitively) is left alone, so the marker can never be confused with
  content, a second pass is a no-op, and a Python traceback is not marked twice.
* A run is collapsed only when it is shorter after the marker than before by at least
  MIN_NET_CHARS, so a 3-line run of 12-character lines (which the marker would make longer) is
  left as it is.
* No wall clock and no per-process state decide anything: the output is a pure function of
  (text, parameters), so the client's re-sent history gives the same bytes every turn and the
  provider's cached prefix does not move. The memo only skips recomputation; it is bounded, in
  memory, and a test shows the output is identical with it off.

WHAT IT DOES NOT DO
-------------------
It does not run on anything but `tool_result` blocks in `on` (user text is counted, never
changed), never on a result of a file-reading tool or of `cat`/`head`/`tail`..., never on a
result whose tool it cannot identify, never when the request carries `x-cheaper-literal`, and
never on assistant turns (rewriting those would break a signed thinking block). It finds
single-line runs only: a repeated two-line block (a warning's location and source line) is a
different pattern and is not seen. It imports nothing from `router.py`, `fingerprints_*`,
`store.py` or `metrics.py` and is called by nothing yet: wiring is its own small change.
"""

from __future__ import annotations

import hashlib
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Sequence

import layer_kit as lk

LAYER = "dup_line"
LITERAL_HEADER = "x-cheaper-literal"      # the siblings' own (array_trunc, loop_unroll): same name, same reading
MIN_RUN = 3                                # spec 3.2: "runs longer than two"
MIN_LEN = 10                               # spec 3.3: shorter lines are skipped (measured trimmed)
MIN_NET_CHARS = 16                         # a collapse must remove at least this many characters net
MAX_BLOCK_CHARS = 500_000                  # a longer block is not scanned (bounds the latency)
MAX_REQUEST_CHARS = 4_000_000              # cumulative, in message order, so it is deterministic
APPLY_SCOPES = ("tool_result",)
EST_BASIS = "chars_div_3_5_proxy_net_of_marker"
LOG_FENCES = frozenset({"log", "logs", "text", "txt", "console", "output", "stdout", "stderr",
                        "terminal", "plain", "plaintext"})
# Tools whose result is file content the model may quote back into an edit. Matched on the
# lower-cased tool name; a result whose tool_use is not in the request is skipped altogether.
_FILE_TOOL_WORDS = ("read", "view", "edit", "write", "patch", "cat", "open", "str_replace",
                    "file", "notebook")
_FILE_COMMANDS = frozenset({"cat", "head", "tail", "less", "more", "bat", "batcat", "nl", "tac",
                            "sed", "awk", "type", "view", "od", "xxd", "hexdump"})
_SHELL_TOOLS = ("bash", "shell", "terminal", "powershell", "run_command", "execute")

_MARKER = re.compile(r"^\[previous line repeated (\d+) more times\](\r?)$")
_MARKER_ANY = re.compile(r"^[ \t]*\[previous line repeated \d+ more times\][ \t\r]*$", re.I | re.M)
_NUM = re.compile(r"^\s*(\d+)(?:→|\t)")
_FENCE_OPEN = re.compile(r"^\s{0,3}(`{3,}|~{3,})\s*([^\s`]*)")
_CD_PREFIX = re.compile(r"^\s*cd\s+\S+\s*(?:&&|;)\s*")


# ----------------------------------------------------------------------------- the finder


@dataclass(frozen=True)
class Run:
    start: int          # index of the run's first line in the sequence given
    count: int          # consecutive identical lines, >= min_run
    text: str           # the compared content (the key of the first line)


def marker(n_more: int, eol: str = "") -> str:
    return f"[previous line repeated {n_more} more times]{eol}"


def find_runs(lines: Sequence[str], *, min_run: int = MIN_RUN, min_len: int = MIN_LEN,
              key=None) -> list:
    """Maximal runs of identical consecutive lines. `key` maps a line to the text that is
    compared (e.g. `number_key`); with none, lines are compared as they are. A run counts only
    when its content is at least `min_len` characters after trimming. A line that does not
    qualify ends the run before it and starts nothing, so it is never skipped over."""
    n, i, out = len(lines), 0, []
    while i < n:
        k = key(lines[i]) if key else lines[i]
        j = i + 1
        while j < n and (key(lines[j]) if key else lines[j]) == k:
            j += 1
        if j - i >= min_run and len(k.strip()) >= min_len:
            out.append(Run(i, j - i, k))
        i = j
    return out


def number_key(line: str) -> str:
    """The text of a Read-tool / `cat -n` line after its line-number prefix."""
    m = _NUM.match(line)
    return line[m.end():] if m else line


def is_numbered(lines: Sequence[str]) -> bool:
    """True when every non-blank line carries a strictly increasing line-number prefix, which is
    what a file read looks like. Two or more numbered lines are required."""
    prev, seen = -1, 0
    for ln in lines:
        if not ln.strip():
            continue
        m = _NUM.match(ln)
        if not m or int(m.group(1)) <= prev:
            return False
        prev, seen = int(m.group(1)), seen + 1
    return seen >= 2


def expand(text: str) -> str:
    """The exact inverse of a collapse, for tests and for a reader who wants the original."""
    out: list = []
    for ln in text.split("\n"):
        m = _MARKER.match(ln)
        if m and out:
            out.extend([out[-1]] * int(m.group(1)))
        else:
            out.append(ln)
    return "\n".join(out)


def _eligible(lines: Sequence[str]) -> list:
    """Per line: may a run here be collapsed? False on fence lines and inside a fence that is
    not labelled as output."""
    ok, fence = [True] * len(lines), None
    for i, ln in enumerate(lines):
        if fence is None:
            m = _FENCE_OPEN.match(ln)
            if m:
                ok[i] = False
                fence = (m.group(1)[0], len(m.group(1)), m.group(2).lower() in LOG_FENCES)
            continue
        ch, n, inside_ok = fence
        s = ln.strip()
        if s and set(s) == {ch} and len(s) >= n:
            ok[i], fence = False, None
        else:
            ok[i] = inside_ok
    return ok


# ---------------------------------------------------------------------------- the collapse


@dataclass(frozen=True)
class Collapse:
    text: str                    # the result; the input itself when nothing changed
    changed: bool
    reason: str = ""             # why it did not change: no_runs, numbered, marker_collision, too_large
    runs: int = 0                # runs collapsed
    lines_removed: int = 0
    chars_before: int = 0
    chars_after: int = 0
    est_tokens_avoided: int = 0  # an ESTIMATE (chars / 3.5, net of the marker), 0 when unchanged
    found_runs: int = 0          # runs that pass the net gate, whether or not the block changed
    found_est_tokens: int = 0    # what they would save: the shadow figure for a skipped block


_MEMO: "OrderedDict[tuple, Collapse]" = OrderedDict()
_MEMO_LOCK = threading.Lock()
_MEMO_MAX_ENTRIES = 1024
_MEMO_MAX_CHARS = 8_000_000
_memo_chars = 0


def clear_memo() -> None:
    global _memo_chars
    with _MEMO_LOCK:
        _MEMO.clear()
        _memo_chars = 0


def _size(c: Collapse) -> int:
    return len(c.text) if c.changed else 0


def _memo_put(k: tuple, v: Collapse) -> None:
    global _memo_chars
    if _size(v) > 1_000_000:
        return
    with _MEMO_LOCK:
        if k in _MEMO:
            _memo_chars -= _size(_MEMO[k])
        _MEMO[k] = v
        _MEMO.move_to_end(k)
        _memo_chars += _size(v)
        while len(_MEMO) > _MEMO_MAX_ENTRIES or _memo_chars > _MEMO_MAX_CHARS:
            _, old = _MEMO.popitem(last=False)
            _memo_chars -= _size(old)


def _collapse(text: str, min_run: int, min_len: int, min_net: int, numbered: str) -> Collapse:
    before = len(text)

    def same(reason: str, **kw) -> Collapse:
        return Collapse(text, False, reason, chars_before=before, chars_after=before, **kw)

    if before > MAX_BLOCK_CHARS:
        return same("too_large")
    lines = text.split("\n")
    if _MARKER_ANY.search(text):
        return same("marker_collision")
    num = is_numbered(lines)
    ok = _eligible(lines) if ("```" in text or "~~~" in text) else None
    chosen, a = [], 0
    while a < len(lines):                      # runs are searched inside each eligible stretch
        if ok is not None and not ok[a]:
            a += 1
            continue
        b = a
        while b < len(lines) and (ok is None or ok[b]):
            b += 1
        for r in find_runs(lines[a:b], min_run=min_run, min_len=min_len,
                           key=number_key if num else None):
            first = a + r.start
            mk = marker(r.count - 1, "\r" if lines[first].endswith("\r") else "")
            gone = sum(len(g) + 1 for g in lines[first + 1:first + r.count])
            if gone - (len(mk) + 1) >= min_net:
                chosen.append((first, r.count, mk))
        a = b
    if not chosen:
        return same("no_runs")
    out, pos = [], 0
    for first, count, mk in chosen:
        out.extend(lines[pos:first + 1])
        out.append(mk)
        pos = first + count
    out.extend(lines[pos:])
    new = "\n".join(out)
    est = max(0, lk.est_tokens(before) - lk.est_tokens(len(new)))
    if num and numbered != "keep":
        return same("numbered", found_runs=len(chosen), found_est_tokens=est)
    return Collapse(new, True, "", runs=len(chosen), lines_removed=sum(c - 1 for _, c, _ in chosen),
                    chars_before=before, chars_after=len(new), est_tokens_avoided=est,
                    found_runs=len(chosen), found_est_tokens=est)


def collapse_text(text: str, *, min_run: int = MIN_RUN, min_len: int = MIN_LEN,
                  min_net_chars: int = MIN_NET_CHARS, numbered: str = "skip",
                  memo: bool = True) -> Collapse:
    """Collapse every qualifying run in one block of text. Pure: the same (text, parameters)
    always gives the same bytes. A value that is not a str is returned unchanged."""
    if not isinstance(text, str):
        return Collapse(text, False, "not_text")           # type: ignore[arg-type]
    if not memo:
        return _collapse(text, min_run, min_len, min_net_chars, numbered)
    k = (hashlib.sha256(text.encode("utf-8", "surrogatepass")).digest(), min_run, min_len,
         min_net_chars, numbered)
    with _MEMO_LOCK:
        hit = _MEMO.get(k)
        if hit is not None:
            _MEMO.move_to_end(k)
    if hit is not None:
        # An unchanged block is stored without its text, so the caller's own text is returned.
        return hit if hit.changed else Collapse(text, False, hit.reason, chars_before=hit.chars_before,
                                                chars_after=hit.chars_after, found_runs=hit.found_runs,
                                                found_est_tokens=hit.found_est_tokens)
    res = _collapse(text, min_run, min_len, min_net_chars, numbered)
    _memo_put(k, res if res.changed else Collapse("", False, res.reason, chars_before=res.chars_before,
                                                  chars_after=res.chars_after, found_runs=res.found_runs,
                                                  found_est_tokens=res.found_est_tokens))
    return res


# ------------------------------------------------------------------------ the request body


def literal_marks(headers: Any = None) -> tuple:
    """`(all_literal, tool_names)` from `x-cheaper-literal`, read the way `array_trunc` reads it:
    `all` (or 1, true, yes) leaves the whole request as sent; `0`, `false`, `no`, `off` and an empty
    value mean nothing; anything else is a comma list of tool names whose results stay whole. Like the
    kill header it is per request, so a caller must keep it the same for a whole session."""
    raw = lk.header(headers, LITERAL_HEADER)
    if raw is None or raw.strip().lower() in ("", "0", "false", "no", "off"):
        return False, frozenset()
    parts = {p.strip().lower() for p in raw.split(",") if p.strip()}
    if parts & {"all", "1", "true", "yes"}:
        return True, frozenset()
    return False, frozenset(parts)


def _tool_uses(messages: list) -> dict:
    """tool_use id -> (lower-cased tool name, command or '') over the request's assistant turns."""
    out: dict = {}
    for m in messages:
        c = m.get("content") if isinstance(m, dict) and m.get("role") == "assistant" else None
        for b in (c if isinstance(c, list) else ()):
            if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("id"), str):
                inp = b.get("input")
                cmd = inp.get("command") if isinstance(inp, dict) else None
                out[b["id"]] = (str(b.get("name", "")).lower(), cmd if isinstance(cmd, str) else "")
    return out


def _tool_skip(name: str, command: str) -> str:
    """'' when a result of this tool may be collapsed, else the reason it may not: it is file
    content the model may quote back into an exact-match edit."""
    if any(w in name for w in _FILE_TOOL_WORDS):
        return "file_tool"
    if any(w in name for w in _SHELL_TOOLS):
        first = _CD_PREFIX.sub("", command).strip().split(None, 1)
        if first and first[0].rsplit("/", 1)[-1] in _FILE_COMMANDS:
            return "file_command"
    return ""


def _targets(messages: list):
    """(path, scope, tool_use_id, text) for every text a user turn holds. `path` is
    (message, block, sub-block) and locates the text again for the edit."""
    for mi, m in enumerate(messages):
        if not isinstance(m, dict) or m.get("role") != "user":
            continue
        c = m.get("content")
        if isinstance(c, str):
            yield (mi, None, None), "user_text", None, c
            continue
        for bi, b in enumerate(c if isinstance(c, list) else ()):
            if not isinstance(b, dict):
                continue
            if b.get("type") == "text" and isinstance(b.get("text"), str):
                yield (mi, bi, None), "user_text", None, b["text"]
            elif b.get("type") == "tool_result":
                rc, tid = b.get("content"), b.get("tool_use_id")
                if isinstance(rc, str):
                    yield (mi, bi, None), "tool_result", tid, rc
                for si, sb in enumerate(rc if isinstance(rc, list) else ()):
                    if isinstance(sb, dict) and sb.get("type") == "text" and isinstance(sb.get("text"), str):
                        yield (mi, bi, si), "tool_result", tid, sb["text"]


def scan(body: dict, *, apply_scopes=APPLY_SCOPES, numbered: str = "skip",
         literal_tools=frozenset()) -> tuple:
    """(edits, stats). `edits` maps a text's path to its collapsed text, for the blocks in
    `apply_scopes` only. `stats` holds counts and nothing that came from the prompt."""
    msgs = body["messages"]
    uses, edits, seen = _tool_uses(msgs), {}, 0
    st: dict = {"blocks": 0, "runs": 0, "lines_removed": 0, "est_tokens": 0, "found_runs": 0,
                "found_est_tokens": 0, "skipped": {}}

    def skip(why: str) -> None:
        st["skipped"][why] = st["skipped"].get(why, 0) + 1

    for path, scope, tid, text in _targets(msgs):
        if scope == "tool_result":
            why = "unknown_tool" if tid not in uses else _tool_skip(*uses[tid])
            if not why and uses[tid][0] in literal_tools:
                why = "literal_tool"
            if why:
                skip(why)
                continue
        if seen + len(text) > MAX_REQUEST_CHARS:           # cumulative in message order: stable
            skip("request_cap")
            continue
        seen += len(text)
        r = collapse_text(text, numbered=numbered)
        st["blocks"] += 1
        st["found_runs"] += r.found_runs
        st["found_est_tokens"] += r.found_est_tokens
        if r.changed and scope in apply_scopes:
            edits[path] = r.text
            st["runs"] += r.runs
            st["lines_removed"] += r.lines_removed
            st["est_tokens"] += r.est_tokens_avoided
        elif r.reason not in ("no_runs", ""):
            skip(r.reason)
        elif r.changed:
            skip("scope_" + scope)
    return edits, st


def _rebuild(body: dict, edits: dict) -> dict:
    """A copy of `body` with the edited texts in place. Only the path to each edited text is
    copied; every other message, block, `system` and `tools` stay the same objects, and every
    other key of an edited block (cache_control, is_error, tool_use_id) is kept."""
    msgs = list(body["messages"])
    for mi in sorted({p[0] for p in edits}):
        msg = msgs[mi]
        if isinstance(msg["content"], str):
            msgs[mi] = {**msg, "content": edits[(mi, None, None)]}
            continue
        content = list(msg["content"])
        for (_, bi, si), text in sorted((p, t) for p, t in edits.items() if p[0] == mi):
            cur = content[bi]
            if cur.get("type") == "text":
                content[bi] = {**cur, "text": text}
            elif si is None:
                content[bi] = {**cur, "content": text}
            else:
                sub = list(cur["content"])
                sub[si] = {**sub[si], "text": text}
                content[bi] = {**cur, "content": sub}
        msgs[mi] = {**msg, "content": content}
    return {**body, "messages": msgs}


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Any = None, apply_scopes=APPLY_SCOPES,
                numbered: str = "skip") -> tuple:
    """`(body, event)`. `body` is the caller's own object unless the mode is `on` and a block
    changed; `shadow` runs the whole decision, records what it would have done and changes
    nothing. `event` is None when the layer is off. Never raises."""
    mode = "off"
    try:
        mode = lk.layer_mode(LAYER, headers, env)
        if mode == "off" or provider != "anthropic" or not lk.is_anthropic_messages(body):
            return body, None
        all_literal, literal_tools = literal_marks(headers)
        if all_literal:
            ev = lk.LayerEvent(LAYER, mode, "skip:literal", False, session=session)
            lk.emit(sink, ev)
            return body, ev
        with lk.timed() as t:
            edits, st = scan(body, apply_scopes=apply_scopes, numbered=numbered,
                             literal_tools=literal_tools)
            new = _rebuild(body, edits) if (mode == "on" and edits) else body
        applied = new is not body
        if applied:
            action = "apply"
        elif mode == "shadow" and (edits or st["found_runs"]):
            action = "shadow"
        else:
            action = "skip:found_unapplied" if st["found_runs"] else "skip:no_runs"
        ev = lk.LayerEvent(LAYER, mode, action, applied, session=session,
                           est_tokens_avoided=st["est_tokens"] if edits else None,
                           est_basis=EST_BASIS if edits else None, overhead_ms=t.ms, detail=st)
        lk.emit(sink, ev)
        return new, ev
    except Exception as e:                                  # fail closed: the caller's own body
        ev = lk.LayerEvent(LAYER, mode, "skip:error", False, session=session, reason=type(e).__name__)
        lk.emit(sink, ev)
        return body, ev
