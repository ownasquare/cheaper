#!/usr/bin/env python3
"""Memory budget for Claude sessions on this Mac.

Why this exists. On 2026-12-20 between 22:00 and 23:30 PT the Claude desktop app's process tree grew
from about 10 GB to about 56 GB (footprint) on a 36 GB Mac, because about 140 sessions were live at
once and every session carries its own CLI plus its own copies of the MCP helper servers. Starts slowed
from 1 s to 70 s, 19 sessions died at startup with "Can't read the current directory (EINTR)", and 82
more were killed by the app after about 16 minutes without output. 101 of 161 sessions ended `failed`.
Owner, 2026-12-21: keep the whole tree at or under 32 GB, and let finished sessions make room for the
next ones. GB here is GiB, the unit the app's own [process-memory] log line uses.

What it does.
  pre       PreToolUse hook for session-starting tools (start_session, hand_off_to_session). Exit 2
            with the reason on stderr when the start would not fit under the ceiling. A start that
            fits records a short reservation, so a burst of starts cannot all pass before the first
            one has grown. Cards (initiation "offer" or "own_initiative" without a proposal id) start
            nothing and always pass.
  check     The current footprint, the reservations, and how many more sessions fit. The thread
            watchdog reads this to resume only what fits.
  reserve   Take reservations for N starts (used by the watchdog after it decides to resume).
  snapshot  Footprint of the app's process tree, by process name. Read-only.
  orphans   Helper servers whose parent is gone. Read-only.
  reap      Same list; with --apply, SIGTERM the ones that are provably stale.

Measurement. libproc `proc_pid_rusage` `ri_phys_footprint`, summed over the app's process tree: the
same quantity the app logs as tree_footprint_sum, and it counts compressed and swapped memory, so it
can pass physical RAM, which is exactly the overload. No `ps`, no argv is ever read or printed.

Fail-open on internal errors (warning on stderr, exit 0), like the board gate, so a broken probe
cannot stop every session from starting. Every block is an explicit exit 2 with the reason shown.
"""
from __future__ import annotations

import collections
import ctypes
import fcntl
import json
import os
import signal
import subprocess
import sys
import time

GIB = 1024 ** 3


def _num(name, default):
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return float(default)


CEILING_GB = _num("SESSION_BUDGET_GB", 32)
COST_GB = _num("SESSION_BUDGET_COST_GB", 0.5)  # measured 2026-12-21 00:22 PT: (12.0 GB tree - 1.9 GB app) / 20 CLIs = 0.50
RESERVE_SECONDS = _num("SESSION_BUDGET_RESERVE_SECONDS", 240)
STATE_DIR = os.path.expanduser(os.environ.get("SESSION_BUDGET_STATE", "~/.local/state/session-budget"))
FAKE_GB = os.environ.get("SESSION_BUDGET_FAKE_FOOTPRINT_GB")  # tests only: skip libproc

APP_SUFFIX = "/Contents/MacOS/Claude"
START_TOOLS = ("start_session", "hand_off_to_session")
CARD_INITIATIONS = ("offer", "own_initiative")
# Helper servers every session spawns for itself. Literal regexes for `pgrep -f` (PID-only output).
HELPERS = tuple(p for p in os.environ.get(
    "SESSION_BUDGET_HELPERS",
    "chrome-devtools-mcp,desktop-commander,@playwright/mcp,mcp-server-pdf,server-pdf").split(",") if p)
HELPER_COMM_PREFIXES = ("node", "npm", "npx", "python", "uv", "bun", "deno")  # lower-case; python3.12 and Python match
CLIENT_COMMS = tuple(c for c in os.environ.get("SESSION_BUDGET_CLIENT_COMMS", "claude").split(",") if c)


class Unavailable(Exception):
    pass


# ----------------------------------------------------------------------------------------
# libproc probe (macOS)
# ----------------------------------------------------------------------------------------

class _BsdInfo(ctypes.Structure):
    _fields_ = [
        ("pbi_flags", ctypes.c_uint32), ("pbi_status", ctypes.c_uint32), ("pbi_xstatus", ctypes.c_uint32),
        ("pbi_pid", ctypes.c_uint32), ("pbi_ppid", ctypes.c_uint32), ("pbi_uid", ctypes.c_uint32),
        ("pbi_gid", ctypes.c_uint32), ("pbi_ruid", ctypes.c_uint32), ("pbi_rgid", ctypes.c_uint32),
        ("pbi_svuid", ctypes.c_uint32), ("pbi_svgid", ctypes.c_uint32), ("rfu_1", ctypes.c_uint32),
        ("pbi_comm", ctypes.c_char * 16), ("pbi_name", ctypes.c_char * 32),
        ("pbi_nfiles", ctypes.c_uint32), ("pbi_pgid", ctypes.c_uint32), ("pbi_pjobc", ctypes.c_uint32),
        ("e_tdev", ctypes.c_uint32), ("e_tpgid", ctypes.c_uint32), ("pbi_nice", ctypes.c_int32),
        ("pbi_start_tvsec", ctypes.c_uint64), ("pbi_start_tvusec", ctypes.c_uint64),
    ]


