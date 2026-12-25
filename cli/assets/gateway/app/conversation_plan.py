"""Which features may edit a conversation, fixed at its first request (spec 002 T016, contracts/request-scope.md
"conversation_plan.py"; fields: data-model.md "ConversationPlan").

A provider refuses a request whose earlier text differs from what it saw before, so a conversation keeps the edits it
started with, or none. `begin` finds or makes the plan and puts it in the request scope; `mode_for` answers from it.
The plan is kept in plans.db beside features.json: hashes, feature names and counts, never text or a session id.

`app.py` calls `begin` (patch A1); `layer_kit` does not call `mode_for` yet (T019). Not here yet: back-off
(backoff.py) and trials (T095). docs/routing/conversation-plan.md says what each choice is.
"""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
from collections import OrderedDict
from typing import Any, Optional

import features
import layer_catalog
import layer_kit as lk
import layer_timing
import layers
import request_scope
import route_mode

MAX_ROWS = 20_000                              # stores.json "plans"
MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000
FIRST_BLOCK = "x-anthropic-billing-header:"    # how Claude Code's own first `system` block begins
NO_TEXT_ZONES = frozenset(("params", "cache_marks"))

PATH: Optional[str] = None                     # plans.db; tests put their own here
ZONES_PATH: Optional[str] = None               # edit_zones.json (made by the lab, T015)
MODULE_DIR: Optional[str] = None               # where the feature modules are

_APP = os.path.dirname(os.path.abspath(__file__))
# Features whose module is not named like them: the same names as MODULE_ALIAS in scripts/scorecard/static_facts.py.
_MODULES = {"budget": "output_budget", "delta": "delta_context", "prune": "importance_prune",
            "quota": "quota_scheduler", "resize": "marginal_resize", "trim": "layers"}
_FIELDS = ("key", "features", "arm", "answers", "updated", "mode", "short", "origin", "created_at", "last_seen",
           "broken")
_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS plans (key TEXT PRIMARY KEY, features TEXT NOT NULL, arm TEXT, answers INTEGER, "
    "updated INTEGER NOT NULL, mode TEXT NOT NULL, short INTEGER NOT NULL, origin TEXT NOT NULL, "
    "created_at INTEGER NOT NULL, last_seen INTEGER NOT NULL, broken TEXT)",
    "CREATE INDEX IF NOT EXISTS plans_seen ON plans (last_seen)",
    "CREATE TABLE IF NOT EXISTS suspended (feature TEXT PRIMARY KEY, run TEXT NOT NULL)",
)

_log = logging.getLogger("cheaper.plans")
_lock = threading.RLock()
_plans: "OrderedDict[str, Plan]" = OrderedDict()   # least recently used first
_who: dict = {}                                     # hash of session and agent -> keys
_suspended: dict = {}                               # feature -> lab run it was refused with
_db: Optional[sqlite3.Connection] = None
_reported = False
_refusals = 0
_shas: dict = {}                                    # module file -> digest, read once, like the code that runs
_zones: tuple = (None, {})                          # (file stamp, content)


@dataclasses.dataclass
class Plan:
    key: str = ""
    features: dict = dataclasses.field(default_factory=dict)    # feature -> 8 hex of its module
    arm: Optional[str] = None
    answers: Optional[int] = None
    updated: bool = False
    mode: str = "save"
    short: bool = False
    origin: str = "first_request"
    created_at: int = 0
    last_seen: int = 0
    broken: Optional[str] = None
    stored: bool = True            # not a field of the file: a permission check's plan is never kept
    who: str = ""                  # not a field of the file: for has_edits, in memory only


def _now_ms() -> int:
    return int(time.time() * 1000)


def _level() -> int:
    try:
        import backoff  # not built yet
        return backoff.level()
    except Exception:  # noqa: BLE001
        return 0


def _room_short() -> bool:
    try:
        import room  # T091
        return bool(room.short())
    except Exception:  # noqa: BLE001
        return False


def reset() -> None:
    """Forget what is in memory and close the file: what a restart of the engine does. For tests."""
    global _db, _reported, _refusals, _zones
    with _lock:
        if _db is not None:
            _db.close()
        _db, _reported, _refusals, _zones = None, False, 0, (None, {})
        _plans.clear()
        _who.clear()
        _suspended.clear()
        _shas.clear()


# ---- the file ----

