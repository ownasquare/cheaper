"""Layer `substring_hoist` (spec section 5): session-wide common-substring hoisting, as an INLINE ONLINE DICTIONARY.

A SHADOW-FIRST LIBRARY. Nothing in `app/` calls it yet. In `shadow` it never changes a request and writes no ledger row;
in `on` it rewrites only the zones in `CHEAPER_SUBSTRING_HOIST_ZONES` (default: the user's own text, never tool results).
Why that default, and every number behind it: docs/infra-savings/2026-12-21-substring-hoist-step-zero.md and
2026-12-21-substring-hoist.md.

THE DESIGN, AND WHY IT IS NOT THE SPEC'S TABLE
  The spec: extract repeated substrings into a reference table, send the table once, replace the text with pointers.
  A table that grows moves the provider's cached prefix (it sits at the front) or is uncached input (it sits at the
  end). Both cost more than they save. So there is NO table. The first rewritten use of a unit DEFINES it inline
  (`§3=/long/prefix§`); every later use is a pointer (`§3§`). The rewrite of block `i` depends only on blocks `0..i`,
  so a client that resends its history gets byte-identical bytes for the part it already sent, with no memo.

EVERY GATE IS CAUSAL, because a gate decided on the whole request flips once and costs a cache write of the whole history
(1.25x instead of 0.1x): a message-index floor before the first promotion, a char budget that stops the rewrite at a
block, a stop at the first block containing the delimiter, and a per-session ACTIVATION index (blocks before it stay
literal forever, so switching the layer on mid-session cannot move a warm prefix). Tested as prefix stability.

WHAT IT NEVER TOUCHES
  `system`, `tools`, every assistant block (`text`, `tool_use`, `thinking`, `redacted_thinking`: the model's own words
  and its signed blocks), images, documents, text blocks that carry `citations`. `cache_control` keys are copied through.
  Only USER messages are rewritten: user text (zone `text`) and `tool_result` text (zone `tool_result`).
  `tool_result` is the QUOTED zone: the model reads a path there and writes it into its next tool call, and a pointer
  copied into a tool call is a broken path. It is measured in `shadow` and left alone in `on` unless the operator
  names it. Whether a model expands a pointer correctly is UNVERIFIED.

UNITS (a deliberately small set, so the pass is linear and bounded)
  paragraphs (blank-line separated, >= 160 chars), lines (>= 48), and directory prefixes of path tokens (>= 32 chars).
  Whole duplicate tool results are NOT claimed (tool-result reuse is another layer); they are counted apart.
  Credential-shaped and private units (keys, tokens, JWTs, `.env` lines, PEM, emails, phones, SSNs, card numbers,
  high-entropy tokens) are never promoted, so they never get a pointer; a PEM block is skipped whole.

NET ACCOUNTING IS A FIXED TOKEN COST, NOT A CHAR RATIO: 4 tokens per pointer, 5 per definition wrapper, 60 for the
one-line legend (emitted once per request, in the block holding the first definition). Savings count the literal at
4.5 chars/token (a HIGH ratio: fewer tokens credited). There is no tokenizer in the tree, so every figure is an estimate
and says so (`BASIS`). A promotion must pay back its definition and the legend from what its prior sightings predict.
The ledger row is valued at `token_class="cache_read"`, the lowest rate; a net loss is written as `tokens_spent`.

KILL SWITCHES: CHEAPER_LAYER_SUBSTRING_HOIST = off | shadow | on (default off), CHEAPER_LAYERS_DISABLE=1,
x-cheaper-layers-off: substring_hoist|all. `x-cheaper-literal` (proposed here, not yet on origin/dev) skips one request.
Switching any of these MID-SESSION moves the prefix once (documented, not avoidable).

NEVER RAISES: a fault leaves the caller's own body unchanged and is counted. No prompt text is stored or logged; events
carry counts, sizes and reason names only. Analysis is local: no network, no model, no dependency.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk

LAYER = "substring_hoist"
DELIM = "\u00a7"                                   # the section sign
ENV_ZONES = "CHEAPER_SUBSTRING_HOIST_ZONES"
HEADER_LITERAL = "x-cheaper-literal"
ZONE_TEXT, ZONE_RESULT = "text", "tool_result"
ALL_ZONES = (ZONE_TEXT, ZONE_RESULT)
DEFAULT_ZONES = (ZONE_TEXT,)

POINTER_TOK, DEF_TOK, LEGEND_TOK = 4, 5, 60        # fixed token charges (estimates, deliberately high)
SAVE_CPT = 4.5                                     # HIGH chars/token: fewer tokens credited as saved
MIN_GAIN_TOK = 3                                   # a use must net this many tokens
MIN_LEN = int(math.ceil((MIN_GAIN_TOK + POINTER_TOK) * SAVE_CPT))      # 32 chars, derived, not chosen
MIN_LINE, MIN_PARA = 48, 160
MIN_MESSAGES = 6                                   # no promotion before this message index (short sessions)
CHAR_BUDGET = 400_000                              # rewritable chars processed per request; stops the rewrite
START_MAX_MESSAGES = 3                             # a session first seen longer than this starts mid-stream
MAX_SESSIONS = 512
BASIS = "est_cpt4.5_ptr4_def5_legend60"

LEGEND = ("[Shorthand in this conversation: " + DELIM + "n" + DELIM + " stands for the text written out once as "
          + DELIM + "n=text" + DELIM + " earlier. Always write the full text, never " + DELIM + "n" + DELIM
          + ", in any tool call.]")

# --------------------------------------------------------------------------- sensitive text

_SECRET_RES = (
    ("key", re.compile(
        r"sk-[A-Za-z0-9_\-]{16,}|sk_(?:live|test)_[A-Za-z0-9]{10,}|AKIA[0-9A-Z]{16}|ASIA[0-9A-Z]{16}"
        r"|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}"
        r"|AIza[0-9A-Za-z_\-]{30,}|npm_[A-Za-z0-9]{30,}")),
    ("jwt", re.compile(r"eyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{4,}")),
    ("bearer", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/\-]{16,}")),
    ("envline", re.compile(
        r"(?m)^\s*(?:export\s+)?[A-Z][A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL)[A-Z0-9_]*"
        r"\s*[=:]\s*\S{6,}")),
    ("assign", re.compile(
        r"(?i)(?:api[_-]?key|secret|token|passw(?:or)?d)[\"']?\s*[:=]\s*[\"']?[A-Za-z0-9/+_\-]{12,}")),
    ("pem", re.compile(r"-----BEGIN [A-Z ]*(?:PRIVATE KEY|CERTIFICATE|PGP)[A-Z ]*-----")),
    ("email", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
    ("phone", re.compile(r"(?<![\d.])(?:\+?1[ .\-]?)?\(?\d{3}\)?[ .\-]\d{3}[ .\-]\d{4}(?!\d)")),
    ("ssn", re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")),
)
_CARD_RE = re.compile(r"(?<!\d)(?:\d[ \-]?){13,19}(?!\d)")
_TOKENISH_RE = re.compile(r"[A-Za-z0-9+/_\-]{32,}")


def _luhn(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = ord(ch) - 48
        if alt:
            d *= 2
            d -= 9 if d > 9 else 0
        total += d
        alt = not alt
    return total % 10 == 0


def _entropy(s: str) -> float:
    n = len(s)
    freq: dict = {}
    for ch in s:
        freq[ch] = freq.get(ch, 0) + 1
    return -sum((c / n) * math.log2(c / n) for c in freq.values())


def sensitive(text: str) -> Optional[str]:
    """The NAME of the first sensitive class `text` matches, or None. Never returns or logs the match."""
    for name, rx in _SECRET_RES:
        if rx.search(text):
            return name
    for m in _CARD_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn(digits):
            return "card"
    for m in _TOKENISH_RE.finditer(text):
        tok = m.group(0)
        if any(c.isdigit() for c in tok) and any(c.isalpha() for c in tok) and _entropy(tok) >= 4.5:
            return "entropy"
    return None

# ------------------------------------------------------------------------------ the pass


def _digest(s: str) -> bytes:
    return hashlib.blake2b(s.encode("utf-8", "surrogatepass"), digest_size=8).digest()


def _gain(chars: int) -> float:
    """Estimated tokens one use of a `chars`-long unit saves, net of its pointer."""
    return chars / SAVE_CPT - POINTER_TOK


class _State:
    """Everything the pass remembers. Each field changes only by processing a block, in order."""

    def __init__(self) -> None:
        self.count: dict = {}              # unit key -> sightings so far
        self.table: dict = {}              # unit key -> pointer number
        self.banned: set = set()           # unit keys found sensitive: never promoted
        self.next_id = 1
        self.legend = False                # a definition was written in this request
        self.legend_pending = False        # ... in the block being rewritten right now
        self.zone = {z: {"uses": 0, "defs": 0, "gain": 0.0, "cost": 0.0} for z in ALL_ZONES}
        self.skips: dict = {}              # reason name -> count; never text
        self.chars = 0
        self.dup_chars = 0                 # whole-duplicate tool results: counted apart, never claimed
        self.seen_results: set = set()
        self.stopped: Optional[str] = None
        self.stopped_at: Optional[int] = None


def _skip(st: _State, reason: str) -> None:
    st.skips[reason] = st.skips.get(reason, 0) + 1


def _stop(st: _State, idx: int, reason: str) -> None:
    if st.stopped is None:
        st.stopped, st.stopped_at = reason, idx
        _skip(st, reason)


def _promote_ok(st: _State, key: Any, text: str, seen: int, idx: int) -> bool:
    """Causal: depends only on what earlier blocks and this block so far showed."""
    if idx < MIN_MESSAGES or key in st.banned:
        return False
    need = DEF_TOK + (0 if st.legend else LEGEND_TOK)
    if seen * _gain(len(text)) < need:               # its prior sightings must pay for its definition
        return False
    why = sensitive(text)
    if why is not None:
        st.banned.add(key)
        _skip(st, "sensitive:" + why)
        return False
    return True


def _define(st: _State, key: Any, text: str, zone: str) -> str:
    n = st.next_id
    st.next_id += 1
    st.table[key] = n
    z = st.zone[zone]
    z["defs"] += 1
    z["cost"] += DEF_TOK
    if not st.legend:
        st.legend = st.legend_pending = True
        z["cost"] += LEGEND_TOK
    return DELIM + str(n) + "=" + text + DELIM


def _use(st: _State, n: int, text: str, zone: str) -> str:
    z = st.zone[zone]
    z["uses"] += 1
    z["gain"] += _gain(len(text))
    return DELIM + str(n) + DELIM


def _consider(st: _State, key: Any, text: str, zone: str, idx: int) -> Optional[str]:
    n = st.table.get(key)
    if n is not None:
        return _use(st, n, text, zone)
    seen = st.count.get(key, 0)
    st.count[key] = seen + 1
    if _promote_ok(st, key, text, seen, idx):
        return _define(st, key, text, zone)
    return None


_PATH_RE = re.compile(r"(?<![\w/.~@+-])(?:/[\w.@+~-]+){3,}|(?<![\w/.~@+-])[\w.@+~-]+(?:/[\w.@+~-]+){2,}")
_PARA_SPLIT = re.compile(r"(\n{2,})")
_PEM_RE = _SECRET_RES[5][1]


def _path_pass(st: _State, line: str, zone: str, idx: int) -> str:
    """Hoist the directory prefix of path tokens. The longest prefix already defined wins; else the longest
    one whose prior sightings pay for it. Every ancestor is counted on every sighting, after the decision."""
    def sub(m: "re.Match") -> str:
        tok = m.group(0)
        cut = tok.rfind("/")
        if cut < MIN_LEN:
            return tok
        dirpart = tok[:cut]
        bounds = [i for i, ch in enumerate(dirpart) if ch == "/" and i >= MIN_LEN] + [len(dirpart)]
        prefs = sorted({dirpart[:i] for i in bounds}, key=len, reverse=True)
        existing = next((p for p in prefs if (b"D", p) in st.table), None)
        out = tok
        if existing is not None:
            out = _use(st, st.table[(b"D", existing)], existing, zone) + tok[len(existing):]
        else:
            chosen = next((p for p in prefs
                           if _promote_ok(st, (b"D", p), p, st.count.get((b"D", p), 0), idx)), None)
            if chosen is not None:
                out = _define(st, (b"D", chosen), chosen, zone) + tok[len(chosen):]
        for p in prefs:
            st.count[(b"D", p)] = st.count.get((b"D", p), 0) + 1
        return out
    return _PATH_RE.sub(sub, line)


def _rewrite_text(st: _State, text: str, zone: str, idx: int) -> str:
    if len(text) < MIN_LEN:
        return text
    if st.chars + len(text) > CHAR_BUDGET:
        _stop(st, idx, "budget")
        return text
    st.chars += len(text)
    if "-----BEGIN" in text and _PEM_RE.search(text):
        _skip(st, "pem_block")
        return text
    if zone == ZONE_RESULT:                                  # whole duplicates belong to tool-result reuse
        d = _digest(text)
        if d in st.seen_results:
            st.dup_chars += len(text)
            return text
        st.seen_results.add(d)
    out = []
    for seg in _PARA_SPLIT.split(text):
        if len(seg) < MIN_LEN:
            out.append(seg)
            continue
        if len(seg) >= MIN_PARA:
            r = _consider(st, (b"P", _digest(seg)), seg, zone, idx)
            if r is not None:
                out.append(r)
                continue
        lines = seg.split("\n")
        for j, ln in enumerate(lines):
            if len(ln) < MIN_LEN:
                continue
            if len(ln) >= MIN_LINE:
                r = _consider(st, (b"L", _digest(ln)), ln, zone, idx)
                if r is not None:
                    lines[j] = r
                    continue
            lines[j] = _path_pass(st, ln, zone, idx)
        out.append("\n".join(lines))
    res = "".join(out)
    if st.legend_pending:
        st.legend_pending = False
        res = LEGEND + "\n" + res
    return res

# --------------------------------------------------------------------------- walking a body


def _delim_in_json(obj: Any) -> bool:
    """True when any string in `obj` (keys included) holds the delimiter. Iterative and bounded: a structure
    too large to scan counts as a collision, so the layer fails closed."""
    stack, seen = [obj], 0
    while stack:
        cur = stack.pop()
        seen += 1
        if seen > 20000:
            return True
        if isinstance(cur, str):
            if DELIM in cur:
                return True
        elif isinstance(cur, dict):
            for k, v in cur.items():
                if isinstance(k, str) and DELIM in k:
                    return True
                stack.append(v)
        elif isinstance(cur, list):
            stack.extend(cur)
    return False


def _delim_in_blocks(content: Any) -> bool:
    if isinstance(content, str):
        return DELIM in content
    if not isinstance(content, list):
        return False
    for blk in content:
        if not isinstance(blk, dict):
            continue
        t = blk.get("type")
        if t == "text" and isinstance(blk.get("text"), str) and DELIM in blk["text"]:
            return True
        if t == "tool_use" and _delim_in_json(blk.get("input")):
            return True
        if t == "tool_result" and _delim_in_blocks(blk.get("content")):
            return True
    return False


def _rewrite_block(st: _State, blk: Any, zones: tuple, idx: int) -> Any:
    if not isinstance(blk, dict):
        return blk
    t = blk.get("type")
    if t == "text":
        s = blk.get("text")
        if not isinstance(s, str):
            return blk
        if DELIM in s:
            _stop(st, idx, "collision")
            return blk
        if ZONE_TEXT not in zones or blk.get("citations"):
            return blk
        new = _rewrite_text(st, s, ZONE_TEXT, idx)
        return blk if new == s else {**blk, "text": new}
    if t == "tool_result":
        c = blk.get("content")
        if isinstance(c, str):
            if DELIM in c:
                _stop(st, idx, "collision")
                return blk
            if ZONE_RESULT not in zones:
                return blk
            new = _rewrite_text(st, c, ZONE_RESULT, idx)
            return blk if new == c else {**blk, "content": new}
        if isinstance(c, list):
            subs = None
            for k, sb in enumerate(c):
                if st.stopped:
                    break
                if not (isinstance(sb, dict) and sb.get("type") == "text" and isinstance(sb.get("text"), str)):
                    continue
                s = sb["text"]
                if DELIM in s:
                    _stop(st, idx, "collision")
                    break
                if ZONE_RESULT in zones:
                    new = _rewrite_text(st, s, ZONE_RESULT, idx)
                    if new != s:
                        subs = subs if subs is not None else list(c)
                        subs[k] = {**sb, "text": new}
            return {**blk, "content": subs} if subs is not None else blk
        return blk
    if t == "tool_use" and _delim_in_json(blk.get("input")):
        _stop(st, idx, "collision")
    return blk


def _rewrite_user_content(st: _State, content: Any, zones: tuple, idx: int) -> Any:
    if isinstance(content, str):
        if DELIM in content:
            _stop(st, idx, "collision")
            return content
        if ZONE_TEXT not in zones:
            return content
        new = _rewrite_text(st, content, ZONE_TEXT, idx)
        return content if new == content else new
    if not isinstance(content, list):
        return content
    blocks = None
    for j, blk in enumerate(content):
        if st.stopped:
            break
        new = _rewrite_block(st, blk, zones, idx)
        if new is not blk:
            blocks = blocks if blocks is not None else list(content)
            blocks[j] = new
    return blocks if blocks is not None else content


@dataclass
class Plan:
    body: Any                         # the rewritten copy, or the very object passed in when nothing changed
    changed: bool
    zones: dict                       # zone -> {uses, defs, gain, cost}
    skips: dict                       # reason name -> count
    stopped: Optional[str]            # None | "collision" | "budget"
    stopped_at: Optional[int]         # message index
    entries: int                      # definitions written
    chars: int                        # rewritable chars processed
    dup_tok: float                    # whole-duplicate tool results, counted apart, NOT claimed
    gain_tok: float
    cost_tok: float
    net_tok: int                      # estimate; negative is a loss


def plan_rewrite(body: dict, *, zones: tuple = DEFAULT_ZONES, activation: int = 0) -> Plan:
    """The pass. Pure: same body, zones and activation give the same Plan. Block `i` is rewritten from blocks
    `0..i` only, so the rewrite of a resent history is byte-identical for the part already sent."""
    st = _State()
    msgs = body["messages"]
    out = list(msgs)
    changed = False
    for i, msg in enumerate(msgs):
        if st.stopped:
            break
        if i < activation or not isinstance(msg, dict):
            continue
        content = msg.get("content")
        if msg.get("role") != "user":                       # the model's own words: never rewritten
            if _delim_in_blocks(content):
                _stop(st, i, "collision")                   # a copied pointer, or the model's own use of the sign
            continue
        new = _rewrite_user_content(st, content, zones, i)
        if new is not content:
            out[i] = {**msg, "content": new}
            changed = True
    new_body = body
    if changed:
        new_body = dict(body)
        new_body["messages"] = out
    gain = sum(z["gain"] for z in st.zone.values())
    cost = sum(z["cost"] for z in st.zone.values())
    return Plan(new_body, changed, {k: dict(v) for k, v in st.zone.items()}, dict(st.skips), st.stopped,
                st.stopped_at, st.next_id - 1, st.chars, st.dup_chars / SAVE_CPT, gain, cost, int(gain - cost))


# ------------------------------------------------------------------------------- decoder

_PTR_RE = re.compile(DELIM + r"(\d+)(?:=([^" + DELIM + r"]*))?" + DELIM)


def expand_text(text: str, table: dict) -> str:
    """Restore one rewritten text. `table` carries definitions across blocks, in message order. A pointer seen
    before its definition raises ValueError: the pass must never produce one."""
    lead = LEGEND + "\n"
    if text.startswith(lead):
        text = text[len(lead):]

    def sub(m: "re.Match") -> str:
        n, d = int(m.group(1)), m.group(2)
        if d is not None:
            table[n] = d
            return d
        if n not in table:
            raise ValueError("pointer %d used before its definition" % n)
        return table[n]
    return _PTR_RE.sub(sub, text)


def expand_body(body: dict, *, until: Optional[int] = None) -> dict:
    """The inverse of the rewrite for user text and tool_result text, in message order, up to message index
    `until` (exclusive). Used by the tests; it is also what a response-side expander would start from."""
    table: dict = {}
    out = list(body["messages"])
    for i, msg in enumerate(body["messages"]):
        if until is not None and i >= until:
            break
        if not isinstance(msg, dict) or msg.get("role") != "user":
            continue
        c = msg.get("content")
        if isinstance(c, str):
            out[i] = {**msg, "content": expand_text(c, table)}
        elif isinstance(c, list):
            blocks = []
            for blk in c:
                if isinstance(blk, dict) and blk.get("type") == "text" and isinstance(blk.get("text"), str):
                    blk = {**blk, "text": expand_text(blk["text"], table)}
                elif isinstance(blk, dict) and blk.get("type") == "tool_result":
                    tc = blk.get("content")
                    if isinstance(tc, str):
                        blk = {**blk, "content": expand_text(tc, table)}
                    elif isinstance(tc, list):
                        blk = {**blk, "content": [
                            {**sb, "text": expand_text(sb["text"], table)}
                            if isinstance(sb, dict) and sb.get("type") == "text" and isinstance(sb.get("text"), str)
                            else sb for sb in tc]}
                blocks.append(blk)
            out[i] = {**msg, "content": blocks}
    new_body = dict(body)
    new_body["messages"] = out
    return new_body

# ------------------------------------------------------------------ session gate and the seam


class SessionGate:
    """Bounded per-session memory of ONE number: the message index from which rewriting may start.

    A session first seen with at most START_MAX_MESSAGES messages starts at 0. A session first seen later
    (the layer was switched on mid-session, or the gateway restarted) starts at its current length: every block
    already sent stays literal FOREVER, so switching on cannot move a warm cached prefix. A restart forgets the
    number, which costs one cache miss on a session that was already being rewritten: unavoidable without
    storing state, and said so in the doc."""

    def __init__(self, max_sessions: int = MAX_SESSIONS) -> None:
        self.max_sessions = max_sessions
        self._s: "OrderedDict[str, int]" = OrderedDict()
        self._lock = threading.Lock()

    def activation(self, session: str, n_messages: int) -> int:
        with self._lock:
            a = self._s.get(session)
            if a is None:
                a = 0 if n_messages <= START_MAX_MESSAGES else n_messages
                self._s[session] = a
            self._s.move_to_end(session)
            while len(self._s) > self.max_sessions:
                self._s.popitem(last=False)
            return a

    def reset(self) -> None:
        with self._lock:
            self._s.clear()

    def __len__(self) -> int:
        return len(self._s)


_GATE = SessionGate()


def gate() -> SessionGate:
    return _GATE


def zones_from_env(env: Optional[Mapping[str, str]]) -> tuple:
    raw = str((env or {}).get(ENV_ZONES, "")).lower()
    names = set(re.split(r"[,\s]+", raw))
    return tuple(z for z in ALL_ZONES if z in names) or DEFAULT_ZONES


@dataclass
class Ctx:
    mode: str
    applied: bool
    session: str
    plan: Optional[Plan]
    model: str
    record_event: Optional[Callable]
    detail: dict = field(default_factory=dict)
    would: bool = False               # shadow only: the ceiling pass found something to hoist


def _detail(plan: Plan, zones: tuple, act: int, n_msgs: int, ceiling: Optional[Plan]) -> dict:
    d = {"zones": list(zones), "activation": act, "msgs": n_msgs, "chars": plan.chars, "entries": plan.entries,
         "uses": sum(z["uses"] for z in plan.zones.values()), "net_tok": plan.net_tok,
         "gain_tok": round(plan.gain_tok, 1), "cost_tok": round(plan.cost_tok, 1),
         "dup_tok": round(plan.dup_tok, 1), "stopped": plan.stopped, "skips": plan.skips, "basis": BASIS}
    if ceiling is not None:      # shadow only: what the quoted zone would add, per zone, counts and tokens only
        d["ceiling"] = {k: {"uses": v["uses"], "defs": v["defs"], "net_tok": int(v["gain"] - v["cost"])}
                        for k, v in ceiling.zones.items()}
        d["ceiling_net_tok"] = ceiling.net_tok
    return d


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None,
                record_event: Optional[Callable] = None, model: str = "") -> tuple:
    """Same shape as `output_budget.pre_forward`: `(body, ctx)`. `headers` are the caller's ORIGINAL request
    headers (the upstream set has every `x-cheaper-*` stripped). Returns the caller's own body object unless the
    layer is `on` and something was hoisted. Never raises."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    new_body, reason, plan, ceiling, zones, act, n_msgs = body, "ineligible", None, None, (), 0, 0
    with lk.timed() as t:
        try:
            env_map = os.environ if env is None else env
            if provider != "anthropic":
                reason = "provider"
            elif not lk.is_anthropic_messages(body):
                reason = "shape"
            elif not session:
                reason = "no_session"
            elif lk.header(headers, HEADER_LITERAL) is not None:
                reason = "literal"
            else:
                n_msgs = len(body["messages"])
                zones = zones_from_env(env_map)
                if isinstance(body.get("context_management"), dict):
                    zones = tuple(z for z in zones if z != ZONE_RESULT)     # provider clearing could drop a definition
                if not zones:
                    reason = "trim_active"
                else:
                    act = _GATE.activation(session, n_msgs)
                    plan = plan_rewrite(body, zones=zones, activation=act)
                    reason = "ok" if plan.changed else "nothing_to_hoist"
                    if mode == "shadow":
                        ceiling = plan if set(zones) == set(ALL_ZONES) else plan_rewrite(
                            body, zones=ALL_ZONES, activation=act)
                    elif plan.changed:
                        new_body = plan.body
        except Exception as exc:                            # a fault never reaches the request
            reason, new_body, plan, ceiling = "error:" + type(exc).__name__, body, None, None
    applied = new_body is not body
    would = mode == "shadow" and ceiling is not None and ceiling.changed
    action = "apply" if applied else ("shadow" if (mode == "shadow" and reason == "ok") else "skip:" + reason)
    detail = _detail(plan, zones, act, n_msgs, ceiling) if plan is not None else {}
    if detail:
        detail["status"] = "applied" if applied else ("would_apply" if would else "no_fire")
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=reason, overhead_ms=t.ms, detail=detail,
        est_tokens_avoided=plan.net_tok if (plan is not None and plan.changed) else None,
        est_basis=BASIS if (plan is not None and plan.changed) else None))
    return new_body, Ctx(mode, applied, session, plan, model, record_event, detail, would)


