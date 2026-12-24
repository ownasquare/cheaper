#!/usr/bin/env python3
"""Request-path latency of the shipped `cluster` observer, in one or more directories.

Calls `Clusterer.pre_forward` on a large request (301 messages, a 20 KB system prompt, the tool list
varying across 400 values so the signatures vary) and times ONLY that call. Two runs per directory:

  burst   as many calls as fit in a tight loop. A stress no session resembles: it outruns the writer
          thread on purpose, and `dropped` says by how much.
  paced   a call every few milliseconds, closer to a real session, where nothing should drop.

Point `--dir label=PATH` at a slow or loaded volume to see what a disk-bound design would have done: the
request path of this observer never touches the disk, so the numbers should not depend on the directory.
`docs/infra-savings/2026-12-21-cluster.md` section 6 holds the figures this produced, next to the three
synchronous designs it replaced.

Prints counts and milliseconds only. Removes its scratch directories.

Usage:  python3 scripts/cluster_latency_probe.py [--dir label=PATH ...] [--burst N] [--paced N]
                                                 [--paced-gap-ms MS]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))

import cluster_reuse as cr  # noqa: E402
import layer_kit as lk  # noqa: E402

ENV = {"CHEAPER_LAYER_CLUSTER": "shadow"}


def big_body():
    msgs = []
    for i in range(150):
        msgs.append({"role": "user", "content": "q " * 1500})
        msgs.append({"role": "assistant", "content": [
            {"type": "text", "text": "ok"},
            {"type": "tool_use", "id": "t%d" % i, "name": "Read", "input": {"path": "x"}}]})
    msgs.append({"role": "user", "content": "fix the crash"})
    return {"model": "claude-sonnet-5-5", "messages": msgs, "system": "s" * 20000}


def _pct(values, p):
    v = sorted(values)
    return v[min(len(v) - 1, int(round(p * (len(v) - 1))))]


def _stats(values):
    row = {k: round(_pct(values, p) * 1000, 3)
           for k, p in (("p50_ms", .5), ("p95_ms", .95), ("p99_ms", .99), ("p999_ms", .999))}
    row["max_ms"] = round(max(values) * 1000, 3)
    return row


def run_one(root, n, gap_s, base, variants):
    d = tempfile.mkdtemp(prefix="cluster-latency-", dir=root)
    try:
        path = os.path.join(d, "c.db")
        t0 = time.perf_counter()
        st = cr.ClusterStore(path)
        open_ms = round((time.perf_counter() - t0) * 1000, 2)
        clusterer = cr.Clusterer(store_for=lambda env, st=st: st)
        sink = lk.MemorySink()
        times = []
        for i in range(n):
            body = dict(base, tools=variants[i % len(variants)])
            t = time.perf_counter()
            clusterer.pre_forward(body, session="s%d" % (i % 40), sink=sink if i < 2000 else None,
                                  env=ENV, now=1_800_000_000.0 + i)
            times.append(time.perf_counter() - t)
            if gap_s:
                time.sleep(gap_s)
        t1 = time.perf_counter()
        drained = st.flush(300)
        row = _stats(times)
        row["layer_kit_overhead_p95_ms_first_2000"] = round(lk.p95(e.overhead_ms for e in sink.events), 3)
        row.update(calls=n, store_open_ms_once=open_ms, flush_s=round(time.perf_counter() - t1, 2),
                   drained=drained, dropped=st.dropped, write_errors=st.write_errors,
                   rows_stored=len(st.observations()), db_bytes=os.path.getsize(path),
                   wal_bytes_at_end=os.path.getsize(path + "-wal") if os.path.exists(path + "-wal") else 0)
        st.close()
        return row
    finally:
        shutil.rmtree(d, ignore_errors=True)


def measure(dirs, burst=60000, paced=3000, paced_gap=0.004):
    base = big_body()
    variants = [[{"name": "T%d_%d" % (i, j), "description": "d", "input_schema": {"type": "object"}}
                 for j in range(3)] for i in range(400)]
    out = {"load_at_start": round(os.getloadavg()[0], 1)}
    for label, root in dirs.items():
        out["%s_burst" % label] = run_one(root, burst, 0.0, base, variants)
        out["%s_paced" % label] = run_one(root, paced, paced_gap, base, variants)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dir", action="append", default=[], metavar="LABEL=PATH")
    ap.add_argument("--burst", type=int, default=60000)
    ap.add_argument("--paced", type=int, default=3000)
    ap.add_argument("--paced-gap-ms", type=float, default=4.0)
    a = ap.parse_args(argv)
    dirs = dict(item.split("=", 1) for item in a.dir) or {"here": tempfile.gettempdir()}
    print(json.dumps(measure(dirs, a.burst, a.paced, a.paced_gap_ms / 1000.0), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
