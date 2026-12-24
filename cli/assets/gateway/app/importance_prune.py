"""Layer: importance-weighted history pruning (net-new layer 3 of 6).

Design record: docs/infra-savings/2026-12-20-importance-prune-feasibility.md (why it is built
this way and what it can save) and docs/infra-savings/2026-12-21-importance-prune.md (the layer).

WHAT IT DOES. The harness resends the whole transcript every call. This layer scores each
earlier EXCHANGE (a human turn and everything up to the next human turn) by how much it has to do
with the current request and drops the ones under a threshold, leaving ONE deterministic digest
line per run of dropped exchanges, prepended to the next kept human message. No model is called:
the digest is an extract (the start of the human text and the file paths the exchange named).

WHY IT ONLY ACTS ON A COLD CACHE. Provider caching is a prefix cache, so dropping a middle
exchange moves every byte after it. On a request whose cache is alive the tail is written again
(1.25x, or 2x for a 1-hour entry) instead of read (0.1x), a one-time cost near 1.15 x the tokens
after the change that 0.1 x the removed tokens per later call takes dozens of calls to repay. When
the gap since the conversation's previous call is already past the cache lifetime the whole prompt
is written anyway, so removing part of it is free. The layer therefore decides ONLY on such a
call, remembers what it dropped, and REPLAYS that same prune on every later request (verified by
a hash of the dropped messages), which keeps the new prefix stable.

STAND-DOWNS (each is the event's `reason`, counted)
  shape / no_session / no_first_message   not an Anthropic Messages request, or no memo key
  literal               the caller sent `x-cheaper-literal`
  context_management    an edit is already on the body (the trim layer's or the caller's); clearing
                        and pruning are not stacked until measured
  thinking_requested    The provider's prefix check (docs: preserved-thinking/prefix-checks) fails
  thinking_blocks       a thinking block when any EARLIER message is changed, inserted or deleted
                        after it was produced: a 400 on Fable 5.2 and Mythos 5.x, invalid thinking
                        billed and sent on Opus 5.5, Sonnet 5.5, Haiku 5.5. A memo lost to a
                        restart would do exactly that, so any thinking is a hard stand-down
  unsafe_block          a `compaction` block is in the history
  too_large             the history is over `max_history_tokens` (600,000 estimated): the cold decision is linear
                        in its size and measured 196 ms at 501,000, so a bigger one would pass the 200 ms budget
  invalid_input         not a valid, tool-paired, alternating transcript
  first_sight           first request seen for this conversation: its cache state is unknown
  cache_warm            the gap since the previous call is inside the cache lifetime
  too_small / query_too_short / nothing_to_prune   nothing worth the risk, or too little to judge by
  restored              a replayed prune was dropped because the new request is about what it
                        dropped (one cache miss, accepted: the answer's quality wins)
  memo_stale            the history no longer matches what the memo dropped
  memo_not_applied      the memo was decided in shadow, or the last request went out unpruned: replaying
                        it live now would move the prefix on a warm cache

KEEP-SET, never pruned: the first exchange, the last `keep_recent` (at least one), the current one, any whose
human text carries a standing instruction ("always", "never", "must", "do not", "remember"), any
that records a decision ("we decided", "let's go with"), and (default `human` mode) any whose HUMAN
text names a file path. A path in a tool result does not protect an exchange (nearly all have one,
which would leave nothing to prune); a pruned exchange's digest keeps the paths it named.

INVARIANTS, checked on every output and not only in tests: the result is a valid transcript (first
message from the user, strictly alternating roles, every `tool_use` answered in the next message,
no orphan result); a failure returns the caller's own body (`invariant_violation`). Whole exchanges
are removed, so a call is never cut from its result and the current exchange is never touched.
Deterministic: the same history gives the same output, and a longer history that extends it gives
the same pruned prefix (the memo stores the digest text).

NEVER LOGS TEXT: events and counters hold counts, hashes, sizes and scores. The per-conversation memo
(memory only, never written to disk, bounded to 500 conversations) holds each dropped run's digest text and
its most distinctive words, because replaying and the restore check need them; the digest is also part of
the request body.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Sequence

import cache_prefix as cp
import layer_kit as lk

LAYER = "prune"
LITERAL_HEADER = "x-cheaper-literal"
SCORER_ID = "idf_overlap_v1"

TTL_SHORT = cp.TTL_SECONDS            # 300 s, the default cache lifetime
TTL_LONG = 3600                       # a `cache_control` with `ttl: "1h"`
CHARS_PER_TOKEN = 4                   # an ESTIMATE, low on purpose: it under-states what is removed
IMAGE_CHARS = 6000                    # an image or document block bills as roughly this much text
MAX_SCAN_CHARS = 24000                # per prose text, so one long message cannot cost seconds
RESULT_HEAD = 2400                    # a tool result is read at its two ends only: the first and
RESULT_TAIL = 800                     # last characters (headers and paths, then the final error line)
MAX_TOKENS_PER_EXCHANGE = 2000
MAX_KEYS_PER_RUN = 32
MAX_QUERY_WORDS = 400
MAX_RUNS = 32
MAX_CONVERSATIONS = 500
HISTOGRAM_BUCKETS = 10
_UNSAFE_TYPES = frozenset({"compaction"})


def _env_float(env: Mapping[str, str], name: str, default: float, lo: float, hi: float) -> float:
    raw = env.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        v = float(str(raw).strip())
    except ValueError:
        return default
    return v if lo <= v <= hi else default


def _env_int(env: Mapping[str, str], name: str, default: int, lo: int, hi: int) -> int:
    raw = env.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        v = int(str(raw).strip())
    except ValueError:
        return default
    return v if lo <= v <= hi else default


@dataclass(frozen=True)
class Weights:
    overlap: float = 1.0       # share of the request's weighted words an exchange also uses
    error: float = 0.2         # added when the exchange holds an error result
    open_task: float = 0.2     # added when it holds an open task or a TODO


def default_score(ex: "ExchangeInfo", overlap: float, w: Weights) -> float:
    """Relevance in [0, 1] of one earlier exchange to the current request."""
    s = w.overlap * overlap
    if ex.has_error:
        s += w.error
    if ex.has_open:
        s += w.open_task
    return max(0.0, min(1.0, s))


@dataclass(frozen=True)
class PruneConfig:
    threshold: float = 0.15            # an exchange scoring under this is a candidate
    keep_recent: int = 4               # the last N exchanges before the current one are kept
    keep_first: bool = True
    keep_paths: str = "human"          # human | any | off
    min_history_tokens: int = 30000    # estimated; below this there is nothing worth the risk
    max_history_tokens: int = 600000   # estimated; above this the cold decision would pass the 200 ms budget
    min_saving_tokens: int = 8000      # net of the digest, estimated; below this prune nothing
    min_run_tokens: int = 1500         # a run saving less than this stays (a digest is not free)
    min_query_words: int = 3
    cold_margin_s: float = 30.0        # past the lifetime by this much before the cache is called cold
    restore_overlap: float = 0.5       # a replayed prune is dropped when the request is this much about it
    digest_chars: int = 90
    digest_total_chars: int = 700
    weights: Weights = Weights()
    scorer: Callable = default_score
    scorer_id: str = SCORER_ID


def config_from_env(env: Optional[Mapping[str, str]] = None) -> PruneConfig:
    """CHEAPER_PRUNE_*; a bad value falls back to the default, never raises."""
    env = os.environ if env is None else env
    paths = str(env.get("CHEAPER_PRUNE_KEEP_PATHS", "human")).strip().lower()
    return PruneConfig(
        threshold=_env_float(env, "CHEAPER_PRUNE_THRESHOLD", 0.15, 0.0, 1.0),
        keep_recent=_env_int(env, "CHEAPER_PRUNE_KEEP_RECENT", 4, 0, 1000),
        keep_first=str(env.get("CHEAPER_PRUNE_KEEP_FIRST", "1")).strip().lower() in ("1", "true", "yes", "on"),
        keep_paths=paths if paths in ("human", "any", "off") else "human",
        min_history_tokens=_env_int(env, "CHEAPER_PRUNE_MIN_HISTORY_TOKENS", 30000, 0, 10 ** 9),
        max_history_tokens=_env_int(env, "CHEAPER_PRUNE_MAX_HISTORY_TOKENS", 600000, 1000, 10 ** 9),
        min_saving_tokens=_env_int(env, "CHEAPER_PRUNE_MIN_SAVING_TOKENS", 8000, 0, 10 ** 9),
        min_run_tokens=_env_int(env, "CHEAPER_PRUNE_MIN_RUN_TOKENS", 1500, 0, 10 ** 9),
        min_query_words=_env_int(env, "CHEAPER_PRUNE_MIN_QUERY_WORDS", 3, 1, 1000),
        cold_margin_s=_env_float(env, "CHEAPER_PRUNE_COLD_MARGIN_S", 30.0, 0.0, 86400.0),
        restore_overlap=_env_float(env, "CHEAPER_PRUNE_RESTORE_OVERLAP", 0.5, 0.0, 1.0),
        digest_chars=_env_int(env, "CHEAPER_PRUNE_DIGEST_CHARS", 90, 20, 400),
        weights=Weights(
            overlap=_env_float(env, "CHEAPER_PRUNE_W_OVERLAP", 1.0, 0.0, 10.0),
            error=_env_float(env, "CHEAPER_PRUNE_W_ERROR", 0.2, 0.0, 10.0),
            open_task=_env_float(env, "CHEAPER_PRUNE_W_OPEN", 0.2, 0.0, 10.0)),
    )


# ----------------------------------------------------------------------------- message shape


def _blocks(content: Any) -> list:
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, list):
        return content
    return []


def _is_human(msg: Any) -> bool:
    """A user message that is not a tool result: where an exchange starts."""
    if not isinstance(msg, dict) or msg.get("role") != "user":
        return False
    return not any(isinstance(b, dict) and b.get("type") == "tool_result"
                   for b in _blocks(msg.get("content")))


def _ids(msg: dict, kind: str) -> list:
    key = "id" if kind == "tool_use" else "tool_use_id"
    return [b.get(key) for b in _blocks(msg.get("content"))
            if isinstance(b, dict) and b.get("type") == kind]


def validate_messages(messages: Any) -> Optional[str]:
    """None when the transcript is valid, else a short reason. Valid means: a non-empty list of
    user and assistant messages starting with a user, strictly alternating, every assistant
    `tool_use` answered by exactly those `tool_result`s in the very next user message, no
    result without its call, no tool id used twice, and no call left unanswered."""
    if not isinstance(messages, list) or not messages:
        return "empty"
    prev = None
    for i, m in enumerate(messages):
        if not isinstance(m, dict):
            return "not_dict"
        role = m.get("role")
        if role not in ("user", "assistant"):
            return "bad_role"
        if i == 0 and role != "user":
            return "first_not_user"
        if role == prev:
            return "alternation"
        c = m.get("content")
        if not isinstance(c, (str, list)) or (isinstance(c, list) and (
                not c or any(not isinstance(b, dict) for b in c))):
            return "bad_content"
        prev = role
    seen: set = set()
    for i, m in enumerate(messages):
        uses, results = _ids(m, "tool_use"), _ids(m, "tool_result")
        if m["role"] == "assistant":
            if results:
                return "result_in_assistant"
            if not uses:
                continue
            if any(not isinstance(u, str) or not u for u in uses) or len(set(uses)) != len(uses) \
                    or seen & set(uses):
                return "bad_tool_id"
            seen |= set(uses)
            if i + 1 >= len(messages):
                return "dangling_tool_use"
            if set(_ids(messages[i + 1], "tool_result")) != set(uses):
                return "orphan_tool_use"
        elif results:
            if i == 0 or set(results) != set(_ids(messages[i - 1], "tool_use")):
                return "orphan_tool_result"
    return None


def _json_len(obj: Any) -> int:
    try:
        return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
    except (TypeError, ValueError):
        return 0


def _block_chars(b: dict) -> int:
    t = b.get("type")
    if t == "text":
        return len(b["text"]) if isinstance(b.get("text"), str) else 0
    if t in ("image", "document"):
        return IMAGE_CHARS
    if t == "tool_use":
        return len(str(b.get("name") or "")) + _json_len(b.get("input"))
    if t == "tool_result":
        c = b.get("content")
        if isinstance(c, str):
            return len(c)
        if isinstance(c, list):
            return sum(_block_chars(x) for x in c if isinstance(x, dict))
        return 0
    return _json_len(b)


def msg_chars(msg: dict) -> int:
    return sum(_block_chars(b) for b in _blocks(msg.get("content")) if isinstance(b, dict))


def est_tokens_from_chars(chars: int) -> int:
    return max(0, int(chars)) // CHARS_PER_TOKEN


def _canon(obj: Any, depth: int = 0) -> Any:
    """The message without `cache_control`, which a client moves from turn to turn and which is
    not content (the provider's own prefix check ignores it too)."""
    if depth > 6:
        return obj
    if isinstance(obj, dict):
        return {k: _canon(v, depth + 1) for k, v in obj.items() if k != "cache_control"}
    if isinstance(obj, list):
        return [_canon(v, depth + 1) for v in obj]
    return obj


def msgs_hash(msgs: Sequence[dict]) -> str:
    s = json.dumps(_canon(list(msgs)), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.blake2b(s.encode("utf-8", "replace"), digest_size=8).hexdigest()


# ----------------------------------------------------------------------------- text features

_WORD = re.compile(r"[a-z0-9_]{3,}")
_PATH = re.compile(
    r"(?<![\w./-])(?:[\w.-]+/)+[\w.-]+\.[A-Za-z0-9]{1,8}\b"
    r"|(?<![\w./-])[\w-]+\.(?:py|js|jsx|ts|tsx|mjs|json|md|toml|yaml|yml|rs|go|java|rb|sh|css|html|sql|swift|kt|c|h|cpp)\b")
_DIRECTIVE = re.compile(
    r"\b(?:always|never|must|do\s+not|don'?t|make\s+sure|remember|keep\s+in\s+mind|important|"
    r"constraint|requirement|from\s+now\s+on|going\s+forward|the\s+rule\s+is|ensure\s+that|"
    r"only\s+use|under\s+no\s+circumstances)\b", re.I)
_DECISION = re.compile(
    r"\b(?:we\s+decided|decision\s*:|agreed|let'?s\s+go\s+with|we'?ll\s+use|the\s+plan\s+is|"
    r"going\s+with|chosen\s+approach|settled\s+on)\b", re.I)
_OPEN = re.compile(r"(?:-\s*\[\s\]|\bTODO\b|\bFIXME\b|\bstill\s+need|\bnot\s+yet\b|\bnext\s+step|"
                   r"\bopen\s+question|\bblocked\s+on|\bleft\s+to\s+do)", re.I)
_ERROR = re.compile(r"(?:Traceback \(most recent|\bException\b|\bError:|\bFAILED\b|\bpanic:|"
                    r"\bsegmentation fault\b|exit code [1-9])")
_STOP = frozenset((
    "the and for are but not you with this that have from they was will would there their what "
    "which when can all any has had its our out use using used then than also into how why who "
    "let get got now just please thanks yes does did done one two new old see set add run make "
    "like want need should could about over under after before again here more some such only").split())


def _clip(text: str) -> str:
    if len(text) <= MAX_SCAN_CHARS:
        return text
    return text[:MAX_SCAN_CHARS - 4000] + "\n" + text[-4000:]


def _clip_result(text: str) -> str:
    """A tool result, cut to its head and tail before any scan. Most of an agent history is tool
    results and the cold decision reads all of it, so reading each one in full was 214 ms at 256k
    tokens (measured); the middle of a long result is not read for words, errors or paths."""
    if len(text) <= RESULT_HEAD + RESULT_TAIL:
        return text
    return text[:RESULT_HEAD] + "\n" + text[-RESULT_TAIL:]


def _texts(msg: dict, *, human: bool = False) -> list:
    """The prose of one message: its text blocks (and, unless `human`, tool input values and
    tool result text). Order and content are deterministic."""
    out: list = []
    for b in _blocks(msg.get("content")):
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "text" and isinstance(b.get("text"), str):
            out.append(b["text"])
        elif human:
            continue
        elif t == "tool_use":
            inp = b.get("input")
            if isinstance(inp, dict):
                out.extend(v for _, v in sorted(inp.items()) if isinstance(v, str))
        elif t == "tool_result":
            c = b.get("content")
            if isinstance(c, str):
                out.append(_clip_result(c))
            elif isinstance(c, list):
                out.extend(_clip_result(x["text"]) for x in c if isinstance(x, dict)
                           and x.get("type") == "text" and isinstance(x.get("text"), str))
    return out


def words(text: str) -> set:
    return {w for w in _WORD.findall(_clip(text).lower()) if w not in _STOP}


def paths_in(text: str, cap: int = 6) -> list:
    seen: list = []
    for m in _PATH.findall(_clip(text)):
        if m not in seen:
            seen.append(m)
            if len(seen) >= cap:
                break
    return seen


# ----------------------------------------------------------------------------- exchanges


@dataclass
class ExchangeInfo:
    start: int
    end: int                       # inclusive message index
    chars: int = 0
    words: frozenset = frozenset()
    has_error: bool = False
    has_open: bool = False
    directive: bool = False
    decision: bool = False
    human_path: bool = False
    any_path: bool = False
    fragment: str = ""             # the digest fragment, built only for a pruned exchange
    keep: Optional[str] = None     # why it is kept, or None
    score: float = 0.0


def segment(messages: Sequence[dict]) -> Optional[list]:
    """[(start, end)] for each exchange, or None when the history cannot be split safely.

    An exchange starts at a human user message and runs to the message before the next one, so
    every tool call and its result are inside one exchange. Removing whole exchanges therefore
    keeps pairing, and (each starts with a user and, except the last, ends with an assistant)
    keeps alternation."""
    if validate_messages(list(messages)) is not None:
        return None
    starts = [i for i, m in enumerate(messages) if _is_human(m)]
    if not starts or starts[0] != 0:
        return None
    bounds = []
    for k, s in enumerate(starts):
        e = (starts[k + 1] - 1) if k + 1 < len(starts) else len(messages) - 1
        if k + 1 < len(starts) and messages[e].get("role") != "assistant":
            return None
        bounds.append((s, e))
    return bounds


def _build_info(messages: Sequence[dict], s: int, e: int) -> ExchangeInfo:
    ex = ExchangeInfo(s, e)
    ws: set = set()
    is_err = False
    parts_all: list = []
    parts_prose: list = []
    for i in range(s, e + 1):
        m = messages[i]
        ex.chars += msg_chars(m)
        parts = _texts(m)
        parts_all.extend(parts)
        parts_prose.extend(_texts(m, human=True))
        for p in parts:
            if len(ws) < MAX_TOKENS_PER_EXCHANGE:
                ws |= words(p)
        for b in _blocks(m.get("content")):
            if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("is_error") is True:
                is_err = True
    human_text = "\n".join(_texts(messages[s], human=True))
    blob = "\n".join(parts_all)
    prose = "\n".join(parts_prose)
    ex.words = frozenset(ws if len(ws) <= MAX_TOKENS_PER_EXCHANGE else sorted(ws)[:MAX_TOKENS_PER_EXCHANGE])
    ex.has_error = is_err or bool(_ERROR.search(_clip(blob)))
    ex.has_open = bool(_OPEN.search(_clip(blob)))
    ex.directive = bool(_DIRECTIVE.search(_clip(human_text)))
    ex.decision = bool(_DECISION.search(_clip(prose)))
    ex.human_path = bool(paths_in(human_text, 1))
    ex.any_path = ex.human_path or bool(paths_in(blob, 1))
    return ex


def _fragment(messages: Sequence[dict], ex: ExchangeInfo, cfg: PruneConfig) -> str:
    human = " ".join(" ".join(_texts(messages[ex.start], human=True)).split())
    clause = human[:cfg.digest_chars].rstrip()
    cut = max(clause.rfind(". "), clause.rfind("? "), clause.rfind("! "))
    if cut >= 20:
        clause = clause[:cut + 1]
    blob = "\n".join(t for i in range(ex.start, ex.end + 1) for t in _texts(messages[i]))
    ps = [p[:60] for p in paths_in(blob, 3)]
    frag = '"%s"' % clause if clause else "(no text)"
    return frag + (" [files: %s]" % ", ".join(ps) if ps else "")


# ----------------------------------------------------------------------------- query and scoring


def _query_words(messages: Sequence[dict], bounds: list, cfg: PruneConfig) -> set:
    """What the current request is about: the words of the current exchange (the human turn, then
    the assistant's text and the tool inputs it has used, newest first; never a tool RESULT, which
    would drown the request in whatever a command printed) and, when that is too short to judge by
    (a bare "continue"), those of the previous exchange or two. Capped, and deterministic."""
    q: set = set()
    k = len(bounds) - 1
    for _ in range(3):
        if k < 0:
            break
        s, e = bounds[k]
        for i in [s] + list(range(e, s, -1)):
            m = messages[i]
            for p in _texts(m, human=(m.get("role") == "user")):
                for w in sorted(words(p)):
                    if len(q) >= MAX_QUERY_WORDS:
                        break
                    q.add(w)
        if len(q) >= cfg.min_query_words:
            break
        k -= 1
    return q


def _idf(df: int, n: int) -> float:
    return math.log(1.0 + n / max(1, df))


def overlap_of(ex_words: frozenset, query: set, df: Mapping[str, int], n: int) -> float:
    """Idf-weighted share of the request's words that the exchange also uses, in [0, 1]. A word
    only the request uses counts against every exchange alike (it is in the denominator), so a
    request full of new words scores everything low and the caller's floor decides."""
    den = sum(_idf(df.get(t, 0), n) for t in query)
    if den <= 0:
        return 0.0
    return sum(_idf(df.get(t, 0), n) for t in query if t in ex_words) / den


# ----------------------------------------------------------------------------- the plan


@dataclass(frozen=True)
class Run:
    """Consecutive pruned exchanges, replaced by one digest on the message after them."""
    msg_start: int
    msg_end: int
    msg_hash: str
    digest: str
    removed_chars: int
    n_exchanges: int
    keys: tuple = ()                # ((word, idf), ...): the run's most distinctive words


@dataclass
class Plan:
    reason: str                     # "ok" or the skip reason
    runs: tuple = ()
    counts: dict = field(default_factory=dict)
    histogram: tuple = ()
    removed_tokens_est: int = 0
    digest_tokens_est: int = 0
    n_docs: int = 0
    history_tokens_est: int = 0     # the whole request's messages, the denominator of a removable share


def _histogram(scores: Sequence[float]) -> tuple:
    h = [0] * HISTOGRAM_BUCKETS
    for s in scores:
        h[min(HISTOGRAM_BUCKETS - 1, int(max(0.0, min(1.0, s)) * HISTOGRAM_BUCKETS))] += 1
    return tuple(h)


def plan_prune(messages: Sequence[dict], cfg: PruneConfig) -> Plan:
    """Decide which runs of exchanges to drop. Pure: reads `messages`, builds the plan. The
    caller has already checked every stand-down that depends on the request (thinking, the cache
    gap, ...); this checks only the history."""
    bounds = segment(messages)
    if bounds is None:
        return Plan("invalid_input")
    total_tokens = est_tokens_from_chars(sum(msg_chars(m) for m in messages))
    seen = {"exchanges": len(bounds)}
    if len(bounds) < 2:
        return Plan("nothing_to_prune", counts=seen, history_tokens_est=total_tokens)
    if total_tokens < cfg.min_history_tokens:
        return Plan("too_small", counts=seen, history_tokens_est=total_tokens)
    if total_tokens > cfg.max_history_tokens:
        return Plan("too_large", counts=seen, history_tokens_est=total_tokens)
    infos = [_build_info(messages, s, e) for s, e in bounds]
    hist = infos[:-1]
    query = _query_words(messages, bounds, cfg)
    if len(query) < cfg.min_query_words:
        return Plan("query_too_short", counts=seen, history_tokens_est=total_tokens)
    df: dict = {}
    for ex in hist:
        for t in ex.words:
            df[t] = df.get(t, 0) + 1
    n = len(hist)
    # At least one: the digest rides on the human message after a run of dropped exchanges, and it must never
    # ride on the current request, so the exchange right before it is always kept.
    recent_from = max(0, len(hist) - max(1, cfg.keep_recent))
    counts = {"exchanges": len(infos), "kept_current": 1}
    scores: list = []
    for idx, ex in enumerate(hist):
        ex.score = max(0.0, min(1.0, cfg.scorer(ex, overlap_of(ex.words, query, df, n), cfg.weights)))
        scores.append(ex.score)
        if idx == 0 and cfg.keep_first:
            ex.keep = "first"
        elif idx >= recent_from:
            ex.keep = "recent"
        elif ex.directive:
            ex.keep = "directive"
        elif ex.decision:
            ex.keep = "decision"
        elif cfg.keep_paths == "human" and ex.human_path:
            ex.keep = "path"
        elif cfg.keep_paths == "any" and ex.any_path:
            ex.keep = "path"
        elif ex.score >= cfg.threshold:
            ex.keep = "score"
    for ex in hist:
        key = "kept_" + ex.keep if ex.keep else "pruned_candidates"
        counts[key] = counts.get(key, 0) + 1
    runs: list = []
    i = 0
    while i < len(hist) and len(runs) < MAX_RUNS:
        if hist[i].keep is not None:
            i += 1
            continue
        j = i
        while j + 1 < len(hist) and hist[j + 1].keep is None:
            j += 1
        group = hist[i:j + 1]
        for ex in group:
            ex.fragment = _fragment(messages, ex, cfg)
        digest = _digest_text(group, cfg)
        removed = sum(ex.chars for ex in group)
        net = est_tokens_from_chars(removed) - est_tokens_from_chars(len(digest))
        if net >= cfg.min_run_tokens:
            msg_start, msg_end = group[0].start, group[-1].end
            runs.append(Run(msg_start, msg_end, msgs_hash(messages[msg_start:msg_end + 1]),
                            digest, removed, len(group), _top_keys(group, df, n)))
        else:
            counts["runs_below_floor"] = counts.get("runs_below_floor", 0) + 1
        i = j + 1
    removed_tok = sum(est_tokens_from_chars(r.removed_chars) for r in runs)
    digest_tok = sum(est_tokens_from_chars(len(r.digest)) for r in runs)
    counts["pruned"] = sum(r.n_exchanges for r in runs)
    plan = Plan("ok", tuple(runs), counts, _histogram(scores), removed_tok, digest_tok, n, total_tokens)
    if not runs or removed_tok - digest_tok < cfg.min_saving_tokens:
        plan.reason = "nothing_to_prune"
        plan.runs = ()
        plan.removed_tokens_est = plan.digest_tokens_est = 0
        counts["pruned"] = 0
    return plan


def _digest_text(group: Sequence[ExchangeInfo], cfg: PruneConfig) -> str:
    chars = sum(ex.chars for ex in group)
    head = "[Cheaper omitted %d earlier turn%s (about %d tokens) that looked unrelated to this request: " % (
        len(group), "" if len(group) == 1 else "s", est_tokens_from_chars(chars))
    body, used = [], len(head) + 1
    for k, ex in enumerate(group):
        if used + len(ex.fragment) + 2 > cfg.digest_total_chars and body:
            body.append("+%d more" % (len(group) - k))
            break
        body.append(ex.fragment)
        used += len(ex.fragment) + 2
    return head + "; ".join(body) + "]"


def _top_keys(group: Sequence[ExchangeInfo], df: Mapping[str, int], n: int) -> tuple:
    ws: set = set()
    for ex in group:
        ws |= ex.words
    cache: dict = {}
    ranked = sorted(((cache.setdefault(df.get(t, 1), _idf(df.get(t, 1), n)), t) for t in ws),
                    key=lambda p: (-p[0], p[1]))
    return tuple((t, round(w, 3)) for w, t in ranked[:MAX_KEYS_PER_RUN])


# ----------------------------------------------------------------------------- applying a plan


def runs_verify(messages: Sequence[dict], runs: Sequence[Run]) -> bool:
    """True when every run still describes the same messages at the same place and is followed
    by a human message to carry its digest. Runs are in order and do not overlap."""
    last = -1
    for r in runs:
        if r.msg_start <= last or r.msg_end + 1 >= len(messages) or not _is_human(messages[r.msg_end + 1]):
            return False
        if msgs_hash(messages[r.msg_start:r.msg_end + 1]) != r.msg_hash:
            return False
        last = r.msg_end
    return True


def apply_runs(messages: Sequence[dict], runs: Sequence[Run]) -> list:
    """A new list with each run removed and its digest prepended to the message after it. The
    input list and its messages are never mutated; untouched messages are the same objects."""
    digest_for = {r.msg_end + 1: r.digest for r in runs}
    drop: set = set()
    for r in runs:
        drop.update(range(r.msg_start, r.msg_end + 1))
    out = []
    for i, m in enumerate(messages):
        if i in drop:
            continue
        d = digest_for.get(i)
        if d is not None:
            c = m.get("content")
            rest = list(c) if isinstance(c, list) else [{"type": "text", "text": c}]
            m = {**m, "content": [{"type": "text", "text": d}] + rest}
        out.append(m)
    return out


def prune_messages(messages: Sequence[dict], cfg: PruneConfig) -> tuple:
    """(new_messages, plan). The pure core: no cache, no memo. The caller's own list comes back
    when nothing is pruned or the result fails validation."""
    plan = plan_prune(messages, cfg)
    if plan.reason != "ok":
        return messages, plan
    new = apply_runs(messages, plan.runs)
    if validate_messages(new) is not None or new[-1] is not messages[-1]:
        return messages, Plan("invariant_violation", counts=plan.counts)
    return new, plan


# ----------------------------------------------------------------------------- the layer


def cache_ttl(body: Mapping) -> int:
    """The longest lifetime a `cache_control` in the request asks for (3600 for `ttl: "1h"`)."""
    def walk(o: Any, d: int = 0) -> bool:
        if d > 5:
            return False
        if isinstance(o, dict):
            cc = o.get("cache_control")
            if isinstance(cc, dict) and cc.get("ttl") == "1h":
                return True
            c = o.get("content")
            return walk(c, d + 1) if isinstance(c, (list, dict)) else False
        if isinstance(o, list):
            return any(walk(x, d + 1) for x in o)
        return False
    if walk(body) or walk(body.get("tools")) or walk(body.get("system")) \
            or walk(body.get("messages")):
        return TTL_LONG
    return TTL_SHORT


def has_thinking_in_history(messages: Sequence[dict]) -> bool:
    for m in messages:
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") in
                                       ("thinking", "redacted_thinking") for b in c):
            return True
    return False


def has_unsafe_block(messages: Sequence[dict]) -> bool:
    for m in messages:
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") in _UNSAFE_TYPES for b in c):
            return True
    return False


def conv_key(session: str, messages: Sequence[dict]) -> Optional[str]:
    """One conversation inside a session: sub-agents share the session id but start from a
    different first message, so the first message is part of the key."""
    if not session or not messages or not isinstance(messages[0], dict):
        return None
    return session + "|" + msgs_hash(messages[:1])


@dataclass
class ConvState:
    ts: float
    ttl: int
    runs: tuple = ()
    n_docs: int = 0
    applied: bool = False           # the last request of this conversation was SENT pruned


class PruneTracker:
    """Bounded per-conversation memory: when the conversation was last seen, which cache
    lifetime applies, and the memoized prune. Memory only: a restart loses it, and the layer
    then fails closed (`first_sight`) instead of guessing."""

    def __init__(self, max_conversations: int = MAX_CONVERSATIONS) -> None:
        self.max = max_conversations
        self._s: "OrderedDict[str, ConvState]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[ConvState]:
        with self._lock:
            st = self._s.get(key)
            if st is not None:
                self._s.move_to_end(key)
            return st

    def put(self, key: str, st: ConvState) -> None:
        with self._lock:
            self._s[key] = st
            self._s.move_to_end(key)
            while len(self._s) > self.max:
                self._s.popitem(last=False)

    def __len__(self) -> int:
        return len(self._s)


@dataclass
class PruneCtx:
    layer: "PruneLayer"
    mode: str
    applied: bool
    session: str
    reason: str
    phase: str = ""                 # "decide" (a fresh cold decision) or "replay"
    removed_tokens_est: int = 0
    digest_tokens_est: int = 0
    history_tokens_est: int = 0
    head_tokens_est: int = 0        # system and tools, estimated: what a cold call may still read from another session


def _resurrection(runs: Sequence[Run], query: set, n_docs: int) -> float:
    """How much the new request is about what the memoized runs dropped, in [0, 1]."""
    if not query or not runs:
        return 0.0
    top = _idf(1, max(1, n_docs))
    best = 0.0
    for r in runs:
        keys = dict(r.keys)
        den = sum(keys.get(t, top) for t in query)
        if den > 0:
            best = max(best, sum(keys[t] for t in query if t in keys) / den)
    return best


class PruneLayer:
    LAYER = LAYER

    def __init__(self, tracker: Optional[PruneTracker] = None,
                 cfg_fn: Callable[[Optional[Mapping[str, str]]], PruneConfig] = config_from_env,
                 allow_on: bool = True) -> None:
        self.tracker = tracker or PruneTracker()
        self._cfg_fn = cfg_fn
        self.allow_on = allow_on        # False: an `on` setting is read as `shadow` (what the seam uses)

    def pre_forward(self, body: Any, *, provider: str = "anthropic", headers: Any = None,
                    session: str = "", sink: Any = None, env: Optional[Mapping[str, str]] = None,
                    now: Optional[float] = None, cfg: Optional[PruneConfig] = None) -> tuple:
        mode = lk.layer_mode(self.LAYER, headers, env)
        if mode == "off":
            return body, None
        on_ignored = mode == "on" and not self.allow_on
        if on_ignored:
            mode = "shadow"             # through the seam v1 observes only: the live path has open prerequisites
        now = time.time() if now is None else now
        new_body, info = body, {"reason": "ineligible"}
        scorer = SCORER_ID
        with lk.timed() as t:
            try:
                if provider != "anthropic":
                    info = {"reason": "provider"}
                else:
                    cfg = cfg or self._cfg_fn(env)
                    scorer = cfg.scorer_id
                    new_body, info = self._decide(body, mode, headers, session, now, cfg)
            except Exception as exc:                 # a layer fault never reaches the request
                new_body, info = body, {"reason": "error:" + type(exc).__name__}
        applied = new_body is not body
        would = info["reason"] in ("pruned", "replayed")
        if applied:
            action = "apply"
        elif would and mode == "shadow":
            action = "shadow"
        else:
            action = "skip:" + info["reason"]
        detail = {k: v for k, v in info.items() if k not in ("reason", "phase")}
        detail["scorer"] = scorer
        detail["counters"] = _counters(info, on_ignored)
        if on_ignored:
            detail["on_ignored"] = True
        lk.emit(sink, lk.LayerEvent(self.LAYER, mode, action, applied, session=session,
                                    reason=info["reason"], overhead_ms=t.ms, detail=detail))
        ctx = PruneCtx(self, mode, applied, session, info["reason"], info.get("phase", ""),
                       int(info.get("removed_tokens_est") or 0), int(info.get("digest_tokens_est") or 0),
                       int(info.get("history_tokens_est") or 0), int(info.get("head_tokens_est") or 0))
        return new_body, ctx

    # -- the decision ------------------------------------------------------------------------

    def _decide(self, body: Any, mode: str, headers: Any, session: str, now: float,
                cfg: PruneConfig) -> tuple:
        if not lk.is_anthropic_messages(body):
            return body, {"reason": "shape"}
        if not session:
            return body, {"reason": "no_session"}
        msgs = body["messages"]
        key = conv_key(session, msgs)
        if key is None:
            return body, {"reason": "no_first_message"}
        st = self.tracker.get(key)
        ttl = max(cache_ttl(body), st.ttl) if st else cache_ttl(body)
        if (lk.header(headers, LITERAL_HEADER) or "").strip().lower() in ("1", "true", "yes"):
            # Sent as it is, so it uses the cache with the full history: the clock moves on and the
            # memo goes, because a later replay would change the prefix again.
            self.tracker.put(key, ConvState(now, ttl, (), 0))
            return body, {"reason": "literal"}
        gap = None if st is None else now - st.ts
        cold = st is not None and gap > ttl + cfg.cold_margin_s
        keep_runs: tuple = ()
        n_docs = 0
        applied = False
        new_body, info = body, {"reason": "error:route"}
        try:
            new_body, info, keep_runs, n_docs = self._route(body, msgs, mode, st, cold, cfg)
            applied = new_body is not body
        finally:
            self.tracker.put(key, ConvState(now, ttl, keep_runs, n_docs, applied))
        if gap is not None:
            info["gap_s"] = round(gap, 1)
        info["ttl_s"] = ttl
        return new_body, info

    def _route(self, body: dict, msgs: list, mode: str, st: Optional[ConvState], cold: bool,
               cfg: PruneConfig) -> tuple:
        """-> (new_body, info, runs_to_remember, n_docs). The cheap stand-downs first, the
        structural ones next, the cache decision last."""
        none: tuple = ()
        blocker = None
        if isinstance(body.get("context_management"), dict):
            blocker = "context_management"
        elif lk.has_thinking(body):
            blocker = "thinking_requested"
        elif has_thinking_in_history(msgs):
            blocker = "thinking_blocks"
        elif has_unsafe_block(msgs):
            blocker = "unsafe_block"
        if blocker:
            info = {"reason": blocker}
            if mode != "on" and cold:
                # Shadow measures what the stand-down costs: the decision it would have taken, never applied.
                info.update(_would_have(msgs, cfg), blocked=True)
            return body, info, none, 0
        if st is None:
            return body, {"reason": "first_sight"}, none, 0
        if st.runs and not cold:
            if mode == "on" and not st.applied:
                # Decided in shadow, or the last request went out unpruned: the provider's cache holds the FULL
                # prefix, so applying the memo now would move it on a warm cache. Drop it; a cold call decides.
                return body, {"reason": "memo_not_applied"}, none, 0
            return self._replay(body, msgs, mode, st, cfg)
        if not cold:
            return body, {"reason": "cache_warm"}, none, 0
        # A cold request: decide afresh from the original history (any old memo is replaced).
        new_msgs, plan = prune_messages(msgs, cfg)
        info: dict = {"reason": "pruned", "phase": "decide", "counts": plan.counts,
                      "histogram": plan.histogram, "threshold": cfg.threshold,
                      "removed_tokens_est": plan.removed_tokens_est,
                      "digest_tokens_est": plan.digest_tokens_est, "runs": len(plan.runs),
                      "history_tokens_est": plan.history_tokens_est,
                      "head_tokens_est": est_tokens_from_chars(
                          _json_len(body.get("system")) + _json_len(body.get("tools")))}
        if plan.reason != "ok":
            info.update(reason=plan.reason, removed_tokens_est=0, digest_tokens_est=0, runs=0)
            return body, info, none, 0
        if mode == "on":
            nb = dict(body)
            nb["messages"] = new_msgs
            return nb, info, plan.runs, plan.n_docs
        return body, info, plan.runs, plan.n_docs      # shadow: remember what it WOULD have done

    def _replay(self, body: dict, msgs: list, mode: str, st: ConvState, cfg: PruneConfig) -> tuple:
        runs = st.runs
        if not runs_verify(msgs, runs):
            return body, {"reason": "memo_stale"}, (), 0
        bounds = segment(msgs)
        if bounds is None:
            return body, {"reason": "invalid_input"}, (), 0
        back = _resurrection(runs, _query_words(msgs, bounds, cfg), st.n_docs)
        if back >= cfg.restore_overlap:
            return body, {"reason": "restored", "resurrection": round(back, 3)}, (), 0
        info = {"reason": "replayed", "phase": "replay", "runs": len(runs),
                "removed_tokens_est": sum(est_tokens_from_chars(r.removed_chars) for r in runs),
                "digest_tokens_est": sum(est_tokens_from_chars(len(r.digest)) for r in runs)}
        if mode == "on":
            new_msgs = apply_runs(msgs, runs)
            if validate_messages(new_msgs) is not None or new_msgs[-1] is not msgs[-1]:
                return body, {"reason": "invariant_violation"}, (), 0
            nb = dict(body)
            nb["messages"] = new_msgs
            return nb, info, runs, st.n_docs
        return body, info, runs, st.n_docs

    # -- the outcome -------------------------------------------------------------------------

    def post_usage(self, ctx: Optional[PruneCtx], usage: Any, *, sink: Any = None) -> None:
        """One `observe` event for a request the layer pruned (or would have, in shadow): the
        provider-reported usage, and in `on` mode the NET estimate in fresh-input equivalents."""
        if ctx is None or ctx.reason not in ("pruned", "replayed") or not isinstance(usage, Mapping):
            return
        observed, est = net_estimate(ctx, usage)
        detail: dict = {"phase": ctx.phase, "pruned": ctx.applied,
                        "would_remove_tokens_est": ctx.removed_tokens_est}
        counters: dict = {"observed": 1}
        rd = observed.get("cache_read")
        if ctx.phase == "decide" and not ctx.applied and rd is not None:
            # The live check on the clock. The request went out UNCHANGED, so a cache read well past the
            # head (system and tools) means the provider still held the history on a call judged cold.
            alive = rd > ctx.head_tokens_est + 0.5 * ctx.history_tokens_est
            detail["clock_check"] = "alive" if alive else "cold"
            counters["clock.checked"] = 1
            if alive:
                counters["clock.history_alive"] = 1
        detail["counters"] = counters
        lk.emit(sink, lk.LayerEvent(
            self.LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage",
            observed=observed, est_tokens_avoided=est if ctx.applied else None,
            est_basis=EST_BASIS if (ctx.applied and est is not None) else None, detail=detail))


EST_BASIS = ("removed tokens estimated as characters / 4 (low), less the digest, weighted by how this "
             "response billed them: the cache-write rate on the cold call that decided the prune, "
             "the cache-read rate on a later call that replayed it, fresh input where nothing was "
             "cached. Assumes the cache was cold; the provider-reported cache_read of a pruned and "
             "an unpruned (shadow) request is the check, and no miss penalty is charged here")


def net_estimate(ctx: PruneCtx, usage: Mapping) -> tuple:
    """(observed, est_tokens_avoided in fresh-input equivalents or None). Unknown stays unknown."""
    def num(k: str) -> Optional[int]:
        v = usage.get(k)
        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None

    rd, c5, c1, fresh = num("cache_read"), num("cache_create_5m"), num("cache_create_1h"), num("input_tokens")
    observed = {"cache_read": rd, "cache_create_5m": c5, "cache_create_1h": c1, "input_tokens": fresh}
    if rd is None and c5 is None and c1 is None:
        return observed, None
    net = ctx.removed_tokens_est - ctx.digest_tokens_est
    if ctx.phase == "decide":
        weight = 2.0 if (c1 or 0) > (c5 or 0) else (1.25 if (c5 or 0) > 0 else 1.0)
    else:
        weight = 0.1 if (rd or 0) > 0 else 1.0
    return observed, int(round(net * weight))


def _would_have(msgs: list, cfg: PruneConfig) -> dict:
    """What the decision WOULD have been on a request a stand-down blocked. Shadow only; never applied."""
    _, plan = prune_messages(msgs, cfg)
    out: dict = {"history_tokens_est": plan.history_tokens_est, "measured": plan.reason}
    if plan.reason == "ok":
        out.update(counts=plan.counts, removed_tokens_est=plan.removed_tokens_est,
                   digest_tokens_est=plan.digest_tokens_est)
    return out


def _counters(info: dict, on_ignored: bool) -> dict:
    """The integer counts one request adds to the gateway's counters (`more_layers.COUNTERS`): how many
    decisions, how much history they saw, how much they would have removed, and what blocked the rest.
    Counts and sums of estimated tokens only; never text."""
    c: dict = {"requests": 1}
    if on_ignored:
        c["on_ignored"] = 1
    reason = info.get("reason")
    counts = info.get("counts") or {}
    hist = int(info.get("history_tokens_est") or 0)
    if info.get("blocked"):
        k = "blocked." + str(reason)
        c[k + ".cold"] = 1
        c[k + ".history_tokens_est_sum"] = hist
        c[k + ".would_remove_tokens_est_sum"] = int(info.get("removed_tokens_est") or 0)
        c[k + ".exchanges_sum"] = int(counts.get("exchanges") or 0)
        c[k + ".pruned_exchanges_sum"] = int(counts.get("pruned") or 0)
    elif info.get("phase") == "decide" or "history_tokens_est" in info:
        c["cold_decisions"] = 1
        c["history_tokens_est_sum"] = hist
        c["exchanges_sum"] = int(counts.get("exchanges") or 0)
        c["pruned_exchanges_sum"] = int(counts.get("pruned") or 0)
        c["would_remove_tokens_est_sum"] = int(info.get("removed_tokens_est") or 0)
        c["digest_tokens_est_sum"] = int(info.get("digest_tokens_est") or 0)
        for why in ("first", "recent", "directive", "decision", "path", "score"):
            c["kept_%s_sum" % why] = int(counts.get("kept_" + why) or 0)
        if reason == "pruned":
            c["decisions_that_prune"] = 1
    elif reason == "replayed":
        c["replays"] = 1
        c["replay_would_remove_tokens_est_sum"] = int(info.get("removed_tokens_est") or 0)
    return {k: v for k, v in c.items() if v}


def count(ev: "lk.LayerEvent", bump: Callable) -> None:
    """Fold an event's `detail['counters']` into a counter set (`more_layers.COUNTERS.bump`)."""
    try:
        for name, n in (ev.detail.get("counters") or {}).items():
            if isinstance(n, int) and not isinstance(n, bool) and n:
                bump(f"{ev.layer}.{name}", n)
    except Exception:
        pass


_DEFAULT: Optional[PruneLayer] = None


def default() -> PruneLayer:
    """The layer the gateway seam calls: `on` is read as `shadow` (see `PruneLayer.allow_on`)."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = PruneLayer(allow_on=False)
    return _DEFAULT


def pre_forward(body: Any, **kw: Any) -> tuple:
    return default().pre_forward(body, **kw)


def post_usage(ctx: Optional[PruneCtx], usage: Any, **kw: Any) -> None:
    if ctx is not None:
        ctx.layer.post_usage(ctx, usage, **kw)
