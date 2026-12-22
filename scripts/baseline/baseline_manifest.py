#!/usr/bin/env python3
"""Build, validate, canonically hash and FREEZE the pre-registered manifest (bundle schema v1).

The manifest is the pre-registration of docs/attribution/baseline-protocol.md (section 13.2 step 4): features and why,
tasks, arms, repetitions, seed, model id, harness and gateway versions, catalog sha, primary metric, thresholds, the
analysis script's sha, the stopping rule and the cap. `manifest_sha` is the sha256 of its canonical JSON (sorted keys,
no spaces) and every run row carries it. A frozen bundle holds `manifest.json`; the runner REFUSES a manifest whose hash differs
from the stored one: any change after the first run starts a NEW bundle with a new manifest. Dollars are never stored.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from baseline_summary import RERUN_CODES  # noqa: E402

SCHEMA = 1
ARM_KINDS = ("direct", "gateway_neutral", "aa", "feature_on", "shadow_check", "negative_control", "bundle", "known_harm")
GATEWAY_KINDS = tuple(k for k in ARM_KINDS if k != "direct")
REQUIRED = ("schema", "created_at", "purpose", "features", "tasks", "arms", "repetitions", "seed", "model_id", "harness", "harness_version",
            "gateway_code_sha", "catalog_sha", "primary_metric", "quality_margin_pts", "thresholds", "analysis_sha", "stopping_rule",
            "cap_usd", "max_runs", "max_calls", "max_turns")
DEFAULT_THRESHOLDS = {"alpha": 0.05, "power": 0.8, "null_band": 0.03, "cache_share_tol": 0.05}   # null_band and cache_share_tol are ASSUMED defaults: the analysis owner confirms them


class ManifestChanged(Exception):
    """The manifest differs from the frozen one: start a new bundle."""


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def manifest_sha(m: dict) -> str:
    return hashlib.sha256(canonical_json(m).encode()).hexdigest()


def file_sha(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_manifest(*, features, tasks, arms, repetitions, seed, model_id, gateway_code_sha, catalog_sha, analysis_sha, cap_usd,
                   max_runs, max_calls, max_turns, max_run_usd=1.0, max_run_seconds=300, created_at=None, purpose="baseline", harness="scripted-messages-driver",
                   harness_version="1", stopping_rule="fixed plan; abort at 80% of cap_usd; no interim looks", thresholds=None) -> dict:
    return {"schema": SCHEMA, "created_at": created_at or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "purpose": purpose,
            "features": features, "tasks": tasks, "arms": arms, "repetitions": repetitions, "seed": seed, "model_id": model_id,
            "harness": harness, "harness_version": harness_version, "gateway_code_sha": gateway_code_sha, "catalog_sha": catalog_sha,
            "primary_metric": "billed_usd_per_success", "quality_margin_pts": 10, "thresholds": thresholds or dict(DEFAULT_THRESHOLDS),
            "analysis_sha": analysis_sha, "stopping_rule": stopping_rule, "cap_usd": cap_usd, "max_runs": max_runs, "max_calls": max_calls,
            "max_turns": max_turns, "max_run_usd": max_run_usd, "max_run_seconds": max_run_seconds,
            "infra_rerun_codes": list(RERUN_CODES),
            "usage_sources": {"A0": "driver_log (the response usage of every call; no gateway rows exist for a direct arm)",
                              "gateway_arms": "driver_log, reconciled with the gateway ledger"}}


def validate_manifest(m: dict, priceable=None) -> list:
    """A list of problems; empty when the manifest is usable. `priceable(model_id) -> bool` checks the pinned catalog."""
    errs = [f"missing key: {k}" for k in REQUIRED if k not in m]
    if errs:
        return errs
    if m["schema"] != SCHEMA:
        errs.append("schema must be 1")
    if m["primary_metric"] != "billed_usd_per_success":
        errs.append("primary_metric must be billed_usd_per_success")
    for a in m["arms"]:
        if a.get("kind") not in ARM_KINDS:
            errs.append("unknown arm kind: %r" % (a.get("kind"),))
    kinds = {a.get("kind") for a in m["arms"]}
    for need in ("direct", "gateway_neutral", "aa"):
        if need not in kinds:
            errs.append("no %s arm" % need)
    if not m["tasks"] or any(not t.get("task_id") or not t.get("grader") for t in m["tasks"]):
        errs.append("every task needs a task_id and a grader")
    if len({a.get("arm") for a in m["arms"]}) != len(m["arms"]):
        errs.append("duplicate arm names")
    if not (isinstance(m["repetitions"], int) and m["repetitions"] >= 1):
        errs.append("repetitions must be an integer >= 1")
    for k in ("max_runs", "max_calls", "max_turns"):
        if not (isinstance(m[k], int) and m[k] >= 1):
            errs.append("%s must be an integer >= 1" % k)
    if not (isinstance(m["cap_usd"], (int, float)) and m["cap_usd"] > 0):
        errs.append("cap_usd must be greater than 0")
    for k in ("max_run_usd", "max_run_seconds"):
        if k in m and not (isinstance(m[k], (int, float)) and m[k] > 0):
            errs.append("%s must be greater than 0" % k)
    if priceable is not None and not priceable(m["model_id"]):
        errs.append("model_id %r is not in the pricing catalog" % (m["model_id"],))
    return errs


def freeze(bundle_dir, m: dict) -> str:
    """Write manifest.json, or verify that the stored one hashes the same. Raises ManifestChanged on a different hash."""
    d = Path(bundle_dir)
    sha = manifest_sha(m)
    man_path = d / "manifest.json"
    if man_path.exists():
        old = manifest_sha(json.loads(man_path.read_text()))
        if old != sha:
            raise ManifestChanged("the manifest hash %s differs from the frozen %s: any change starts a new manifest and a new bundle" % (sha[:12], old[:12]))
        return sha
    d.mkdir(parents=True, exist_ok=True)
    man_path.write_text(json.dumps(m, sort_keys=True, indent=1) + "\n")
    return sha


def load_frozen(bundle_dir):
    """(manifest, sha); verifies the stored hash and that every run row names it."""
    d = Path(bundle_dir)
    m = json.loads((d / "manifest.json").read_text())
    stored = manifest_sha(m)
    runs = d / "runs.jsonl"
    if runs.exists():
        for line in runs.read_text().splitlines():
            if line.strip() and json.loads(line).get("manifest_sha") != stored:
                raise ManifestChanged("a run row names a different manifest")
    return m, stored


def git_sha(repo) -> str:
    """The HEAD commit of `repo` from local git (no network); 'unknown' when it cannot be read."""
    try:
        cp = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=20)
        sha = cp.stdout.strip()
        return sha if cp.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}", sha) else "unknown"
    except Exception:
        return "unknown"
