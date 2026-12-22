#!/usr/bin/env python3
"""The dry-run cost estimate: exact task set, runs and calls per tier, token and dollar ESTIMATES, a proposed cap.

Every token figure is an ESTIMATE: input = ceil(characters of the request body / 3.5) (the repo's deliberately high
chars-per-token), output = an ASSUMED 120 tokens for a tool-use turn and 60 for an answer, capped by `max_tokens`.
Every dollar figure is `pricing.cost_of_model` on the pinned catalog at the model id taken FROM the catalog. Input is priced
fresh (the driver sends no cache_control of its own), so cache layers' arms are priced as an UPPER bound. Nothing here calls a model.

  python3 baseline_cost_estimate.py --tier all --write-doc docs/attribution/baseline-cost-estimate.md
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import baseline_fixtures as X  # noqa: E402
import baseline_plan as P  # noqa: E402
import baseline_prices as PR  # noqa: E402
import baseline_replay as R  # noqa: E402
import baseline_tiers as TI  # noqa: E402

CPT, OUT_TOOL, OUT_TEXT, CAP_FACTOR, RETRY = 3.5, 120, 60, 1.5, 0.10


def body_tokens(body: dict) -> int:
    return math.ceil(len(json.dumps(body)) / CPT)


def task_profile(fx, model: str) -> dict:
    """Per-call input and output token ESTIMATES of the pass plan, from the offline rollout (no network)."""
    bodies = R.rollout_bodies(fx, "0" * 16, model)
    ins = [body_tokens(b) for b in bodies]
    outs = [min(512, OUT_TOOL if "tool" in step else OUT_TEXT) for step in fx.plan_pass][:len(bodies)]
    return {"calls": len(bodies), "in": ins, "out": outs + [OUT_TEXT] * (len(ins) - len(outs)), "max_turns": fx.max_turns}


def estimate(specs, arms, fixtures, pricing, model_id: str, pad_chars: int = 4000, retry: float = 0.0) -> dict:
    kinds = {a["arm"]: a["kind"] for a in arms}
    prof = {f.task_id: task_profile(f, model_id) for f in fixtures}
    pad_tok = math.ceil(pad_chars / CPT)
    tot = {"runs": 0, "calls": 0, "in": 0, "out": 0, "usd": 0.0, "worst_usd": 0.0}
    by_arm: dict = {}
    for s in specs:
        p, harm = prof[s["task_id"]], kinds[s["arm"]] == "known_harm"
        usd = ti = to = 0
        for i, o in zip(p["in"], p["out"]):
            i += pad_tok if harm else 0
            ti, to = ti + i, to + o
            usd += pricing.cost_of_model(model_id, in_tok=i, out_tok=o) or 0.0
        worst = usd * max(1.0, p["max_turns"] / p["calls"])
        cell = tot.setdefault("by_arm_task", {}).setdefault(s["arm"], {}).setdefault(
            s["task_id"], {"runs": 0, "calls_per_run": p["calls"], "in_tokens_est": ti, "out_tokens_est": to, "usd_est": round(usd, 6)})
        cell["runs"] += 1
        for d in (tot, by_arm.setdefault(s["arm"], {"runs": 0, "calls": 0, "in": 0, "out": 0, "usd": 0.0, "worst_usd": 0.0})):
            d["runs"] += 1
            d["calls"] += p["calls"]
            d["in"] += ti
            d["out"] += to
            d["usd"] += usd * (1 + retry)
            d["worst_usd"] += worst * (1 + retry)
    for d in [tot, *by_arm.values()]:
        d["usd"], d["worst_usd"] = round(d["usd"], 6), round(d["worst_usd"], 6)
    tot["cap_1_5x_planned_usd"] = math.ceil(CAP_FACTOR * tot["usd"] * 100) / 100
    tot["proposed_cap_usd"] = max(0.05, tot["cap_1_5x_planned_usd"], math.ceil(1.25 * tot["worst_usd"] * 100) / 100)
    tot["by_arm"] = by_arm
    tot["calls_per_task"] = {t: v["calls"] for t, v in prof.items()}
    return tot


def plan_for(tier: str, seed: int, app_dir, model_id: str, pad_chars: int = 4000) -> dict:
    """Everything the dry run needs for one tier: the spec, the schedule and the estimate. No network."""
    pricing = PR.load_pricing(app_dir)
    fixtures = X.generate_fixtures(seed)
    report = R.run_replay(str(app_dir), seed, model_id)
    ranking = TI.rank_features(report, fixtures, pricing, model_id)
    spec = TI.tier_spec(tier, fixtures, report, ranking, seed)
    specs = P.schedule(seed, spec["arms"], [t.task_id for t in spec["tasks"]], spec["reps"])
    est = estimate(specs, spec["arms"], spec["tasks"], pricing, model_id, pad_chars, RETRY if tier == "paired" else 0.0)
    return {"tier": tier, "spec": spec, "specs": specs, "estimate": est, "report": report, "ranking": ranking, "fixtures": fixtures}


def tier_section(p: dict, model: dict, seed: int) -> str:
    e, spec = p["estimate"], p["spec"]
    L = ["## Tier `%s`" % p["tier"], "",
         "Every number in this section is an ESTIMATE (an assumption or a catalog price times an estimate). Nothing was run.", "",
         "| quantity | value (estimate) |", "|---|---|",
         "| tasks | %d |" % len(spec["tasks"]), "| arms | %d (%s) |" % (len(spec["arms"]), ", ".join(a["arm"] for a in spec["arms"])),
         "| repetitions | %d |" % spec["reps"], "| runs | %d |" % e["runs"], "| calls (planned: the pass plan of each task) | %d |" % e["calls"],
         "| input tokens | %s |" % format(e["in"], ","), "| output tokens | %s |" % format(e["out"], ","),
         "| planned cost, `pricing.cost_of_model` at `%s` | $%.4f |" % (model["id"], e["usd"]),
         "| worst case (every run takes its `max_turns`) | $%.4f |" % e["worst_usd"],
         "| **proposed cap: 1.5 x planned, rounded up to the cent** | **$%.2f** |" % e["cap_1_5x_planned_usd"],
         "| a floored cap (at least $0.05 and 1.25 x the worst case) | $%.2f |" % e["proposed_cap_usd"], "",
         "The runner aborts at 80% of the cap it is given, so a cap of 1.5 x planned stops a plan that has spent about 1.2 x of its estimate.", "",
         "### The exact task set", "", "| task | family | calls per run (assumed) | designed features |", "|---|---|---|---|"]
    for t in spec["tasks"]:
        L.append("| `%s` | %s | %d | %s |" % (t.task_id, t.family, e["calls_per_task"][t.task_id], ", ".join(t.expected_features) or "none (control)"))
    if spec["sizing"]:
        z = spec["sizing"]
        n_tasks = len(spec["tasks"])
        L += ["", "### Sizing (section 13.2 item 11), with ASSUMED inputs", "",
              "`n_pairs = ceil((z_(1-alpha/(2m)) + z_(power))^2 * sd_d^2 / delta^2)` with ASSUMED sd_d = %s, delta = %s, m = %d, alpha = %s, power = %s:" % (z["sd_d"], z["delta"], z["m"], z["alpha"], z["power"]),
              "(%s + %s)^2 * %s / %s = %s, so %d pairs per feature. With %d tasks that is %d repetitions (%d blocks of %d arms)." % (
                  z["z_alpha"], z["z_power"], round(z["sd_d"] ** 2, 4), round(z["delta"] ** 2, 4), z["n_pairs_raw"], z["n_pairs"], n_tasks, spec["reps"], n_tasks * spec["reps"], len(spec["arms"])),
              "`sd_d` is unknown until the pilot measures it, so re-run the sizing from the pilot before the paired tier."]
    return "\n".join(L)


def render(seed: int, app_dir, model_id: str = None) -> str:
    pricing = PR.load_pricing(app_dir)
    model = PR.cheapest_claude(pricing)
    mid = model_id or model["id"]
    plans = [plan_for(t, seed, app_dir, mid) for t in ("pilot", "paired", "smoke")]
    ent = pricing.resolve_model(mid)
    top = plans[0]["ranking"]
    L = ["# Baseline cost estimate (generated; every number is an estimate)", "",
         "Generated by `scripts/baseline/baseline_cost_estimate.py --write-doc` with seed %d from the pinned catalog (as of %s). Do not edit by hand: re-run it." % (seed, model["as_of"]), "",
         "## Model", "",
         "`%s`, taken from the pricing catalog (`model_prices.json`), never typed: the lowest `pricing.cost_of_model` for a nominal call of 20,000 fresh input and 2,000 output tokens among the routing-eligible Claude models "
         "(input $%s, output $%s per million tokens; its long-context rate applies above 100,000 input tokens, which no fixture reaches). Cheapest is not the same as able: whether it carries the tool-use and edit tasks is "
         "UNVERIFIED until the preflight (one real call per credential type)." % (mid, ent["in"], ent["out"]), "",
         "## Assumptions, written out", "",
         "- Input tokens per call = ceil(characters of the request body / %s); the repo's deliberately high chars-per-token." % CPT,
         "- Output tokens per call: %d for a tool-use turn, %d for an answer (a real model may write more; `max_tokens` is 512)." % (OUT_TOOL, OUT_TEXT),
         "- Calls per run = the task's pass plan (the model is assumed to follow it); a longer loop is the worst case column.",
         "- Input is priced fresh: the driver sends no `cache_control` of its own, so the cache layers' arms are priced as an upper bound only approximately (a cache write costs 1.25 x input).",
         "- Arm H adds %d characters (%d tokens) to every call; arms A0, A1, A2, F, S, N and B are priced alike." % (4000, math.ceil(4000 / CPT)),
         "- The paired tier carries a %d%% retry allowance. The top features by estimated saving per pass: %s." % (round(RETRY * 100), ", ".join("`%s` ($%s)" % (f, u) for f, u in top[:5])), ""]
    for p in plans:
        L += [tier_section(p, model, seed), ""]
    L += ["## How to start (do not run until the owner has authorised the spend)", "",
          "A real run needs: the dedicated spend-limited workspace keys (one per arm), the cap, the manifest hash committed in `docs/attribution/baseline-manifests.json`, and the analysis script's git sha. "
          "The command is `python3 scripts/baseline/baseline_runner.py --tier pilot --seed %d --execute --confirm-spend --cap-usd <CAP> --upstream https://api.anthropic.com "
          "--arm-key-env A0=<NAME-OF-ENV-VAR-FOR-A0> (one --arm-key-env ARM=NAME for every other arm) --analysis-sha <ANALYSIS-SHA> --created-at <TIMESTAMP-IN-THE-REGISTER> --bundle-dir <BUNDLE-DIR>`. "
          "The dry run that produces these figures is the same command without `--execute`." % seed]
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--write-doc", help="write the markdown to this path (default: print it)")
    ap.add_argument("--app-dir", default=str(PR.DEFAULT_APP_DIR))
    a = ap.parse_args(argv)
    text = render(a.seed, a.app_dir)
    if a.write_doc:
        Path(a.write_doc).write_text(text)
        print("wrote %s" % a.write_doc)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
