"""Shared engine for the advisory context-block scorers (kind "advise", group "Context").

WHAT THIS IS
------------
Eleven layers (age_density_drop, recency_reorder, density_sum, age_compress, window_slide, freq_reorder,
msg_reorder, freq_compress, sim_merge, eviction_predict, preflight_budget) each look at the blocks of a
request and say which ones they WOULD drop, summarize, compress, reorder, merge or evict. None of them edits
the request: `pre_forward` always returns the caller's own body, and records counts, sizes and estimated
tokens (never text) in the event. The existing pruning layers stay the deciders.

A layer is only a pure `score(blocks, config) -> Advice` plus a table of tunable parameters. This module owns
everything else: block splitting, per-block features, the reference detector, the keep-set, history, the
kill switch, the event and the overhead timer.

BLOCKS
------
`split_blocks(body)` reads `system`, then every message in order, and yields one Block per text block, per
tool_use and per tool_result. It reads the body and never mutates it (tool results are read-only input).

  turn     the number of human user messages seen so far (a user message that holds only tool_results is not
           human). System blocks are turn 0.
  tokens   estimated, chars / 3.5. There is no tokenizer in the gateway; every number says so.
  density  tokens / distinct tokens (distinct words of 3+ chars). A block that repeats itself (a log, a table
           of near-identical rows) has a high density; varied prose is near 1.5 to 2.
  age      turns since the block was last REFERENCED (see below), or since it was written when never
           referenced. Derived from the body alone: the gateway is stateless and there is no clock.

THE REFERENCE DETECTOR (one shared, deterministic rule; no embeddings)
----------------------------------------------------------------------
A block's signature is its RARE words (a word of 4+ characters, not a stop word, that occurs in at most
`rare_df` blocks of the request, default 3) plus its IDENTIFIERS (snake_case, camelCase or dotted names and
file paths of 5+ characters). A LATER block in a later message REFERENCES block i when it holds at least one
of i's identifiers, or at least `ref_overlap` (default 2) of i's rare words. The most recent human turn that
holds such a later block is the block's last reference turn. Same body in, same references out.

THE KEEP-SET (a block with a reason here is never marked, by any layer; the reasons are counted)
-----------------------------------------------------------------------------------------------
current_turn (the last human message and everything after it), directive, error, open_item, cache_control,
required (a [keep] / [required] marker or a keep/required flag), unresolved_tool (a tool_use with no
tool_result yet, and the tool_result of a still-open exchange), tool_pair (the other half of a protected
pair), position (an ordered step, a tool block or the first block of the request: its place is its meaning).
System blocks are protected by default (`system`); the two system-reorder layers opt in to read them.

HISTORY
-------
The layers that need frequency across requests read it ONLY through `fn(kind, key) -> dict | None`
(`set_history_provider`, or `history_provider=` on `pre_forward`), exactly like `sampling_plan`. Nothing
installs one today, so those layers record `skip:no_history` and never invent a number. A record needs an
integer `n` and, for `ref_rate`, a float `rate` in 0..1.

CONFIGURATION
-------------
Every threshold the owner did not give is a PLACEHOLDER, read from `CHEAPER_<LAYER>_<NAME>` (for example
CHEAPER_AGE_DENSITY_DROP_MIN_AGE) and clamped to its range. The doc of each layer lists them and labels them.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import task_class as tc

CHARS_PER_TOKEN = 3.5
BASIS = "chars_over_3.5_no_tokenizer_advisory"
LITERAL_HEADER = "x-cheaper-literal"
MAX_BLOCKS = 400                 # beyond this the request is skipped whole (a bound, so the cost stays flat)
MAX_BLOCK_CHARS = 60_000         # a longer block is read at its two ends only
MAX_WORDS_PER_BLOCK = 600
RAW_ACTIONS = ("drop", "summarize", "compress", "reorder", "merge", "evict", "truncate")
SHARED_PARAMS = {                # name: (default, low, high); every default is a PLACEHOLDER
    "min_tokens": (40, 1, 100_000),
    "rare_df": (3, 1, 50),
    "ref_overlap": (2, 1, 20),
    "max_marks": (50, 1, 400),
    "min_n": (50, 1, 10_000_000),   # observations a history rate must rest on
}


# ------------------------------------------------------------------------------ history provider
_HISTORY: Optional[Callable[[str, str], Any]] = None


def set_history_provider(fn: Optional[Callable[[str, str], Any]]) -> None:
    """Install `fn(kind, key) -> dict | None` (kind `ref_rate`, key `<task_class>:<block sha>` or
    `<task_class>:seg:<segment sha>`), or None to go back to "no data". Nothing installs one today."""
    global _HISTORY
    _HISTORY = fn


def history(kind: str, key: str, provider: Optional[Callable] = None) -> Optional[dict]:
    """The provider's record or None. A fault, a non-dict or a record without an integer `n` is no data."""
    fn = provider or _HISTORY
    if fn is None:
        return None
    try:
        rec = fn(kind, key)
        n = rec.get("n") if isinstance(rec, dict) else None
        if not isinstance(n, int) or isinstance(n, bool):
            return None
        return rec
    except Exception:
        return None