class _RusageV0(ctypes.Structure):
    _fields_ = [
        ("ri_uuid", ctypes.c_uint8 * 16), ("ri_user_time", ctypes.c_uint64), ("ri_system_time", ctypes.c_uint64),
        ("ri_pkg_idle_wkups", ctypes.c_uint64), ("ri_interrupt_wkups", ctypes.c_uint64),
        ("ri_pageins", ctypes.c_uint64), ("ri_wired_size", ctypes.c_uint64),
        ("ri_resident_size", ctypes.c_uint64), ("ri_phys_footprint", ctypes.c_uint64),
        ("ri_proc_start_abstime", ctypes.c_uint64), ("ri_proc_exit_abstime", ctypes.c_uint64),
    ]


class Proc(collections.namedtuple("Proc", "pid ppid uid comm start")):
    pass


class Probe:
    PROC_PIDTBSDINFO = 3

    def __init__(self):
        if sys.platform != "darwin":
            raise Unavailable("libproc is macOS-only")
        if ctypes.sizeof(_BsdInfo) != 136:
            raise Unavailable("proc_bsdinfo layout is not the one this probe was written for")
        lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
        lib.proc_listallpids.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.proc_pidinfo.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_int]
        lib.proc_pid_rusage.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
        lib.proc_pidpath.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
        self.lib = lib

    def pids(self):
        n = self.lib.proc_listallpids(None, 0)
        if n <= 0:
            raise Unavailable("proc_listallpids returned nothing")
        buf = (ctypes.c_int * (n * 2 + 64))()
        got = self.lib.proc_listallpids(buf, ctypes.sizeof(buf))
        if got <= 0:
            raise Unavailable("proc_listallpids failed")
        return [buf[i] for i in range(min(got, len(buf))) if buf[i] > 0]

    def proc(self, pid):
        info = _BsdInfo()
        if self.lib.proc_pidinfo(pid, self.PROC_PIDTBSDINFO, 0, ctypes.byref(info), ctypes.sizeof(info)) != ctypes.sizeof(info):
            return None
        return Proc(pid, info.pbi_ppid, info.pbi_uid, info.pbi_comm.decode("utf-8", "replace"), info.pbi_start_tvsec)

    def footprint(self, pid):
        ru = _RusageV0()
        if self.lib.proc_pid_rusage(pid, 0, ctypes.byref(ru)) != 0:
            return None
        return int(ru.ri_phys_footprint)

    def path(self, pid):
        buf = ctypes.create_string_buffer(4096)
        n = self.lib.proc_pidpath(pid, buf, 4096)
        return buf.value.decode("utf-8", "replace") if n > 0 else ""


def all_procs(probe):
    procs = {}
    for pid in probe.pids():
        p = probe.proc(pid)
        if p:
            procs[pid] = p
    return procs


def children_map(procs):
    kids = collections.defaultdict(list)
    for p in procs.values():
        kids[p.ppid].append(p.pid)
    return kids


def descendants(kids, root):
    out, stack = [], [root]
    while stack:
        pid = stack.pop()
        out.append(pid)
        stack.extend(kids.get(pid, []))
    return out


def find_root(probe, procs):
    """The Claude app's main process: comm "Claude" and a path ending in Contents/MacOS/Claude."""
    me = os.getuid()
    best, best_n = None, -1
    kids = children_map(procs)
    for p in procs.values():
        if p.uid != me or p.comm != "Claude":
            continue
        if not probe.path(p.pid).endswith(APP_SUFFIX):
            continue
        n = len(descendants(kids, p.pid))
        if n > best_n:
            best, best_n = p.pid, n
    return best


# ----------------------------------------------------------------------------------------
# Snapshot and the decision
# ----------------------------------------------------------------------------------------

