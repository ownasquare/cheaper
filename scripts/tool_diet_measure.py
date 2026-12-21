#!/usr/bin/env python3
"""Per-session memory of the heavy MCP helper servers, read from the live process table.

  python3 scripts/tool_diet_measure.py [--json]

READ-ONLY. It starts nothing, signals nothing, and never reads a command line: processes are found
with `pgrep -f -- <pattern>` (PIDs only) and sized with libproc (`ri_phys_footprint`, the number the
Claude app logs as tree_footprint_sum). A matched process is charged to the `claude` session CLI it
descends from, so the answer is memory PER SESSION, not per process. The helper's own footprint in
each session that has it is the memory a session would not start if the helper were off. The whole
session total gives the share it is; sessions differ in what they do, so a with-versus-without
comparison of totals is an association, not an experiment. macOS only (libproc).
"""

import importlib.util
import json
import os
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
REGISTRY = os.path.join(REPO, "cli", "assets", "gateway", "app", "tool_diet_registry.json")
HOOK = os.path.join(REPO, ".claude", "hooks", "session_budget.py")
MIB = 1024 * 1024
MAX_HOPS = 16


def load_budget():
    spec = importlib.util.spec_from_file_location("session_budget_probe", HOOK)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def pids_for(pattern):
    """PIDs whose command line matches `pattern`. PID-only output; None when pgrep is unusable."""
    try:
        r = subprocess.run(["pgrep", "-f", "--", pattern], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode not in (0, 1):
        return None
    return [int(x) for x in r.stdout.split() if x.isdigit()]


def session_of(pid, ppid_of, comm_of):
    """The pid of the `claude` CLI this process descends from, or None."""
    for _ in range(MAX_HOPS):
        if comm_of.get(pid) == "claude":
            return pid
        nxt = ppid_of.get(pid)
        if not nxt or nxt == pid:
            return None
        pid = nxt
    return None


def stats(values):
    if not values:
        return None
    v = sorted(values)
    return {"n": len(v), "median_mb": round(statistics.median(v), 1), "mean_mb": round(statistics.fmean(v), 1),
            "min_mb": round(v[0], 1), "max_mb": round(v[-1], 1)}


def measure(patterns, ppid_of, comm_of, footprint_of, pid_lookup, session_total_of=None):
    """{label: {sessions: stats of MB per session, processes_per_session: stats, unattributed: n}}."""
    out = {}
    for label, pat in patterns:
        pids = pid_lookup(pat)
        if pids is None:
            out[label] = {"error": "pgrep unusable"}
            continue
        per_session, count, orphan = {}, {}, 0
        for pid in pids:
            fp = footprint_of(pid)
            if fp is None:
                continue
            s = session_of(pid, ppid_of, comm_of)
            if s is None:
                orphan += 1
                continue
            per_session[s] = per_session.get(s, 0) + fp
            count[s] = count.get(s, 0) + 1
        mb = [b / MIB for b in per_session.values()]
        row = {"pattern": pat, "processes": len(pids), "sessions": stats(mb),
               "processes_per_session": stats(list(count.values())), "unattributed": orphan,
               "total_mb": round(sum(mb), 1)}
        if session_total_of is not None and per_session:
            share = [per_session[s] / session_total_of(s) for s in per_session if session_total_of(s)]
            row["share_of_session_pct"] = stats([x * 100 for x in share])
        out[label] = row
    return out


def main(argv):
    sb = load_budget()
    probe = sb.Probe()
    procs = sb.all_procs(probe)
    kids = sb.children_map(procs)
    ppid_of = {p.pid: p.ppid for p in procs.values()}
    comm_of = {p.pid: p.comm for p in procs.values()}
    cli = [p.pid for p in procs.values() if p.comm == "claude"]

    def total_of(pid):
        return sum(probe.footprint(x) or 0 for x in sb.descendants(kids, pid))

    reg = json.load(open(REGISTRY, encoding="utf-8"))
    pats, seen = [], set()
    for s in reg["servers"]:
        for pat in s.get("process_patterns", []):
            if pat not in seen:
                seen.add(pat)
                pats.append((pat, pat))
    for pat in ("@playwright/mcp", "mcp-server-pdf"):
        pats.append((pat + " (control, not on the diet)", pat))
    res = measure(pats, ppid_of, comm_of, probe.footprint, pids_for, total_of)
    totals = [total_of(p) / MIB for p in cli]
    doc = {"sessions": len(cli), "session_total_mb": stats(totals), "helpers": res,
           "note": "libproc ri_phys_footprint per process, summed per session CLI; read-only"}
    if "--json" in argv:
        print(json.dumps(doc, indent=1))
        return 0
    print(f"{len(cli)} session CLIs; whole-session footprint {doc['session_total_mb']}")
    for label, r in res.items():
        if "error" in r:
            print(f"  {label}: {r['error']}")
            continue
        print(f"  {label}: {r['processes']} processes in {r['sessions']['n'] if r['sessions'] else 0} sessions"
              f"\n      per session {r['sessions']}\n      processes per session {r['processes_per_session']}"
              f"\n      share of the session {r.get('share_of_session_pct')}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
