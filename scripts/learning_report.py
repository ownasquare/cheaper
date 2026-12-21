#!/usr/bin/env python3
"""Learning loop PHASE B: the offline report and the validation gate. Read-only. Changes nothing.

Design: docs/learning-loop/2026-12-20-retry-rate-learning-loop-design.md, sections 8 and 10. This
reads the database phase A writes (`learning_store.py`) and answers ONE question: is the re-ask proxy
(`sim_next >= tau`) good enough to be allowed to influence anything? The answer is allowed to be no.

THE DATABASE IS OPENED READ-ONLY (a SQLite `mode=ro` URI). This tool cannot write, create or purge it.

WHAT CAN AND CANNOT BE DECIDED HERE
  * gate item 1, label coverage          -> computed from the database.
  * gate item 2, agreement with the owner's hand labels
                                          -> computed from a labels file the OWNER fills in. The
                                             database holds no prompt text on purpose, so this tool
                                             can only hand the owner a BLIND list (ids and times)
                                             to find in their own history. See `template`.
  * gate items 3 (holdout effect) and 4 (offline price check)
                                          -> NOT EVALUABLE in phase B. Item 3 needs the randomized
                                             arm that phase C creates, and item 4 needs a floor
                                             that phase D creates. They are reported as exactly
                                             that, never as a pass. (The design lists all four as
                                             one gate; items 1 and 2 are what can gate phase C.)

EVERYTHING IS UNVALIDATED UNTIL ITEM 2 PASSES. `reasked_at_tau` is a threshold on a sketch
similarity, not an observation of a user being dissatisfied.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import sqlite3
import sys
import time
from collections import Counter
from datetime import datetime
from typing import Any, Optional
from urllib.parse import quote

GRID = [k / 16 for k in range(8, 17)]          # 0.5 .. 1.0; the sketch has 16 slots
DISPLAY_TAU = 0.8
SETTLE_HOURS = 24.0                             # a turn this old has had its chance to be followed
MIN_SETTLED = 100                               # fewer settled turns than this: no verdict
MIN_CELL = 30                                   # design section 8: per (signature, tier) cell
COVERAGE_BAR = 0.5                              # design section 8, item 1
AGREE_BAR = 0.85                                # design section 8, item 2
MIN_LABELS = 100                                # design section 8, item 2: 100 turns
MIN_PER_CLASS = 20                              # non-unsure labels needed in EACH owner class
VALID_LABELS = ("reask", "accepted", "unsure")


def default_db() -> str:
    return os.environ.get("CHEAPER_LEARNING_DB") or os.path.join(
        os.path.expanduser("~"), ".cheaper", "learning.db")


def open_ro(path: str) -> sqlite3.Connection:
    """Open read-only, or exit with a message. Never creates a file."""
    if not os.path.exists(path):
        raise SystemExit(f"no learning database at {path} (phase A has recorded nothing yet)")
    c = sqlite3.connect("file:" + quote(path) + "?mode=ro", uri=True, timeout=2.0)
    c.row_factory = sqlite3.Row
    return c


def load_rows(path: str) -> list:
    c = open_ro(path)
    try:
        return [dict(r) for r in c.execute(
            "SELECT id, conv, turn_idx, family, model, tier, task_class, hops, tool_errors,"
            " status, sim_next, ts, ts_next FROM turns ORDER BY id")]
    finally:
        c.close()


def row_key(r: dict) -> str:
    return f"{r['conv']}:{r['turn_idx']}:{r['family']}"


def wilson(k: float, n: float, z: float = 1.96) -> Optional[list]:
    """95% Wilson interval for k successes in n trials (n may be an effective, fractional n)."""
    if not n or n <= 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    a = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [round(max(0.0, (c - a) / d), 4), round(min(1.0, (c + a) / d), 4)]


def iso(ts: Optional[float]) -> str:
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="minutes") if ts else ""


# --- the report (gate item 1 and the shape of the proxy) -----------------------------------

def report(rows: list, now: Optional[float] = None, settle_hours: float = SETTLE_HOURS) -> dict:
    now = time.time() if now is None else now
    cutoff = now - settle_hours * 3600
    turns = len(rows)
    lab = [r for r in rows if r["sim_next"] is not None]
    settled = [r for r in rows if r["ts"] <= cutoff]
    settled_lab = [r for r in settled if r["sim_next"] is not None]
    convs = {(r["conv"], r["family"]) for r in rows}
    last_idx = {}
    for r in rows:
        k = (r["conv"], r["family"])
        last_idx[k] = max(last_idx.get(k, -1), r["turn_idx"])
    ended = [r for r in settled if r["turn_idx"] == last_idx[(r["conv"], r["family"])]]
    single = [k for k in convs if last_idx[k] == 0]

    cov = (len(settled_lab) / len(settled)) if settled else None
    if len(settled) < MIN_SETTLED:
        verdict = "INSUFFICIENT_DATA"
    else:
        verdict = "PASS" if cov >= COVERAGE_BAR else "FAIL"

    hist = Counter(int(round(r["sim_next"] * 16)) for r in lab)
    sweep = []
    for tau in GRID:
        n = len(lab)
        k = sum(1 for r in lab if r["sim_next"] >= tau - 1e-9)
        sweep.append({"tau": tau, "labelled": n, "reasked": k,
                      "rate": (k / n) if n else None, "interval": wilson(k, n)})
    mid = [s for s in sweep if 0.625 <= s["tau"] <= 0.875 and s["rate"] is not None]
    swing = (max(s["rate"] for s in mid) - min(s["rate"] for s in mid)) if mid else None

    cells = {}
    for r in lab:
        c = cells.setdefault((r["family"], r["tier"], r["task_class"]), [0, 0])
        c[0] += 1
        c[1] += 1 if r["sim_next"] >= DISPLAY_TAU - 1e-9 else 0
    cell_rows = [{"family": f, "tier": t, "task_class": tc, "labelled": n, "reasked": k,
                  "rate": k / n, "below_minimum": n < MIN_CELL}
                 for (f, t, tc), (n, k) in sorted(cells.items())]

    def rate(sub):
        n = len(sub)
        k = sum(1 for r in sub if r["sim_next"] >= DISPLAY_TAU - 1e-9)
        return {"labelled": n, "reasked": k, "rate": (k / n) if n else None}
    errs = {"with_tool_errors": rate([r for r in lab if (r["tool_errors"] or 0) > 0]),
            "without_tool_errors": rate([r for r in lab if not (r["tool_errors"] or 0)])}
    statuses = [r["status"] for r in rows if r["status"] is not None]

    return {
        "turns": turns, "conversations": len(convs), "labelled": len(lab),
        "settle_hours": settle_hours, "settled_turns": len(settled),
        "gate_item_1_label_coverage": {
            "value": cov, "bar": COVERAGE_BAR, "verdict": verdict,
            "settled_turns_that_ended_a_conversation": len(ended),
            "single_turn_conversations": len(single),
            "min_settled_for_a_verdict": MIN_SETTLED,
            "how_to_read": ("Every conversation's last turn can never have a successor, so this is "
                            "largely the share of turns that are not the last turn of a "
                            "conversation. Single-turn traffic (one-shot calls, sub-agents) caps "
                            "it: a FAIL here may mean the bar, not the proxy, is wrong. The owner "
                            "decides; this tool reports the cap."),
        },
        "similarity_histogram_by_sixteenths": {str(k): hist.get(k, 0) for k in range(17)},
        "threshold_sweep": sweep,
        "rate_swing_between_tau_0.625_and_0.875": swing,
        "cells": cell_rows,
        "descriptive_only_tool_errors_vs_reask_at_0.8": errs,
        "http_status": {"recorded": len(statuses),
                        "non_2xx": sum(1 for s in statuses if not 200 <= s < 300)},
        "caveat": ("`reasked` is `sim_next >= tau`, a sketch similarity. It is NOT validated until "
                   "gate item 2 passes. Turns with no successor are excluded, never counted as "
                   "successes."),
    }


# --- the hand-label template (gate item 2, step 1) -----------------------------------------

TEMPLATE_COLUMNS = ["id", "when", "next_turn_when", "family", "model", "tier", "task_class",
                    "hops", "label", "notes"]


def make_template(rows: list, n: int = MIN_LABELS, seed: int = 1) -> tuple:
    """(csv_rows, key). A BLIND sample of labelled turns for the owner to judge.

    The owner sees an id, WHEN the turn and its successor happened, and which model served it, and
    never the similarity: a labeller who can see the proxy will agree with it. The sample is
    STRATIFIED (half from `sim_next >= 0.5`, half from below) because re-asks are rare, and a plain
    random 100 might hold five. The stratum of each id and the stratum sizes go in the KEY, which
    the owner does not read; `gate` re-weights by it so the agreement estimate is for the whole
    population and not for the sample."""
    lab = [r for r in rows if r["sim_next"] is not None]
    high = [r for r in lab if r["sim_next"] >= 0.5 - 1e-9]
    low = [r for r in lab if r["sim_next"] < 0.5 - 1e-9]
    rng = random.Random(seed)
    want_high = min(len(high), n // 2)
    want_low = min(len(low), n - want_high)
    want_high = min(len(high), n - want_low)
    pick = rng.sample(high, want_high) + rng.sample(low, want_low)
    rng.shuffle(pick)
    stratum = {row_key(r): ("high" if r["sim_next"] >= 0.5 - 1e-9 else "low") for r in pick}
    out = [{"id": row_key(r), "when": iso(r["ts"]), "next_turn_when": iso(r["ts_next"]),
            "family": r["family"], "model": r["model"], "tier": r["tier"],
            "task_class": r["task_class"], "hops": r["hops"], "label": "", "notes": ""}
           for r in pick]
    key = {"seed": seed, "requested": n, "sampled": len(pick),
           "population": {"high": len(high), "low": len(low)}, "stratum": stratum,
           "labels_allowed": list(VALID_LABELS)}
    return out, key


def read_labels(path: str) -> tuple:
    """(labels {id: label}, problems [str]). A bad label is a PROBLEM, never silently dropped."""
    labels, problems = {}, []
    with open(path, newline="") as f:
        for i, row in enumerate(csv.DictReader(f), start=2):
            rid = (row.get("id") or "").strip()
            lab = (row.get("label") or "").strip().lower()
            if not rid:
                problems.append(f"line {i}: no id")
            elif lab == "":
                problems.append(f"line {i}: {rid} has no label")
            elif lab not in VALID_LABELS:
                problems.append(f"line {i}: {rid} has label {lab!r}; use one of {VALID_LABELS}")
            elif rid in labels:
                problems.append(f"line {i}: {rid} appears twice")
            else:
                labels[rid] = lab
    return labels, problems


# --- the gate (item 2, step 2) -------------------------------------------------------------

def _agreement(sample: list, tau: float) -> dict:
    """Weighted agreement of the proxy with the owner at `tau`. sample: (sim, owner, weight)."""
    sw = sum(w for _s, _o, w in sample)
    sw2 = sum(w * w for _s, _o, w in sample)
    agree = sum(w for s, o, w in sample if (s >= tau - 1e-9) == (o == "reask"))
    neff = (sw * sw / sw2) if sw2 else 0.0
    pr = [(s, o, w) for s, o, w in sample if s >= tau - 1e-9]
    pm = [(s, o, w) for s, o, w in sample if s < tau - 1e-9]
    prec = (sum(w for s, o, w in pr if o == "reask") / sum(w for *_x, w in pr)) if pr else None
    spec = (sum(w for s, o, w in pm if o == "accepted") / sum(w for *_x, w in pm)) if pm else None
    a = (agree / sw) if sw else None
    return {"tau": tau, "agreement": a,
            "interval": wilson(a * neff, neff) if a is not None else None,
            "precision_of_proxy_reask": prec, "specificity_of_proxy_moved_on": spec,
            "effective_n": round(neff, 1)}


def _pick_tau(sample: list) -> Optional[float]:
    cand = [(_agreement(sample, t), t) for t in GRID]
    cand = [(g, t) for g, t in cand if g["agreement"] is not None]
    if not cand:
        return None
    return max(cand, key=lambda gt: (round(gt[0]["agreement"], 6), -abs(gt[1] - DISPLAY_TAU)))[1]


def gate(rows: list, labels: dict, key: Optional[dict] = None) -> dict:
    by_id = {row_key(r): r for r in rows}
    missing = sorted(i for i in labels if i not in by_id)
    pop = (key or {}).get("population") or {}
    strat = (key or {}).get("stratum") or {}
    used = [(i, by_id[i], labels[i]) for i in sorted(labels)
            if i in by_id and by_id[i]["sim_next"] is not None]
    nonunsure = [(i, r, l) for i, r, l in used if l != "unsure"]
    counts = Counter(l for _i, _r, l in nonunsure)
    n_in = Counter(strat.get(i) for i, _r, _l in nonunsure)
    sample = []                                   # (sim, owner label, weight), in sorted-id order
    for i, r, l in nonunsure:
        s = strat.get(i)
        w = (pop.get(s, 0) / n_in[s]) if (key and s in pop and n_in[s]) else 1.0
        sample.append((r["sim_next"], l, w))
    grid = [_agreement(sample, t) for t in GRID]
    scored = [g for g in grid if g["agreement"] is not None]
    best = max(scored, key=lambda g: (round(g["agreement"], 6), -abs(g["tau"] - DISPLAY_TAU)),
               default=None)

    # Cross-fit: choose tau on one half and score it on the other, so a threshold tuned on these
    # very labels cannot flatter itself. Halves alternate by sorted id: deterministic, no RNG.
    halves = [sample[0::2], sample[1::2]]
    held = []
    for a_i, b_i in ((0, 1), (1, 0)):
        if not halves[a_i] or not halves[b_i]:
            continue
        tau_a = _pick_tau(halves[a_i])
        if tau_a is None:
            continue
        ev = _agreement(halves[b_i], tau_a)
        held.append({"chose_tau": tau_a, "held_out_agreement": ev["agreement"],
                     "held_out_n": len(halves[b_i])})
    xfit = (sum(h["held_out_agreement"] for h in held) / len(held)
            if held and all(h["held_out_agreement"] is not None for h in held) else None)

    enough = (len(used) >= MIN_LABELS and counts["reask"] >= MIN_PER_CLASS
              and counts["accepted"] >= MIN_PER_CLASS)
    if not enough:
        verdict = "INSUFFICIENT_DATA"
    elif xfit is not None and xfit >= AGREE_BAR and best and best["agreement"] >= AGREE_BAR:
        verdict = "PASS"
    else:
        verdict = "FAIL"
    return {
        "labels_read": len(labels), "ids_not_in_database": missing,
        "labelled_rows_with_a_successor": len(used),
        "unsure": sum(1 for _i, _r, l in used if l == "unsure"),
        "owner_reask": counts["reask"], "owner_accepted": counts["accepted"],
        "weighted_by_stratum": bool(key and pop),
        "by_tau": grid, "best_in_sample": best, "cross_fitted": held,
        "cross_fitted_agreement": xfit,
        "gate_item_2_agreement_with_owner": {
            "bar": AGREE_BAR, "verdict": verdict,
            "needs": (f">= {MIN_LABELS} labelled turns and >= {MIN_PER_CLASS} non-unsure of EACH "
                      f"owner class; passes only if the CROSS-FITTED agreement and the in-sample "
                      f"best both reach the bar")},
        "caveat": ("The best tau is chosen on these same labels, so `best_in_sample` is optimistic; "
                   "the cross-fitted figure is the honest one. One owner, one sample: not a "
                   "population claim about users in general."),
    }


def phase_gate(rep: dict, g: Optional[dict]) -> dict:
    i1 = rep["gate_item_1_label_coverage"]["verdict"]
    i2 = g["gate_item_2_agreement_with_owner"]["verdict"] if g else "NOT_RUN_NO_LABELS_FILE"
    return {
        "item_1_label_coverage": i1,
        "item_2_agreement_with_owner": i2,
        "item_3_holdout_effect": "NOT_EVALUABLE_IN_PHASE_B (needs the randomized arm of phase C)",
        "item_4_offline_price_check": "NOT_EVALUABLE_IN_PHASE_B (needs the floor of phase D)",
        "phase_c_may_start": i1 == "PASS" and i2 == "PASS",
        "meaning": ("Items 1 and 2 are the ones phase B can decide, and they gate phase C (the "
                    "randomized downward holdout). Items 3 and 4 gate phase D. Anything other than "
                    "PASS on both keeps the loop record-only."),
    }


# --- command line --------------------------------------------------------------------------

def _write_csv(path: str, rows: list) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TEMPLATE_COLUMNS)
        w.writeheader()
        w.writerows(rows)


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description="Learning loop phase B (read-only).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("report", "template", "gate"):
        p = sub.add_parser(name)
        p.add_argument("--db", default=None)
        p.add_argument("--settle-hours", type=float, default=SETTLE_HOURS)
        if name == "template":
            p.add_argument("--n", type=int, default=MIN_LABELS)
            p.add_argument("--seed", type=int, default=1)
            p.add_argument("--out", required=True)
            p.add_argument("--key-out", required=True)
        if name == "gate":
            p.add_argument("--labels")
            p.add_argument("--key")
    a = ap.parse_args(argv)
    rows = load_rows(a.db or default_db())
    if a.cmd == "report":
        print(json.dumps(report(rows, settle_hours=a.settle_hours), indent=2))
        return 0
    if a.cmd == "template":
        out, key = make_template(rows, a.n, a.seed)
        if not out:
            print("no labelled turns yet: nothing to sample", file=sys.stderr)
            return 1
        _write_csv(a.out, out)
        with open(a.key_out, "w") as f:
            json.dump(key, f, indent=1)
        print(json.dumps({"wrote": a.out, "key": a.key_out, "sampled": len(out),
                          "tell_the_labeller": "do not open the key file"}))
        return 0
    rep = report(rows, settle_hours=a.settle_hours)
    g = None
    if a.labels:
        labels, problems = read_labels(a.labels)
        if problems:
            print(json.dumps({"error": "labels file has problems", "problems": problems},
                             indent=2))
            return 2
        key = json.load(open(a.key)) if a.key else None
        g = gate(rows, labels, key)
    print(json.dumps({"report_summary": rep["gate_item_1_label_coverage"],
                      "item_2_detail": g, "phase_gate": phase_gate(rep, g)}, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
