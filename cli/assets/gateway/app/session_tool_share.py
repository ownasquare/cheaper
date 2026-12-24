"""Layer: intra-session tool-result sharing (net-new spec section 2), as an OBSERVER.

WHAT THE SPEC ASKED FOR, AND WHY THIS DIFFERS
---------------------------------------------
The spec asked for an in-memory map of tool-call fingerprints to results, returning the stored
result for a duplicate "without re-execution". The gateway does not execute tools (the harness
does), so there is nothing to skip; and a saving can only come from rewriting a `tool_result` that
is byte-identical to an earlier one. Such a rewrite must be derivable from the request alone and
must repeat identically on every later request, or the provider's prefix check can fail the
request (docs/infra-savings/2026-12-20-session-tool-share-feasibility.md, section 4). A map with
eviction, a restart or a mid-session mode flip cannot promise that, so no map is kept.

WHAT THIS MODULE DOES
---------------------
It counts. For the tool results in the NEWEST user message it asks, against the history that the
same request carries: is this result byte-identical to an earlier one (and for which tool), did the
same call (name plus input) recur, and did the recurring call return different bytes. It changes
no byte of the request, keeps no state between requests, and writes one `layer_events` row per
request that carries a tool result, with `tokens_avoided = 0`: nothing was avoided. The would-have
figures live in the row's `detail`, never in a total (the pattern of `terminate_shadow`).

  off      the default: nothing is read
  shadow   observe
  on       there is no rewrite to turn on; treated as `shadow` and counted as `on_unsupported`

SIDE EFFECTS: eligibility is an ALLOWLIST of exact tool names, `CHEAPER_SESSION_TOOL_SHARE_TOOLS`
(comma separated, default empty). A blocklist cannot be complete, because MCP tool names are not
known here. Eligibility only labels a count; it cannot cause an action, because there is none.

ONLY THE NEWEST MESSAGE IS COUNTED. Every request re-sends the whole history, so counting
anything older would count the same duplicate again on every later request.

PRIVACY: a row holds counts, character sizes and tool names (40 characters at most). It never
holds tool input, tool output or any text.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional
from urllib.parse import quote

import layer_kit as lk

LAYER = "session_tool_share"
ALLOW_ENV = "CHEAPER_SESSION_TOOL_SHARE_TOOLS"
BASIS = "shadow_estimate"
EST_BASIS = "chars_div_4"       # a deliberately LOW token estimate (the metrics.py convention)

MIN_CHARS = 1024                # a stub costs ~150 characters, so a smaller result saves nothing
MAX_MESSAGES = 4000             # work bounds: past these the layer stands down, never slows a call
MAX_SCAN = 20000
MAX_CANDIDATES = 64             # the NEWEST this many are compared: the likeliest duplicate is recent
MAX_NEWEST = 256                # results in one turn
DEADLINE_MS = 100.0             # half the 200 ms budget; past it the layer stands down (`too_slow`)
MAX_INPUT_JSON = 65536
MAX_DUPS_LISTED = 6
MAX_NAME = 40


@dataclass
class Observation:
    reason: str                       # "ok" or why nothing was observed
    results: int = 0                  # tool_result blocks in the newest user message
    analysed: int = 0                 # of those, plain-text and not an error
    excluded: int = 0                 # image/document content, or is_error
    small: int = 0                    # analysed but under MIN_CHARS
    new_chars: int = 0                # characters of the analysed results
    dup_n: int = 0
    dup_chars: int = 0
    elig_n: int = 0
    elig_chars: int = 0
    repeat_call_n: int = 0            # same name+input as an earlier call
    repeat_changed_n: int = 0         # ... but the result is NOT identical to that call's earlier one
    dups: list = field(default_factory=list)
    thinking: bool = False            # a thinking block in history, or thinking requested
    cc_newest: bool = False           # a cache_control marker on the newest message
    cc_any: bool = False
    hist_msgs: int = 0
    hist_result_chars: int = 0

    def row_detail(self) -> dict:
        return {"results": self.results, "analysed": self.analysed, "excluded": self.excluded,
                "small": self.small, "new_chars": self.new_chars, "dup_n": self.dup_n,
                "dup_chars": self.dup_chars, "dup_tokens_est": self.dup_chars // 4,
                "elig_n": self.elig_n, "elig_chars": self.elig_chars,
                "repeat_call_n": self.repeat_call_n, "repeat_changed_n": self.repeat_changed_n,
                "dups": self.dups, "thinking": self.thinking, "cc_newest": self.cc_newest,
                "cc_any": self.cc_any, "hist_msgs": self.hist_msgs,
                "hist_result_chars": self.hist_result_chars, "est_basis": EST_BASIS}


def allowed_tools(env: Optional[Mapping[str, str]] = None) -> frozenset:
    """The exact tool names the operator named. Anything odd yields fewer names, never more."""
    env = os.environ if env is None else env
    raw = str(env.get(ALLOW_ENV, "") or "")
    names = [p.strip() for p in raw.split(",")][:64]
    return frozenset(n for n in names if n and len(n) <= 80)


def _text(block: dict) -> Optional[str]:
    """The plain text a tool_result carries, or None when it holds anything else."""
    c = block.get("content")
    if c is None:
        return ""
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        parts = []
        for x in c:
            if isinstance(x, dict) and x.get("type") == "text" and isinstance(x.get("text"), str):
                parts.append(x["text"])
            else:
                return None
        return "".join(parts)
    return None


def _call_key(name: str, inp: Any) -> Optional[str]:
    """A canonical (name, input) key, or None when the input is too large or not serialisable."""
    try:
        s = json.dumps(inp, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    except Exception:
        return None
    return None if len(s) > MAX_INPUT_JSON else name + "\x00" + s


def _sid(x: Any) -> Optional[str]:
    """An id usable as a dict key: a string, else None (a JSON list or object is unhashable)."""
    return x if isinstance(x, str) else None


def _remember(seen: dict, by_len: dict, tid: Any, txt: str) -> None:
    if tid is not None:
        seen[tid] = txt
    if len(txt) >= MIN_CHARS:
        by_len.setdefault(len(txt), []).append(txt)


def _clean_name(name: Any) -> str:
    """A tool name safe for a stored row: ASCII letters, digits and `_.:-`, at most MAX_NAME; `?` is the unnamed placeholder."""
    s = name if isinstance(name, str) else "?"
    return "".join(c if c.isascii() and (c.isalnum() or c in "_.:-?") else "_" for c in s[:MAX_NAME])


def _marked(block: Any) -> bool:
    """A `cache_control` marker on this block, or on a content item nested in it."""
    if not isinstance(block, dict):
        return False
    if "cache_control" in block:
        return True
    c = block.get("content")
    return isinstance(c, list) and any(isinstance(x, dict) and "cache_control" in x for x in c)


def _late(started: float) -> bool:
    return (time.perf_counter() - started) * 1000.0 > DEADLINE_MS


def analyse(body: Any, allow: frozenset = frozenset()) -> Observation:
    """Pure. Never mutates `body`. Compares the newest message's tool results with the history."""
    if not lk.is_anthropic_messages(body):
        return Observation("shape")
    msgs = body["messages"]
    if not msgs:
        return Observation("no_messages")
    if len(msgs) > MAX_MESSAGES:
        return Observation("too_large")
    last = msgs[-1]
    content = last.get("content") if isinstance(last, dict) else None
    if not isinstance(last, dict) or last.get("role") != "user" or not isinstance(content, list):
        return Observation("no_tool_result_turn")
    newest = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"]
    if not newest:
        return Observation("no_tool_result_turn")
    if len(newest) > MAX_NEWEST:
        return Observation("too_large")
    started = time.perf_counter()

    obs = Observation("ok", results=len(newest), hist_msgs=len(msgs), thinking=lk.has_thinking(body))
    uses: dict = {}       # tool_use id -> (name, call key)
    calls: dict = {}      # call key -> [tool_use id]
    seen: dict = {}       # tool_use id -> result text (plain text, not an error)
    by_len: dict = {}     # length -> [result text]
    scanned = 0
    for m in msgs[:-1]:
        c = m.get("content") if isinstance(m, dict) else None
        if not isinstance(c, list):
            continue
        for b in c:
            if not isinstance(b, dict):
                continue
            scanned += 1
            if scanned > MAX_SCAN:
                return Observation("too_large")
            if scanned % 64 == 1 and _late(started):
                return Observation("too_slow")
            if _marked(b):
                obs.cc_any = True
            t = b.get("type")
            if t == "tool_use":
                uid = _sid(b.get("id"))
                if uid is None:
                    continue                  # no id: no result can name it, and None must not alias
                name = b.get("name") if isinstance(b.get("name"), str) else "?"
                key = _call_key(name, b.get("input"))
                uses[uid] = (name, key)
                if key is not None:
                    ids = calls.setdefault(key, [])
                    ids.append(uid)
                    if len(ids) > MAX_CANDIDATES:
                        del ids[0]
            elif t in ("thinking", "redacted_thinking"):
                obs.thinking = True
            elif t == "tool_result" and not b.get("is_error"):
                txt = _text(b)
                if txt is not None:
                    obs.hist_result_chars += len(txt)
                    _remember(seen, by_len, _sid(b.get("tool_use_id")), txt)

    for b in newest:
        if _late(started):
            return Observation("too_slow")
        tid = _sid(b.get("tool_use_id"))
        name, key = uses.get(tid, (None, None)) if tid is not None else (None, None)
        txt = _text(b)
        if txt is None or b.get("is_error"):
            obs.excluded += 1
            continue
        n = len(txt)
        obs.analysed += 1
        obs.new_chars += n
        same_call_identical = None
        if key is not None:
            # only calls whose result has already been read: a parallel sibling is not an earlier call
            others = [i for i in calls.get(key, ()) if i != tid and i in seen]
            if others:
                obs.repeat_call_n += 1
                same_call_identical = any(seen[i] == txt for i in others)
                if not same_call_identical:
                    obs.repeat_changed_n += 1
        if n < MIN_CHARS:
            obs.small += 1
        elif any(t == txt for t in by_len.get(n, ())[-MAX_CANDIDATES:]):
            eligible = name in allow
            obs.dup_n += 1
            obs.dup_chars += n
            if eligible:
                obs.elig_n += 1
                obs.elig_chars += n
            if len(obs.dups) < MAX_DUPS_LISTED:
                obs.dups.append({"tool": _clean_name(name or "?"), "chars": n,
                                 "same_call": bool(same_call_identical), "eligible": eligible})
        _remember(seen, by_len, tid, txt)

    obs.cc_newest = any(_marked(b) for b in content)
    obs.cc_any = obs.cc_any or obs.cc_newest or any(
        isinstance(x, dict) and "cache_control" in x
        for part in (body.get("system"), body.get("tools")) if isinstance(part, list) for x in part)
    return obs