# ------------------------------------------------------------------------------ configuration
class Config:
    """Thresholds for one layer on one request, plus the facts every scorer may read.

    `get(name)` returns the value of a parameter (default, or the CHEAPER_<LAYER>_<NAME> override clamped
    to its range). The attributes below are facts about the request, filled by `pre_forward`."""

    def __init__(self, layer: str, params: Mapping[str, tuple], env: Optional[Mapping[str, str]] = None,
                 **facts: Any) -> None:
        self.layer = layer
        env = os.environ if env is None else env
        self.values: dict = {}
        for name, (default, lo, hi) in {**SHARED_PARAMS, **dict(params)}.items():
            self.values[name] = _env_num(env, "CHEAPER_%s_%s" % (layer.upper(), name.upper()), default, lo, hi)
        self.task = facts.get("task", tc.DEFAULT)
        self.current_turn = facts.get("current_turn", 0)
        self.model = facts.get("model", "")
        self.history = facts.get("history")
        self.request_tokens = facts.get("request_tokens", 0)
        self.tools_tokens = facts.get("tools_tokens", 0)
        self.prices = facts.get("prices")
        self.env = env

    def get(self, name: str) -> Any:
        return self.values[name]


def _env_num(env: Mapping[str, str], name: str, default: Any, lo: Any, hi: Any) -> Any:
    raw = env.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        v = float(str(raw).strip())
        if not math.isfinite(v):
            return default
        v = min(max(v, lo), hi)
        return int(v) if isinstance(default, int) else v
    except (TypeError, ValueError):
        return default


@dataclass
class Advice:
    """What a scorer would do. `marked` is [(block index, action, reason)]; `saved_estimate` is tokens
    (0 for a reorder). `skip` is a reason when the layer could not decide (for example `no_history`)."""
    marked: list = field(default_factory=list)
    saved_estimate: int = 0
    skip: str = ""
    detail: dict = field(default_factory=dict)


# ------------------------------------------------------------------------------ text features
_WORD = re.compile(r"[a-z0-9_]{3,}")
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:[./][A-Za-z0-9_]+)*")
_CAMEL = re.compile(r"[a-z][A-Z]")
_ORDINAL = re.compile(r"^\s*(?:step\s*\d+|\d+[.)]\s|first[,:]|then[,:]|finally[,:])", re.I)
_REQUIRED = re.compile(r"(?:\[(?:keep|required)\]|<(?:keep|required)>|\bcheaper:(?:keep|required)\b)", re.I)
_POSITION = re.compile(r"(?:\[(?:position|ordered|order)\]|<(?:position|ordered)>)", re.I)
_STOP = frozenset((
    "the and for are but not you with this that have from they was will would there their what which when "
    "can all any has had its our out use using used then than also into how why who let get got now just "
    "please thanks yes does did done one two new old see add run make like want need should could about "
    "over under after before again here more some such only").split())
try:                                    # the keep-set patterns are importance_prune's, so the two cannot drift
    import importance_prune as _ip
    _DIRECTIVE, _ERROR, _OPEN = _ip._DIRECTIVE, _ip._ERROR, _ip._OPEN
