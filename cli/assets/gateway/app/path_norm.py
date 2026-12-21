"""path_norm: strip the leading ``./`` from the path field of ``find`` and ``grep -n`` output.

WHAT IS LEFT OF SPEC SECTION 4. The session-relative prefix is ``substring_hoist``'s
mechanism and whitespace and punctuation are ``tokenizer_norm``'s, so neither is here.
Backslash conversion saves no characters and changes which file a POSIX name means, and
``a/b/..`` is wrong behind a symlink, so neither is here. Duplicate slashes and ``/./``
never appeared in any real output measured, so they are not here either. The one rule
left is R1: a leading ``./`` on the path field of a listing line. See
docs/infra-savings/2026-12-21-multiline-set-path-norm.md for the evidence and the ceiling.

WHERE IT MAY TOUCH TEXT. Only a ``tool_result`` text block, only when the ``tool_use``
with the same id is a ``Bash`` call whose whole command is ``find`` or ``grep``/``rg -n``
(optionally piped through ``head``, ``tail``, ``sort`` or ``uniq``), and only the path
field of a line that is a path line, in a block where nearly every line is. Never a
``tool_use`` (it is read, never written), never a ``cat`` of a file that happens to hold
paths, never the content after ``path:LINE:``. A model copies content into an ``Edit``
``old_string``; it copies a path into a ``Read``, which resolves the same file either way.

WHAT STAYS. ``./cli.sh`` keeps its ``./`` (in Bash, ``cli.sh`` is a PATH lookup), and so
does any ``./`` before a remainder that starts with ``-`` or ``~`` or has no ``/``.
Paths under 20 characters are skipped (spec 4.3).

Pure and deterministic: the output is a function of the block's text and the producing
command only, so the same history rewrites to the same bytes on every turn (the cached
prefix does not move). Switching the mode ON mid-session rewrites blocks already cached:
that one-time cache write is the wiring owner's to account for, not hidden here.
"""

from __future__ import annotations

import hashlib
import re
import shlex
import threading
from collections import OrderedDict
from typing import Any, Mapping, Optional

import layer_kit as lk

LAYER = "path_norm"
RULES_VERSION = "pn1"
EST_BASIS = "one_token_per_stripped_dot_slash"   # a proxy: no tokenizer is available
MIN_PATH_CHARS = 20          # spec 4.3: shorter paths are skipped
MIN_LINES = 2                # a block of one line is not a listing
MIN_SHARE = 0.9              # share of non-empty lines that must be path lines
MAX_BLOCK_CHARS = 200_000    # a longer block is a paste: skipped, and it bounds the work
MAX_RESULT_BLOCKS = 400      # bounds the work on a very long history
_HIT = re.compile(r"^(?P<path>[^\s:][^:]*):(?P<n>\d+):(?P<rest>.*)$")


def path_field(line: str) -> Optional[tuple]:
    """(path, suffix, kind) for one output line, or None. ``listing``: the whole line is
    one token with a slash. ``hit``: ``path:LINE:content`` (suffix holds ``:LINE:content``)."""
    body = line.rstrip("\r\n")
    m = _HIT.match(body)
    if m:
        return m.group("path"), body[len(m.group("path")):], "hit"
    if body and not re.search(r"\s", body) and "/" in body and ":" not in body:
        return body, "", "listing"
    return None


def strip_lead_dot(path: str) -> tuple:
    """R1 on one path token: (new_path, strips). A ``./`` stays when the remainder has no
    ``/`` (PATH lookup), starts with ``-``, ``~`` or ``/``, or the path is under 20 chars."""
    if len(path) < MIN_PATH_CHARS:
        return path, 0
    q, n = path, 0
    while q.startswith("./"):
        rest = q[2:]
        if "/" not in rest or rest[0] in "-~/":
            break
        q, n = rest, n + 1
    return q, n


def rewrite_listing(text: str, want: str) -> Optional[tuple]:
    """Rewrite one block that is a listing of kind ``want`` ('listing' or 'hit').
    Returns (new_text, strips, paths_changed, chars_removed), or None when the block is
    not such a listing (then nothing may be touched)."""
    if len(text) > MAX_BLOCK_CHARS:
        return None
    lines = text.splitlines(keepends=True)
    pfs = [path_field(ln) for ln in lines]            # one regex pass per line, reused below
    non_empty = sum(1 for ln in lines if ln.strip())
    good = sum(1 for pf in pfs if pf and pf[2] == want)
    if non_empty < MIN_LINES or good / non_empty < MIN_SHARE:
        return None
    out, strips, changed, removed = [], 0, 0, 0
    for ln, pf in zip(lines, pfs):
        if pf is None or pf[2] != want:
            out.append(ln)
            continue
        new, n = strip_lead_dot(pf[0])
        if n:
            changed, strips, removed = changed + 1, strips + n, removed + len(pf[0]) - len(new)
        out.append(new + ln[len(pf[0]):])
    return "".join(out), strips, changed, removed