def plans_path() -> str:
    """Beside features.json: that is how the gateway already finds the Cheaper folder."""
    return PATH or os.path.join(os.path.dirname(features.store_path()), "plans.db")


def _sql(work) -> Any:
    """``work(connection)``, or None when the file cannot be used. Then memory is all there is; said once."""
    global _db, _reported
    with _lock:
        try:
            if _db is None:
                path = plans_path()
                os.makedirs(os.path.dirname(path), exist_ok=True)
                os.close(os.open(path, os.O_RDWR | os.O_CREAT, 0o600))
                os.chmod(path, 0o600)
                db = sqlite3.connect(path, timeout=0.2, isolation_level=None, check_same_thread=False)
                try:
                    db.execute("PRAGMA journal_mode=WAL")
                    db.execute("PRAGMA synchronous=NORMAL")
                    for statement in _SCHEMA:
                        db.execute(statement)
                except BaseException:
                    db.close()
                    raise
                _db = db
            return work(_db)
        except (OSError, sqlite3.Error) as err:
            if not _reported:
                _reported = True
                _log.warning("conversation plans are kept in memory only: %s", type(err).__name__)
            return None


_MARKS = ", ".join("?" * len(_FIELDS))


def _row(plan: Plan) -> tuple:
    return (plan.key, json.dumps(plan.features), plan.arm, plan.answers, int(plan.updated), plan.mode, int(plan.short),
            plan.origin, plan.created_at, plan.last_seen, plan.broken)


def _read(key: str) -> Optional[Plan]:
    query = f"SELECT {', '.join(_FIELDS)} FROM plans WHERE key = ?"
    found = _sql(lambda db: db.execute(query, (key,)).fetchone())
    if found is None:
        return None
    try:
        values = dict(zip(_FIELDS, found))
        values["features"] = dict(json.loads(values["features"]))
        values["updated"], values["short"] = bool(values["updated"]), bool(values["short"])
        return Plan(**values)
    except (TypeError, ValueError):
        return None


def _insert(plan: Plan) -> None:
    def work(db):
        # The first writer wins: another engine on the same file may have made this plan already.
        db.execute(f"INSERT OR IGNORE INTO plans VALUES ({_MARKS})", _row(plan))
        db.execute("DELETE FROM plans WHERE last_seen < ?", (plan.last_seen - MAX_AGE_MS,))
        db.execute("DELETE FROM plans WHERE key IN "
                   "(SELECT key FROM plans ORDER BY last_seen DESC, rowid DESC LIMIT -1 OFFSET ?)", (MAX_ROWS,))

    _sql(work)


def _save(plan: Plan) -> None:
    """Write what may have changed since the plan was made. A mark, once in the file, is never cleared."""
    if not plan.stored:
        return
    _sql(lambda db: db.execute(
        f"INSERT INTO plans VALUES ({_MARKS}) ON CONFLICT(key) DO UPDATE SET answers = excluded.answers, "
        "updated = excluded.updated, last_seen = excluded.last_seen, "
        "broken = COALESCE(excluded.broken, plans.broken)", _row(plan)))


def _forget(key: str) -> None:
    plan = _plans.pop(key, None)
    if plan is not None:
        keys = _who.get(plan.who)
        if keys is not None:
            keys.discard(key)
            if not keys:
                del _who[plan.who]


def _remember(plan: Plan) -> None:
    with _lock:
        _plans[plan.key] = plan
        _plans.move_to_end(plan.key)
        if plan.who:
            _who.setdefault(plan.who, set()).add(plan.key)
        while len(_plans) > MAX_ROWS:
            _forget(next(iter(_plans)))


# ---- features ----

def _module_name(feature: str) -> str:
    """The module of a feature, found as `static_facts.module_of` finds it, so that the lab's digests match."""
    row = layer_catalog.BY_ID.get(feature) or layer_catalog.NEW_BY_ID.get(feature) or {}
    seam = next((r.get("module") for r in layer_catalog.SEAM_ROWS if r["id"] == feature), None)
    return (layer_catalog.STAGE_MODULE.get(feature) or row.get("module") or seam or _MODULES.get(feature)
            or feature)


def _local_imports(source: bytes, folder: str) -> list:
    """The modules of `folder` that `source` imports itself, sorted. Theirs are not followed."""
    names: set = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module)
    return sorted(n for n in names if os.path.isfile(os.path.join(folder, n + ".py")))