def post_usage(ctx: Optional[Ctx], usage: Any, *, sink: Any = None) -> None:
    """One ledger row per request that was rewritten, once the provider has answered. Valued at `cache_read` (the
    lowest rate); a net loss is `tokens_spent`, never a negative.

    A SHADOW request that would have hoisted something writes a row too, the way `terminate_shadow` does: zero
    avoided, zero spent, and the hypothetical counts in `detail` (never text), so the share of real traffic this layer
    could reach can be read later. It claims no saving, so no dollar can come from it."""
    if ctx is None or ctx.plan is None or ctx.record_event is None:
        return
    if not ctx.applied and not ctx.would:
        return
    u = usage if isinstance(usage, Mapping) else {}
    if u.get("status") not in (None, 200) or u.get("usage_source") != "body":
        lk.emit(sink, lk.LayerEvent(LAYER, ctx.mode, "usage_unreported", ctx.applied, session=ctx.session))
        return
    if not ctx.applied:
        try:
            ctx.record_event(LAYER, tokens_avoided=0, tokens_spent=0, model=ctx.model, token_class="cache_read",
                             request_id=u.get("request_id"), session=ctx.session, basis=BASIS + ":shadow",
                             detail=ctx.detail)
            lk.emit(sink, lk.LayerEvent(LAYER, ctx.mode, "recorded_shadow", False, session=ctx.session))
        except Exception:
            lk.emit(sink, lk.LayerEvent(LAYER, ctx.mode, "record_error", False, session=ctx.session))
        return
    net = ctx.plan.net_tok
    if net == 0:
        return
    try:
        ctx.record_event(LAYER, tokens_avoided=max(net, 0), tokens_spent=max(-net, 0), model=ctx.model,
                         token_class="cache_read", request_id=u.get("request_id"), session=ctx.session,
                         basis=BASIS, detail=ctx.detail)
        lk.emit(sink, lk.LayerEvent(LAYER, ctx.mode, "recorded", True, session=ctx.session,
                                    est_tokens_avoided=net, est_basis=BASIS))
    except Exception:
        lk.emit(sink, lk.LayerEvent(LAYER, ctx.mode, "record_error", True, session=ctx.session))