# ------------------------------------------------------------------ provenance

_OPS = set(";&|<>()")
_PIPE_OK = frozenset({"head", "tail", "sort", "uniq"})
_ARG_OK = re.compile(r"^(-\d+|-[A-Za-z]+|--[a-z][a-z-]*(=\d+)?|\d+)$")
_FIND_BAD = frozenset({"-exec", "-execdir", "-ok", "-okdir", "-printf", "-fprintf", "-fprint",
                       "-fprint0", "-fls", "-print0", "-delete"})
_GREPS = frozenset({"grep", "egrep", "rg"})


def producer_kind(cmd: Any) -> Optional[str]:
    """'listing' for a plain ``find``, 'hit' for ``grep``/``rg`` with ``-n`` and a file
    name on every line; None for anything else, including any shell syntax beyond one
    pipeline into head/tail/sort/uniq. Conservative on purpose: a miss costs a saving, a
    false accept rewrites text the model will copy."""
    if not isinstance(cmd, str) or not cmd.strip() or len(cmd) > 2000 or "\n" in cmd:
        return None
    try:
        toks = list(shlex.shlex(cmd, posix=True, punctuation_chars=True))
    except ValueError:
        return None
    if any("$" in t or "`" in t for t in toks):
        return None
    for i in range(len(toks) - 2):          # the one redirect allowed: 2>/dev/null
        if toks[i:i + 3] == ["2", ">", "/dev/null"]:
            toks[i:i + 3] = ["", "", ""]
    stages, cur = [], []
    for t in toks:
        if t == "":
            continue
        if t == "|":
            stages.append(cur)
            cur = []
        elif set(t) <= _OPS:
            return None
        else:
            cur.append(t)
    stages.append(cur)
    if any(not s for s in stages):
        return None
    for s in stages[1:]:
        if s[0] not in _PIPE_OK or not all(_ARG_OK.match(a) for a in s[1:]):
            return None
    head = stages[0]
    prog = head[0].rsplit("/", 1)[-1]
    if prog == "find":
        return None if _FIND_BAD & set(head) else "listing"
    if prog in _GREPS:
        shorts = "".join(a[1:] for a in head[1:] if a.startswith("-") and not a.startswith("--"))
        longs = {a.split("=")[0] for a in head[1:] if a.startswith("--")}
        bad = set("hcqlLzZ") & set(shorts) or longs & {"--no-filename", "--count", "--quiet", "--null",
                                                       "--files-with-matches", "--files-without-match"}
        if prog == "rg" and "I" in shorts:       # rg -I is --no-filename
            return None
        if "n" in shorts or "--line-number" in longs:
            return None if bad else "hit"
    return None


# ------------------------------------------------------------------------- memo


class Memo:
    """Bounded in-memory memo by content hash. It holds rewritten text, in this process
    only and never on disk (the owner's question on prompts on disk is open)."""

    def __init__(self, max_entries: int = 256, max_chars: int = 8_000_000) -> None:
        self.max_entries, self.max_chars = max_entries, max_chars
        self.hits = self.misses = self._chars = 0
        self._d: OrderedDict = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[tuple]:
        with self._lock:
            if key in self._d:
                self._d.move_to_end(key)
                self.hits += 1
                return self._d[key][0]
            self.misses += 1
            return None

    def put(self, key: str, value: tuple, size: int) -> None:
        with self._lock:
            if key in self._d:
                return
            self._d[key] = (value, size)
            self._chars += size
            while len(self._d) > self.max_entries or self._chars > self.max_chars:
                _, (_, old) = self._d.popitem(last=False)
                self._chars -= old


_MEMO = Memo()


def cached_rewrite(text: str, want: str, memo: Optional[Memo] = None) -> Optional[tuple]:
    memo = memo or _MEMO
    key = hashlib.sha256(f"{RULES_VERSION}\0{want}\0{text}".encode("utf-8", "surrogatepass")).hexdigest()
    hit = memo.get(key)
    if hit is not None:
        return hit or None
    r = rewrite_listing(text, want)
    memo.put(key, r or (), len(text) if r else 1)
    return r