def _digest_module(folder: str, name: str) -> str:
    """The module and the modules beside it that it imports: a thin feature module leaves the writing to a shared
    engine (`hoist` marks the cache in cache_prefix.py), so the file alone would not show that the edit changed."""
    with open(os.path.join(folder, name + ".py"), "rb") as fh:
        source = fh.read()
    digest = hashlib.sha256(source)
    for other in _local_imports(source, folder):
        with open(os.path.join(folder, other + ".py"), "rb") as fh:
            digest.update(b"\0" + other.encode() + b"\0" + fh.read())
    return digest.hexdigest()[:8]


def _module_sha(feature: str) -> Optional[str]:
    """8 hex naming the code of the feature (`_digest_module`), or None when it cannot be read. The lab writes the
    same into edit_zones.json by calling this."""
    folder, name = MODULE_DIR or _APP, _module_name(feature)
    path = os.path.join(folder, name + ".py")
    if path not in _shas:
        try:
            _shas[path] = _digest_module(folder, name)
        except Exception:  # noqa: BLE001 - `mode_for` asks outside any try; no digest reads as byte-changing
            _shas[path] = None
    return _shas[path]


def _edit_zones() -> dict:
    """edit_zones.json, read again when it changes. Missing or broken: empty, so everything counts as editing."""
    global _zones
    path = ZONES_PATH or os.path.join(_APP, "edit_zones.json")
    try:
        info = os.stat(path)
        stamp = (path, info.st_mtime_ns, info.st_size)
    except OSError:
        return {}
    if _zones[0] != stamp:
        try:
            with open(path, "rb") as fh:
                doc = json.loads(fh.read().decode("utf-8"))
        except (OSError, ValueError, RecursionError):
            doc = {}
        _zones = (stamp, doc if isinstance(doc, dict) else {})
    return _zones[1]


def _zone(feature: str) -> dict:
    row = _edit_zones().get(feature)
    return row if isinstance(row, dict) else {}


def byte_changing(feature: str) -> bool:
    """False only for a feature the lab saw editing nothing but parameters and cache marks, with this module."""
    row = _zone(feature)
    zones = row.get("zones")
    if not isinstance(zones, list) or not all(isinstance(z, str) for z in zones):
        return True
    return bool(set(zones) - NO_TEXT_ZONES) or row.get("module_sha") != _module_sha(feature)


def _run(feature: str) -> str:
    return str(_zone(feature).get("run") or "")


def _is_suspended(feature: str) -> bool:
    """Until edit_zones.json holds a later lab run. A run id starts with its UTC time, so later ids sort after."""
    found = _sql(lambda db: db.execute("SELECT run FROM suspended WHERE feature = ?", (feature,)).fetchone())
    run = found[0] if found else _suspended.get(feature)
    return run is not None and _run(feature) <= run


def _killed_names(headers: Any) -> frozenset:
    """What this request switches off: ``all``, or the names in the kill header."""
    if str(lk._default_env().get(lk.ENV_DISABLE_ALL, "")).strip().lower() in lk._TRUTHY:
        return frozenset(("all",))
    kill = lk.header(headers, lk.KILL_HEADER) or ""
    names = {part.strip().lower() for part in kill.split(",") if part.strip()}
    return frozenset(("all",)) if names & {"all", "1", "true", "yes"} else frozenset(names)


def _on_now(headers: Any) -> list:
    """The features that are `on` for a new conversation, by the switches alone."""
    env = lk._default_env()
    prefix = lk.ENV_PREFIX
    names = {key[len(prefix):].lower() for key in env
             if key.startswith(prefix) and str(env.get(key, "")).strip().lower() == "on"}
    names.update(layer_catalog.DEFAULTS)
    on = [name for name in names if lk.layer_mode(name, headers, env) == "on"]
    # trim has its own switch, read once at start, and is not one of layer_kit.LAYERS.
    if layers.trim_config_from_env().enabled and not _killed_names(headers) & {"all", "trim"}:
        on.append("trim")
    return sorted(on)


def _planned(headers: Any) -> dict:
    out = {}
    for name in _on_now(headers):
        sha = _module_sha(name)
        if sha is None or not byte_changing(name) or not layer_timing.TIMING.allow(name) or _is_suspended(name):
            continue
        out[name] = sha
    return out


