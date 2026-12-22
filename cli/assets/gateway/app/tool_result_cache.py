"""Semantic tool-result reuse (layer `tool_result_reuse`): a pure, local-only library.

Spec premises that fail in this repo (evidence: docs/infra-savings/2026-12-21-tool-result-reuse.md):
the gateway never executes a tool, so "return the cached result without re-execution" is a harness-side
act; "command plus cwd" is a key, not a freshness fingerprint; the event store holds no tool name,
argument or result hash, so the repeat rate cannot be measured there.

What the gateway CAN see is one request's history: a `tool_use` input then a `tool_result`, and later the
same input then an identical `tool_result`. Built here:
  HISTORY    `scan_history` finds the later copy; `pre_forward` counts it (shadow) or replaces it with a
             short pointer (on). The earlier copy stays in the request, so nothing is lost.
  EXECUTION  `ToolResultCache` + `file_fingerprint`: keying, invalidation on a changed fingerprint and a
             default-deny policy, for a future harness hook. Phase two; nothing calls it.
No result BODY is stored anywhere (SHA-256 digests and sizes only), and there is no disk or network use.

DEFAULT-DENY: only READ_ONLY_DEFAULT (plus CHEAPER_TOOL_REUSE_ALLOW) is touched. NEVER cannot be allowed.

PREFIX STABILITY (what can lose money): the client re-sends its ORIGINAL history every turn, so a rewrite
that turn N+1 does not reproduce costs a cache re-write. `on` rewrites a duplicate only in the newest user
turn or when this session rewrote that `tool_use_id` before (MEMO); older duplicates are left alone, so
switching on mid-session changes no old bytes. One-time costs, pinned by tests: the memo is in memory (a
restart, or one request with `x-cheaper-layers-off`, is one cache miss); no session id means no rewrite.

CLAIMS: `est_tokens_avoided` is an ESTIMATE for duplicates new in this turn (chars / 4, low on purpose,
minus the pointer), basis EST_BASIS. Kill switch: CHEAPER_LAYER_TOOL_RESULT_REUSE=off|shadow|on (default
off), CHEAPER_LAYERS_DISABLE=1, `x-cheaper-layers-off: tool_result_reuse|all`.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import layer_kit as lk

LAYER = "tool_result_reuse"
# A ledger key: layer_events.basis keeps 40 characters, and the two display tables are keyed by it.
EST_BASIS = "dup_result_chars_div4_less_pointer"

ENV_ALLOW = "CHEAPER_TOOL_REUSE_ALLOW"
ENV_DENY = "CHEAPER_TOOL_REUSE_DENY"
ENV_MIN_CHARS = "CHEAPER_TOOL_REUSE_MIN_CHARS"

MIN_RESULT_CHARS = 2000            # ~500 tokens; the pointer is ~40, so a smaller result is not worth it
MIN_RESULT_CHARS_FLOOR = 500       # an operator cannot go below this
MAX_SCAN_CHARS = 24_000_000        # beyond this the scan stands down (latency, spec section 8)
TTL_SECONDS = 300.0                # the execution cache's freshness window
CHARS_PER_TOKEN = 4.0              # LOW on purpose: an estimate of savings must under-claim
STRONG_MAX_BYTES = 1 << 20         # file_fingerprint(strong=True) hashes content up to 1 MiB

# Tools whose result is a pure read of existing state; the NEVER set cannot be named by an operator.
READ_ONLY_DEFAULT = frozenset({"Read", "Grep", "Glob", "LS", "NotebookRead"})
NEVER = frozenset({
    "Bash", "BashOutput", "KillShell", "KillBash", "Write", "Edit", "MultiEdit", "NotebookEdit",
    "Task", "Agent", "TodoWrite", "ExitPlanMode", "AskUserQuestion", "Skill", "SlashCommand",
})
_MUTATING = re.compile(
    r"(write|edit|delete|remove|create|update|send|post|put|patch|run|exec|bash|shell|kill|commit|"
    r"push|merge|deploy|install|move|rename|click|type|submit|execute|insert|drop|set_|apply)", re.I)
_SAFE_ID = re.compile(r"[A-Za-z0-9_\-]{1,80}")      # used with fullmatch: `$` would admit a trailing newline


@dataclass(frozen=True)
class Policy:
    allow: frozenset = READ_ONLY_DEFAULT
    extra: frozenset = frozenset()      # operator additions; checked for mutating verbs
    deny: frozenset = frozenset()       # operator removals

    def check(self, tool: Any) -> tuple:
        """(allowed, reason). Default-deny: anything not named is refused."""
        if not isinstance(tool, str) or not tool or len(tool) > 128:
            return False, "bad_name"
        if tool in self.deny:
            return False, "denied_by_operator"
        if tool in NEVER:
            return False, "side_effects"
        if tool in self.allow:
            return True, "read_only"
        if tool in self.extra:
            if _MUTATING.search(tool):
                return False, "name_looks_mutating"
            return True, "operator_allowlist"
        if tool.startswith("mcp__"):
            return False, "unlisted_mcp_tool"
        return False, "not_allowlisted"


def _csv(value: Any) -> frozenset:
    if not isinstance(value, str):
        return frozenset()
    return frozenset(p.strip() for p in value.split(",") if p.strip())


def policy_from_env(env: Optional[Mapping[str, str]] = None) -> Policy:
    env = os.environ if env is None else env
    return Policy(extra=_csv(env.get(ENV_ALLOW)) - READ_ONLY_DEFAULT, deny=_csv(env.get(ENV_DENY)))


def min_chars_from_env(env: Optional[Mapping[str, str]] = None) -> int:
    env = os.environ if env is None else env
    try:
        v = int(str(env.get(ENV_MIN_CHARS, "")).strip())
    except ValueError:
        return MIN_RESULT_CHARS
    return v if v >= MIN_RESULT_CHARS_FLOOR else MIN_RESULT_CHARS


def canonical_json(obj: Any) -> Optional[str]:
    """Key-order- and whitespace-insensitive form of tool arguments, or None when they cannot be
    represented (NaN, a non-JSON value). Numbers keep their JSON spelling, so 1 and 1.0 differ."""
    try:
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                          allow_nan=False)
    except (TypeError, ValueError):
        return None


def _h(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8", "surrogatepass"))
        h.update(b"\0")
    return h.hexdigest()


def call_key(tool: Any, args: Any, cwd: str = "") -> Optional[str]:
    """SHA-256 over (tool name, canonical arguments, cwd). None when the call cannot be keyed."""
    canon = canonical_json(args)
    if canon is None or not isinstance(tool, str) or not tool:
        return None
    return _h("tool-call-v1", tool, canon, cwd if isinstance(cwd, str) else "")


def digest(text: str) -> str:
    return _h("tool-result-v1", text)


def file_fingerprint(path: Any, *, strong: bool = False) -> Optional[str]:
    """`f1:<size>:<mtime_ns>:<inode>[:<content-hash>]` for one regular file, else None.

    LIMIT, stated plainly: an edit that keeps the size and lands inside the file system's mtime
    granularity is invisible to the weak form. `strong=True` adds a content hash for files up to
    1 MiB (larger files get a `nohash` marker, so the strong form still differs from the weak one).
    The GATEWAY never calls this: it has no business stat-ing paths taken from a request body, and the
    result body hash it does have is a stronger fingerprint than any stat."""
    if not isinstance(path, (str, os.PathLike)):
        return None                    # an int would be read by os.stat as an open file descriptor
    try:
        st = os.stat(path)
    except (OSError, ValueError):
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    fp = f"f1:{st.st_size}:{st.st_mtime_ns}:{st.st_ino}"
    if not strong:
        return fp
    if st.st_size > STRONG_MAX_BYTES:
        return fp + ":nohash"
    try:
        with open(path, "rb") as fh:
            return fp + ":" + hashlib.sha256(fh.read()).hexdigest()[:32]
    except OSError:
        return None


def fingerprint_for(tool: str, args: Any, *, strong: bool = False) -> Optional[str]:
    """A target fingerprint, only for a tool whose result is determined by ONE file. `Grep`, `Glob`
    and `LS` read a tree, `Bash` reads the world: none has a cheap fingerprint, so they return None
    and the execution cache refuses them (`deny:no_fingerprint`)."""
    if not isinstance(args, Mapping):
        return None
    if tool == "Read":
        return file_fingerprint(args.get("file_path"), strong=strong)
    if tool == "NotebookRead":
        return file_fingerprint(args.get("notebook_path"), strong=strong)
    return None


@dataclass(frozen=True)
class Entry:
    fingerprint: str
    result_digest: str
    chars: int
    step: int
    stored_at: float


@dataclass(frozen=True)
class Lookup:
    hit: bool            # act on it: the caller may skip the execution
    would_hit: bool      # a hit that shadow mode reports but does not act on
    reason: str          # hit | miss | stale:fingerprint_changed | stale:expired | deny:<why> | off
    entry: Optional[Entry] = None


class ToolResultCache:
    """In-memory, bounded, per-session. Holds digests and sizes only, never a result body."""

    def __init__(self, *, ttl: float = TTL_SECONDS, max_sessions: int = 64, max_entries: int = 512,
                 clock=time.monotonic) -> None:
        self.ttl, self.max_sessions, self.max_entries, self.clock = ttl, max_sessions, max_entries, clock
        self._sessions: "OrderedDict[str, OrderedDict[str, Entry]]" = OrderedDict()
        self._lock = threading.Lock()
        self.counters = {"hit": 0, "miss": 0, "invalidated": 0, "expired": 0, "denied": 0, "stored": 0}

    def _gate(self, session, tool, args, fingerprint, cwd, policy, headers, env):
        mode = lk.layer_mode(LAYER, headers, env)
        if mode == "off":
            return mode, None, "off"
        ok, why = (policy or policy_from_env(env)).check(tool)
        if not ok:
            return mode, None, "deny:" + why
        if not session:
            return mode, None, "deny:no_session"
        if not fingerprint or not isinstance(fingerprint, str):
            return mode, None, "deny:no_fingerprint"
        key = call_key(tool, args, cwd)
        if key is None:
            return mode, None, "deny:unkeyable"
        return mode, key, ""

    def store(self, session: str, tool: str, args: Any, fingerprint: Optional[str], result_text: str, *,
              cwd: str = "", step: int = 0, policy: Optional[Policy] = None, headers: Any = None,
              env: Optional[Mapping[str, str]] = None) -> bool:
        mode, key, why = self._gate(session, tool, args, fingerprint, cwd, policy, headers, env)
        if key is None or not isinstance(result_text, str):
            if why.startswith("deny"):
                self.counters["denied"] += 1
            return False
        entry = Entry(fingerprint, digest(result_text), len(result_text), int(step), self.clock())
        with self._lock:
            sess = self._sessions.get(session)
            if sess is None:
                sess = self._sessions[session] = OrderedDict()
                while len(self._sessions) > self.max_sessions:
                    self._sessions.popitem(last=False)
            self._sessions.move_to_end(session)
            sess[key] = entry
            sess.move_to_end(key)
            while len(sess) > self.max_entries:
                sess.popitem(last=False)
            self.counters["stored"] += 1
        return True

    def lookup(self, session: str, tool: str, args: Any, fingerprint: Optional[str], *, cwd: str = "",
               policy: Optional[Policy] = None, headers: Any = None, env: Optional[Mapping[str, str]] = None,
               sink: Any = None) -> Lookup:
        mode, key, why = self._gate(session, tool, args, fingerprint, cwd, policy, headers, env)
        if key is None:
            if why != "off":
                self.counters["denied"] += 1
            return self._done(Lookup(False, False, why), mode, session, sink)
        with self._lock:
            sess = self._sessions.get(session)
            e = sess.get(key) if sess else None
            if e is None:
                self.counters["miss"] += 1
                res = Lookup(False, False, "miss")
            elif e.fingerprint != fingerprint:
                del sess[key]                       # the target changed: the entry is dead, not kept stale
                self.counters["invalidated"] += 1
                res = Lookup(False, False, "stale:fingerprint_changed")
            elif self.clock() - e.stored_at > self.ttl:
                del sess[key]
                self.counters["expired"] += 1
                res = Lookup(False, False, "stale:expired")
            else:
                sess.move_to_end(key)
                self.counters["hit"] += 1
                res = Lookup(mode == "on", True, "hit", e)
        return self._done(res, mode, session, sink)

    @staticmethod
    def _done(res: Lookup, mode: str, session: str, sink: Any) -> Lookup:
        if sink is not None and res.reason != "off":
            action = "hit" if res.hit else "shadow_hit" if res.would_hit else res.reason
            lk.emit(sink, lk.LayerEvent(LAYER, mode, action, res.hit, session=session, reason=res.reason,
                                        detail={"chars": res.entry.chars if res.entry else None}))
        return res

    def forget(self, session: str) -> None:
        with self._lock:
            self._sessions.pop(session, None)

    def size(self, session: Optional[str] = None) -> int:
        with self._lock:
            if session is not None:
                return len(self._sessions.get(session, ()))
            return sum(len(s) for s in self._sessions.values())


@dataclass(frozen=True)
class Dup:
    msg_index: int           # the LATER copy: the one a rewrite replaces
    block_index: int
    tool_use_id: str
    first_tool_use_id: str   # the copy that stays
    first_msg_index: int
    tool: str
    chars: int
    nth: int                 # 2 for the second occurrence, 3 for the third, ...


@dataclass
class Scan:
    dups: list = field(default_factory=list)
    tool_results: int = 0
    considered: int = 0
    skipped: dict = field(default_factory=dict)
    too_large: bool = False


def _bump(d: dict, k: str) -> None:
    d[k] = d.get(k, 0) + 1


def _plain_text(content: Any) -> Optional[str]:
    """The text of a tool_result `content`, or None when it holds anything but text."""
    if isinstance(content, str):
        return content
    if not isinstance(content, list) or not content:
        return None
    parts = []
    for blk in content:
        if not (isinstance(blk, dict) and blk.get("type") == "text" and isinstance(blk.get("text"), str)):
            return None
        parts.append(blk["text"])
    return "\n".join(parts)


def _result_text(blk: dict, tid: str, key: Optional[str], min_chars: int, skipped: dict) -> Optional[str]:
    """The text of a tool_result worth deduplicating, else None (the reason is counted)."""
    if key is None:
        reason = "unkeyable"
    elif blk.get("is_error"):
        reason = "error_result"
    elif "cache_control" in blk:
        reason = "client_breakpoint"          # the client's own cache marker: never touch that block
    elif not _SAFE_ID.fullmatch(tid):
        reason = "odd_id"                     # the id is quoted in the pointer; refuse anything odd
    else:
        text = _plain_text(blk.get("content"))
        if text is None:
            reason = "non_text"
        elif len(text) < min_chars:
            reason = "small"
        else:
            return text
    _bump(skipped, reason)
    return None


def scan_history(body: Any, policy: Optional[Policy] = None, min_chars: int = MIN_RESULT_CHARS) -> Scan:
    """Find the later copy of every identical (tool, arguments, result) pair in one request body.
    Pure: reads `body`, changes nothing, never raises on a malformed message."""
    policy = policy or Policy()
    scan = Scan()
    msgs = body.get("messages") if isinstance(body, dict) else None
    if not isinstance(msgs, list):
        return scan
    uses: dict = {}          # tool_use id -> (tool, call key)
    seen: dict = {}          # (call key, result digest) -> [first id, first msg index, count]
    total = 0
    for i, m in enumerate(msgs):
        content = m.get("content") if isinstance(m, dict) else None
        if not isinstance(content, list):
            continue
        role = m.get("role")
        for j, blk in enumerate(content):
            kind = blk.get("type") if isinstance(blk, dict) else None
            if role == "assistant" and kind == "tool_use":
                tid, name = blk.get("id"), blk.get("name")
                if isinstance(tid, str) and isinstance(name, str):
                    uses[tid] = (name, call_key(name, blk.get("input")))
            elif role == "user" and kind == "tool_result":
                scan.tool_results += 1
                tid = blk.get("tool_use_id")
                use = uses.get(tid) if isinstance(tid, str) else None
                if use is None:
                    _bump(scan.skipped, "unmatched")
                    continue
                tool, key = use
                ok, why = policy.check(tool)
                if not ok:
                    _bump(scan.skipped, why)
                    continue
                text = _result_text(blk, tid, key, min_chars, scan.skipped)
                if text is None:
                    continue
                total += len(text)
                if total > MAX_SCAN_CHARS:
                    scan.too_large = True
                    return scan
                scan.considered += 1
                ident = (key, digest(text))
                first = seen.get(ident)
                if first is None:
                    seen[ident] = [tid, i, 1]
                else:
                    first[2] += 1
                    scan.dups.append(Dup(i, j, tid, first[0], first[1], tool, len(text), first[2]))
    return scan


def pointer_text(first_tool_use_id: str, chars: int) -> str:
    return (f"[Cheaper: identical to the result of tool call {first_tool_use_id} earlier in this "
            f"conversation (same tool, same arguments, {chars} characters); not repeated.]")


def est_saved_tokens(d: Dup) -> int:
    return max(0, int(d.chars / CHARS_PER_TOKEN)
               - int(len(pointer_text(d.first_tool_use_id, d.chars)) / CHARS_PER_TOKEN))


def rewrite(body: dict, dups: list) -> dict:
    """A copy of `body` with each listed duplicate's content replaced by its pointer. Only the path to
    each changed message is copied; every other message, `system` and `tools` are the same objects."""
    by_msg: dict = {}
    for d in dups:
        by_msg.setdefault(d.msg_index, []).append(d)
    msgs = list(body["messages"])
    for mi, ds in by_msg.items():
        msg = msgs[mi]
        content = list(msg["content"])
        for d in ds:
            content[d.block_index] = {**content[d.block_index],
                                      "content": pointer_text(d.first_tool_use_id, d.chars)}
        msgs[mi] = {**msg, "content": content}
    out = dict(body)
    out["messages"] = msgs
    return out


class RewriteMemo:
    """Per-session set of `tool_use_id`s this layer already rewrote, so a later turn rewrites the
    same blocks the same way. In memory: a restart forgets it (one cache miss, documented)."""

    def __init__(self, max_sessions: int = 256, max_ids: int = 8192) -> None:
        self.max_sessions, self.max_ids = max_sessions, max_ids
        self._s: "OrderedDict[str, OrderedDict[str, None]]" = OrderedDict()
        self._lock = threading.Lock()

    def applied(self, session: str) -> frozenset:
        with self._lock:
            return frozenset(self._s.get(session, ()))

    def add(self, session: str, ids) -> None:
        with self._lock:
            s = self._s.get(session)
            if s is None:
                s = self._s[session] = OrderedDict()
                while len(self._s) > self.max_sessions:
                    self._s.popitem(last=False)
            self._s.move_to_end(session)
            for i in ids:
                s[i] = None
                s.move_to_end(i)
            while len(s) > self.max_ids:
                s.popitem(last=False)

    def forget(self, session: str) -> None:
        with self._lock:
            self._s.pop(session, None)


MEMO = RewriteMemo()


@dataclass
class ReuseCtx:
    mode: str
    session: str
    applied: bool
    est_tokens: Optional[int]     # the estimate for duplicates NEW in this turn; None when none
    n_new: int
    n_rewritten: int


def _plan(body, provider, session, env, policy, memo, min_chars, mode):
    """(new_body, action, reason, est, n_new, n_rewritten, detail)."""
    if provider != "anthropic" or not lk.is_anthropic_messages(body):
        return body, "skip", "not_anthropic", None, 0, 0, {}
    if isinstance(body.get("context_management"), dict):
        return body, "skip", "context_management", None, 0, 0, {}      # clearing owns the history
    env_map = os.environ if env is None else env
    scan = scan_history(body, policy or policy_from_env(env_map), min_chars or min_chars_from_env(env_map))
    detail = {"tool_results": scan.tool_results, "considered": scan.considered, "skipped": dict(scan.skipped),
              "dups_total": len(scan.dups)}
    if scan.too_large:
        return body, "skip", "too_large", None, 0, 0, detail
    if not scan.dups:
        return body, "skip", "no_duplicates", None, 0, 0, detail
    tail = lk.last_user_index(body)
    new = [d for d in scan.dups if d.msg_index == tail]
    done = memo.applied(session) if session else frozenset()
    chosen = [d for d in scan.dups if d.msg_index == tail or d.tool_use_id in done]
    est = sum(est_saved_tokens(d) for d in new) or None
    detail.update({"dups_new": len(new), "dups_pre_existing": len(scan.dups) - len(chosen),
                   "asked_again": sum(1 for d in scan.dups if d.nth >= 3),
                   "dup_chars_new": sum(d.chars for d in new)})
    if mode == "shadow":
        if not new:
            return body, "skip", "no_new_duplicates", None, 0, 0, detail
        return body, "shadow", "would_replace", est, len(new), 0, detail
    if not session:
        return body, "skip", "no_session", None, len(new), 0, detail
    if not chosen:
        return body, "skip", "pre_existing_only", None, len(new), 0, detail
    out = rewrite(body, chosen)
    memo.add(session, [d.tool_use_id for d in chosen])
    return out, "apply", "replaced", est, len(new), len(chosen), detail


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None, policy: Optional[Policy] = None,
                memo: Optional[RewriteMemo] = None, min_chars: Optional[int] = None) -> tuple:
    """Returns `(body, ctx)`. `ctx` is None when the layer is off: nothing was read or recorded.
    Never raises: a fault leaves the caller's own body and is recorded as `skip:error:<Type>`."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    memo = MEMO if memo is None else memo
    with lk.timed() as t:
        try:
            new_body, action, reason, est, n_new, n_rew, detail = _plan(
                body, provider, session, env, policy, memo, min_chars, mode)
        except Exception as exc:
            new_body, action, reason, est, n_new, n_rew, detail = (
                body, "skip", "error:" + type(exc).__name__, None, 0, 0, {})
    applied = new_body is not body
    claims = action in ("apply", "shadow") and est is not None
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action if action != "skip" else "skip:" + reason, applied, session=session, reason=reason,
        est_tokens_avoided=est if claims else None, est_basis=EST_BASIS if claims else None,
        overhead_ms=t.ms, detail=detail))
    return new_body, ReuseCtx(mode, session, applied, est, n_new, n_rew)


_USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read", "cache_create_5m", "cache_create_1h")


def post_usage(ctx: Optional[ReuseCtx], usage: Any, *, sink: Any = None) -> None:
    """Record the provider-reported usage for a call this layer rewrote (`on`) or would have (`shadow`).
    Only an APPLIED call carries the estimate, so a shadow run can never write a saving."""
    if ctx is None or (ctx.n_new == 0 and ctx.n_rewritten == 0):
        return
    u = usage if isinstance(usage, Mapping) else {}
    observed = {k: u[k] for k in _USAGE_KEYS if isinstance(u.get(k), int) and not isinstance(u.get(k), bool)}
    if not observed:
        return
    est = ctx.est_tokens if ctx.applied else None
    lk.emit(sink, lk.LayerEvent(
        LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage", observed=observed,
        est_tokens_avoided=est, est_basis=EST_BASIS if est else None,
        detail={"rewritten": ctx.n_rewritten, "new_duplicates": ctx.n_new,
                "shadow_est_tokens": None if ctx.applied else ctx.est_tokens}))