def fold_shadow_details(details: Any) -> dict:
    """Fold the `detail` objects of this layer's ledger rows (shadow or applied) into one summary: counts, token
    estimates and reason names only. Pure: it reads nothing but the dicts it is given, so the share of real traffic
    the layer could reach is a query over rows, never a read of any text."""
    out: dict = {"requests": 0, "would_apply": 0, "applied": 0, "no_fire": 0, "unreadable": 0,
                 "ceiling_net_tok": 0, "skips": {}, "zones": {z: {"uses": 0, "defs": 0, "net_tok": 0} for z in ALL_ZONES}}
    for d in details:
        if not isinstance(d, dict) or d.get("status") not in ("would_apply", "applied", "no_fire"):
            out["unreadable"] += 1
            continue
        out["requests"] += 1
        out[d["status"]] += 1
        out["ceiling_net_tok"] += int(d.get("ceiling_net_tok") or d.get("net_tok") or 0)
        for z in ALL_ZONES:
            c = (d.get("ceiling") or {}).get(z) or {}
            for k in ("uses", "defs", "net_tok"):
                out["zones"][z][k] += int(c.get(k) or 0)
        for reason, n in (d.get("skips") or {}).items():
            out["skips"][reason] = out["skips"].get(reason, 0) + int(n)
    return out