@dataclass
class Ctx:
    mode: str
    obs: Observation
    session: str
    ms: float


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None,
                session: str = "", sink: Any = None,
                env: Optional[Mapping[str, str]] = None) -> Optional[Ctx]:
    """Returns ctx, or None when the layer is off (nothing read, nothing recorded). The body is
    only read: the caller keeps its own object, and no mode ever replaces it."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return None
    with lk.timed() as t:
        if provider != "anthropic":
            obs = Observation("provider")
        else:
            try:
                obs = analyse(body, allowed_tools(env))
            except Exception as exc:          # a layer fault must never reach the request
                obs = Observation("error:" + type(exc).__name__)
    ok = obs.reason == "ok"
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, "shadow" if ok else "skip:" + obs.reason, False, session=session,
        reason=obs.reason, overhead_ms=t.ms, detail=obs.row_detail() if ok else {}))
    if mode == "on":
        lk.emit(sink, lk.LayerEvent(LAYER, mode, "on_unsupported", False, session=session,
                                    reason="no_rewrite_built"))
    return Ctx(mode, obs, session, t.ms)


def post_usage(ctx: Optional[Ctx], usage: Any, *, record_event: Any, model: str,
               sink: Any = None) -> None:
    """One ledger row for a request that carried a tool result. `tokens_avoided` is 0 ON PURPOSE:
    nothing was avoided. The would-have figures are in `detail`, so a layer total cannot include
    them. A request the upstream rejected is not recorded."""
    if ctx is None or ctx.obs.reason != "ok":
        return
    try:
        u = usage if isinstance(usage, Mapping) else {}
        if u.get("status") not in (None, 200):
            lk.emit(sink, lk.LayerEvent(LAYER, ctx.mode, "skip:upstream_status", False,
                                        session=ctx.session))
            return
        record_event(LAYER, tokens_avoided=0, tokens_spent=0, model=model,
                     request_id=u.get("request_id"), session=ctx.session, basis=BASIS,
                     detail=ctx.obs.row_detail())
        lk.emit(sink, lk.LayerEvent(LAYER, ctx.mode, "recorded", False, session=ctx.session))
    except Exception:
        lk.emit(sink, lk.LayerEvent(LAYER, ctx.mode, "record_error", False, session=ctx.session))


def _n(x: Any) -> int:
    return x if isinstance(x, int) and not isinstance(x, bool) and x >= 0 else 0


def summarize(details: Iterable) -> dict:
    """Totals over the `detail` of this layer's rows (dicts or JSON strings). Counts and sizes only.
    `dup_share_of_new_chars` is the share of newly arriving tool-result characters that were
    byte-identical to an earlier result in the same request; it is NOT a saving, and the saving
    it could become depends on how long each duplicate stays in context, which is not measured."""
    out = {"requests": 0, "unreadable": 0, "with_dup": 0, "results": 0, "new_chars": 0,
           "dup_n": 0, "dup_chars": 0, "dup_tokens_est": 0, "elig_n": 0, "elig_chars": 0,
           "repeat_call_n": 0, "repeat_changed_n": 0, "thinking_requests": 0,
           "cc_newest_requests": 0, "by_tool": {}, "by_tool_note": "listed dups only, at most "
           f"{MAX_DUPS_LISTED} per request: a lower bound", "dup_share_of_new_chars": None,
           "est_basis": EST_BASIS}
    for d in details:
        if isinstance(d, (str, bytes)):
            try:
                d = json.loads(d)
            except ValueError:
                d = None
        if not isinstance(d, dict):
            out["unreadable"] += 1
            continue
        out["requests"] += 1
        for k in ("results", "new_chars", "dup_n", "dup_chars", "dup_tokens_est", "elig_n",
                  "elig_chars", "repeat_call_n", "repeat_changed_n"):
            out[k] += _n(d.get(k))
        out["with_dup"] += 1 if _n(d.get("dup_n")) else 0
        out["thinking_requests"] += 1 if d.get("thinking") is True else 0
        out["cc_newest_requests"] += 1 if d.get("cc_newest") is True else 0
        for x in d.get("dups") if isinstance(d.get("dups"), list) else []:
            if isinstance(x, dict) and isinstance(x.get("tool"), str):
                t = out["by_tool"].setdefault(x["tool"][:MAX_NAME], {"n": 0, "chars": 0})
                t["n"] += 1
                t["chars"] += _n(x.get("chars"))
    if out["new_chars"]:
        out["dup_share_of_new_chars"] = round(out["dup_chars"] / out["new_chars"], 4)
    return out


def main(argv: Optional[list] = None) -> int:
    """Read-only report over the gateway ledger: `python3 session_tool_share.py --db PATH`."""
    import argparse
    ap = argparse.ArgumentParser(description="session_tool_share shadow rows, read-only.")
    ap.add_argument("--db", default=os.environ.get("CHEAPER_DB") or os.path.join(
        os.path.expanduser("~"), ".cheaper", "metrics.db"))
    ap.add_argument("--since", type=float, default=None, help="epoch seconds")
    a = ap.parse_args(argv)
    try:
        c = sqlite3.connect("file:" + quote(a.db) + "?mode=ro", uri=True, timeout=2.0)
        try:
            sql = "SELECT detail FROM layer_events WHERE layer = ?"
            params: list = [LAYER]
            if a.since is not None:
                sql += " AND ts >= ?"
                params.append(a.since)
            rows = [r[0] for r in c.execute(sql, params).fetchall()]
        finally:
            c.close()
    except sqlite3.Error as exc:
        print("cannot read the ledger: " + type(exc).__name__, file=sys.stderr)
        return 2
    print(json.dumps(summarize(rows), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
