#!/usr/bin/env python3
"""The baseline runner: arms, randomised Latin-square blocks, a sandbox gateway per run, a content-free bundle.

DRY RUN IS THE DEFAULT: it builds the request bodies and the plan, makes NO network call and writes only `plan.json`.
A non-dry run (`--execute`) needs `--confirm-spend --cap-usd N`, and an upstream: `--fake` (a local fake provider, no spend) or
an explicit `--upstream URL`. A host that is not literally 127.0.0.1, localhost or ::1 is REFUSED unless both flags are
present and `--upstream` was given. The plan aborts at 80% of N from provider-reported usage priced through the catalog;
`--max-runs`, `--max-calls`, `--max-turns` are ceilings. The API key arrives only through an environment variable NAME
(`--api-key-env`), never a value on the command line, and is never printed or stored. It never launches the real Claude Code.

  python3 baseline_runner.py --tier pilot                         # dry run: plan.json and the estimate
  python3 baseline_runner.py --tier smoke --execute --fake --confirm-spend --cap-usd 5 --bundle-dir <DIR>   # zero-spend self-test
Exit codes: 0 done, 2 a fence or a usage error (nothing written), 3 aborted at 80% of the cap, 4 a ceiling, 5 repeated run errors.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import baseline_cost_estimate as C  # noqa: E402
import baseline_exec as E  # noqa: E402
import baseline_fences as F  # noqa: E402
import baseline_fixtures as X  # noqa: E402
import baseline_manifest as M  # noqa: E402
import baseline_plan as P  # noqa: E402
import baseline_prices as PR  # noqa: E402
import baseline_register as REG  # noqa: E402
import baseline_summary as SUM  # noqa: E402
import fake_provider as FP  # noqa: E402

REPO = HERE.parents[1]
REAL_UPSTREAM_EXAMPLE = "https://api.anthropic.com"


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="baseline_runner.py", description=__doc__.split("\n")[0])
    ap.add_argument("--tier", choices=("smoke", "pilot", "paired"), default="pilot")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--reps", type=int)
    ap.add_argument("--tasks", help="comma list of task ids overriding the tier's tasks")
    ap.add_argument("--model-id", help="a catalog id; default the cheapest Claude model in the pricing catalog")
    ap.add_argument("--bundle-dir")
    ap.add_argument("--dry-run", action="store_true", help="the default; builds bodies and the plan, makes no network call")
    ap.add_argument("--execute", action="store_true", help="leave dry-run: needs --confirm-spend and --cap-usd")
    ap.add_argument("--confirm-spend", action="store_true")
    ap.add_argument("--cap-usd", type=float)
    ap.add_argument("--upstream", help="explicit upstream base URL; a non-loopback host needs --confirm-spend and --cap-usd")
    ap.add_argument("--fake", action="store_true", help="start a local fake provider on 127.0.0.1 (no spend)")
    ap.add_argument("--api-key-env", help="loopback and fake runs only: NAME of the environment variable that holds ONE key for every arm")
    ap.add_argument("--arm-key-env", action="append", default=[], metavar="ARM=NAME",
                    help="one provider key per arm: the NAME of the environment variable holding that arm's key (the value is never read from argv). "
                         "A real upstream needs one for EVERY arm, with distinct names and distinct keys, so the provider's own totals are per arm")
    ap.add_argument("--register", help="the committed manifest register (default docs/attribution/baseline-manifests.json); a real run needs the hash in it")
    ap.add_argument("--max-run-usd", type=float, help="kill a run whose projected spend exceeds this (pre-registered in the manifest)")
    ap.add_argument("--max-run-seconds", type=float, help="kill a run that has run longer than this (pre-registered in the manifest)")
    ap.add_argument("--rerun", metavar="RUN_ID", help="repeat ONE run that ended in a listed infrastructure error; appends <RUN_ID>.r1, the original stays")
    ap.add_argument("--analysis-sha", default="unset")
    ap.add_argument("--max-runs", type=int)
    ap.add_argument("--max-calls", type=int)
    ap.add_argument("--max-turns", type=int)
    ap.add_argument("--stream", action="store_true")
    ap.add_argument("--pad-chars", type=int, default=4000, help="arm H: irrelevant characters appended to every request")
    ap.add_argument("--latency-ms", type=float, default=0.0, help="fake provider: planted latency")
    ap.add_argument("--fail-tasks", default="", help="fake provider: comma list of task ids answered wrongly")
    ap.add_argument("--created-at", default="unset", help="part of the manifest hash; pass the same value to the dry run and the real run")
    ap.add_argument("--app-dir", help="the gateway app directory (default: this repo's)")
    return ap


def check_fences(a) -> bool:
    """Every refusal happens here, before any file, directory or socket exists. Returns allow_remote."""
    if a.dry_run and a.execute:
        raise F.Refused("--dry-run and --execute are exclusive")
    if a.execute:
        F.check_exec_flags(a.confirm_spend, a.cap_usd)
        if a.fake and a.upstream:
            raise F.Refused("--fake and --upstream are exclusive")
        if not a.fake and not a.upstream:
            raise F.Refused("a non-dry run needs --upstream URL or --fake")
    allow_remote = False
    if a.upstream:                     # checked for a dry run too: a bare non-loopback host exits 2 and writes nothing
        allow_remote = F.check_upstream(a.upstream, confirm_spend=a.confirm_spend, cap_usd=a.cap_usd, explicit=True)
    if allow_remote and a.execute:
        if a.api_key_env or not a.arm_key_env:
            raise F.Refused("a real upstream needs --arm-key-env ARM=NAME for every arm (one provider key per arm), not --api-key-env")
        if a.analysis_sha in ("", "unset"):
            raise F.Refused("a real upstream needs --analysis-sha, the git sha of the pre-registered analysis script")
        if a.created_at in (None, "", "unset"):
            raise F.Refused("a real upstream needs an explicit --created-at: the manifest hash must be the one the owner saw in the plan")
    return allow_remote


def arm_keys(a, arms) -> dict:
    """{arm: key value} from `--arm-key-env ARM=NAME`. A real upstream needs every arm, with distinct names AND distinct key values."""
    names = {}
    for item in a.arm_key_env:
        arm, _, name = item.partition("=")
        if not arm or not name or arm in names:
            raise F.Refused("--arm-key-env must be ARM=NAME, once per arm")
        names[arm] = name
    unknown = set(names) - {x["arm"] for x in arms}
    if unknown:
        raise F.Refused("--arm-key-env names an arm that is not in the plan")
    keys = {}
    for arm, name in names.items():
        if not os.environ.get(name):
            raise F.Refused("the environment variable named for arm %s is not set" % arm)
        keys[arm] = os.environ[name]
    if a.upstream and not F.is_loopback(a.upstream):
        if set(names) != {x["arm"] for x in arms}:
            raise F.Refused("a real upstream needs one --arm-key-env for every arm in the plan")
        if len(set(names.values())) != len(names) or len(set(keys.values())) != len(keys):
            raise F.Refused("each arm needs its own provider key: two arms share an environment variable or a key")
    return keys


def start_command(a, cap) -> str:
    return ("python3 scripts/baseline/baseline_runner.py --tier %s --seed %d --execute --confirm-spend --cap-usd %s --upstream %s "
            "--arm-key-env A0=<NAME-OF-ENV-VAR-FOR-A0> (and one --arm-key-env ARM=NAME for every other arm) --analysis-sha <ANALYSIS-SHA> "
            "--created-at <TIMESTAMP-IN-THE-REGISTER> --bundle-dir <BUNDLE-DIR>" % (a.tier, a.seed, cap, REAL_UPSTREAM_EXAMPLE))


def build_manifest(a, plan, tasks, specs, est, model_id, pricing, app_dir, cap, max_runs, max_calls, max_turns, created, max_run_usd, max_run_seconds) -> dict:
    spec = plan["spec"]
    why = dict(plan["ranking"])
    edits: dict = {}
    for r in plan["report"]["fixtures"].values():
        for f, d in r["designed"].items():
            if d.get("prefix_edit", "none") != "none":
                edits[f] = d["prefix_edit"] if edits.get(f) in (None, d["prefix_edit"]) else "tools"
    feats = sorted({f for ar in spec["arms"] for f in ar["features_on"] + ar["features_shadow"]})
    return M.build_manifest(
        created_at=created, purpose="baseline %s" % a.tier,
        features=[{"id": f, "why": ("negative control: an observer that changes no byte" if f == "prefetch" else
                                    "fires on its designed fixture, shadow byte-equal; replay estimate $%s per pass over the fixtures (an estimate)" % why.get(f, "n/a")),
                   "prefix_edit": edits.get(f, "none"), **({"risk_class": "observer"} if f == "prefetch" else {})} for f in feats],
        tasks=[{"task_id": t.task_id, "family": t.family, "grader": t.grader, "expected_features": t.expected_features, "fixture_sha": t.sha()} for t in tasks],
        arms=spec["arms"], repetitions=max(s["rep"] for s in specs), seed=a.seed, model_id=model_id,
        gateway_code_sha=M.git_sha(REPO), catalog_sha=PR.catalog_sha(app_dir), analysis_sha=a.analysis_sha, cap_usd=cap,
        max_runs=max_runs, max_calls=max_calls, max_turns=max_turns, max_run_usd=max_run_usd, max_run_seconds=max_run_seconds)


def plan_json(a, m, msha, est, plan, model_id, pricing, cap, tasks, specs) -> dict:
    ent = pricing.resolve_model(model_id)
    return {"manifest_sha": msha, "tier": a.tier, "dry_run": not a.execute, "labels": "every token and dollar figure here is an ESTIMATE",
            "model_id": model_id, "model_in_usd_per_mtok": ent["in"], "model_out_usd_per_mtok": ent["out"], "catalog_as_of": pricing._BUNDLED_DOC.get("as_of"),
            "tasks": [{"task_id": t.task_id, "family": t.family, "expected_features": t.expected_features, "calls_per_run_assumed": est["calls_per_task"][t.task_id]} for t in tasks],
            "runs": est["runs"], "calls_planned": est["calls"], "input_tokens_est": est["in"], "output_tokens_est": est["out"],
            "usd_est_planned": est["usd"], "usd_est_worst_case": est["worst_usd"], "cap_1_5x_planned_usd": est["cap_1_5x_planned_usd"],
            "proposed_cap_usd": est["proposed_cap_usd"], "per_arm": est["by_arm"], "per_arm_task": est["by_arm_task"], "pilot_sizing": plan["spec"]["sizing"],
            "fails_positive_control": sorted({f for r in plan["report"]["fixtures"].values() for f in r["fails_positive_control"]}),
            "ranking_usd_est": plan["ranking"], "assumptions": {"chars_per_token": C.CPT, "output_tokens_tool_turn": C.OUT_TOOL, "output_tokens_answer": C.OUT_TEXT,
                                                                 "input_priced_fresh_upper_bound": True, "retry_allowance_paired": C.RETRY},
            "start_command_template": start_command(a, cap)}


def run(a, allow_remote: bool) -> int:
    app_dir = Path(a.app_dir or PR.DEFAULT_APP_DIR)
    pricing = PR.load_pricing(app_dir)
    model_id = a.model_id or PR.cheapest_claude(pricing)["id"]
    if not pricing.is_priceable(model_id):
        raise F.Refused("model id %r is not in the pricing catalog" % model_id)
    plan = C.plan_for(a.tier, a.seed, app_dir, model_id, a.pad_chars)
    spec, tasks = plan["spec"], plan["spec"]["tasks"]
    if a.tasks:
        ids = [x for x in a.tasks.split(",") if x]
        tasks = [f for f in plan["fixtures"] if f.task_id in ids]
        if len(tasks) != len(ids):
            raise F.Refused("an unknown task id in --tasks")
    specs = P.schedule(a.seed, spec["arms"], [t.task_id for t in tasks], a.reps or spec["reps"])
    est = C.estimate(specs, spec["arms"], tasks, pricing, model_id, a.pad_chars)
    max_runs, max_calls = a.max_runs or len(specs), a.max_calls or math.ceil(1.25 * est["calls"])
    max_turns, cap = a.max_turns or max(t.max_turns for t in tasks), a.cap_usd or est["proposed_cap_usd"]
    if len(specs) > max_runs or est["calls"] > max_calls:
        raise F.Refused("the plan (%d runs, %d calls) exceeds --max-runs/--max-calls" % (len(specs), est["calls"]))
    bundle = Path(a.bundle_dir or "baseline-bundle-%s" % a.tier)
    t_by_id = {t.task_id: t for t in tasks}
    per_run = [c["usd_est"] * max(1.0, min(max_turns, t_by_id[t].max_turns) / c["calls_per_run"]) for cells in est["by_arm_task"].values() for t, c in cells.items()]
    max_run_usd = a.max_run_usd or round(max(0.01, 3 * max(per_run)), 4)         # three times the dearest planned run, worst case
    max_run_seconds = a.max_run_seconds or 300
    m = build_manifest(a, plan, tasks, specs, est, model_id, pricing, app_dir, cap, max_runs, max_calls, max_turns, a.created_at, max_run_usd, max_run_seconds)
    errs = M.validate_manifest(m, priceable=pricing.is_priceable)
    if errs:
        raise F.Refused("the manifest is not valid: " + "; ".join(errs))
    msha = M.manifest_sha(m)
    pj = plan_json(a, m, msha, est, plan, model_id, pricing, cap, tasks, specs)
    if not a.execute:
        try:
            REG.check_register(msha, a.register)
            reg = "registered and committed"
        except F.Refused as exc:
            reg = "NOT registered (%s); a real run needs it" % exc
        pj["register"] = reg
        bundle.mkdir(parents=True, exist_ok=True)
        (bundle / "plan.json").write_text(json.dumps(pj, indent=1, sort_keys=True) + "\n")
        print("DRY RUN (no network call was made). tier=%s model=%s runs=%d calls~%d usd~%s (estimate) proposed cap=%s manifest=%s" % (
            a.tier, model_id, est["runs"], est["calls"], est["usd"], est["proposed_cap_usd"], msha[:12]))
        print("plan: %s" % (bundle / "plan.json"))
        print("manifest register: %s" % reg)
        return 0
    keys = arm_keys(a, spec["arms"])
    if allow_remote:
        REG.check_register(msha, a.register)               # git-verified, before anything is written and before the first call
    runs_file = bundle / "runs.jsonl"
    old_rows = [json.loads(ln) for ln in runs_file.read_text().splitlines() if ln.strip()] if runs_file.exists() else []
    if a.rerun:
        orig = next((r for r in old_rows if r["run_id"] == a.rerun), None)
        if orig is None or not SUM.rerun_allowed(orig):
            raise F.Refused("run %s cannot be repeated: only a run that ended in one of %s may be" % (a.rerun, ", ".join(SUM.RERUN_CODES)))
        same = [r for r in old_rows if (r["arm"], r["task_id"], r["rep"]) == (orig["arm"], orig["task_id"], orig["rep"])]
        if max(r.get("attempt", 1) for r in same) != orig.get("attempt", 1):
            raise F.Refused("run %s was already repeated: only the last attempt can be" % a.rerun)
        n = len(same)
        specs = [{**s, "run_id": "%s.r%d" % (a.rerun.split(".r")[0], n), "attempt": n + 1} for s in specs if s["run_id"] == a.rerun.split(".r")[0]]
    M.freeze(bundle, m)
    (bundle / "plan.json").write_text(json.dumps(pj, indent=1, sort_keys=True) + "\n")
    done = {r["run_id"] for r in old_rows}
    fake, upstream = None, a.upstream
    if a.fake:
        fake = FP.FakeProvider(model=model_id, responder=X.FixtureResponder(plan["fixtures"], [x for x in a.fail_tasks.split(",") if x]),
                               latency_ms=a.latency_ms, min_cache_tokens=512, log_path=str(bundle) + ".fake_provider.jsonl").start()
        upstream = fake.url
    key = (os.environ.get(a.api_key_env or "") or "dummy-key")
    ex = E.Executor(bundle=bundle, manifest=m, msha=msha, fixtures=tasks, pricing=pricing, upstream=upstream, allow_remote=allow_remote, api_key=key,
                    app_dir=app_dir, cap=F.CapGuard(cap), max_calls=max_calls, stream=a.stream, pad_chars=a.pad_chars, gateway_sha=m["gateway_code_sha"], keys=keys,
                    max_run_usd=max_run_usd, max_run_seconds=max_run_seconds)
    ex.seed_from_bundle()
    code, errors, n = 0, 0, 0
    if ex.cap.tripped or ex.calls_made >= max_calls:       # a resumed plan keeps its spend: nothing more is sent
        code = F.EXIT_CAP if ex.cap.tripped else F.EXIT_CEILING
        specs = []
    try:
        for s in specs:
            if s["run_id"] in done:
                continue
            row, calls, abort = ex.run_one(s)
            ex.append(row, calls)
            n += 1
            errors = errors + 1 if (row["exit_status"] == "error" or row["stop_reason"].startswith("killed_")) else 0
            if abort:
                code = abort.code
                break
            if errors >= 3:
                code = 5
                break
    finally:
        if fake:
            fake.stop()
    print("runs written=%d calls=%d spent~$%.6f of cap $%s (provider-reported usage, priced through the catalog) exit=%d" % (n, ex.calls_made, ex.cap.spent, cap, code))
    rows = [json.loads(ln) for ln in runs_file.read_text().splitlines() if ln.strip()] if runs_file.exists() else []
    if rows:
        print("manifest %s started; intention to treat: %s; unknown-rate calls priced at the maximum known rate: %d" % (msha[:12], SUM.itt_counts(rows), ex.unknown_rate_calls))
        for arm, s in sorted(SUM.arm_cache_summary(rows).items()):
            print("  %-22s fresh_in=%d cache_read=%d cache_write=%d out=%d cache_read_share=%s" % (arm, s["fresh_in"], s["cache_read"], s["cache_write"], s["out"], s["cache_read_share"]))
        print("instrument check A1 vs A2: %s (A0 usage comes from the driver log alone)" % SUM.instrument_check(rows, m["thresholds"]["cache_share_tol"]))
    return code


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    try:
        return run(a, check_fences(a))
    except (F.Refused, M.ManifestChanged) as exc:
        print("refused: %s" % exc, file=sys.stderr)
        return F.EXIT_USAGE


if __name__ == "__main__":
    raise SystemExit(main())