except Exception:                       # pragma: no cover - the fallback keeps the engine importable alone
    _DIRECTIVE = re.compile(r"\b(?:always|never|must|do\s+not|don'?t|make\s+sure|remember|from\s+now\s+on|"
                            r"going\s+forward|only\s+use|under\s+no\s+circumstances)\b", re.I)
    _ERROR = re.compile(r"(?:Traceback \(most recent|\bException\b|\bError:|\bFAILED\b|\bpanic:|exit code [1-9])")
    _OPEN = re.compile(r"(?:-\s*\[\s\]|\bTODO\b|\bFIXME\b|\bstill\s+need|\bnot\s+yet\b|\bnext\s+step|"
                       r"\bopen\s+question|\bblocked\s+on|\bleft\s+to\s+do)", re.I)


def est_tokens(chars: int) -> int:
    return int(max(0, chars) / CHARS_PER_TOKEN)


def _clip(text: str) -> str:
    if len(text) <= MAX_BLOCK_CHARS:
        return text
    return text[:MAX_BLOCK_CHARS - 6000] + "\n" + text[-6000:]


def word_list(text: str) -> list:
    """All words of 3+ characters, lower case, stop words kept (density counts them)."""
    return _WORD.findall(_clip(text).lower())


def identifiers(text: str) -> frozenset:
    """snake_case, camelCase, dotted and path-like names of 5+ characters, lower case, capped."""
    out: list = []
    for m in _IDENT.findall(_clip(text)):
        if len(m) >= 5 and ("_" in m or "/" in m or "." in m or _CAMEL.search(m)):
            low = m.lower()
            if low not in out:
                out.append(low)
                if len(out) >= 64:
                    break
    return frozenset(out)


def sha12(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:12]


@dataclass
class Block:
    index: int
    msg: int                       # message index, -1 for `system`
    part: int                      # position inside the message content
    role: str                      # system | user | assistant
    kind: str                      # text | tool_use | tool_result
    text: str
    chars: int
    tokens: int
    words: frozenset
    distinct: int
    density: float
    turn: int
    sha: str
    tool_id: str = ""
    cache_control: bool = False
    required: bool = False
    tool_error: bool = False
    position: bool = False         # its place is its meaning: reorder layers leave it alone
    protected: str = ""            # the keep-set reason, "" when the block may be marked
    pair: int = -1                 # index of the tool_use / tool_result partner
    idents: frozenset = frozenset()
    rare: frozenset = frozenset()
    last_ref_turn: int = 0
    ref_count: int = 0
    age: int = 0


# ------------------------------------------------------------------------------ block splitting
def _tool_use_text(b: dict) -> str:
    try:
        import json
        return str(b.get("name", "")) + " " + json.dumps(b.get("input", {}), sort_keys=True, default=str)
    except Exception:
        return str(b.get("name", ""))


def _tool_result_text(b: dict) -> str:
    c = b.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(x["text"] for x in c if isinstance(x, dict) and x.get("type") == "text"
                         and isinstance(x.get("text"), str))
    return ""


def _is_human(msg: Mapping) -> bool:
    if msg.get("role") != "user":
        return False
    c = msg.get("content")
    if isinstance(c, str):
        return True
    return isinstance(c, list) and not (c and all(isinstance(b, dict) and b.get("type") == "tool_result"
                                                  for b in c))


def _segments(text: str) -> list:
    """Paragraphs of a system string; a paragraph under 80 characters (a heading) joins the next one."""
    parts = [p for p in re.split(r"\n\s*\n", text) if p.strip()]
    out: list = []
    carry = ""
    for p in parts:
        p = carry + p
        carry = p + "\n\n" if len(p) < 80 else ""
        if not carry:
            out.append(p)
    if carry:
        out.append(carry.rstrip())
    return out


def _entries(body: Mapping, split_system: bool = False) -> list:
    """[(msg, part, role, kind, text, raw block dict or None)] in request order, text-bearing blocks only."""
    out: list = []
    sysv = body.get("system")
    if isinstance(sysv, str):
        segs = _segments(sysv) if split_system else [sysv]
        for j, seg in enumerate(segs or [sysv]):
            out.append((-1, j, "system", "text", seg, None))
    elif isinstance(sysv, list):
        for j, b in enumerate(sysv):
            if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
                out.append((-1, j, "system", "text", b["text"], b))
    for i, m in enumerate(body.get("messages") or []):
        if not isinstance(m, dict):
            continue
        role, c = str(m.get("role", "")), m.get("content")
        if isinstance(c, str):
            out.append((i, 0, role, "text", c, None))
            continue
        for j, b in enumerate(c if isinstance(c, list) else []):
            t = b.get("type") if isinstance(b, dict) else None
            if t == "text" and isinstance(b.get("text"), str):
                out.append((i, j, role, "text", b["text"], b))
            elif t == "tool_use":
                out.append((i, j, role, "tool_use", _tool_use_text(b), b))
            elif t == "tool_result":
                out.append((i, j, role, "tool_result", _tool_result_text(b), b))
    return out


