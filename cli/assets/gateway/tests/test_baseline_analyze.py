"""Known-answer, instrument and simulation tests for scripts/baseline/baseline_analyze.py (work package A5).

The analyzer decides whether a real-Claude baseline run shows that a feature saves money, so it is tested BEFORE any
spend, on seeded synthetic bundles built here (no dependence on the runner that will produce the real ones):
known answers for Wilson, Newcombe, Holm and the geometric-mean ratio computed by hand, one test per refusal and per
instrument check, and seeded simulations: the null false-positive rate over 2,000 datasets, the power to find a planted
20% saving, a planted +10% cost flagged with the right sign, the family-wise error over four null features.

`BASELINE_ANALYZE_PATH` points the loader at a mutated copy (scripts/baseline/mutate_baseline_analyze.py breaks one line
at a time and requires the named test red). `BASELINE_SIM_SCALE` shrinks the simulation sizes for a quick local smoke
(default 1.0, the real run). Plain unittest, so pytest and a stdlib runner both collect it.
"""

import contextlib
import copy
import hashlib
import importlib.util
import io
import json
import math
import os
import random
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.environ.get("BASELINE_ANALYZE_PATH") or os.path.join(HERE, "..", "..", "..", "..", "scripts", "baseline",
                                                                 "baseline_analyze.py")
PRICING = os.path.join(HERE, "..", "app", "pricing.py")
_spec = importlib.util.spec_from_file_location("baseline_analyze_under_test", SCRIPT)
ba = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = ba
_spec.loader.exec_module(ba)
PX = ba.load_pricing(PRICING)
SCALE = float(os.environ.get("BASELINE_SIM_SCALE", "1.0"))

MODEL = "claude-sonnet-4-5"     # catalog rates (per million): in 3, out 15, cacheRead 0.30, cacheWrite 3.75, cacheWrite1h 6
T0 = 1797811200                 # 2026-12-21 00:00:00 UTC
BASE = {"in": 3000, "out": 800, "cache_read": 20000, "cache_c5": 5000}
THRESHOLDS = {"alpha": 0.05, "power": 0.8, "null_band": 0.05}
FAST = {"n_boot": 400, "n_perm": 400}


def independent_hash(manifest):
    """The manifest hash computed here, not by the analyzer: compact canonical JSON, sorted keys, sha256."""
    return hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def rehash(bundle):
    sha = independent_hash(bundle["manifest"])
    for r in bundle["runs"]:
        r["manifest_sha"] = sha
    return bundle


def _split(total, weights):
    parts = [int(total * w) for w in weights[:-1]]
    parts.append(total - sum(parts))
    return parts


def _shares(n, first):
    return [1.0] if n == 1 else [first] + [(1.0 - first) / (n - 1)] * (n - 1)


def make_calls(rng, scale, mult_first, mult_rest, n_calls):
    """Per-call token vectors for one run: call 0 is the cold start (cache writes), later calls read the cache."""
    inw, outw = _shares(n_calls, 0.5), [1.0 / n_calls] * n_calls
    crw = [1.0] if n_calls == 1 else [0.0] + [1.0 / (n_calls - 1)] * (n_calls - 1)
    cols = {"in": _split(int(BASE["in"] * scale), inw), "out": _split(int(BASE["out"] * scale), outw),
            "cache_read": _split(int(BASE["cache_read"] * scale), crw),
            "cache_c5": _split(int(BASE["cache_c5"] * scale), [1.0] + [0.0] * (n_calls - 1))}
    calls = []
    for i in range(n_calls):
        m = mult_first if i == 0 else mult_rest
        calls.append({"in": max(1, round(cols["in"][i] * m)), "out": max(1, round(cols["out"][i] * m)),
                      "cache_read": round(cols["cache_read"][i] * m), "cache_c5": round(cols["cache_c5"][i] * m), "cache_c1": 0})
    return calls


def make_bundle(seed=1, n_tasks=12, reps=3, features=("f1",), saving=None, saving_cold=None, harm=0.10, a0_bias=0.0,
                aa_bias=0.0, run_sd=0.05, task_sd=0.6, n_calls=3, instruments=True, shadow=None, negative=False,
                bundle_saving=None, success=None, fire=True, est_scale=1.0, designed=True, risk=None,
                cache_split=True, neutral=1.0, gw_scale=1.0, harm_arm=True, aa_cache_shift=0.0, prefix=None, cache_break=None,
                fire_designed_only=False):
    """A synthetic bundle in memory: {manifest, runs, calls, plan}. All arms share each task's scale; each arm run
    carries its own lognormal noise, so the paired differences have a spread of about run_sd times the square root of 2."""
    rng = random.Random(seed)
    saving, success, risk, shadow = saving or {}, success or {}, risk or {}, shadow or {}
    prefix, cache_break = prefix or {}, cache_break or {}
    tasks = ["t%02d" % i for i in range(n_tasks)]
    arms = []

    def arm(aid, kind, on=(), sh=()):
        arms.append({"arm": aid, "kind": kind, "features_on": list(on), "features_shadow": list(sh)})
    spec = {}      # arm -> (bias, saving, saving_cold, success prob, gateway?, est features)
    base_p = success.get("A1", 0.85)
    arm("A1", "gateway_neutral")
    spec["A1"] = (0.0, 0.0, 0.0, base_p, True, {})
    if instruments:
        arm("A0", "direct")
        spec["A0"] = (a0_bias, 0.0, 0.0, success.get("A0", base_p), False, {})
        arm("A2", "aa")
        spec["A2"] = (aa_bias, 0.0, 0.0, base_p, True, {})
        if harm_arm:
            arm("H", "known_harm")
            spec["H"] = (harm, 0.0, 0.0, base_p, True, {})
    for fid in features:
        s = saving.get(fid, 0.0)
        sc = s if saving_cold is None else saving_cold
        arm("F_" + fid, "feature_on", [fid])
        spec["F_" + fid] = (0.0, s, sc, success.get(fid, base_p), True, {fid: (s if s > 0 else 0.05)} if fire else {fid: 0.0})
    for aid, s in sorted(shadow.items()):
        arm(aid, "shadow_check", sh=[features[0]])
        spec[aid] = (0.0, s, s, base_p, True, {})
    if negative:
        arm("N", "negative_control")
        spec["N"] = (0.0, 0.0, 0.0, base_p, True, {})
    if bundle_saving is not None:
        arm("B", "bundle", list(features))
        share = bundle_saving / len(features)
        spec["B"] = (0.0, bundle_saving, bundle_saving, success.get("B", base_p), True, {f: share for f in features})
    manifest = {
        "schema": 1, "created_at": "2026-12-21T00:00:00Z", "purpose": "synthetic known-answer bundle",
        "features": [dict({"id": f, "why": "planted"}, **({"risk_class": risk[f]} if f in risk else {}),
                       **({"prefix_edit": prefix[f]} if f in prefix else {})) for f in features],
        "tasks": [{"task_id": t, "family": "synthetic", "grader": "exact",
                   "expected_features": list(features) if (designed and i < 3) else []} for i, t in enumerate(tasks)],
        "arms": arms, "repetitions": reps, "seed": 4242, "model_id": MODEL, "harness": "scripted-messages-driver",
        "harness_version": "0", "gateway_code_sha": "0" * 40, "catalog_sha": "sha256:" + PX.catalog_status()["digest"].split(":")[-1],
        "primary_metric": "billed_usd_per_success", "quality_margin_pts": 10, "thresholds": dict(THRESHOLDS),
        "analysis_sha": "1" * 40, "stopping_rule": "none", "cap_usd": 1000.0, "max_runs": 100000, "max_calls": 1000000, "max_turns": 100000}
    runs, calls, nonce = [], [], 0
    for ti, task in enumerate(tasks):
        u = math.exp(rng.gauss(0.0, task_sd))
        for rep in range(reps):
            order = [a["arm"] for a in arms]
            rng.shuffle(order)
            for pos, aid in enumerate(order):
                bias, s, sc, p, gateway, est_f = spec[aid]
                noise = math.exp(rng.gauss(0.0, run_sd))
                cs = make_calls(rng, u, (1 + bias) * (1 - sc) * noise, (1 + bias) * (1 - s) * noise, n_calls)
                if aid == "A2" and aa_cache_shift:
                    for c in cs:
                        moved = round(c["cache_read"] * aa_cache_shift)
                        c["cache_read"] -= moved
                        c["in"] += moved
                if aid.startswith("F_") and cache_break.get(aid[2:]):
                    for c in cs:
                        moved = round(c["cache_read"] * cache_break[aid[2:]])
                        c["cache_read"] -= moved
                        c["cache_c5"] += moved
                tot = {k: sum(c[k] for c in cs) for k in ba.TOKEN_KEYS}
                base_total = u * sum(BASE.values())
                est = None
                if gateway and aid != "A1" and (est_f or aid.startswith("F_")) and (not fire_designed_only or ti < 3):
                    est = {f: ({"in_tok": round(0.6 * est_scale * v * base_total), "out_tok": round(0.1 * est_scale * v * base_total),
                                "cache_read": round(0.3 * est_scale * v * base_total)}) for f, v in est_f.items()}
                nonce += 1
                rid = "%s.%s.%d" % (aid, task, rep)
                ok = rng.random() < p
                runs.append({"run_id": rid, "manifest_sha": None, "arm": aid, "task_id": task, "rep": rep, "block": ti * reps + rep,
                             "order": pos, "seed": seed, "started_at": T0 + nonce * 7, "ended_at": T0 + nonce * 7 + 5,
                             "gateway_sha": "0" * 40, "harness_version": "0", "model_id": MODEL, "served_model_id": MODEL,
                             "n_calls": n_calls, "n_turns": n_calls, "n_tool_errors": 0, "stop_reason": "end_turn", "success": ok,
                             "grader_exit": 0 if ok else 1, "wall_ms": 1000 + nonce, "ttft_ms_median": 300, "tokens": tot,
                             "gateway_tokens": ({k: round(v * gw_scale) for k, v in tot.items()} if gateway else None),
                             "feature_est_tokens": est, "routing_neutral_frac": neutral if gateway else None,
                             "cold_nonce": "n%d" % nonce, "exit_status": "ok"})
                for i, c in enumerate(cs):
                    calls.append({"run_id": rid, "call_idx": i, "request_id": "req-%s-%d" % (rid, i), "ts": T0 + nonce * 7 + i,
                                  "status": 200, "tokens": dict(c), "t_first_ms": 300, "t_total_ms": 900, "stop_reason": "end_turn"})
    if not cache_split:
        for row in runs + calls:
            for k in ba.CACHE_KEYS:
                row["tokens"].pop(k, None)
    return rehash({"manifest": manifest, "runs": runs, "calls": calls, "plan": None})