def snapshot(probe=None, root_pid=None):
    """{'footprint_gb', 'root_pid', 'procs', 'cli', 'by_name': [(name, count, gb)]}. Raises Unavailable."""
    if FAKE_GB is not None:
        return {"footprint_gb": float(FAKE_GB), "root_pid": -1, "procs": 0, "cli": 0, "by_name": []}
    probe = probe or Probe()
    procs = all_procs(probe)
    root = root_pid or find_root(probe, procs)
    if root is None or root not in procs:
        raise Unavailable("the Claude app process was not found")
    tree = descendants(children_map(procs), root)
    total, by_gb, by_n = 0, collections.Counter(), collections.Counter()
    for pid in tree:
        fp = probe.footprint(pid) or 0
        total += fp
        name = procs[pid].comm
        by_gb[name] += fp
        by_n[name] += 1
    by_name = sorted(((n, by_n[n], by_gb[n] / GIB) for n in by_gb), key=lambda t: -t[2])
    return {"footprint_gb": total / GIB, "root_pid": root, "procs": len(tree),
            "cli": sum(by_n[c] for c in CLIENT_COMMS), "by_name": by_name}


def decide(footprint_gb, reserved_gb, cost_gb=None, ceiling_gb=None):
    """Pure. A start fits when footprint + reservations + its own cost stay at or under the ceiling."""
    cost = COST_GB if cost_gb is None else cost_gb
    ceiling = CEILING_GB if ceiling_gb is None else ceiling_gb
    free = ceiling - footprint_gb - reserved_gb
    slots = int(free // cost) if free >= 0 and cost > 0 else 0
    return {"allow": free >= cost, "free_gb": free, "slots": slots, "cost_gb": cost, "ceiling_gb": ceiling}


# ----------------------------------------------------------------------------------------
# Reservations (atomic across hook processes)
# ----------------------------------------------------------------------------------------

def _locked(fn):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(os.path.join(STATE_DIR, "lock"), "a+") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            return fn()
        finally:
            fcntl.flock(lk, fcntl.LOCK_UN)


def _load_reservations(now):
    try:
        with open(os.path.join(STATE_DIR, "reservations.json")) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    return [r for r in data if isinstance(r, dict) and now - float(r.get("ts", 0)) < RESERVE_SECONDS]


def _save_reservations(items):
    tmp = os.path.join(STATE_DIR, "reservations.json.tmp")
    with open(tmp, "w") as fh:
        json.dump(items, fh)
    os.replace(tmp, os.path.join(STATE_DIR, "reservations.json"))


def reserved_gb(now=None):
    now = time.time() if now is None else now
    return _locked(lambda: sum(float(r.get("gb", 0)) for r in _load_reservations(now)))


def admit(snap, who, count=1, now=None):
    """Atomically: decide for `count` starts and, if they all fit, reserve them. Returns the decision."""
    now = time.time() if now is None else now

    def go():
        res = _load_reservations(now)
        reserved = sum(float(r.get("gb", 0)) for r in res)
        d = decide(snap["footprint_gb"], reserved)
        d["reserved_gb"] = reserved
        need = count * d["cost_gb"]
        d["allow"] = d["free_gb"] >= need
        if d["allow"]:
            res.extend({"ts": now, "gb": d["cost_gb"], "who": who} for _ in range(count))
        _save_reservations(res)
        return d

    return _locked(go)


def _log_event(event, **fields):
    try:
        os.makedirs(STATE_DIR, exist_ok=True)
        path = os.path.join(STATE_DIR, "events.log")
        if os.path.exists(path) and os.path.getsize(path) > 1_000_000:
            with open(path) as fh:
                tail = fh.readlines()[-200:]
            with open(path, "w") as fh:
                fh.writelines(tail)
        with open(path, "a") as fh:
            fh.write(json.dumps({"ts": round(time.time(), 1), "event": event, **fields}) + "\n")
    except OSError:
        pass


# ----------------------------------------------------------------------------------------
# The hook
# ----------------------------------------------------------------------------------------

def is_start_tool(name):
    return name.startswith("mcp__") and name.rsplit("__", 1)[-1] in START_TOOLS


def handle_pre(data):
    tool = data.get("tool_name") or ""
    if not is_start_tool(tool):
        return 0
    tin = data.get("tool_input") or {}
    if tin.get("initiation") in CARD_INITIATIONS and not tin.get("proposal_id"):
        return 0  # a card for the user to start; nothing runs now
    who = data.get("session_id") or "unknown"
    snap = snapshot()
    d = admit(snap, who)
    _log_event("allow" if d["allow"] else "deny", who=who, footprint_gb=round(snap["footprint_gb"], 2),
               reserved_gb=round(d["reserved_gb"], 2), free_gb=round(d["free_gb"], 2))
    if d["allow"]:
        return 0
    wait = 2 if d["reserved_gb"] > 0 else 5
    sys.stderr.write(
        "Session start deferred by the memory budget: the Claude app is using "
        f"{snap['footprint_gb']:.1f} GB of the {d['ceiling_gb']:.0f} GB ceiling and {d['reserved_gb']:.1f} GB is "
        f"reserved for sessions still starting. A start needs about {d['cost_gb']:.2f} GB and "
        f"{max(d['free_gb'], 0):.1f} GB is free. Nothing was started. Retry in about {wait} minutes: a start fits "
        "once running sessions finish or are evicted. Do not start it another way, and do not start several at once.\n")
    return 2


# ----------------------------------------------------------------------------------------
# Stale helper processes
# ----------------------------------------------------------------------------------------

def _run(cmd, timeout=20):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def helper_pids():
    """PIDs whose command line matches a helper pattern. `pgrep -f` prints PIDs only, never argv."""
    me = {os.getpid(), os.getppid()}
    out = set()
    for pat in HELPERS:
        for tok in _run(["pgrep", "-f", "--", pat]).stdout.split():
            if tok.isdigit() and int(tok) not in me:
                out.add(int(tok))
    return sorted(out)


def _lsof_fields(pids, extra):
    """Parse `lsof -F pfdtn` into [(pid, fd, type, device, name)]. Raises on a failed run."""
    r = _run(["lsof", "-nP", "-a", "-p", ",".join(str(p) for p in pids), *extra, "-F", "pfdtn"], timeout=40)
    rows, pid, fd, typ, dev = [], None, None, None, None
    for line in r.stdout.splitlines():
        k, v = line[:1], line[1:]
        if k == "p":
            pid = int(v)
        elif k == "f":
            fd, typ, dev = v, None, None
        elif k == "t":
            typ = v
        elif k == "d":
            dev = v
        elif k == "n":
            rows.append((pid, fd, typ, dev, v))
    return rows


def _has_listener(pid):
    try:
        r = _run(["lsof", "-nP", "-a", "-p", str(pid), "-iTCP", "-sTCP:LISTEN", "-t"])
    except (OSError, subprocess.TimeoutExpired):
        return True  # unknown: keep it
    return bool(r.stdout.strip())


def _attached_to_live_client(pid, client_pids):
    """True when one end of this helper's stdio pipe is held by a live session CLI (or we cannot tell)."""
    if not client_pids:
        return False
    try:
        mine = {n[2:] for (_, fd, typ, _, n) in _lsof_fields([pid], ["-d", "0,1,2"])
                if typ in ("PIPE", "unix") and n.startswith("->")}
        if not mine:
            return False
        theirs = {dev for (_, _, typ, dev, _) in _lsof_fields(client_pids, [])
                  if typ in ("PIPE", "unix") and dev}
    except (OSError, subprocess.TimeoutExpired):
        return True  # unknown: keep it
    return bool(mine & theirs)


def orphan_report(min_age_minutes=10, probe=None):
    """One row per helper-pattern process, with a verdict. Only verdict 'stale' is ever reaped."""
    probe = probe or Probe()
    procs = all_procs(probe)
    kids = children_map(procs)
    me = os.getuid()
    now = time.time()
    clients = sorted(p.pid for p in procs.values() if p.uid == me and p.comm in CLIENT_COMMS)
    rows = []
    for pid in helper_pids():
        p = procs.get(pid)
        if not p or p.uid != me:
            continue
        age = (now - p.start) / 60.0
        fp = (probe.footprint(pid) or 0) / GIB
        row = {"pid": pid, "comm": p.comm, "ppid": p.ppid, "age_min": round(age, 1), "footprint_gb": round(fp, 3)}
        if not p.comm.lower().startswith(HELPER_COMM_PREFIXES):
            row["verdict"] = "kept: not a helper runtime"
        elif p.ppid != 1:
            row["verdict"] = "kept: has a live parent"
        elif age < min_age_minutes:
            row["verdict"] = f"kept: orphaned under {min_age_minutes} min"
        elif _has_listener(pid):
            row["verdict"] = "kept: listens on a port"
        elif _attached_to_live_client(pid, clients):
            row["verdict"] = "kept: its stdio pipe is held by a live session"
        else:
            row["verdict"] = "stale"
            row["subtree"] = [d for d in descendants(kids, pid) if d != pid and procs.get(d) and procs[d].uid == me]
        rows.append(row)
    return rows


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def reap(rows, apply):
    """SIGTERM stale helpers (descendants first). Never SIGKILL. Returns the rows with an 'action'."""
    for row in rows:
        if row["verdict"] != "stale":
            row["action"] = "kept"
            continue
        if not apply:
            row["action"] = "would-terminate"
            continue
        targets = list(reversed(row.get("subtree", []))) + [row["pid"]]
        for t in targets:
            try:
                os.kill(t, signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass
        deadline = time.time() + 10
        while time.time() < deadline and any(_alive(t) for t in targets):
            time.sleep(0.25)
        left = [t for t in targets if _alive(t)]
        row["action"] = "terminated" if not left else f"sigterm sent, still running: {left}"
    return rows


# ----------------------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------------------

def _flag(argv, name, default=None):
    if name in argv:
        i = argv.index(name)
        return argv[i + 1] if i + 1 < len(argv) else default
    return default


def cmd_check(argv):
    out = {"ceiling_gb": CEILING_GB, "cost_gb": COST_GB}
    try:
        snap = snapshot()
        res = reserved_gb()
        d = decide(snap["footprint_gb"], res)
        out.update(ok=True, footprint_gb=round(snap["footprint_gb"], 2), reserved_gb=round(res, 2),
                   free_gb=round(d["free_gb"], 2), slots=d["slots"], procs=snap["procs"], cli=snap["cli"])
    except Exception as exc:  # unmeasured is an answer; a traceback is not
        out.update(ok=False, error=str(exc)[:200], slots=None)
    print(json.dumps(out) if "--json" in argv else
          (f"{out['footprint_gb']} GB of {out['ceiling_gb']} GB, {out['reserved_gb']} GB reserved, "
           f"{out['slots']} more session(s) fit" if out["ok"] else f"unmeasured: {out['error']}"))
    return 0 if out["ok"] else 1


def cmd_snapshot(argv):
    snap = snapshot()
    top = int(_flag(argv, "--top", "12"))
    if "--json" in argv:
        print(json.dumps(snap))
        return 0
    print(f"app pid {snap['root_pid']}: {snap['procs']} processes, {snap['footprint_gb']:.2f} GB footprint "
          f"(ceiling {CEILING_GB:.0f} GB), {snap['cli']} session CLI(s)")
    for name, n, gb in snap["by_name"][:top]:
        print(f"  {gb:7.2f} GB  {n:4d}  {name}")
    return 0


def cmd_reserve(argv):
    n = int(_flag(argv, "--count", "1"))
    who = _flag(argv, "--who", "watchdog")
    d = admit(snapshot(), who, count=n)
    print(json.dumps({"allow": d["allow"], "count": n, "free_gb": round(d["free_gb"], 2)}))
    return 0 if d["allow"] else 1


def cmd_orphans(argv, apply):
    rows = reap(orphan_report(int(_flag(argv, "--min-age-minutes", "10"))), apply)
    if "--json" in argv:
        print(json.dumps(rows))
    else:
        for r in rows:
            print(f"pid {r['pid']:>6} {r['comm']:<8} age {r['age_min']:>7} min  {r['footprint_gb']:6.3f} GB  "
                  f"{r['verdict']}  -> {r['action']}")
        stale = [r for r in rows if r["verdict"] == "stale"]
        print(f"{len(rows)} helper process(es) matched, {len(stale)} stale, "
              f"{sum(r['footprint_gb'] for r in stale):.2f} GB")
    return 0


def main(argv):
    mode = argv[1] if len(argv) > 1 else ""
    if mode == "pre":
        try:
            return handle_pre(json.load(sys.stdin))
        except Exception as exc:  # fail open, loudly
            sys.stderr.write(f"session_budget: could not measure, allowing: {exc}\n")
            _log_event("fail_open", error=str(exc)[:200])
            return 0
    try:
        if mode == "check":
            return cmd_check(argv)
        if mode == "snapshot":
            return cmd_snapshot(argv)
        if mode == "reserve":
            return cmd_reserve(argv)
        if mode == "orphans":
            return cmd_orphans(argv, apply=False)
        if mode == "reap":
            return cmd_orphans(argv, apply="--apply" in argv)
    except Unavailable as exc:
        sys.stderr.write(f"session_budget: {exc}\n")
        return 1
    sys.stderr.write(__doc__.split("What it does.")[0] + "\nUsage: session_budget.py pre|check|reserve|snapshot|orphans|reap\n")
    return 2 if mode else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
