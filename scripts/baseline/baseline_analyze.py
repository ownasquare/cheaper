#!/usr/bin/env python3
"""Deterministic analysis of a Feature Evidence baseline run bundle (work package A5).

Reads a bundle directory (manifest.json, runs.jsonl, calls.jsonl, plan.json; the contract is
docs/attribution/baseline-bundle-schema.md), prices the provider-reported tokens with the repo pricing
catalog, runs the instrument checks FIRST and only then issues per-feature labels. No model, no network,
no clock: the same bundle, parameters and seed give the same bytes. Stdlib only.

  baseline_analyze.py BUNDLE_DIR [--out DIR] [--seed N] [--bootstrap N] [--permutations N]
                      [--reconcile-tol X] [--neutrality-min X] [--risk-classes FILE] [--expect-manifest-sha HEX]
                      [--strict-catalog] [--pricing PATH] [--manifests-register FILE] [--summary]

Exit 0: a report was issued. 3: instrument_invalid (no feature label is issued). 2: refused or bad input.
Spec: design-final section 13.2 items 8 to 17, section 8.8 (statistics), section 7 (evidence contract).
Docs: docs/attribution/2026-12-21-baseline-analysis.md.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import random
import sys
from datetime import datetime, timezone
from statistics import NormalDist

TOOL = "baseline_analyze"
TOOL_VERSION = 1
SCHEMA = 1
TOKEN_KEYS = ("in", "out", "cache_read", "cache_c5", "cache_c1")
CACHE_KEYS = ("cache_read", "cache_c5", "cache_c1")
GATED_CLASSES = ("lossy_rewrite", "output_shaping", "param_change", "routing")
KINDS = ("direct", "gateway_neutral", "aa", "feature_on", "shadow_check", "negative_control", "bundle", "known_harm")
Z95 = NormalDist().inv_cdf(0.975)
LAB_WORDING = "on lab tasks built to trigger it, not on your traffic"
BILLED_ONLY = {"ratio": None, "ci95": None, "flag": "billed_cost_only",
               "note": "the edit changes the cached prefix, so a token delta says nothing about billed cost: judged on billed cost only"}

# Pre-registered analysis parameters (PROPOSED values; every one is recorded in the report).
DEFAULT_PARAMS = {
    "n_boot": 10000,          # cluster-bootstrap resamples (design 13.2 item 13)
    "n_perm": 10000,          # sign-flip permutations
    "seed": None,             # None means the manifest seed
    "reconcile_tol": 0.02,    # relative tolerance, provider usage versus gateway rows (per token class, per arm)
    "neutrality_min": 0.99,   # routing neutrality per arm (design 13.2 item 5)
    "min_tasks": 8,           # fewer tasks than this: descriptive only, label inconclusive
    "fire_min_frac": 0.5,     # positive control: share of designed-task runs where the feature's own estimate is > 0
    "max_drop_frac": 0.10,    # more pairs dropped than this: the comparison cannot be confirmed
    "cal_low": 0.5,           # calibration ratio under this: the estimate is overstated
    "cal_high": 1.5,          # over this: understated
    "tost": 0.02,             # equivalence half-width for the no_detectable_effect hint (design 8.4)
    "small_effect": 0.05,     # confirmed saving under this is measured_small, else lab_effective
    "strict_catalog": False,  # a catalog digest that differs from the manifest's invalidates the instrument
    "concordance": 2.0,       # the permutation second opinion must reach Holm p <= concordance x alpha
    "cache_share_tol": 0.05,  # A1 and A2 must agree on the cache-read share of their input within this absolute difference
}


class BundleRejected(Exception):
    """The bundle cannot be analysed. reasons: [{code, detail}], content-free."""

    def __init__(self, reasons):
        super().__init__("; ".join(r["code"] for r in reasons))
        self.reasons = reasons


def canonical_json(obj, compact=True, ascii_only=False):
    seps = (",", ":") if compact else (", ", ": ")
    return json.dumps(obj, sort_keys=True, separators=seps, ensure_ascii=ascii_only)


def manifest_hashes(manifest):
    """sha256 hex of the canonical manifest under each accepted encoding (the producer's form comes first)."""
    out = {}
    for compact, ascii_only in ((True, False), (True, True), (False, False), (False, True)):
        text = canonical_json(manifest, compact, ascii_only).encode("utf-8")
        out.setdefault(hashlib.sha256(text).hexdigest(), "compact" if compact else "spaced")
    return out


def script_sha256():
    """sha256 of this analyzer's own bytes, recorded in every report so a result names the code that made it."""
    try:
        with open(os.path.abspath(__file__), "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:
        return None


def derive_rng(seed, label):
    h = hashlib.sha256(("%s|%s" % (seed, label)).encode("utf-8")).digest()
    return random.Random(int.from_bytes(h[:8], "big"))


def clean(obj):
    """JSON-safe copy: floats rounded to 10 significant digits, NaN and infinity become None."""
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return float("%.10g" % obj)
    if isinstance(obj, dict):
        return {str(k): clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [clean(v) for v in obj]
    return obj


def quantile(sorted_vals, q):
    """Linear-interpolation quantile (R type 7) of an ascending list."""
    n = len(sorted_vals)
    if n == 0:
        return None
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = min(lo + 1, n - 1)
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def wilson(x, n, z=Z95):
    """Wilson score interval for x successes in n trials; (0, 1) when there is no data."""
    if n <= 0:
        return (0.0, 1.0)
    z2 = z * z
    denom = n + z2
    center = (x + z2 / 2.0) / denom
    half = z * math.sqrt(x * (n - x) / n + z2 / 4.0) / denom
    return (max(0.0, center - half), min(1.0, center + half))


def newcombe_diff(x1, n1, x2, n2, z=Z95):
    """Newcombe (1998) method 10 hybrid-score interval for p1 - p2: (diff, lower, upper)."""
    p1, p2 = x1 / n1, x2 / n2
    l1, u1 = wilson(x1, n1, z)
    l2, u2 = wilson(x2, n2, z)
    d = p1 - p2
    lo = d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2)
    hi = d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)
    return d, max(-1.0, lo), min(1.0, hi)


def holm(pvals):
    """Holm step-down adjusted p-values, in the input order."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: (pvals[i], i))
    adj = [0.0] * m
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvals[i]))
        adj[i] = running
    return adj


def geo_ratio(costs_f, costs_a):
    """Ratio of geometric means of two equal-length paired cost lists (exp of the mean log difference)."""
    return math.exp(sum(math.log(f) - math.log(a) for f, a in zip(costs_f, costs_a)) / len(costs_f))


# --- the paired cluster statistics (design 13.2 item 13) ---------------------------------------------------------


def _sd(values):
    n = len(values)
    if n < 2:
        return None
    mean = sum(values) / n
    return math.sqrt(sum((v - mean) ** 2 for v in values) / (n - 1))


def paired_cluster_test(d_by_task, rng_boot, rng_perm, n_boot, n_perm, alpha=0.05, alpha_adj=None):
    """Paired log-ratio test with the TASK as the cluster.

    d_by_task: {task_id: [d, ...]} with d = log(cost_F) - log(cost_A1) for each block (task, repetition).
    theta is the mean block difference (the log of the ratio of geometric means). Its standard error is the
    cluster-robust one. The interval and the primary p-value come from a studentised (bootstrap-t) cluster
    bootstrap over tasks, which keeps the error rate near nominal with a dozen tasks where the plain percentile
    bootstrap runs hot. The second opinion is a sign-flip permutation test over blocks (valid because the arm
    order inside a block is randomised, so swapping the arms of a block is exchangeable under no effect).
    """
    alpha_adj = alpha if alpha_adj is None else alpha_adj
    tasks = sorted(d_by_task)
    g = len(tasks)
    sizes = [len(d_by_task[t]) for t in tasks]
    sums = [float(sum(d_by_task[t])) for t in tasks]
    flat = [float(x) for t in tasks for x in d_by_task[t]]
    n_blocks = len(flat)
    out = {"n_blocks": n_blocks, "n_tasks": g, "sd_d": _sd(flat), "theta": None, "se": None, "t_hat": None,
           "ci": None, "ci_adj": None, "ci90": None, "p_boot": None, "p_perm": None, "n_boot_valid": 0,
           "n_perm": 0, "degenerate": None}
    if n_blocks < 2 or g < 2:
        out["degenerate"] = "fewer_than_two_tasks" if g < 2 else "fewer_than_two_blocks"
        out["theta"] = sum(flat) / n_blocks if n_blocks else None
        return out
    theta = sum(sums) / n_blocks
    ss = sum((sums[i] - theta * sizes[i]) ** 2 for i in range(g))
    se = math.sqrt(g / (g - 1.0) * ss) / n_blocks
    out["theta"], out["se"] = theta, se
    tiny = 1e-12
    t_hat = 0.0 if abs(theta) < tiny else (math.copysign(math.inf, theta) if se < tiny else theta / se)
    out["t_hat"] = t_hat
    ts = []
    pop = range(g)
    for _ in range(n_boot):
        idx = rng_boot.choices(pop, k=g)
        tn = 0
        ts_sum = 0.0
        for i in idx:
            tn += sizes[i]
            ts_sum += sums[i]
        th = ts_sum / tn
        s2 = 0.0
        for i in idx:
            s2 += (sums[i] - th * sizes[i]) ** 2
        se_b = math.sqrt(g / (g - 1.0) * s2) / tn
        if se_b < tiny:
            continue
        ts.append((th - theta) / se_b)
    out["n_boot_valid"] = len(ts)
    if len(ts) >= 20 and se >= tiny:
        ts.sort()

        def ci_at(a):
            return (theta - quantile(ts, 1.0 - a / 2.0) * se, theta - quantile(ts, a / 2.0) * se)

        out["ci"], out["ci_adj"], out["ci90"] = ci_at(alpha), ci_at(alpha_adj), ci_at(0.10)
        extreme = sum(1 for t in ts if abs(t) >= abs(t_hat) - 1e-12) if not math.isinf(t_hat) else 0
        out["p_boot"] = (1.0 + extreme) / (len(ts) + 1.0)
    elif se < tiny:
        out["degenerate"] = "zero_cluster_variance"
        out["ci"] = out["ci_adj"] = out["ci90"] = (theta, theta)
        out["p_boot"] = 1.0 if abs(theta) < tiny else 1.0 / (n_boot + 1.0)
    if n_perm > 0:
        thresh = abs(sum(flat)) - 1e-12 * max(1.0, abs(sum(flat)))
        hits = 0
        getbits = rng_perm.getrandbits
        for _ in range(n_perm):
            bits = getbits(n_blocks)
            tot = 0.0
            j = 0
            for x in flat:
                tot += x if (bits >> j) & 1 else -x
                j += 1
            if abs(tot) >= thresh:
                hits += 1
        out["n_perm"] = n_perm
        out["p_perm"] = (hits + 1.0) / (n_perm + 1.0)
    return out


def cluster_boot_stat(vec_by_task, stat, rng, n_boot, alpha=0.05):
    """Percentile cluster bootstrap of stat(totals) where totals are per-task sums added over resampled tasks.

    vec_by_task: one tuple of per-task sums per task. stat returns a float, or None when undefined for that
    resample. Returns {point, ci, n_valid, n_undefined}; ci is None when under 80% of the resamples were defined.
    """
    g = len(vec_by_task)
    m = len(vec_by_task[0]) if g else 0
    point = stat([sum(v[k] for v in vec_by_task) for k in range(m)]) if g else None
    vals = []
    undefined = 0
    pop = range(g)
    for _ in range(n_boot):
        tot = [0.0] * m
        for i in rng.choices(pop, k=g):
            v = vec_by_task[i]
            for k in range(m):
                tot[k] += v[k]
        s = stat(tot)
        if s is None:
            undefined += 1
        else:
            vals.append(s)
    vals.sort()
    ci = None
    if len(vals) >= 20 and len(vals) >= 0.8 * n_boot:
        ci = (quantile(vals, alpha / 2.0), quantile(vals, 1.0 - alpha / 2.0))
    return {"point": point, "ci": ci, "n_valid": len(vals), "n_undefined": undefined}


def ratio_of_sums(totals):
    return None if totals[1] <= 0 else totals[0] / totals[1]


def cost_per_success_ratio(totals):
    """(sum cost F / successes F) over (sum cost A / successes A); totals = [cF, sF, cA, sA]."""
    if totals[1] <= 0 or totals[3] <= 0 or totals[2] <= 0:
        return None
    return (totals[0] / totals[1]) / (totals[2] / totals[3])


# --- loading and validating a bundle (design 13.2 items 4, 9 and 16) ------------------------------------------------


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def read_jsonl(path, name):
    if not os.path.isfile(path):
        raise BundleRejected([{"code": "bundle_file_missing", "detail": name}])
    rows = []
    with open(path, encoding="utf-8") as fh:
        for ln, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                raise BundleRejected([{"code": "bad_json", "detail": "%s line %d" % (name, ln)}])
            if not isinstance(row, dict):
                raise BundleRejected([{"code": "bad_json", "detail": "%s line %d is not an object" % (name, ln)}])
            rows.append(row)
    return rows


def load_bundle(path):
    mp = os.path.join(path, "manifest.json")
    if not os.path.isfile(mp):
        raise BundleRejected([{"code": "bundle_file_missing", "detail": "manifest.json"}])
    try:
        with open(mp, encoding="utf-8") as fh:
            manifest = json.load(fh)
    except ValueError:
        raise BundleRejected([{"code": "bad_json", "detail": "manifest.json"}])
    plan = None
    pp = os.path.join(path, "plan.json")
    if os.path.isfile(pp):
        try:
            with open(pp, encoding="utf-8") as fh:
                plan = json.load(fh)
        except ValueError:
            raise BundleRejected([{"code": "bad_json", "detail": "plan.json"}])
    return {"manifest": manifest, "runs": read_jsonl(os.path.join(path, "runs.jsonl"), "runs.jsonl"),
            "calls": read_jsonl(os.path.join(path, "calls.jsonl"), "calls.jsonl"), "plan": plan}


MANIFEST_FIELDS = ("schema", "features", "tasks", "arms", "repetitions", "seed", "model_id", "catalog_sha",
                   "quality_margin_pts", "thresholds")
RUN_FIELDS = ("run_id", "manifest_sha", "arm", "task_id", "rep", "started_at", "served_model_id", "n_calls",
              "success", "exit_status", "tokens")


def _tokens_problem(tok):
    if not isinstance(tok, dict):
        return "missing_cache_split"
    for k in TOKEN_KEYS:
        v = tok.get(k)
        if v is None:
            return "missing_cache_split" if k in CACHE_KEYS else "run_row_invalid"
        if not _num(v) or v < 0:
            return "run_row_invalid"
    return None


def validate_bundle(bundle, expect_sha=None):
    """All structural reasons the bundle cannot be analysed (empty when it can), and the manifest hash."""
    man, runs, calls = bundle["manifest"], bundle["runs"], bundle["calls"]
    reasons = []

    def add(code, detail):
        reasons.append({"code": code, "detail": detail})

    if not isinstance(man, dict) or man.get("schema") != SCHEMA:
        add("unknown_schema", "manifest schema %r, this analyzer reads %d" % (man.get("schema") if isinstance(man, dict) else None, SCHEMA))
        return reasons, None
    missing = [k for k in MANIFEST_FIELDS if k not in man]
    if missing:
        add("manifest_missing_field", ",".join(missing))
        return reasons, None
    th = man["thresholds"]
    if not (isinstance(th, dict) and _num(th.get("alpha")) and 0 < th["alpha"] < 0.5 and _num(th.get("power"))
            and 0 < th["power"] < 1 and _num(th.get("null_band")) and 0 < th["null_band"] < 1):
        add("manifest_bad_threshold", "thresholds needs alpha in (0,0.5), power in (0,1), null_band in (0,1)")
    if not (_num(man["quality_margin_pts"]) and man["quality_margin_pts"] > 0 and _int(man["repetitions"])
            and man["repetitions"] >= 1):
        add("manifest_bad_threshold", "quality_margin_pts and repetitions must be positive")
    hashes = manifest_hashes(man)
    if not runs:
        add("no_runs", "runs.jsonl has no rows")
    row_shas = sorted({str(r.get("manifest_sha")) for r in runs})
    if len(row_shas) > 1:
        top = max(row_shas, key=lambda s: sum(1 for r in runs if str(r.get("manifest_sha")) == s))
        add("rows_from_other_manifest", "%d distinct manifest_sha values; %d rows differ from the most common" % (
            len(row_shas), sum(1 for r in runs if str(r.get("manifest_sha")) != top)))
    if runs and not set(row_shas) & set(hashes):
        add("manifest_hash_mismatch", "the manifest hashes to %s, no run row carries it" % next(iter(hashes))[:16])
    if expect_sha and expect_sha not in hashes:
        add("expected_manifest_sha_mismatch", "the pre-registered hash is not the manifest's hash")
    arms, tasks, feats = man["arms"], man["tasks"], man["features"]
    arm_ids, kind_count = [], {}
    for a in arms if isinstance(arms, list) else []:
        if not isinstance(a, dict) or a.get("kind") not in KINDS or not a.get("arm"):
            add("arms_malformed", "an arm entry has no id or an unknown kind")
            continue
        arm_ids.append(a["arm"])
        kind_count[a["kind"]] = kind_count.get(a["kind"], 0) + 1
        if a["kind"] == "feature_on" and (len(a.get("features_on") or []) != 1):
            add("arms_malformed", "feature arm %s must switch exactly one feature on" % a["arm"])
    if len(set(arm_ids)) != len(arm_ids):
        add("arms_malformed", "duplicate arm ids")
    if kind_count.get("gateway_neutral", 0) != 1:
        add("no_baseline_arm", "exactly one gateway_neutral arm (A1) is required, found %d" % kind_count.get("gateway_neutral", 0))
    for k in ("direct", "aa", "known_harm", "negative_control", "bundle"):
        if kind_count.get(k, 0) > 1:
            add("arms_malformed", "more than one %s arm" % k)
    task_ids = [t.get("task_id") for t in tasks if isinstance(t, dict)] if isinstance(tasks, list) else []
    if len(set(task_ids)) != len(task_ids) or not task_ids:
        add("tasks_malformed", "task ids must be present and unique")
    feat_ids = {f.get("id") for f in feats if isinstance(f, dict)} if isinstance(feats, list) else set()
    for a in arms if isinstance(arms, list) else []:
        if isinstance(a, dict) and a.get("kind") == "feature_on" and len(a.get("features_on") or []) == 1 \
                and a["features_on"][0] not in feat_ids:
            add("unknown_feature", "arm %s names a feature that is not on the shortlist" % a.get("arm"))
    seen_run, seen_key, bad_rows, no_cache, no_gw = set(), set(), [], [], []
    tries = {}
    kind_of = {a["arm"]: a["kind"] for a in arms if isinstance(a, dict) and "arm" in a and "kind" in a}
    for r in runs:
        rid = r.get("run_id")
        if any(k not in r for k in RUN_FIELDS) or not _int(r.get("rep")) or not _int(r.get("n_calls")) \
                or not isinstance(r.get("success"), bool) or not _num(r.get("started_at")) \
                or r.get("arm") not in kind_of or r.get("task_id") not in set(task_ids) \
                or not _int(r.get("attempt", 1)) or r.get("attempt", 1) < 1:
            bad_rows.append(rid)
            continue
        prob = _tokens_problem(r["tokens"])
        if prob == "missing_cache_split":
            no_cache.append(rid)
        elif prob:
            bad_rows.append(rid)
        if kind_of[r["arm"]] != "direct":
            gprob = _tokens_problem(r.get("gateway_tokens"))
            if gprob == "missing_cache_split" and isinstance(r.get("gateway_tokens"), dict):
                no_cache.append(rid)
            elif gprob:
                no_gw.append(rid)
        key = (r["arm"], r["task_id"], r["rep"], r.get("attempt", 1))
        tries.setdefault(key[:3], []).append(r)
        if rid in seen_run or key in seen_key:
            add("duplicate_run", "run %s repeats a run id or an (arm, task, rep, attempt) key" % rid)
        seen_run.add(rid)
        seen_key.add(key)
    allowed, rerun_bad = set(man.get("infra_rerun_codes") or []), []
    for _, rows in sorted(tries.items()):
        if len(rows) < 2:
            continue
        rows = sorted(rows, key=lambda x: x.get("attempt", 1))
        final = rows[-1]
        if [x.get("attempt", 1) for x in rows] != list(range(1, len(rows) + 1)):
            rerun_bad.append(final["run_id"])
        rerun_bad.extend(x["run_id"] for x in rows[:-1] if x.get("infra_code") not in allowed or x.get("seed") != final.get("seed"))
    if rerun_bad:
        add("rerun_not_allowed", "%d attempts were superseded without a listed infrastructure code and the same seed, first %s" % (
            len(rerun_bad), rerun_bad[:3]))
    per_run_calls, orphans = {}, 0
    for c in calls:
        prob = _tokens_problem(c.get("tokens"))
        if prob == "missing_cache_split":
            no_cache.append("call:%s" % c.get("run_id"))
        elif prob or not _int(c.get("call_idx")):
            bad_rows.append("call:%s" % c.get("run_id"))
        if c.get("run_id") not in seen_run:
            orphans += 1
        per_run_calls[c.get("run_id")] = per_run_calls.get(c.get("run_id"), 0) + 1
    if bad_rows:
        add("run_row_invalid", "%d rows are malformed or name an unknown arm or task, first %s" % (len(bad_rows), bad_rows[:3]))
    if no_gw:
        add("gateway_tokens_missing", "%d gateway-arm rows have no gateway_tokens, first %s" % (len(no_gw), no_gw[:3]))
    if no_cache:
        add("missing_cache_split", "%d rows lack the provider cache split (cache_read, cache_c5, cache_c1), first %s" % (len(no_cache), no_cache[:3]))
    nocalls = [r["run_id"] for r in runs if r.get("n_calls", 0) > 0 and per_run_calls.get(r.get("run_id"), 0) == 0]
    if nocalls:
        add("calls_missing_for_run", "%d runs report calls but calls.jsonl has none for them, first %s" % (len(nocalls), nocalls[:3]))
    if orphans:
        add("calls_orphan", "%d call rows name a run id that runs.jsonl does not have" % orphans)
    return reasons, hashes


def load_pricing(path=None):
    """Import the repo pricing module by path (it needs no package context and reads model_prices.json beside it)."""
    path = path or os.environ.get("BASELINE_PRICING_PATH") or os.path.normpath(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "..", "cli", "assets", "gateway", "app", "pricing.py"))
    spec = importlib.util.spec_from_file_location("baseline_pricing_under_use", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def run_day(started_at):
    return datetime.fromtimestamp(float(started_at), tz=timezone.utc).strftime("%Y-%m-%d")


def price_tokens(px, model_id, tok, day):
    """Billed dollars for one token vector, through the repo catalog (pricing.cost_of_model) on the run's own day."""
    return px.cost_of_model(model_id, in_tok=tok["in"], out_tok=tok["out"], cache_read=tok["cache_read"],
                            cache_create_5m=tok["cache_c5"], cache_create_1h=tok["cache_c1"], at=day)


# --- pricing the runs and building the analysis dataset (design 13.2 items 9 and 10) -------------------------------

ROLE_OF_KIND = {"direct": "A0", "gateway_neutral": "A1", "aa": "A2", "known_harm": "H", "negative_control": "N",
                "bundle": "B"}


def build_dataset(bundle, px):
    """Price every run and call and index them by (arm, task, rep). Raises BundleRejected on an unpriceable run."""
    man = bundle["manifest"]
    arms = {a["arm"]: a for a in man["arms"]}
    role = {}
    feature_arm, shadow_arms = {}, {}
    for aid, a in sorted(arms.items()):
        if a["kind"] in ROLE_OF_KIND:
            role[ROLE_OF_KIND[a["kind"]]] = aid
        elif a["kind"] == "feature_on":
            feature_arm[a["features_on"][0]] = aid
        elif a["kind"] == "shadow_check":
            shadow_arms[aid] = list(a.get("features_shadow") or [])
    by_run_calls = {}
    for c in bundle["calls"]:
        by_run_calls.setdefault(c["run_id"], []).append(c)
    runs = {aid: {} for aid in arms}
    unpriceable, nonpositive, superseded = [], [], []
    for r in bundle["runs"]:
        model = r.get("served_model_id") or man["model_id"]
        day = run_day(r["started_at"])
        cost = price_tokens(px, model, r["tokens"], day)
        ok = r["exit_status"] == "ok"
        if cost is None:
            unpriceable.append(r["run_id"])
            continue
        if ok and cost <= 0:
            nonpositive.append(r["run_id"])
        first_cost = steady_cost = None
        crows = sorted(by_run_calls.get(r["run_id"], []), key=lambda c: c["call_idx"])
        if crows:
            cc = [price_tokens(px, model, c["tokens"], day) or 0.0 for c in crows]
            first_cost, steady_cost = cc[0], sum(cc[1:])
        slot, key = runs[r["arm"]], (r["task_id"], r["rep"])
        rec = {
            "run_id": r["run_id"], "arm": r["arm"], "attempt": r.get("attempt", 1), "infra_code": r.get("infra_code"),
            "started_at": r["started_at"], "task": r["task_id"], "rep": r["rep"], "ok": ok, "success": bool(r["success"]),
            "cost": cost, "tokens": r["tokens"], "gw": r.get("gateway_tokens"), "est": r.get("feature_est_tokens"),
            "neutral": r.get("routing_neutral_frac"), "served": model, "n_calls": r["n_calls"],
            "n_turns": r.get("n_turns"), "tool_errors": r.get("n_tool_errors"), "wall_ms": r.get("wall_ms"),
            "ttft": r.get("ttft_ms_median"), "stop": r.get("stop_reason"), "nonce": r.get("cold_nonce"),
            "exit": r["exit_status"], "first_cost": first_cost, "steady_cost": steady_cost}
        if key in slot and slot[key]["attempt"] > rec["attempt"]:
            superseded.append(rec)
        else:
            if key in slot:
                superseded.append(slot[key])
            slot[key] = rec
    if unpriceable:
        raise BundleRejected([{"code": "unpriceable_model", "detail": "%d runs name a model the catalog cannot price, first %s" % (
            len(unpriceable), unpriceable[:3])}])
    if nonpositive:
        raise BundleRejected([{"code": "nonpositive_cost", "detail": "%d completed runs priced at zero or less, first %s" % (
            len(nonpositive), nonpositive[:3])}])
    task_ids = sorted(t["task_id"] for t in man["tasks"])
    observed = {k for rows in runs.values() for k in rows}
    complete = {k for k in observed if all(k in rows and rows[k]["ok"] for rows in runs.values())}
    return {"man": man, "arms": arms, "role": role, "feature_arm": feature_arm, "shadow_arms": shadow_arms,
            "runs": runs, "superseded": superseded, "complete_blocks": complete, "observed_blocks": observed, "tasks": task_ids, "task_info": {t["task_id"]: t for t in man["tasks"]},
            "n_expected": len(task_ids) * man["repetitions"], "model": man["model_id"], "px": px}


def block_keys(ds, arm_x, arm_a):
    """The blocks (task, rep) that count: every arm of the manifest completed in them (an incomplete block is dropped whole)."""
    rx, ra = ds["runs"].get(arm_x, {}), ds["runs"].get(arm_a, {})
    return sorted(k for k in rx if k in ra and k in ds["complete_blocks"])


def log_diffs(ds, arm_x, arm_a, field="cost"):
    """Per-task lists of log(x) - log(a) over the complete blocks (task, rep)."""
    rx, ra = ds["runs"].get(arm_x, {}), ds["runs"].get(arm_a, {})
    keys = block_keys(ds, arm_x, arm_a)
    out = {}
    for key in keys:
        x, a = rx[key], ra[key]
        cx, ca = x[field], a[field]
        if cx is None or ca is None or cx <= 0 or ca <= 0:
            continue
        out.setdefault(key[0], []).append(math.log(cx) - math.log(ca))
    return out


def n_pairs(ds, arm_x, arm_a):
    return len(block_keys(ds, arm_x, arm_a))


def cost_test(ds, params, arm_x, arm_a, label, alpha, alpha_adj=None, n_perm=0, field="cost"):
    d = log_diffs(ds, arm_x, arm_a, field)
    seed = params["seed"]
    st = paired_cluster_test(d, derive_rng(seed, "boot:%s" % label), derive_rng(seed, "perm:%s" % label),
                             params["n_boot"], n_perm, alpha, alpha_adj)
    st["n_pairs"] = sum(len(v) for v in d.values())
    return st


def _exp(v):
    return None if v is None else math.exp(v)


def _exp_ci(ci):
    return None if ci is None else [math.exp(ci[0]), math.exp(ci[1])]


def ratio_view(st):
    """The cost ratio (x over a) and its intervals, from a paired_cluster_test result in log space."""
    return {"ratio": _exp(st["theta"]), "ci95": _exp_ci(st["ci"]), "ci_adj": _exp_ci(st["ci_adj"]),
            "ci90": _exp_ci(st["ci90"]), "p_boot": st["p_boot"], "p_perm": st["p_perm"], "n_pairs": st.get("n_pairs"),
            "n_tasks": st["n_tasks"], "sd_d": st["sd_d"], "degenerate": st["degenerate"]}


# --- instrument checks (design 13.2 items 5, 9 and 13) -------------------------------------------------------------


def _chk(cid, required, status, detail):
    return {"id": cid, "required": required, "status": status, "detail": detail}


def _band_check(ds, params, cid, arm_x, arm_a, band, alpha):
    if arm_x is None:
        return _chk(cid, True, "missing", {"reason": "the arm is not in the manifest"})
    st = cost_test(ds, params, arm_x, arm_a, cid, alpha)
    if st["theta"] is None:
        return _chk(cid, True, "fail", {"reason": "no completed pairs"})
    ratio = math.exp(st["theta"])
    ok = abs(ratio - 1.0) <= band
    return _chk(cid, True, "pass" if ok else "fail", {"ratio": ratio, "ci95": _exp_ci(st["ci"]), "null_band": band,
                                                         "n_pairs": st["n_pairs"]})


def _token_sums(rows, key):
    tot = {k: 0 for k in TOKEN_KEYS}
    for r in rows:
        t = r[key]
        for k in TOKEN_KEYS:
            tot[k] += t[k]
    return tot


def _worst_rel(a, b):
    worst = 0.0
    for k in TOKEN_KEYS:
        base = a[k]
        rel = (0.0 if b[k] == 0 else math.inf) if base == 0 else abs(b[k] - base) / base
        worst = max(worst, rel)
    return worst


def _cache_share(ds, arm):
    """Cache-read share of the input side over the complete blocks of one arm."""
    if arm is None:
        return None
    tot_in = tot_cr = 0
    for k, r in ds["runs"].get(arm, {}).items():
        if k in ds["complete_blocks"]:
            tot_in += _in_side(r["tokens"])
            tot_cr += r["tokens"]["cache_read"]
    return None if tot_in == 0 else tot_cr / tot_in


def _register_check(ds):
    """The manifest hash must be in the committed manifests register, entered before the first call."""
    cid = "manifest_registered_before_first_call"
    reg = ds.get("register")
    if reg is None:
        return _chk(cid, True, "missing", {"reason": "no manifests register was given (--manifests-register)"})
    entries = [e for e in ((reg.get("manifests") if isinstance(reg, dict) else None) or []) if isinstance(e, dict)]
    mine = [e for e in entries if e.get("manifest_sha") == ds["msha"]]
    starts = [r["started_at"] for rows in ds["runs"].values() for r in rows.values()] + [r["started_at"] for r in ds["superseded"]]
    first = min(starts) if starts else None
    ok = len(mine) == 1 and _num(mine[0].get("registered_at")) and first is not None and mine[0]["registered_at"] <= first
    return _chk(cid, True, "pass" if ok else "fail", {"listed": len(mine), "first_run_started_at": first,
                                                      "registered_at": mine[0].get("registered_at") if mine else None})


def instrument_checks(ds, params, bundle, hashes_info):
    man = ds["man"]
    th = man["thresholds"]
    band, alpha = th["null_band"], th["alpha"]
    role, runs = ds["role"], ds["runs"]
    a1 = role["A1"]
    checks = [
        _band_check(ds, params, "a0_vs_a1_within_noise", role.get("A0"), a1, band, alpha),
        _band_check(ds, params, "a2_vs_a1_inside_null_band", role.get("A2"), a1, band, alpha)]
    if role.get("N"):
        checks.append(_band_check(ds, params, "negative_control_inside_null_band", role["N"], a1, band, alpha))
    for aid in sorted(ds["shadow_arms"]):
        checks.append(_band_check(ds, params, "shadow_inert:%s" % aid, aid, a1, band, alpha))
    if role.get("H") is None:
        checks.append(_chk("known_harm_detected", True, "missing", {"reason": "the known-harm arm is not in the manifest"}))
    else:
        st = cost_test(ds, params, role["H"], a1, "known_harm_detected", alpha)
        ok = st["ci"] is not None and st["ci"][0] > 0.0
        checks.append(_chk("known_harm_detected", True, "pass" if ok else "fail", {
            "ratio": _exp(st["theta"]), "ci95": _exp_ci(st["ci"]), "expected_sign": "cost increase", "n_pairs": st["n_pairs"]}))
    worst_gw, worst_calls, gw_arms = {}, {}, {}
    calls_by_run = {}
    for c in bundle["calls"]:
        calls_by_run.setdefault(c["run_id"], []).append(c)
    for aid, rows in sorted(runs.items()):
        rr = list(rows.values())
        if not rr:
            continue
        if ds["arms"][aid]["kind"] != "direct":
            worst_gw[aid] = _worst_rel(_token_sums(rr, "tokens"), _token_sums(rr, "gw"))
        csum = {k: 0 for k in TOKEN_KEYS}
        for r in rr:
            for c in calls_by_run.get(r["run_id"], []):
                for k in TOKEN_KEYS:
                    csum[k] += c["tokens"][k]
        worst_calls[aid] = _worst_rel(_token_sums(rr, "tokens"), csum)
    tol = params["reconcile_tol"]
    checks.append(_chk("gateway_tokens_reconcile_with_provider", True,
                       "pass" if worst_gw and all(v <= tol for v in worst_gw.values()) else "fail",
                       {"tolerance": tol, "worst_relative_difference_by_arm": worst_gw}))
    checks.append(_chk("call_rows_reconcile_with_run_totals", True,
                       "pass" if worst_calls and all(v <= tol for v in worst_calls.values()) else "fail",
                       {"tolerance": tol, "worst_relative_difference_by_arm": worst_calls}))
    neut, bad = {}, []
    for aid, rows in sorted(runs.items()):
        rr = [r for r in rows.values()]
        if not rr:
            continue
        match = sum(1 for r in rr if ds["px"].same_model(r["served"], ds["model"])) / len(rr)
        weights = [(r["neutral"], r["n_calls"]) for r in rr if r["neutral"] is not None]
        if ds["arms"][aid]["kind"] != "direct" and len(weights) != len(rr):
            bad.append(aid)
        tw = sum(w for _, w in weights)
        frac = (sum(f * w for f, w in weights) / tw) if tw > 0 else (1.0 if weights else None)
        neut[aid] = {"routing_neutral_frac": frac, "served_model_matches": match}
    ok = not bad and neut and all(v["served_model_matches"] >= params["neutrality_min"] and (
        v["routing_neutral_frac"] is None or v["routing_neutral_frac"] >= params["neutrality_min"]) for v in neut.values())
    checks.append(_chk("routing_neutrality", True, "pass" if ok else "fail", {
        "minimum": params["neutrality_min"], "by_arm": neut, "gateway_arms_missing_the_fraction": bad}))
    nonces = [r["nonce"] for rows in runs.values() for r in rows.values() if r["nonce"] is not None]
    dup = len(nonces) - len(set(nonces))
    checks.append(_chk("cold_nonce_unique_per_run", False, "pass" if nonces and dup == 0 else "warn", {
        "runs_with_nonce": len(nonces), "duplicates": dup}))
    short = {aid: sum(1 for r in rows.values() if r["ok"]) / ds["n_expected"] for aid, rows in sorted(runs.items())}
    checks.append(_chk("run_completeness", False, "pass" if all(v >= 1 - params["max_drop_frac"] for v in short.values()) else "warn",
                       {"completed_share_of_planned_blocks_by_arm": short}))
    got = str(ds["px"].catalog_status().get("digest", "")).lower().replace("sha256:", "")
    want = str(man["catalog_sha"]).lower().replace("sha256:", "")
    pinned = len(want) >= 12 and (got.startswith(want) or want.startswith(got))
    checks.append(_chk("catalog_matches_manifest", bool(params["strict_catalog"]),
                       "pass" if pinned else ("fail" if params["strict_catalog"] else "warn"),
                       {"analysis_catalog_digest": got, "manifest_catalog_sha": want}))
    sa1, sa2 = _cache_share(ds, a1), _cache_share(ds, role.get("A2"))
    tol = th["cache_share_tol"] if _num(th.get("cache_share_tol")) else params["cache_share_tol"]
    if sa1 is None or sa2 is None:
        checks.append(_chk("a1_a2_same_cache_read_share", True, "missing", {"reason": "A1 or A2 has no completed blocks"}))
    else:
        ok = abs(sa1 - sa2) <= tol
        checks.append(_chk("a1_a2_same_cache_read_share", True, "pass" if ok else "fail", {"a1": sa1, "a2": sa2, "tolerance": tol}))
    checks.append(_register_check(ds))
    return checks


# --- per-feature evidence pieces (design 13.2 items 8, 10, 12, 13; section 7 rules 7, 8, 9, 11) ------------------------


def risk_class_of(man, fid, risk_map):
    for f in man["features"]:
        if isinstance(f, dict) and f.get("id") == fid and f.get("risk_class"):
            return f["risk_class"], "manifest"
    v = (risk_map or {}).get(fid)
    if isinstance(v, dict):
        v = v.get("risk_class")
    if v:
        return v, "risk_classes_file"
    return "unknown", "default_conservative"


def prefix_edit_of(man, fid, risk_map):
    """tools, system or none: whether the feature edits the cached prefix (then a token delta says nothing about billed cost)."""
    for f in man["features"]:
        if isinstance(f, dict) and f.get("id") == fid and f.get("prefix_edit"):
            return f["prefix_edit"]
    v = (risk_map or {}).get(fid)
    return (v.get("prefix_edit") if isinstance(v, dict) else None) or "none"


def paired_keys(ds, arm_x, arm_a):
    return block_keys(ds, arm_x, arm_a)


def quality_view(ds, arm_x, arm_a, margin_pts, required):
    """Success rates with Wilson intervals and the non-inferiority gate (Newcombe lower bound against the margin)."""
    keys = paired_keys(ds, arm_x, arm_a)
    n = len(keys)
    if n == 0:
        return {"required": required, "status": "no_pairs", "margin_pts": margin_pts, "n": 0}
    xf = sum(1 for k in keys if ds["runs"][arm_x][k]["success"])
    xa = sum(1 for k in keys if ds["runs"][arm_a][k]["success"])
    d, lo, hi = newcombe_diff(xf, n, xa, n)
    margin = margin_pts / 100.0
    status = "pass" if lo > -margin else "fail"
    evidence = "non_inferior" if lo > -margin else ("inferior" if hi < -margin else "not_shown")
    return {"required": required, "status": status if required else "not_required", "evidence": evidence,
            "margin_pts": margin_pts, "n": n, "success_feature": xf / n, "success_baseline": xa / n,
            "wilson_feature": list(wilson(xf, n)), "wilson_baseline": list(wilson(xa, n)),
            "diff": d, "diff_ci95": [lo, hi], "lower_bound": lo, "point_below_margin": d <= -margin}


def positive_control(ds, params, fid, arm):
    designed = [t for t in ds["tasks"] if fid in (ds["task_info"][t].get("expected_features") or [])]
    if not designed:
        return {"pass": False, "status": "no_designed_task", "designed_tasks": 0, "fire_fraction": None}
    rows = [r for (t, rep), r in sorted(ds["runs"][arm].items()) if t in designed and (t, rep) in ds["complete_blocks"]]
    fired = sum(1 for r in rows if sum(((r["est"] or {}).get(fid) or {}).get(k) or 0 for k in ("in_tok", "out_tok", "cache_read")) > 0)
    frac = fired / len(rows) if rows else None
    ok = frac is not None and frac >= params["fire_min_frac"]
    return {"pass": ok, "status": "fired" if ok else "did_not_fire", "designed_tasks": len(designed), "runs": len(rows),
            "fire_fraction": frac, "minimum": params["fire_min_frac"]}


def _in_side(t):
    return t["in"] + t["cache_read"] + t["cache_c5"] + t["cache_c1"]


def calibration_view(ds, params, arm_x, arm_a, fid, alpha):
    """Measured token delta (baseline minus feature arm) over the sum of the feature's own estimates."""
    per_task = {}
    for key in paired_keys(ds, arm_x, arm_a):
        x, a = ds["runs"][arm_x][key], ds["runs"][arm_a][key]
        e = (x["est"] or {}).get(fid) or {}
        di = _in_side(a["tokens"]) - _in_side(x["tokens"])
        do = a["tokens"]["out"] - x["tokens"]["out"]
        ei = (e.get("in_tok") or 0) + (e.get("cache_read") or 0)
        eo = e.get("out_tok") or 0
        v = per_task.setdefault(key[0], [0.0] * 6)
        for i, add in enumerate((di + do, ei + eo, di, ei, do, eo)):
            v[i] += add
    vec = [tuple(per_task[t]) for t in sorted(per_task)]
    if not vec:
        return {"ratio": None, "flag": "no_pairs"}
    sums = [sum(v[i] for v in vec) for i in range(6)]
    if sums[1] <= 0:
        return {"ratio": None, "flag": "no_estimates", "measured_delta_tokens": sums[0], "estimated_tokens": sums[1]}
    boot = cluster_boot_stat(vec, ratio_of_sums, derive_rng(params["seed"], "cal:%s" % fid), params["n_boot"], alpha)
    ratio = sums[0] / sums[1]
    flag = "overstated" if ratio < params["cal_low"] else ("understated" if ratio > params["cal_high"] else "ok")
    ci = boot["ci"]
    return {"ratio": ratio, "ci95": None if ci is None else list(ci), "flag": flag,
            "flag_confident": bool(ci) and (ci[1] < params["cal_low"] or ci[0] > params["cal_high"]),
            "measured_delta_tokens": sums[0], "estimated_tokens": sums[1],
            "input_side_ratio": (sums[2] / sums[3]) if sums[3] > 0 else None,
            "output_side_ratio": (sums[4] / sums[5]) if sums[5] > 0 else None}


def cost_per_success_view(ds, params, arm_x, arm_a, label, alpha):
    per_task = {}
    for key in paired_keys(ds, arm_x, arm_a):
        x, a = ds["runs"][arm_x][key], ds["runs"][arm_a][key]
        v = per_task.setdefault(key[0], [0.0] * 4)
        v[0] += x["cost"]
        v[1] += 1 if x["success"] else 0
        v[2] += a["cost"]
        v[3] += 1 if a["success"] else 0
    vec = [tuple(per_task[t]) for t in sorted(per_task)]
    if not vec:
        return {"ratio": None, "ci95": None}
    sums = [sum(v[i] for v in vec) for i in range(4)]
    boot = cluster_boot_stat(vec, cost_per_success_ratio, derive_rng(params["seed"], "cps:%s" % label), params["n_boot"], alpha)
    return {"ratio": boot["point"], "ci95": None if boot["ci"] is None else list(boot["ci"]),
            "feature_usd_per_success": (sums[0] / sums[1]) if sums[1] > 0 else None,
            "baseline_usd_per_success": (sums[2] / sums[3]) if sums[3] > 0 else None,
            "successes_feature": sums[1], "successes_baseline": sums[3]}


def planning_view(st, k_features, alpha, power):
    """Sizing from the measured spread (design 13.2 item 11): pairs needed to detect a 10% and a 5% effect."""
    sd = st["sd_d"]
    if sd is None:
        return {"sd_d": None}
    nd = NormalDist()
    zsum = nd.inv_cdf(1.0 - alpha / (2.0 * max(1, k_features))) + nd.inv_cdf(power)
    out = {"sd_d": sd, "holm_features": k_features, "z_sum": zsum}
    for delta, name in ((0.10, "pairs_for_10_pct"), (0.05, "pairs_for_5_pct")):
        out[name] = int(math.ceil(zsum * zsum * sd * sd / (delta * delta)))
    if st["se"]:
        mde_log = zsum * st["se"]
        out["minimum_detectable_saving"] = 1.0 - math.exp(-mde_log)
    return out


def effect_bounds(view):
    """What the data rule out, in words a null result is allowed to use (section 7 rule 8)."""
    ci = view["ci95"]
    if ci is None:
        return {"max_saving_95": None, "max_cost_increase_95": None}
    return {"max_saving_95": max(0.0, 1.0 - ci[0]), "max_cost_increase_95": max(0.0, ci[1] - 1.0)}


# --- labels and the per-feature family (design 13.2 items 12, 13; section 8.4) -------------------------------------


def cost_effect_flagged(cost, alpha, params):
    """The cost test's call as (bootstrap-t, permutation second opinion): Holm p within alpha, and within concordance x alpha."""
    return (cost["p_holm_boot"] <= alpha, cost["p_holm_perm"] <= alpha * params["concordance"])


def decide_label(rec, params, alpha):
    """confirmed / inconclusive / contradicted / lab_net_negative / fails_positive_control (after Holm)."""
    cost, q, cps, pc = rec["cost"], rec["quality"], rec["cost_per_success"], rec["positive_control"]
    if not pc["pass"]:
        return "fails_positive_control", [pc["status"]]
    reasons = []
    if cost["n_tasks"] < params["min_tasks"]:
        reasons.append("fewer_than_%d_tasks" % params["min_tasks"])
    if cost["p_boot"] is None or cost["p_perm"] is None or cost["ratio"] is None:
        reasons.append("no_test_statistic")
    if rec["drop_fraction"] > params["max_drop_frac"]:
        reasons.append("pairs_dropped_over_%d_pct" % round(params["max_drop_frac"] * 100))
    if reasons:
        return "inconclusive", reasons
    sig_boot, sig_perm = cost_effect_flagged(cost, alpha, params)
    saves = cost["ratio"] < 1.0
    gate_fail = bool(q.get("required")) and q.get("status") == "fail"
    if sig_boot and sig_perm and saves and gate_fail:
        return "lab_net_negative", ["cost_saved_but_quality_gate_failed"]
    if sig_boot and sig_perm and not saves:
        return "contradicted", ["cost_increased"]
    if sig_boot and sig_perm:
        if cps.get("ratio") is not None and cps["ratio"] < 1.0:
            return "confirmed", []
        return "inconclusive", ["cost_per_success_not_reduced"]
    why = ["permutation_second_opinion_disagrees"] if sig_boot and not sig_perm else ["no_cost_effect_shown"]
    if gate_fail:
        why.append("quality_gate_not_met")
    return "inconclusive", why


def overlay_hint(label, rec, params):
    """The design 8.4 lab vocabulary a reader can map straight onto a verdict; lab_stale and no_lab are reader-side."""
    cost = rec["cost"]
    if label in ("lab_net_negative", "contradicted"):
        return "lab_net_negative"
    if label == "confirmed":
        return "lab_effective" if (1.0 - cost["ratio"]) >= params["small_effect"] else "measured_small"
    if label == "inconclusive":
        c90, t = cost.get("ci90"), params["tost"]
        if c90 and c90[0] >= 1.0 - t and c90[1] <= 1.0 + t:
            return "no_detectable_effect"
        return "inconclusive"
    return label


def null_statement(rec, params):
    """A null result says what is ruled out and what could not have been seen, never 'no effect'."""
    b, plan = rec["bounds"], rec["planning"]
    if b["max_saving_95"] is None:
        return "no interval could be formed from these pairs"
    mde = plan.get("minimum_detectable_saving")
    return "no cost saving larger than %.1f%% and no cost increase larger than %.1f%% (95%% interval); minimum detectable saving %s" % (
        100 * b["max_saving_95"], 100 * b["max_cost_increase_95"], "unknown" if mde is None else "%.1f%%" % (100 * mde))


def lab_scope(ds, params, arm, members):
    """Where the evidence comes from: lab tasks built to trigger the feature, and how many of them it did not fire on."""
    per_task = {}
    for (t, rep), r in sorted(ds["runs"][arm].items()):
        if (t, rep) not in ds["complete_blocks"]:
            continue
        fired = sum(((r["est"] or {}).get(m) or {}).get(k) or 0 for m in members for k in ("in_tok", "out_tok", "cache_read")) > 0
        v = per_task.setdefault(t, [0, 0])
        v[0] += 1
        v[1] += 1 if fired else 0
    not_fired = sum(1 for v in per_task.values() if v[1] / v[0] < params["fire_min_frac"])
    n = len(per_task)
    return {"wording": LAB_WORDING, "lab_tasks": n, "tasks_not_fired": not_fired, "not_fired_share": (not_fired / n) if n else None}


def _stage_one(ds, params, name, arm, fid_for_est, family, pc, risk, members, prefix="none"):
    man = ds["man"]
    billed_only = prefix in ("tools", "system")
    alpha, power = man["thresholds"]["alpha"], man["thresholds"]["power"]
    a1 = ds["role"]["A1"]
    st = cost_test(ds, params, arm, a1, "feat:%s" % name, alpha, alpha / family, params["n_perm"])
    required = risk in GATED_CLASSES or risk == "unknown"
    cost = ratio_view(st)
    n_exp = ds["n_expected"]
    rec = {"id": name, "arm": arm, "risk_class": risk, "members": members, "cost": cost,
           "n_pairs": st["n_pairs"], "n_expected_pairs": n_exp, "drop_fraction": max(0.0, 1.0 - n_pairs(ds, arm, a1) / n_exp),
           "positive_control": pc, "quality": quality_view(ds, arm, a1, man["quality_margin_pts"], required),
           "cost_per_success": cost_per_success_view(ds, params, arm, a1, name, alpha),
           "calibration": dict(BILLED_ONLY) if billed_only else (
               calibration_view(ds, params, arm, a1, fid_for_est, alpha) if fid_for_est else None),
           "planning": planning_view(st, family, alpha, power), "bounds": effect_bounds(cost),
           "cold_start_vs_steady_state": {}, "prefix_edit": prefix,
           "judged_on": "billed_cost_only" if billed_only else "billed_cost_and_calibrated_estimates",
           "lab_scope": lab_scope(ds, params, arm, members)}
    for phase, field in (("cold_start", "first_cost"), ("steady_state", "steady_cost")):
        ps = cost_test(ds, params, arm, a1, "%s:%s" % (phase, name), alpha, field=field)
        v = ratio_view(ps)
        rec["cold_start_vs_steady_state"][phase] = {"ratio": v["ratio"], "ci95": v["ci95"], "n_pairs": v["n_pairs"],
                                                    "descriptive_only": True}
    return rec


def analyze_features(ds, params, instrument_ok, risk_map=None):
    """One record per feature arm (Holm across them) and one for the bundle arm (its own family of one)."""
    man = ds["man"]
    alpha = man["thresholds"]["alpha"]
    fids = sorted(ds["feature_arm"])
    recs = []
    for fid in fids:
        risk, src = risk_class_of(man, fid, risk_map)
        rec = _stage_one(ds, params, fid, ds["feature_arm"][fid], fid, max(1, len(fids)),
                         positive_control(ds, params, fid, ds["feature_arm"][fid]), risk, [fid], prefix_edit_of(man, fid, risk_map))
        rec["risk_class_source"] = src
        recs.append(rec)
    for key in ("p_boot", "p_perm"):
        adj = holm([1.0 if r["cost"][key] is None else r["cost"][key] for r in recs])
        for r, a in zip(recs, adj):
            r["cost"]["p_holm_" + key[2:]] = a
    bundle = None
    if ds["role"].get("B"):
        arm = ds["role"]["B"]
        members = sorted(ds["arms"][arm].get("features_on") or [])
        risks = [risk_class_of(man, m, risk_map)[0] for m in members]
        worst = next((r for r in risks if r in GATED_CLASSES or r == "unknown"), risks[0] if risks else "unknown")
        bundle = _stage_one(ds, params, "bundle", arm, None, 1,
                            {"pass": True, "status": "not_applicable", "designed_tasks": None, "fire_fraction": None},
                            worst, members, next((p for p in (prefix_edit_of(man, m, risk_map) for m in members) if p != "none"), "none"))
        bundle["cost"]["p_holm_boot"], bundle["cost"]["p_holm_perm"] = bundle["cost"]["p_boot"] or 1.0, bundle["cost"]["p_perm"] or 1.0
    for r in recs + ([bundle] if bundle else []):
        if instrument_ok:
            r["label"], r["label_reasons"] = decide_label(r, params, alpha)
        else:
            r["label"], r["label_reasons"] = "not_issued", ["instrument_invalid"]
        r["overlay_hint"] = overlay_hint(r["label"], r, params)
        r["second_opinion"] = {"p_holm_perm": r["cost"]["p_holm_perm"], "agrees_at_alpha": r["cost"]["p_holm_perm"] <= alpha,
                               "concordant": r["cost"]["p_holm_perm"] <= alpha * params["concordance"]}
        r["diagnostic_only"] = not instrument_ok
        r["null_statement"] = null_statement(r, params) if r["label"] == "inconclusive" else None
    return recs, bundle


def arm_summary(ds, aid):
    rows = sorted(ds["runs"][aid].values(), key=lambda r: (r["task"], r["rep"]))
    ok = [r for r in rows if r["ok"]]
    n = len(ok)
    succ = sum(1 for r in ok if r["success"])
    total = sum(r["cost"] for r in ok)
    walls = sorted(r["wall_ms"] for r in ok if _num(r["wall_ms"]))
    stops = {}
    for r in ok:
        stops[str(r["stop"])] = stops.get(str(r["stop"]), 0) + 1
    sup = [x for x in ds["superseded"] if x["arm"] == aid]
    kind = ds["arms"][aid]["kind"]
    source = ("single usage source: the %s (no gateway rows exist for the direct arm, so its totals cannot be reconciled and are only "
              "compared with A1)" % (ds["man"].get("harness") or "harness transcript or driver log")) if kind == "direct" else (
        "two usage sources: the provider usage in the harness transcript or driver log, reconciled with the gateway rows")
    return {"kind": kind, "runs": len(rows), "started": len(rows) + len(sup), "superseded": len(sup),
            "aborted": sum(1 for r in rows if r["exit"] == "aborted_cap"), "errored": sum(1 for r in rows if r["exit"] == "error"),
            "in_complete_blocks": sum(1 for k in ds["runs"][aid] if k in ds["complete_blocks"]),
            "usage_sources": 1 if kind == "direct" else 2, "usage_source_note": source,
            "billed_usd_started": sum(r["cost"] for r in rows) + sum(x["cost"] for x in sup),
            "completed": n, "excluded": len(rows) - n,
            "successes": succ, "success_rate": succ / n if n else None, "wilson": list(wilson(succ, n)) if n else None,
            "tokens": _token_sums(ok, "tokens") if n else {k: 0 for k in TOKEN_KEYS}, "billed_usd": total,
            "usd_per_run": total / n if n else None, "usd_per_success": total / succ if succ else None,
            "wall_ms_median": quantile(walls, 0.5), "tool_errors": sum(r["tool_errors"] or 0 for r in ok),
            "stop_reasons": stops}


# --- the report, the lab overlay file and the command line (design 13.2 items 16 and 17; section 8.4) ----------------


def itt_view(ds):
    """Intention to treat: every started run is accounted for; an incomplete block is dropped whole, from every comparison."""
    arms = sorted(ds["runs"])
    dropped = [{"task": t, "rep": rep, "incomplete_arms": [a for a in arms if (t, rep) not in ds["runs"][a] or not ds["runs"][a][(t, rep)]["ok"]]}
               for (t, rep) in sorted(ds["observed_blocks"] - ds["complete_blocks"])]
    aborted = [r["run_id"] for a in arms for r in sorted(ds["runs"][a].values(), key=lambda x: (x["task"], x["rep"]))
               if r["exit"] == "aborted_cap"]
    sup = sorted(ds["superseded"], key=lambda x: x["run_id"])
    return {"rule": ("every started run is counted in the spend and listed; a block with any arm missing or not completed is dropped whole "
                     "from every comparison; a re-run is allowed only for a listed infrastructure code with the same seed"),
            "planned_blocks": ds["n_expected"], "observed_blocks": len(ds["observed_blocks"]), "complete_blocks": len(ds["complete_blocks"]),
            "dropped_blocks": len(dropped), "never_started_blocks": max(0, ds["n_expected"] - len(ds["observed_blocks"])),
            "dropped": dropped[:200], "aborted_runs": aborted[:200], "superseded": len(sup),
            "superseded_attempts": [{"run_id": x["run_id"], "arm": x["arm"], "task": x["task"], "rep": x["rep"],
                                     "attempt": x["attempt"], "infra_code": x["infra_code"]} for x in sup][:200]}


def manifests_view(ds, analyzed_spend):
    """Every manifest started and its spend: the register's entries, with this bundle's own spend computed from its rows."""
    reg = ds.get("register")
    raw = [e for e in ((reg.get("manifests") if isinstance(reg, dict) else None) or []) if isinstance(e, dict)]
    out, total, unknown = [], analyzed_spend, 0
    for e in sorted(raw, key=lambda e: (e["registered_at"] if _num(e.get("registered_at")) else 0, str(e.get("manifest_sha")))):
        mine = e.get("manifest_sha") == ds["msha"]
        started = e.get("status") not in (None, "registered")
        rec = e.get("spend_usd") if _num(e.get("spend_usd")) else None
        out.append({"manifest_sha": e.get("manifest_sha"), "label": e.get("label"), "status": e.get("status"),
                    "registered_at": e.get("registered_at"), "started": started or mine, "analyzed": mine,
                    "spend_usd_recorded": rec, "spend_usd_analyzed": analyzed_spend if mine else None})
        if started and not mine:
            if rec is None:
                unknown += 1
            else:
                total += rec
    return {"given": reg is not None, "entries": out, "total_started_spend_usd": total, "started_without_recorded_spend": unknown}


def analyze_loaded(bundle, params=None, px=None, risk_map=None, expect_sha=None, pricing_path=None, register=None):
    """Validate, price, run the instrument checks, then the per-feature family. Raises BundleRejected."""
    reasons, hashes = validate_bundle(bundle, expect_sha)
    if reasons:
        raise BundleRejected(reasons)
    man = bundle["manifest"]
    p = dict(DEFAULT_PARAMS)
    p.update(params or {})
    if p["seed"] is None:
        p["seed"] = man["seed"]
    px = px or load_pricing(pricing_path)
    ds = build_dataset(bundle, px)
    row_shas = {r["manifest_sha"] for r in bundle["runs"]}
    msha = sorted(h for h in hashes if h in row_shas)[0]
    ds["register"], ds["msha"] = register, msha
    checks = instrument_checks(ds, p, bundle, hashes)
    failed = [c["id"] for c in checks if c["required"] and c["status"] != "pass"]
    valid = not failed
    feats, bundle_rec = analyze_features(ds, p, valid, risk_map)
    cat = px.catalog_status()
    all_runs = [r for rows in ds["runs"].values() for r in rows.values()] + list(ds["superseded"])
    cap = man.get("cap_usd")
    report = {
        "schema": SCHEMA, "tool": {"name": TOOL, "version": TOOL_VERSION, "python": sys.version.split()[0], "script_sha256": script_sha256()},
        "status": "valid" if valid else "instrument_invalid", "seed": p["seed"], "parameters": p,
        "bundle": {"manifest_sha": msha, "lab_run_id": "lab-" + msha[:12], "manifest_hash_encoding": hashes[msha],
                   "model_id": man["model_id"], "harness": man.get("harness"), "harness_version": man.get("harness_version"),
                   "gateway_code_sha": man.get("gateway_code_sha"), "analysis_sha_in_manifest": man.get("analysis_sha"),
                   "catalog_sha_in_manifest": man["catalog_sha"], "tasks": len(ds["tasks"]), "repetitions": man["repetitions"],
                   "runs": len(all_runs), "calls": len(bundle["calls"]), "plan_present": bundle["plan"] is not None,
                   "margin_pts": man["quality_margin_pts"], "thresholds": man["thresholds"]},
        "catalog": {"digest": cat.get("digest"), "as_of": cat.get("as_of"), "source": cat.get("source"),
                    "models": cat.get("model_count")},
        "instrument": {"valid": valid, "failed_required": failed, "checks": checks},
        "totals": {"billed_usd": sum(r["cost"] for r in all_runs), "cap_usd": cap if _num(cap) else None,
                   "over_cap": bool(_num(cap) and sum(r["cost"] for r in all_runs) > cap)},
        "itt": itt_view(ds), "manifests": manifests_view(ds, sum(r["cost"] for r in all_runs)),
        "arms": {aid: arm_summary(ds, aid) for aid in sorted(ds["runs"])}, "features": feats, "bundle_arm": bundle_rec,
        "note": "A null result is a bound, not a proof of no effect; each inconclusive record carries what it rules out and its minimum detectable effect."
                if valid else "instrument_invalid: no feature label is issued, the numbers below are diagnostics and not evidence.",
    }
    return report


def lab_record(report, r):
    """One feature_evidence_lab.json record (the shape the gateway verdict overlay reads, design 8.4)."""
    c, q, cal = r["cost"], r["quality"], r["calibration"] or {}
    ratio, ci = c["ratio"], c["ci95"]
    return {"feature_id": r["id"], "label": r["label"], "overlay_hint": r["overlay_hint"], "grade": "lab",
            "cost_ratio": ratio, "cost_ratio_ci95": ci, "saving_rel": None if ratio is None else 1.0 - ratio,
            "saving_ci95": None if ci is None else [1.0 - ci[1], 1.0 - ci[0]],
            "p_holm_boot": c.get("p_holm_boot"), "p_holm_perm": c.get("p_holm_perm"), "n_pairs": r["n_pairs"],
            "n_tasks": c["n_tasks"], "calibration_ratio": cal.get("ratio"), "calibration_ci95": cal.get("ci95"),
            "calibration_flag": cal.get("flag"), "quality_required": q.get("required"), "quality_gate": q.get("status"),
            "quality_evidence": q.get("evidence"), "quality_lower_bound": q.get("lower_bound"), "quality_diff": q.get("diff"),
            "quality_margin_pts": q.get("margin_pts"), "positive_control": r["positive_control"]["status"],
            "null_statement": r["null_statement"], "judged_on": r["judged_on"], "lab_wording": r["lab_scope"]["wording"],
            "lab_tasks": r["lab_scope"]["lab_tasks"], "lab_tasks_not_fired": r["lab_scope"]["tasks_not_fired"],
            "not_fired_task_share": r["lab_scope"]["not_fired_share"], "lab_run_id": report["bundle"]["lab_run_id"],
            "manifest_sha": report["bundle"]["manifest_sha"], "gateway_code_sha": report["bundle"]["gateway_code_sha"],
            "catalog_digest": report["catalog"]["digest"], "module_digest": None}


def lab_file(report):
    recs = {}
    if report["status"] == "valid":
        for r in report["features"] + ([report["bundle_arm"]] if report["bundle_arm"] else []):
            recs[r["id"]] = lab_record(report, r)
    return {"schema": SCHEMA, "kind": "feature_evidence_lab", "status": report["status"], "records": recs,
            "manifest_sha": report["bundle"]["manifest_sha"], "module_digest": None}


def to_json(obj):
    return json.dumps(clean(obj), sort_keys=True, indent=2, allow_nan=False) + "\n"


def refusal_report(reasons):
    return {"schema": SCHEMA, "tool": {"name": TOOL, "version": TOOL_VERSION}, "status": "refused", "reasons": reasons,
            "note": "No cost claim was made: the bundle was refused before any pricing or statistics."}


def summary_text(report):
    if report["status"] == "refused":
        return "REFUSED: " + "; ".join("%s (%s)" % (r["code"], r["detail"]) for r in report["reasons"])
    lines = ["status: %s" % report["status"], "seed: %s" % report["seed"]]
    for c in report["instrument"]["checks"]:
        lines.append("  check %-40s %-7s %s" % (c["id"], c["status"], "required" if c["required"] else "advisory"))
    for r in report["features"] + ([report["bundle_arm"]] if report["bundle_arm"] else []):
        c = r["cost"]
        lines.append("  %-28s %-24s ratio %s ci95 %s" % (r["id"], r["label"], None if c["ratio"] is None else round(c["ratio"], 4),
                                                         None if c["ci95"] is None else [round(v, 4) for v in c["ci95"]]))
    return "\n".join(lines)


def default_register_path():
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "docs", "attribution",
                     "baseline-manifests.json")
    return p if os.path.isfile(p) else None