def write_bundle(directory, bundle):
    with open(os.path.join(directory, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(bundle["manifest"], fh)
    for name in ("runs", "calls"):
        with open(os.path.join(directory, name + ".jsonl"), "w", encoding="utf-8") as fh:
            for row in bundle[name]:
                fh.write(json.dumps(row) + "\n")
    with open(os.path.join(directory, "plan.json"), "w", encoding="utf-8") as fh:
        json.dump(bundle["plan"] or {"note": "dry run"}, fh)


def register_for(bundle, **over):
    """A manifests register naming this bundle's manifest (registered an hour before its first call) and an earlier aborted start."""
    sha = bundle["runs"][0]["manifest_sha"]
    first = min(r["started_at"] for r in bundle["runs"])
    return {"schema": 1, "manifests": [
        {"manifest_sha": "ab" * 32, "registered_at": T0 - 7200, "label": "earlier start", "status": "aborted", "spend_usd": 1.25},
        dict({"manifest_sha": sha, "registered_at": first - 3600, "label": "synthetic", "status": "started", "spend_usd": None}, **over)]}


def analyze(bundle, register="auto", **params):
    p = dict(FAST)
    p.update(params)
    return ba.analyze_loaded(bundle, p, px=PX, register=register_for(bundle) if register == "auto" else register)


def feature(report, fid="f1"):
    return next(f for f in report["features"] if f["id"] == fid)


def check(report, cid):
    return next(c for c in report["instrument"]["checks"] if c["id"] == cid)


def features_only(bundle, **params):
    """The per-feature family on a light bundle, without the instrument arms (used by the large simulations)."""
    p = dict(ba.DEFAULT_PARAMS)
    p.update(FAST)
    p.update(params)
    if p["seed"] is None:
        p["seed"] = bundle["manifest"]["seed"]
    ds = ba.build_dataset(bundle, PX)
    return ba.analyze_features(ds, p, True)


class KnownAnswerTests(unittest.TestCase):
    """Answers worked out by hand, not read back from the code."""

    def test_wilson_known_answers(self):
        lo, hi = ba.wilson(0, 10)                      # x = 0: the lower bound is 0 and the upper is z2 / (n + z2)
        self.assertAlmostEqual(lo, 0.0, places=12)
        self.assertAlmostEqual(hi, 0.2775, places=4)
        lo, hi = ba.wilson(10, 10)                     # mirror image: lower n / (n + z2) = 0.7225, upper 1
        self.assertAlmostEqual(lo, 0.7225, places=4)
        self.assertAlmostEqual(hi, 1.0, places=12)
        lo, hi = ba.wilson(5, 10)                      # (5 + 1.9207 +- 1.96 x sqrt(2.5 + 0.9604)) / 13.8415
        self.assertAlmostEqual(lo, 0.2366, places=4)
        self.assertAlmostEqual(hi, 0.7634, places=4)
        lo, hi = ba.wilson(3, 300)                     # design 8.8: Wilson 3/300 = 0.00341 to 0.02898
        self.assertAlmostEqual(lo, 0.00341, delta=6e-6)
        self.assertAlmostEqual(hi, 0.02898, delta=6e-6)
        self.assertEqual(ba.wilson(0, 0), (0.0, 1.0))  # no data is no information

    def test_newcombe_known_answer(self):
        d, lo, hi = ba.newcombe_diff(56, 70, 48, 80)   # 0.8 versus 0.6; hybrid-score interval (0.0524, 0.3339)
        self.assertAlmostEqual(d, 0.2, places=12)
        self.assertAlmostEqual(lo, 0.0524, places=4)
        self.assertAlmostEqual(hi, 0.3339, places=4)
        d, lo, hi = ba.newcombe_diff(40, 50, 40, 50)   # equal rates: an interval symmetric about 0
        self.assertAlmostEqual(d, 0.0, places=12)
        self.assertAlmostEqual(lo, -hi, places=12)
        self.assertLess(lo, 0.0)

    def test_holm_known_answer(self):
        got = ba.holm([0.01, 0.04, 0.03, 0.005])       # sorted .005 .01 .03 .04 -> x4 x3 x2 x1 -> .02 .03 .06 .04 -> monotone
        for g, want in zip(got, [0.03, 0.06, 0.06, 0.02]):
            self.assertAlmostEqual(g, want, places=12)
        self.assertEqual(ba.holm([0.6, 0.7]), [1.0, 1.0])    # clamped at 1
        self.assertEqual(ba.holm([0.2]), [0.2])

    def test_geometric_mean_ratio_known_answers(self):
        self.assertAlmostEqual(ba.geo_ratio([1.0, 4.0, 9.0], [1.0, 1.0, 1.0]), 36 ** (1 / 3), places=12)
        self.assertAlmostEqual(ba.geo_ratio([1.0, 4.0], [2.0, 8.0]), 0.5, places=12)
        self.assertAlmostEqual(ba.geo_ratio([3.0, 3.0], [3.0, 3.0]), 1.0, places=12)

    def test_quantile_is_linear_interpolation(self):
        self.assertAlmostEqual(ba.quantile([1, 2, 3, 4], 0.5), 2.5, places=12)
        self.assertAlmostEqual(ba.quantile([1, 2, 3, 4], 0.25), 1.75, places=12)
        self.assertEqual(ba.quantile([], 0.5), None)

    def test_cluster_robust_standard_error_known_answer(self):
        # tasks a, b, c with 2, 1, 2 blocks: sums .4 .2 .8, theta = 1.4 / 5 = .28, residuals -.16 -.08 +.24,
        # sum of squares .0896, times g/(g-1) = 1.5 is .1344, root .3666, over 5 blocks = .07332
        d = {"a": [0.1, 0.3], "b": [0.2], "c": [0.4, 0.4]}
        st = ba.paired_cluster_test(d, random.Random(1), random.Random(2), 60, 0)
        self.assertAlmostEqual(st["theta"], 0.28, places=12)
        self.assertAlmostEqual(st["se"], 0.0733212, places=6)
        self.assertEqual((st["n_blocks"], st["n_tasks"]), (5, 3))

    def test_an_all_zero_difference_is_no_effect(self):
        st = ba.paired_cluster_test({"a": [0.0, 0.0], "b": [0.0, 0.0], "c": [0.0, 0.0]}, random.Random(1), random.Random(2), 100, 100)
        self.assertEqual(st["theta"], 0.0)
        self.assertEqual(st["p_boot"], 1.0)
        self.assertEqual(st["p_perm"], 1.0)

    def test_the_sign_of_a_saving_is_a_ratio_under_one(self):
        d = {"a": [math.log(0.8)] * 3, "b": [math.log(0.8) + 0.01] * 3, "c": [math.log(0.8) - 0.01] * 3, "d": [math.log(0.8)] * 3}
        st = ba.paired_cluster_test(d, random.Random(1), random.Random(2), 300, 300)
        self.assertAlmostEqual(math.exp(st["theta"]), 0.8, places=6)
        self.assertLess(math.exp(st["ci"][1]), 1.0)


class PricingTests(unittest.TestCase):
    def test_tokens_are_priced_class_by_class_with_the_repo_catalog(self):
        tok = {"in": 1000, "out": 500, "cache_read": 20000, "cache_c5": 4000, "cache_c1": 2000}
        # per million: in 3, out 15, cacheRead 0.30, cacheWrite 3.75, cacheWrite1h 6 -> 3000 + 7500 + 6000 + 15000 + 12000
        self.assertAlmostEqual(ba.price_tokens(PX, MODEL, tok, "2026-12-21"), 0.0435, places=9)
        only_c5 = dict.fromkeys(ba.TOKEN_KEYS, 0)
        only_c5["cache_c5"] = 4000
        self.assertAlmostEqual(ba.price_tokens(PX, MODEL, only_c5, "2026-12-21"), 0.015, places=9)
        only_read = dict.fromkeys(ba.TOKEN_KEYS, 0)
        only_read["cache_read"] = 20000
        self.assertAlmostEqual(ba.price_tokens(PX, MODEL, only_read, "2026-12-21"), 0.006, places=9)

    def test_the_run_day_is_utc(self):
        self.assertEqual(ba.run_day(T0), "2026-12-21")
        self.assertEqual(ba.run_day(T0 - 1), "2026-12-20")

    def test_an_unpriceable_served_model_refuses(self):
        b = make_bundle(seed=2)
        b["runs"][0]["served_model_id"] = "no-such-model-anywhere"
        with self.assertRaises(ba.BundleRejected) as cm:
            analyze(b)
        self.assertEqual([r["code"] for r in cm.exception.reasons], ["unpriceable_model"])

    def test_a_report_records_the_catalog_digest_and_prices_every_run(self):
        r = analyze(make_bundle(seed=2, saving={"f1": 0.2}))
        self.assertTrue(r["catalog"]["digest"].startswith("sha256:"))
        self.assertEqual(r["catalog"]["digest"], PX.catalog_status()["digest"])
        self.assertGreater(r["totals"]["billed_usd"], 0.0)
        self.assertEqual(sum(a["completed"] for a in r["arms"].values()), r["bundle"]["runs"])


def codes(bundle, **kw):
    return [r["code"] for r in ba.validate_bundle(bundle, **kw)[0]]


class RefusalTests(unittest.TestCase):
    """Every way a bundle can be refused, and the companion that a good bundle is not."""

    def test_a_valid_bundle_has_no_reasons_and_a_hash_that_matches_the_independent_one(self):
        b = make_bundle(seed=4)
        reasons, hashes = ba.validate_bundle(b)
        self.assertEqual(reasons, [])
        self.assertIn(independent_hash(b["manifest"]), hashes)
        self.assertGreater(len(b["runs"]), 100)

    def test_manifest_hash_mismatch_refuses(self):
        b = make_bundle(seed=4)
        b["manifest"]["seed"] += 1                       # the manifest changed after the rows were stamped
        self.assertIn("manifest_hash_mismatch", codes(b))
        with self.assertRaises(ba.BundleRejected) as cm:
            analyze(b)
        self.assertIn("manifest_hash_mismatch", [r["code"] for r in cm.exception.reasons])

    def test_rows_from_another_manifest_refuse(self):
        b = make_bundle(seed=4)
        for r in b["runs"][:7]:
            r["manifest_sha"] = "0" * 64
        got = codes(b)
        self.assertIn("rows_from_other_manifest", got)
        self.assertNotIn("manifest_hash_mismatch", got)  # the rest of the rows still match the manifest

    def test_an_unknown_schema_refuses(self):
        b = make_bundle(seed=4)
        b["manifest"]["schema"] = 2
        self.assertEqual(codes(b), ["unknown_schema"])

    def test_a_pre_registered_hash_that_differs_refuses(self):
        b = make_bundle(seed=4)
        self.assertEqual(codes(b, expect_sha=independent_hash(b["manifest"])), [])
        self.assertIn("expected_manifest_sha_mismatch", codes(b, expect_sha="f" * 64))

    def test_the_spaced_canonical_encoding_is_also_accepted(self):
        b = make_bundle(seed=4)
        spaced = hashlib.sha256(json.dumps(b["manifest"], sort_keys=True).encode("utf-8")).hexdigest()
        for r in b["runs"]:
            r["manifest_sha"] = spaced
        self.assertEqual(codes(b), [])
        self.assertEqual(analyze(b, n_boot=100, n_perm=100)["bundle"]["manifest_hash_encoding"], "spaced")

    def test_bundle_missing_cache_split_refuses_a_cost_claim(self):
        b = make_bundle(seed=4, cache_split=False)
        self.assertIn("missing_cache_split", codes(b))
        with self.assertRaises(ba.BundleRejected) as cm:
            analyze(b)
        self.assertIn("missing_cache_split", [r["code"] for r in cm.exception.reasons])

    def test_one_run_with_a_null_cache_field_is_enough_to_refuse(self):
        b = make_bundle(seed=4)
        self.assertEqual(codes(b), [])
        b["runs"][10]["tokens"]["cache_c1"] = None
        self.assertIn("missing_cache_split", codes(b))
        b2 = make_bundle(seed=4)
        del b2["calls"][3]["tokens"]["cache_read"]
        self.assertIn("missing_cache_split", codes(b2))
        b3 = make_bundle(seed=4)
        del next(r for r in b3["runs"] if r["arm"] == "F_f1")["gateway_tokens"]["cache_c5"]
        self.assertIn("missing_cache_split", codes(b3))

    def test_structural_defects_are_named(self):
        b = make_bundle(seed=4)
        b["runs"].append(dict(b["runs"][0]))
        self.assertIn("duplicate_run", codes(b))
        b = make_bundle(seed=4)
        b["manifest"]["arms"] = [a for a in b["manifest"]["arms"] if a["kind"] != "gateway_neutral"]
        self.assertIn("no_baseline_arm", codes(rehash(b)))
        b = make_bundle(seed=4)
        b["calls"].append(dict(b["calls"][0], run_id="ghost"))
        self.assertIn("calls_orphan", codes(b))
        b = make_bundle(seed=4)
        b["calls"] = [c for c in b["calls"] if c["run_id"] != b["runs"][0]["run_id"]]
        self.assertIn("calls_missing_for_run", codes(b))
        b = make_bundle(seed=4)
        del b["manifest"]["thresholds"]
        self.assertIn("manifest_missing_field", codes(b))
        b = make_bundle(seed=4)
        next(r for r in b["runs"] if r["arm"] == "A1")["gateway_tokens"] = None
        self.assertIn("gateway_tokens_missing", codes(b))

    def test_a_file_that_is_not_json_is_refused_by_name(self):
        with tempfile.TemporaryDirectory() as d:
            write_bundle(d, make_bundle(seed=4))
            with open(os.path.join(d, "runs.jsonl"), "a", encoding="utf-8") as fh:
                fh.write("{not json}\n")
            with self.assertRaises(ba.BundleRejected) as cm:
                ba.load_bundle(d)
        self.assertEqual(cm.exception.reasons[0]["code"], "bad_json")

    def test_refusal_text_carries_no_content(self):
        b = make_bundle(seed=4, cache_split=False)
        text = json.dumps(ba.refusal_report(ba.validate_bundle(b)[0]))
        for forbidden in ("prompt", "response", "/Users/", "api_key"):
            self.assertNotIn(forbidden, text)


class InstrumentTests(unittest.TestCase):
    """The instrument is checked first; any failed required check makes the whole report instrument_invalid."""

    def build(self, **kw):
        kw.setdefault("saving", {"f1": 0.2})
        return analyze(make_bundle(seed=3, **kw))

    def assert_invalid(self, r, cid):
        self.assertEqual(r["status"], "instrument_invalid")
        self.assertIn(cid, r["instrument"]["failed_required"])
        for f in r["features"]:                          # no feature verdict is issued
            self.assertEqual(f["label"], "not_issued")
            self.assertTrue(f["diagnostic_only"])
        self.assertEqual(ba.lab_file(r)["records"], {})

    def test_a_clean_bundle_passes_every_required_check(self):
        r = self.build(shadow={"S1": 0.0}, negative=True)
        self.assertEqual(r["status"], "valid")
        self.assertEqual(r["instrument"]["failed_required"], [])
        ids = {c["id"] for c in r["instrument"]["checks"]}
        self.assertGreaterEqual(len(ids), 10)            # non-empty companion: the checks really ran
        for need in ("a0_vs_a1_within_noise", "a2_vs_a1_inside_null_band", "known_harm_detected", "routing_neutrality",
                     "gateway_tokens_reconcile_with_provider", "call_rows_reconcile_with_run_totals", "shadow_inert:S1",
                     "negative_control_inside_null_band"):
            self.assertEqual(check(r, need)["status"], "pass", need)

    def test_aa_arm_outside_the_null_band_marks_instrument_invalid(self):
        r = self.build(aa_bias=0.15)
        self.assertEqual(check(r, "a2_vs_a1_inside_null_band")["status"], "fail")
        self.assert_invalid(r, "a2_vs_a1_inside_null_band")

    def test_aa_arm_with_a_small_bias_stays_inside_the_band(self):
        r = self.build(aa_bias=0.02)
        self.assertEqual(check(r, "a2_vs_a1_inside_null_band")["status"], "pass")
        self.assertEqual(r["status"], "valid")

    def test_direct_versus_gateway_beyond_noise_is_invalid(self):
        r = self.build(a0_bias=0.12)
        self.assertEqual(check(r, "a0_vs_a1_within_noise")["status"], "fail")
        self.assert_invalid(r, "a0_vs_a1_within_noise")

    def test_known_harm_is_seen_with_the_right_sign(self):
        c = check(self.build(harm=0.10), "known_harm_detected")
        self.assertEqual(c["status"], "pass")
        self.assertGreater(c["detail"]["ratio"], 1.0)
        self.assertGreater(c["detail"]["ci95"][0], 1.0)

    def test_known_harm_not_seen_or_with_the_wrong_sign_is_invalid(self):
        for harm in (0.0, -0.10):
            r = self.build(harm=harm)
            self.assertEqual(check(r, "known_harm_detected")["status"], "fail", harm)
            self.assert_invalid(r, "known_harm_detected")

    def test_a_missing_required_arm_is_invalid_not_skipped(self):
        r = self.build(harm_arm=False)
        self.assertEqual(check(r, "known_harm_detected")["status"], "missing")
        self.assert_invalid(r, "known_harm_detected")

    def test_gateway_tokens_must_reconcile_with_the_provider_within_tolerance(self):
        ok = check(self.build(gw_scale=1.005), "gateway_tokens_reconcile_with_provider")
        self.assertEqual(ok["status"], "pass")
        r = self.build(gw_scale=1.10)
        self.assertEqual(check(r, "gateway_tokens_reconcile_with_provider")["status"], "fail")
        self.assert_invalid(r, "gateway_tokens_reconcile_with_provider")

    def test_call_rows_must_sum_to_the_run_totals(self):
        b = make_bundle(seed=3, saving={"f1": 0.2})
        for row in [r for r in b["runs"] if r["arm"] == "A1"][:20]:
            row["tokens"]["in"] += 5000
            row["gateway_tokens"]["in"] += 5000
        r = analyze(b)
        self.assertEqual(check(r, "call_rows_reconcile_with_run_totals")["status"], "fail")
        self.assert_invalid(r, "call_rows_reconcile_with_run_totals")

    def test_routing_neutrality_needs_ninety_nine_percent_in_every_arm(self):
        self.assertEqual(check(self.build(neutral=0.995), "routing_neutrality")["status"], "pass")
        r = self.build(neutral=0.90)
        self.assertEqual(check(r, "routing_neutrality")["status"], "fail")
        self.assert_invalid(r, "routing_neutrality")

    def test_a_served_model_that_is_not_the_requested_one_breaks_neutrality(self):
        b = make_bundle(seed=3, saving={"f1": 0.2})
        for row in b["runs"]:
            if row["arm"] == "A2":
                row["served_model_id"] = "claude-haiku-4-5"
        r = analyze(b)
        self.assertEqual(check(r, "routing_neutrality")["status"], "fail")
        self.assertEqual(r["status"], "instrument_invalid")

    def test_a_shadow_arm_that_changes_cost_is_invalid(self):
        r = self.build(shadow={"S1": 0.15})
        self.assertEqual(check(r, "shadow_inert:S1")["status"], "fail")
        self.assert_invalid(r, "shadow_inert:S1")

    def test_duplicate_cold_nonces_warn_but_do_not_invalidate(self):
        b = make_bundle(seed=3, saving={"f1": 0.2})
        b["runs"][1]["cold_nonce"] = b["runs"][0]["cold_nonce"]
        r = analyze(b)
        self.assertEqual(check(r, "cold_nonce_unique_per_run")["status"], "warn")
        self.assertEqual(r["status"], "valid")

    def test_a_catalog_that_differs_from_the_manifest_warns_and_strict_invalidates(self):
        b = make_bundle(seed=3, saving={"f1": 0.2})
        b["manifest"]["catalog_sha"] = "sha256:" + "ab" * 32
        rehash(b)
        warn = analyze(b)
        self.assertEqual(check(warn, "catalog_matches_manifest")["status"], "warn")
        self.assertEqual(warn["status"], "valid")
        strict = analyze(b, strict_catalog=True)
        self.assertEqual(check(strict, "catalog_matches_manifest")["status"], "fail")
        self.assertEqual(strict["status"], "instrument_invalid")

    def test_the_biased_aa_ratio_is_reported_with_its_band(self):
        detail = check(self.build(aa_bias=0.15), "a2_vs_a1_inside_null_band")["detail"]
        self.assertEqual(detail["null_band"], 0.05)
        self.assertGreater(abs(detail["ratio"] - 1.0), detail["null_band"])
        self.assertLess(abs(detail["ratio"] - 1.0), 10 * detail["null_band"])    # a band ten times wider would hide it


class FeatureTests(unittest.TestCase):
    """The per-feature family: paired by task, Holm, quality gate, calibration, labels."""

    def build(self, **kw):
        kw.setdefault("seed", 3)
        return analyze(make_bundle(**kw))

    def test_a_planted_saving_is_confirmed_with_the_right_sign(self):
        r = self.build(saving={"f1": 0.2}, risk={"f1": "lossless_rewrite"})
        f = feature(r)
        self.assertEqual(f["label"], "confirmed")
        self.assertLess(f["cost"]["ratio"], 1.0)
        self.assertAlmostEqual(f["cost"]["ratio"], 0.8, delta=0.03)
        self.assertLess(f["cost"]["ci95"][0], 0.8)
        self.assertGreater(f["cost"]["ci95"][1], 0.8)
        self.assertLess(f["cost"]["ci95"][1], 1.0)
        self.assertEqual(f["overlay_hint"], "lab_effective")
        self.assertLess(f["cost_per_success"]["ratio"], 1.0)

    def test_a_planted_cost_increase_is_contradicted_not_confirmed(self):
        f = feature(self.build(saving={"f1": -0.10}, risk={"f1": "lossless_rewrite"}))
        self.assertEqual(f["label"], "contradicted")
        self.assertGreater(f["cost"]["ratio"], 1.0)
        self.assertAlmostEqual(f["cost"]["ratio"], 1.10, delta=0.03)
        self.assertEqual(f["overlay_hint"], "lab_net_negative")

    def test_a_null_result_says_what_is_ruled_out_and_never_no_effect(self):
        f = feature(self.build(saving={"f1": 0.0}, risk={"f1": "lossless_rewrite"}))
        self.assertEqual(f["label"], "inconclusive")
        text = f["null_statement"]
        self.assertIn("no cost saving larger than", text)
        self.assertIn("minimum detectable saving", text)
        self.assertNotIn("no effect", text)
        self.assertGreater(f["bounds"]["max_saving_95"], 0.0)
        self.assertGreater(f["planning"]["minimum_detectable_saving"], 0.0)

    def test_pairing_is_by_task_and_repetition_not_by_position(self):
        b = make_bundle(seed=5, saving={"f1": 0.2}, run_sd=0.0, task_sd=0.8, instruments=False, n_calls=1)
        ds = ba.build_dataset(b, PX)
        a1 = [r["cost"] for r in ds["runs"]["A1"].values()]
        self.assertGreater(max(a1) / min(a1), 3.0)       # tasks differ a lot, so a wrong pairing would show
        d = ba.log_diffs(ds, "F_f1", "A1")
        flat = [x for v in d.values() for x in v]
        self.assertEqual(len(flat), 36)
        self.assertLess(max(flat) - min(flat), 0.01)         # every block carries exactly the planted 20%, whichever task it is
        st = ba.paired_cluster_test(d, random.Random(1), random.Random(2), 200, 200)
        self.assertAlmostEqual(math.exp(st["theta"]), 0.8, delta=0.005)
        self.assertLess(st["sd_d"], 0.01)                     # a mean survives a shifted pairing, the spread does not

    def test_a_planted_quality_drop_trips_the_gate(self):
        r = self.build(saving={"f1": 0.2}, risk={"f1": "lossy_rewrite"}, success={"A1": 0.9, "f1": 0.5})
        f = feature(r)
        self.assertEqual(f["quality"]["status"], "fail")
        self.assertEqual(f["quality"]["evidence"], "inferior")
        self.assertLess(f["quality"]["lower_bound"], -0.10)
        self.assertEqual(f["label"], "lab_net_negative")
        self.assertEqual(f["overlay_hint"], "lab_net_negative")
        self.assertLess(f["cost"]["ratio"], 1.0)         # it saved cost, which is why the label matters

    def test_the_gate_demands_proof_so_a_small_sample_does_not_pass_it(self):
        b = make_bundle(seed=3, saving={"f1": 0.2}, risk={"f1": "lossy_rewrite"})
        for arm in ("A1", "F_f1"):                           # identical success on every block: 32 of 36 in both arms
            rows = sorted((r for r in b["runs"] if r["arm"] == arm), key=lambda r: (r["task_id"], r["rep"]))
            for i, r in enumerate(rows):
                r["success"] = i % 9 != 0
        f = feature(analyze(b))
        self.assertEqual(f["quality"]["diff"], 0.0)
        self.assertEqual(f["quality"]["status"], "fail")      # 36 pairs cannot show a 10-point margin
        self.assertEqual(f["quality"]["evidence"], "not_shown")
        self.assertEqual(f["label"], "lab_net_negative")

    def test_a_large_sample_with_equal_success_passes_the_gate(self):
        b = make_bundle(seed=6, n_tasks=12, reps=24, saving={"f1": 0.2}, risk={"f1": "lossy_rewrite"},
                        success={"A1": 0.9, "f1": 0.9}, instruments=False, n_calls=1)
        recs, _ = features_only(b, n_boot=300, n_perm=300)
        q = recs[0]["quality"]
        self.assertEqual(q["n"], 288)
        self.assertEqual(q["status"], "pass")
        self.assertGreater(q["lower_bound"], -0.10)
        self.assertEqual(recs[0]["label"], "confirmed")

    def test_a_lossless_feature_reports_the_pass_rate_without_a_gate(self):
        f = feature(self.build(saving={"f1": 0.2}, risk={"f1": "lossless_rewrite"}, success={"A1": 0.9, "f1": 0.9}))
        self.assertFalse(f["quality"]["required"])
        self.assertEqual(f["quality"]["status"], "not_required")
        self.assertIsNotNone(f["quality"]["wilson_feature"])
        self.assertEqual(f["label"], "confirmed")

    def test_an_unknown_risk_class_is_gated(self):
        f = feature(self.build(saving={"f1": 0.2}))
        self.assertEqual(f["risk_class"], "unknown")
        self.assertTrue(f["quality"]["required"])

    def test_saving_cost_by_failing_is_not_a_saving(self):
        f = feature(self.build(saving={"f1": 0.2}, risk={"f1": "lossless_rewrite"}, success={"A1": 0.9, "f1": 0.45}))
        self.assertGreater(f["cost_per_success"]["ratio"], 1.0)
        self.assertEqual(f["label"], "inconclusive")
        self.assertIn("cost_per_success_not_reduced", f["label_reasons"])

    def test_a_feature_that_never_fires_fails_its_positive_control(self):
        f = feature(self.build(saving={"f1": 0.2}, fire=False, risk={"f1": "lossless_rewrite"}))
        self.assertEqual(f["label"], "fails_positive_control")
        self.assertEqual(f["positive_control"]["status"], "did_not_fire")
        g = feature(self.build(saving={"f1": 0.2}, designed=False, risk={"f1": "lossless_rewrite"}))
        self.assertEqual(g["label"], "fails_positive_control")
        self.assertEqual(g["positive_control"]["status"], "no_designed_task")

    def test_calibration_ratio_flags_overstated_and_understated_estimates(self):
        ok = feature(self.build(saving={"f1": 0.2}, est_scale=1.0))["calibration"]
        self.assertEqual(ok["flag"], "ok")
        self.assertAlmostEqual(ok["ratio"], 1.0, delta=0.15)
        over = feature(self.build(saving={"f1": 0.2}, est_scale=4.0))["calibration"]
        self.assertEqual(over["flag"], "overstated")
        self.assertAlmostEqual(over["ratio"], 0.25, delta=0.06)
        under = feature(self.build(saving={"f1": 0.2}, est_scale=0.4))["calibration"]
        self.assertEqual(under["flag"], "understated")
        self.assertAlmostEqual(under["ratio"], 2.5, delta=0.5)
        self.assertLess(under["ci95"][0], under["ratio"])

    def test_cold_start_and_steady_state_are_reported_separately(self):
        f = feature(self.build(saving={"f1": 0.2}, saving_cold=0.0, risk={"f1": "lossless_rewrite"}))
        cold, steady = f["cold_start_vs_steady_state"]["cold_start"], f["cold_start_vs_steady_state"]["steady_state"]
        self.assertAlmostEqual(cold["ratio"], 1.0, delta=0.05)      # the first call is unchanged
        self.assertLess(steady["ratio"], 0.85)                      # later calls carry the saving
        self.assertTrue(cold["descriptive_only"])

    def test_holm_adjusts_across_the_feature_family(self):
        r = self.build(features=("f1", "f2", "f3", "f4"), saving={"f1": 0.2}, risk={f: "lossless_rewrite" for f in ("f1", "f2", "f3", "f4")})
        f1, others = feature(r, "f1"), [feature(r, k) for k in ("f2", "f3", "f4")]
        self.assertAlmostEqual(f1["cost"]["p_holm_boot"], min(1.0, 4 * f1["cost"]["p_boot"]), places=12)
        self.assertAlmostEqual(f1["cost"]["p_holm_perm"], min(1.0, 4 * f1["cost"]["p_perm"]), places=12)
        self.assertEqual(f1["label"], "confirmed")
        for o in others:
            self.assertGreaterEqual(o["cost"]["p_holm_boot"], o["cost"]["p_boot"])
            self.assertNotEqual(o["label"], "confirmed")
        self.assertEqual(len(r["features"]), 4)

    def test_the_bundle_arm_is_compared_to_the_baseline_only_and_outside_the_family(self):
        r = self.build(features=("f1", "f2"), saving={"f1": 0.1, "f2": 0.1}, bundle_saving=0.25,
                       risk={"f1": "lossless_rewrite", "f2": "lossless_rewrite"})
        self.assertEqual([f["id"] for f in r["features"]], ["f1", "f2"])
        b = r["bundle_arm"]
        self.assertEqual(b["id"], "bundle")
        self.assertAlmostEqual(b["cost"]["ratio"], 0.75, delta=0.03)
        self.assertEqual(b["cost"]["p_holm_boot"], b["cost"]["p_boot"])    # a family of one
        self.assertEqual(b["members"], ["f1", "f2"])

    def test_a_pilot_sized_run_is_descriptive_and_inconclusive(self):
        r = self.build(n_tasks=4, saving={"f1": 0.2}, risk={"f1": "lossless_rewrite"})
        f = feature(r)
        self.assertEqual(f["label"], "inconclusive")
        self.assertIn("fewer_than_8_tasks", f["label_reasons"])
        self.assertIsNotNone(f["planning"]["sd_d"])        # the spread the pilot exists to measure
        self.assertGreaterEqual(f["planning"]["pairs_for_10_pct"], 1)

    def test_runs_that_did_not_complete_are_dropped_from_both_arms_of_a_pair(self):
        b = make_bundle(seed=3, saving={"f1": 0.2}, risk={"f1": "lossless_rewrite"})
        for row in [r for r in b["runs"] if r["arm"] == "F_f1"][:8]:
            row["exit_status"] = "aborted_cap"
        f = feature(analyze(b))
        self.assertEqual(f["n_pairs"], 28)
        self.assertGreater(f["drop_fraction"], 0.10)
        self.assertEqual(f["label"], "inconclusive")


class DeterminismTests(unittest.TestCase):
    def setUp(self):
        self.bundle = make_bundle(seed=3, saving={"f1": 0.2}, risk={"f1": "lossless_rewrite"})

    def test_same_bundle_same_parameters_same_bytes(self):
        one = ba.to_json(analyze(self.bundle, seed=11))
        two = ba.to_json(analyze(copy.deepcopy(self.bundle), seed=11))
        self.assertEqual(one, two)
        self.assertGreater(len(one), 5000)

    def test_a_different_seed_changes_the_resampling_not_the_point_estimate_or_the_label(self):
        a = feature(analyze(self.bundle, seed=11))
        b = feature(analyze(self.bundle, seed=12))
        self.assertEqual(a["cost"]["ratio"], b["cost"]["ratio"])
        self.assertNotEqual(a["cost"]["ci95"], b["cost"]["ci95"])
        self.assertEqual((a["label"], b["label"]), ("confirmed", "confirmed"))

    def test_the_seed_defaults_to_the_manifest_seed_and_is_recorded(self):
        r = analyze(self.bundle)
        self.assertEqual((r["seed"], r["parameters"]["seed"]), (4242, 4242))
        self.assertEqual(analyze(self.bundle, seed=7)["seed"], 7)

    def test_the_resample_count_is_a_parameter_with_the_registered_default(self):
        self.assertEqual((ba.DEFAULT_PARAMS["n_boot"], ba.DEFAULT_PARAMS["n_perm"]), (10000, 10000))
        r = analyze(self.bundle, n_boot=250, n_perm=120)
        self.assertEqual((r["parameters"]["n_boot"], r["parameters"]["n_perm"]), (250, 120))
        st = ba.paired_cluster_test({"a": [0.1, 0.2], "b": [0.3, 0.1], "c": [0.0, 0.2]}, random.Random(1), random.Random(2), 250, 120)
        self.assertGreaterEqual(st["n_boot_valid"], 200)
        self.assertLessEqual(st["n_boot_valid"], 250)
        self.assertEqual(st["n_perm"], 120)

    def test_the_report_is_strict_json_and_has_no_clock(self):
        text = ba.to_json(analyze(self.bundle))
        parsed = json.loads(text)
        self.assertNotIn("NaN", text)
        self.assertNotIn("Infinity", text)
        for key in ("generated_at", "created_at", "timestamp", "now"):
            self.assertNotIn(key, parsed)
        self.assertEqual(parsed["tool"]["name"], "baseline_analyze")


class CommandLineTests(unittest.TestCase):
    def run_cli(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = ba.main(argv)
        return code, out.getvalue()

    def args(self, d, *extra):
        out = [d, "--pricing", PRICING, "--bootstrap", "300", "--permutations", "300"] + list(extra)
        if os.path.isfile(os.path.join(d, "runs.jsonl")):
            with open(os.path.join(d, "runs.jsonl"), encoding="utf-8") as fh:
                rows = [json.loads(line) for line in fh if line.strip()]
            rp = os.path.join(d, "register.json")
            with open(rp, "w", encoding="utf-8") as fh:
                json.dump(register_for({"runs": rows}), fh)
            out += ["--manifests-register", rp]
        return out

    def test_a_valid_bundle_writes_the_report_and_the_lab_file_with_identical_bytes_each_time(self):
        with tempfile.TemporaryDirectory() as root:
            bd = os.path.join(root, "bundle")
            os.mkdir(bd)
            b = make_bundle(seed=3, saving={"f1": 0.2}, risk={"f1": "lossless_rewrite"})
            write_bundle(bd, b)
            o1, o2 = os.path.join(root, "o1"), os.path.join(root, "o2")
            self.assertEqual(self.run_cli(self.args(bd, "--out", o1))[0], 0)
            self.assertEqual(self.run_cli(self.args(bd, "--out", o2))[0], 0)
            for name in ("report.json", "feature_evidence_lab.json"):
                with open(os.path.join(o1, name), "rb") as x, open(os.path.join(o2, name), "rb") as y:
                    self.assertEqual(x.read(), y.read(), name)
            with open(os.path.join(o1, "feature_evidence_lab.json"), encoding="utf-8") as fh:
                lab = json.load(fh)
        self.assertEqual(lab["status"], "valid")
        rec = lab["records"]["f1"]
        self.assertEqual(rec["label"], "confirmed")
        self.assertEqual(rec["lab_run_id"], "lab-" + independent_hash(b["manifest"])[:12])
        self.assertIsNone(rec["module_digest"])                       # the slot the lab packager fills with the module digest
        for key in ("saving_rel", "saving_ci95", "calibration_ratio", "calibration_flag", "quality_lower_bound",
                    "quality_gate", "manifest_sha", "catalog_digest", "overlay_hint", "p_holm_boot", "p_holm_perm"):
            self.assertIn(key, rec)
        self.assertLess(rec["saving_ci95"][0], rec["saving_rel"])

    def test_an_invalid_instrument_exits_3_and_ships_no_records(self):
        with tempfile.TemporaryDirectory() as root:
            bd = os.path.join(root, "bundle")
            os.mkdir(bd)
            write_bundle(bd, make_bundle(seed=3, saving={"f1": 0.2}, aa_bias=0.15))
            code, text = self.run_cli(self.args(bd, "--out", os.path.join(root, "o")))
            with open(os.path.join(root, "o", "feature_evidence_lab.json"), encoding="utf-8") as fh:
                lab = json.load(fh)
        self.assertEqual(code, 3)
        self.assertIn("instrument_invalid", text)
        self.assertEqual((lab["status"], lab["records"]), ("instrument_invalid", {}))

    def test_a_refused_bundle_exits_2_names_why_and_makes_no_cost_claim(self):
        with tempfile.TemporaryDirectory() as root:
            bd = os.path.join(root, "bundle")
            os.mkdir(bd)
            write_bundle(bd, make_bundle(seed=3, cache_split=False))
            code, text = self.run_cli(self.args(bd))
            summary = self.run_cli(self.args(bd, "--summary"))[1]
        self.assertEqual(code, 2)
        report = json.loads(text)
        self.assertEqual(report["status"], "refused")
        self.assertIn("missing_cache_split", [r["code"] for r in report["reasons"]])
        self.assertNotIn("features", report)
        self.assertTrue(summary.startswith("REFUSED"))

    def test_a_missing_directory_or_a_wrong_pre_registered_hash_exits_2(self):
        self.assertEqual(self.run_cli(self.args("/nonexistent/bundle-dir"))[0], 2)
        with tempfile.TemporaryDirectory() as root:
            write_bundle(root, make_bundle(seed=3))
            code, text = self.run_cli(self.args(root, "--expect-manifest-sha", "f" * 64))
        self.assertEqual(code, 2)
        self.assertIn("expected_manifest_sha_mismatch", text)


def with_rerun(code="provider_503", allowed=("provider_503",), seed_change=False, attempt=2):
    """A bundle where one A1 run was started twice: the first attempt failed with an infrastructure code, the second completed."""
    b = make_bundle(seed=3, saving={"f1": 0.2}, risk={"f1": "lossless_rewrite"})
    b["manifest"]["infra_rerun_codes"] = list(allowed)
    first = next(r for r in b["runs"] if r["arm"] == "A1")
    second = dict(first, run_id=first["run_id"] + ".r2", attempt=attempt, seed=first["seed"] + (1 if seed_change else 0),
                  cold_nonce=first["cold_nonce"] + "r")
    first.update(attempt=1, exit_status="error", infra_code=code)
    b["runs"].append(second)
    b["calls"].extend(dict(c, run_id=second["run_id"], request_id=c["request_id"] + "r") for c in list(b["calls"]) if c["run_id"] == first["run_id"])
    return rehash(b)


class IntentionToTreatTests(unittest.TestCase):
    """Every started run counts; an incomplete block is dropped whole; a re-run needs a listed infrastructure code."""

    def aborted(self, n=8):
        b = make_bundle(seed=3, saving={"f1": 0.2}, risk={"f1": "lossless_rewrite"})
        for row in [r for r in b["runs"] if r["arm"] == "F_f1"][:n]:
            row["exit_status"] = "aborted_cap"
        return b

    def test_an_incomplete_block_is_dropped_whole_from_every_comparison(self):
        r = analyze(self.aborted())
        self.assertEqual((r["itt"]["complete_blocks"], r["itt"]["dropped_blocks"]), (28, 8))
        self.assertEqual(check(r, "a2_vs_a1_inside_null_band")["detail"]["n_pairs"], 28)   # A2 and A1 finished those blocks, they still do not count
        self.assertEqual(check(r, "a0_vs_a1_within_noise")["detail"]["n_pairs"], 28)
        self.assertEqual(feature(r)["n_pairs"], 28)
        self.assertEqual(len(r["itt"]["dropped"]), 8)
        self.assertEqual(r["itt"]["dropped"][0]["incomplete_arms"], ["F_f1"])

    def test_aborted_runs_stay_in_the_report_as_aborted_and_in_the_spend(self):
        b = self.aborted()
        r = analyze(b)
        arm = r["arms"]["F_f1"]
        self.assertEqual((arm["started"], arm["aborted"], arm["completed"]), (36, 8, 28))
        every = sum(ba.price_tokens(PX, MODEL, row["tokens"], ba.run_day(row["started_at"])) for row in b["runs"])
        self.assertAlmostEqual(r["totals"]["billed_usd"], every, places=9)      # an aborted run was paid for
        self.assertEqual(len(r["itt"]["aborted_runs"]), 8)

    def test_a_rerun_needs_a_listed_infrastructure_code_and_the_same_seed(self):
        ok = with_rerun()
        self.assertEqual(codes(ok), [])
        r = analyze(ok)
        self.assertEqual((r["arms"]["A1"]["started"], r["arms"]["A1"]["superseded"], r["itt"]["superseded"]), (37, 1, 1))
        self.assertEqual(r["itt"]["superseded_attempts"][0]["infra_code"], "provider_503")
        self.assertEqual(r["itt"]["complete_blocks"], 36)
        every = sum(ba.price_tokens(PX, MODEL, row["tokens"], ba.run_day(row["started_at"])) for row in ok["runs"])
        self.assertAlmostEqual(r["totals"]["billed_usd"], every, places=9)      # the superseded attempt is still in the spend
        for label, bad in (("an unlisted code", with_rerun(code="weird_code")), ("another seed", with_rerun(seed_change=True)),
                           ("no code listed", with_rerun(allowed=())), ("no code on the attempt", with_rerun(code=None)),
                           ("an attempt missing", with_rerun(attempt=3))):
            self.assertIn("rerun_not_allowed", codes(bad), label)


class ManifestRegisterTests(unittest.TestCase):
    def bundle(self):
        return make_bundle(seed=3, saving={"f1": 0.2}, risk={"f1": "lossless_rewrite"})

    def test_every_manifest_started_is_listed_with_its_spend(self):
        b = self.bundle()
        reg = register_for(b)
        reg["manifests"].append({"manifest_sha": "cd" * 32, "registered_at": T0 - 100, "label": "no spend recorded", "status": "started",
                                 "spend_usd": None})
        r = analyze(b, register=reg)
        m = r["manifests"]
        self.assertTrue(m["given"])
        self.assertEqual(len(m["entries"]), 3)
        mine = next(e for e in m["entries"] if e["analyzed"])
        other = next(e for e in m["entries"] if e["label"] == "earlier start")
        self.assertAlmostEqual(mine["spend_usd_analyzed"], r["totals"]["billed_usd"], places=9)
        self.assertEqual((other["spend_usd_recorded"], other["started"], other["analyzed"]), (1.25, True, False))
        self.assertAlmostEqual(m["total_started_spend_usd"], r["totals"]["billed_usd"] + 1.25, places=9)
        self.assertEqual(m["started_without_recorded_spend"], 1)
        self.assertEqual(check(r, "manifest_registered_before_first_call")["status"], "pass")

    def test_the_manifest_must_be_registered_before_the_first_call(self):
        b = self.bundle()
        sha = b["runs"][0]["manifest_sha"]
        first = min(row["started_at"] for row in b["runs"])
        late = analyze(b, register=register_for(b, registered_at=first + 5))
        self.assertEqual(check(late, "manifest_registered_before_first_call")["status"], "fail")
        self.assertEqual(late["status"], "instrument_invalid")
        unlisted = register_for(b)
        unlisted["manifests"] = [e for e in unlisted["manifests"] if e["manifest_sha"] != sha]
        self.assertEqual(check(analyze(b, register=unlisted), "manifest_registered_before_first_call")["status"], "fail")
        none = analyze(b, register=None)
        self.assertEqual(check(none, "manifest_registered_before_first_call")["status"], "missing")
        self.assertEqual(none["status"], "instrument_invalid")
        self.assertFalse(none["manifests"]["given"])


class ProtocolInstrumentTests(unittest.TestCase):
    def test_a1_and_a2_must_have_the_same_cache_read_share(self):
        c = check(analyze(make_bundle(seed=3, saving={"f1": 0.2})), "a1_a2_same_cache_read_share")
        self.assertEqual(c["status"], "pass")
        self.assertLess(abs(c["detail"]["a1"] - c["detail"]["a2"]), c["detail"]["tolerance"])
        bad = analyze(make_bundle(seed=3, saving={"f1": 0.2}, aa_cache_shift=0.10))
        c = check(bad, "a1_a2_same_cache_read_share")
        self.assertEqual(c["status"], "fail")
        self.assertGreater(abs(c["detail"]["a1"] - c["detail"]["a2"]), 0.05)
        self.assertEqual(bad["status"], "instrument_invalid")
        self.assertIn("a1_a2_same_cache_read_share", bad["instrument"]["failed_required"])

    def test_a0_has_a_single_usage_source_and_the_report_says_so(self):
        r = analyze(make_bundle(seed=3, saving={"f1": 0.2}))
        self.assertEqual(r["arms"]["A0"]["usage_sources"], 1)
        self.assertIn("single usage source", r["arms"]["A0"]["usage_source_note"])
        self.assertIn("scripted-messages-driver", r["arms"]["A0"]["usage_source_note"])
        self.assertEqual((r["arms"]["A1"]["usage_sources"], r["arms"]["F_f1"]["usage_sources"]), (2, 2))


class LabScopeTests(unittest.TestCase):
    def test_the_lab_record_says_where_it_was_measured_and_how_often_it_did_not_fire(self):
        r = analyze(make_bundle(seed=3, saving={"f1": 0.2}, risk={"f1": "lossless_rewrite"}, fire_designed_only=True))
        f = feature(r)
        self.assertEqual(f["lab_scope"]["wording"], "on lab tasks built to trigger it, not on your traffic")
        self.assertEqual((f["lab_scope"]["lab_tasks"], f["lab_scope"]["tasks_not_fired"]), (12, 9))
        self.assertAlmostEqual(f["lab_scope"]["not_fired_share"], 0.75)
        rec = ba.lab_file(r)["records"]["f1"]
        self.assertEqual(rec["lab_wording"], f["lab_scope"]["wording"])
        self.assertEqual((rec["lab_tasks"], rec["lab_tasks_not_fired"], rec["not_fired_task_share"]), (12, 9, 0.75))
        everywhere = feature(analyze(make_bundle(seed=3, saving={"f1": 0.2}, risk={"f1": "lossless_rewrite"})))
        self.assertEqual(everywhere["lab_scope"]["not_fired_share"], 0.0)

    def test_a_prefix_edit_is_judged_on_billed_cost_only(self):
        kw = dict(seed=3, saving={"f1": 0.1}, cache_break={"f1": 0.5}, risk={"f1": "lossless_rewrite"})
        edit_report = analyze(make_bundle(prefix={"f1": "system"}, **kw))
        edit = feature(edit_report)
        self.assertEqual(edit["judged_on"], "billed_cost_only")
        self.assertEqual(edit["calibration"]["flag"], "billed_cost_only")
        self.assertIsNone(edit["calibration"]["ratio"])
        self.assertGreater(edit["cost"]["ratio"], 1.0)         # fewer tokens and dearer: the edit turned cache reads into cache writes
        self.assertEqual(edit["label"], "contradicted")
        plain = feature(analyze(make_bundle(**kw)))
        self.assertEqual(plain["judged_on"], "billed_cost_and_calibrated_estimates")
        self.assertIsNotNone(plain["calibration"]["ratio"])     # without the flag the token delta would have been read as evidence
        self.assertEqual(ba.lab_file(edit_report)["records"]["f1"]["judged_on"], "billed_cost_only")


def fake_rec(**over):
    """A hand-made per-feature record holding exactly what decide_label reads, so every branch is exercised."""
    rec = {"cost": {"n_tasks": 16, "ratio": 0.8, "p_boot": 0.01, "p_perm": 0.01, "p_holm_boot": 0.01, "p_holm_perm": 0.01,
                    "ci90": [0.7, 0.9]},
           "quality": {"required": False, "status": "not_required"}, "cost_per_success": {"ratio": 0.7},
           "positive_control": {"pass": True, "status": "fired"}, "drop_fraction": 0.0}
    for k, v in over.items():
        rec[k] = dict(rec[k], **v) if isinstance(v, dict) and isinstance(rec.get(k), dict) else v
    return rec


class LabelRuleTests(unittest.TestCase):
    """Each branch of the label rule on hand-made records (the simulations show it behaves; these show why)."""
    P = dict(ba.DEFAULT_PARAMS)

    def label(self, **over):
        return ba.decide_label(fake_rec(**over), self.P, 0.05)

    def test_label_rules_on_handmade_records(self):
        self.assertEqual(self.label(), ("confirmed", []))
        self.assertEqual(self.label(cost={"ratio": 1.1})[0], "contradicted")
        self.assertEqual(self.label(quality={"required": True, "status": "fail"})[0], "lab_net_negative")
        self.assertEqual(self.label(quality={"required": True, "status": "pass"})[0], "confirmed")
        self.assertEqual(self.label(quality={"required": False, "status": "fail"})[0], "confirmed")
        self.assertEqual(self.label(positive_control={"pass": False, "status": "did_not_fire"}),
                         ("fails_positive_control", ["did_not_fire"]))
        self.assertEqual(self.label(cost={"p_holm_boot": 0.2, "p_holm_perm": 0.2}), ("inconclusive", ["no_cost_effect_shown"]))
        self.assertEqual(self.label(cost={"n_tasks": 5}), ("inconclusive", ["fewer_than_8_tasks"]))
        self.assertEqual(self.label(drop_fraction=0.3)[0], "inconclusive")
        self.assertEqual(self.label(cost={"p_boot": None})[0], "inconclusive")
        self.assertEqual(self.label(cost_per_success={"ratio": 1.2}), ("inconclusive", ["cost_per_success_not_reduced"]))
        self.assertEqual(self.label(cost_per_success={"ratio": None})[0], "inconclusive")
        self.assertEqual(self.label(cost={"p_holm_boot": 0.05})[0], "confirmed")        # alpha itself counts
        self.assertEqual(self.label(cost={"p_holm_boot": 0.0501})[0], "inconclusive")

    def test_permutation_second_opinion_can_veto_a_bootstrap_result(self):
        self.assertEqual(self.label(cost={"p_holm_boot": 0.01, "p_holm_perm": 0.5}),
                         ("inconclusive", ["permutation_second_opinion_disagrees"]))
        self.assertEqual(self.label(cost={"p_holm_boot": 0.01, "p_holm_perm": 0.09})[0], "confirmed")    # within 2 x alpha
        self.assertEqual(self.label(cost={"p_holm_boot": 0.01, "p_holm_perm": 0.11})[0], "inconclusive")
        self.assertEqual(self.label(cost={"p_holm_boot": 0.2, "p_holm_perm": 0.001})[0], "inconclusive")  # alone it confirms nothing

    def test_overlay_hint_maps_labels_onto_the_lab_vocabulary(self):
        def hint(label, **over):
            return ba.overlay_hint(label, fake_rec(**over), self.P)
        self.assertEqual(hint("confirmed"), "lab_effective")
        self.assertEqual(hint("confirmed", cost={"ratio": 0.97}), "measured_small")
        self.assertEqual(hint("contradicted"), "lab_net_negative")
        self.assertEqual(hint("lab_net_negative"), "lab_net_negative")
        self.assertEqual(hint("inconclusive", cost={"ci90": [0.99, 1.01]}), "no_detectable_effect")
        self.assertEqual(hint("inconclusive", cost={"ci90": [0.90, 1.05]}), "inconclusive")
        self.assertEqual(hint("fails_positive_control"), "fails_positive_control")


def sim(n, base_seed, **kw):
    """One light bundle per dataset (the baseline arm and the feature arms) through the per-feature family."""
    for i in range(n):
        b = make_bundle(seed=base_seed + i, instruments=False, n_calls=1, run_sd=0.10, task_sd=0.6, n_tasks=16, reps=3, **kw)
        recs, _ = features_only(b, seed=base_seed + i, n_boot=199, n_perm=199)
        yield recs


def log_sim(name, **numbers):
    print("SIM %s %s" % (name, json.dumps(numbers, sort_keys=True)), file=sys.stderr)


SIGNIFICANT = ("confirmed", "contradicted", "lab_net_negative")


class SimulationTests(unittest.TestCase):
    """Seeded simulations at the planned n (16 tasks x 3 repetitions): the analysis is tested before any spend."""

    def assert_band(self, value, low, high, what):
        if SCALE >= 1.0:                       # a shrunk smoke run only logs: the bands are asserted at full size
            self.assertGreaterEqual(value, low, what)
            self.assertLessEqual(value, high, what)

    def test_null_false_positive_rate_is_within_the_band_at_nominal_five_percent(self):
        # 4,000 datasets (the design asks for at least 2,000): the rule's true null rate is about 4.2% (6,000 seeded datasets
        # measured 4.17%; the first 2,000 of them gave 2.95% by chance and missed the 3.5% floor, the first 4,000 give 3.90%)
        n = max(100, int(4000 * SCALE))
        fp = sum(1 for recs in sim(n, 100000, features=("f1",), saving={}, risk={"f1": "lossless_rewrite"}, success={"A1": 1.0})
                 if recs[0]["label"] in SIGNIFICANT)           # success 1.0 in both arms isolates the cost test
        log_sim("null_false_positive", datasets=n, rate=fp / n, resamples=199)
        self.assert_band(fp / n, 0.035, 0.065, "null false-positive rate")

    def test_null_false_positive_rate_with_noisy_success_never_exceeds_nominal(self):
        n = max(100, int(500 * SCALE))           # random success rates add the cost-per-success guard, which only removes savings
        fp = sum(1 for recs in sim(n, 150000, features=("f1",), saving={}, risk={"f1": "lossless_rewrite"})
                 if recs[0]["label"] in SIGNIFICANT)
        log_sim("null_false_positive_noisy_success", datasets=n, rate=fp / n, resamples=199)
        self.assert_band(fp / n, 0.0, 0.065, "null false-positive rate with success noise")

    def test_planted_twenty_percent_saving_is_found_with_power_and_holm_keeps_the_nulls_quiet(self):
        n = max(60, int(400 * SCALE))
        found = false = 0
        feats = ("f1", "f2", "f3", "f4")
        for recs in sim(n, 200000, features=feats, saving={"f1": 0.2}, risk={f: "lossless_rewrite" for f in feats}):
            found += recs[0]["label"] == "confirmed"
            false += any(r["label"] in SIGNIFICANT for r in recs[1:])
        log_sim("power_20pct", datasets=n, power=found / n, null_family_false_positive=false / n)
        self.assertGreaterEqual(found / n, 0.75)
        self.assert_band(false / n, 0.0, 0.065, "false positives among the three null features")

    def test_planted_ten_percent_cost_increase_is_flagged_with_the_right_sign(self):
        n = max(50, int(200 * SCALE))
        labels = [recs[0]["label"] for recs in sim(n, 300000, features=("f1",), saving={"f1": -0.10}, risk={"f1": "lossless_rewrite"})]
        log_sim("harm_10pct", datasets=n, contradicted=labels.count("contradicted") / n)
        self.assertGreaterEqual(labels.count("contradicted") / n, 0.75)
        self.assertEqual(labels.count("confirmed"), 0)

    def test_planted_quality_drop_trips_the_gate_in_nearly_every_dataset(self):
        n = max(40, int(100 * SCALE))
        labels = [recs[0]["label"] for recs in sim(n, 400000, features=("f1",), saving={"f1": 0.2}, risk={"f1": "lossy_rewrite"},
                                                    success={"A1": 0.9, "f1": 0.5})]
        log_sim("quality_drop", datasets=n, lab_net_negative=labels.count("lab_net_negative") / n)
        self.assertGreaterEqual(labels.count("lab_net_negative") / n, 0.90)
        self.assertEqual(labels.count("confirmed"), 0)

    def test_family_wise_error_over_four_null_features_stays_under_the_bound(self):
        n = max(100, int(500 * SCALE))
        feats = ("f1", "f2", "f3", "f4")
        fwer = sum(1 for recs in sim(n, 500000, features=feats, saving={}, risk={f: "lossless_rewrite" for f in feats}, success={"A1": 1.0})
                   if any(r["label"] in SIGNIFICANT for r in recs))
        log_sim("fwer_four_null", datasets=n, fwer=fwer / n)
        self.assert_band(fwer / n, 0.0, 0.065, "family-wise error rate")

    def test_the_full_default_resamples_agree_on_a_few_datasets(self):
        planted = nulls = 0
        for i in range(4):
            b = make_bundle(seed=600000 + i, instruments=False, n_calls=1, run_sd=0.10, n_tasks=16, reps=3,
                            saving={"f1": 0.2}, risk={"f1": "lossless_rewrite"}, success={"A1": 1.0})
            recs, _ = features_only(b, seed=600000 + i, n_boot=ba.DEFAULT_PARAMS["n_boot"], n_perm=ba.DEFAULT_PARAMS["n_perm"])
            planted += recs[0]["label"] == "confirmed"
        for i in range(8):
            b = make_bundle(seed=610000 + i, instruments=False, n_calls=1, run_sd=0.10, n_tasks=16, reps=3,
                            saving={}, risk={"f1": "lossless_rewrite"}, success={"A1": 1.0})
            recs, _ = features_only(b, seed=610000 + i, n_boot=ba.DEFAULT_PARAMS["n_boot"], n_perm=ba.DEFAULT_PARAMS["n_perm"])
            nulls += recs[0]["label"] in SIGNIFICANT
        log_sim("full_default_resamples", planted_found=planted, of=4, null_false_positives=nulls, null_of=8)
        self.assertEqual(planted, 4)
        self.assertLessEqual(nulls, 2)


if __name__ == "__main__":
    unittest.main()