# ---- the request ----

def _without_marks(value: Any) -> Any:
    """`value` without any `cache_control`: Claude Code moves its markers from turn to turn."""
    if isinstance(value, dict):
        return {k: _without_marks(v) for k, v in value.items() if k != "cache_control"}
    if isinstance(value, list):
        return [_without_marks(v) for v in value]
    return value


def _content(value: Any) -> Any:
    """A string and a single text block mean the same; a block list is what carries a cache mark."""
    return [{"type": "text", "text": value}] if isinstance(value, str) else _without_marks(value)


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:32]


def _ids(headers: Any) -> tuple:
    session = lk.header(headers, "x-session-id") or lk.header(headers, "x-claude-code-session-id") or ""
    return session, lk.header(headers, "x-claude-code-agent-id") or ""


def _who_of(headers: Any) -> str:
    session, agent = _ids(headers)
    return _digest([session, agent]) if session else ""


def _key(body: dict, headers: Any) -> str:
    messages = [m for m in body["messages"] if isinstance(m, dict)]
    lead = ("system", "developer")            # chat completions carries its system text as messages
    first = next((m for m in messages if m.get("role") not in lead), {})
    session, agent = _ids(headers)
    if session:
        return _digest(["session", session, agent, _content(first.get("content"))])
    system = [_content(body.get("system"))] + [_content(m.get("content")) for m in messages if m.get("role") in lead]
    return _digest(["system", system, _content(first.get("content"))])


def hands_off(body: Any) -> bool:
    """True for a request that only checks whether an action is allowed. Pure."""
    if not isinstance(body, dict):
        return False
    metadata = body.get("metadata")
    user_id = metadata.get("user_id") if isinstance(metadata, dict) else None
    if isinstance(user_id, str):
        try:
            doc = json.loads(user_id)
        except (ValueError, RecursionError):
            doc = None
        if isinstance(doc, dict) and "fallback_check" in doc:
            return True
    if body.get("tools"):
        return False
    system = body.get("system")
    if isinstance(system, list) and len(system) == 1 and isinstance(system[0], dict):
        system = system[0].get("text")
    elif isinstance(system, str) and "\n" in system:
        return False                          # other text joined to the block
    return isinstance(system, str) and system.startswith(FIRST_BLOCK)


def _find(key: str, now: int) -> Optional[Plan]:
    plan = _plans.get(key) or _read(key)
    if plan is not None and now - plan.last_seen > MAX_AGE_MS:
        with _lock:
            _forget(key)
        _sql(lambda db: db.execute("DELETE FROM plans WHERE key = ?", (key,)))
        return None
    return plan


def _plan_for(body: dict, headers: Any, answers: int) -> Plan:
    now = _now_ms()
    key = _key(body, headers)
    plan = _find(key, now)
    if plan is None:
        plan = Plan(key=key, mode=route_mode.current(), created_at=now, last_seen=now)
        if answers:
            plan.origin = "late"
        elif _room_short():
            plan.short = True
        elif plan.mode == "save" and _level() < 2:
            plan.features = _planned(headers)
        _insert(plan)
        plan = _read(key) or plan
    else:
        missed = answers > 0 if plan.answers is None else answers > plan.answers + 1
        changed = not plan.updated and any(_module_sha(f) != sha for f, sha in plan.features.items())
        plan.updated = plan.updated or changed
        plan.last_seen = now
        if missed and plan.broken is None:
            plan.broken = "straight"
        if missed or changed:
            _save(plan)
    plan.who = _who_of(headers)
    _remember(plan)
    return plan


def _mark(plan: Plan, why: str) -> None:
    if plan.broken is None:
        plan.broken = why
        _save(plan)


def begin(body: Any, headers: Any) -> Optional[Plan]:
    """Once per request, after the body is parsed and before any feature runs. Never raises."""
    messages = body.get("messages") if isinstance(body, dict) else None
    if not isinstance(messages, list):
        return None
    scope = request_scope._current()
    killed: frozenset = frozenset()
    try:
        killed = _killed_names(headers)
        if hands_off(body):
            plan = Plan(mode="observe", stored=False)
        else:
            answers = sum(1 for m in messages if isinstance(m, dict) and m.get("role") == "assistant")
            plan = _plan_for(body, headers, answers)
            if _level() >= 3 or "all" in killed or killed & set(plan.features):
                _mark(plan, "straight")
            if scope is not None:
                _record_when_left(scope, plan, answers)
    except Exception:  # noqa: BLE001 - a fault here may only ever mean: no edits
        _log.warning("a conversation plan could not be made; the request goes unedited", exc_info=True)
        plan = Plan(origin="late", stored=False)
    if scope is not None:
        scope.plan, scope.killed = plan, killed
    return plan