def _probe(text: str) -> str:
    return text if len(text) <= 5000 else text[:4000] + "\n" + text[-1000:]


def split_blocks(body: Any, *, allow_system: bool = False, rare_df: int = 3, ref_overlap: int = 2) -> tuple:
    """`(blocks, reason)`: the Blocks of a Messages body with features, keep-set and references filled, or
    `(None, reason)` when the body has no usable shape or too many blocks. Reads only; never mutates."""
    if not lk.is_anthropic_messages(body):
        return None, "shape"
    msgs = body["messages"]
    ents = _entries(body, allow_system)
    if not ents:
        return None, "no_blocks"
    if len(ents) > MAX_BLOCKS:
        return None, "too_many_blocks"
    human = [i for i, m in enumerate(msgs) if isinstance(m, dict) and _is_human(m)]
    if not human:
        return None, "no_human_turn"
    last_human, turn_of, n = human[-1], {}, 0
    for i, m in enumerate(msgs):
        n += 1 if i in human else 0
        turn_of[i] = n
    blocks: list = []
    for k, (mi, pj, role, kind, text, raw) in enumerate(ents):
        raw = raw or {}
        wl = word_list(text)
        distinct = len(set(wl))
        toks = est_tokens(len(text))
        b = Block(k, mi, pj, role, kind, text, len(text), toks, frozenset(wl[:MAX_WORDS_PER_BLOCK * 4]),
                  distinct, (toks / distinct) if distinct else 0.0, turn_of.get(mi, 0), sha12(text))
        b.tool_id = str(raw.get("id") or raw.get("tool_use_id") or "") if kind != "text" else ""
        b.cache_control = bool(raw.get("cache_control"))
        b.tool_error = raw.get("is_error") is True
        b.required = bool(raw.get("keep") or raw.get("required") or _REQUIRED.search(text))     # a marker counts wherever it is
        b.position = (kind != "text" or bool(_ORDINAL.search(text[:200])) or bool(_POSITION.search(text))
                      or (k == 0 and role != "system"))
        b.idents = identifiers(text)
        blocks.append(b)
    _pair_tools(blocks)
    _protect(blocks, msgs, last_human, allow_system)
    _references(blocks, human, len(human), rare_df, ref_overlap)
    return blocks, ""


def _pair_tools(blocks: list) -> None:
    uses = {b.tool_id: b.index for b in blocks if b.kind == "tool_use" and b.tool_id}
    for b in blocks:
        if b.kind == "tool_result" and b.tool_id in uses:
            b.pair, blocks[uses[b.tool_id]].pair = uses[b.tool_id], b.index


def _protect(blocks: list, msgs: list, last_human: int, allow_system: bool) -> None:
    """Fill `protected` with the first keep-set reason that applies (see the module docstring)."""
    for b in blocks:
        probe = _probe(b.text)
        why = ""
        if b.role == "system":
            if not allow_system:
                why = "system"
            elif b.cache_control:
                why = "cache_control"
            elif b.required:
                why = "required"
        elif b.msg >= last_human:
            why = "current_turn"
        elif b.cache_control:
            why = "cache_control"
        elif b.required:
            why = "required"
        elif b.kind == "tool_use" and b.pair < 0:
            why = "unresolved_tool"
        elif b.kind == "tool_result" and b.pair < 0:
            why = "unpaired_tool"
        elif b.tool_error or _ERROR.search(probe):
            why = "error"
        elif b.role == "user" and b.kind == "text" and _DIRECTIVE.search(probe):
            why = "directive"
        elif _OPEN.search(probe):
            why = "open_item"
        b.protected = why
    for b in blocks:
        if not b.protected and b.pair >= 0 and blocks[b.pair].protected:
            b.protected = "tool_pair"