# ------------------------------------------------------------------------ stage


def _fresh() -> dict:
    return {"results": 0, "eligible": 0, "changed_blocks": 0, "paths": 0, "strips": 0,
            "chars_removed": 0, "skipped": {}}


def _skip(st: dict, why: str) -> None:
    st["skipped"][why] = st["skipped"].get(why, 0) + 1


def _rewrite_text(text: Any, want: str, st: dict, memo: Optional[Memo]) -> Optional[str]:
    if not isinstance(text, str):
        return None
    r = cached_rewrite(text, want, memo)
    if r is None:
        _skip(st, "not_listing")
        return None
    st["eligible"] += 1
    if r[2] == 0:
        return None
    st["changed_blocks"] += 1
    st["paths"] += r[2]
    st["strips"] += r[1]
    st["chars_removed"] += r[3]
    return r[0]


def _rewrite_result(block: dict, want: str, st: dict, memo: Optional[Memo]) -> Optional[dict]:
    content = block.get("content")
    if isinstance(content, str):
        new = _rewrite_text(content, want, st, memo)
        return None if new is None else dict(block, content=new)
    if not isinstance(content, list):
        return None
    out, changed = [], False
    for part in content:
        new = (_rewrite_text(part.get("text"), want, st, memo)
               if isinstance(part, dict) and part.get("type") == "text" else None)
        out.append(part if new is None else dict(part, text=new))
        changed = changed or new is not None
    return dict(block, content=out) if changed else None


def transform(body: Any, mode: str, *, memo: Optional[Memo] = None) -> tuple:
    """(body, stats). The caller's own object comes back unless mode is 'on' and a block
    changed; the input is never mutated. Never raises."""
    st = _fresh()
    try:
        if mode not in ("shadow", "on") or not isinstance(body, dict) or not isinstance(body.get("messages"), list):
            return body, st
        msgs = body["messages"]
        cmds = {}                       # tool_use id -> command. READ only: a tool_use is never written.
        for m in msgs:
            if isinstance(m, dict) and m.get("role") == "assistant" and isinstance(m.get("content"), list):
                for b in m["content"]:
                    if isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "Bash":
                        inp = b.get("input")
                        cmds[b.get("id")] = inp.get("command") if isinstance(inp, dict) else None
        new_msgs = list(msgs)
        for i, m in enumerate(msgs):
            if not (isinstance(m, dict) and m.get("role") == "user" and isinstance(m.get("content"), list)):
                continue
            blocks = list(m["content"])
            for j, b in enumerate(blocks):
                if not (isinstance(b, dict) and b.get("type") == "tool_result"):
                    continue
                if st["results"] >= MAX_RESULT_BLOCKS:
                    _skip(st, "block_cap")
                    break
                st["results"] += 1
                want = None if b.get("is_error") else producer_kind(cmds.get(b.get("tool_use_id")))
                if want is None:
                    _skip(st, "is_error" if b.get("is_error") else "producer")
                    continue
                nb = _rewrite_result(b, want, st, memo)
                if nb is not None:
                    blocks[j] = nb
            if any(x is not y for x, y in zip(blocks, m["content"])):
                new_msgs[i] = dict(m, content=blocks)
        if mode == "on" and st["changed_blocks"]:
            return dict(body, messages=new_msgs), st
        return body, st
    except Exception:
        return body, dict(_fresh(), skipped={"error": 1})


def apply(body: Any, mode: str, *, session: str = "", sink: Any = None,
          memo: Optional[Memo] = None) -> tuple:
    """(body, LayerEvent or None). In 'shadow' the body is returned untouched and the event
    says what 'on' would have removed. The estimate is a proxy (EST_BASIS), never a count."""
    if mode not in ("shadow", "on"):
        return body, None
    with lk.timed() as t:
        new, st = transform(body, mode, memo=memo)
    applied = new is not body
    est = st["strips"] if st["strips"] else None
    ev = lk.LayerEvent(
        layer=LAYER, mode=mode, session=session, applied=applied,
        action="apply" if applied else ("shadow" if est else "skip:nothing_to_strip"),
        est_tokens_avoided=est, est_basis=EST_BASIS if est else None, overhead_ms=round(t.ms, 3),
        detail=dict(st, rules_version=RULES_VERSION, chars_removed=st["chars_removed"]))
    lk.emit(sink, ev)
    return new, ev
