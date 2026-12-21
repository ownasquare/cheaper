"""sum_trigger: a pure, ADVISORY scorer that ranks context blocks by cost per reference. Shadow only.

WHAT IT DOES (spec: docs/infra-savings/2026-12-21-array-trunc-set-spec.md section 5; the doc:
docs/infra-savings/2026-12-21-array-trunc-set-sum-trigger.md)
    Reads a Messages body and, for each tool result and assistant text, computes
        cost_per_ref = tokens / (1 + references in the last N turns)
    A block is ELIGIBLE for earlier summarization when it is large, old enough to have had a full window to be
    referenced in, not required, and its cost per reference is over a threshold. The output is a ranked list.
    NOTHING consumes it: it edits no request, is not an `apply_more` stage, writes no ledger row (nothing is
    applied, so nothing is avoided) and has no caller on `dev`. Mode `on` behaves as `shadow`.

WHAT "REFERENCED" MEANS, AND DOES NOT
    A LATER user text, assistant text or tool_use input that repeats a distinctive path or code-like name from
    the block. A later tool_result is not a reference. It measures MENTION, not NEED: a model can use a block
    without naming anything in it. No per-block "required" marker exists on the wire; the header
    `x-cheaper-literal` (whole request) is the only one read. The tracker is replaceable:
    `plan_triggers(..., refs_fn=...)` takes {"<message>.<block>": count} from any tracker, which is how the
    `relevance_decay` tracker (PR #28) is meant to replace this one when it lands.

SAFETY
    Local, no model, no network, nothing on disk, standard library only. Never raises: a fault is an empty
    plan with `aborted` set. Events and counters hold counts, sizes and hashes, never text; the memo holds
    integers. Kill switches: CHEAPER_LAYER_SUM_TRIGGER=off|shadow|on (default off), CHEAPER_LAYERS_DISABLE=1 and
    the header x-cheaper-layers-off (all | sum_trigger). The name is not in `layer_kit.LAYERS` (adding it
    breaks pinned tests and is the wiring PR's), so `layer_mode` below reads the same three switches itself and
    a test pins it equal to `layer_kit.layer_mode`.
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import layers

LAYER = "sum_trigger"
ENV_NAME = lk.ENV_PREFIX + LAYER.upper()
LITERAL_HEADER = "x-cheaper-literal"
EST_BASIS = "est_chars_3.5"        # tokens are layer_kit.est_tokens: a coarse, deliberately high estimate
COUNTERS = layers.Counters()       # this module's own tallies; `more_layers.COUNTERS` is left alone
_TRUE = ("1", "true", "yes", "on")


# --------------------------------------------------------------------------- the mode switch

def layer_mode(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """`off`, `shadow` or `on`. Same rules as `layer_kit.layer_mode`: fail-closed, the global kill
    switch and the per-request header win over the environment, a typo is `off`."""
    env = lk._default_env() if env is None else env
    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in lk._TRUTHY:
        return "off"
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None:
        names = {p.strip().lower() for p in kill.split(",") if p.strip()}
        if names & {"all", "1", "true", "yes", LAYER}:
            return "off"
    raw = str(env.get(ENV_NAME, "off")).strip().lower()
    return raw if raw in lk.MODES else "off"


def _num(env: Mapping[str, str], key: str, default: float, lo: float, hi: float) -> float:
    try:
        v = float(str(env.get(key, "")).strip())
    except ValueError:
        return default
    return v if math.isfinite(v) and lo <= v <= hi else default


@dataclass(frozen=True)
class SumConfig:
    """Every default is a GUESS (the doc, section 4): the shadow counters exist to set them."""
    window: int = 8                  # N: turns a reference is counted over, and the age a block needs
    min_tokens: int = 1000           # a smaller block is never worth a summary
    threshold: float = 2000.0        # cost per reference (tokens) at or above which a block is eligible
    summary_target: int = 200        # assumed size of a summary, for the ceiling only
    ref_weight: float = 1.0          # shared anchor weight that counts as one reference
    df_min_blocks: int = 6           # an anchor in more than df_max_share of the scored blocks is
    df_max_share: float = 0.5        # dropped, once there are this many blocks (a repo-wide prefix)
    max_anchors: int = 24
    scan_chars: int = 20_000         # anchors are read from this much of a block
    max_messages: int = 1500
    max_chars: int = 2_000_000
    budget_ms: float = 150.0         # past this the plan is empty (`timeout`); the layer budget is 200

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "SumConfig":
        """Fail closed: an unreadable or out-of-range value keeps the default."""
        import os
        env, d = (os.environ if env is None else env), cls()
        return cls(window=int(_num(env, "CHEAPER_SUM_TRIGGER_WINDOW", d.window, 1, 500)),
                   min_tokens=int(_num(env, "CHEAPER_SUM_TRIGGER_MIN_TOKENS", d.min_tokens, 1, 10**7)),
                   threshold=_num(env, "CHEAPER_SUM_TRIGGER_THRESHOLD", d.threshold, 1.0, 10**8))


# ------------------------------------------------------------- anchors (no model, no network)

_RUN = re.compile(r"[A-Za-z0-9_.~/-]{5,}")        # one linear scan: no nested quantifier to backtrack
_EXTS = frozenset(("py", "js", "ts", "tsx", "jsx", "json", "md", "toml", "yml", "yaml", "sh", "html", "css",
                   "go", "rs", "java", "rb", "cpp", "c", "h", "sql", "txt", "lock", "cfg", "ini"))
_INNER_CAP = re.compile(r"[a-z0-9][A-Z]")


def _ident_weight(part: str) -> float:
    """0 for a plain word; else the weight of a code-like name (snake_case, camelCase, letters with digits)."""
    if len(part) < 5 or not (part[0].isalpha() or part[0] == "_") or not part.replace("_", "a").isalnum():
        return 0.0
    if part.islower() and part.isalpha():
        return 0.0
    shaped = "_" in part.strip("_") or _INNER_CAP.search(part) or (
        any(c.isdigit() for c in part) and any(c.isalpha() for c in part))
    return (1.0 if len(part) >= 10 else 0.5) if shaped else 0.0


def extract_anchors(text: str, cap: int = 24, scan: int = 20_000) -> dict:
    """{anchor: weight} for the distinctive names in `text`: paths, file names, code-like identifiers."""
    out: dict = {}
    for run in _RUN.findall(text[:scan]):
        run = run.strip(".-~")
        if len(run) < 5:
            continue
        if "/" in run:
            if any(c.isalpha() for c in run):
                out[run] = 1.0
                base = run.rsplit("/", 1)[-1]
                if "." in base and len(base) >= 3:
                    out[base] = 1.0
            continue
        stem, dot, ext = run.rpartition(".")
        if dot and stem and ext.lower() in _EXTS and re.fullmatch(r"[\w.-]+", stem):
            out[run] = 1.0
            continue
        for part in re.split(r"[.\-~]", run):
            w = _ident_weight(part)
            if w:
                out[part] = max(w, out.get(part, 0.0))
    if cap and len(out) > cap:
        out = dict(sorted(out.items(), key=lambda kv: (-kv[1], -len(kv[0]), kv[0]))[:cap])
    return out


def content_hash(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8", "replace"), digest_size=8).hexdigest()


def _digest(anchor: str) -> int:
    return int.from_bytes(hashlib.blake2b(anchor.encode("utf-8", "replace"), digest_size=6).digest(), "big")



# ------------------------------------------------------------------------------------- the memo

class Memo:
    """Bounded, in memory: key -> (tokens, ((anchor digest, weight), ...)). Integers only, never text.
    A pure function of the content, so it is not session state and cannot go stale."""

    def __init__(self, max_entries: int = 2048) -> None:
        self.max_entries = max_entries
        self.hits = 0
        self.misses = 0
        self._d: "OrderedDict[str, tuple]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> Optional[tuple]:
        with self._lock:
            v = self._d.get(key)
            if v is None:
                self.misses += 1
                return None
            self._d.move_to_end(key)
            self.hits += 1
            return v

    def put(self, key: str, value: tuple) -> None:
        with self._lock:
            self._d[key] = value
            self._d.move_to_end(key)
            while len(self._d) > self.max_entries:
                self._d.popitem(last=False)

    def __len__(self) -> int:
        return len(self._d)


MEMO = Memo()

# -------------------------------------------------------------------------------- the block model

@dataclass
class _Blk:
    mi: int                # message index
    bj: int                # block index (0 for a bare-string content)
    role: str
    kind: str              # user_text | assistant_text | tool_use | tool_result | thinking | binary
    text: str
    step: int
    exempt: str = ""       # a reason, when the TYPE alone keeps it
    err: bool = False


def _steps(msgs: list) -> tuple:
    """`step[i]` = assistant messages in messages[0..i], and the last one (the request's `now`)."""
    out, a = [], 0
    for m in msgs:
        if isinstance(m, dict) and m.get("role") == "assistant":
            a += 1
        out.append(a)
    return out, (out[-1] if out else 0)


def _result_text(content: Any) -> tuple:
    """(text, whether a non-text part such as an image is present)."""
    if isinstance(content, str):
        return content, False
    if not isinstance(content, list):
        return "", content is not None
    parts, other = [], False
    for b in content:
        if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
            parts.append(b["text"])
        else:
            other = True
    return "\n".join(parts), other


def _input_text(inp: Any, limit: int = 8000) -> str:
    """The strings inside a tool_use input (bounded), read only for anchors."""
    out, stack, n = [], [inp], 0
    while stack and n < limit:
        v = stack.pop()
        if isinstance(v, str):
            out.append(v)
            n += len(v)
        elif isinstance(v, dict):
            stack.extend(v.values())
        elif isinstance(v, list):
            stack.extend(v)
    return "\n".join(out)



def _blocks(msgs: list, steps: list) -> list:
    """Every content block, in order. A role other than `assistant` is treated as the user's (the safe side)."""
    out: list = []
    for mi, m in enumerate(msgs):
        if not isinstance(m, dict):
            continue
        role, c = m.get("role"), m.get("content")
        text_kind = "assistant_text" if role == "assistant" else "user_text"
        if isinstance(c, str):
            out.append(_Blk(mi, 0, role, text_kind, c, steps[mi]))
            continue
        if not isinstance(c, list):
            continue
        for bj, b in enumerate(c):
            if not isinstance(b, dict):
                continue
            t = b.get("type")
            if t == "text":
                blk = _Blk(mi, bj, role, text_kind, b["text"] if isinstance(b.get("text"), str) else "", steps[mi])
            elif t == "tool_result":
                txt, other = _result_text(b.get("content"))
                blk = _Blk(mi, bj, role, "tool_result", txt, steps[mi], "binary" if other else "",
                           bool(b.get("is_error")))
            elif t == "tool_use":
                blk = _Blk(mi, bj, role, "tool_use", _input_text(b.get("input")), steps[mi], "tool_use")
            elif t in ("thinking", "redacted_thinking"):
                blk = _Blk(mi, bj, role, "thinking", "", steps[mi], "thinking")
            else:
                blk = _Blk(mi, bj, role, "binary", "", steps[mi], "binary")
            if "cache_control" in b and not blk.exempt:
                blk.exempt = "client_breakpoint"          # the client chose that boundary
            out.append(blk)
    return out



# ------------------------------------------------------------------------------------- the plan

@dataclass(frozen=True)
class BlockScore:
    key: str                          # "<message>.<block>"
    msg: int
    blk: int
    kind: str
    step: int                         # the round the block was born in
    age: int                          # rounds since
    tokens: int                       # an ESTIMATE (EST_BASIS)
    refs: Optional[int]               # references inside the window; None = the tracker never ran on it
    cost_per_ref: Optional[float]     # tokens / (1 + refs); None when refs is None
    eligible: bool
    reason: str                       # "eligible", or why not
    h: str                            # content hash of a candidate, else ""


@dataclass(frozen=True)
class TriggerPlan:
    blocks: tuple = ()
    ranked: tuple = ()                # keys of the eligible blocks, highest cost per reference first
    now_step: int = 0
    window: int = 0
    counts: dict = field(default_factory=dict)             # reason -> blocks
    tokens_by_reason: dict = field(default_factory=dict)   # reason -> estimated tokens
    total_tokens: int = 0
    eligible_tokens: int = 0          # the eligible blocks' tokens: a POOL, never a saving
    ceiling_tokens: int = 0           # that pool less an assumed summary each: an estimate, never a saving
    plan_hash: str = ""
    aborted: str = ""


def _static_reason(b: _Blk, cfg: SumConfig, literal: bool, first_user: int, tokens: int, age: int) -> str:
    """Why a block cannot be eligible whatever its references; "" when it is a candidate. First match wins."""
    if literal:
        return "literal"
    if b.mi == first_user:
        return "first_user"
    if b.kind == "user_text":
        return "user_text"
    if b.exempt:
        return b.exempt                 # tool_use | thinking | binary | client_breakpoint
    if b.err:
        return "error_result"
    if tokens < cfg.min_tokens:
        return "too_small"
    if age < cfg.window:
        return "young"
    return ""


def _late(t0: float, cfg: SumConfig) -> bool:
    return (time.perf_counter() - t0) * 1000.0 > cfg.budget_ms



# --------------------------------------------------- the built-in lexical tracker (replaceable: refs_fn)

def _anchors_of(text: str, h: str, cfg: SumConfig, memo: Memo) -> tuple:
    """((anchor digest, weight), ...) for a block, memoized by content hash. Digests, not text."""
    key = "%s:%d:%d" % (h, cfg.max_anchors, cfg.scan_chars)
    v = memo.get(key)
    if v is None:
        v = tuple(sorted((_digest(a), w) for a, w in extract_anchors(text, cfg.max_anchors, cfg.scan_chars).items()))
        memo.put(key, v)
    return v


def _drop_common(anchors_by_key: dict, cfg: SumConfig) -> dict:
    """Remove an anchor found in more than df_max_share of the scored blocks (once there are df_min_blocks):
    a repo-wide path prefix would otherwise make every block 'referenced'."""
    n = len(anchors_by_key)
    if n < cfg.df_min_blocks:
        return anchors_by_key
    df: dict = {}
    for an in anchors_by_key.values():
        for d, _w in an:
            df[d] = df.get(d, 0) + 1
    common = {d for d, c in df.items() if c > cfg.df_max_share * n}
    return {k: tuple(x for x in an if x[0] not in common) for k, an in anchors_by_key.items()}


def _own_refs(cands: dict, blocks: list, now: int, cfg: SumConfig, memo: Memo) -> dict:
    """{key: references} for `cands` = {key: (message index, anchors)}. A reference is a distinct LATER message
    inside the window (user text, assistant text or tool_use input; never a tool_result) whose anchors share
    weight >= ref_weight with the block."""
    index: dict = {}
    for b in blocks:
        if b.kind not in ("user_text", "assistant_text", "tool_use") or not b.text or now - b.step >= cfg.window:
            continue
        for d, _w in _anchors_of(b.text, content_hash(b.text), cfg, memo):
            posting = index.setdefault(d, [])
            if not posting or posting[-1] != b.mi:
                posting.append(b.mi)
    out = {}
    for key, (mi, anchors) in cands.items():
        shared: dict = {}
        for d, w in anchors:
            for j in index.get(d, ()):
                if j > mi:
                    shared[j] = shared.get(j, 0.0) + w
        out[key] = sum(1 for s in shared.values() if s >= cfg.ref_weight)
    return out



def _assemble(rows: list, now: int, cfg: SumConfig) -> TriggerPlan:
    """Rows are [block, tokens, age, reason, hash, refs]. A candidate with refs becomes eligible or
    below_threshold; every other row keeps its reason and has no score."""
    scores, counts, by_tok = [], {}, {}
    for b, tok, age, why, h, refs in rows:
        cpr, elig = None, False
        if refs is not None and not why:
            cpr = round(tok / (1 + refs), 2)
            elig = cpr >= cfg.threshold
            why = "eligible" if elig else "below_threshold"
        counts[why] = counts.get(why, 0) + 1
        by_tok[why] = by_tok.get(why, 0) + tok
        scores.append(BlockScore("%d.%d" % (b.mi, b.bj), b.mi, b.bj, b.kind, b.step, age, tok, refs, cpr,
                                 elig, why, h))
    ranked = sorted((s for s in scores if s.eligible), key=lambda s: (-s.cost_per_ref, -s.tokens, s.msg, s.blk))
    sig = "%d|%d|" % (now, cfg.window) + "|".join(
        "%s:%s:%s:%s" % (s.key, s.reason, s.refs, s.h) for s in scores if s.refs is not None)
    return TriggerPlan(
        tuple(scores), tuple(s.key for s in ranked), now, cfg.window, counts, by_tok,
        sum(s.tokens for s in scores), sum(s.tokens for s in ranked),
        sum(s.tokens - min(s.tokens, cfg.summary_target) for s in ranked),
        hashlib.blake2b(sig.encode(), digest_size=6).hexdigest())



def _plan(body: Any, cfg: SumConfig, refs_fn: Optional[Callable], literal: bool, memo: Memo,
          t0: float) -> TriggerPlan:
    if not lk.is_anthropic_messages(body):
        return TriggerPlan(aborted="shape")
    msgs = body["messages"]
    if len(msgs) > cfg.max_messages:
        return TriggerPlan(aborted="too_many_messages")
    steps, now = _steps(msgs)
    blocks = _blocks(msgs, steps)
    if sum(len(b.text) for b in blocks) > cfg.max_chars:
        return TriggerPlan(now_step=now, window=cfg.window, aborted="too_large")
    first_user = next((i for i, m in enumerate(msgs) if isinstance(m, dict) and m.get("role") == "user"), -1)
    rows, cands = [], {}              # a row: [block, tokens, age, reason, hash, refs]
    for k, b in enumerate(blocks):
        if k % 64 == 63 and _late(t0, cfg):
            return TriggerPlan(now_step=now, window=cfg.window, aborted="timeout")
        tok, age = lk.est_tokens(len(b.text)), now - b.step
        row = [b, tok, age, _static_reason(b, cfg, literal, first_user, tok, age), "", None]
        rows.append(row)
        if not row[3]:
            row[4] = content_hash(b.text)
            cands["%d.%d" % (b.mi, b.bj)] = row
    if cands and refs_fn is not None:                     # a foreign tracker: its counts, by key
        got = refs_fn(body, tuple(cands), cfg)
        for key, row in cands.items():
            v = got.get(key) if isinstance(got, Mapping) else None
            if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
                row[5] = v
            else:
                row[3] = "no_refs_info"                   # fail closed: no count, no verdict
    elif cands:
        an = _drop_common({k: _anchors_of(r[0].text, r[4], cfg, memo) for k, r in cands.items()}, cfg)
        live = {}
        for k, r in cands.items():
            if an[k]:
                live[k] = (r[0].mi, an[k])
            else:
                r[3] = "unanchored"                       # blind, not unreferenced
        if _late(t0, cfg):
            return TriggerPlan(now_step=now, window=cfg.window, aborted="timeout")
        for k, v in _own_refs(live, blocks, now, cfg, memo).items():
            cands[k][5] = v
    return _assemble(rows, now, cfg)



def plan_triggers(body: Any, cfg: Optional[SumConfig] = None, *, refs_fn: Optional[Callable] = None,
                  literal: bool = False, memo: Optional[Memo] = None) -> TriggerPlan:
    """Score every block of a Messages body. Pure and deterministic: it reads only the body and memoizes by
    content hash. `refs_fn(body, keys, cfg) -> {key: references}` replaces the built-in tracker. Never raises:
    a fault is an empty plan with `aborted` set."""
    try:
        return _plan(body, cfg or SumConfig(), refs_fn, bool(literal),
                     MEMO if memo is None else memo,                # an empty Memo is falsy: test identity
                     time.perf_counter())
    except Exception as exc:
        return TriggerPlan(aborted="error:" + type(exc).__name__)


# ------------------------------------------------------------------------- the shadow entry point

def _detail(plan: TriggerPlan, mode: str) -> dict:
    """Counts, sizes and hashes only: never a block's text."""
    by_key = {s.key: s for s in plan.blocks}
    top = [{"key": k, "tokens": by_key[k].tokens, "refs": by_key[k].refs,
            "cost_per_ref": by_key[k].cost_per_ref} for k in plan.ranked[:5]]
    return {"on_is_shadow": mode == "on", "now_step": plan.now_step, "window": plan.window,
            "blocks": len(plan.blocks), "eligible": len(plan.ranked), "counts": dict(plan.counts),
            "total_tokens": plan.total_tokens, "eligible_tokens": plan.eligible_tokens,
            "ceiling_tokens": plan.ceiling_tokens, "est_basis": EST_BASIS, "plan_hash": plan.plan_hash,
            "aborted": plan.aborted, "top": top}


def _tally(plan: TriggerPlan) -> None:
    COUNTERS.bump("plan." + (plan.aborted or "ok"))
    COUNTERS.bump("blocks", len(plan.blocks))
    COUNTERS.bump("eligible", len(plan.ranked))
    COUNTERS.bump("total_tokens", plan.total_tokens)
    COUNTERS.bump("eligible_tokens", plan.eligible_tokens)
    COUNTERS.bump("ceiling_tokens", plan.ceiling_tokens)
    for why, n in plan.counts.items():
        COUNTERS.bump("reason." + why, n)
        COUNTERS.bump("reason_tokens." + why, plan.tokens_by_reason.get(why, 0))



def observe(body: Any, *, session: str = "", headers: Any = None, env: Optional[Mapping[str, str]] = None,
            sink: Any = None, cfg: Optional[SumConfig] = None, refs_fn: Optional[Callable] = None,
            memo: Optional[Memo] = None) -> Optional[TriggerPlan]:
    """Mode switch, timer, counters, one event. `off` returns None before any analysis (one environment
    read). `shadow` and `on` compute the same plan; neither touches the body. A fault returns None with the
    event counted. Nothing in the gateway calls this."""
    try:
        mode = layer_mode(headers, env)
        if mode == "off":
            return None
        literal = str(lk.header(headers, LITERAL_HEADER) or "").strip().lower() in _TRUE
    except Exception:
        return None
    plan, err = None, ""
    with lk.timed() as t:
        try:
            plan = plan_triggers(body, cfg or SumConfig.from_env(env), refs_fn=refs_fn, literal=literal, memo=memo)
        except Exception as exc:              # plan_triggers never raises; this is the belt for its braces
            err = type(exc).__name__
    if plan is None:
        COUNTERS.bump("error")
        action, reason, detail = "skip:error", "error:" + err, {}
    else:
        _tally(plan)
        action = "shadow" if plan.ranked else "skip:" + (plan.aborted or "none_eligible")
        reason, detail = plan.aborted or "ok", _detail(plan, mode)
    lk.emit(sink, lk.LayerEvent(LAYER, mode, action, False, session=session, reason=reason,
                                overhead_ms=t.ms, detail=detail))
    return plan


def report(snapshot: Optional[Mapping[str, int]] = None) -> dict:
    """What the shadow counters say, as shares of estimated tokens. No saving is claimed anywhere:
    `eligible_tokens` is a pool and `unanchored_share_of_tokens` is the tracker's blind spot."""
    snap = dict(COUNTERS.snapshot() if snapshot is None else snapshot)

    def sub(prefix: str) -> dict:
        return {k.split(".", 1)[1]: v for k, v in snap.items() if k.startswith(prefix)}

    total = int(snap.get("total_tokens", 0))

    def share(n: int) -> Optional[float]:
        return None if not total else round(n / total, 4)

    rtok = sub("reason_tokens.")
    return {"plans": sub("plan."), "errors": int(snap.get("error", 0)), "blocks": int(snap.get("blocks", 0)),
            "eligible_blocks": int(snap.get("eligible", 0)), "total_tokens": total,
            "eligible_tokens": int(snap.get("eligible_tokens", 0)),
            "eligible_share_of_tokens": share(int(snap.get("eligible_tokens", 0))),
            "ceiling_share_of_tokens": share(int(snap.get("ceiling_tokens", 0))),
            "unanchored_share_of_tokens": share(int(rtok.get("unanchored", 0))),
            "reasons": sub("reason."), "reason_tokens": rtok}