def main(argv=None):
    ap = argparse.ArgumentParser(prog=TOOL, description="Deterministic analysis of a baseline run bundle.")
    ap.add_argument("bundle", help="bundle directory (manifest.json, runs.jsonl, calls.jsonl, plan.json)")
    ap.add_argument("--out", help="directory for report.json and feature_evidence_lab.json (default: report on stdout)")
    ap.add_argument("--seed", type=int, help="analysis seed (default: the manifest seed)")
    ap.add_argument("--bootstrap", type=int, default=DEFAULT_PARAMS["n_boot"], help="cluster bootstrap resamples")
    ap.add_argument("--permutations", type=int, default=DEFAULT_PARAMS["n_perm"], help="sign-flip permutations")
    ap.add_argument("--reconcile-tol", type=float, default=DEFAULT_PARAMS["reconcile_tol"])
    ap.add_argument("--neutrality-min", type=float, default=DEFAULT_PARAMS["neutrality_min"])
    ap.add_argument("--risk-classes", help="JSON file {feature_id: risk class}; the manifest's own risk_class wins")
    ap.add_argument("--expect-manifest-sha", help="the pre-registered manifest hash; a different manifest is refused")
    ap.add_argument("--strict-catalog", action="store_true", help="a catalog digest unlike the manifest's invalidates the instrument")
    ap.add_argument("--pricing", help="path to pricing.py (default: the repo's gateway pricing module)")
    ap.add_argument("--manifests-register", help="the committed manifests register (default: docs/attribution/baseline-manifests.json when it exists)")
    ap.add_argument("--summary", action="store_true", help="print a short text summary instead of the JSON report")
    args = ap.parse_args(argv)
    params = {"seed": args.seed, "n_boot": args.bootstrap, "n_perm": args.permutations, "reconcile_tol": args.reconcile_tol,
              "neutrality_min": args.neutrality_min, "strict_catalog": args.strict_catalog}
    risk_map = None
    try:
        if args.risk_classes:
            with open(args.risk_classes, encoding="utf-8") as fh:
                risk_map = json.load(fh)
        register = None
        reg_path = args.manifests_register or default_register_path()
        if reg_path:
            with open(reg_path, encoding="utf-8") as fh:
                register = json.load(fh)
        report = analyze_loaded(load_bundle(args.bundle), params, None, risk_map, args.expect_manifest_sha, args.pricing, register)
    except BundleRejected as exc:
        report = refusal_report(exc.reasons)
    except (OSError, ValueError) as exc:
        report = refusal_report([{"code": "bad_input", "detail": type(exc).__name__}])
    lab = lab_file(report) if report["status"] != "refused" else {"schema": SCHEMA, "kind": "feature_evidence_lab",
                                                                 "status": "refused", "records": {}, "module_digest": None}
    if args.out:
        os.makedirs(args.out, exist_ok=True)
        for name, obj in (("report.json", report), ("feature_evidence_lab.json", lab)):
            with open(os.path.join(args.out, name), "w", encoding="utf-8") as fh:
                fh.write(to_json(obj))
    sys.stdout.write((summary_text(report) + "\n") if (args.summary or args.out) else to_json(report))
    return {"valid": 0, "instrument_invalid": 3}.get(report["status"], 2)


if __name__ == "__main__":
    sys.exit(main())