def _references(blocks: list, human: list, current_turn: int, rare_df: int = 3, ref_overlap: int = 2) -> None:
    """The shared reference detector (module docstring): fills rare, last_ref_turn, ref_count and age."""
    df: dict = {}
    for b in blocks:
        for w in b.words:
            df[w] = df.get(w, 0) + 1
    words_at: dict = {}
    idents_at: dict = {}
    for b in blocks:
        b.rare = frozenset(w for w in b.words if len(w) >= 4 and w not in _STOP and df[w] <= rare_df)
        for w in b.rare:
            words_at.setdefault(w, []).append(b.index)
        for t in b.idents:
            idents_at.setdefault(t, []).append(b.index)
    for b in blocks:
        hits: dict = {}
        for w in b.rare:
            for j in words_at.get(w, ()):
                if j > b.index and blocks[j].msg > b.msg:
                    hits[j] = hits.get(j, 0) + 1
        for t in b.idents:
            for j in idents_at.get(t, ()):
                if j > b.index and blocks[j].msg > b.msg:
                    hits[j] = hits.get(j, 0) + ref_overlap
        refs = [j for j, c in hits.items() if c >= ref_overlap]
        b.ref_count = len(refs)
        b.last_ref_turn = max([b.turn] + [blocks[j].turn for j in refs])
        b.age = max(0, current_turn - b.last_ref_turn)


# ------------------------------------------------------------------------------ helpers for scorers
def candidates(blocks: list, cfg: Config, *, roles: Optional[tuple] = None, kinds: Optional[tuple] = None) -> list:
    """Blocks a scorer may mark: no keep-set reason, at least `min_tokens` estimated tokens."""
    mt = cfg.get("min_tokens")
    return [b for b in blocks if not b.protected and b.tokens >= mt and (roles is None or b.role in roles)
            and (kinds is None or b.kind in kinds)]


def tokens_of(blocks: list, idxs: Any) -> int:
    return sum(blocks[i].tokens for i in idxs)


def close_pairs(blocks: list, marked: list) -> list:
    """A tool_use and its tool_result go together or not at all: a mark on one half pulls in the other when
    it is free to mark, and is withdrawn when the other half is protected."""
    by = {i: (a, r) for i, a, r in marked}
    out: dict = {}
    for i, (a, r) in by.items():
        j = blocks[i].pair
        if j < 0:
            out[i] = (a, r)
        elif blocks[j].protected:
            continue
        else:
            out[i] = (a, r)
            out.setdefault(j, (a, "pair"))
    return [(i, a, r) for i, (a, r) in sorted(out.items())]


# ------------------------------------------------------------------------------ model window
_PRICES: Optional[dict] = None


def _price_rows() -> list:
    global _PRICES
    if _PRICES is None:
        try:
            import json
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "model_prices.json")) as f:
                _PRICES = {"models": json.load(f).get("models", [])}
        except Exception:
            _PRICES = {"models": []}
    return _PRICES["models"]


_DATED = re.compile(r"-(?:20\d{6}|latest)$")


def soft_limit(model: str, override: Optional[Mapping[str, int]] = None) -> Optional[int]:
    """The soft input-token threshold for `model`, or None when unknown. model_prices.json carries no context
    window; the one size it does carry is `longContext.over`, the input size above which the long-context rate
    applies, so that is the soft threshold used (a request over it costs more per token). `override` maps a
    model id to a threshold (tests, or a caller that knows better)."""
    m = _DATED.sub("", str(model or "").strip().lower())
    if not m:
        return None
    if override and m in override:
        return int(override[m])
    for row in _price_rows():
        names = [str(row.get("id", "")).lower()] + [str(a).lower() for a in row.get("aliases", []) or []]
        if m in names:
            lc = row.get("longContext")
            over = lc.get("over") if isinstance(lc, dict) else None
            return int(over) if isinstance(over, int) and not isinstance(over, bool) and over > 0 else None
    return None


def _tools_tokens(body: Mapping) -> int:
    try:
        import json
        t = body.get("tools")
        return est_tokens(len(json.dumps(t, default=str))) if t else 0
    except Exception:
        return 0


# ------------------------------------------------------------------------------ the layer
@dataclass
class AdviceCtx:
    mode: str
    advice: Advice
    applied: bool = False          # always False: an advisory layer never edits the request