def gave_up(raw: bytes, headers: Any) -> None:
    """An edited conversation got no turn in time (room.py), so its request goes round Cheaper unedited and the plan is
    broken. `begin` has not run, so the plan is found by its key. Never raises."""
    try:
        body = json.loads(raw)
        if not isinstance(body, dict) or not isinstance(body.get("messages"), list) or hands_off(body):
            return
        plan = _find(_key(body, headers), _now_ms())
        if plan is not None and plan.features:
            plan.who = _who_of(headers)
            _mark(plan, "deadline")
            _remember(plan)
    except Exception:  # noqa: BLE001 - the next request still finds a missed turn and marks the plan then
        _log.warning("a given-up request could not be marked in its plan", exc_info=True)


def _record_when_left(scope: Any, plan: Plan, answers: int) -> None:
    def left() -> None:
        if scope.waited:               # set by the hook at the first provider call of the caller's own
            plan.answers, plan.last_seen = answers, _now_ms()
            _save(plan)

    request_scope.on_tail(left)


def _current() -> Optional[Plan]:
    scope = request_scope._current()
    return None if scope is None else getattr(scope, "plan", None)


# ---- the answers ----

def mode_for(feature: str, live: str, killed: bool) -> str:
    """What `layer_kit.layer_mode` answers for this request: the first row of the contract's table that matches."""
    plan = _current()
    if killed:                      # also without a scope: nothing outranks a switch that is off
        if plan is not None and feature in plan.features:     # an opt-out from anything else changes no byte
            _mark(plan, "straight")
        return "off"
    if plan is None:                # a background task or a test; also a request `begin` never saw
        return live
    if plan.mode == "observe":      # a permission check's plan is one of these
        return "shadow" if live == "on" else live
    changes = byte_changing(feature)
    if plan.broken and changes:
        return "off"
    if feature in plan.features:
        return "on"
    if not changes:
        return live
    return "off" if live == "on" else live


def trim_config(cfg: Any) -> Any:
    """`cfg` of `layers.apply_request`, switched as `mode_for` would for this conversation."""
    scope = request_scope._current()
    if scope is None:
        return cfg
    killed = bool({"all", "trim"} & getattr(scope, "killed", frozenset()))
    enabled = mode_for("trim", "on" if cfg.enabled else "off", killed) == "on"
    return cfg if enabled == cfg.enabled else dataclasses.replace(cfg, enabled=enabled)


def pinned(feature: str) -> bool:
    plan = _current()
    return plan is not None and feature in plan.features


def has_edits(headers: Any) -> bool:
    """From memory and without the body, so False after a restart until the conversation's next request."""
    with _lock:
        keys = _who.get(_who_of(headers), ())
        return any(_plans[k].features and _plans[k].broken is None for k in keys)


def broken(why: str) -> None:
    plan = _current()
    if plan is not None:
        _mark(plan, why)


def refused() -> None:
    """The provider refused this request's conversation. Only conversations with edits are looked at."""
    global _refusals
    plan = _current()
    if plan is None or not plan.features or plan.broken == "refused":
        return
    blame = plan.broken is None and not plan.updated
    plan.broken = "refused"
    _refusals += 1
    _save(plan)
    if not blame:
        return
    for feature in plan.features:
        run = _run(feature)
        _suspended[feature] = run
        _sql(lambda db: db.execute("INSERT OR REPLACE INTO suspended VALUES (?, ?)", (feature, run)))


def counts() -> dict:
    """Over the plans in memory, so since the engine started. `broken` counts conversations with edits."""
    with _lock:
        plans = list(_plans.values())
    why: dict = {}
    for plan in plans:
        if plan.features and plan.broken:
            why[plan.broken] = why.get(plan.broken, 0) + 1
    return {"active": sum(1 for p in plans if p.features and not p.broken),
            "late": sum(1 for p in plans if p.origin == "late"), "broken": why, "refused": _refusals}