class AdviceLayer:
    """One advisory layer: a name (a LAYERS name), a pure `score(blocks, config) -> Advice`, its parameter
    table `{name: (default, low, high)}` (every default a PLACEHOLDER) and whether it reads system blocks."""

    def __init__(self, name: str, score: Callable, params: Optional[Mapping] = None, *,
                 allow_system: bool = False, pairs: bool = True) -> None:
        self.name, self.score, self.params, self.allow_system = name, score, dict(params or {}), allow_system
        self.pairs = pairs             # False: an in-place edit of one block (a truncation) never pulls in its pair

    def _sanitize(self, blocks: list, adv: Advice) -> tuple:
        """Defence in depth: whatever a scorer returns, a keep-set block, a bad index or action, a position
        block in a reorder or merge, and a duplicate never leave the engine."""
        refused: dict = {}
        seen, clean = set(), []
        for item in adv.marked:
            try:
                i, act, why = item
            except (TypeError, ValueError):
                refused["invalid"] = refused.get("invalid", 0) + 1
                continue
            ok = isinstance(i, int) and 0 <= i < len(blocks) and act in RAW_ACTIONS and i not in seen
            if not ok:
                refused["invalid"] = refused.get("invalid", 0) + 1
            elif blocks[i].protected:
                refused["protected"] = refused.get("protected", 0) + 1
            elif act in ("reorder", "merge") and blocks[i].position:
                refused["position"] = refused.get("position", 0) + 1
            else:
                seen.add(i)
                clean.append((i, act, str(why)))
        if self.pairs and any(a != "reorder" for _, a, _ in clean):
            clean = close_pairs(blocks, clean)
        return clean, refused

    def advise(self, body: Any, *, env: Optional[Mapping[str, str]] = None, model: Optional[str] = None,
               history_provider: Optional[Callable] = None, prices: Optional[Mapping[str, int]] = None) -> tuple:
        """`(Advice, detail)`. Pure: reads `body`, builds the advice. Never raises; a fault is `skip: error`."""
        try:
            base = Config(self.name, self.params, env)
            blocks, why = split_blocks(body, allow_system=self.allow_system, rare_df=base.get("rare_df"),
                                       ref_overlap=base.get("ref_overlap"))
            if blocks is None:
                return Advice(skip=why), {"skip": why}
            tools = _tools_tokens(body)
            cfg = Config(self.name, self.params, env, task=tc.classify(body).name,
                         current_turn=max(b.turn for b in blocks), model=model or str(body.get("model", "")),
                         history=history_provider or _HISTORY, tools_tokens=tools, prices=prices,
                         request_tokens=sum(b.tokens for b in blocks) + tools)
            adv = self.score(blocks, cfg)
            clean, refused = ([], {}) if adv.skip else self._sanitize(blocks, adv)
            clean = clean[: cfg.get("max_marks")]
            gone = sum(blocks[i].tokens for i, a, _ in clean if a != "reorder")
            adv = Advice(clean, max(0, min(int(adv.saved_estimate or 0), gone)), adv.skip, adv.detail)
            prot: dict = {}
            for b in blocks:
                if b.protected:
                    prot[b.protected] = prot.get(b.protected, 0) + 1
            acts: dict = {}
            for _, a, _ in clean:
                acts[a] = acts.get(a, 0) + 1
            detail = {"advisory": True, "blocks": len(blocks), "tokens_scanned": sum(b.tokens for b in blocks),
                      "turns": cfg.current_turn, "task_class": cfg.task, "protected": prot, "marked": len(clean),
                      "by_action": acts, "marked_tokens": sum(blocks[i].tokens for i, _, _ in clean),
                      "refused": refused, "thresholds": "placeholder", "params": dict(cfg.values),
                      "basis": BASIS, **{k: v for k, v in adv.detail.items() if k not in ("advisory",)}}
            return adv, detail
        except Exception:
            return Advice(skip="error"), {"skip": "error"}

    def pre_forward(self, body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                    sink: Any = None, env: Optional[Mapping[str, str]] = None, model: Optional[str] = None,
                    history_provider: Optional[Callable] = None,
                    prices: Optional[Mapping[str, int]] = None) -> tuple:
        """`(body, ctx)`: the caller's own body, always, and ctx None when the layer is off. `shadow` and `on`
        record what the layer would mark; neither edits the request."""
        mode = lk.layer_mode(self.name, headers, env)
        if mode == "off":
            return body, None
        adv, detail, reason = Advice(), {}, "none"
        with lk.timed() as t, lk.gc_paused():   # no full collections of the process heap while blocks are built
            try:
                if provider != "anthropic" or not lk.is_anthropic_messages(body):
                    reason = "provider_or_shape"
                elif lk.header(headers, LITERAL_HEADER) is not None:
                    reason = "literal"
                else:
                    adv, detail = self.advise(body, env=env, model=model, history_provider=history_provider,
                                              prices=prices)
                    reason = adv.skip or ("ok" if adv.marked else "none")
            except Exception:
                adv, detail, reason = Advice(skip="error"), {}, "error"
        would = bool(adv.marked) and not adv.skip
        est = adv.saved_estimate if would and adv.saved_estimate > 0 else None
        lk.emit(sink, lk.LayerEvent(
            self.name, mode, (("advise" if mode == "on" else "shadow") if would else "skip:" + reason), False,
            session=session, reason=reason, est_tokens_avoided=est, est_basis=BASIS if est else None,
            overhead_ms=t.ms, detail=detail))
        return body, AdviceCtx(mode, adv, False)

    def post_usage(self, ctx: Any, usage: Any, *, sink: Any = None) -> None:
        """Nothing to settle: advice has no provider-observed counterpart, so its estimate stays an estimate."""
        return None


def est_saved(b: Block, action: str, keep: float = 0.25) -> int:
    """Estimated tokens an action would free: all of them for drop and evict, `1 - keep` of them for a
    summary or a compression (`keep` is a PLACEHOLDER share that survives), none for a reorder."""
    if action in ("drop", "evict"):
        return b.tokens
    if action in ("summarize", "compress", "truncate"):
        return int(b.tokens * max(0.0, 1.0 - keep))
    return 0


def query_words(blocks: list) -> frozenset:
    """The non-stop words of the current human turn: what the request is about right now."""
    ws: set = set()
    for b in blocks:
        if b.role == "user" and b.kind == "text" and b.protected == "current_turn":
            ws |= {w for w in b.words if len(w) >= 4 and w not in _STOP}
    return frozenset(ws)


def rates_for(pool: list, cfg: Config, kind: str, seg: bool = False) -> tuple:
    """`({block index: rate}, skip reason)` from the history provider only. No provider is `no_history`; a
    record under `min_n` observations (or without a rate in 0..1) is `history_too_small`. Never invented."""
    if cfg.history is None:
        return {}, "no_history"
    if not pool:
        return {}, "empty_pool"
    got: dict = {}
    seen = 0
    for b in pool:
        rec = history(kind, "%s:%s%s" % (cfg.task, "seg:" if seg else "", b.sha), cfg.history)
        if rec is None:
            continue
        seen += 1
        r = rec.get("rate")
        if rec["n"] >= cfg.get("min_n") and isinstance(r, (int, float)) and not isinstance(r, bool) \
                and 0.0 <= r <= 1.0:
            got[b.index] = float(r)
    if got:
        return got, ""
    return {}, ("history_too_small" if seen else "no_history")


def history_reorder(blocks: list, cfg: Config, kind: str, roles: tuple = ("system",)) -> Advice:
    """Shared by freq_reorder and msg_reorder: order the segments that have history by their rate, highest
    first, keeping the segments without history where they are. Marks the segments whose slot changes."""
    pool = [b for b in candidates(blocks, cfg, roles=roles) if not b.position]
    if len(pool) < 2:
        return Advice(skip="single_segment")
    rates, why = rates_for(pool, cfg, kind, seg=True)
    if len(rates) < 2:
        return Advice(skip=why or "history_too_small")
    known = [b for b in pool if b.index in rates]
    want = sorted(known, key=lambda b: (-rates[b.index], b.index))
    out = [(w.index, "reorder", "rate=%.2f to_slot=%d" % (rates[w.index], b.index))
           for w, b in zip(want, known) if w.index != b.index]
    return Advice(out, 0, "", {"segments": len(pool), "with_history": len(known), "moved": len(out),
                               "order": [w.index for w in want][:100], "original_order_kept": True})
